#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Local RNBO patch compiler and USB studio. Run from any working directory."""
from __future__ import annotations
import argparse
import base64
import binascii
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import importlib.util
import json
import math
import os
from pathlib import Path
import re
import secrets
import shutil
import signal
import subprocess
import sys
import threading
import time
from urllib.parse import parse_qs, urlsplit
import uuid

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from host.compiler import package as player_package
from host import native_export
from host.profiles import LEGACY
from host.deployment_profiles import resolve as deployment_profile
from host.studio import firmware
from host.visual.layout import compile_layout
from host.studio.trial import BLOCKS as TRIAL_BLOCKS, compare_audio as compare_trial_audio, device_check as trial_device_check
WEB = Path(__file__).parent / 'web'
PRIVATE = ROOT / 'build/private/studio'
MAX_PATCH = 1024 * 1024
MAX_BODY = 48 * 1024 * 1024
MAX_PACKAGE = 128 + player_package.MAX_METADATA + player_package.MAX_ELF

def encoded(value):
    return json.dumps(value, allow_nan=False).encode()

def finite(value):
    try:
        return type(value) in (int, float) and math.isfinite(value)
    except OverflowError:
        return False

def package_preview(value):
    """Return only the bounded display subset; malformed visuals never reject DSP."""
    fallback = {'available': False}
    if (type(value) is not dict or value.get('format') != 'rnbo-s3-visual-v1'
            or value.get('available') is not True or value.get('width') != 336 or value.get('height') != 232):
        return fallback
    nodes, segments, parameters = (value.get(key) for key in ('nodes', 'segments', 'parameters'))
    if (type(nodes) is not list or not 1 <= len(nodes) <= 96 or type(segments) is not list
            or len(segments) > 384 or type(parameters) is not list or len(parameters) > 32):
        return fallback
    labels = []
    for parameter in parameters:
        if type(parameter) is not dict or not isinstance(parameter.get('name'), str):
            return fallback
        labels.append({'name': parameter['name'][:95]})
    clean_nodes = []
    for node in nodes:
        if (type(node) is not dict or not isinstance(node.get('label'), str)
                or any(type(node.get(key)) is not int for key in ('x', 'y', 'width', 'height', 'parameter'))):
            return fallback
        x, y, width, height, parameter = (node[key] for key in ('x', 'y', 'width', 'height', 'parameter'))
        if (not 0 <= x < 336 or not 0 <= y < 232 or not 1 <= width <= 336 - x
                or not 1 <= height <= 232 - y or parameter != 255 and not 0 <= parameter < len(labels)):
            return fallback
        clean_nodes.append(dict(x=x, y=y, width=width, height=height, parameter=parameter, label=node['label'][:31]))
    clean_segments = []
    for segment in segments:
        if (type(segment) is not list or len(segment) != 4 or any(type(point) is not int for point in segment)
                or any(not 0 <= segment[index] < (336 if index % 2 == 0 else 232) for index in range(4))):
            return fallback
        clean_segments.append(list(segment))
    return dict(available=True, width=336, height=232, nodes=clean_nodes, segments=clean_segments, parameters=labels)

def kill_build_group(process):
    # The leader may already have exited while a compiler child holds stdout.
    try:
        os.killpg(process.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass

def build_settings(data):
    if not isinstance(data, dict):
        raise ValueError('Expected a patch and board settings')
    if 'patch' in data:
        raise ValueError(native_export.GUIDANCE)
    files, class_name = native_export.normalise(native_export.unpack(data))
    from host.rnbo_runtime import checked_version, version_warnings
    warnings = version_warnings(checked_version(files['common/RNBO_Version.h']))
    patch = data.get('visual_patch')
    if patch is None and 'source.rnbopat' in files:
        patch = json.loads(files['source.rnbopat'])
    if patch is not None and (not isinstance(patch, dict) or not isinstance(patch.get('patcher'), dict)
                              or len(encoded(patch)) > MAX_PATCH):
        raise ValueError('Optional patch drawing must be a .rnbopat object up to 1 MiB')
    name = data.get('name', 'RNBO Export')
    if not isinstance(name, str) or not name.strip() or len(name) > 160:
        raise ValueError('Choose a short export name')
    name = name.replace('\\', '/').rsplit('/', 1)[-1]
    title = re.sub(r'\.zip$', '', name, flags=re.I).strip()[:64] or 'RNBO Patch'
    profile=deployment_profile(data.get('profile',LEGACY), **({'board':data['board']} if 'board' in data else {}))
    board=profile['board']
    role = data.get('role', 'main')
    volume = data.get('initial_volume', 0 if board=='voice-pe' else 50)
    arena = data.get('arena_bytes', 1048576)
    if any(key in data for key in ('voices', 'filter_delay_max_ms', 'float32_delays', 'numerical_profile')):
        raise ValueError('Set voices and delay sizes in Max. Native exports use the baseline Float32 wrapper; importer optimisation profiles are retired.')
    if role != 'main':
        raise ValueError('The player accepts one Main patch with its effects included')
    if board not in ('xiao', 'amoled','voice-pe'):
        raise ValueError('Select XIAO or AMOLED V2')
    if type(volume) is not int or not 0 <= volume <= 100:
        raise ValueError('Startup volume must be 0–100%')
    if type(arena) is not int or arena not in (1048576, 2097152, 4194304):
        raise ValueError('Arena must be 1, 2 or 4 MiB')
    return dict(name=name, title=title, visual_patch=patch, export_files=files, class_name=class_name,
                board=board, profile=profile['id'], sample_rate=profile['sample_rate'],role=role, initial_volume=volume, arena_bytes=arena,
                warnings=warnings)


def backup_requested(data):
    value = data.get('backup', False)
    if type(value) is not bool:
        raise ValueError('Backup must be true or false')
    return value


def first_install_requested(data):
    mode = data.get('mode', 'update')
    if mode not in ('update', 'first-install'):
        raise ValueError('Choose update or first install')
    if mode == 'first-install' and data.get('erase_confirmed') is not True:
        raise ValueError('Confirm that first install erases the selected board’s firmware and data')
    if 'erase_confirmed' in data and type(data['erase_confirmed']) is not bool:
        raise ValueError('Invalid first-install confirmation')
    return mode == 'first-install'



class Studio:
    def __init__(self, components=None, bridge=None):
        if bridge is None:
            from device import DeviceBridge
            bridge = DeviceBridge()
        self.bridge = bridge
        from host.studio.network import PairingStore
        self.pairings = PairingStore(PRIVATE / 'pairings.json')
        from host.studio.nodes import NetworkNodes
        self.nodes = NetworkNodes(self.pairings)
        from host.studio.install_wifi import InstallWifiStore
        self.install_wifi_store = InstallWifiStore(PRIVATE / 'install-wifi.json')
        self.active_bridge = bridge
        self.network_bridge = None
        self.last_ports = []
        self.last_wifi = {'supported': False, 'configured': False, 'connected': False, 'paired': False, 'ip': '', 'device_id': ''}
        self.wifi_observation = {}
        self.components = Path(components).expanduser().resolve() if components else None
        self.jobs = {}
        self.firmwares = {}
        from host.studio.dual_runtime import PairedXiao
        self.paired_xiao = PairedXiao(self.bridge)
        self.lock = threading.RLock()
        self.worker = threading.Lock()
        self.job_thread = None
        self.active_process = None
        self.stopping = threading.Event()
        self.token = secrets.token_urlsafe(32)

    def _remember_wifi(self, snapshot):
        device = snapshot.get('device') or {}
        value = device.get('wifi')
        if type(value) is dict:
            self.last_wifi = {key:value.get(key) for key in ('supported','configured','connected','ip','device_id','error','ssid','password_set') if key in value}
            self.wifi_observation = dict(observed_at=time.time(), transport=device.get('transport'),
                                         device_id=device.get('device_id'))
            identity = self.last_wifi.get('device_id')
            if isinstance(identity, str) and re.fullmatch(r'[0-9a-f]{12}', identity):
                if self.last_wifi.get('connected') and self.last_wifi.get('ip'):
                    try: self.pairings.update_ip(identity,self.last_wifi['ip'])
                    except ValueError: self.last_wifi['error'] = 'Wireless control requires a private IPv4 network; USB remains available'
        return dict(snapshot, wifi_observation=dict(self.wifi_observation, live=type(value) is dict))

    def device_snapshot(self):
        with self.lock:
            if self.worker.locked():
                return dict(device=None, parameters=[], busy=True)
            return self._remember_wifi(self.active_bridge.snapshot())

    def scan_devices(self):
        with self.lock:
            if not self.worker.locked():
                self.last_ports = self.bridge.scan()
            return [dict(port) for port in self.last_ports]

    def control_device(self, data):
        target = data.get('target')
        if (type(target) is not dict or set(target) != {'device_id','transport'}
                or target.get('transport') not in ('usb','wifi')
                or not isinstance(target.get('device_id'),str)):
            raise ValueError('Choose the connected player before sending controls')
        with self.lock:
            if self.worker.locked(): raise ValueError('Wait for the current build or upload before sending controls')
            device = self.active_bridge.snapshot().get('device') or {}
            if any(device.get(key) != target[key] for key in ('device_id','transport')):
                raise ValueError('The selected connection changed; send controls to the current player')
            return self._remember_wifi(self.active_bridge.control({k:v for k,v in data.items() if k!='target'}))

    def configure_midi(self, data):
        target=data.get('target')
        if (type(target) is not dict or set(target)!={'device_id','transport'}
                or target.get('transport') not in ('usb','wifi') or not isinstance(target.get('device_id'),str)
                or set(data)!={'target','mode'} or data['mode'] not in ('off','uart')):
            raise ValueError('Choose the connected player and MIDI input mode')
        with self.lock:
            if self.worker.locked():raise ValueError('Wait for the current build or upload before changing MIDI')
            device=self.active_bridge.snapshot().get('device') or {}
            if any(device.get(k)!=target[k] for k in ('device_id','transport')):
                raise ValueError('The selected player connection changed')
            return self._remember_wifi(self.active_bridge.configure_midi(data['mode']))

    def _wifi_response(self, *, live=False):
        result = dict(self.last_wifi)
        paired = self.pairings.public_list()
        result['paired'] = any(p['id'] == result.get('device_id') for p in paired)
        return dict(wifi=result, paired=paired, observation=dict(self.wifi_observation, live=live))

    def wifi_status(self):
        live = False
        if not self.worker.locked():
            try:
                live = self.device_snapshot().get('wifi_observation', {}).get('live', False)
            except RuntimeError:
                pass  # Another ordinary status/control may own the device.
        return self._wifi_response(live=live)

    def unpair_wifi(self, data):
        """Forget one local pairing, including offline nodes. Never change board credentials."""
        identity = data.get('id')
        if (set(data) != {'id'} or type(identity) is not str
                or not re.fullmatch(r'[0-9a-f]{12}', identity)):
            raise ValueError('Choose the saved board ID to remove from Studio')
        with self.lock:
            if self.stopping.is_set() or not self.worker.acquire(blocking=False):
                raise ValueError('Wait for the current Studio operation before removing a pairing')
            try:
                disconnected = False
                network = self.network_bridge
                if network is not None and network.paired_device_id == identity:
                    network.disconnect()
                    if self.active_bridge is network:
                        self.active_bridge = self.bridge
                        disconnected = True
                    self.network_bridge = None
                self.pairings.remove(identity)
                self.nodes.review = None
                return dict(self._wifi_response(), removed_id=identity, disconnected=disconnected)
            finally:
                self.worker.release()

    def node_options(self):
        from host.studio.nodes import network_options
        return network_options(self.pairings.public_list())

    def _active_node(self):
        bridge = self.network_bridge
        if bridge is None or self.active_bridge is not bridge:
            return None
        identity = bridge.node_identity()
        if not identity:
            return None
        try:
            record = self.pairings.get(identity['id'])
        except RuntimeError:
            return None
        if not bridge.matches_pairing(record, identity['ip']):
            return None
        return dict(identity, info=bridge.node_info, volume=bridge.node_volume,restart=bridge.node_restart)

    def control_nodes(self, data, *, scan=False, restart=False):
        if set(data) != ({'subnet'} if scan else {'scan'} if restart else {'scan', 'value'}):
            raise ValueError('Choose a subnet to scan, or the discovered nodes and a volume')
        with self.lock:
            if self.stopping.is_set() or not self.worker.acquire(blocking=False):
                raise ValueError('Wait for the current Studio operation before controlling network nodes')
        try:
            active = self._active_node()
            return (self.nodes.scan(data['subnet'], active) if scan else self.nodes.restart(data['scan'],active)
                    if restart else self.nodes.volume(data['scan'], data['value'], active))
        finally:
            self.worker.release()

    def control_node_volume(self, data):
        if set(data) != {'id', 'value'}:
            raise ValueError('Choose one paired board ID and a volume')
        with self.lock:
            if self.stopping.is_set() or not self.worker.acquire(blocking=False):
                raise ValueError('Wait for the current Studio operation before changing node volume')
        try:
            return self.nodes.volume_one(data['id'], data['value'], self._active_node())
        finally:
            self.worker.release()

    def connect_usb(self, port):
        with self.lock:
            if self.worker.locked(): raise ValueError('Wait for the current build or upload')
            if self.network_bridge: self.network_bridge.disconnect()
            self.active_bridge = self.bridge
            return self._remember_wifi(self.bridge.connect(port))

    def connect_wifi(self, data, *, during_upload=False):
        from host.studio.network import NetworkBridge, validate_ip
        with self.lock:
            if self.worker.locked() and not during_upload:
                raise ValueError('Wait for the current build or upload')
            record = self.pairings.get(data.get('id'))
            address = validate_ip(data.get('ip') or record.get('ip'))
            if (during_upload and self.network_bridge is not None and self.active_bridge is self.network_bridge
                    and self.network_bridge.matches_pairing(record, address)):
                return self._remember_wifi(self.network_bridge.connect_network(address))
            self.bridge.disconnect()
            if self.network_bridge: self.network_bridge.disconnect()
            self.network_bridge = NetworkBridge(record)
            self.active_bridge = self.network_bridge
            return self._remember_wifi(self.network_bridge.connect_network(address))

    def scan_wifi(self):
        with self.lock:
            if self.active_bridge is not self.bridge:
                raise ValueError('Connect over USB before scanning nearby networks')
            if not self.worker.acquire(blocking=False): raise ValueError('Wait for the current build or upload')
        try: return self.bridge.scan_wifi()
        finally: self.worker.release()

    def setup_wifi(self, data):
        with self.lock:
            if self.active_bridge is not self.bridge:
                raise ValueError('Connect over USB before changing Wi-Fi settings')
            if not self.worker.acquire(blocking=False): raise ValueError('Wait for the current build or upload')
        try:
            return self._provision_wifi(data)
        finally: self.worker.release()

    def _provision_wifi(self, data):
        before = self.bridge.snapshot().get('device') or {}
        identity = before.get('device_id')
        if not isinstance(identity,str) or not re.fullmatch(r'[0-9a-f]{12}',identity):
            raise ValueError('Connect the player over USB first')
        if (type(before.get('wifi')) is not dict or before['wifi'].get('device_id') != identity):
            raise ValueError('The connected Wi-Fi identity does not match the selected USB board')
        key = secrets.token_hex(32)
        snapshot = self.bridge.configure_wifi(data.get('ssid'),data.get('password'),key)
        value = (snapshot.get('device') or {}).get('wifi') or {}
        if value.get('device_id') != identity or not value.get('configured'):
            raise ValueError('The board did not confirm saved Wi-Fi settings')
        from host.studio.network import validate_ip
        address = ''
        if value.get('connected') and value.get('ip'):
            try: address = validate_ip(value['ip'])
            except ValueError: pass
        self.pairings.put(dict(id=identity,ip=address,keyhex=key,label=before.get('board_model') or before.get('board') or 'RNBO player'))
        self._remember_wifi(snapshot)
        return self._wifi_response(live=True)

    def save_install_wifi(self, data, *, forget=False):
        with self.lock:
            if self.stopping.is_set() or self.worker.locked():
                raise ValueError('Wait for the current Studio operation before editing saved Wi-Fi')
            if forget:
                if data != {}: raise ValueError('Unexpected saved Wi-Fi settings')
                return self.install_wifi_store.forget()
            return self.install_wifi_store.save(data)

    def requested_install_wifi(self, data, first_install):
        requested = data.get('wifi_setup', False)
        if type(requested) is not bool:
            raise ValueError('Installation Wi-Fi setup must be true or false')
        if requested and not first_install:
            raise ValueError('Automatic saved Wi-Fi setup is for First install; existing players keep their Wi-Fi on update')
        return self.install_wifi_store.get() if requested else None

    def finish_install_wifi(self, identity, saved_wifi):
        if saved_wifi is None: return None
        self.update(identity, stage='Firmware verified; configuring saved Wi-Fi over USB')
        self.log(identity, 'Firmware verified. Applying the saved Wi-Fi setup and creating a unique board pairing.\n')
        summary = dict(requested=True, configured=False, connected=False)
        try:
            status = self._provision_wifi(saved_wifi)
            wifi = status['wifi']
            summary['configured'] = bool(wifi.get('configured'))
            deadline = time.monotonic() + 20
            while not wifi.get('connected') and time.monotonic() < deadline:
                if self.stopping.wait(.5): break
                self._remember_wifi(self.bridge.snapshot())
                wifi = dict(self.last_wifi)
            summary.update(connected=bool(wifi.get('connected')), ip=wifi.get('ip') or '', device_id=wifi.get('device_id') or '')
            if not summary['connected'] or not summary['ip']:
                raise ValueError('Wi-Fi connection not confirmed')
            self.log(identity, 'Saved Wi-Fi connected and board paired.\n')
        except Exception:
            # Never put a serial/library exception or the credential-bearing
            # command into public jobs/logs. The firmware install already passed.
            summary['warning'] = 'Player firmware installed successfully, but Wi-Fi/pairing was not fully confirmed. Use Wi-Fi setup over USB to finish; reflashing is not needed.'
            self.log(identity, summary['warning'] + '\n')
        with self.lock:
            self.jobs[identity]['result']['wifi_setup'] = summary
        return summary

    def forget_wifi(self):
        with self.lock:
            if self.active_bridge is not self.bridge:
                raise ValueError('Connect over USB before forgetting Wi-Fi')
            if not self.worker.acquire(blocking=False): raise ValueError('Wait for the current build or upload')
        try:
            before = self.bridge.snapshot().get('device') or {}
            snapshot = self.bridge.forget_wifi()
            if before.get('device_id'): self.pairings.remove(before['device_id'])
            self._remember_wifi(snapshot)
            return self._wifi_response(live=True)
        finally: self.worker.release()

    def environment(self):
        from host.studio.device import idf_python
        try:
            idf_python()
            firmware_tools = True
        except RuntimeError:
            firmware_tools = False
        return dict(source='cycling74-minimal-export',
                    idf=(Path(os.environ.get('IDF_PATH', str(Path.home() / 'esp/esp-idf'))) / 'tools/idf.py').is_file(),
                    python_serial=importlib.util.find_spec('serial') is not None, firmware_tools=firmware_tools,
                    amoled_components=bool(self.components and self.components.is_dir()) or (ROOT / 'build/vendor-amoled').is_dir())

    def status(self):
        return dict(csrf=self.token, environment=self.environment(), busy=self.worker.locked())

    def job(self, identity):
        if not isinstance(identity, str) or not re.fullmatch(r'[0-9a-f]{32}', identity):
            raise ValueError('Invalid build identifier')
        with self.lock:
            if identity not in self.jobs:
                raise ValueError('This build is not available in the current Studio session; compile again')
            return json.loads(json.dumps({k:v for k,v in self.jobs[identity].items() if not k.startswith('_')}))

    def update(self, identity, **values):
        with self.lock:
            self.jobs[identity].update(values)

    def log(self, identity, text):
        with self.lock:
            row = self.jobs[identity]
            row['log'] = (row['log'] + text)[-200000:]

    def execute(self, identity, command, timeout=1200):
        self.log(identity, '\n' + ' '.join(str(s) for s in command[:2]) + '\n')
        with self.lock:
            if self.stopping.is_set():
                raise RuntimeError('Studio is shutting down')
            process = subprocess.Popen([str(s) for s in command], cwd=ROOT, env=dict(os.environ, PYTHONDONTWRITEBYTECODE='1'),
                                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors='replace', start_new_session=True)
            self.active_process = process
        expired = threading.Event()
        def stop():
            expired.set()
            kill_build_group(process)
        timer = threading.Timer(timeout, stop)
        timer.start()
        try:
            assert process.stdout
            output = ''
            for line in process.stdout:
                self.log(identity, line)
                output = (output + line)[-200000:]
            result = process.wait()
            if result or expired.is_set():
                raise RuntimeError('Build timed out' if expired.is_set() else 'Build failed; see compiler output below')
            return output
        finally:
            timer.cancel()
            kill_build_group(process)
            process.wait()
            process.stdout.close()
            with self.lock:
                if self.active_process is process:
                    self.active_process = None

    def close(self):
        self.stopping.set()
        with self.lock:
            process = self.active_process
            thread = self.job_thread
        if process is not None:
            kill_build_group(process)
            process.wait()
        # An in-progress flash finishes before releasing the process-wide
        # singleton lock. Interrupting a write halfway is not a safe shutdown.
        if thread is not None and thread is not threading.current_thread():
            thread.join()
        self.bridge.disconnect()
        if self.network_bridge: self.network_bridge.disconnect()

    def component_source(self):
        if self.components:
            return self.components
        # Reconstruct original collection names from our already pinned offline
        # cache. build_firmware.py independently verifies every tree before use.
        cached = ROOT / 'build/vendor-amoled'
        destination = PRIVATE / 'amoled-components'
        lock = json.loads((ROOT / 'firmware/dependencies.amoled.json').read_text())['components']
        for name in lock:
            normalized = name.split('__', 1)[1] if '__' in name and not name.startswith('waveshare__') else name
            source = cached / normalized
            if not source.is_dir():
                raise ValueError('AMOLED dependencies are missing. Start Studio with --components-from PATH to the pinned collection')
            target = destination / name
            if not target.exists():
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copytree(source, target)
        return destination

    def start_build(self, data):
        if self.stopping.is_set():
            raise ValueError('Studio is shutting down')
        settings = build_settings(data)
        environment = self.environment()
        if not environment['idf']:
            raise ValueError('Install ESP-IDF 5.5 before compiling the exported C++')
        with self.lock:
            if self.stopping.is_set():
                raise ValueError('Studio is shutting down')
            if not self.worker.acquire(blocking=False):
                raise ValueError('A build or upload is already running')
            identity = uuid.uuid4().hex
            self.jobs[identity] = dict(id=identity, state='queued', stage='Queued', log='', error=None, result=None,
                                       warnings=settings['warnings'],
                                       _settings=settings, _build=None)
            self.job_thread = threading.Thread(target=self.build, args=(identity, settings), daemon=True)
            self.job_thread.start()
        return self.job(identity)

    def build(self, identity, settings):
        directory = PRIVATE / identity
        try:
            directory.mkdir(parents=True, exist_ok=False)
            native_export.write(settings['export_files'], directory / 'export')
            for warning in settings['warnings']:
                self.log(identity,'Warning: '+warning+'\n')
            (directory / 'settings.json').write_bytes(encoded({k:v for k,v in settings.items() if k not in ('export_files', 'visual_patch')}))
            self.update(identity, state='building', stage='Preparing Max Minimal Export')
            command = [sys.executable, ROOT / 'host/compiler/prepare.py', '--export', directory / 'export',
                       '--out', directory / 'prepared', '--class-name', settings['class_name'], '--role', settings['role'],
                       '--numerical-profile', 'float32-strict', '--delay-storage', 'auto','--profile',settings['profile']]
            self.execute(identity, command)
            manifest = json.loads((directory / 'prepared/manifest.json').read_text())
            self.update(identity,warnings=manifest.get('runtime_warnings',[]))
            delay_storage = manifest.get('delay_storage')
            if delay_storage:
                self.log(identity, f"Delay storage: {len(delay_storage.get('converted', []))} ordinary ring(s) use Float32; "
                         f"{delay_storage.get('buffer_data_bytes_saved', 0)} buffer bytes saved. "
                         f"{len(delay_storage.get('retained_float64', []))} other/unrecognised buffer(s) retain Float64.\n")
            trial = manifest.get('float32_trial')
            parameter_count = manifest.get('parameter_count')
            if type(parameter_count) is not int or not 0 <= parameter_count <= 32:
                raise ValueError('The player supports at most 32 input parameters')
            self.update(identity, stage='Checking default patch on this computer')
            self.execute(identity, [sys.executable, ROOT / 'host/compiler/build.py', '--export', directory / 'prepared',
                                    '--build-dir', directory / 'native'])
            render = [directory / 'native/rnbo_render', '--output', directory / 'preflight.wav',
                      '--blocks', str(TRIAL_BLOCKS if trial else 4), '--warmup', '4', '--seed', '305419896',
                      '--arena-bytes', str(settings['arena_bytes'])]
            if trial: render += ['--float-output', directory / 'preflight.f32']
            output = self.execute(identity, render, timeout=60)
            preflight = json.loads(output.strip().splitlines()[-1])
            if any(type(preflight.get(key)) is not int or preflight[key] != 0
                   for key in ('errors', 'invalid_samples', 'late_platform_allocations')):
                raise ValueError('The default patch did not pass its native startup screen')
            (directory / 'preflight.json').write_bytes(encoded(preflight))
            self.log(identity, 'Native startup screen passed; this does not prove dynamic target allocation safety.\n')
            comparison = None
            self.update(identity, stage='Compiling board-independent audio module')
            self.execute(identity, [sys.executable, ROOT / 'host/compiler/build_module.py', '--export', directory / 'prepared',
                                   '--build-dir', directory / 'module', '--max-arena-bytes', str(settings['arena_bytes'])])
            description = json.loads((directory / 'prepared/description.json').read_text())
            visual = compile_layout(settings['visual_patch'], description, settings['title'])
            if len(encoded(visual)) > 60000:
                visual = compile_layout(None, description, settings['title'])
            result = player_package.build(directory / 'module', directory / 'patch.rnbopkg',
                                          settings['title'].encode('utf-8')[:63].decode('utf-8', 'ignore'), settings['initial_volume'], visual)
            parameters = [dict(index=p['index'], name=p.get('name', p['paramId']), min=p['minimum'], max=p['maximum'],
                               initial=p.get('initialValue', p['minimum'])) for p in description.get('parameters', [])]
            result.update(kind='package', title=settings['title'], board=settings['board'], parameters=parameters, sample_rate=settings['sample_rate'],profile=settings['profile'],
                          warnings=manifest.get('runtime_warnings',[]),
                          block_frames=256, package_bytes=result['bytes'], package_sha256=result['sha256'],
                          physical_inputs=result.get('metadata', {}).get('physical_inputs'),
                          touchscreen_inputs=result.get('metadata', {}).get('touchscreen_inputs'),
                          voice_pe_inputs=result.get('metadata', {}).get('voice_pe_inputs'),
                          delay_storage=delay_storage,
                          float32_trial=trial, trial_comparison=comparison, trial_report_available=bool(trial),
                          preflight_scope='native default startup screen; not target allocation proof',
                          visual=package_preview(visual))
            self.update(identity, state='ready', stage='Package ready to load', result=result, _build=directory / 'patch.rnbopkg')
        except Exception as error:
            self.log(identity, '\n' + str(error) + '\n')
            self.update(identity, state='failed', stage='Build failed', error=str(error))
        finally:
            self.worker.release()

    def import_package(self, data):
        name, text = data.get('name'), data.get('package_base64')
        if (not isinstance(name, str) or not name.lower().endswith('.rnbopkg') or len(name) > 160
                or not isinstance(text, str) or not 0 < len(text) <= 4 * ((MAX_PACKAGE + 2) // 3)):
            raise ValueError('Open a bounded .rnbopkg file')
        try:
            raw = base64.b64decode(text, validate=True)
        except (ValueError, binascii.Error) as error:
            raise ValueError('The package encoding is invalid') from error
        if not 128 <= len(raw) <= MAX_PACKAGE:
            raise ValueError('The package exceeds the v1 size limit or is truncated')
        package = player_package.parse(raw)
        if 'initial_volume' in data:
            volume = data['initial_volume']
            if type(volume) is not int or not 0 <= volume <= 100:
                raise ValueError('Startup volume must be a whole percentage from 0 to 100')
            if volume != package['metadata']['initial_volume']:
                package['metadata']['initial_volume'] = volume
                raw = player_package.create(package['elf'], package['metadata'], package['role'], package['arena_bytes'],
                                            sample_rate=package['sample_rate'],block_frames=package['block_frames'])
                package['package_sha256'] = player_package.digest(raw)
        with self.lock:
            if self.stopping.is_set():
                raise ValueError('Studio is shutting down')
            if not self.worker.acquire(blocking=False):
                raise ValueError('A build or upload is already running')
            try:
                identity = uuid.uuid4().hex
                directory = PRIVATE / identity
                directory.mkdir(parents=True, mode=0o700, exist_ok=False)
                path = directory / 'patch.rnbopkg'
                path.write_bytes(raw)
                path.chmod(0o400)
                result = dict(kind='package', origin='imported', title=package['metadata']['name'],
                    role='main', sample_rate=package['sample_rate'],block_frames=package['block_frames'],profile=package['profile'],arena_bytes=package['arena_bytes'],
                    initial_volume=package['metadata']['initial_volume'],
                    package_bytes=len(raw), package_sha256=package['package_sha256'], elf_sha256=package['elf_sha256'],
                    physical_inputs=package['metadata'].get('physical_inputs'),
                    touchscreen_inputs=package['metadata'].get('touchscreen_inputs'),
                    voice_pe_inputs=package['metadata'].get('voice_pe_inputs'),
                    float32_trial=package['metadata'].get('float32_trial'), trial_report_available=False,
                    preflight_scope='Saved package validated; native startup screen not rerun',
                    visual=package_preview(package['metadata'].get('visual')))
                self.jobs[identity] = dict(id=identity, state='ready', stage='Saved package ready to load',
                    log='Saved package envelope, hashes and zero-import ELF validated. No rebuild.\n',
                    error=None, result=result, _build=path, _settings={'board':'xiao', 'role':'main'})
            finally:
                self.worker.release()
        return self.job(identity)

    def start_upload(self, data):
        if self.stopping.is_set():
            raise ValueError('Studio is shutting down')
        identity = data.get('id')
        self.job(identity)
        with self.lock:
            row = self.jobs[identity]
            if data.get('transport', 'usb') not in ('usb', 'wifi'):
                raise ValueError('Choose USB or Wi-Fi')
            if data.get('transport') == 'wifi' and row.get('result', {}).get('kind') != 'package':
                raise ValueError('Player firmware installation requires USB')
            if row['state'] not in ('ready', 'done') or not row['_build']:
                raise ValueError('Compile the patch successfully before uploading')
            build = row['_build']; board = row['_settings']['board']
            if self.stopping.is_set():
                raise ValueError('Studio is shutting down')
            if not self.worker.acquire(blocking=False):
                raise ValueError('A build or upload is already running')
            stage = 'Connecting to Wi-Fi player' if data.get('transport') == 'wifi' else 'Checking USB board'
            self.update(identity, state='uploading', stage=stage, error=None, upload_warning=None)
            self.job_thread = threading.Thread(target=self.upload, args=(identity, build, board, data.get('port'), data if data.get('transport') == 'wifi' else None), daemon=True)
            self.job_thread.start()
        return self.job(identity)

    def upload(self, identity, build, board, port, network=None):
        try:
            package_job = self.jobs[identity].get('result', {}).get('kind') == 'package'
            def progress(message):
                self.log(identity, str(message) + '\n')
                if package_job or str(message).startswith('USB: '):
                    self.update(identity, stage=str(message))
            transport = self.bridge
            if network:
                progress('Connecting to Wi-Fi player')
                self.connect_wifi({'id':network.get('device_id'),'ip':network.get('ip')},during_upload=True)
                transport = self.active_bridge
            else:
                if self.network_bridge: self.network_bridge.disconnect()
                self.active_bridge = self.bridge
            warning = None
            if self.jobs[identity].get('result', {}).get('kind') == 'player':
                self.bridge.flash(build, board, port, progress, expected_kind='player')
                stage = 'Player installed'
            else:
                observed = transport.upload_package(build, port, progress, expected_sha256=self.jobs[identity]['result']['package_sha256'])
                warning = (observed or {}).get('upload_warning')
                stage = 'Package active'
                if warning:
                    stage += ' · ' + warning
                    progress('Warning: ' + warning)
                result = self.job(identity).get('result', {})
                if result.get('float32_trial'):
                    check = trial_device_check(observed)
                    self.record_trial_device(identity, build, check)
                    self.log(identity, 'Trial runtime smoke recorded; outputs remain unverified.\n')
            self.update(identity, state='done', stage=stage, upload_warning=warning)
        except Exception as error:
            self.log(identity, '\n' + str(error) + '\n')
            if self.job(identity).get('result', {}).get('float32_trial'):
                match = re.search(r'Candidate uses (\d+)us per callback', str(error))
                self.record_trial_device(identity, build, dict(qualification='unverified',
                    scope='package upload/admission failed; no successful running-output claim',
                    error=str(error), startup_render_us=int(match[1]) if match else None,
                    promotes_reviewed_catalog=False))
            # Keep a successful compiler artifact available for retry/download.
            self.update(identity, state='ready', stage='Upload failed — ready to retry', error=str(error))
        finally:
            self.worker.release()

    def record_trial_device(self, identity, build, check):
        result = self.job(identity).get('result', {})
        result['trial_device_check'] = check
        self.update(identity, result=result)
        report = build.parent / 'trial-review.json'
        try:
            if result.get('trial_report_available') and report.is_file() and not report.is_symlink():
                review = json.loads(report.read_bytes());review['hardware_check'] = check
                report.write_bytes(encoded(review))
        except (OSError, ValueError) as error:
            # A report-storage error must not describe a committed, healthy
            # package as an upload failure. Keep the observation in the job.
            self.log(identity, 'Runtime observation is in this job; trial report could not be updated: ' + str(error) + '\n')

    def import_firmware(self, data):
        name, text = data.get('name'), data.get('firmware_base64')
        if (set(data) != {'name', 'firmware_base64'} or not isinstance(name, str)
                or not name.lower().endswith('.zip') or len(name) > 160 or not isinstance(text, str)
                or not 0 < len(text) <= 4 * ((firmware.MAX_ZIP + 2) // 3)):
            raise ValueError('Choose an RNBO player firmware ZIP up to 4 MiB')
        try:
            raw = base64.b64decode(text, validate=True)
        except (ValueError, binascii.Error) as error:
            raise ValueError('Invalid firmware encoding') from error
        with self.lock:
            if self.stopping.is_set():
                raise ValueError('Studio is shutting down')
            if not self.worker.acquire(blocking=False):
                raise ValueError('A build or upload is already running')
            try:
                identity = uuid.uuid4().hex
                directory = PRIVATE / 'firmware' / identity
                checked = firmware.stage(raw, directory)
                value = checked['report']
                public = dict(id=identity, name=Path(name.replace('\\', '/')).name, board=value['board'],
                    sample_rate=value['sample_rate'],block_frames=value['block_frames'],
                    application_bytes=value['files']['application.bin']['bytes'],
                    firmware_elf_sha256=value['firmware_elf_sha256'], usb_midi_host=value['usb_midi_host'],
                    first_install_available=checked['bootloader'] is not None)
                self.firmwares[identity] = dict(public=public, directory=directory,
                    manifest_sha256=checked['report_sha256'])
                return public
            finally:
                self.worker.release()

    def inspect_dual(self, data):
        if set(data) != {'port'} or not isinstance(data['port'], str):
            raise ValueError('Choose one USB device to inspect')
        with self.lock:
            if self.stopping.is_set() or not self.worker.acquire(blocking=False):
                raise ValueError('Studio is busy; wait before inspecting the pair')
        try:
            return self.paired_xiao.inspect(data['port'])
        finally:
            self.worker.release()

    def start_dual(self, data):
        action = data.get('action')
        if action == 'update': backup = backup_requested(data)
        allowed = {'inspection', 'port', 'action', 'rate'}
        if action == 'update': allowed.add('app_sha256')
        if action == 'upload': allowed.add('job_id')
        supplied = set(data) - ({'backup'} if action == 'update' else set())
        if (action not in ('rnbo','synthdef','update','upload') or supplied != allowed
                or type(data.get('rate')) is not int or data['rate'] not in (16000,44100)
                or not all(isinstance(data.get(k), str) and 0 < len(data[k]) <= 256
                           for k in ('inspection','port'))):
            raise ValueError('Inspect one XIAO pair and choose a supported action')
        values = {}
        if action == 'update':
            options = self.paired_xiao.options(data['rate'])
            if not options.get('available'):
                raise ValueError(options.get('reason', 'Build the matching pair first'))
            if data['app_sha256'] != options['app_sha256']:
                raise ValueError('The reviewed RNBO build changed; refresh before updating')
            values.update(app_sha256=data['app_sha256'], backup=backup)
        elif action == 'upload':
            package = self.artifact(data['job_id'])
            parsed = player_package.parse(package.read_bytes())
            if parsed['sample_rate'] != data['rate'] or parsed['block_frames'] != 256:
                raise ValueError('Compile a genuine package at the selected pair rate / 256 frames before selecting RNBO')
            if any(k in parsed['metadata'] for k in ('voice_pe_inputs','voice_pe_leds','touchscreen_inputs')):
                raise ValueError('This package requires a different board; no runtime switch attempted')
            values.update(package=str(package), package_sha256=parsed['package_sha256'])
        with self.lock:
            if self.stopping.is_set() or not self.worker.acquire(blocking=False):
                raise ValueError('Studio is busy; wait before changing the pair')
            identity = uuid.uuid4().hex
            stage = {'rnbo':'Selecting RNBO', 'synthdef':'Selecting SuperCollider',
                     'update':'Updating the RNBO slot with protected-region verification',
                     'upload':'Selecting RNBO and loading the Main package'}[action]
            self.jobs[identity] = dict(id=identity, state='uploading', stage=stage, log=stage+'\n',
                error=None, result=dict(kind='dual-runtime', action=action), _build=None, _settings={'board':'xiao'})
            self.job_thread = threading.Thread(target=self.run_dual,
                args=(identity, data, values), daemon=True)
            self.job_thread.start()
        return self.job(identity)

    def run_dual(self, identity, data, values):
        try:
            if self.network_bridge: self.network_bridge.disconnect()
            self.active_bridge = self.bridge
            result = self.paired_xiao.perform(data['inspection'], data['port'], data['action'], rate=data['rate'], **values)
            self.update(identity, state='done', stage='Paired operation verified',
                        result=dict(kind='dual-runtime', action=data['action'], **result))
        except Exception as error:
            self.log(identity, str(error)+'\n')
            self.update(identity, state='failed', stage='Paired operation stopped; inspect before retrying', error=str(error))
        finally:
            self.worker.release()

    def select_current_firmware(self, data):
        if (set(data) != {'id', 'sha256'} or type(data.get('id')) is not str
                or data['id'] not in firmware.CURRENT_BUILDS or type(data.get('sha256')) is not str
                or not firmware.HASH.fullmatch(data['sha256'])):
            raise ValueError('Choose one current player firmware from the list')
        with self.lock:
            if self.stopping.is_set():
                raise ValueError('Studio is shutting down')
            if self.worker.locked():
                raise ValueError('A build or upload is already running')
        raw, row = firmware.current_bundle(data['id'])
        if row['sha256'] != data['sha256']:
            raise ValueError('Current firmware changed; refresh the firmware list and select it again')
        return self.import_firmware(dict(name=data['id'] + '-current-player.zip', firmware_base64=base64.b64encode(raw).decode()))

    def start_firmware_upload(self, data):
        identity, port = data.get('id'), data.get('port')
        first_install = first_install_requested(data)
        backup = backup_requested(data)
        if (not {'id','port'} <= set(data) <= {'id','port','mode','erase_confirmed','backup','wifi_setup'} or not isinstance(identity, str)
                or not re.fullmatch(r'[0-9a-f]{32}', identity) or not isinstance(port, str)
                or not 0 < len(port) <= 256 or any(ord(c) < 32 for c in port)):
            raise ValueError('Choose a firmware ZIP and one USB device')
        with self.lock:
            if self.stopping.is_set():
                raise ValueError('Studio is shutting down')
            if identity not in self.firmwares:
                raise ValueError('Open the firmware ZIP again; it is not in this Studio session')
            item = self.firmwares[identity]
            checked = firmware.verify_staged(item['directory'], item['public']['board'])
            if first_install and checked['bootloader'] is None:
                raise ValueError('Choose a full firmware ZIP including its bootloader for first install')
            if checked['report_sha256'] != item['manifest_sha256']:
                raise ValueError('Firmware changed after opening; open the original ZIP again')
            saved_wifi = self.requested_install_wifi(data, first_install)
            if not self.worker.acquire(blocking=False):
                raise ValueError('A build or upload is already running')
            job_id = uuid.uuid4().hex
            board = item['public']['board']
            self.jobs[job_id] = dict(id=job_id, state='uploading', stage='Checking USB board', log='', error=None,
                result=dict(kind='player', origin='firmware-file', board=board, first_install=first_install, backup_requested=backup),
                _build=None, _settings={'board': board})
            self.job_thread = threading.Thread(target=self.upload_firmware,
                args=(job_id, item['directory'], board, port, item['manifest_sha256'], first_install, backup, saved_wifi), daemon=True)
            self.job_thread.start()
        return self.job(job_id)

    def upload_firmware(self, identity, directory, board, port, manifest_sha256, first_install=False, backup=False, saved_wifi=None):
        try:
            if self.network_bridge:
                self.network_bridge.disconnect()
            self.active_bridge = self.bridge
            def progress(value):
                self.log(identity, str(value) + '\n')
                self.update(identity, stage=str(value))
            self.bridge.flash_bundle(directory, board, port, progress, expected_manifest_sha256=manifest_sha256,
                first_install=first_install, backup=backup)
            wifi = self.finish_install_wifi(identity, saved_wifi)
            self.update(identity, state='done', stage='Player installed; Wi-Fi setup needs attention' if wifi and wifi.get('warning') else 'Player firmware verified and running')
        except Exception as error:
            self.log(identity, str(error) + '\n')
            self.update(identity, state='failed', stage='Firmware upload failed', error=str(error))
        finally:
            self.worker.release()

    def start_install(self, data):
        first_install = first_install_requested(data)
        backup = backup_requested(data)
        if set(data) - {'board','port','mode','erase_confirmed','backup','wifi_setup'}:
            raise ValueError('Unexpected player installation settings')
        if first_install and (not isinstance(data.get('port'),str) or not 0 < len(data['port']) <= 256
                or any(ord(c)<32 for c in data['port'])):
            raise ValueError('Choose one USB device before first install')
        board = data.get('board')
        if board not in ('xiao', 'amoled'):
            raise ValueError('Choose a board for player installation')
        if not self.environment()['idf']:
            raise ValueError('Install ESP-IDF before installing the player')
        with self.lock:
            if self.stopping.is_set():
                raise ValueError('Studio is shutting down')
            saved_wifi = self.requested_install_wifi(data, first_install)
            if not self.worker.acquire(blocking=False):
                raise ValueError('A build or upload is already running')
            identity = uuid.uuid4().hex
            self.jobs[identity] = dict(id=identity, state='building', stage='Building stable player', log='', error=None,
                result=None, _settings={'board': board}, _build=None)
            self.job_thread = threading.Thread(target=self.install, args=(identity, board, data.get('port'), first_install, backup, saved_wifi), daemon=True)
            self.job_thread.start()
        return self.job(identity)

    def install(self, identity, board, port, first_install=False, backup=False, saved_wifi=None):
        try:
            # The fixed build tool verifies pinned sources and incrementally
            # rebuilds if they changed. Never trust a cached report alone.
            command = [sys.executable, ROOT / 'tools/build_firmware.py', board, '--player', '--variant', 'player-v1']
            if board == 'amoled':
                command += ['--components-from', self.component_source()]
            self.execute(identity, command)
            build = ROOT / 'build' / ('firmware-' + board + '-player-player-v1')
            from tools.run_hardware_test import artifacts
            checked = artifacts(build, board)
            if checked['report'].get('player') is not True:
                raise ValueError('The build is not a stable player')
            self.update(identity, _build=build, result=dict(kind='player', board=board, first_install=first_install, backup_requested=backup), state='uploading',
                        stage='Installing stable player')
            if self.network_bridge: self.network_bridge.disconnect()
            self.active_bridge = self.bridge
            if first_install:
                directory = PRIVATE / 'firmware' / uuid.uuid4().hex
                staged = firmware.stage(firmware.create(build, board), directory)
                self.bridge.flash_bundle(directory, board, port, lambda text: self.log(identity, str(text) + '\n'),
                    expected_manifest_sha256=staged['report_sha256'], first_install=True, backup=backup)
            else:
                self.bridge.flash(build, board, port, lambda text: self.log(identity, str(text) + '\n'), expected_kind='player', backup=backup)
            wifi = self.finish_install_wifi(identity, saved_wifi)
            self.update(identity, state='done', stage='Player installed; Wi-Fi setup needs attention' if wifi and wifi.get('warning') else 'Stable player installed')
        except Exception as error:
            self.log(identity, '\n' + str(error) + '\n')
            self.update(identity, state='failed', stage='Player installation failed', error=str(error))
        finally:
            self.worker.release()

    def artifact(self, identity):
        self.job(identity)
        with self.lock:
            row = self.jobs[identity]
            if not row['_build'] or row.get('result', {}).get('kind') != 'package':
                raise ValueError('No completed patch package is available')
            path = row['_build']
            expected = row['result']['package_sha256']
        raw = path.read_bytes()
        if player_package.digest(raw) != expected:
            raise ValueError('The package changed after compilation')
        player_package.parse(raw)
        return path

    def trial_report(self, identity):
        job = self.job(identity)
        if not job.get('result', {}).get('trial_report_available'):
            raise ValueError('No detailed trial report is stored in this Studio session; imported packages carry the audit identity only')
        with self.lock:
            directory = self.jobs[identity]['_build'].parent
        path = directory / 'trial-review.json'
        if path.is_symlink() or not path.is_file() or path.stat().st_size > 8 * 1024 * 1024:
            raise ValueError('Trial report is missing, linked or oversized')
        review = json.loads(path.read_bytes())
        audit = directory / 'prepared/float32-trial-audit.json'
        expected = job['result']['float32_trial']['audit_sha256']
        if (hashlib.sha256(audit.read_bytes()).hexdigest() != expected
                or review.get('transform_audit_sha256') != expected
                or review.get('transform') != json.loads(audit.read_bytes())):
            raise ValueError('Trial report does not match the package audit')
        return review


class Handler(BaseHTTPRequestHandler):
    server_version = 'RNBOStudio/1'
    def setup(self):
        super().setup()
        self.connection.settimeout(10)

    def log_message(self, *_args):
        pass

    def send(self, status, data, content_type='application/json'):
        raw = encoded(data) if content_type == 'application/json' else data
        self.send_response(status)
        self.send_header('Content-Type', content_type)
        self.send_header('Content-Length', str(len(raw)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Content-Security-Policy', "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'")
        self.end_headers()
        self.wfile.write(raw)

    def allowed(self, mutation=False):
        expected = {f'127.0.0.1:{self.server.server_port}', f'localhost:{self.server.server_port}'}
        host = self.headers.get('Host', '')
        if host not in expected:
            raise ValueError('Studio is available only through its local address')
        origin = self.headers.get('Origin')
        if origin and origin not in {'http://' + h for h in expected}:
            raise ValueError('Cross-site requests are not allowed')
        if mutation:
            if self.server.studio.stopping.is_set():
                raise ValueError('Studio is shutting down')
            if not secrets.compare_digest(self.headers.get('X-Studio-Token', '').encode('utf-8'), self.server.studio.token.encode('utf-8')):
                raise ValueError('Refresh Studio before sending this request')

    def do_GET(self):
        try:
            self.allowed()
            url = urlsplit(self.path)
            query = parse_qs(url.query)
            studio = self.server.studio
            if url.path == '/api/status': self.send(200, studio.status())
            elif url.path == '/api/devices': self.send(200, {'devices':studio.scan_devices()})
            elif url.path == '/api/device': self.send(200, studio.device_snapshot())
            elif url.path == '/api/wifi': self.send(200, studio.wifi_status())
            elif url.path == '/api/nodes/options': self.send(200, studio.node_options())
            elif url.path == '/api/install-wifi': self.send(200, studio.install_wifi_store.public())
            elif url.path == '/api/firmware/options': self.send(200, {'firmwares':firmware.current_options()})
            elif url.path == '/api/dual/options': self.send(200, self.server.studio.paired_xiao.options(int(query.get('rate',['16000'])[0])))
            elif url.path == '/api/job': self.send(200, {'job':studio.job(query.get('id', [''])[0])})
            elif url.path == '/api/trial-report': self.send(200, studio.trial_report(query.get('id', [''])[0]))
            elif url.path == '/api/example': self.send(200, {'guidance':native_export.GUIDANCE})
            elif url.path == '/api/artifact':
                path = studio.artifact(query.get('id', [''])[0])
                self.send(200, path.read_bytes(), 'application/octet-stream')
            elif url.path in ('/', '/app.js', '/style.css'):
                name = 'index.html' if url.path == '/' else url.path[1:]
                mime = {'index.html':'text/html; charset=utf-8', 'app.js':'text/javascript; charset=utf-8', 'style.css':'text/css; charset=utf-8'}[name]
                self.send(200, (WEB / name).read_bytes(), mime)
            else: self.send(404, {'error':'Not found'})
        except (ValueError, OSError, RuntimeError, RecursionError) as error:
            self.send(400, {'error':str(error)})

    def do_POST(self):
        try:
            self.allowed(mutation=True)
            if self.headers.get('Content-Type', '').split(';')[0] != 'application/json':
                raise ValueError('Expected a JSON request')
            length = int(self.headers.get('Content-Length', '0'))
            if not 0 < length <= MAX_BODY:
                raise ValueError('Request is empty or too large')
            data = json.loads(self.rfile.read(length))
            if not isinstance(data, dict):
                raise ValueError('Expected request fields')
            studio = self.server.studio
            if self.path == '/api/build': self.send(202, {'job':studio.start_build(data)})
            elif self.path == '/api/import-package': self.send(200, {'job':studio.import_package(data)})
            elif self.path == '/api/install-player': self.send(202, {'job':studio.start_install(data)})
            elif self.path == '/api/firmware/import': self.send(200, {'firmware':studio.import_firmware(data)})
            elif self.path == '/api/firmware/select': self.send(200, {'firmware':studio.select_current_firmware(data)})
            elif self.path == '/api/firmware/upload': self.send(202, {'job':studio.start_firmware_upload(data)})
            elif self.path == '/api/dual/inspect': self.send(200, studio.inspect_dual(data))
            elif self.path == '/api/dual/action': self.send(202, {'job':studio.start_dual(data)})
            elif self.path == '/api/upload': self.send(202, {'job':studio.start_upload(data)})
            elif self.path == '/api/connect': self.send(200, studio.connect_usb(data.get('port')))
            elif self.path == '/api/wifi/scan': self.send(200, studio.scan_wifi())
            elif self.path == '/api/wifi/setup': self.send(200, studio.setup_wifi(data))
            elif self.path == '/api/wifi/forget': self.send(200, studio.forget_wifi())
            elif self.path == '/api/wifi/unpair': self.send(200, studio.unpair_wifi(data))
            elif self.path == '/api/wifi/connect': self.send(200, studio.connect_wifi(data))
            elif self.path == '/api/nodes/scan': self.send(200, studio.control_nodes(data, scan=True))
            elif self.path == '/api/nodes/volume': self.send(200, studio.control_nodes(data))
            elif self.path == '/api/nodes/restart': self.send(200, studio.control_nodes(data,restart=True))
            elif self.path == '/api/nodes/volume-one': self.send(200, studio.control_node_volume(data))
            elif self.path == '/api/install-wifi/save': self.send(200, studio.save_install_wifi(data))
            elif self.path == '/api/install-wifi/forget': self.send(200, studio.save_install_wifi(data, forget=True))
            elif self.path == '/api/disconnect':
                studio.active_bridge.disconnect(); self.send(200, {'device':None, 'parameters':[]})
            elif self.path == '/api/control': self.send(200, studio.control_device(data))
            elif self.path == '/api/midi/configure': self.send(200, studio.configure_midi(data))
            else: self.send(404, {'error':'Not found'})
        except (ValueError, OSError, RuntimeError, RecursionError) as error:
            self.send(400, {'error':str(error)})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', type=int, default=8788)
    parser.add_argument('--components-from', type=Path)
    args = parser.parse_args()
    PRIVATE.mkdir(parents=True, exist_ok=True)
    # Prevent two studios racing for the same compiler cache and USB port.
    import fcntl
    lockfile = (PRIVATE / 'server.lock').open('a')
    try:
        fcntl.flock(lockfile, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        parser.error('RNBO Studio is already running')
    server = ThreadingHTTPServer(('127.0.0.1', args.port), Handler)
    server.daemon_threads = False
    server.studio = Studio(args.components_from)
    exit_signals = [signal.SIGINT, signal.SIGTERM]
    if hasattr(signal, 'SIGHUP'):
        exit_signals.append(signal.SIGHUP)
    def request_exit(_signum, _frame):
        raise KeyboardInterrupt
    for exit_signal in exit_signals:
        signal.signal(exit_signal, request_exit)
    print(f'RNBO ESP32 Studio: http://127.0.0.1:{server.server_port}', flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        for exit_signal in exit_signals:
            signal.signal(exit_signal, signal.SIG_IGN)
        server.studio.stopping.set()
        server.server_close()
        server.studio.close()
        lockfile.close()

if __name__ == '__main__':
    main()
