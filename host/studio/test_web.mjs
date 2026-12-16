// SPDX-License-Identifier: MIT
// Run the real frontend against a tiny DOM and mocked JSON API. No server,
// serial library, hardware, external package or network connection is used.
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import test from 'node:test';
import vm from 'node:vm';

const html = readFileSync(new URL('./web/index.html', import.meta.url), 'utf8');
const source = readFileSync(new URL('./web/app.js', import.meta.url), 'utf8');
const settle = async () => { await new Promise(resolve => setImmediate(resolve)); };
const example = {
  name: 'test.rnbopat',
  patch: {patcher: {
    boxes: [
      {box: {id: 'tone', text: 'cycle~ 440', patching_rect: [0, 0, 100, 25]}},
      {box: {id: 'output', text: 'out~ 1', patching_rect: [0, 100, 70, 25]}},
    ],
    lines: [{patchline: {source: ['tone', 0], destination: ['output', 0]}}],
  }},
};

function mockDocument() {
  const ids = new Map();
  class Element {
    constructor(tag = 'div', id = '') {
      this.tagName = tag.toUpperCase();
      this.attributes = new Map();
      this.id = id;
      this.value = ''; this.textContent = ''; this.disabled = false;
      this.checked = false; this.dataset = {}; this.children = []; this.events = new Map();
      this.scrollHeight = 0; this.clientHeight = 0; this.scrollTop = 0;
      const classes = new Set();
      this.classList = {
        add: (...names) => names.forEach(name => classes.add(name)),
        remove: (...names) => names.forEach(name => classes.delete(name)),
        toggle: (name, on) => on ? classes.add(name) : classes.delete(name),
      };
    }
    set id(value) { this._id = value; if (value) ids.set(value, this); }
    get id() { return this._id; }
    set hidden(value) { this.toggleAttribute('hidden', value); }
    get hidden() { return this.attributes.has('hidden'); }
    get previousElementSibling() {
      return this.parent?.children[this.parent.children.indexOf(this) - 1] || null;
    }
    setAttribute(key, value) { this.attributes.set(key, String(value)); }
    getAttribute(key) { return this.attributes.get(key) ?? null; }
    removeAttribute(key) { this.attributes.delete(key); if (key === 'href') this.href = ''; }
    toggleAttribute(key, value) { if (value) this.attributes.set(key, ''); else this.attributes.delete(key); }
    addEventListener(name, callback) {
      if (!this.events.has(name)) this.events.set(name, []);
      this.events.get(name).push(callback);
    }
    async fire(name, details = {}) {
      if (name === 'click' && this.disabled) return;
      for (const callback of this.events.get(name) || []) {
        await callback({target: this, preventDefault() {}, ...details});
      }
    }
    append(...children) {
      for (const child of children) { child.parent = this; this.children.push(child); }
    }
    replaceChildren(...children) {
      this.children = []; this.append(...children);
      if (this.tagName === 'SELECT') this.value = children[0]?.value || '';
    }
    querySelectorAll(tag) {
      return this.children.flatMap(child => [
        ...(child.tagName === tag.toUpperCase() ? [child] : []),
        ...child.querySelectorAll(tag),
      ]);
    }
    querySelector(tag) { return this.querySelectorAll(tag)[0] || null; }
    click() {} remove() {}
  }
  for (const match of html.matchAll(/<([a-z][\w-]*)\b[^>]*\bid="([^"]+)"[^>]*>/gi)) {
    const element = new Element(match[1], match[2]);
    element.hidden = /\bhidden\b/.test(match[0]);
    element.disabled = /\bdisabled\b/.test(match[0]);
    const value = match[0].match(/\bvalue="([^"]*)"/);
    if (value) element.value = value[1];
  }
  ids.get('arena').value = '1';
  ids.get('dual-rate').value = '16000';
  const document = {
    getElementById: id => ids.get(id),
    createElement: tag => new Element(tag),
    createElementNS: (_namespace, tag) => new Element(tag),
    addEventListener() {}, body: new Element('body'), activeElement: null,
  };
  return {document, get: id => ids.get(id)};
}

async function openStudio({parameters = [], environment = {}, paired = [], linkedJob = '', runtimeWarnings = [],
    installWifi = {configured:false,ssid:'',open_network:false},
    devices = [{port:'test-port',label:'Mock USB',serial_number:'mock-board-01'}]} = {}) {
  const dom = mockDocument(), calls = [], timers = new Map(), intervals = new Map();
  let timerId = 0;
  const backend = {
    device: null, parameters, uploadError: null, importError: null, importVisual: null, controlHandler: null,
    firmwareError:null, firmwareUploadError:null, firmwareFull:true, firmwareSelectError:null,
    firmwareOptions:['xiao','amoled'].map((board,i)=>({id:board,board,available:true,sha256:(i?'b':'a').repeat(64),firmware_elf_sha256:(i?'d':'c').repeat(64),built_at:'2026-11-07T00:00:00Z'})),
    wifi:{supported:false,configured:false,connected:false,paired:false,device_id:'001122334455'},
    paired, wifiSetupHandler:null, wifiConnectError:null, networks:[], wifiScanHandler:null,
    nodeScanHandler:null, nodeVolumeHandler:null, nodeRestartHandler:null,
    installWifi,installWifiSaveHandler:null,installWifiResult:null,
    devices,
    result: {kind: 'package', title: 'Test patch', package_bytes: 12345, parameters: [], sample_rate: 44100, block_frames: 256},
  };
  const observation = () => ({observed_at:1765750000,transport:backend.device?.transport || 'usb',
    device_id:backend.wifi.device_id,live:Boolean(backend.device)});
  const wifiResponse = () => ({wifi:backend.wifi,paired:backend.paired,observation:observation()});
  const snapshot = () => ({device: backend.device, parameters: backend.parameters,
    wifi_observation:observation()});
  const fetch = async (path, options) => {
    assert.match(path, /^\/api\//, 'The mock must intercept every request');
    if (options.method === 'POST') assert.equal(options.headers['X-Studio-Token'], 'test-token');
    const body = options.body ? JSON.parse(options.body) : undefined;
    calls.push({path, options, body});
    let data;
    if (path === '/api/status') data = {
      csrf: 'test-token', busy: false,
      environment: {node: true, rnbo: true, idf: true, python_serial: true, amoled_components: false, ...environment},
    };
    else if (path === '/api/devices') data = {devices: backend.devices};
    else if (path === '/api/device') data = snapshot();
    else if (path.startsWith('/api/dual/options?')) data = backend.dualOptions || {available:true,rate:Number(path.split('=')[1]),application_bytes:977280,app_sha256:'a'.repeat(64)};
    else if (path === '/api/dual/inspect') data = backend.dualInspectError ? {error:backend.dualInspectError}
      : {inspection:'paired-review',port:body.port,device_id:'001122334455',engine:'synthdef',rate:backend.dualRate||16000,ready:true};
    else if (path === '/api/dual/action') data = {job:{id:'paired-job',state:backend.dualActionError?'failed':'done',
      error:backend.dualActionError,result:{kind:'dual-runtime',engine:body.action==='synthdef'?'synthdef':'rnbo',rate:body.rate}}};
    else if (path === '/api/wifi') data = wifiResponse();
    else if (path === '/api/wifi/unpair') {
      if (backend.unpairHandler) data=await backend.unpairHandler(body);
      else {
        const disconnected=backend.device?.transport==='wifi' && backend.device?.device_id===body.id;
        if(disconnected) backend.device=null;
        backend.paired=backend.paired.filter(player=>player.id!==body.id);
        backend.wifi={...backend.wifi,paired:backend.paired.some(player=>player.id===backend.wifi.device_id)};
        data={...wifiResponse(),removed_id:body.id,disconnected};
      }
    }
    else if (path === '/api/nodes/options') data={subnets:['192.168.1.0/24'],default:'192.168.1.0/24'};
    else if (path === '/api/install-wifi') data=backend.installWifi;
    else if (path === '/api/install-wifi/save') {
      if(backend.installWifiSaveHandler)data=await backend.installWifiSaveHandler(body);
      else { backend.installWifi={configured:true,ssid:body.ssid,open_network:!body.password&&!body.keep_password};data=backend.installWifi; }
    }
    else if (path === '/api/install-wifi/forget') {backend.installWifi={configured:false,ssid:'',open_network:false};data=backend.installWifi;}
    else if (path === '/api/nodes/scan') data=backend.nodeScanHandler ? await backend.nodeScanHandler(body) : {
      scan:'node-review',subnet:body.subnet,controllable:2,nodes:[
        {id:'001122334455',ip:'192.168.1.2',label:'First',status:'Ready',controllable:true,found:true,volume:50},
        {id:'001122334466',ip:'192.168.1.3',label:'Second',status:'Ready',controllable:true,found:true,volume:10},
        {id:'001122334477',ip:'192.168.1.4',label:'Unpaired',status:'Pair over USB first',controllable:false,found:true,volume:null}]};
    else if (path === '/api/nodes/volume') data=backend.nodeVolumeHandler ? await backend.nodeVolumeHandler(body) : {
      scan:'next-review',controllable:2,confirmed:2,attempted:2,skipped:1,nodes:[]};
    else if (path === '/api/nodes/restart') data=await backend.nodeRestartHandler(body);
    else if (path === '/api/wifi/scan') data=backend.wifiScanHandler ? await backend.wifiScanHandler(body) : {networks:backend.networks};
    else if (path === '/api/wifi/setup') {
      if (backend.wifiSetupHandler) data = await backend.wifiSetupHandler(body);
      else { backend.wifi={...backend.wifi,supported:true,configured:true,connected:true,paired:true,ip:'192.168.1.20'};
        backend.paired=[{id:backend.wifi.device_id,label:'Player',ip:backend.wifi.ip}];data=wifiResponse(); }
    } else if (path === '/api/wifi/forget') {
      backend.wifi={...backend.wifi,configured:false,connected:false,paired:false};backend.paired=[];
      data=wifiResponse();
    } else if (path === '/api/wifi/connect') {
      if (backend.wifiConnectError) data={error:backend.wifiConnectError};
      else { backend.device={runtime:'rnbo-esp32s3-player',board:'xiao',transport:'wifi',device_id:body.id,generation:1,panic:false,volume:50,rate:44100,block_frames:256,render_us:1000,peak_us:6000};data=snapshot(); }
    }
    else if (path === '/api/example') data = {guidance:'Export C++ from Max using Minimal Export.'};
    else if (path === '/api/import-package') {
      const result = {...backend.result, origin:'imported', visual:backend.importVisual}; delete result.parameters;
      data = backend.importError ? {error:backend.importError} : {job:{id:'import1',state:'ready',result,log:'Package validated; no rebuild'}};
    }
    else if (path === '/api/build') data = {job: {id: 'build1', state: 'building', stage: 'Compiling', log: 'working'}};
    else if (path.startsWith('/api/job?')) data = {job: {id: linkedJob || 'build1', state: 'ready', stage: 'Ready', log: 'done', result: backend.result, warnings:runtimeWarnings}};
    else if (path === '/api/install-player') data = {job: {id:'install1',state:'done',stage:'Installed',result:{kind:'player',board:'xiao'}}};
    else if (path === '/api/firmware/import') data = backend.firmwareError ? {error:backend.firmwareError}
      : {firmware:{id:'f'.repeat(32),name:body.name,board:'xiao',application_bytes:123456,firmware_elf_sha256:'a'.repeat(64),usb_midi_host:false,first_install_available:backend.firmwareFull}};
    else if (path === '/api/firmware/options') data={firmwares:backend.firmwareOptions};
    else if (path === '/api/firmware/select') data=backend.firmwareSelectError ? {error:backend.firmwareSelectError}
      : {firmware:{id:'e'.repeat(32),name:body.id+'-current-player.zip',board:backend.firmwareOptions.find(row=>row.id===body.id)?.board,
          sample_rate:backend.firmwareOptions.find(row=>row.id===body.id)?.sample_rate ?? 44100,application_bytes:123456,
          firmware_elf_sha256:backend.firmwareOptions.find(row=>row.id===body.id)?.firmware_elf_sha256,usb_midi_host:false,first_install_available:true}};
    else if (path === '/api/firmware/upload') data = {job:{id:'firmware1',state:backend.firmwareUploadError?'failed':'done',
      stage:'Firmware verified',error:backend.firmwareUploadError,result:{kind:'player',board:'xiao',...(backend.installWifiResult?{wifi_setup:backend.installWifiResult}:{})}}};
    else if (path === '/api/upload') data = {job: {
      id: 'build1', state: backend.uploadError ? 'ready' : 'done', stage: 'Upload finished', error: backend.uploadError,
      upload_warning: backend.uploadWarning,
    }};
    else if (path === '/api/connect') {
      if (backend.connectError) data = {error:backend.connectError};
      else {
        backend.device = {runtime:'rnbo-esp32s3-player',board: 'xiao', transport:'usb', device_id:'001122334455', generation:1, panic: false, volume: 50, render_us: 12, peak_us: 16};
        data = snapshot();
      }
    } else if (path === '/api/midi/configure') {
      backend.device.midi.uart_enabled=body.mode==='uart';data=snapshot();
    } else if (path === '/api/control') {
      if (backend.controlHandler) data = await backend.controlHandler(body);
      else {
        if (body.action === 'pause') backend.device.panic = true;
        if (body.action === 'resume') backend.device.panic = false;
        data = snapshot();
      }
    } else assert.fail(`Unexpected API request: ${path}`);
    return {ok: true, status: 200, text: async () => JSON.stringify(data)};
  };
  vm.runInNewContext(source, {
    document: dom.document, fetch, console, Intl, URLSearchParams, location:{search:linkedJob?'?job='+linkedJob:''}, btoa: value => Buffer.from(value,'binary').toString('base64'),
    setTimeout(callback, delay) { const id = ++timerId; timers.set(id, {callback, delay}); return id; },
    clearTimeout: id => timers.delete(id), setInterval(callback, delay) { intervals.set(delay, callback); },
  }, {filename: 'host/studio/web/app.js'});
  await settle();
  const runTimer = async delay => {
    const entry = [...timers].find(([, value]) => value.delay === delay);
    assert.ok(entry, `Expected a ${delay} ms frontend timer`);
    timers.delete(entry[0]); await entry[1].callback(); await settle();
  };
  return {
    ...dom, backend, calls, runTimer, snapshot,
    async runInterval(delay) {
      assert.ok(intervals.has(delay), `Expected a ${delay} ms frontend interval`);
      await intervals.get(delay)(); await settle();
    },
    async readyArtifact() {
      dom.get('folder').files=[{name:'rnbo_source.h',webkitRelativePath:'Export/rnbo_source.h',size:4,arrayBuffer:async()=>new Uint8Array([1,2,3,4]).buffer}];
      await dom.get('folder').fire('change');
      await dom.get('compile').fire('click');
      await runTimer(850);
      assert.equal(dom.get('upload').disabled, false);
    },
  };
}

test('MIDI settings require a capable connected player and retain edits across polls', async () => {
  const app=await openStudio();
  assert.equal(app.get('midi-save').disabled,true);
  await app.get('connect').fire('click');
  assert.equal(app.get('midi-save').disabled,true);
  app.backend.device.midi_input_version=1;
  app.backend.device.midi={uart_supported:true,uart_enabled:false,patch_input_supported:true,delivered:12};
  await app.runInterval(1800);
  assert.equal(app.get('midi-save').disabled,false);
  app.get('midi-mode').value='uart';await app.get('midi-mode').fire('change');
  await app.runInterval(1800);assert.equal(app.get('midi-mode').value,'uart');
  await app.get('midi-save').fire('click');
  const sent=app.calls.find(c=>c.path==='/api/midi/configure');
  assert.deepEqual(sent.body,{mode:'uart',target:{device_id:'001122334455',transport:'usb'}});
  assert.match(app.get('midi-status').textContent,/D7.*GPIO44/);
});

test('native export builds with bytes and no importer settings; drawing is optional', async () => {
  const app=await openStudio({environment:{node:false,rnbo:false}});
  await app.get('example').fire('click');
  assert.equal(app.get('compile').disabled,true);
  assert.match(app.get('message').textContent,/Max.*Minimal Export/);
  await app.readyArtifact();
  const request=app.calls.find(c=>c.path==='/api/build');
  assert.deepEqual(request.body,{export_files:[{path:'Export/rnbo_source.h',data_base64:'AQIDBA=='}],
    name:'Export',visual_patch:null,role:'main',profile:'esp32s3-44100-256-v1',initial_volume:50,arena_bytes:1048576});
  app.get('layout-file').files=[{name:'test.rnbopat',size:100,text:async()=>JSON.stringify(example.patch)}];
  await app.get('layout-file').fire('change');
  assert.equal(app.get('upload').disabled,true);
  assert.equal(app.get('patch-svg').hidden,false);
  assert.match(app.get('source-state').textContent,/Drawing attached only/);
  await app.get('compile').fire('click');await app.runTimer(850);
  assert.deepEqual(app.calls.filter(c=>c.path==='/api/build').at(-1).body.visual_patch,example.patch);
});

test('Voice PE profile selection invalidates the previous build and starts muted', async()=>{
  const app=await openStudio();await app.readyArtifact();
  app.get('audio-profile').value='voice-pe-16000-256-v1';await app.get('audio-profile').fire('change');
  assert.equal(app.get('upload').disabled,true);assert.equal(app.get('initial-volume').value,'0');
  await app.get('compile').fire('click');
  const builds=app.calls.filter(c=>c.path==='/api/build');
  assert.equal(builds.at(-1).body.profile,'voice-pe-16000-256-v1');
  assert.equal(builds.at(-1).body.initial_volume,0);
});

test('Voice PE package results show semantic control bindings',async()=>{
  const app=await openStudio();
  app.backend.result.profile='voice-pe-16000-256-v1';
  app.backend.result.voice_pe_inputs={bindings:[{input:'dial',parameter_id:'frequency'}]};
  await app.readyArtifact();
  assert.equal(app.get('input-bindings').hidden,false);
  assert.equal(app.get('input-bindings').children[0].textContent,'Voice PE dial → frequency');
});

test('changed settings during compilation invalidate the ready artifact', async () => {
  const app=await openStudio();
  app.get('folder').files=[{name:'x.h',webkitRelativePath:'Export/x.h',size:1,arrayBuffer:async()=>new Uint8Array([1]).buffer}];
  await app.get('folder').fire('change');await app.get('compile').fire('click');
  app.get('arena').value='2';await app.get('arena').fire('change');await app.runTimer(850);
  assert.equal(app.get('upload').disabled,true);assert.equal(app.get('download').disabled,true);
});

test('ready plus upload error preserves the artifact for retry rather than claiming success', async () => {
  const app = await openStudio();
  await app.readyArtifact();
  app.backend.uploadError = 'Mock USB upload failed';
  await app.get('upload').fire('click');
  assert.match(app.get('message').textContent, /Mock USB upload failed/);
  assert.match(app.get('upload-status').textContent, /still available for retry or download/);
  assert.equal(app.get('upload').disabled, false);
  assert.equal(app.get('download').disabled, false);
  assert.notEqual(app.get('upload-status').dataset.completed, 'true');
  app.backend.uploadError = null;
  app.backend.uploadWarning = 'Audio render deadline misses observed after load: 2.';
  await app.get('upload').fire('click');
  assert.equal(app.get('upload-status').dataset.completed, 'true');
  assert.match(app.get('upload-status').textContent, /Package loaded and saved.*deadline misses.*2/);
  const uploads = app.calls.filter(call => call.path === '/api/upload');
  assert.equal(uploads.length, 2);
  for (const request of uploads) {
    assert.deepEqual(request.body, {id: 'build1', port: 'test-port'});
    assert.equal(request.options.headers['X-Studio-Token'], 'test-token');
  }
});

test('upload refreshes ports by unique serial identity and never substitutes another board', async () => {
  const app = await openStudio();
  await app.readyArtifact();
  // The original path is now a different board; the selected board moved.
  app.backend.devices = [
    {port: 'test-port', label: 'Another board', serial_number: 'mock-board-02'},
    {port: 'renumbered-port', label: 'Original board', serial_number: 'mock-board-01'},
  ];
  app.backend.uploadError = 'Mock post-upload health check failed';
  await app.get('upload').fire('click');
  assert.equal(app.get('port').value, 'renumbered-port');
  assert.equal(app.get('upload').disabled, false);
  assert.equal(app.get('download').disabled, false);
  assert.match(app.get('device-status').textContent, /Mock post-upload health check failed/);
  await app.runInterval(1800);
  assert.match(app.get('device-status').textContent, /Mock post-upload health check failed/);
  const firstUpload = app.calls.findIndex(call => call.path === '/api/upload');
  assert.deepEqual(app.calls.slice(firstUpload + 1, firstUpload + 3).map(call => call.path), ['/api/devices', '/api/device']);
  app.backend.uploadError = null;
  await app.get('upload').fire('click');
  assert.equal(app.calls.filter(call => call.path === '/api/upload').at(-1).body.port, 'renumbered-port');
  const lastUpload = app.calls.findLastIndex(call => call.path === '/api/upload');
  assert.deepEqual(app.calls.slice(lastUpload + 1, lastUpload + 3).map(call => call.path), ['/api/devices', '/api/device']);
  // Duplicate IDs require a new explicit user choice.
  app.backend.devices = [
    {port: 'ambiguous-a', serial_number: 'mock-board-01'},
    {port: 'ambiguous-b', serial_number: 'mock-board-01'},
  ];
  await app.get('refresh-ports').fire('click');
  assert.equal(app.get('port').value, '');
  assert.equal(app.get('upload').disabled, true);
  assert.equal(app.get('connect').disabled, true);
  app.get('port').value = 'ambiguous-a';
  await app.get('port').fire('change');
  app.backend.devices = [{port: 'unrelated-port', serial_number: 'mock-board-02'}];
  await app.get('refresh-ports').fire('click');
  assert.equal(app.get('port').value, '');
  assert.equal(app.get('upload').disabled, true);
  // A disappearing selection with no serial also must not pick another board.
  app.backend.devices = [{port: 'no-serial-port'}];
  await app.get('refresh-ports').fire('click');
  app.get('port').value = 'no-serial-port';
  await app.get('port').fire('change');
  app.backend.devices = [{port: 'unrelated-port', serial_number: 'mock-board-02'}];
  await app.get('refresh-ports').fire('click');
  assert.equal(app.get('port').value, '');
  assert.equal(app.get('upload').disabled, true);
  assert.equal(app.get('connect').disabled, true);
});

test('one Pause/Resume button follows the acknowledged device state', async () => {
  const app = await openStudio();
  assert.equal(app.get('resume'), undefined);
  await app.get('connect').fire('click');
  assert.equal(app.get('pause').textContent, 'Pause audio');
  await app.get('pause').fire('click'); await settle();
  assert.equal(app.get('pause').textContent, 'Resume audio');
  assert.equal(app.get('pause').getAttribute('aria-pressed'), 'true');
  // A request is not a state acknowledgement: this mock still reports paused.
  app.backend.controlHandler = () => app.snapshot();
  await app.get('pause').fire('click'); await settle();
  assert.equal(app.get('pause').textContent, 'Resume audio');
  app.backend.controlHandler = null;
  await app.get('pause').fire('click'); await settle();
  assert.equal(app.get('pause').textContent, 'Pause audio');
  const controls = app.calls.filter(call => call.path === '/api/control');
  assert.deepEqual(controls.map(call => call.body.action), ['pause', 'resume', 'resume']);
  for (const call of controls) assert.equal(call.options.headers['X-Studio-Token'], 'test-token');
});

test('physical inputs show package mappings and live raw/readiness diagnostics', async () => {
  const app = await openStudio({parameters:[{index:0,name:'Note',min:0,max:60,initial:39,actual:30,normalized:.5}]});
  app.backend.result.physical_inputs={version:1,board:'xiao',bindings:[{parameter_id:'s3_note',type:'analog',pin:'A0'}]};
  await app.readyArtifact();
  assert.equal(app.get('input-bindings').hidden,false);
  assert.match(app.get('input-bindings').children[0].textContent,/A0 · analog → s3_note/);
  assert.match(app.get('result-facts').children[0].textContent,/XIAO physical inputs/);
  await app.get('connect').fire('click');
  app.backend.device.main={physical_inputs:{bindings:[{index:0,pin:'A0',gpio:1,type:'analog',valid:true,ready:true,normalized:.5,raw:2048,read_errors:0}]}};
  await app.runInterval(1800);
  assert.equal(app.get('physical-input-status').hidden,false);
  assert.match(app.get('physical-input-status').children[0].textContent,/A0 \/ GPIO1 → Note · 50% · raw 2048/);
});

test('build results show automatic delay memory savings and retained buffers', async () => {
  const app=await openStudio();
  app.backend.result.delay_storage={policy:'auto',converted:[{name:'delaytilde_01_del'}],
    buffer_data_bytes_saved:131072,retained_float64:[{reference:'gen_delay_buffer'}]};
  await app.readyArtifact();
  const facts=app.get('result-facts').children.map(child=>child.textContent).join(' ');
  assert.match(facts,/Float32 delay memory/);
  assert.match(facts,/128.*saved/);
  assert.match(facts,/1 buffer\(s\) kept at Float64/);
});

test('nonlinear parameter controls show actual readback and explicitly normalized drag values', async () => {
  const app = await openStudio({parameters: [{index: 0, name: 'Frequency', min: 100, max: 10000, initial: 440, actual: 2500, normalized: .7}]});
  await app.get('connect').fire('click');
  const slider = app.get('parameter-0');
  const output = slider.previousElementSibling.querySelector('output');
  assert.equal(Number(slider.value), .7);
  assert.equal(output.textContent, new Intl.NumberFormat(undefined, {maximumFractionDigits: 3}).format(2500));
  slider.value = '.3';
  await slider.fire('input');
  assert.equal(output.textContent, '30% normalized');
  assert.equal(app.calls.filter(call => call.path === '/api/control').length, 0);
  app.backend.controlHandler = action => {
    assert.deepEqual(action, {action: 'param', index: 0, value: .3, target:{device_id:'001122334455',transport:'usb'}});
    app.backend.parameters[0] = {...app.backend.parameters[0], actual: 960, normalized: .3};
    return app.snapshot();
  };
  await app.runTimer(140);
  assert.equal(output.textContent, '960');
  assert.equal(Number(slider.value), .3);
  const request = app.calls.find(call => call.path === '/api/control');
  assert.equal(request.options.headers['X-Studio-Token'], 'test-token');
});


test('board selection only affects explicit player installation, not a compiled package', async () => {
  const app = await openStudio({environment:{amoled_components:true}}); await app.readyArtifact();
  await app.get('task-update').fire('click');
  app.get('board').value = 'amoled'; await app.get('board').fire('change');
  assert.equal(app.get('upload').disabled, true);
  await app.get('install-player').fire('click');
  assert.deepEqual(app.calls.find(c => c.path === '/api/install-player').body, {board:'amoled',port:'test-port',backup:false});
  await app.get('task-play').fire('click');
  assert.equal(app.get('upload').disabled, false);
});


test('generation change discards a pending old-patch control and stamps new controls', async () => {
  const app = await openStudio({parameters:[{role:'main',generation:1,index:0,name:'Gain',min:0,max:1,initial:.5,actual:.5,normalized:.5}]});
  await app.get('connect').fire('click');
  let slider=app.get('parameter-0');slider.value='.3';await slider.fire('input');
  app.backend.device.generation=2;
  app.backend.parameters=[{...app.backend.parameters[0],generation:2}];
  await app.runInterval(1800);
  assert.equal(app.calls.filter(c => c.path==='/api/control').length,0);
  slider=app.get('parameter-0');slider.value='.4';await slider.fire('input');await app.runTimer(140);
  assert.deepEqual(app.calls.filter(c => c.path==='/api/control').at(-1).body,
    {action:'param',role:'main',generation:2,index:0,value:.4,target:{device_id:'001122334455',transport:'usb'}});
});


test('saved package opens after restart and loads without source or build tools', async () => {
  const app = await openStudio({environment:{node:false,rnbo:false,idf:false}});
  const raw=new Uint8Array(128);raw[0]=82;
  app.get('package-file').files=[{name:'saved.rnbopkg',size:128,arrayBuffer:async()=>raw.buffer}];
  assert.equal(app.get('open-package').disabled,false);
  await app.get('package-file').fire('change');
  const request=app.calls.find(c=>c.path==='/api/import-package');
  assert.equal(request.body.name,'saved.rnbopkg');
  assert.equal(request.body.package_base64,Buffer.from(raw).toString('base64'));
  assert.equal(app.calls.some(c=>c.path==='/api/build'),false);
  assert.equal(app.get('compile').disabled,true);
  assert.equal(app.get('upload').disabled,false);
  assert.equal(app.get('download').disabled,false);
  assert.match(app.get('source-state').textContent,/without recompiling/);
  await app.get('upload').fire('click');
  assert.equal(app.calls.find(c=>c.path==='/api/upload').body.id,'import1');
});

test('invalid saved package preserves an existing ready artifact', async () => {
  const app=await openStudio();await app.readyArtifact();
  app.backend.importError='Package checksum mismatch';
  app.get('package-file').files=[{name:'broken.rnbopkg',size:128,arrayBuffer:async()=>new Uint8Array(128).buffer}];
  await app.get('package-file').fire('change');
  assert.match(app.get('message').textContent,/checksum mismatch/);
  assert.equal(app.get('upload').disabled,false);
  await app.get('upload').fire('click');
  assert.equal(app.calls.find(c=>c.path==='/api/upload').body.id,'build1');
});


test('saved package renders bounded compiled layout and highlights parameter boxes without editable source', async () => {
  const app=await openStudio();
  app.backend.importVisual={available:true,width:336,height:232,
    parameters:[{name:'Cutoff <script>'}],
    nodes:[{x:4,y:2,width:80,height:18,parameter:0,label:'Cutoff <script>'},
           {x:4,y:80,width:60,height:18,parameter:255,label:'out~ 1'}],
    segments:[[44,19,34,80]]};
  app.get('package-file').files=[{name:'saved.rnbopkg',size:128,arrayBuffer:async()=>new Uint8Array(128).buffer}];
  await app.get('package-file').fire('change');
  assert.equal(app.get('source-title').textContent,'Saved compiled package');
  assert.equal(app.get('compile').disabled,true);
  assert.equal(app.get('patch-svg').hidden,false);assert.equal(app.get('empty-preview').hidden,true);
  assert.equal(app.get('patch-svg').getAttribute('viewBox'),'-8 -8 352 248');
  const groups=app.get('patch-svg').querySelectorAll('g');
  assert.equal(groups.filter(g=>g.getAttribute('data-parameter')==='0').length,1);
  assert.equal(app.get('patch-svg').querySelectorAll('text')[0].textContent,'Cutoff <script>');
  assert.equal(app.get('patch-svg').querySelectorAll('script').length,0);
  assert.match(app.get('patch-facts').textContent,/2 objects.*1 wire segments.*1 parameters/);
});

test('missing or invalid package visual gets compiled-package placeholder and source opening resets it', async () => {
  const app=await openStudio();
  for (const visual of [null,{available:true,width:336,height:232,parameters:[],
      nodes:[{x:1e100,y:0,width:60,height:18,parameter:255,label:'bad'}],segments:[]}]) {
    app.backend.importVisual=visual;
    app.get('package-file').files=[{name:'saved.rnbopkg',size:128,arrayBuffer:async()=>new Uint8Array(128).buffer}];
    await app.get('package-file').fire('change');
    assert.equal(app.get('empty-title').textContent,'Saved compiled package');
    assert.equal(app.get('patch-svg').hidden,true);
  }
  app.get('folder').files=[{name:'rnbo_source.h',webkitRelativePath:'Export/rnbo_source.h',size:4,arrayBuffer:async()=>new Uint8Array([1,2,3,4]).buffer}];
  await app.get('folder').fire('change');
  assert.equal(app.get('source-title').textContent,'Max C++ export');
  assert.equal(app.get('empty-title').textContent,'Max C++ export selected');
  assert.equal(app.get('patch-svg').hidden,true);
});


test('audio CPU percentages use actual block budget, retain microseconds and show over-budget peak', async () => {
  const app=await openStudio();await app.get('connect').fire('click');
  Object.assign(app.backend.device,{render_us:1000,peak_us:6000,rate:44100,block_frames:256});
  await app.runInterval(1800);
  const format=value=>new Intl.NumberFormat(undefined,{maximumFractionDigits:3}).format(value);
  assert.equal(app.get('render-time').textContent,`${format(1000)} µs`);
  assert.equal(app.get('audio-cpu').textContent,`${format(1000*44100/(256*1e6)*100)}% audio`);
  assert.equal(app.get('peak-audio-cpu').textContent,`${format(6000*44100/(256*1e6)*100)}% audio`);
  delete app.backend.device.rate;await app.runInterval(1800);
  assert.equal(app.get('audio-cpu').textContent,'—');
  assert.match(app.get('render-time').textContent,/µs/);
});

test('Wi-Fi setup is USB-only and clears password before sending without displaying it on error', async () => {
  const app=await openStudio();
  app.backend.wifi.supported=true;
  assert.equal(app.get('wifi-setup').disabled,true);
  await app.get('connect').fire('click');
  assert.equal(app.get('wifi-setup').disabled,false);
  app.get('wifi-ssid').value='Test network';app.get('wifi-password').value='private-password';
  app.backend.wifiSetupHandler=async body=>{
    assert.equal(app.get('wifi-password').value,'');
    assert.deepEqual(body,{ssid:'Test network',password:'private-password'});
    throw new Error('private-password');
  };
  await app.get('wifi-setup').fire('click');
  assert.equal(app.get('wifi-password').value,'');
  assert.doesNotMatch(app.get('message').textContent,/private-password/);
  assert.doesNotMatch(app.get('build-log').textContent,/private-password/);
  app.backend.wifiSetupHandler=null;app.get('wifi-password').value='another-password';
  await app.get('wifi-setup').fire('click');
  assert.equal(app.get('wifi-password').value,'');
  assert.equal(app.get('wifi-device').value,'001122334455');
  assert.match(app.get('wifi-status').textContent,/192.168.1.20/);
  app.get('transport').value='wifi';await app.get('transport').fire('change');
  assert.equal(app.get('wifi-setup').disabled,true);assert.equal(app.get('wifi-forget').disabled,true);
  app.get('transport').value='usb';await app.get('transport').fire('change');
  await app.get('wifi-forget').fire('click');
  assert.equal(app.get('wifi-device').value,'');assert.equal(app.get('wifi-forget').disabled,true);
  assert.deepEqual(app.calls.find(c=>c.path==='/api/wifi/forget').body,{});
});

test('USB Wi-Fi feedback follows live errors and DHCP without switching networks or transports', async () => {
  const app=await openStudio();app.get('transport').value='usb';app.backend.wifi={...app.backend.wifi,supported:true,configured:true,
    connected:false,ip:'',error:'Wi-Fi disconnected (reason 205); retrying'};
  await app.get('connect').fire('click');
  assert.equal(app.get('wifi-setup-panel').hidden,false);
  assert.match(app.get('wifi-status').textContent,/not connected.*no IP/);
  assert.match(app.get('wifi-observation').textContent,/Confirmed over USB.*001122334455/);
  assert.match(app.get('wifi-error').textContent,/205/);assert.equal(app.get('wifi-usb-ip').value,'');
  const count=app.calls.filter(call=>call.path==='/api/wifi').length;
  await app.get('wifi-refresh').fire('click');
  assert.equal(app.calls.filter(call=>call.path==='/api/wifi').length,count+1);
  app.backend.wifi={...app.backend.wifi,connected:true,ip:'192.168.1.8',error:''};
  app.backend.device.wifi=app.backend.wifi;
  await app.runInterval(1800);
  assert.match(app.get('wifi-status').textContent,/Wi-Fi connected.*192.168.1.8/);
  assert.equal(app.get('wifi-usb-ip').value,'192.168.1.8');assert.equal(app.get('wifi-error').hidden,true);
  assert.equal(app.get('transport').value,'usb');
  assert.equal(app.calls.some(call=>call.path==='/api/wifi/connect'),false);
  app.backend.device=null;await app.runInterval(1800);
  assert.match(app.get('wifi-status').textContent,/Last report \(not live\)/);
  assert.doesNotMatch(app.get('wifi-observation').textContent,/Confirmed/);
  assert.equal(app.get('wifi-refresh').disabled,true);
});

test('saved offline pairing removal is available over USB and retains USB and board Wi-Fi settings', async () => {
  const app=await openStudio({paired:[{id:'001122334455',label:'This board',ip:'192.168.1.20'},
    {id:'aabbccddeeff',label:'Offline board',ip:'192.168.1.22'}]});
  app.backend.wifi={...app.backend.wifi,supported:true,configured:true};
  await app.get('connect').fire('click');
  assert.equal(app.get('wifi-pairings-panel').hidden,false);
  assert.match(app.get('wifi-pairings').querySelectorAll('code')[1].textContent,/aabbccddeeff/);
  app.get('nodes-subnet').value='192.168.1.0/24';await app.get('nodes-subnet').fire('input');
  await app.get('nodes-scan').fire('click');assert.equal(app.get('nodes-apply').disabled,false);
  await app.get('wifi-pairings').querySelectorAll('button')[1].fire('click');
  assert.deepEqual(app.calls.find(call=>call.path==='/api/wifi/unpair').body,{id:'aabbccddeeff'});
  assert.equal(app.backend.paired.length,1);assert.equal(app.get('nodes-apply').disabled,true);
  assert.equal(app.get('pause').disabled,false);assert.equal(app.backend.wifi.configured,true);
  assert.equal(app.calls.some(call=>call.path==='/api/wifi/forget'),false);
  assert.match(app.get('wifi-unpair-status').textContent,/Removed aabbccddeeff.*unchanged/);
});

test('unpairing the selected Wi-Fi player disconnects it without substituting another saved player', async () => {
  const app=await openStudio({paired:[{id:'001122334455',label:'Current',ip:'192.168.1.20'},
    {id:'aabbccddeeff',label:'Other',ip:'192.168.1.21'}]});
  app.get('transport').value='wifi';await app.get('transport').fire('change');await app.get('connect').fire('click');
  assert.equal(app.get('pause').disabled,false);
  await app.get('wifi-pairings').querySelectorAll('button')[0].fire('click');
  assert.equal(app.get('wifi-device').value,'');assert.equal(app.get('pause').disabled,true);
  assert.equal(app.get('connect').disabled,true);
  assert.equal(app.calls.filter(call=>call.path==='/api/wifi/connect').length,1);
  assert.equal(app.calls.filter(call=>call.path==='/api/connect').length,0);
});

test('pairing removal pins the clicked ID, disables overlapping changes and never retries an error', async () => {
  const app=await openStudio({paired:[{id:'001122334455',label:'First',ip:'192.168.1.20'},
    {id:'aabbccddeeff',label:'Second',ip:'192.168.1.21'}]});
  let finish;
  app.backend.unpairHandler=body=>{
    assert.equal(body.id,'aabbccddeeff');
    return new Promise(resolve=>{finish=resolve;});
  };
  const click=app.get('wifi-pairings').querySelectorAll('button')[1].fire('click');await settle();
  assert.equal(app.get('wifi-pairings').querySelectorAll('button')[0].disabled,true);
  assert.equal(app.get('wifi-setup').disabled,true);
  finish({error:'Temporary storage failure'});await click;
  assert.equal(app.backend.paired.length,2);assert.match(app.get('wifi-unpair-status').textContent,/Could not remove aabbccddeeff/);
  await app.runInterval(6000);
  assert.equal(app.calls.filter(call=>call.path==='/api/wifi/unpair').length,1);
});

test('Wi-Fi setup controls do not use cached capabilities from a different USB board', async () => {
  const app=await openStudio();app.backend.wifi={...app.backend.wifi,supported:true,configured:true,device_id:'aabbccddeeff'};
  await app.get('connect').fire('click');
  assert.equal(app.get('wifi-setup').disabled,true);assert.equal(app.get('wifi-forget').disabled,true);
  assert.doesNotMatch(app.get('wifi-observation').textContent,/Confirmed over USB/);
});

test('manual Wi-Fi saves require a password or explicit open-network choice', async () => {
  const app=await openStudio();app.backend.wifi={...app.backend.wifi,supported:true,configured:true,
    ssid:'Actual saved network',password_set:false};
  await app.get('connect').fire('click');
  app.get('wifi-ssid').value='New requested network';
  assert.match(app.get('wifi-saved-network').textContent,/Actual saved network.*no password saved/);
  assert.doesNotMatch(app.get('wifi-saved-network').textContent,/New requested network/);
  await app.get('wifi-setup').fire('click');
  assert.equal(app.calls.some(c=>c.path==='/api/wifi/setup'),false);
  assert.match(app.get('wifi-feedback').textContent,/Enter the Wi-Fi password/);
  app.get('wifi-password').value='discard-on-open';app.get('wifi-open').checked=true;
  await app.get('wifi-open').fire('change');assert.equal(app.get('wifi-password').value,'');
  await app.get('wifi-setup').fire('click');
  assert.deepEqual(app.calls.find(c=>c.path==='/api/wifi/setup').body,{ssid:'New requested network',password:''});
});

test('scanned secured networks cannot be saved as open and changing SSID resets the open choice', async () => {
  const app=await openStudio();app.backend.wifi.supported=true;
  app.backend.networks=[{ssid:'Secured fixture',rssi:-42,channel:9,secure:true}];
  await app.get('connect').fire('click');await app.get('wifi-scan').fire('click');
  app.get('wifi-networks').value='Secured fixture';await app.get('wifi-networks').fire('change');
  assert.equal(app.get('wifi-open').disabled,true);
  await app.get('wifi-setup').fire('click');
  assert.match(app.get('wifi-feedback').textContent,/network is secured.*password/);
  assert.equal(app.calls.some(c=>c.path==='/api/wifi/setup'),false);
  app.get('wifi-ssid').value='Open fixture';await app.get('wifi-ssid').fire('input');
  assert.equal(app.get('wifi-open').disabled,false);
  app.get('wifi-open').checked=true;await app.get('wifi-open').fire('change');
  app.get('wifi-ssid').value='Another fixture';await app.get('wifi-ssid').fire('input');
  assert.equal(app.get('wifi-open').checked,false);
});

test('saved Wi-Fi player connects and loads package with no USB device or serial tools', async () => {
  const app=await openStudio({environment:{python_serial:false},paired:[{id:'001122334455',label:'My Player',ip:'192.168.1.20'}]});
  app.backend.devices=[];await app.get('refresh-ports').fire('click');
  app.get('transport').value='wifi';await app.get('transport').fire('change');
  assert.equal(app.get('connect').disabled,false);assert.equal(app.get('install-player').disabled,true);
  app.get('wifi-ip').value='192.168.1.21';await app.get('connect').fire('click');
  assert.deepEqual(app.calls.find(c=>c.path==='/api/wifi/connect').body,{id:'001122334455',ip:'192.168.1.21'});
  assert.match(app.get('device-status').textContent,/Wi-Fi/);
  assert.equal(app.get('pause').disabled,false);
  await app.readyArtifact();await app.get('upload').fire('click');
  assert.deepEqual(app.calls.find(c=>c.path==='/api/upload').body,
    {id:'build1',transport:'wifi',device_id:'001122334455',ip:'192.168.1.21'});
  assert.equal(app.calls.some(c=>c.path==='/api/connect'||c.path==='/api/install-player'),false);
});

test('paired status polling is modest and never substitutes another saved identity', async () => {
  const app=await openStudio({paired:[{id:'001122334455',label:'A',ip:'192.168.1.20'}]});
  assert.match(app.get('wifi-device').children[1].textContent,/001122334455/,'paired ID is visible for Max upload messages');
  app.get('transport').value='wifi';await app.get('transport').fire('change');await app.get('connect').fire('click');
  const count=()=>app.calls.filter(c=>c.path==='/api/wifi').length;
  const before=count();await app.runInterval(1800);assert.equal(count(),before);
  app.backend.paired=[{id:'aabbccddeeff',label:'Other',ip:'192.168.1.22'}];
  await app.runInterval(6000);assert.equal(count(),before+1);
  assert.equal(app.get('wifi-device').value,'');assert.equal(app.get('connect').disabled,true);
  assert.equal(app.get('pause').disabled,true);
});


test('in-flight controls keep their original device target and cannot repaint a newly connected player', async () => {
  const app=await openStudio({paired:[{id:'aabbccddeeff',label:'Other',ip:'192.168.1.22'}]});
  await app.get('connect').fire('click');
  let finish;
  app.backend.controlHandler=async()=>new Promise(resolve=>{finish=resolve;});
  await app.get('pause').fire('click');await settle();
  const request=app.calls.find(c=>c.path==='/api/control');
  assert.deepEqual(request.body.target,{device_id:'001122334455',transport:'usb'});
  app.get('transport').value='wifi';await app.get('transport').fire('change');
  await app.get('connect').fire('click');
  assert.match(app.get('device-status').textContent,/Wi-Fi/);
  finish({device:{transport:'usb',device_id:'001122334455',board:'xiao',panic:true},parameters:[]});
  await settle();
  assert.match(app.get('device-status').textContent,/Wi-Fi/);
  assert.equal(app.get('pause').textContent,'Pause audio');
  assert.deepEqual(request.body.target,{device_id:'001122334455',transport:'usb'});
});


test('nearby network scan is USB-only, disables setup during scan and selects safe SSID text without configuring', async () => {
  const app=await openStudio();app.backend.wifi.supported=true;
  assert.equal(app.get('wifi-scan').disabled,true);
  await app.get('wifi-scan').fire('click');assert.equal(app.calls.some(c=>c.path==='/api/wifi/scan'),false);
  await app.get('connect').fire('click');
  const ssid='<script>alert(1)</script>';let finish;
  app.backend.wifiScanHandler=body=>{
    assert.deepEqual(body,{});return new Promise(resolve=>{finish=resolve;});
  };
  const pending=app.get('wifi-scan').fire('click');await settle();
  assert.equal(app.get('wifi-setup').disabled,true);assert.equal(app.get('wifi-scan').disabled,true);
  assert.equal(app.get('wifi-scan').getAttribute('aria-busy'),'true');
  assert.match(app.get('wifi-scan-status').textContent,/Audio pauses briefly/);
  finish({networks:[{ssid,rssi:-40,channel:6,secure:true}]});await pending;
  assert.equal(app.get('wifi-scan-results').hidden,false);
  const option=app.get('wifi-networks').children[1];assert.equal(option.value,ssid);
  assert.equal(option.textContent,`${ssid} · -40 dBm · secured`);
  assert.equal(app.get('wifi-networks').querySelectorAll('script').length,0);
  app.get('wifi-networks').value=ssid;await app.get('wifi-networks').fire('change');
  assert.equal(app.get('wifi-ssid').value,ssid);
  assert.equal(app.calls.some(c=>c.path==='/api/wifi/setup'),false);
  app.get('transport').value='wifi';await app.get('transport').fire('change');
  assert.equal(app.get('wifi-scan').disabled,true);assert.equal(app.get('wifi-scan-results').hidden,true);
});

test('failed scan clears previous results and busy state while keeping manual network entry', async () => {
  const app=await openStudio();app.backend.wifi.supported=true;await app.get('connect').fire('click');
  app.backend.networks=[{ssid:'First',rssi:-60,channel:1,secure:true}];
  await app.get('wifi-scan').fire('click');assert.equal(app.get('wifi-scan-results').hidden,false);
  app.get('wifi-ssid').value='Hidden network';
  app.backend.wifiScanHandler=async()=>{throw new Error('scan transport failed');};
  await app.get('wifi-scan').fire('click');
  assert.equal(app.get('wifi-scan-results').hidden,true);assert.equal(app.get('wifi-networks').children.length,1);
  assert.equal(app.get('wifi-scan').getAttribute('aria-busy'),'false');
  assert.equal(app.get('wifi-scan').disabled,false);assert.equal(app.get('wifi-setup').disabled,false);
  assert.equal(app.get('wifi-ssid').value,'Hidden network');assert.match(app.get('wifi-scan-status').textContent,/Scan failed/);
  assert.equal(app.calls.some(c=>c.path==='/api/wifi/setup'||c.path==='/api/wifi/forget'),false);
});


test('CPU admission rejection explains completed transfer and keeps active Main distinct through polling', async () => {
  const app=await openStudio();await app.get('connect').fire('click');
  Object.assign(app.backend.device,{main:{name:'DDD'},rate:44100,block_frames:256});
  await app.runInterval(1800);
  await app.readyArtifact();
  app.backend.uploadError="Device rejected capture command: 'Candidate uses 10047us per callback; player screen reserves time for the audio sink'";
  await app.get('upload').fire('click');
  assert.equal(app.get('load-failure').hidden,false);
  assert.match(app.get('load-failure-summary').textContent,/USB transfer completed/);
  assert.match(app.get('load-failure-summary').textContent,/10\.05 ms.*5\.80 ms/);
  assert.match(app.get('load-failure-summary').textContent,/previous patch remains running/);
  assert.equal(app.get('load-failure-raw').textContent,app.backend.uploadError);
  assert.equal(app.get('running-main').textContent,'DDD');
  assert.equal(app.get('package-to-load').textContent,'Test patch');
  assert.equal(app.get('optimise-recompile'),undefined);
  assert.match(app.get('optimise-hint').textContent,/export again/);
  const before=app.get('load-failure-summary').textContent;
  await app.runInterval(1800);await app.runInterval(6000);
  assert.equal(app.get('load-failure-summary').textContent,before);
  assert.equal(app.get('running-main').textContent,'DDD');
});

test('ordinary load errors stay verbatim and saved packages cannot offer source recompilation', async () => {
  const app=await openStudio();
  app.get('package-file').files=[{name:'saved.rnbopkg',size:128,arrayBuffer:async()=>new Uint8Array(128).buffer}];
  await app.get('package-file').fire('change');
  app.backend.uploadError='Application state could not be read';
  await app.get('upload').fire('click');
  assert.equal(app.get('load-failure-summary').textContent,app.backend.uploadError);
  assert.equal(app.get('optimise-recompile'),undefined);
  await app.runInterval(1800);assert.equal(app.get('load-failure-summary').textContent,app.backend.uploadError);
  app.backend.uploadError="Device rejected capture command: 'Candidate uses 9965 us per callback'";
  await app.get('upload').fire('click');
  assert.match(app.get('load-failure-summary').textContent,/9\.96 ms.*5\.80 ms/);
  assert.equal(app.get('optimise-recompile'),undefined);
  app.backend.uploadError=null;await app.get('upload').fire('click');
  assert.equal(app.get('load-failure').hidden,true);
});


test('native export CPU failure offers no importer rewrite or automatic activation', async () => {
  const app=await openStudio();await app.readyArtifact();
  app.backend.uploadError="Device rejected capture command: 'Candidate uses 10047us per callback'";
  await app.get('upload').fire('click');
  assert.equal(app.get('optimise-recompile'),undefined);
  assert.equal(app.get('optimise-hint').hidden,false);
  assert.match(app.get('optimise-hint').textContent,/profiles are retired/);
  const builds=app.calls.filter(c=>c.path==='/api/build').length;
  const loads=app.calls.filter(c=>c.path==='/api/upload').length;
  await app.runInterval(1800);await app.runInterval(6000);
  assert.equal(app.calls.filter(c=>c.path==='/api/build').length,builds);
  assert.equal(app.calls.filter(c=>c.path==='/api/upload').length,loads);
  assert.equal(app.get('load-failure').hidden,false);
  assert.match(app.get('load-failure-summary').textContent,/USB transfer completed/);
  assert.equal(app.get('load-failure-raw').textContent,app.backend.uploadError);
});


test('a Max build link opens a ready package without resubmitting or requiring source', async () => {
  const identity='a'.repeat(32),app=await openStudio({linkedJob:identity});
  assert.ok(app.calls.some(c=>c.path==='/api/job?id='+identity));
  assert.equal(app.calls.filter(c=>c.path==='/api/build'||c.path==='/api/upload').length,0);
  assert.equal(app.get('download').disabled,false);assert.equal(app.get('upload').disabled,false);
  assert.equal(app.get('compile').disabled,true);
  assert.equal(app.get('source-title').textContent,'Build from Max');
  assert.equal(app.get('build-output').open,false);
});

test('runtime warnings stay visible while a completed package remains loadable',async()=>{
  const warning='RNBO runtime 1.3.9 is below the recommended minimum 1.4.4; attempting build';
  const app=await openStudio({linkedJob:'a'.repeat(32),runtimeWarnings:[warning]});
  assert.equal(app.get('runtime-warning').hidden,false);
  assert.equal(app.get('runtime-warning').textContent,'Warning: '+warning);
  assert.equal(app.get('download').disabled,false);
  assert.equal(app.get('upload').disabled,false);
});

test('a malformed linked build identity is rejected before making a job request',async()=>{
  const app=await openStudio({linkedJob:'../../secret'});
  assert.equal(app.calls.filter(c=>c.path.startsWith('/api/job')).length,0);
  assert.match(app.get('message').textContent,/Invalid Studio build link/);
});

test('firmware ZIP opens independently of patch compilation and flashes only on explicit USB action', async () => {
  const app=await openStudio({environment:{idf:false,python_serial:true,firmware_tools:true}});
  assert.match(html,/<title>RNBO ESP32 Studio<\/title>/);
  await app.get('task-update').fire('click');
  assert.equal(app.get('install-player').disabled,true);
  assert.equal(app.get('flash-firmware').disabled,true);
  app.get('firmware-file').files=[{name:'player.zip',size:4,arrayBuffer:async()=>new Uint8Array([1,2,3,4]).buffer}];
  await app.get('firmware-file').fire('change');
  assert.deepEqual(app.calls.find(c=>c.path==='/api/firmware/import').body,{name:'player.zip',firmware_base64:'AQIDBA=='});
  assert.match(app.get('firmware-status').textContent,/XIAO/);
  assert.equal(app.calls.filter(c=>c.path==='/api/firmware/upload').length,0);
  assert.equal(app.get('flash-firmware').disabled,false);
  await app.get('task-play').fire('click');
  app.get('transport').value='wifi';await app.get('transport').fire('change');
  assert.equal(app.get('flash-firmware').disabled,true);
  await app.get('task-update').fire('click');
  assert.equal(app.get('transport-choice').hidden,true);
  assert.equal(app.get('usb-connection').hidden,false);
  await app.get('flash-firmware').fire('click');
  assert.deepEqual(app.calls.find(c=>c.path==='/api/firmware/upload').body,{id:'f'.repeat(32),port:'test-port',backup:false});
  assert.match(app.get('firmware-status').textContent,/verified and running/);
  assert.equal(app.calls.some(c=>c.path==='/api/build'||c.path==='/api/install-player'||c.path==='/api/upload'),false);
});

test('firmware backups default off, opt in once, and reset for the next install', async () => {
  const app=await openStudio();
  await app.get('task-update').fire('click');
  assert.equal(app.get('firmware-backup').checked,false);
  app.get('firmware-file').files=[{name:'player.zip',size:1,arrayBuffer:async()=>new Uint8Array([1]).buffer}];
  await app.get('firmware-file').fire('change');
  app.get('firmware-backup').checked=true;
  await app.get('flash-firmware').fire('click');
  assert.equal(app.calls.find(c=>c.path==='/api/firmware/upload').body.backup,true);
  assert.equal(app.get('firmware-backup').checked,false);
  app.get('board').value='xiao';await app.get('board').fire('change');
  app.get('firmware-backup').checked=true;
  await app.get('install-player').fire('click');
  assert.equal(app.calls.find(c=>c.path==='/api/install-player').body.backup,true);
  assert.equal(app.get('firmware-backup').checked,false);
  app.get('firmware-backup').checked=true;
  await app.get('task-first-install').fire('click');
  assert.equal(app.get('firmware-backup').checked,false);
});

test('bad firmware selections invalidate older firmware while preserving an open patch package', async () => {
  const app=await openStudio();await app.readyArtifact();
  await app.get('task-update').fire('click');
  const file={name:'player.zip',size:4,arrayBuffer:async()=>new Uint8Array([1,2,3,4]).buffer};
  app.get('firmware-file').files=[file];await app.get('firmware-file').fire('change');
  assert.equal(app.get('flash-firmware').disabled,false);
  app.backend.firmwareError='Image hash differs';
  app.get('firmware-file').files=[file];await app.get('firmware-file').fire('change');
  assert.equal(app.get('flash-firmware').disabled,true);
  assert.equal(app.get('download').disabled,false);
  app.get('firmware-file').files=[{...file,name:'wrong.bin'}];await app.get('firmware-file').fire('change');
  assert.match(app.get('firmware-status').textContent,/firmware ZIP/);
  app.backend.firmwareError=null;app.get('firmware-file').files=[file];await app.get('firmware-file').fire('change');
  app.backend.firmwareUploadError='Existing partition layout differs';await app.get('flash-firmware').fire('click');
  assert.match(app.get('firmware-status').textContent,/failed.*partition layout.*First install/);
  await app.get('task-play').fire('click');
  assert.equal(app.get('upload').disabled,false);
});

test('missing firmware USB tools prevent flashing without preventing file inspection', async () => {
  const app=await openStudio({environment:{firmware_tools:false}});
  await app.get('task-update').fire('click');
  app.get('firmware-file').files=[{name:'player.zip',size:1,arrayBuffer:async()=>new Uint8Array([1]).buffer}];
  await app.get('firmware-file').fire('change');assert.equal(app.get('flash-firmware').disabled,true);
  assert.equal(app.get('open-firmware').disabled,false);
});

test('first install works without RNBO connection and requires a fresh erase acknowledgement', async () => {
  const app=await openStudio();
  await app.get('task-first-install').fire('click');
  assert.equal(app.get('firmware-erase-label').hidden,false);
  assert.equal(app.get('install-player').disabled,true);
  app.get('firmware-file').files=[{name:'full.zip',size:1,arrayBuffer:async()=>new Uint8Array([1]).buffer}];
  await app.get('firmware-file').fire('change');
  assert.equal(app.get('flash-firmware').disabled,true);
  app.get('firmware-erase').checked=true;await app.get('firmware-erase').fire('change');
  assert.equal(app.get('flash-firmware').disabled,false);
  assert.equal(app.backend.device,null,'no RNBO handshake is needed before flashing');
  await app.get('flash-firmware').fire('click');
  assert.deepEqual(app.calls.find(c=>c.path==='/api/firmware/upload').body,
    {id:'f'.repeat(32),port:'test-port',mode:'first-install',erase_confirmed:true,backup:false});
  assert.equal(app.get('firmware-erase').checked,false);
  assert.equal(app.get('flash-firmware').disabled,true);
  app.get('firmware-erase').checked=true;await app.get('firmware-erase').fire('change');
  await app.get('port').fire('change');assert.equal(app.get('firmware-erase').checked,false);
});

test('failed USB handshake leads to first install with current AMOLED firmware',async()=>{
  const app=await openStudio();
  assert.equal(app.get('firmware-panel').hidden,true);
  app.backend.connectError='Timed out waiting for an RNBO USB reply';
  await app.get('connect').fire('click');
  assert.equal(app.get('connect-recovery').hidden,false);
  assert.match(app.get('connect-recovery').textContent || html,/First install/);
  await app.get('task-first-install').fire('click');
  assert.equal(app.get('player-connect').hidden,true);
  assert.equal(app.get('patch-load-panel').hidden,true);
  assert.equal(app.get('firmware-panel').hidden,false);
  assert.equal(app.get('usb-connection').hidden,false);
  app.get('firmware-choice').value='amoled';await app.get('firmware-choice').fire('change');
  assert.equal(app.get('flash-firmware').disabled,true);
  assert.match(app.get('firmware-next').textContent,/Confirm the erase/);
  app.get('firmware-erase').checked=true;await app.get('firmware-erase').fire('change');
  assert.match(app.get('firmware-next').textContent,/AMOLED.*test-port/);
  await app.get('flash-firmware').fire('click');
  assert.deepEqual(app.calls.find(c=>c.path==='/api/firmware/upload').body,
    {id:'e'.repeat(32),port:'test-port',mode:'first-install',erase_confirmed:true,backup:false});
  assert.equal(app.calls.filter(c=>c.path==='/api/connect').length,1);
  assert.match(app.get('firmware-status').textContent,/Choose Load & play/);
});

test('first install prompts for a USB target and refresh never chooses among multiple devices',async()=>{
  const devices=[{port:'one',serial_number:'serial-1'},{port:'two',serial_number:'serial-2'}];
  const app=await openStudio({devices});
  await app.get('task-first-install').fire('click');
  assert.equal(app.get('port').value,'');
  assert.equal(app.get('firmware-erase').disabled,true);
  assert.match(app.get('firmware-next').textContent,/select the USB device/);
  app.get('port').value='two';await app.get('port').fire('change');
  app.get('firmware-erase').checked=true;await app.get('firmware-erase').fire('change');
  await app.get('refresh-ports').fire('click');
  assert.equal(app.get('port').value,'two');
  assert.equal(app.get('firmware-erase').checked,false);
  app.backend.devices=[];
  await app.get('refresh-ports').fire('click');
  assert.equal(app.get('port').value,'');
  assert.equal(app.get('boot-help').open,true);
  assert.equal(app.get('flash-firmware').disabled,true);
});

test('source first install also needs acknowledgement; update-only ZIP cannot initialize a board', async () => {
  const app=await openStudio();app.backend.firmwareFull=false;
  await app.get('task-update').fire('click');
  app.get('firmware-file').files=[{name:'update.zip',size:1,arrayBuffer:async()=>new Uint8Array([1]).buffer}];
  await app.get('firmware-file').fire('change');
  await app.get('task-first-install').fire('click');
  app.get('firmware-erase').checked=true;await app.get('firmware-erase').fire('change');
  assert.equal(app.get('flash-firmware').disabled,true);
  assert.match(app.get('firmware-status').textContent,/Update only/);
  assert.match(app.get('firmware-next').textContent,/full firmware ZIP/);
  app.get('board').value='xiao';await app.get('board').fire('change');
  app.get('firmware-erase').checked=true;await app.get('firmware-erase').fire('change');
  assert.equal(app.get('install-player').disabled,false);
  await app.get('install-player').fire('click');
  assert.deepEqual(app.calls.find(c=>c.path==='/api/install-player').body,
    {board:'xiao',port:'test-port',mode:'first-install',erase_confirmed:true,backup:false});
  assert.equal(app.get('firmware-erase').checked,false);
});

test('current firmware dropdown stages the exact selected board without building, connecting or flashing',async()=>{
  const app=await openStudio({environment:{idf:false,firmware_tools:true}});
  await app.get('task-update').fire('click');
  assert.equal(app.get('firmware-choice').children.length,3);
  assert.equal(app.get('firmware-choice').value,'');
  assert.equal(app.calls.some(c=>c.path==='/api/firmware/select'),false);
  app.get('firmware-choice').value='amoled';await app.get('firmware-choice').fire('change');
  assert.deepEqual(app.calls.find(c=>c.path==='/api/firmware/select').body,{id:'amoled',sha256:'b'.repeat(64)});
  assert.match(app.get('firmware-status').textContent,/Waveshare.*USB \+ Wi-Fi/s);
  assert.match(app.get('firmware-next').textContent,/AMOLED/);
  assert.equal(app.get('flash-firmware').disabled,false);
  assert.equal(app.calls.some(c=>['/api/install-player','/api/build','/api/firmware/upload','/api/connect'].includes(c.path)),false);
  await app.get('flash-firmware').fire('click');
  assert.deepEqual(app.calls.find(c=>c.path==='/api/firmware/upload').body,{id:'e'.repeat(32),port:'test-port',backup:false});
});

test('refreshing a changed current build clears the old selection and erase consent',async()=>{
  const app=await openStudio();await app.readyArtifact();
  await app.get('task-update').fire('click');
  app.get('firmware-choice').value='xiao';await app.get('firmware-choice').fire('change');
  await app.get('task-first-install').fire('click');
  app.get('firmware-erase').checked=true;await app.get('firmware-erase').fire('change');
  app.backend.firmwareOptions[0].sha256='9'.repeat(64);
  await app.get('refresh-firmware').fire('click');
  assert.equal(app.get('firmware-choice').value,'');assert.equal(app.get('flash-firmware').disabled,true);
  assert.equal(app.get('firmware-erase').checked,false);
  assert.match(app.get('firmware-status').textContent,/changed/);
  assert.equal(app.get('download').disabled,false,'the patch package is preserved');
  app.get('firmware-choice').value='xiao';app.backend.firmwareSelectError='Current firmware changed; refresh the firmware list';
  await app.get('firmware-choice').fire('change');
  assert.equal(app.get('flash-firmware').disabled,true);
  assert.equal(app.calls.some(c=>c.path==='/api/firmware/upload'),false);
});

test('unavailable current builds cannot be selected and custom ZIPs remain supported',async()=>{
  const app=await openStudio();
  await app.get('task-update').fire('click');
  app.backend.firmwareOptions=app.backend.firmwareOptions.map(row=>({...row,available:false,reason:'Rebuild current sources'}));
  await app.get('refresh-firmware').fire('click');
  assert.equal(app.get('firmware-choice').children[1].disabled,true);
  assert.match(app.get('firmware-catalogue-status').textContent,/No current player/);
  app.get('firmware-choice').value='xiao';await app.get('firmware-choice').fire('change');
  assert.equal(app.calls.some(c=>c.path==='/api/firmware/select'),false);
  app.get('firmware-file').files=[{name:'player.zip',size:1,arrayBuffer:async()=>new Uint8Array([1]).buffer}];
  await app.get('firmware-file').fire('change');
  assert.equal(app.get('firmware-choice').value,'');assert.equal(app.get('flash-firmware').disabled,false);
});

test('remote page link uses only a capable player current IPv4 destination and clears on disconnect', async () => {
  const app=await openStudio();
  assert.equal(app.get('remote-player').hidden,true);
  app.backend.device={board:'xiao',generation:1,paused:false,wifi:{connected:true,ip:'192.168.0.101'},remote_control:{version:1,web_started:true,web_port:80,osc_port:1234}};
  await app.runInterval(1800);
  assert.equal(app.get('remote-player').hidden,false);
  assert.equal(app.get('remote-player-link').href,'http://192.168.0.101/');
  assert.match(app.get('remote-osc-address').textContent,/192\.168\.0\.101:1234/);
  app.backend.device.wifi.ip='javascript:alert(1)';await app.runInterval(1800);
  assert.equal(app.get('remote-player').hidden,true);assert.equal(app.get('remote-player-link').href,'');
  app.backend.device=null;await app.runInterval(1800);assert.equal(app.get('remote-player').hidden,true);
});

test('XIAO native16 selection sends the shared ABI with explicit XIAO board and keeps 50 percent startup',async()=>{
  const app=await openStudio();await app.readyArtifact();
  app.get('audio-profile').value='xiao-16000-256-v1';await app.get('audio-profile').fire('change');
  assert.equal(app.get('upload').disabled,true);assert.equal(app.get('initial-volume').value,'50');
  assert.match(app.get('profile-help').textContent,/No XMOS/);
  await app.get('compile').fire('click');
  const body=app.calls.filter(c=>c.path==='/api/build').at(-1).body;
  assert.equal(body.profile,'xiao-16000-256-v1');assert.equal(body.board,'xiao');assert.equal(body.initial_volume,50);
});

test('paired workflow requires explicit inspection and uses only paired endpoints',async()=>{
  const app=await openStudio();await app.get('task-dual').fire('click');await settle();
  assert.equal(app.get('dual-panel').hidden,false);assert.equal(app.get('firmware-panel').hidden,true);
  assert.equal(app.get('firmware-erase-label').hidden,true);assert.equal(app.get('dual-rnbo').disabled,true);
  await app.get('dual-inspect').fire('click');
  assert.equal(app.get('dual-board-id').value,'001122334455');assert.equal(app.get('dual-rnbo').disabled,false);
  await app.get('dual-rnbo').fire('click');
  const action=app.calls.find(c=>c.path==='/api/dual/action');
  assert.deepEqual(action.body,{action:'rnbo',inspection:'paired-review',port:'test-port',rate:16000});
  assert.equal(app.calls.filter(c=>c.path==='/api/firmware/upload'||c.path==='/api/install-player').length,0);
  assert.equal(app.get('dual-rnbo').disabled,true);assert.match(app.get('dual-status').textContent,/Inspect again/);
});

test('paired updates pin the reviewed image; target change invalidates inspection; wrong-rate packages stay blocked',async()=>{
  const app=await openStudio();await app.readyArtifact();await app.get('task-dual').fire('click');await settle();
  await app.get('dual-inspect').fire('click');assert.equal(app.get('dual-upload').disabled,true);
  await app.get('dual-update').fire('click');
  assert.equal(app.calls.find(c=>c.path==='/api/dual/action').body.app_sha256,'a'.repeat(64));
  assert.equal(app.calls.find(c=>c.path==='/api/dual/action').body.backup,false);
  await app.get('dual-inspect').fire('click');await app.get('port').fire('change');
  assert.equal(app.get('dual-update').disabled,true);assert.equal(app.get('dual-board-id').value,'');
});

test('paired RNBO slot backup is also a one-operation opt-in',async()=>{
  const app=await openStudio();await app.get('task-dual').fire('click');await settle();
  await app.get('dual-inspect').fire('click');
  assert.equal(app.get('dual-backup').checked,false);
  app.get('dual-backup').checked=true;await app.get('dual-update').fire('click');
  assert.equal(app.calls.find(c=>c.path==='/api/dual/action').body.backup,true);
  assert.equal(app.get('dual-backup').checked,false);
});

test('matching native16 package can use paired upload and failures require a fresh inspection',async()=>{
  const app=await openStudio();app.backend.result.sample_rate=16000;app.backend.result.profile='voice-pe-16000-256-v1';
  await app.readyArtifact();await app.get('task-dual').fire('click');await settle();await app.get('dual-inspect').fire('click');
  assert.equal(app.get('dual-upload').disabled,false);app.backend.dualActionError='Pair rate differs';
  await app.get('dual-upload').fire('click');
  assert.equal(app.calls.find(c=>c.path==='/api/dual/action').body.job_id,'build1');
  assert.match(app.get('dual-status').textContent,/Pair rate differs/);assert.equal(app.get('dual-upload').disabled,true);
});

test('XIAO 44.1k dual profile sends 44100 ABI and paired inspection selects the real rate',async()=>{
  const app=await openStudio();await app.readyArtifact();app.backend.dualRate=44100;
  app.get('audio-profile').value='xiao-44100';await app.get('audio-profile').fire('change');
  await app.get('compile').fire('click');await app.runTimer(850);
  const body=app.calls.filter(c=>c.path==='/api/build').at(-1).body;
  assert.equal(body.profile,'esp32s3-44100-256-v1');assert.equal(body.board,'xiao');
  assert.match(app.get('profile-help').textContent,/44100 Hz.*256/);
  await app.get('task-dual').fire('click');await settle();await app.get('dual-inspect').fire('click');
  assert.equal(app.get('dual-rate').value,'44100');assert.equal(app.get('dual-upload').disabled,false);
  assert.match(app.get('dual-build').textContent,/44,100/);
  await app.get('dual-upload').fire('click');
  assert.equal(app.calls.find(c=>c.path==='/api/dual/action').body.rate,44100);
  assert.match(app.get('dual-status').textContent,/44,100/);
});


test('native16 firmware choice stages XIAO at its actual rate without flashing',async()=>{
  const app=await openStudio();
  app.backend.firmwareOptions.push({id:'xiao-16000',board:'xiao',name:'XIAO ESP32-S3 · 16 kHz / 256',sample_rate:16000,available:true,sha256:'c'.repeat(64),firmware_elf_sha256:'d'.repeat(64),features:['USB','Wi-Fi','OSC params']});
  await app.get('task-update').fire('click');
  await app.get('refresh-firmware').fire('click');
  app.get('firmware-choice').value='xiao-16000';await app.get('firmware-choice').fire('change');
  assert.match(app.get('firmware-status').textContent,/XIAO.*16 kHz.*OSC params/s);
  assert.equal(app.get('flash-firmware').disabled,false);
  assert.equal(app.calls.some(c=>c.path==='/api/firmware/upload'),false);
  app.backend.firmwareOptions[2].sample_rate=44100;
  await app.get('refresh-firmware').fire('click');
  assert.match(app.get('firmware-catalogue-status').textContent,/not accepted/);
});


test('AMOLED native16 profile retains its board, startup volume and independent firmware choice',async()=>{
  const app=await openStudio();await app.readyArtifact();
  app.get('audio-profile').value='amoled-16000-256-v1';await app.get('audio-profile').fire('change');
  await app.get('compile').fire('click');
  const settings=app.calls.findLast(c=>c.path==='/api/build').body;
  assert.equal(settings.board,'amoled');assert.equal(settings.profile,'amoled-16000-256-v1');assert.equal(settings.initial_volume,50);
  await app.runTimer(850);
  assert.match(app.get('profile-help').textContent,/16 kHz.*touchscreen/);
  app.backend.firmwareOptions.push({id:'amoled-16000',board:'amoled',name:'Waveshare AMOLED 1.8 V2 · 16 kHz / 256',sample_rate:16000,available:true,sha256:'c'.repeat(64),firmware_elf_sha256:'d'.repeat(64),features:['USB','Wi-Fi','Patch-area touch']});
  await app.get('task-update').fire('click');await app.get('refresh-firmware').fire('click');
  app.get('firmware-choice').value='amoled-16000';await app.get('firmware-choice').fire('change');
  assert.match(app.get('firmware-status').textContent,/AMOLED.*16 kHz.*Patch-area touch/s);
  assert.equal(app.calls.some(c=>c.path==='/api/firmware/upload'),false);
});

test('network node discovery is explicit and group volume sends one pinned batch without changing the selected connection',async()=>{
  const app=await openStudio();app.get('transport').value='usb';
  assert.equal(app.calls.some(c=>c.path.startsWith('/api/nodes/')),false);
  app.get('network-nodes').open=true;await app.get('network-nodes').fire('toggle');
  assert.equal(app.get('nodes-subnet').value,'192.168.1.0/24');
  assert.equal(app.calls.some(c=>c.path==='/api/nodes/scan'||c.path==='/api/nodes/volume'),false);
  assert.equal(app.get('nodes-apply').disabled,true);
  await app.get('nodes-scan').fire('click');
  assert.equal(app.get('nodes-list').children.length,3);
  assert.match(app.get('nodes-status').textContent,/Found 3 nodes; 2 ready/);
  app.get('nodes-volume').value='13';await app.get('nodes-volume').fire('input');
  assert.match(app.get('nodes-apply').textContent,/Set 2 nodes to 13%/);
  assert.equal(app.calls.some(c=>c.path==='/api/nodes/volume'),false);
  await app.get('nodes-apply').fire('click');
  assert.deepEqual(app.calls.find(c=>c.path==='/api/nodes/volume').body,{scan:'node-review',value:13});
  assert.match(app.get('nodes-status').textContent,/Confirmed 2\/2 nodes at 13%/);
  assert.equal(app.get('nodes-apply').disabled,false,'confirmed batches return a fresh token for another explicit change');
  assert.equal(app.calls.some(c=>['/api/connect','/api/wifi/connect','/api/upload','/api/control'].includes(c.path)),false);
  assert.equal(app.get('transport').value,'usb');
});

test('node volume rejects invalid input and changed subnets discard the reviewed targets',async()=>{
  const app=await openStudio();app.get('nodes-subnet').value='192.168.1.0/24';
  await app.get('nodes-subnet').fire('input');await app.get('nodes-scan').fire('click');
  for(const value of ['', '-1','101','0.5','abc']) {
    app.get('nodes-volume').value=value;await app.get('nodes-volume').fire('input');
    assert.equal(app.get('nodes-apply').disabled,true);
  }
  app.get('nodes-volume').value='0';await app.get('nodes-volume').fire('input');
  assert.equal(app.get('nodes-apply').disabled,false);
  app.get('nodes-subnet').value='192.168.2.0/24';await app.get('nodes-subnet').fire('input');
  assert.equal(app.get('nodes-apply').disabled,true);assert.equal(app.get('nodes-list').children.length,0);
});

test('partial node volume failure requires a new scan and is never retried automatically',async()=>{
  const app=await openStudio();app.get('nodes-subnet').value='192.168.1.0/24';
  await app.get('nodes-subnet').fire('input');await app.get('nodes-scan').fire('click');
  app.backend.nodeVolumeHandler=()=>({scan:null,controllable:0,confirmed:1,attempted:2,skipped:1,nodes:[]});
  await app.get('nodes-apply').fire('click');
  assert.match(app.get('nodes-status').textContent,/Confirmed 1\/2/);
  assert.match(app.get('nodes-status').textContent,/may have changed/);
  assert.equal(app.get('nodes-apply').disabled,true);
  await app.runInterval(1800);await app.runInterval(6000);
  assert.equal(app.calls.filter(c=>c.path==='/api/nodes/volume').length,1);
});

test('group volume locks other actions while pending and lost HTTP replies require discovery again',async()=>{
  const app=await openStudio();app.get('nodes-subnet').value='192.168.1.0/24';
  await app.get('nodes-subnet').fire('input');await app.get('nodes-scan').fire('click');
  let reject;
  app.backend.nodeVolumeHandler=()=>new Promise((_,fail)=>{reject=fail;});
  const pending=app.get('nodes-apply').fire('click');await settle();
  assert.equal(app.get('nodes-apply').disabled,true);assert.equal(app.get('nodes-scan').disabled,true);
  assert.equal(app.get('task-first-install').disabled,true);
  reject(Error('Connection lost'));await pending;
  assert.equal(app.get('nodes-apply').disabled,true);
  assert.match(app.get('nodes-status').textContent,/Scan again/);
});

test('fresh installs can enroll saved Wi-Fi while updates retain existing board settings',async()=>{
  const app=await openStudio({installWifi:{configured:true,ssid:'Fixture LAN',open_network:false}});
  assert.equal(app.get('install-wifi-password').value,'');
  await app.get('task-first-install').fire('click');
  assert.equal(app.get('install-wifi-panel').hidden,false);assert.equal(app.get('install-wifi-use').checked,true);
  app.get('firmware-file').files=[{name:'full.zip',size:1,arrayBuffer:async()=>new Uint8Array([1]).buffer}];
  await app.get('firmware-file').fire('change');
  app.get('firmware-erase').checked=true;await app.get('firmware-erase').fire('change');
  assert.match(app.get('flash-firmware').textContent,/set up Wi-Fi/);
  app.backend.installWifiResult={requested:true,connected:true,ip:'192.168.1.23'};
  await app.get('flash-firmware').fire('click');
  const first=app.calls.find(c=>c.path==='/api/firmware/upload').body;
  assert.equal(first.wifi_setup,true);assert.equal(first.backup,false);
  assert.equal('password' in first,false);assert.equal('ssid' in first,false);
  assert.equal(app.get('install-wifi-use').checked,true,'retain the batch-install preference for the next chip');
  assert.match(app.get('firmware-status').textContent,/Wi-Fi connected.*board paired/);
  await app.get('task-update').fire('click');
  assert.equal(app.get('install-wifi-panel').hidden,true);
  await app.get('flash-firmware').fire('click');
  assert.equal('wifi_setup' in app.calls.filter(c=>c.path==='/api/firmware/upload').at(-1).body,false);
});

test('saving installation Wi-Fi clears password before sending and never restores its value',async()=>{
  const app=await openStudio();await app.get('task-first-install').fire('click');
  app.get('install-wifi-ssid').value='Fixture LAN';await app.get('install-wifi-ssid').fire('input');
  app.get('install-wifi-password').value='fixture-password-only';await app.get('install-wifi-password').fire('input');
  app.backend.installWifiSaveHandler=body=>{
    assert.equal(app.get('install-wifi-password').value,'');
    assert.deepEqual(body,{ssid:'Fixture LAN',password:'fixture-password-only',keep_password:false});
    return {configured:true,ssid:'Fixture LAN',open_network:false};
  };
  await app.get('install-wifi-save').fire('click');
  assert.equal(app.get('install-wifi-password').value,'');assert.equal(app.get('install-wifi-use').checked,true);
  assert.equal(app.get('install-wifi-status').textContent.includes('fixture-password-only'),false);
  app.backend.installWifiSaveHandler=body=>{
    assert.equal(body.keep_password,true);assert.equal(body.password,'');
    return {configured:true,ssid:'Fixture LAN',open_network:false};
  };
  await app.get('install-wifi-save').fire('click');
});

test('unsaved Wi-Fi edits block enrollment until saved, with an explicit per-install opt out',async()=>{
  const app=await openStudio({installWifi:{configured:true,ssid:'Fixture LAN',open_network:false}});
  await app.get('task-first-install').fire('click');
  app.get('firmware-file').files=[{name:'full.zip',size:1,arrayBuffer:async()=>new Uint8Array([1]).buffer}];
  await app.get('firmware-file').fire('change');
  app.get('firmware-erase').checked=true;await app.get('firmware-erase').fire('change');
  app.get('install-wifi-ssid').value='Other LAN';await app.get('install-wifi-ssid').fire('input');
  assert.equal(app.get('flash-firmware').disabled,true);assert.match(app.get('firmware-next').textContent,/Save the changed Wi-Fi/);
  app.get('install-wifi-use').checked=false;await app.get('install-wifi-use').fire('change');
  assert.equal(app.get('flash-firmware').disabled,false);
  await app.get('flash-firmware').fire('click');
  assert.equal('wifi_setup' in app.calls.find(c=>c.path==='/api/firmware/upload').body,false);
});

test('Wi-Fi setup failure is shown as a successful firmware install needing setup, not another flash',async()=>{
  const app=await openStudio({installWifi:{configured:true,ssid:'Fixture LAN',open_network:false}});
  await app.get('task-first-install').fire('click');
  app.get('firmware-file').files=[{name:'full.zip',size:1,arrayBuffer:async()=>new Uint8Array([1]).buffer}];
  await app.get('firmware-file').fire('change');
  app.get('firmware-erase').checked=true;await app.get('firmware-erase').fire('change');
  app.backend.installWifiResult={requested:true,configured:true,connected:false,warning:'Firmware installed; finish Wi-Fi over USB. Reflashing is not needed.'};
  await app.get('flash-firmware').fire('click');
  assert.match(app.get('firmware-status').textContent,/Reflashing is not needed/);
  assert.equal(app.calls.filter(c=>c.path==='/api/firmware/upload').length,1);
});

test('global restart is explicit, capability-gated and reports partial failures',async()=>{
  const app=await openStudio();app.get('nodes-subnet').value='192.168.1.0/24';
  app.backend.nodeScanHandler=()=>({scan:'restart-review',controllable:2,restartable:1,nodes:[]});
  await app.get('nodes-subnet').fire('input');await app.get('nodes-scan').fire('click');
  assert.equal(app.calls.some(c=>c.path==='/api/nodes/restart'),false);
  assert.equal(app.get('nodes-restart').disabled,false);
  app.get('nodes-volume').value='';await app.get('nodes-volume').fire('input');
  assert.equal(app.get('nodes-restart').disabled,false,'restart needs no volume input');
  app.backend.nodeRestartHandler=()=>({scan:null,controllable:0,restartable:0,confirmed:0,attempted:1,skipped:1,nodes:[]});
  await app.get('nodes-restart').fire('click');
  assert.deepEqual(app.calls.find(c=>c.path==='/api/nodes/restart').body,{scan:'restart-review'});
  assert.match(app.get('nodes-status').textContent,/0\/1/);assert.match(app.get('nodes-status').textContent,/may have restarted/);
  assert.equal(app.get('nodes-restart').disabled,true);
  assert.equal(app.calls.filter(c=>c.path==='/api/nodes/restart').length,1);
});

test('selected patch restart is capability-gated and retains target and volume',async()=>{
  const app=await openStudio();await app.get('connect').fire('click');
  assert.equal(app.get('restart-patch').disabled,true);
  Object.assign(app.backend.device,{patch_restart_version:1,main:{name:'Saved patch'},volume:3,paused:true});
  await app.runInterval(1800);assert.equal(app.get('restart-patch').disabled,false);
  app.backend.controlHandler=body=>{
    assert.equal(body.action,'restart');app.backend.device.generation++;app.backend.device.paused=false;return app.snapshot();
  };
  await app.get('restart-patch').fire('click');
  const command=app.calls.find(c=>c.path==='/api/control').body;
  assert.deepEqual(command,{action:'restart',target:{device_id:'001122334455',transport:'usb'}});
  assert.equal(app.backend.device.volume,3);assert.match(app.get('restart-status').textContent,/restarted and playing/);
  assert.equal(app.calls.some(c=>c.path==='/api/upload'),false);
});
