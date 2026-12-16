# SPDX-License-Identifier: MIT
"""Real bridge protocol with fake serial/ROM only; never enumerates USB."""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import test_device as legacy

d = legacy.d

class Player:
    def __init__(self):
        self.frames=1024;self.uptime=100000;self.firmware='a'*64;self.generation=0
        self.board='XIAO ESP32-S3';self.touchscreen_version=None
        self.rate=44100;self.clock_passed=True
        self.paused=True;self.volume=50;self.main=None;self.commands=[];self.data=bytearray()
        self.bad_offset=False;self.bad_commit=False;self.runtime_fault=False;self.physical_version=None;self.midi_version=None
        self.previous_overruns=0;self.loaded_overruns=0
        self.restart_version=None
    def response(self, command):
        self.commands.append(command)
        if command=='player-info':
            self.frames+=256;self.uptime+=5805
            reply=dict(runtime='rnbo-esp32s3-player',api_version=1,board=self.board,firmware_elf_sha256=self.firmware,
                rate=self.rate,block_frames=256,generation=self.generation,paused=self.paused,panic=self.paused or self.main is None,
                maintenance=False,volume=self.volume,main=self.main,frames=self.frames,uptime_us=self.uptime,
                allocation_fault=False,reconstruction_failed=False,**{key:0 for key in d.FAULT_COUNTERS})
            if self.runtime_fault and self.generation:reply['module_errors']=1
            reply['render_deadline_overruns']=self.loaded_overruns if self.generation else self.previous_overruns
            if self.physical_version is not None:reply['physical_inputs_version']=self.physical_version
            if self.midi_version is not None:reply['midi_input_version']=self.midi_version
            if self.restart_version is not None:reply['patch_restart_version']=self.restart_version
            if self.touchscreen_version is not None:reply['touchscreen_inputs_version']=self.touchscreen_version
            if self.board=='Home Assistant Voice PE':
                reply.update(profile=f'voice-pe-{self.rate}-256-v1',output_rate=self.rate,
                             clock_check={'passed':self.clock_passed},voice_pe_inputs_version=1)
        elif command.startswith('player-midi-config '):reply={'midi_configured':True}
        elif command.startswith(('player-midi-stream ','player-midi-loopback ')):reply={'midi_stream_accepted':True}
        elif command.startswith('player-begin '):
            _,role,total,sha=command.split();assert role=='1';self.total=int(total);self.expected=sha;self.data.clear()
            reply=dict(upload='ready',offset=0,chunk_bytes=1024)
        elif command.startswith('player-data '):
            _,offset,hexdata=command.split();assert int(offset)==len(self.data)
            chunk=bytes.fromhex(hexdata);assert 0<len(chunk)<=1024;self.data.extend(chunk)
            reply=dict(upload='chunk',offset=len(self.data)+(1 if self.bad_offset else 0))
        elif command=='player-abort':self.data.clear();reply=dict(upload='aborted')
        elif command=='player-commit':
            assert len(self.data)==self.total and hashlib.sha256(self.data).hexdigest()==self.expected
            self.generation+=1;self.paused=False;self.volume=25
            self.main=dict(name='Test',package_sha256=self.expected,source_sha256='b'*64,arena_bytes=4096,
                arena_used=0,context_bytes=32,sample_position=0,parameter_count=1,
                parameters=[dict(index=0,name='Gain',unit='',min=0,max=1,initial=.5,actual=.5,normalized=.5)])
            reply=dict(upload='committed',generation=self.generation,role=1,package_sha256='c'*64 if self.bad_commit else self.expected)
        elif command=='player-pause':self.paused=True;reply={'paused':True}
        elif command=='player-resume':self.paused=False;reply={'paused':False}
        elif command.startswith('player-restart '):
            _,generation,package=command.split();assert int(generation)==self.generation and package==self.main['package_sha256']
            self.generation+=1;self.paused=False;self.main['sample_position']=0
            for p in self.main['parameters']:p.update(actual=p['initial'],normalized=p['initial'])
            reply=dict(restarted=True,generation=self.generation,package_sha256=package)
        elif command.startswith('player-volume '):self.volume=int(command.split()[1]);reply={'volume':self.volume}
        elif command.startswith('player-param '):
            _,role,generation,index,value=command.split();assert role=='1' and int(generation)==self.generation
            self.main['parameters'][int(index)].update(actual=float(value),normalized=float(value));reply={'queued':True}
        else:raise AssertionError(command)
        return (json.dumps(reply)+'\n').encode()

class PlayerTests(unittest.TestCase):
    def setUp(self):
        self.clock=legacy.Clock();self.player=Player();self.streams=[]
        def opening(*args):
            stream=legacy.Serial(self.player,self.clock);self.streams.append(stream);return stream
        self.bridge=d.DeviceBridge(ports=lambda:[legacy.usb()],opener=opening,clock=self.clock.time,sleep=self.clock.sleep,
            runner=lambda *a,**k:self.fail('Package upload must never run esptool'))
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.path=Path(self.temp.name)/'test.rnbopkg';self.path.write_bytes(bytes(range(256))*9)
        self.package=dict(role='main',sample_rate=44100,block_frames=256,arena_bytes=4096,package_sha256=hashlib.sha256(self.path.read_bytes()).hexdigest(),
                          metadata=dict(source_sha256='b'*64,initial_volume=25))
    def upload(self):
        with patch.object(d,'parse_package',return_value=self.package):
            return self.bridge.upload_package(self.path,'/dev/test-esp',lambda text:None,expected_sha256=self.package['package_sha256'])
    def test_restart_resets_saved_patch_and_retains_live_volume_over_usb(self):
        self.upload();self.player.restart_version=1;self.player.volume=3;self.player.paused=True
        self.player.main['parameters'][0].update(actual=.9,normalized=.9)
        result=self.bridge.control({'action':'restart'})
        self.assertEqual(result['device']['generation'],2);self.assertEqual(result['device']['volume'],3)
        self.assertFalse(result['device']['paused']);self.assertEqual(result['parameters'][0]['actual'],.5)
        self.assertTrue(result['control']['confirmed'])
        self.assertEqual(len([c for c in self.player.commands if c.startswith('player-restart ')]),1)

    def test_old_player_cannot_receive_restart_command(self):
        self.upload()
        from host.studio.network import DeviceError
        with self.assertRaisesRegex(DeviceError,'updated player'):self.bridge.control({'action':'restart'})
        self.assertFalse(any(c.startswith('player-restart ') for c in self.player.commands))
    def test_xiao_native16_rejects_wrong_rate_then_loads_matching_package(self):
        self.player.rate=16000
        with self.assertRaisesRegex(d.DeviceError,'rates differ'):self.upload()
        self.assertFalse(any(c.startswith('player-begin') for c in self.player.commands))
        self.package['sample_rate']=16000
        self.package['metadata']['audio_profile']='voice-pe-16000-256-v1'
        result=self.upload()
        self.assertEqual(result['device']['rate'],16000)
        self.assertTrue(any(c.startswith('player-begin') for c in self.player.commands))

    def test_amoled_native16_requires_matching_package_and_retains_touchscreen_admission(self):
        self.player.board=d.BOARDS['amoled'][0];self.player.rate=16000;self.player.touchscreen_version=1
        with self.assertRaisesRegex(d.DeviceError,'rates differ'):self.upload()
        self.assertFalse(any(c.startswith('player-begin') for c in self.player.commands))
        self.package['sample_rate']=16000
        self.package['metadata'].update(audio_profile='voice-pe-16000-256-v1',touchscreen_inputs={'version':1,'board':'amoled','area':'patch','bindings':[{'parameter_id':'p'}]})
        result=self.upload();self.assertEqual(result['device']['rate'],16000);self.assertEqual(result['device']['board'],'amoled')

    def test_voice_pe_wrong_rate_and_unqualified_clocks_never_stage_package(self):
        self.player.board='Home Assistant Voice PE';self.player.rate=16000
        with self.assertRaisesRegex(d.DeviceError,'rates differ'):self.upload()
        self.assertFalse(any(c.startswith('player-begin') for c in self.player.commands))
        self.package['sample_rate']=16000;self.player.clock_passed=False
        with self.assertRaisesRegex(d.DeviceError,'external clocks'):self.upload()
        self.assertFalse(any(c.startswith('player-begin') for c in self.player.commands))

    def test_voice_pe_generic_firmware_flash_is_rejected(self):
        self.bridge.connect('/dev/test-esp');self.bridge._board='voice-pe'
        with self.assertRaisesRegex(d.DeviceError,'protected'):
            self.bridge.flash('/not-used','amoled','/dev/test-esp',lambda text:None)
    def test_wifi_scan_status_is_independent_of_package_upload(self):
        self.bridge.connect('/dev/test-esp')
        with self.assertRaisesRegex(d.DeviceError,'Wi-Fi player update'):
            self.bridge.scan_wifi()
    def test_empty_player_connect_then_contiguous_chunks_commit_and_generation_controls(self):
        self.assertEqual(self.bridge.connect('/dev/test-esp')['parameters'],[])
        result=self.upload();self.assertEqual(result['device']['generation'],1)
        self.assertEqual(result['parameters'][0]['role'],'main')
        self.assertEqual(result['parameters'][0]['generation'],1)
        commands=[x for x in self.player.commands if x.startswith('player-data ')]
        self.assertEqual([int(x.split()[1]) for x in commands],[0,1024,2048])
        self.assertEqual(self.player.data,self.path.read_bytes())
        result=self.bridge.control(dict(action='param',role='main',generation=1,index=0,value=.75))
        self.assertEqual(result['parameters'][0]['actual'],.75)
        self.assertFalse(result['control']['exact_application_verified'])
        self.assertTrue(self.bridge.control({'action':'pause'})['device']['paused'])
        self.assertFalse(self.bridge.control({'action':'resume'})['device']['paused'])
    def test_stale_generation_and_unsupported_fx_send_no_parameter_command(self):
        self.upload();before=len(self.player.commands)
        with self.assertRaisesRegex(d.DeviceError,'changed'):
            self.bridge.control(dict(action='param',role='main',generation=0,index=0,value=.5))
        self.assertFalse(any(x.startswith('player-param') for x in self.player.commands[before:]))
        with self.assertRaises(ValueError):self.bridge.control(dict(action='param',role='fx',generation=1,index=0,value=.5))
        with self.assertRaises(ValueError):self.bridge.control(dict(action='bypass',value=True))
    def test_bad_chunk_aborts_without_commit_or_rom_operation(self):
        self.player.bad_offset=True
        with self.assertRaisesRegex(d.DeviceError,'offset'):self.upload()
        self.assertIn('player-abort',self.player.commands)
        self.assertNotIn('player-commit',self.player.commands);self.assertIsNone(self.player.main)
    def test_input_package_requires_capable_player_before_any_transfer(self):
        self.package['metadata']['physical_inputs']={'version':1,'board':'xiao','bindings':[{'parameter_id':'p'}]}
        with self.assertRaisesRegex(d.DeviceError,'updated player'):self.upload()
        self.assertFalse(any(command.startswith('player-begin') for command in self.player.commands))
        self.player.physical_version=1
        self.assertEqual(self.upload()['device']['generation'],1)
    def test_touchscreen_package_requires_updated_amoled_before_transfer(self):
        self.package['metadata']['touchscreen_inputs']={'version':1,'board':'amoled','area':'patch','bindings':[{'parameter_id':'p'}]}
        with self.assertRaisesRegex(d.DeviceError,'updated AMOLED player'):self.upload()
        self.assertFalse(any(c.startswith('player-begin') for c in self.player.commands))
        self.bridge.disconnect();self.player.board=d.BOARDS['amoled'][0]
        with self.assertRaisesRegex(d.DeviceError,'updated AMOLED player'):self.upload()
        self.assertFalse(any(c.startswith('player-begin') for c in self.player.commands))
        self.player.touchscreen_version=1
        self.assertEqual(self.upload()['device']['generation'],1)
    def test_midi_package_and_config_require_new_player_and_diagnostics_use_current_generation(self):
        self.package['metadata']['midi_input_ports']=1
        with self.assertRaisesRegex(d.DeviceError,'updated MIDI player'):self.upload()
        self.assertFalse(any(c.startswith('player-begin') for c in self.player.commands))
        self.bridge.connect('/dev/test-esp')
        with self.assertRaisesRegex(d.DeviceError,'updated MIDI player'):self.bridge.configure_midi('uart')
        self.player.midi_version=1;self.upload()
        self.bridge.configure_midi('uart');self.assertIn('player-midi-config uart',self.player.commands)
        self.bridge.midi_stream('903c64f8');self.assertIn('player-midi-stream 1 903c64f8',self.player.commands)
        self.bridge.midi_stream('f8',loopback=True);self.assertIn('player-midi-loopback 1 f8',self.player.commands)
        for bad in ('','123','zz','f8'*129):
            with self.assertRaises(ValueError):self.bridge.midi_stream(bad)
        with self.assertRaises(ValueError):self.bridge.configure_midi('usb')

    def test_false_commit_and_changed_package_never_claim_success(self):
        self.player.bad_commit=True
        with self.assertRaisesRegex(d.DeviceError,'complete package commit'):self.upload()
        self.path.write_bytes(b'changed');before=len(self.player.commands)
        with self.assertRaisesRegex(d.DeviceError,'changed'):self.upload()
        self.assertEqual(len(self.player.commands),before)

    def test_deadline_misses_warn_only_for_the_loaded_generation(self):
        self.player.previous_overruns=2
        self.player.loaded_overruns=2
        result=self.upload()
        self.assertEqual(result['device']['generation'],1)
        self.assertIn('deadline misses observed after load: 2',result['upload_warning'])

    def test_previous_deadline_misses_do_not_warn_for_healthy_new_package(self):
        self.player.previous_overruns=2
        self.assertNotIn('upload_warning',self.upload())

    def test_deadline_warning_does_not_mask_other_runtime_faults(self):
        self.player.loaded_overruns=2
        self.player.runtime_fault=True
        with self.assertRaisesRegex(d.DeviceError,'module_errors'):self.upload()

    def test_player_install_accepts_healthy_empty_player_with_silent_frame_progress(self):
        fixture=legacy.FlashTests();fixture.setUp()
        try:
            player=Player();fixture.device=player
            fixture.bridge._opener=lambda *a:legacy.Serial(player,fixture.clock)
            report=json.loads((fixture.build/'build-report.json').read_text());report.update(player=True)
            report.pop('prepared_export');(fixture.build/'build-report.json').write_text(json.dumps(report))
            result=fixture.bridge.flash(fixture.build,'xiao','/dev/test-esp',lambda text:None,expected_kind='player')
            self.assertIsNone(result['device']['main']);self.assertTrue(result['device']['panic'])
            self.assertTrue(fixture.receipt()['audio_progress_verified'])
            self.assertEqual(fixture.operations().count('write_flash'),1)
        finally:fixture.tearDown()

if __name__=='__main__':unittest.main()
