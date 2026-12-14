# SPDX-License-Identifier: MIT
"""Wi-Fi setup/routing at the local server boundary; no credentials or hardware."""
import copy
import importlib.util
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

spec=importlib.util.spec_from_file_location('wifi_server_under_test',Path(__file__).with_name('server.py'))
s=importlib.util.module_from_spec(spec);spec.loader.exec_module(s)
IDENTITY='001122334455'
class USB:
    def __init__(self):
        self.calls=[];self.device=dict(device_id=IDENTITY,transport='usb',board='xiao',board_model='XIAO',
            wifi=dict(supported=True,configured=False,connected=False,ip='',device_id=IDENTITY))
    def snapshot(self):return dict(device=copy.deepcopy(self.device),parameters=[])
    def scan(self):return [dict(port='test-port',label='Fixture',serial_number=IDENTITY)]
    def scan_wifi(self):self.calls.append(('scan',));return dict(networks=[dict(ssid='Test network',rssi=-40,channel=1,secure=True)])
    def configure_wifi(self,ssid,password,key):
        self.calls.append(('setup',ssid,password,key));self.device['wifi']['configured']=True;return self.snapshot()
    def forget_wifi(self):
        self.calls.append(('forget',));self.device['wifi'].update(configured=False,connected=False,ip='');return self.snapshot()
    def control(self,data):self.calls.append(('control',data));return self.snapshot()
    def configure_midi(self,mode):self.calls.append(('midi',mode));return self.snapshot()
    def disconnect(self):self.calls.append(('disconnect',))
    def connect(self,port):self.calls.append(('connect',port));return self.snapshot()
class WifiServerTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.private=Path(self.temp.name)/'private';self.patcher=patch.object(s,'PRIVATE',self.private);self.patcher.start();self.addCleanup(self.patcher.stop)
        self.usb=USB();self.studio=s.Studio(bridge=self.usb)
    def test_midi_configuration_checks_current_target_mode_and_idle_worker(self):
        payload=dict(target=dict(device_id=IDENTITY,transport='usb'),mode='uart')
        self.studio.configure_midi(payload);self.assertEqual(self.usb.calls[-1],('midi','uart'))
        count=len(self.usb.calls)
        for change in (dict(mode='host'),dict(target=None),dict(extra=1),dict(target=dict(device_id=IDENTITY,transport='wifi'))):
            with self.assertRaises(ValueError):self.studio.configure_midi(dict(payload,**change))
        self.studio.worker.acquire()
        try:
            with self.assertRaisesRegex(ValueError,'Wait'):self.studio.configure_midi(payload)
        finally:self.studio.worker.release()
        self.assertEqual(len(self.usb.calls),count)

    def test_usb_setup_persists_only_key_and_later_dhcp_updates_public_address(self):
        result=self.studio.setup_wifi(dict(ssid='Example network',password='test-only-password'))
        self.assertTrue(result['wifi']['paired']);self.assertEqual(result['paired'][0]['ip'],'')
        raw=(self.private/'pairings.json').read_text();self.assertNotIn('test-only-password',raw);self.assertNotIn('Example network',raw)
        key=self.usb.calls[0][3];self.assertEqual(len(key),64);self.assertNotIn(key,json.dumps(result))
        self.usb.device['wifi'].update(connected=True,ip='192.168.1.23')
        self.assertEqual(self.studio.wifi_status()['paired'][0]['ip'],'192.168.1.23')
        with patch.object(self.studio.pairings,'_write',side_effect=AssertionError('unchanged status must not rewrite storage')):
            self.studio.wifi_status()

    def test_wifi_reports_source_time_and_error_without_claiming_cached_status_is_live(self):
        self.usb.device['wifi'].update(configured=True, error='Wi-Fi disconnected (reason 205); retrying')
        with patch.object(s.time, 'time', return_value=1234):
            result=self.studio.wifi_status()
        self.assertEqual(result['observation'],dict(observed_at=1234,transport='usb',device_id=IDENTITY,live=True))
        self.assertIn('205',result['wifi']['error']);self.assertFalse(result['wifi']['connected'])
        with patch.object(self.usb,'snapshot',return_value=dict(device=None,parameters=[])):
            cached=self.studio.wifi_status()
        self.assertFalse(cached['observation']['live']);self.assertEqual(cached['observation']['observed_at'],1234)
        self.studio.worker.acquire()
        try:
            with patch.object(self.usb,'snapshot',side_effect=AssertionError('busy must not read USB')):
                self.assertFalse(self.studio.wifi_status()['observation']['live'])
        finally:self.studio.worker.release()
        self.usb.device['wifi'].update(connected=True,ip='192.168.1.7',error='')
        snapshot=self.studio.device_snapshot()
        self.assertTrue(snapshot['wifi_observation']['live']);self.assertEqual(snapshot['device']['wifi']['ip'],'192.168.1.7')

    def test_wifi_status_exposes_saved_network_and_password_presence_without_password(self):
        self.usb.device['wifi'].update(configured=True,ssid='Fixture network',password_set=False,password='must-not-publish')
        result=self.studio.wifi_status()
        self.assertEqual(result['wifi']['ssid'],'Fixture network')
        self.assertIs(result['wifi']['password_set'],False)
        self.assertNotIn('must-not-publish',json.dumps(result));self.assertNotIn('password',result['wifi'])
        self.usb.device['wifi']['password_set']=True
        self.assertIs(self.studio.wifi_status()['wifi']['password_set'],True)

    def test_offline_unpair_is_local_idempotent_and_retains_other_pairings_and_credentials(self):
        self.studio.setup_wifi(dict(ssid='Fixture network',password='fixture-password'))
        self.studio.pairings.put(dict(id='aabbccddeeff',label='Offline',ip='192.168.1.9',keyhex='1'*64))
        self.studio.install_wifi_store.save(dict(ssid='Fixture network',password='fixture-password',keep_password=False))
        self.studio.nodes.review=dict(token='old-review')
        before=copy.deepcopy(self.usb.device);calls=list(self.usb.calls)
        with patch.object(self.usb,'snapshot',side_effect=AssertionError('local unpair must not query any board')):
            result=self.studio.unpair_wifi(dict(id='aabbccddeeff'))
            again=self.studio.unpair_wifi(dict(id='aabbccddeeff'))
        self.assertEqual(result['removed_id'],'aabbccddeeff');self.assertFalse(result['disconnected'])
        self.assertEqual([p['id']for p in result['paired']],[IDENTITY]);self.assertEqual(result,again)
        self.assertIsNone(self.studio.nodes.review);self.assertEqual(self.usb.calls,calls)
        self.assertEqual(self.usb.device,before);self.assertTrue(self.studio.install_wifi_store.public()['configured'])
        result=self.studio.unpair_wifi(dict(id=IDENTITY))
        self.assertFalse(result['wifi']['paired']);self.assertTrue(result['wifi']['configured'])
        self.assertIs(self.studio.active_bridge,self.usb);self.assertEqual(self.usb.calls,calls)

    def test_unpair_closes_only_matching_wifi_session_even_when_already_offline(self):
        from host.studio.network import NetworkBridge
        record=dict(id=IDENTITY,label='XIAO',ip='192.168.1.3',keyhex='a'*64)
        self.studio.pairings.put(record)
        network=NetworkBridge(record)
        self.studio.network_bridge=network;self.studio.active_bridge=network
        with patch.object(network,'disconnect') as disconnect:
            self.studio.unpair_wifi(dict(id='aabbccddeeff'));disconnect.assert_not_called()
            result=self.studio.unpair_wifi(dict(id=IDENTITY));disconnect.assert_called_once_with()
        self.assertTrue(result['disconnected']);self.assertIsNone(self.studio.network_bridge)
        self.assertIs(self.studio.active_bridge,self.usb);self.assertEqual(self.usb.calls,[])

    def test_unpair_validates_id_fields_and_blocks_concurrent_work(self):
        self.studio.pairings.put(dict(id=IDENTITY,label='XIAO',ip='',keyhex='a'*64))
        for payload in ({},{'id':True},{'id':'../pairings.json'},{'id':IDENTITY,'all':True}):
            with self.assertRaises(ValueError):self.studio.unpair_wifi(payload)
        self.studio.worker.acquire()
        try:
            with self.assertRaisesRegex(ValueError,'Wait'):self.studio.unpair_wifi(dict(id=IDENTITY))
        finally:self.studio.worker.release()
        self.assertEqual(len(self.studio.pairings.public_list()),1);self.assertEqual(self.usb.calls,[])
    def test_scanning_is_usb_only_does_not_pair_and_releases_worker_on_failure(self):
        self.assertEqual(self.studio.scan_wifi()['networks'][0]['ssid'],'Test network')
        self.assertEqual(self.studio.pairings.public_list(),[])
        self.studio.active_bridge=object()
        with self.assertRaisesRegex(ValueError,'USB'):self.studio.scan_wifi()
        self.studio.active_bridge=self.usb
        with patch.object(self.usb,'scan_wifi',side_effect=RuntimeError('scan failed')):
            with self.assertRaises(RuntimeError):self.studio.scan_wifi()
        self.assertFalse(self.studio.worker.locked())
    def test_setup_and_forget_require_usb_and_idle_worker(self):
        self.studio.active_bridge=object()
        with self.assertRaisesRegex(ValueError,'USB'):self.studio.setup_wifi(dict(ssid='x',password='12345678'))
        with self.assertRaisesRegex(ValueError,'USB'):self.studio.forget_wifi()
        self.assertEqual(self.usb.calls,[])
        self.studio.active_bridge=self.usb;self.studio.worker.acquire()
        with self.assertRaisesRegex(ValueError,'Wait'):self.studio.setup_wifi({})
        self.studio.worker.release()
    def test_forget_removes_only_matching_pairing_and_does_not_publish_keys(self):
        self.studio.setup_wifi(dict(ssid='x',password='12345678'))
        self.studio.pairings.put(dict(id='aabbccddeeff',label='Other',ip='',keyhex='1'*64))
        result=self.studio.forget_wifi();self.assertFalse(result['wifi']['configured'])
        self.assertEqual([p['id'] for p in result['paired']],['aabbccddeeff'])
        self.assertFalse(self.studio.worker.locked())
    def test_failed_setup_never_saves_pairing_and_releases_worker(self):
        with patch.object(self.usb,'configure_wifi',side_effect=RuntimeError('setup failed')):
            with self.assertRaises(RuntimeError):self.studio.setup_wifi(dict(ssid='x',password='12345678'))
        self.assertFalse(self.studio.worker.locked());self.assertEqual(self.studio.pairings.public_list(),[])
    def test_wifi_connect_selects_paired_target_and_usb_return_closes_network(self):
        self.studio.pairings.put(dict(id=IDENTITY,label='XIAO',ip='192.168.1.3',keyhex='a'*64))
        import host.studio.network as n
        class Network:
            def __init__(inner,record):inner.record=record;inner.closed=False
            def connect_network(inner,ip):inner.ip=ip;return dict(device=dict(transport='wifi',device_id=IDENTITY),parameters=[])
            def disconnect(inner):inner.closed=True
        with patch.object(n,'NetworkBridge',Network):
            result=self.studio.connect_wifi(dict(id=IDENTITY,ip='192.168.1.4'));network=self.studio.active_bridge
        self.assertEqual(result['device']['transport'],'wifi');self.assertEqual(network.ip,'192.168.1.4')
        self.assertIn(('disconnect',),self.usb.calls)
        self.studio.connect_usb('test-port');self.assertTrue(network.closed);self.assertIs(self.studio.active_bridge,self.usb)
        with self.assertRaises(ValueError):self.studio.connect_wifi(dict(id=IDENTITY,ip='8.8.8.8'))
    def test_controls_check_connection_target_and_busy_worker_before_dispatch(self):
        payload=dict(action='volume',value=25,target=dict(device_id=IDENTITY,transport='usb'))
        self.studio.control_device(payload)
        self.assertEqual(self.usb.calls[-1],('control',dict(action='volume',value=25)))
        count=len(self.usb.calls)
        for target in [None,dict(device_id='aabbccddeeff',transport='usb'),dict(device_id=IDENTITY,transport='wifi')]:
            with self.assertRaises(ValueError):self.studio.control_device(dict(payload,target=target))
        self.studio.worker.acquire()
        try:
            with self.assertRaisesRegex(ValueError,'Wait'):self.studio.control_device(payload)
        finally:self.studio.worker.release()
        self.assertEqual(len(self.usb.calls),count)

    def test_upload_keeps_connected_wifi_pairing_but_replaces_rotated_key(self):
        import host.studio.network as n
        record=dict(id=IDENTITY,label='Fixture',ip='192.168.1.3',keyhex='a'*64)
        self.studio.pairings.put(record)
        instances=[]
        class Network:
            def __init__(inner,value):
                inner.record=value;inner.closed=False;instances.append(inner)
            def connect_network(inner,address):
                return dict(device=dict(transport='wifi',device_id=inner.record['id']),parameters=[])
            def matches_pairing(inner,value,address):
                return (value['id']==inner.record['id'] and value['keyhex']==inner.record['keyhex']
                        and address==inner.record['ip'])
            def disconnect(inner):inner.closed=True
        with patch.object(n,'NetworkBridge',Network):
            self.studio.connect_wifi(dict(id=IDENTITY))
            connection=self.studio.network_bridge
            usb_calls=len(self.usb.calls)
            self.studio.worker.acquire()
            try:
                self.studio.connect_wifi(dict(id=IDENTITY),during_upload=True)
                self.assertIs(self.studio.network_bridge,connection)
                self.assertFalse(connection.closed)
                self.assertEqual(len(self.usb.calls),usb_calls)
                self.studio.pairings.put(dict(record,keyhex='b'*64))
                self.studio.connect_wifi(dict(id=IDENTITY),during_upload=True)
                self.assertTrue(connection.closed)
                self.assertEqual(len(instances),2)
            finally:self.studio.worker.release()
    def test_unsupported_network_address_does_not_hide_healthy_usb_device(self):
        self.studio.setup_wifi(dict(ssid='x',password='12345678'))
        self.usb.device['wifi'].update(connected=True,ip='8.8.8.8')
        self.assertEqual(self.studio.device_snapshot()['device']['transport'],'usb')
        self.assertIn('private IPv4',self.studio.wifi_status()['wifi']['error'])
        self.assertEqual(self.studio.pairings.public_list()[0]['ip'],'')
    def test_importer_profiles_are_retired(self):
        from test_native_export import payload
        with self.assertRaisesRegex(ValueError,'retired'):
            s.build_settings(dict(payload(),numerical_profile='float32-audio-v3'))

    def test_unpaired_board_status_is_visible_without_creating_pairing(self):
        self.assertTrue(self.studio.device_snapshot()['device']['wifi']['supported'])
        self.assertEqual(self.studio.wifi_status()['paired'],[])

    def test_upload_suppresses_background_device_reads_and_usb_scan(self):
        ports=self.studio.scan_devices()
        self.studio.worker.acquire()
        try:
            with patch.object(self.usb,'snapshot',side_effect=AssertionError('upload owns the device')), \
                 patch.object(self.usb,'scan',side_effect=AssertionError('upload owns the device')):
                self.assertEqual(self.studio.device_snapshot(),dict(device=None,parameters=[],busy=True))
                self.assertEqual(self.studio.scan_devices(),ports)
                self.studio.wifi_status()
        finally:self.studio.worker.release()
        self.assertEqual(self.studio.device_snapshot()['device']['device_id'],IDENTITY)

    def test_wifi_upload_waits_for_inflight_usb_scan_and_never_uploads_over_usb(self):
        import host.studio.network as n
        identity='a'*32
        self.studio.pairings.put(dict(id=IDENTITY,label='Fixture',ip='192.168.1.3',keyhex='a'*64))
        self.studio.jobs[identity]=dict(id=identity,state='ready',stage='Ready',log='',error=None,
            result=dict(kind='package',package_sha256='b'*64),_build=Path('/fixture/patch.rnbopkg'),_settings=dict(board='xiao'))
        entered=threading.Event();release=threading.Event();starting=threading.Event()
        scans=[];requests=[];failures=[]
        studio=self.studio
        def scan():
            entered.set()
            if not release.wait(5):raise AssertionError('scan was not released')
            scans.append('done')
            return [dict(port='test-port')]
        def start():
            starting.set()
            try:studio.start_upload(dict(id=identity,transport='wifi',device_id=IDENTITY))
            except Exception as error:failures.append(error)
        class Network:
            def __init__(inner,record):pass
            def connect_network(inner,address):
                self.assertEqual(scans,['done'])
                self.assertEqual(studio.job(identity)['stage'],'Connecting to Wi-Fi player')
                return dict(device=dict(transport='wifi',device_id=IDENTITY),parameters=[])
            def upload_package(inner,path,port,log,**kwargs):
                requests.append((path,port))
                self.assertTrue(studio.device_snapshot()['busy'])
                self.assertEqual(studio.scan_devices(),[dict(port='test-port')])
                return {}
        with patch.object(self.usb,'scan',side_effect=scan),patch.object(n,'NetworkBridge',Network):
            scanner=threading.Thread(target=studio.scan_devices)
            uploader=threading.Thread(target=start)
            scanner.start()
            try:
                self.assertTrue(entered.wait(2))
                uploader.start()
                self.assertTrue(starting.wait(2))
            finally:
                release.set()
                scanner.join(5)
                if uploader.ident is not None:uploader.join(5)
                if studio.job_thread:studio.job_thread.join(5)
        self.assertFalse(failures)
        self.assertEqual(studio.job(identity)['state'],'done')
        self.assertEqual(requests,[(Path('/fixture/patch.rnbopkg'),None)])
        self.assertFalse(studio.worker.locked())

    def test_unreachable_wifi_keeps_package_ready_and_never_falls_back_to_usb(self):
        import host.studio.network as n
        identity='c'*32
        self.studio.pairings.put(dict(id=IDENTITY,label='Fixture',ip='192.168.1.3',keyhex='a'*64))
        self.studio.jobs[identity]=dict(id=identity,state='ready',stage='Ready',log='',error=None,
            result=dict(kind='package',package_sha256='b'*64),_build=Path('/fixture/patch.rnbopkg'),_settings=dict(board='xiao'))
        class Network:
            def __init__(inner,record):pass
            def connect_network(inner,address):raise n.ProtocolTimeout('Wi-Fi request timed out')
        with patch.object(n,'NetworkBridge',Network), \
             patch.object(self.usb,'upload_package',create=True,side_effect=AssertionError('Unexpected USB upload')):
            self.studio.start_upload(dict(id=identity,transport='wifi',device_id=IDENTITY))
            self.studio.job_thread.join(5)
        self.assertEqual(self.studio.job(identity)['state'],'ready')
        self.assertEqual(self.studio.job(identity)['error'],'Wi-Fi request timed out')
        self.assertFalse(self.studio.worker.locked())
if __name__=='__main__':unittest.main()
