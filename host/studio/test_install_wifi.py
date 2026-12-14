# SPDX-License-Identifier: MIT
"""Private credential storage and post-flash enrollment, with simulated USB."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from host.studio.install_wifi import InstallWifiStore
from test_server import s
from test_wifi_server import USB, IDENTITY
from test_firmware import payload, files, zipped

SSID='Fixture network'
PASSWORD='fixture-password-only'


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.path=Path(self.temp.name)/'private/install-wifi.json';self.store=InstallWifiStore(self.path)

    def save(self,**changes):return self.store.save(dict(ssid=SSID,password=PASSWORD,keep_password=False,**changes))

    def test_save_is_private_atomic_and_public_metadata_has_no_password(self):
        self.assertFalse(self.store.public()['configured'])
        result=self.save();self.assertEqual(result,dict(configured=True,ssid=SSID,open_network=False))
        self.assertNotIn(PASSWORD,json.dumps(result));self.assertNotIn('password',result)
        self.assertEqual(self.path.stat().st_mode&0o777,0o600)
        self.assertEqual(self.path.parent.stat().st_mode&0o777,0o700)
        self.assertEqual(self.store.get(),dict(ssid=SSID,password=PASSWORD))
        self.assertEqual(list(self.path.parent.iterdir()),[self.path])

    def test_keep_hidden_password_only_for_same_ssid_and_explicit_open_network(self):
        self.save()
        self.store.save(dict(ssid=SSID,password='',keep_password=True))
        self.assertEqual(self.store.get()['password'],PASSWORD)
        with self.assertRaises(ValueError):self.store.save(dict(ssid='Other',password='',keep_password=True))
        self.store.save(dict(ssid=SSID,password='',keep_password=False))
        self.assertTrue(self.store.public()['open_network'])
        self.assertFalse(self.store.forget()['configured']);self.assertFalse(self.path.exists())

    def test_bad_credentials_types_and_corrupt_storage_never_overwrite_valid_data(self):
        self.save();original=self.path.read_bytes()
        for data in ({'ssid':'x','password':'short','keep_password':False},
                     {'ssid':'x'*33,'password':PASSWORD,'keep_password':False},
                     {'ssid':SSID,'password':PASSWORD,'keep_password':'true'},
                     {'ssid':SSID,'password':PASSWORD,'keep_password':False,'extra':1}):
            with self.subTest(data_keys=list(data)),self.assertRaises(ValueError):self.store.save(data)
            self.assertEqual(self.path.read_bytes(),original)
        self.path.write_text('{broken')
        with self.assertRaises(ValueError):self.save()
        self.assertEqual(self.path.read_text(),'{broken')

    def test_insecure_linked_or_oversized_credentials_are_rejected(self):
        self.save();self.path.chmod(0o644)
        with self.assertRaises(ValueError):self.store.get()
        self.path.chmod(0o600);self.path.write_bytes(b'x'*4097)
        with self.assertRaises(ValueError):self.store.get()
        self.path.unlink();target=Path(self.temp.name)/'other';target.write_text('preserve')
        self.path.symlink_to(target)
        with self.assertRaises(ValueError):self.save()
        with self.assertRaises(ValueError):self.store.forget()
        self.assertEqual(target.read_text(),'preserve')


class InstallerTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        root=Path(self.temp.name)/'private'
        patcher=patch.object(s,'PRIVATE',root);patcher.start();self.addCleanup(patcher.stop)
        outer=self
        class Board(USB):
            def __init__(self):super().__init__();self.flashed=False;self.join=True;self.fail_flash=False;self.fail_wifi=False
            def flash_bundle(self,*args,**kwargs):
                self.calls.append(('flash',kwargs))
                if self.fail_flash:raise RuntimeError('fixture image failure')
                self.flashed=True
            def configure_wifi(self,ssid,password,key):
                outer.assertTrue(self.flashed,'Credentials must follow verified firmware installation')
                if self.fail_wifi:raise RuntimeError('credential-bearing error '+password+' '+key)
                result=super().configure_wifi(ssid,password,key)
                self.device['wifi'].update(connected=self.join,ip='192.168.1.23' if self.join else '')
                return self.snapshot()
        self.board=Board();self.studio=s.Studio(bridge=self.board)
        self.item=self.studio.import_firmware(dict(name='full.zip',firmware_base64=__import__('base64').b64encode(zipped(files(full=True))).decode()))

    def save(self):self.studio.save_install_wifi(dict(ssid=SSID,password=PASSWORD,keep_password=False))

    def install(self,**changes):
        data=dict(id=self.item['id'],port='test-port',mode='first-install',erase_confirmed=True)
        data.update(changes)
        job=self.studio.start_firmware_upload(data);self.studio.job_thread.join(3)
        return self.studio.job(job['id'])

    def test_fresh_flash_then_wifi_then_distinct_board_pairings_without_secret_jobs(self):
        self.save()
        first=self.install(wifi_setup=True)
        self.assertEqual(first['state'],'done');self.assertTrue(first['result']['wifi_setup']['connected'])
        self.assertFalse(self.board.calls[0][1]['backup'])
        first_key=self.studio.pairings.get(IDENTITY)['keyhex']
        self.board.device['device_id']='001122334466';self.board.device['wifi']['device_id']='001122334466'
        second=self.install(wifi_setup=True)
        second_key=self.studio.pairings.get('001122334466')['keyhex']
        self.assertNotEqual(first_key,second_key);self.assertEqual(len(self.studio.pairings.public_list()),2)
        for secret in (PASSWORD,first_key,second_key):
            self.assertNotIn(secret,json.dumps(first));self.assertNotIn(secret,json.dumps(second))
        self.assertEqual([call[0] for call in self.board.calls],['flash','setup','flash','setup'])
        self.assertFalse(self.studio.worker.locked())

    def test_saved_wifi_remains_optional_and_normal_updates_reject_automatic_reconfiguration(self):
        self.save();job=self.install()
        self.assertEqual(job['state'],'done');self.assertNotIn('wifi_setup',job['result'])
        self.assertEqual(len(self.board.calls),1)
        with self.assertRaises(ValueError):self.studio.start_firmware_upload(dict(id=self.item['id'],port='test-port',wifi_setup=True))
        for value in ('true',1,None):
            with self.assertRaises(ValueError):self.install(wifi_setup=value)

    def test_missing_saved_setup_and_busy_editor_stop_before_flashing(self):
        with self.assertRaises(ValueError):self.install(wifi_setup=True)
        self.assertEqual(self.board.calls,[])
        self.studio.worker.acquire()
        with self.assertRaises(ValueError):self.save()
        self.studio.worker.release()

    def test_failed_flash_never_sends_credentials(self):
        self.save();self.board.fail_flash=True
        job=self.install(wifi_setup=True)
        self.assertEqual(job['state'],'failed');self.assertFalse(any(call[0]=='setup' for call in self.board.calls))

    def test_wifi_failure_keeps_firmware_success_and_redacts_secret_exception(self):
        self.save();self.board.fail_wifi=True
        job=self.install(wifi_setup=True)
        self.assertEqual(job['state'],'done');self.assertIsNone(job['error'])
        self.assertIn('reflashing is not needed',job['result']['wifi_setup']['warning'])
        self.assertNotIn(PASSWORD,json.dumps(job));self.assertNotIn('credential-bearing',json.dumps(job))

    def test_mismatched_wifi_board_id_stops_before_sending_credentials(self):
        self.save();self.board.device['wifi']['device_id']='aabbccddeeff'
        job=self.install(wifi_setup=True)
        self.assertEqual(job['state'],'done');self.assertIn('warning',job['result']['wifi_setup'])
        self.assertFalse(any(call[0]=='setup' for call in self.board.calls))

    def test_dhcp_not_yet_connected_does_not_retry_wifi_command(self):
        self.save();self.board.join=False
        with patch.object(s.time,'monotonic',side_effect=[0,21]):job=self.install(wifi_setup=True)
        self.assertEqual(job['state'],'done');self.assertTrue(job['result']['wifi_setup']['configured'])
        self.assertFalse(job['result']['wifi_setup']['connected'])
        self.assertEqual(sum(call[0]=='setup' for call in self.board.calls),1)

    def test_source_build_first_install_uses_the_same_wifi_enrollment(self):
        self.save();identity='f'*32
        self.studio.jobs[identity]=dict(id=identity,state='building',log='',error=None,result=None)
        self.studio.worker.acquire()
        with patch.object(self.studio,'execute'),patch('tools.run_hardware_test.artifacts',return_value={'report':{'player':True}}), \
             patch.object(s.firmware,'create',return_value=zipped(files(full=True))):
            self.studio.install(identity,'xiao','test-port',True,False,self.studio.install_wifi_store.get())
        job=self.studio.job(identity)
        self.assertEqual(job['state'],'done');self.assertTrue(job['result']['wifi_setup']['connected'])
