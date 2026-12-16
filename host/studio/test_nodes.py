# SPDX-License-Identifier: MIT
"""Discovery, pinned batches and real authenticated framing; no LAN/USB access."""
import json
from pathlib import Path
import socket
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from host.studio import nodes as n
from test_network import Peer, RECORD
from test_server import s, FakeBridge


def info(volume=50, **values):
    return dict(runtime='rnbo-esp32s3-player', api_version=1, volume=volume,
                firmware_elf_sha256='a'*64, paused=True, maintenance=False, generation=1, **values)


class DiscoveryTests(unittest.TestCase):
    def test_only_small_private_ipv4_subnets_are_accepted(self):
        self.assertEqual(str(n.subnet('192.168.1.39/24')), '192.168.1.0/24')
        for value in ('8.8.8.0/24', '127.0.0.0/24', '10.0.0.0/8', '192.168.0.0/23', '::1', {}, None):
            with self.subTest(value=value), self.assertRaises(ValueError): n.subnet(value)

    def test_local_subnet_suggestions_use_no_network_queries(self):
        rows=[dict(ip='192.168.2.3'), dict(ip='10.10.1.2')]
        with patch.object(n.shutil,'which',side_effect=lambda name: '/sbin/ifconfig' if name=='ifconfig' else None), \
             patch.object(n.subprocess,'run',return_value=SimpleNamespace(stdout='inet 127.0.0.1\ninet 192.168.2.8 netmask x\n')):
            self.assertEqual(n.network_options(rows),dict(subnets=['192.168.2.0/24','10.10.1.0/24'], default='192.168.2.0/24'))

    def test_greeting_scan_sends_no_commands_and_closes_every_socket(self):
        good=dict(protocol='rnbo-wifi-v1',nonce='a'*64,device_id=RECORD['id'])
        for raw, expected in ((json.dumps(good).encode()+b'\n', RECORD['id']),
                              (b'{"protocol":"other"}\n',None), (b'x'*512,None), (b'{}',None)):
            link=Mock(); chunks=[raw,b''];link.recv.side_effect=lambda count:chunks.pop(0)
            with patch.object(n.socket,'create_connection',return_value=link):
                self.assertEqual(n.probe(RECORD['ip']),expected)
            link.sendall.assert_not_called();link.close.assert_called_once()
        link=Mock();link.recv.side_effect=socket.timeout()
        with patch.object(n.socket,'create_connection',return_value=link):self.assertIsNone(n.probe(RECORD['ip']))
        link.close.assert_called_once()


class ClientTests(unittest.TestCase):
    def client(self, **changes):
        self.peer=Peer(**changes)
        original=n.net.AuthenticatedSocketStream
        with patch.object(n.net,'AuthenticatedSocketStream',side_effect=lambda record:original(record,
                socket_factory=lambda *a,**kw:self.peer, clock=self.peer.clock.time)):
            return n.NodeClient(RECORD)

    def test_real_authenticated_volume_has_ack_and_readback_and_keeps_pause(self):
        client=self.client();firmware=client.info()['firmware_elf_sha256']
        self.assertEqual(client.volume(13,firmware),13)
        self.assertTrue(self.peer.player.paused)
        self.assertEqual(self.peer.player.commands.count('player-volume 13'),1)
        self.assertFalse(any('resume' in c or 'begin' in c for c in self.peer.player.commands))
        client.close();self.assertTrue(self.peer.closed)

    def test_signed_restart_preserves_volume_and_explicitly_starts_playback(self):
        client=self.client();self.peer.player.restart_version=1;self.peer.player.volume=3
        self.peer.player.main={'package_sha256':'b'*64,'parameters':[]};self.peer.player.generation=7
        result=client.restart('a'*64)
        self.assertTrue(result['confirmed']);self.assertEqual(result['generation'],8)
        self.assertEqual(result['volume'],3);self.assertFalse(self.peer.player.paused)
        self.assertEqual(self.peer.player.commands.count('player-restart 7 '+'b'*64),1)
        self.assertFalse(any('begin' in c or 'commit' in c for c in self.peer.player.commands))
        client.close()

    def test_lost_restart_reply_is_not_retried(self):
        client=self.client();self.peer.player.restart_version=1
        self.peer.player.main={'package_sha256':'b'*64,'parameters':[]};self.peer.player.generation=7
        self.peer.timeout_command='player-restart 7 '+'b'*64
        with self.assertRaises(n.net.DeviceError):client.restart('a'*64)
        self.assertEqual(self.peer.player.generation,8)
        self.assertEqual(self.peer.player.commands.count(self.peer.timeout_command),1)

    def test_restart_rejects_old_capability_and_bad_ack_or_readback(self):
        base=info(patch_restart_version=1,main={'package_sha256':'b'*64})
        for cap in (None,True,0,2):
            request=Mock(return_value=dict(base,patch_restart_version=cap))
            with self.assertRaises(n.net.DeviceError):n.restart_patch(request,'a'*64)
            self.assertEqual(request.call_count,1)
        ack=dict(restarted=True,generation=2,package_sha256='b'*64)
        for response in (dict(ack,generation=3),dict(ack,restarted=False)):
            request=Mock(side_effect=[base,response])
            with self.assertRaises(n.net.DeviceError):n.restart_patch(request,'a'*64)
            self.assertEqual(request.call_count,2)
        request=Mock(side_effect=[base,ack,dict(base,generation=2,paused=False,volume=99)])
        with self.assertRaises(n.net.DeviceError):n.restart_patch(request,'a'*64)

    def test_lost_ack_is_not_retried_and_cannot_claim_confirmation(self):
        client=self.client();self.peer.timeout_command='player-volume 13'
        with self.assertRaises(n.net.DeviceError):client.volume(13,'a'*64)
        self.assertEqual(self.peer.player.volume,13)
        self.assertEqual(self.peer.player.commands.count('player-volume 13'),1)
        self.assertTrue(self.peer.closed)

    def test_same_volume_is_read_only_and_changed_firmware_never_mutates(self):
        client=self.client();self.assertEqual(client.volume(50,'a'*64),50)
        with self.assertRaises(n.net.DeviceError):client.volume(3,'b'*64)
        self.assertTrue(all(c=='player-info' for c in self.peer.player.commands));client.close()

    def test_invalid_volume_cannot_send_commands(self):
        request=Mock()
        for value in (True, -1, 101, 3.5, '3', None):
            with self.assertRaises(ValueError):n.set_volume(request,value,'a'*64)
        request.assert_not_called()

    def test_bad_ack_and_readback_are_not_success(self):
        request=Mock(side_effect=[info(),dict(accepted=True,volume=True)])
        with self.assertRaises(n.net.DeviceError):n.set_volume(request,1,'a'*64)
        self.assertEqual(request.call_count,2)
        clock=iter((0,3))
        request=Mock(side_effect=[info(),dict(accepted=True,volume=3),info()])
        with self.assertRaisesRegex(n.net.DeviceError,'readback'):
            n.set_volume(request,3,'a'*64,clock=lambda:next(clock),sleep=lambda _:None)
        self.assertEqual([c.args[0] for c in request.call_args_list].count('player-volume 3'),1)

    def test_existing_network_bridge_reuses_authenticated_socket(self):
        peer=Peer();factory=Mock(return_value=peer)
        bridge=n.net.NetworkBridge(RECORD,socket_factory=factory,clock=peer.clock.time,sleep=peer.clock.sleep)
        bridge.connect_network()
        self.assertEqual(bridge.node_identity(),dict(id=RECORD['id'],ip=RECORD['ip']))
        self.assertEqual(bridge.node_info()['volume'],50)
        self.assertEqual(bridge.node_volume(7,'a'*64),7)
        self.assertTrue(peer.player.paused);factory.assert_called_once()
        bridge.disconnect();self.assertIsNone(bridge.node_identity())


class SingleNodeTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.store=n.net.PairingStore(Path(self.temp.name)/'pairings.json');self.store.put(RECORD)

    def test_explicit_target_no_scan_and_active_session_is_reused(self):
        factory=Mock(side_effect=AssertionError('must reuse active session'))
        discover=Mock(side_effect=AssertionError('must not scan'))
        fleet=n.NetworkNodes(self.store,client=factory,discover=discover)
        active=dict(id=RECORD['id'],ip=RECORD['ip'],info=Mock(return_value=info()),volume=Mock(return_value=0))
        result=fleet.volume_one(RECORD['id'],0,active)
        self.assertEqual(result,dict(id=RECORD['id'],ip=RECORD['ip'],volume=0,confirmed=True))
        active['volume'].assert_called_once_with(0,'a'*64)
        self.assertNotIn(RECORD['keyhex'],json.dumps(result));factory.assert_not_called();discover.assert_not_called()

    def test_real_signed_commands_target_only_one_node_and_keep_pause(self):
        peer=Peer();original=n.net.AuthenticatedSocketStream
        with patch.object(n.net,'AuthenticatedSocketStream',side_effect=lambda record:original(record,
                socket_factory=lambda *a,**kw:peer,clock=peer.clock.time)):
            fleet=n.NetworkNodes(self.store)
            result=fleet.volume_one(RECORD['id'],25)
        self.assertTrue(result['confirmed']);self.assertEqual(result['volume'],25)
        self.assertTrue(peer.player.paused);self.assertTrue(peer.closed)
        self.assertEqual(peer.player.commands.count('player-volume 25'),1)
        self.assertTrue(all(c=='player-info'or c=='player-volume 25'for c in peer.player.commands))

    def test_lost_reply_is_not_retried_and_client_closes(self):
        peer=Peer(timeout_command='player-volume 25');original=n.net.AuthenticatedSocketStream
        with patch.object(n.net,'AuthenticatedSocketStream',side_effect=lambda record:original(record,
                socket_factory=lambda *a,**kw:peer,clock=peer.clock.time)):
            with self.assertRaises(n.net.DeviceError)as raised:n.NetworkNodes(self.store).volume_one(RECORD['id'],25)
        self.assertNotIn(RECORD['keyhex'],str(raised.exception));self.assertTrue(peer.closed)
        self.assertEqual(peer.player.commands.count('player-volume 25'),1)

    def test_bad_targets_or_values_never_contact_nodes(self):
        factory=Mock();fleet=n.NetworkNodes(self.store,client=factory)
        for identity,value in ((None,25),('../bad',25),('0'*12,25),(RECORD['id'],True),
                (RECORD['id'],-1),(RECORD['id'],101),(RECORD['id'],.5),(RECORD['id'],'25')):
            with self.subTest(identity=identity,value=value),self.assertRaises((ValueError,n.net.DeviceError)):
                fleet.volume_one(identity,value)
        self.store.put(dict(RECORD,ip=''))
        with self.assertRaises(ValueError):fleet.volume_one(RECORD['id'],25)
        factory.assert_not_called()

    def test_other_active_session_is_untouched_and_maintenance_is_rejected(self):
        node=Mock();node.info.return_value=dict(info(),maintenance=True)
        fleet=n.NetworkNodes(self.store,client=Mock(return_value=node))
        active=dict(id='001122334466',ip='192.168.1.9',info=Mock(),volume=Mock())
        with self.assertRaisesRegex(n.net.DeviceError,'changing'):fleet.volume_one(RECORD['id'],25,active)
        node.volume.assert_not_called();node.close.assert_called_once();active['info'].assert_not_called();active['volume'].assert_not_called()


class BatchTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.store=n.net.PairingStore(Path(self.temp.name)/'pairings.json')
        self.first=dict(RECORD,ip='192.168.1.1')
        self.second=dict(RECORD,id='001122334466',ip='192.168.1.2',label='Other player')
        self.store.put(self.first);self.store.put(self.second)
        self.found={self.first['ip']:self.first['id'],self.second['ip']:self.second['id'],'192.168.1.3':'001122334477'}
        self.clients=[];self.fail=set();self.clock=0;self.restartable={self.first['id'],self.second['id']}
        outer=self
        class Client:
            def __init__(self,record):self.record=record;self.closed=False;self.commands=[];outer.clients.append(self)
            def info(self):return info(patch_restart_version=1 if self.record['id'] in outer.restartable else 0,main={'package_sha256':'b'*64})
            def restart(self,firmware):
                self.commands.append(('restart',firmware))
                if self.record['id'] in outer.fail:raise n.net.DeviceError('reply lost')
                return dict(confirmed=True,volume=50,generation=2,package_sha256='b'*64)
            def volume(self,value,firmware):
                self.commands.append((value,firmware))
                if self.record['id'] in outer.fail:raise n.net.DeviceError('private diagnostic '+self.record['keyhex'])
                return value
            def close(self):self.closed=True
        self.discovery=Mock(side_effect=lambda address:self.found.get(address))
        self.fleet=n.NetworkNodes(self.store,discover=self.discovery,client=Client,clock=lambda:self.clock)

    def scan(self,active=None):return self.fleet.scan('192.168.1.0/29',active)

    def test_global_restart_only_targets_capable_nodes_and_reports_partial_failure(self):
        self.restartable.remove(self.second['id'])
        review=self.scan();self.assertEqual(review['restartable'],1)
        response=self.fleet.restart(review['scan'])
        self.assertEqual((response['confirmed'],response['attempted'],response['skipped']),(1,1,2))
        self.assertEqual(sum(c.commands.count(('restart','a'*64)) for c in self.clients),1)
        with self.assertRaises(ValueError):self.fleet.restart(review['scan'])
        self.restartable.add(self.second['id']);self.fail.add(self.second['id'])
        review=self.scan();response=self.fleet.restart(review['scan'])
        self.assertEqual((response['confirmed'],response['attempted']),(1,2));self.assertIsNone(response['scan'])
        self.assertTrue(all(c.closed for c in self.clients))

    def test_global_restart_reuses_selected_network_connection(self):
        result=dict(confirmed=True,volume=7,generation=2,package_sha256='b'*64)
        active=dict(id=self.first['id'],ip=self.first['ip'],
            info=Mock(return_value=info(patch_restart_version=1,main={'package_sha256':'b'*64})),restart=Mock(return_value=result))
        review=self.scan(active);response=self.fleet.restart(review['scan'],active)
        active['restart'].assert_called_once_with('a'*64)
        self.assertEqual(response['confirmed'],2)

    def test_scan_is_read_only_and_only_paired_nodes_can_be_changed(self):
        review=self.scan();self.assertEqual(review['controllable'],2)
        self.assertEqual(len(review['nodes']),3)
        self.assertTrue(all(c.closed and not c.commands for c in self.clients))
        response=self.fleet.volume(review['scan'],12)
        self.assertEqual((response['confirmed'],response['attempted'],response['skipped']),(2,2,1))
        self.assertNotIn('keyhex',json.dumps(response));self.assertNotIn(RECORD['keyhex'],json.dumps(response))
        self.assertTrue(all(c.closed for c in self.clients))
        self.assertEqual(sum(len(c.commands) for c in self.clients),2)
        with self.assertRaises(ValueError):self.fleet.volume(review['scan'],12)
        self.assertIsNotNone(response['scan'])  # A fresh explicit action can change volumes again.

    def test_selected_wifi_node_reuses_its_connection(self):
        active=dict(id=self.first['id'],ip=self.first['ip'],info=Mock(return_value=info()),volume=Mock(return_value=0))
        review=self.scan(active);self.assertNotIn(self.first['ip'],[c.args[0] for c in self.discovery.call_args_list])
        self.assertFalse(any(c.record['id']==self.first['id'] for c in self.clients))
        response=self.fleet.volume(review['scan'],0,active)
        self.assertEqual(response['confirmed'],2);active['volume'].assert_called_once_with(0,'a'*64)

    def test_partial_failure_redacts_errors_and_requires_a_new_scan(self):
        review=self.scan();self.fail.add(self.second['id'])
        response=self.fleet.volume(review['scan'],10)
        self.assertEqual(response['confirmed'],1);self.assertIsNone(response['scan'])
        failed=next(row for row in response['nodes'] if row['id']==self.second['id'])
        self.assertIsNone(failed['volume']);self.assertNotIn(RECORD['keyhex'],json.dumps(response))
        count=len(self.clients)
        with self.assertRaises(ValueError):self.fleet.volume(review['scan'],10)
        self.assertEqual(len(self.clients),count)

    def test_changed_pairing_offline_nodes_and_duplicate_identity_are_not_targeted(self):
        del self.found[self.second['ip']]
        self.found['192.168.1.4']=self.first['id']
        review=self.scan();self.assertEqual(review['controllable'],0)
        self.assertTrue(any('No reply' in row['status'] for row in review['nodes']))
        self.assertTrue(any('Conflicting' in row['status'] for row in review['nodes']))
        with self.assertRaises(ValueError):self.fleet.volume(review['scan'],10)
        self.found.pop('192.168.1.4');review=self.scan()
        self.store.put(dict(self.first,keyhex='cd'*32))
        response=self.fleet.volume(review['scan'],10)
        self.assertEqual(response['confirmed'],0);self.assertFalse(any(c.commands for c in self.clients))

    def test_expiry_bad_values_and_new_scan_invalidate_stale_targets(self):
        review=self.scan()
        for value in (True, '50', None, -1, 101, .5):
            with self.assertRaises(ValueError):self.fleet.volume(review['scan'],value)
        self.clock=301
        with self.assertRaises(ValueError):self.fleet.volume(review['scan'],50)
        self.clock=0;self.scan()
        with self.assertRaises(ValueError):self.fleet.volume(review['scan'],50)
        self.assertFalse(any(c.commands for c in self.clients))


class ServerTests(unittest.TestCase):
    def setUp(self):
        self.bridge=FakeBridge();self.studio=s.Studio(bridge=self.bridge)
        self.studio.nodes=Mock();self.studio.nodes.scan.return_value=dict(scan='review',nodes=[],controllable=0)
        self.studio.nodes.volume.return_value=dict(confirmed=2)

    def test_bulk_actions_do_not_change_the_selected_connection_or_touch_usb(self):
        self.studio.control_nodes(dict(subnet='192.168.1.0/24'),scan=True)
        self.studio.control_nodes(dict(scan='review',value=3))
        self.assertIs(self.studio.active_bridge,self.bridge);self.assertEqual(self.bridge.calls,[])
        self.studio.nodes.volume.assert_called_once_with('review',3,None)
        self.assertFalse(self.studio.worker.locked())

    def test_single_volume_retains_connection_and_blocks_concurrent_operations(self):
        self.studio.nodes.volume_one.return_value=dict(id=RECORD['id'],volume=25,confirmed=True)
        response=self.studio.control_node_volume(dict(id=RECORD['id'],value=25))
        self.assertTrue(response['confirmed']);self.assertIs(self.studio.active_bridge,self.bridge)
        self.assertEqual(self.bridge.calls,[]);self.studio.nodes.volume_one.assert_called_once_with(RECORD['id'],25,None)
        self.studio.worker.acquire()
        try:
            with self.assertRaisesRegex(ValueError,'Wait'):self.studio.control_node_volume(dict(id=RECORD['id'],value=25))
        finally:self.studio.worker.release()
        with self.assertRaises(ValueError):self.studio.control_node_volume(dict(id=RECORD['id'],value=25,ip='192.168.1.8'))
        self.studio.nodes.volume_one.side_effect=ValueError('offline')
        with self.assertRaises(ValueError):self.studio.control_node_volume(dict(id=RECORD['id'],value=25))
        self.assertFalse(self.studio.worker.locked());self.assertEqual(self.bridge.calls,[])

    def test_global_restart_uses_pinned_batch_and_releases_worker(self):
        self.studio.nodes.restart.return_value={'confirmed':2}
        self.assertEqual(self.studio.control_nodes({'scan':'review'},restart=True),{'confirmed':2})
        self.studio.nodes.restart.assert_called_once_with('review',None)
        self.assertFalse(self.studio.worker.locked());self.assertEqual(self.bridge.calls,[])
        with self.assertRaises(ValueError):self.studio.control_nodes({'scan':'review','value':99},restart=True)

    def test_busy_unknown_fields_and_exceptions_release_operation(self):
        self.studio.worker.acquire()
        with self.assertRaises(ValueError):self.studio.control_nodes(dict(scan='review',value=3))
        self.studio.worker.release()
        with self.assertRaises(ValueError):self.studio.control_nodes(dict(scan='review',value=3,ip='192.168.1.99'))
        self.studio.nodes.scan.side_effect=ValueError('bad subnet')
        with self.assertRaises(ValueError):self.studio.control_nodes(dict(subnet='bad'),scan=True)
        self.assertFalse(self.studio.worker.locked())
