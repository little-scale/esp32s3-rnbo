# SPDX-License-Identifier: MIT
"""On-demand LAN discovery and authenticated volume/patch restart.

Discovery reads greetings only. A saved pairing and a fresh authenticated
player-info precede every volume command. Neither discovery nor volume changes
open USB, load patches, resume audio, or retry an uncertain write. Explicit
restart uses the updated player's saved-patch command and starts playback.
"""
from concurrent.futures import ThreadPoolExecutor
import ipaddress
import json
import secrets
import shutil
import socket
import subprocess
import time

from host.studio import network as net


def subnet(value):
    try:
        result = ipaddress.IPv4Network(value, strict=False) if type(value) is str else None
    except ValueError:
        result = None
    if (result is None or result.prefixlen < 24
            or not any(result.subnet_of(parent) for parent in net.PRIVATE_NETS)):
        raise ValueError('Choose a private IPv4 subnet with at most 256 addresses, such as 192.168.1.0/24')
    return result


def network_options(pairings):
    """Read local interfaces, without sending traffic or enumerating USB."""
    addresses = []
    try:
        if shutil.which('ifconfig'):
            import re
            output = subprocess.run(['ifconfig'], capture_output=True, text=True, timeout=2, check=True).stdout
            addresses = re.findall(r'\binet (\d+\.\d+\.\d+\.\d+)\b', output)
        elif shutil.which('ip'):
            output = subprocess.run(['ip', '-j', '-4', 'address', 'show'], capture_output=True, text=True, timeout=2, check=True).stdout
            addresses = [entry['local'] for row in json.loads(output) for entry in row.get('addr_info', [])
                         if entry.get('family') == 'inet']
    except (OSError, ValueError, KeyError, subprocess.SubprocessError):
        pass
    local, saved = [], []
    for address in addresses + [row['ip'] for row in pairings if row.get('ip')]:
        try:
            value = str(subnet(net.validate_ip(address) + '/24'))
        except ValueError:
            continue
        target = local if address in addresses else saved
        if value not in local and value not in saved:
            target.append(value)
    return dict(subnets=local + saved, default=next(iter(local + saved), ''))


def probe(address):
    """Recognize a bounded greeting on the existing player TCP port."""
    link = None
    try:
        link = socket.create_connection((net.validate_ip(address), net.PORT), timeout=.25)
        deadline = time.monotonic() + .75
        raw = bytearray()
        while b'\n' not in raw and len(raw) < 512:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return None
            link.settimeout(remaining)
            chunk = link.recv(512 - len(raw))
            if not chunk:
                return None
            raw.extend(chunk)
        if b'\n' not in raw:
            return None
        hello = net._json(bytes(raw).split(b'\n', 1)[0])
        if (type(hello) is dict and set(hello) == {'protocol', 'nonce', 'device_id'}
                and hello['protocol'] == 'rnbo-wifi-v1'
                and type(hello['nonce']) is str and net.HEX64.fullmatch(hello['nonce'])
                and type(hello['device_id']) is str and net.DEVICE_ID.fullmatch(hello['device_id'])):
            return hello['device_id']
    except (OSError, ValueError, net.DeviceError):
        pass
    finally:
        if link is not None:
            link.close()
    return None


def checked_info(value):
    if (type(value) is not dict or value.get('runtime') != 'rnbo-esp32s3-player'
            or type(value.get('api_version')) is not int or value['api_version'] != 1
            or type(value.get('volume')) is not int or not 0 <= value['volume'] <= 100
            or type(value.get('firmware_elf_sha256')) is not str
            or not net.HEX64.fullmatch(value['firmware_elf_sha256'])
            or type(value.get('maintenance')) is not bool
            or type(value.get('paused')) is not bool
            or type(value.get('generation')) is not int or value['generation'] < 0):
        raise net.DeviceError('The paired node returned invalid player status')
    return value


def set_volume(request, value, firmware, *, clock=time.monotonic, sleep=time.sleep):
    if type(value) is not int or not 0 <= value <= 100:
        raise ValueError('Volume must be a whole percentage from 0 to 100')
    before = checked_info(request('player-info'))
    if before['firmware_elf_sha256'] != firmware:
        raise net.DeviceError('Firmware changed since discovery; scan again')
    if before['maintenance']:
        raise net.DeviceError('This node is changing patches; scan again when ready')
    if before['volume'] == value:
        return value
    reply = request('player-volume ' + str(value))
    if (reply.get('error') or ('accepted' in reply and reply['accepted'] is not True)
            or type(reply.get('volume')) is not int or reply['volume'] != value):
        raise net.DeviceError('Volume was not acknowledged; it may have changed. Scan again; no command was retried')
    deadline = clock() + 2
    while True:
        after = checked_info(request('player-info'))
        if (after['firmware_elf_sha256'] != firmware or after['generation'] != before['generation']
                or after['maintenance'] or after['paused'] != before['paused']):
            raise net.DeviceError('Node state changed during the volume update; scan again')
        if after['volume'] == value:
            return value
        if clock() >= deadline:
            raise net.DeviceError('Volume readback did not match; scan again. No command was retried')
        sleep(.03)


def can_restart(info):
    image=info.get('main')
    return (type(info.get('patch_restart_version')) is int and info['patch_restart_version']==1
            and type(image) is dict and type(image.get('package_sha256')) is str
            and net.HEX64.fullmatch(image['package_sha256']) is not None and not info['maintenance'])


def restart_patch(request, firmware, *, clock=time.monotonic, sleep=time.sleep):
    """One explicit restart; readback may poll, the state-changing write never retries."""
    before=checked_info(request('player-info'))
    if before['firmware_elf_sha256']!=firmware:raise net.DeviceError('Firmware changed; refresh before restarting')
    if not can_restart(before):
        raise net.DeviceError('Restart needs an updated player with a saved Main patch; finish any current operation first')
    package=before['main']['package_sha256'];generation=(before['generation']+1)&0xffffffff
    reply=request('player-restart '+str(before['generation'])+' '+package)
    if (reply.get('restarted') is not True or type(reply.get('generation')) is not int
            or reply['generation']!=generation or reply.get('package_sha256')!=package):
        raise net.DeviceError('Patch restart was not acknowledged; it may have restarted. No command was retried')
    deadline=clock()+5
    while True:
        after=checked_info(request('player-info'))
        image=after.get('main')
        if (after['firmware_elf_sha256']!=firmware or after['generation']!=generation
                or type(image) is not dict or image.get('package_sha256')!=package or after['volume']!=before['volume']):
            raise net.DeviceError('Node state changed during restart; check it before retrying')
        if not after['maintenance'] and not after['paused']:
            return dict(confirmed=True,generation=generation,package_sha256=package,volume=after['volume'])
        if clock()>=deadline:raise net.DeviceError('Restart playback was not confirmed; no command was retried')
        sleep(.03)


class NodeClient:
    def __init__(self, record):
        self.stream = net.AuthenticatedSocketStream(record)

    def request(self, command):
        self.stream.write((command + '\n').encode('ascii'))
        return net._json(self.stream.read(net.MAX_LINE + 1))

    def info(self):
        return checked_info(self.request('player-info'))

    def volume(self, value, firmware):
        return set_volume(self.request, value, firmware)

    def restart(self, firmware):
        return restart_patch(self.request,firmware)

    def close(self):
        self.stream.close()


class NetworkNodes:
    def __init__(self, pairings, *, discover=probe, client=NodeClient, clock=time.monotonic):
        self.pairings, self.discover, self.client, self.clock = pairings, discover, client, clock
        self.review = None

    def _publish(self, nodes, targets, network):
        token = secrets.token_hex(24)
        self.review = dict(token=token, created=self.clock(), targets=targets, nodes=nodes, subnet=network)
        return dict(scan=token, subnet=network, nodes=nodes,
                    controllable=sum(node.get('controllable') is True for node in nodes),
                    restartable=sum(node.get('restartable') is True for node in nodes))

    def volume_one(self, identity, value, active=None):
        """Explicit paired target; no subnet scan, USB fallback or session switch."""
        if type(identity) is not str or not net.DEVICE_ID.fullmatch(identity):
            raise ValueError('Choose a paired 12-character board ID')
        if type(value) is not int or not 0 <= value <= 100:
            raise ValueError('Volume must be a whole percentage from 0 to 100')
        record = self.pairings.get(identity)
        if not record['ip']:
            raise ValueError('This board has no saved Wi-Fi address. Connect it over USB or find network nodes in Studio first')
        address = net.validate_ip(record['ip'])
        client = None
        try:
            if active and (active['id'], active['ip']) == (identity, address):
                read, write = active['info'], active['volume']
            else:
                client = self.client(record)
                read, write = client.info, client.volume
            info = checked_info(read())
            if info['maintenance']:
                raise net.DeviceError('This node is changing patches; try again when ready')
            confirmed = write(value, info['firmware_elf_sha256'])
            if type(confirmed) is not int or confirmed != value:
                raise net.DeviceError('Node volume was not confirmed; no command was retried')
            return dict(id=identity, ip=address, volume=confirmed, confirmed=True)
        finally:
            if client:
                client.close()

    def scan(self, network, active=None):
        self.review = None
        network = subnet(network)
        records = {row['id']: self.pairings.get(row['id']) for row in self.pairings.public_list()}
        current = active if active and ipaddress.IPv4Address(active['ip']) in network else None

        def inspect(address):
            if current and address == current['ip']:
                return (current['id'], address)
            identity = self.discover(address)
            return (identity, address) if identity else None

        with ThreadPoolExecutor(max_workers=16) as pool:
            found = [row for row in pool.map(inspect, map(str, network.hosts())) if row]
        counts = {}
        for identity, _ in found:
            counts[identity] = counts.get(identity, 0) + 1

        def authenticate(found_node):
            identity, address = found_node
            record = records.get(identity)
            node = dict(id=identity, ip=address, found=True, label=record['label'] if record else 'RNBO player',
                        paired=record is not None, controllable=False, volume=None)
            if counts[identity] != 1:
                node['status'] = 'Conflicting addresses for this ID; not controlled'
                return node, None
            if record is None:
                node['status'] = 'Pair over USB in Studio first'
                return node, None
            client = None
            try:
                if current and identity == current['id'] and address == current['ip']:
                    info = checked_info(current['info']())
                else:
                    client = self.client(dict(record, ip=address))
                    info = client.info()
                node.update(volume=info['volume'], board=info.get('board', ''),
                            restartable=can_restart(info),
                            controllable=not info['maintenance'], status='Ready' if not info['maintenance'] else 'Changing patches')
                self.pairings.update_ip(identity, address)
                return node, dict(record=dict(record, ip=address), firmware=info['firmware_elf_sha256']) if node['controllable'] else None
            except (OSError, ValueError, net.DeviceError):
                node['status'] = 'Not available for authenticated control; busy, offline or pairing changed'
                return node, None
            finally:
                if client:
                    client.close()

        with ThreadPoolExecutor(max_workers=8) as pool:
            checked = list(pool.map(authenticate, found))
        checked.sort(key=lambda item: (item[0]['label'].lower(), item[0]['id'], item[0]['ip']))
        nodes = [node for node, _ in checked]
        found_ids = {identity for identity, _ in found}
        for identity, record in records.items():
            if record['ip'] and ipaddress.IPv4Address(record['ip']) in network and identity not in found_ids:
                nodes.append(dict(id=identity, ip=record['ip'], label=record['label'], paired=True,
                                  found=False, controllable=False, volume=None, status='No reply on this subnet; offline or in use'))
        targets = {node['id']: target for node, target in checked if target}
        return self._publish(nodes, targets, str(network))

    def restart(self, token, active=None):
        return self.volume(token,None,active,restart=True)

    def volume(self, token, value, active=None, *, restart=False):
        if not restart and (type(value) is not int or not 0 <= value <= 100):
            raise ValueError('Volume must be a whole percentage from 0 to 100')
        review = self.review
        if (type(token) is not str or not review or token != review['token']
                or self.clock() - review['created'] > 300):
            raise ValueError('Scan the network again before controlling nodes')
        if not review['targets']:
            raise ValueError('No reachable paired nodes were found')
        targets=review['targets']
        if restart:
            ready={node['id'] for node in review['nodes'] if node.get('restartable') is True}
            targets={identity:target for identity,target in targets.items() if identity in ready}
            if not targets:raise ValueError('No restart-capable nodes with saved patches were found; update the players first')
        self.review = None  # Consume before mutations: a repeated HTTP request cannot replay them.

        def apply(item):
            identity, target = item
            client = None
            try:
                record = self.pairings.get(identity)
                if record['keyhex'] != target['record']['keyhex'] or record['ip'] != target['record']['ip']:
                    raise net.DeviceError('Pairing or address changed since discovery')
                if active and active['id'] == identity and active['ip'] == record['ip']:
                    result = active['restart'](target['firmware']) if restart else dict(volume=active['volume'](value, target['firmware']),confirmed=True)
                else:
                    client = self.client(record)
                    result = client.restart(target['firmware']) if restart else dict(volume=client.volume(value, target['firmware']),confirmed=True)
                return dict(result,id=identity, ip=record['ip'])
            except (OSError, ValueError, net.DeviceError):
                return dict(id=identity, ip=target['record']['ip'], confirmed=False,
                            error='Not confirmed; the node may have changed. Scan again before retrying.')
            finally:
                if client:
                    client.close()

        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(apply, targets.items()))
        by_id = {result['id']: result for result in results}
        nodes = [dict(node, **({'volume': by_id[node['id']]['volume'], 'status': 'Patch restarted' if restart else 'Volume confirmed'}
                              if by_id[node['id']]['confirmed'] else {'status': 'Not confirmed — scan again', 'volume': None, 'controllable': False}))
                 if node['id'] in by_id else node for node in review['nodes']]
        confirmed = sum(result['confirmed'] for result in results)
        response = self._publish(nodes, review['targets'], review['subnet']) if confirmed == len(results) else dict(
            scan=None, subnet=review['subnet'], nodes=nodes, controllable=0)
        return dict(response, results=results, **({'restarted':confirmed} if restart else {'requested_volume':value}), confirmed=confirmed,
                    attempted=len(results), skipped=len(nodes)-len(results))
