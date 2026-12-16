# SPDX-License-Identifier: MIT
import base64
import importlib.util
import struct
import json
from pathlib import Path
import tempfile
import shutil
import subprocess
import threading
import unittest
import urllib.error
import urllib.request
from unittest.mock import patch

spec = importlib.util.spec_from_file_location('rnbo_studio_server', Path(__file__).with_name('server.py'))
s = importlib.util.module_from_spec(spec)
spec.loader.exec_module(s)

class FakeBridge:
    def __init__(self): self.calls = []
    def scan(self): return [{'port':'test-port','label':'Test ESP32-S3','serial_number':'test'}]
    def snapshot(self): return {'device':None,'parameters':[]}
    def connect(self, port): self.calls.append(port); return self.snapshot()
    def disconnect(self): pass
    def control(self, data): self.calls.append(data); return self.snapshot()

from test_native_export import payload

class SettingsTests(unittest.TestCase):
    def valid(self):
        return payload()
    def test_defaults_are_explicit(self):
        value = s.build_settings(self.valid())
        self.assertEqual(value['initial_volume'],50)
        self.assertEqual(value['class_name'],'rnbomatic')
        self.assertNotIn('numerical_profile',value)
        self.assertEqual(value['title'],'example')

    def test_named_xiao_native16_profile_resolves_board_without_changing_the_package_abi(self):
        value=s.build_settings(dict(self.valid(),profile='xiao-16000-256-v1'))
        self.assertEqual((value['board'],value['sample_rate'],value['profile'],value['initial_volume']),
                         ('xiao',16000,'voice-pe-16000-256-v1',50))
        for board in ('voice-pe','amoled',None):
            with self.subTest(board=board),self.assertRaisesRegex(ValueError,'profile'):
                s.build_settings(dict(self.valid(),profile='xiao-16000-256-v1',board=board))
        voice=s.build_settings(dict(self.valid(),profile='voice-pe-16000-256-v1'))
        self.assertEqual((voice['board'],voice['initial_volume']),('voice-pe',0))
    def test_named_amoled_native16_profile_is_board_specific(self):
        value=s.build_settings(dict(self.valid(),profile='amoled-16000-256-v1'))
        self.assertEqual((value['board'],value['sample_rate'],value['profile'],value['initial_volume']),
                         ('amoled',16000,'voice-pe-16000-256-v1',50))
        for board in ('xiao','voice-pe',None):
            with self.subTest(board=board),self.assertRaisesRegex(ValueError,'profile'):
                s.build_settings(dict(self.valid(),profile='amoled-16000-256-v1',board=board))

    def test_invalid_inputs_cannot_become_tool_arguments(self):
        for key,values in {'patch':[[],{'patcher':None}], 'board':['; echo bad',None], 'voices':[True,3], 'initial_volume':[True,-1,101], 'arena_bytes':[True,4096], 'filter_delay_max_ms':[True,float('nan'),-1,0,1001], 'float32_delays':['yes',1], 'role':['fx',True], 'numerical_profile':['unknown',True], 'name':['',None]}.items():
            for value in values:
                with self.subTest(key=key,value=value), self.assertRaises(ValueError):
                    s.build_settings(dict(self.valid(),**{key:value}))
    def test_oversized_source_is_rejected_before_creating_job(self):
        value=self.valid();value['visual_patch']={'patcher':{'padding':'x'*s.MAX_PATCH}}
        with self.assertRaises(ValueError):s.build_settings(value)
    def test_private_job_fields_are_not_exposed(self):
        studio=s.Studio(bridge=FakeBridge());identity='a'*32
        studio.jobs[identity]={'id':identity,'state':'ready','_build':Path('/private'),'_settings':{'secret':1}}
        self.assertEqual(studio.job(identity),{'id':identity,'state':'ready'})
        for value in ([],None,'../../secret'):
            with self.assertRaises(ValueError):studio.job(value)
    def test_busy_build_does_not_create_a_second_job(self):
        studio=s.Studio(bridge=FakeBridge());studio.worker.acquire()
        with patch.object(studio,'environment',return_value={'node':True,'rnbo':True,'idf':True}):
            with self.assertRaisesRegex(ValueError,'already running'):studio.start_build(self.valid())
        self.assertFalse(studio.jobs)
        studio.worker.release()
    def test_upload_failure_keeps_compiled_artifact_retryable(self):
        studio=s.Studio(bridge=FakeBridge());identity='b'*32
        studio.jobs[identity]={'id':identity,'state':'uploading','log':'','result':{'board':'xiao'}}
        studio.worker.acquire()
        studio.upload(identity,Path('/test'),'xiao','test-port')
        self.assertEqual(studio.job(identity)['state'],'ready')
        self.assertIn('package',studio.job(identity)['error'])
        self.assertFalse(studio.worker.locked())

    def test_too_many_parameters_stop_before_module_compilation(self):
        studio=s.Studio(bridge=FakeBridge());identity='e'*32;commands=[]
        settings=s.build_settings(self.valid())
        studio.jobs[identity]={'id':identity,'state':'queued','log':'','error':None}
        def execute(_identity,command):
            commands.append(str(command[1]))
            if str(command[1]).endswith('prepare.py'):
                prepared=Path(command[command.index('--out')+1]);prepared.mkdir()
                (prepared/'manifest.json').write_text(json.dumps({'parameter_count':33}))
        studio.worker.acquire()
        with tempfile.TemporaryDirectory() as temp, patch.object(s,'PRIVATE',Path(temp)), patch.object(studio,'execute',side_effect=execute):
            studio.build(identity,settings)
        self.assertEqual(studio.job(identity)['state'],'failed')
        self.assertIn('32 input parameters',studio.job(identity)['error'])
        self.assertFalse(any(name.endswith('build_firmware.py') or name.endswith('build_module.py') for name in commands))
        self.assertFalse(studio.worker.locked())

    def test_compile_builds_checked_package_and_never_board_firmware(self):
        studio=s.Studio(bridge=FakeBridge());identity='f'*32;commands=[]
        settings=s.build_settings(self.valid())
        studio.jobs[identity]={'id':identity,'state':'queued','log':'','error':None}
        def execute(_identity,command,**kwargs):
            commands.append([str(x) for x in command])
            if str(command[1]).endswith('prepare.py'):
                prepared=Path(command[command.index('--out')+1]);prepared.mkdir()
                (prepared/'manifest.json').write_text(json.dumps({'parameter_count':0,'delay_storage':{
                    'policy':'auto','converted':[{'name':'delaytilde_01_del'}],
                    'retained_float64':[],'buffer_data_bytes_saved':131072}}))
                (prepared/'description.json').write_text(json.dumps({'parameters':[]}))
            if str(command[0]).endswith('rnbo_render'):
                return json.dumps({'errors':0,'invalid_samples':0,'late_platform_allocations':0})
            return ''
        studio.worker.acquire()
        with tempfile.TemporaryDirectory() as temp, patch.object(s,'PRIVATE',Path(temp)), \
             patch.object(studio,'execute',side_effect=execute), \
             patch.object(s.player_package,'build',return_value={'bytes':1234,'sha256':'b'*64}):
            studio.build(identity,settings)
        result=studio.job(identity)
        self.assertEqual(result['state'],'ready');self.assertEqual(result['result']['kind'],'package')
        self.assertEqual(result['result']['package_bytes'],1234)
        self.assertEqual(result['result']['visual'],{'available':False})
        self.assertTrue(any('build_module.py' in ' '.join(c) and '--max-arena-bytes' in c for c in commands))
        self.assertFalse(any('build_firmware.py' in ' '.join(c) or c[0]=='node' for c in commands))
        self.assertEqual(commands[0][commands[0].index('--numerical-profile')+1],'float32-strict')
        self.assertEqual(commands[0][commands[0].index('--delay-storage')+1],'auto')
        self.assertEqual(result['result']['delay_storage']['buffer_data_bytes_saved'],131072)
        self.assertIn('131072 buffer bytes saved',result['log'])
        self.assertFalse(studio.worker.locked())

    def test_player_install_is_explicit_separate_firmware_action(self):
        bridge=FakeBridge();bridge.flash=lambda *args,**kwargs:bridge.calls.append((args,kwargs))
        studio=s.Studio(bridge=bridge);identity='1'*32
        studio.jobs[identity]={'id':identity,'state':'building','log':'','error':None}
        studio.worker.acquire()
        with patch.object(studio,'execute') as execute, \
             patch('tools.run_hardware_test.artifacts',return_value={'report':{'player':True}}):
            studio.install(identity,'xiao','test-port')
        self.assertEqual(studio.job(identity)['state'],'done')
        self.assertIn('--player',execute.call_args.args[1])
        self.assertEqual(bridge.calls[-1][1],{'expected_kind':'player','backup':False})

class SavedPackageTests(unittest.TestCase):
    def test_voice_saved_package_volume_edit_preserves_rate_and_profile(self):
        raw=self.package();parsed=s.player_package.parse(raw)
        metadata=dict(parsed['metadata'],audio_profile='voice-pe-16000-256-v1')
        raw=s.player_package.create(parsed['elf'],metadata,'main',4096,sample_rate=16000)
        studio=s.Studio(bridge=FakeBridge())
        with tempfile.TemporaryDirectory() as temp,patch.object(s,'PRIVATE',Path(temp)):
            job=studio.import_package({'name':'voice.rnbopkg','package_base64':base64.b64encode(raw).decode(),'initial_volume':0})
            checked=s.player_package.parse(studio.artifact(job['id']).read_bytes())
            self.assertEqual(checked['sample_rate'],16000)
            self.assertEqual(checked['metadata']['initial_volume'],0)
            self.assertEqual(job['result']['profile'],'voice-pe-16000-256-v1')
    @staticmethod
    def package(visual=None):
        spec = importlib.util.spec_from_file_location('saved_package_elf', s.ROOT / 'tests/dynamic/test_inspect_module.py')
        module = importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
        raw, rows = module.fixture()
        struct.pack_into('<IIIBBH',raw,rows['.dynsym']['offset']+16,1,0x100c,4,0x12,0,1)
        metadata={'name':'Saved','source_sha256':'b'*64,'initial_volume':25}
        if visual is not None:metadata['visual']=visual
        return s.player_package.create(bytes(raw),metadata,'main',4096)

    def test_saved_package_import_after_restart_uses_same_upload_without_compiler(self):
        raw=self.package();bridge=FakeBridge()
        bridge.upload_package=lambda *args,**kwargs:bridge.calls.append((args,kwargs))
        studio=s.Studio(bridge=bridge)
        with tempfile.TemporaryDirectory() as temp,patch.object(s,'PRIVATE',Path(temp)),patch.object(s.subprocess,'Popen') as launch:
            job=studio.import_package({'name':'saved.rnbopkg','package_base64':base64.b64encode(raw).decode()})
            self.assertEqual(job['state'],'ready');self.assertEqual(job['result']['origin'],'imported')
            self.assertNotIn('parameters',job['result'])
            path=studio.artifact(job['id']);self.assertEqual(path.read_bytes(),raw)
            self.assertEqual(path.stat().st_mode & 0o222,0)
            studio.start_upload({'id':job['id'],'port':'test-port'});studio.job_thread.join(2)
            self.assertEqual(studio.job(job['id'])['state'],'done')
            self.assertEqual(bridge.calls[-1][0][:2],(path,'test-port'))
            self.assertEqual(bridge.calls[-1][1]['expected_sha256'],s.player_package.digest(raw))
            launch.assert_not_called()

    def test_corrupt_oversized_wrong_role_and_bad_encoding_reject_before_registration(self):
        raw=self.package();wrong_role=bytearray(raw);struct.pack_into('<I',wrong_role,20,2)
        bad=[base64.b64encode(value).decode() for value in (raw[:-1],raw+b'x',bytes(wrong_role),raw[:-1]+bytes([raw[-1]^1]))]
        bad += ['!!!!','x'*(4*((s.MAX_PACKAGE+2)//3)+1)]
        studio=s.Studio(bridge=FakeBridge())
        with tempfile.TemporaryDirectory() as temp,patch.object(s,'PRIVATE',Path(temp)):
            for text in bad:
                with self.subTest(length=len(text)),self.assertRaises(ValueError):
                    studio.import_package({'name':'saved.rnbopkg','package_base64':text})
            self.assertEqual(list(Path(temp).iterdir()),[])
        self.assertEqual(studio.jobs,{})
        self.assertEqual(studio.bridge.calls,[])

    def test_import_with_startup_volume_preserves_original_package_and_module(self):
        raw=self.package({'custom':'drawing'})
        original=s.player_package.parse(raw)
        data={'name':'saved.rnbopkg','package_base64':base64.b64encode(raw).decode()}
        studio=s.Studio(bridge=FakeBridge())
        with tempfile.TemporaryDirectory() as temp,patch.object(s,'PRIVATE',Path(temp)):
            job=studio.import_package(data)
            for volume in (0,25,100):
                copy=studio.import_package(dict(data,initial_volume=volume))
                changed=studio.artifact(copy['id']).read_bytes()
                parsed=s.player_package.parse(changed)
                self.assertEqual(copy['result']['initial_volume'],volume)
                self.assertEqual(parsed,dict(original,metadata=dict(original['metadata'],initial_volume=volume),
                                             package_sha256=s.player_package.digest(changed)))
                self.assertEqual(changed==raw,volume==25)
            for volume in (-1,101,False,25.5,'25',None):
                with self.assertRaisesRegex(ValueError,'Startup volume'):
                    studio.import_package(dict(data,initial_volume=volume))
            self.assertEqual(studio.artifact(job['id']).read_bytes(),raw)
            self.assertEqual(len(studio.jobs),4)

    def test_import_exposes_only_bounded_visual_subset_and_ignores_invalid_layout(self):
        visual=dict(format='rnbo-s3-visual-v1',available=True,width=336,height=232,
            parameters=[{'name':'Cutoff','id':'private-looking-source-id'}],
            nodes=[dict(x=4,y=2,width=80,height=18,parameter=0,label='Cutoff',source_extra='ignored')],
            segments=[[4,20,80,20]],source_coordinates=[{'private':'not needed for display'}])
        with tempfile.TemporaryDirectory() as temp,patch.object(s,'PRIVATE',Path(temp)):
            studio=s.Studio(bridge=FakeBridge())
            raw=self.package(visual)
            job=studio.import_package({'name':'saved.rnbopkg','package_base64':base64.b64encode(raw).decode()})
            result=job['result']['visual']
            self.assertTrue(result['available']);self.assertEqual(result['nodes'][0]['parameter'],0)
            self.assertEqual(result['parameters'],[{'name':'Cutoff'}]);self.assertNotIn('source_coordinates',result)
            self.assertNotIn('source_extra',result['nodes'][0])
            visual['nodes'][0]['x']=1000000000
            raw=self.package(visual)
            job=studio.import_package({'name':'saved.rnbopkg','package_base64':base64.b64encode(raw).decode()})
            self.assertEqual(job['result']['visual'],{'available':False})
            self.assertEqual(job['state'],'ready')
        visual['nodes'][0]['x']=4
        for changed in ({'nodes':visual['nodes']*97},{'segments':[[0,0,336,0]]},
                        {'parameters':[{'name':'x'}]*33},{'width':99999999}):
            self.assertEqual(s.package_preview(dict(visual,**changed)),{'available':False})

    def test_import_rejects_busy_or_closed_session(self):
        raw=self.package();data={'name':'saved.rnbopkg','package_base64':base64.b64encode(raw).decode()}
        studio=s.Studio(bridge=FakeBridge());studio.worker.acquire()
        with self.assertRaisesRegex(ValueError,'already running'):studio.import_package(data)
        studio.worker.release();studio.close()
        with self.assertRaisesRegex(ValueError,'shutting down'):studio.import_package(data)
        self.assertEqual(studio.jobs,{})


class HTTPTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server=s.ThreadingHTTPServer(('127.0.0.1',0),s.Handler)
        cls.bridge=FakeBridge();cls.server.studio=s.Studio(bridge=cls.bridge)
        cls.thread=threading.Thread(target=cls.server.serve_forever,daemon=True);cls.thread.start()
        cls.url=f'http://127.0.0.1:{cls.server.server_port}'
    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown();cls.server.server_close();cls.thread.join()
    def request(self,path,body=None,headers=None):
        request=urllib.request.Request(self.url+path,data=json.dumps(body).encode() if body is not None else None,headers=headers or {})
        try:
            with urllib.request.urlopen(request) as response:return response.status,response.read(),response.headers
        except urllib.error.HTTPError as response:
            with response:return response.code,response.read(),response.headers
    def test_status_and_example_are_real_read_only_endpoints(self):
        code,raw,headers=self.request('/api/status');self.assertEqual(code,200)
        self.assertEqual(json.loads(raw)['csrf'],self.server.studio.token)
        self.assertIn("frame-ancestors 'none'",headers['Content-Security-Policy'])
        code,raw,_=self.request('/api/example');self.assertEqual(code,200)
        self.assertIn('Minimal Export',json.loads(raw)['guidance'])
    def test_cross_site_and_dns_rebinding_hosts_are_rejected(self):
        for headers in ({'Host':'attacker.example'},{'Origin':'https://attacker.example'}):
            code,_,_=self.request('/api/status',headers=headers);self.assertEqual(code,400)
    def test_mutations_require_session_token_and_json(self):
        before=len(self.bridge.calls)
        for headers in ({'Content-Type':'application/json'},{'Content-Type':'application/json','X-Studio-Token':'wrong'},{'X-Studio-Token':self.server.studio.token}):
            code,_,_=self.request('/api/connect',{'port':'test-port'},headers);self.assertEqual(code,400)
        self.assertEqual(len(self.bridge.calls),before)
        code,_,_=self.request('/api/connect',{'port':'test-port'},{'Content-Type':'application/json','X-Studio-Token':self.server.studio.token})
        self.assertEqual(code,200);self.assertEqual(self.bridge.calls[-1],'test-port')
    def test_no_filesystem_serving_or_arbitrary_commands(self):
        code,_,_=self.request('/../server.py');self.assertEqual(code,404)
        code,_,_=self.request('/api/execute',{'cmd':'bad'},{'Content-Type':'application/json','X-Studio-Token':self.server.studio.token})
        self.assertEqual(code,404)

    def test_network_node_actions_require_csrf_and_use_only_batch_controller(self):
        studio=self.server.studio
        headers={'Content-Type':'application/json','X-Studio-Token':studio.token}
        with patch.object(studio,'control_nodes',return_value={'scan':'review','nodes':[]}) as action:
            for path, data in (('/api/nodes/scan',{'subnet':'192.168.1.0/24'}),
                               ('/api/nodes/volume',{'scan':'review','value':3}),
                               ('/api/nodes/restart',{'scan':'review'})):
                code,_,_=self.request(path,data,headers={'Content-Type':'application/json'})
                self.assertEqual(code,400);action.assert_not_called()
                code,_,_=self.request(path,data,headers=headers)
                self.assertEqual(code,200)
                action.assert_called_once_with(data,**({'scan':True} if path.endswith('/scan') else {'restart':True} if path.endswith('/restart') else {}))
                action.reset_mock()

    def test_live_node_volume_route_requires_csrf_and_exact_explicit_target(self):
        studio=self.server.studio;data={'id':'001122334455','value':25}
        response=dict(id=data['id'],volume=25,confirmed=True)
        with patch.object(studio,'control_node_volume',return_value=response)as action:
            code,_,_=self.request('/api/nodes/volume-one',data,headers={'Content-Type':'application/json'})
            self.assertEqual(code,400);action.assert_not_called()
            code,raw,_=self.request('/api/nodes/volume-one',data,headers={'Content-Type':'application/json','X-Studio-Token':studio.token})
            self.assertEqual(code,200);self.assertEqual(json.loads(raw),response);action.assert_called_once_with(data)

    def test_node_for_max_live_volume_calls_real_http_without_builds_or_usb(self):
        if not shutil.which('node'):self.skipTest('Node required')
        studio=self.server.studio;identity='001122334455'
        script='''const c=require(process.argv[1]);c.liveVolume({transport:'wifi',target:'001122334455',value:25},Number(process.argv[2])).then(v=>console.log(JSON.stringify(v))).catch(e=>{console.error(e.message);process.exitCode=1;});'''
        with patch.object(studio.nodes,'volume_one',return_value=dict(id=identity,volume=25,confirmed=True))as action:
            result=subprocess.run(['node','-e',script,str(s.ROOT/'host/max/rnbo-studio-client.js'),str(self.server.server_port)],capture_output=True,text=True,timeout=15)
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertEqual(json.loads(result.stdout),dict(transport='wifi',target=identity,value=25))
        action.assert_called_once_with(identity,25,None)

    def test_local_unpair_route_requires_csrf_and_never_uses_board_forget(self):
        studio=self.server.studio;data={'id':'001122334455'}
        with patch.object(studio,'unpair_wifi',return_value={'removed_id':data['id']}) as remove, patch.object(studio,'forget_wifi') as forget:
            code,_,_=self.request('/api/wifi/unpair',data,headers={'Content-Type':'application/json'})
            self.assertEqual(code,400);remove.assert_not_called()
            code,raw,_=self.request('/api/wifi/unpair',data,headers={'Content-Type':'application/json','X-Studio-Token':studio.token})
            self.assertEqual(code,200);self.assertEqual(json.loads(raw)['removed_id'],data['id'])
            remove.assert_called_once_with(data);forget.assert_not_called()

    def test_saved_install_wifi_routes_require_csrf_and_only_return_metadata(self):
        studio=self.server.studio
        headers={'Content-Type':'application/json','X-Studio-Token':studio.token}
        public={'configured':True,'ssid':'Fixture LAN','open_network':False}
        with patch.object(studio.install_wifi_store,'public',return_value=public):
            code,raw,_=self.request('/api/install-wifi')
            self.assertEqual(code,200);self.assertNotIn('password',json.loads(raw))
        with patch.object(studio,'save_install_wifi',return_value=public) as action:
            for route,data in (('/api/install-wifi/save',dict(ssid='Fixture LAN',password='fixture-only',keep_password=False)),
                               ('/api/install-wifi/forget',{})):
                code,_,_=self.request(route,data,headers={'Content-Type':'application/json'})
                self.assertEqual(code,400);action.assert_not_called()
                code,raw,_=self.request(route,data,headers=headers)
                self.assertEqual(code,200);self.assertNotIn('fixture-only',raw.decode())
                action.assert_called_once_with(data,**({'forget':True} if route.endswith('/forget') else {}))
                action.reset_mock()

    def test_firmware_http_open_is_read_only_and_flashing_requires_session_token(self):
        from test_firmware import payload
        studio=self.server.studio
        token={'Content-Type':'application/json','X-Studio-Token':studio.token}
        for path in ('/api/firmware/import','/api/firmware/upload'):
            code,_,_=self.request(path,{},headers={'Content-Type':'application/json'})
            self.assertEqual(code,400)
        with tempfile.TemporaryDirectory() as temp, patch.object(s,'PRIVATE',Path(temp)), \
             patch.object(self.bridge,'flash_bundle',create=True) as flash:
            code,raw,_=self.request('/api/firmware/import',payload(),headers=token)
            self.assertEqual(code,200);item=json.loads(raw)['firmware']
            self.assertEqual(item['board'],'xiao');self.assertNotIn('directory',item)
            flash.assert_not_called()
            code,raw,_=self.request('/api/firmware/upload',{'id':item['id'],'port':'test-port'},headers=token)
            self.assertEqual(code,202);job=json.loads(raw)['job']
            studio.job_thread.join(2)
            self.assertEqual(studio.job(job['id'])['state'],'done')
            flash.assert_called_once()
            studio.firmwares.pop(item['id']);studio.jobs.pop(job['id'])

    def test_current_firmware_list_is_read_only_and_selection_requires_token(self):
        rows=[{'id':'xiao','board':'xiao','available':True,'sha256':'a'*64}]
        with patch.object(s.firmware,'current_options',return_value=rows):
            code,raw,_=self.request('/api/firmware/options')
            self.assertEqual(code,200);self.assertEqual(json.loads(raw)['firmwares'],rows)
        with patch.object(self.server.studio,'select_current_firmware',return_value={'id':'b'*32}) as select:
            data={'id':'xiao','sha256':'a'*64}
            code,_,_=self.request('/api/firmware/select',data,headers={'Content-Type':'application/json'})
            self.assertEqual(code,400);select.assert_not_called()
            code,raw,_=self.request('/api/firmware/select',data,headers={'Content-Type':'application/json','X-Studio-Token':self.server.studio.token})
            self.assertEqual(code,200);self.assertEqual(json.loads(raw)['firmware']['id'],'b'*32)
            select.assert_called_once_with(data)

    @unittest.skipUnless(shutil.which('node'), 'Node is needed for the Max client integration check')
    def test_max_upload_client_uses_real_http_handler_and_usb_wifi_package_paths(self):
        studio=self.server.studio
        identity='7'*32;digest='8'*64;calls=[]
        warning='Audio render deadline misses observed after load: 2.'
        def record(*args,**kwargs):
            calls.append((args,kwargs))
            return {'upload_warning':warning}
        network=FakeBridge();network.upload_package=record
        def connect_wifi(data,**kwargs):
            self.assertEqual(data,{'id':'001122aabbcc','ip':None})
            self.assertTrue(kwargs['during_upload'])
            studio.active_bridge=network
        client=s.ROOT/'host/max/rnbo-studio-client.js'
        with patch.object(self.bridge,'upload_package',side_effect=record,create=True), \
             patch.object(studio.pairings,'public_list',return_value=[{'id':'001122aabbcc','label':'Fixture','ip':'192.168.1.2'}]), \
             patch.object(studio,'connect_wifi',side_effect=connect_wifi):
            try:
                for transport in ('usb','wifi'):
                    studio.jobs[identity]=dict(id=identity,state='ready',stage='Ready',error=None,log='',
                        result={'kind':'package','package_sha256':digest},_build=Path('/fixture/patch.rnbopkg'),_settings={'board':'xiao'})
                    script="""const client=require(process.argv[1]);
                        const artifact=JSON.parse(process.argv[2]), selection=JSON.parse(process.argv[3]);
                        client.uploadPackage(artifact,selection,artifact.port,undefined,
                          (kind, stage)=>{if(kind==='progress')console.log(stage);})
                          .then(r=>console.log(r.job.state, r.job.upload_warning))
                          .catch(e=>{console.error(e.message);process.exitCode=1;});"""
                    result=subprocess.run(['node','-e',script,str(client),
                        json.dumps(dict(id=identity,sha256=digest,port=self.server.server_port)),
                        json.dumps(dict(transport=transport))],capture_output=True,text=True,timeout=15)
                    self.assertEqual(result.returncode,0,result.stderr)
                    self.assertIn('Package active · '+warning,result.stdout.splitlines())
                    self.assertEqual(result.stdout.splitlines()[-1],'done '+warning)
                    self.assertIn('Warning: '+warning,studio.job(identity)['log'])
                    studio.job_thread.join(2)
                    self.assertEqual(calls[-1][0][:2],(Path('/fixture/patch.rnbopkg'),'test-port' if transport=='usb' else None))
                    self.assertEqual(calls[-1][1],{'expected_sha256':digest})
                self.assertEqual(len(calls),2)
            finally:
                if studio.job_thread:studio.job_thread.join(2)
                studio.jobs.pop(identity,None);studio.active_bridge=self.bridge

if __name__=='__main__':unittest.main()
