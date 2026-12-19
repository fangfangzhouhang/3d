import assert from 'node:assert/strict';
import {spawn} from 'node:child_process';
import {createRequire} from 'node:module';
import {once} from 'node:events';
import {mkdir,mkdtemp,readFile,readdir,writeFile} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {createInterface} from 'node:readline';
import test from 'node:test';
import {fileURLToPath} from 'node:url';

const project=fileURLToPath(new URL('../../',import.meta.url));
const evidence=process.env.MCV_MANUAL_OUTPUT||join(project,'output','real-jog-console-qa');
const require=createRequire(import.meta.url);
const {chromium}=require(process.env.MCV_PLAYWRIGHT_PATH||join(tmpdir(),'mcv-delta5-tools/node_modules/playwright'));
const python=process.env.MCV_QA_PYTHON||'python';
const executablePath=process.env.MCV_QA_BROWSER||(process.platform==='win32'?
  'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe':undefined);

// Only this test fixture instantiates a Real-mode bridge. The constructor of a
// physical pyserial port is replaced for the entire lifetime of the listener.
const fixture=String.raw`
from pathlib import Path
import json
import sys
import threading
from unittest.mock import patch

sys.path.insert(0, str(Path.cwd() / 'test'))
root, mode = Path(sys.argv[1]), sys.argv[2]
wire = root / 'wire.jsonl'
opened = 0

def record(value):
    with wire.open('a', encoding='utf-8') as stream:
        stream.write(json.dumps(value) + '\n')

def fake_port(**settings):
    from fake_f407 import PoweredF407

    global opened
    assert mode == 'real' and settings['port'] == 'COM987', settings
    opened += 1
    number = opened
    record({'port': number, 'event': 'open'})

    class Port(PoweredF407):
        release = threading.Event()
        waiting = False

        def _reply(self, command):
            if command == 'READZ':
                status = root / 'z_limits.json'
                limits = json.loads(status.read_text(encoding='utf-8')) if status.exists() else {}
                self.motor_power = limits.get('power', True)
                self.power_loss_count = limits.get('loss', 0)
                line = super()._reply(command)
                return (line.replace('UP=0', 'UP=' + str(int(bool(limits.get('up')))))
                        .replace('DOWN=0', 'DOWN=' + str(int(bool(limits.get('down'))))))
            # Only this exact, guarded return from the previous 10 step rise is expected.
            if command == 'PULSEZ 10 DOWN 10 0 6400' and self.motor_power and not self._motion_denial():
                self._active = {'Z': 10}
                self.safety = 'EXECUTING'
                return 'STEPZ_START N=10 DOWN'
            return super()._reply(command)

        def write(self, payload):
            command = payload.decode('ascii').strip()
            record({'port': number, 'event': 'write', 'command': command})
            count = super().write(payload)
            if command == 'STOP':
                self.release.set()
            return count

        def readline(self):
            if self.writes[-1].strip() == b'MOVEXY 0 FWD 10 FWD' and not self.waiting:
                self.waiting = True
                record({'port': number, 'event': 'waiting_for_move_reply'})
                if not self.release.wait(15):
                    raise TimeoutError('fixture did not receive STOP')
            return super().readline()

    return Port()

def unexpected_camera(*args, **kwargs):
    raise AssertionError('console fixture must never open a camera')

with patch('serial.Serial', side_effect=fake_port), \
     patch('demo.mv_camera.MindVisionFrames', side_effect=unexpected_camera):
    from demo.web_bridge import Bridge, Server

    bridge = Bridge(root / 'bridge', mode=mode, serial_port='COM987' if mode == 'real' else None,
                    config_path=root / 'kiosk.json', timeout=12, tick=.01)
    # Isolate the light channel as well. No real UART may be opened by this fixture.
    from demo.light_controller import LightController
    bridge.light_controller.close()
    bridge.light_controller = LightController(mock=True, default_percent=36, on_change=bridge._publish)
    server = Server(('127.0.0.1', 0), bridge)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    print('READY http://127.0.0.1:' + str(server.server_port), flush=True)
    try:
        sys.stdin.buffer.read(1)
    finally:
        bridge.close()
        server.shutdown()
        server.server_close()
        thread.join()
`;

async function start(t,mode,viewport,options={}){
  await mkdir(evidence,{recursive:true});
  const root=await mkdtemp(join(evidence,mode+'-'));
  // Never mount a real archive or light port while exercising the production bridge.
  await writeFile(join(root,'kiosk.json'),JSON.stringify({...options.kioskConfig,
    archive_dir:null,capture_dir:null,run_archive_dir:null,light_port:null}),'utf8');
  if(options.zLimits!==undefined){
    await writeFile(join(root,'z_limits.json'),JSON.stringify(options.zLimits),'utf8');
  }
  const processFixture=spawn(python,['-B','-u','-c',fixture,root,mode],{
    cwd:project,windowsHide:true,
    env:{...process.env,PYTHONUTF8:'1',MCV_DATA_DIR:join(root,'dataset')},
  });
  let stderr='',browser;
  processFixture.stderr.setEncoding('utf8');
  processFixture.stderr.on('data',chunk=>{stderr+=chunk});
  const closed=once(processFixture,'close');
  closed.catch(()=>{});
  t.after(async()=>{
    // End the bridge's event stream before closing the browser transport.
    if(processFixture.exitCode===null&&processFixture.stdin.writable)processFixture.stdin.end();
    const timeout=setTimeout(()=>processFixture.kill(),5000);
    let result;
    try{
      result=await closed;
    }finally{
      clearTimeout(timeout);
      await browser?.close();
    }
    assert.equal(result[0],0,stderr||'bridge fixture failed');
  });
  const lines=createInterface({input:processFixture.stdout});
  let url;
  for await(const line of lines){if(line.startsWith('READY ')){url=line.slice(6);break}}
  assert.ok(url,stderr||'bridge did not report a loopback address');
  browser=await chromium.launch({headless:true,executablePath});
  const page=await browser.newPage({viewport,hasTouch:true});
  page.setDefaultTimeout(10000);
  const posts=[],errors=[];
  page.on('pageerror',error=>errors.push(error.message));
  page.on('request',request=>{
    if(request.method()==='POST')posts.push({path:new URL(request.url()).pathname,...request.postDataJSON()});
  });
  await page.goto(url+'/#jog');
  await page.waitForFunction(expected=>document.querySelector('mcv-shell').state?.mode===expected,mode);
  const consoleView=page.locator('.jog-console');
  const answer=async kind=>{
    await page.waitForFunction(expected=>document.querySelector('mcv-shell').state?.confirmation?.kind===expected,kind);
    await page.locator('mcv-confirm').getByRole('button',{name:'确认',exact:true}).click();
  };
  const tools=async()=>{
    const menu=consoleView.locator('.manual-menu');
    if(await menu.getAttribute('open')===null)await menu.locator(':scope > summary').click();
  };
  const zero=async()=>{
    await tools();
    await consoleView.getByRole('button',{name:'人工归零',exact:true}).click();
    await answer('zero');
    await page.waitForFunction(()=>{const s=document.querySelector('mcv-shell').state;return s.position.known&&!s.busy});
  };
  const wire=async()=>{
    try{return (await readFile(join(root,'wire.jsonl'),'utf8')).split('\n').slice(0,-1).map(JSON.parse)}
    catch(error){if(error.code==='ENOENT')return [];throw error}
  };
  const onceButton=consoleView.getByRole('button',{name:'武装',exact:true});
  const arm=async (button,mode)=>{
    await button.click();
    await page.waitForFunction(expected=>{
      const state=document.querySelector('mcv-shell').state;
      // The state stream can publish the grant before the POST and its refresh
      // have completed. The panel intentionally locks motion until both finish.
      return state.armed&&state.arm_mode===expected&&!state.busy&&!document.querySelector('mcv-jog').view.sending;
    },mode);
  };
  const openDirections=async()=>{
    await consoleView.locator('[data-xy-directions]').waitFor();
    assert.equal(await consoleView.locator('mcv-touch-knob').count(),0);
  };
  const gear=name=>consoleView.locator('[data-gears]').getByRole('button',{name,exact:true});
  const direction=name=>consoleView.getByRole('button',{name,exact:true});
  const reading=name=>consoleView.locator(`[data-axis-reading="${name}"]`);
  const armOnce=()=>arm(onceButton,'once');
  const armSession=async()=>{await tools();await arm(consoleView.getByRole('button',{name:'持续武装',exact:true}),'session')};
  t.diagnostic(`Substitute console artifacts in ${root}`);
  return {root,page,consoleView,posts,answer,zero,wire,errors,openDirections,armOnce,armSession,onceButton,tools,gear,direction,reading};
}

async function waitForWire(wire,predicate){
  const end=Date.now()+8000;
  while(Date.now()<end){
    const records=await wire();
    if(predicate(records))return records;
    await new Promise(resolve=>setTimeout(resolve,30));
  }
  assert.fail('serial replacement did not reach the requested state');
}

function assertIntents(posts,start,names){
  assert.deepEqual(posts.slice(start).map(post=>post.intent),names);
  assert.ok(posts.every(post=>post.path==='/api/intents'),JSON.stringify(posts.map(post=>post.path)));
}

async function waitForPosition(page,{armMode,...position}){
  await page.waitForFunction(({armMode,...position})=>{
    const state=document.querySelector('mcv-shell').state;
    return !state.busy&&!state.confirmation&&state.arm_mode===armMode&&state.position.known&&
      Object.entries(position).every(([key,value])=>state.position[key]===value);
  },{armMode,...position});
}

test('Real console uses explicit one-shot confirmation, ledger and same-connection STOP', {timeout:90000}, async t=>{
  const {root,page,consoleView,posts,answer,zero,wire,errors,openDirections,armOnce,gear,direction,reading}=await start(t,'real',{width:1024,height:600});
  const stop=page.locator('.manual-control-heading button.global-stop');
  await openDirections();
  const mode=page.locator('.manual-control-heading [data-bridge-mode]');
  assert.ok(await mode.isVisible());
  assert.equal(await mode.textContent(),'实机 · 急停待验');
  assert.equal(await page.evaluate(()=>document.querySelector('mcv-shell').state.mode),'real');
  assert.equal(await consoleView.locator('[data-action="slide.open"]').count(),0);
  assert.equal(await consoleView.locator('button[data-action="jog"]').count(),0,
    'direction buttons must use the bound motion action and never bypass it');
  assert.equal(await direction('X+').isDisabled(),true);
  assert.match(await reading('X').innerText(),/—/);
  await zero();
  assert.equal(await direction('X+').isDisabled(),true,'zeroing does not automatically arm');
  assert.equal(await gear('100 步').getAttribute('aria-pressed'),'true');
  assert.deepEqual(await consoleView.getByRole('group',{name:'步长档位'}).getByRole('button').allTextContents(),
    ['1 步','10 步','100 步','1000 步','6400 步']);
  await gear('10 步').click();
  for(const [name,axis,sign] of [['Y−','Y',-1],['X−','X',-1],['X+','X',1],['Y+','Y',1]]){
    const control=direction(name),box=await control.boundingBox();
    assert.ok(box&&box.width>=44&&box.height>=44,name+' must be a touch target');
    const args=JSON.parse(await control.getAttribute('data-args'));
    assert.deepEqual(args,{axis,sign});
  }
  await page.locator('#modal .overlay').waitFor({state:'hidden'});
  await page.screenshot({path:join(root,'real-ready.png')});

  let startIndex=posts.length;
  await armOnce();
  await direction('X+').click();
  await page.locator('mcv-confirm').waitFor();
  assert.equal(await direction('Y+').isDisabled(),true);
  const readOnly=new Set(['HELLO','MCV1|INFO','READZ']);
  assert.ok((await wire()).every(r=>r.event==='open'||readOnly.has(r.command)),
    'power polling may read status, but confirmation must precede ARM and motion');
  await answer('motion');
  await waitForPosition(page,{x_steps:10,y_steps:0,armMode:null});
  assertIntents(posts,startIndex,['arm','jog','confirm']);
  assert.deepEqual(posts[startIndex].args,{});
  assert.deepEqual(posts[startIndex+1].args,{dx:1,dy:0,steps:10,source:'knob'});
  assert.equal(posts[startIndex+2].args.answer,true);
  assert.match(await reading('X').innerText(),/X 10/);
  assert.equal(await consoleView.locator('[data-distance-receipt]').innerText(),'上次 X+ · 10 步 ≈ 31.25 μm');

  startIndex=posts.length;
  await armOnce();
  await direction('X−').click(); // Return from +10; a negative target from zero is rejected before confirmation.
  await page.locator('mcv-confirm').waitFor();
  await stop.click(); // The global STOP must remain reachable over confirmation.
  await page.waitForFunction(()=>{const s=document.querySelector('mcv-shell').state;return s.stopped&&!s.busy&&!s.confirmation});
  assertIntents(posts,startIndex,['arm','jog','stop']);
  assert.deepEqual((await wire()).filter(r=>r.command==='ARM'||/^(PULSEZ|MOVEXY) /.test(r.command)).map(r=>r.command),
    ['ARM','MOVEXY 10 FWD 0 FWD'],'cancelling while confirming must not dispatch again');
  await zero();

  startIndex=posts.length;
  await armOnce();
  await direction('Y+').click();
  await answer('motion');
  await waitForWire(wire,rows=>rows.some(row=>row.event==='waiting_for_move_reply'));
  assert.equal(await direction('X+').isDisabled(),true);
  await stop.click();
  await page.waitForFunction(()=>{const s=document.querySelector('mcv-shell').state;return !s.busy&&s.stopped&&!s.position.known});
  assertIntents(posts,startIndex,['arm','jog','confirm','stop']);
  assert.deepEqual(posts[startIndex+1].args,{dx:0,dy:1,steps:10,source:'knob'},'step selection must survive bridge state updates');
  assert.match(await reading('X').innerText(),/—/);
  const rows=await wire();
  const second=rows.filter(r=>r.port===rows.find(row=>row.event==='waiting_for_move_reply').port);
  assert.deepEqual(second.slice(0,11).map(row=>row.command||row.event),
    ['open','HELLO','MCV1|INFO','MCV1|INFO','READZ','ARM','MCV1|INFO','READZ',
     'MOVEXY 0 FWD 10 FWD','waiting_for_move_reply','STOP']);
  const receiptDir=join(root,'bridge','jog');
  const receipts=[];
  const runs=await readdir(receiptDir);
  for(const name of runs){
    const path=join(receiptDir,name);
    if((await readdir(path)).includes('stage2_receipt.json')){
      receipts.push(JSON.parse(await readFile(join(path,'stage2_receipt.json'),'utf8')));
    }
  }
  assert.equal(runs.length,3);
  assert.equal(receipts.length,2,'cancelling the confirmation must leave no movement receipt');
  const stopped=receipts.find(record=>record.error?.reason_code==='OPERATOR_STOPPED');
  assert.ok(stopped,'the stopped movement must have an operator-stop receipt');
  assert.deepEqual(stopped.error.sent_lines,[]);
  assert.equal(stopped.position_after.known,false);
  assert.deepEqual(errors,[]);
});

test('Mock console keeps its slide entry and a failed or interrupted arm cannot dispatch a jog', {timeout:90000}, async t=>{
  const {root,page,consoleView,posts,answer,zero,wire,errors,openDirections,armOnce,onceButton,direction}=await start(t,'mock',{width:600,height:1024});
  assert.equal(await page.locator('.manual-control-heading [data-bridge-mode]').textContent(),'模拟');
  const returnToFlow=consoleView.getByRole('button',{name:'退出',exact:true});
  const openManual=page.locator('#header').getByRole('button',{name:'手动控制',exact:true});
  const waitForRoute=id=>page.waitForFunction(route=>document.querySelector('mcv-shell').route===route,id);
  await returnToFlow.click();
  await waitForRoute('work');
  await page.locator('mcv-shell').evaluate(async shell=>{
    await shell.send('camera.open');
    await shell.send('detect');
  });
  await waitForRoute('review');
  const beforeNav=posts.length;
  await openManual.click();
  await waitForRoute('jog');
  await returnToFlow.click();
  await waitForRoute('review');
  assert.equal(await page.locator('mcv-shell').evaluate(shell=>shell.state.phase),'review');
  assert.deepEqual(posts.slice(beforeNav),[],'tool navigation never sends a bridge intent');
  await openManual.click();
  await waitForRoute('jog');
  await openDirections();
  assert.equal(await consoleView.locator('[data-action="slide.open"]').count(),1);
  await zero();
  await armOnce();
  let startIndex=posts.length;
  await direction('X+').click();
  await answer('motion');
  await waitForPosition(page,{x_steps:100,armMode:null});
  assertIntents(posts,startIndex,['jog','confirm']);
  assert.deepEqual(posts[startIndex].args,{dx:1,dy:0,steps:100,source:'knob'});
  await page.locator('#modal .overlay').waitFor({state:'hidden'});
  await page.screenshot({path:join(root,'mock-ready.png')});

  await page.route('**/api/intents',route=>route.request().postDataJSON().intent==='arm'?
    route.fulfill({status:409,json:{message:'测试：武装请求被拒绝'}}):route.continue());
  startIndex=posts.length;
  await onceButton.click();
  await page.getByRole('status').filter({hasText:'测试：武装请求被拒绝'}).waitFor();
  assert.equal(await direction('Y+').isDisabled(),true);
  assertIntents(posts,startIndex,['arm']);
  await page.unroute('**/api/intents');
  let responseReady,releaseResponse;
  const armed=new Promise(resolve=>{responseReady=resolve});
  const deliverArm=new Promise(resolve=>{releaseResponse=resolve});
  const holdArm=async route=>{
    if(route.request().postDataJSON().intent!=='arm')return route.continue();
    const response=await route.fetch();
    responseReady(response.ok());
    await deliverArm;
    await route.fulfill({response});
  };
  await page.route('**/api/intents',holdArm);
  startIndex=posts.length;
  try{
    await onceButton.click();
    assert.equal(await armed,true);
    await page.locator('.manual-control-heading button.global-stop').click();
    await page.waitForFunction(()=>document.querySelector('mcv-shell').state?.stopped);
  }finally{
    releaseResponse();
    await page.unrouteAll({behavior:'wait'});
  }
  await page.waitForFunction(()=>{
    const state=document.querySelector('mcv-shell').state;
    return state.stopped&&!state.armed&&!state.busy&&!state.position.known;
  });
  assert.equal(await direction('X+').isDisabled(),true);
  assertIntents(posts,startIndex,['arm','stop']);
  assert.deepEqual(await wire(),[],'Mock must never use the pyserial replacement factory');
  assert.deepEqual(errors,[]);
});

test('Real Z uses sustained arm and the one-screen buttons, with confirmation, clipping and limits', {timeout:90000}, async t=>{
  const {root,page,consoleView,posts,answer,wire,errors,openDirections,armOnce,armSession,tools,gear,direction,reading}=await start(t,'real',{width:1024,height:600},{
    kioskConfig:{z_upper_limit_fitted:true,z_lower_limit_fitted:false,
      z_soft_limit:{enabled:true,floor_steps:0,max_down_steps:6400}},zLimits:{up:false}});
  const up=direction('Z+'),down=direction('Z−');
  const zeroDialog=page.getByRole('dialog',{name:'记录人工零点？',exact:true});
  const motionDialog=page.getByRole('dialog',{name:'确认点动？',exact:true});
  const waitAt=(z,armMode=null)=>waitForPosition(page,{z_steps:z,z_mm:z/1000,armMode});

  await openDirections();
  await gear('10 步').click();
  assert.equal(await up.isDisabled(),true);
  assert.equal(await down.isDisabled(),true);
  assert.match(await reading('Z').innerText(),/—/);
  assert.equal(await gear('10 步').getAttribute('aria-pressed'),'true');
  await tools();
  assert.match(await consoleView.innerText(),/计数零点不代表物理限位/);
  await consoleView.getByRole('button',{name:'人工归零',exact:true}).click();
  await zeroDialog.waitFor();
  assert.match(await zeroDialog.innerText(),/Z 已在最低点/);
  await answer('zero');
  await waitAt(0);
  assert.equal(await up.isDisabled(),true,'zero sets the ledger without arming');
  assert.equal(await down.isDisabled(),true);
  assert.match(await reading('Z').innerText(),/Z 0/);
  for(const control of [up,down,gear('6400 步')]){
    const box=await control.boundingBox();
    assert.ok(box&&box.width>=44&&box.height>=44,'Z controls must be touch targets');
  }
  await page.locator('#modal .overlay').waitFor({state:'hidden'});
  const viewport = page.viewportSize();
  const previewBox = await consoleView.locator('[data-manual-camera]').boundingBox();
  const axesBox = await consoleView.locator('.manual-axes').boundingBox();
  assert.ok(previewBox && axesBox && previewBox.x + previewBox.width <= axesBox.x);
  assert.ok(axesBox.y >= 0 && axesBox.y + axesBox.height <= viewport.height);
  await page.screenshot({path:join(root,'real-z-ready.png')});

  let startIndex=posts.length;
  await armOnce();
  await up.click();
  await motionDialog.waitFor();
  assert.match(await motionDialog.innerText(),/Z 轴上行 10 步（≈0\.010 mm）/);
  assert.equal(await direction('X+').isDisabled(),true);
  const movement=async()=>(await wire()).filter(row=>/^(PULSEZ|MOVEXY) /.test(row.command));
  assert.deepEqual(await movement(),[],'limit polls are read-only, Z confirmation must precede motion');
  await motionDialog.getByRole('button',{name:'取消',exact:true}).click();
  await waitAt(0);
  assertIntents(posts,startIndex,['arm','jog','confirm']);
  assert.equal(posts[startIndex+2].args.answer,false);
  assert.deepEqual(await movement(),[],'a rejected motion writes no serial commands');

  startIndex=posts.length;
  await armOnce();
  await up.click();
  await answer('motion');
  await waitAt(10);
  assertIntents(posts,startIndex,['arm','jog','confirm']);
  assert.deepEqual(posts[startIndex+1].args,{direction:'UP',steps:10,source:'knob'});
  assert.match(await reading('Z').innerText(),/Z 10/);
  const motionPort=(await movement())[0].port;
  const first=(await wire()).filter(row=>row.port===motionPort&&row.event==='write').map(row=>row.command);
  assert.deepEqual(first.slice(0,8),['HELLO','MCV1|INFO','MCV1|INFO','READZ','ARM','MCV1|INFO','READZ','PULSEZ 10 UP']);
  assert.ok(first.includes('READZ'));
  assert.ok(first.every(command=>!command.startsWith('MOVEXY')));

  startIndex=posts.length;
  await armSession();
  await down.click();
  await waitAt(0,'session');
  assert.deepEqual((await movement()).map(r=>r.command),['PULSEZ 10 UP','PULSEZ 10 DOWN 10 0 6400']);
  assert.equal(await down.isDisabled(),true);
  const beforeLowerEdge=posts.length;
  await down.evaluate(node=>node.click());
  assert.equal(posts.length,beforeLowerEdge,'lower edge cannot send an outward move');
  await gear('6400 步').click();
  for(const z of [6400,12800,19200]) {
    await up.click();
    await waitAt(z,'session');
  }
  await gear('10 步').click();
  await up.click();
  await waitAt(19210,'session');
  await gear('6400 步').click();
  const beforeClip=(await wire()).length;
  await up.click();
  await waitAt(20000,'session');
  const sustained=posts.slice(startIndex);
  assertIntents(posts,startIndex,['arm','jog','jog','jog','jog','jog','jog']);
  assert.deepEqual(sustained[0].args,{mode:'session'});
  assert.deepEqual(sustained.slice(1).map(post=>[post.args.direction,post.args.steps,post.args.source]),
    [['DOWN',10,'knob'],['UP',6400,'knob'],['UP',6400,'knob'],['UP',6400,'knob'],['UP',10,'knob'],['UP',6400,'knob']]);
  const lastRequest=sustained.at(-1).request_id;
  await page.waitForFunction(id=>document.querySelector('mcv-shell').state.logs.some(row=>row.knob_jog?.request_id===id),lastRequest);
  const receipt=await page.evaluate(id=>document.querySelector('mcv-shell').state.logs.find(row=>row.knob_jog?.request_id===id).knob_jog,lastRequest);
  assert.equal(receipt.outcome,'clipped');
  assert.equal(receipt.requested_steps,6400);
  assert.equal(receipt.actual_steps,790);
  assert.equal(await consoleView.locator('[data-distance-z]').innerText(),'Z ≈ 6.4 mm');
  assert.equal(await consoleView.locator('[data-distance-receipt]').innerText(),'上次 Z+ · 削边 790 步 ≈ 790 μm');
  await gear('1 步').click();
  assert.equal(await consoleView.locator('[data-distance-z]').innerText(),'Z ≈ 1 μm');
  assert.equal(await consoleView.locator('[data-distance-receipt]').innerText(),'上次 Z+ · 削边 790 步 ≈ 790 μm');
  const clipWires=(await wire()).slice(beforeClip).filter(row=>row.command?.startsWith('PULSEZ '));
  assert.deepEqual(clipWires.map(row=>row.command),['PULSEZ 790 UP']);
  assert.match(await reading('Z').innerText(),/Z 20000/);
  assert.equal(await up.isDisabled(),true);
  assert.equal(await down.isEnabled(),true);
  assert.equal(await direction('X+').isEnabled(),true);
  const beforeUpperEdge=posts.length;
  await up.evaluate(node=>node.click());
  assert.equal(posts.length,beforeUpperEdge,'upper edge cannot send an outward move');
  await tools();
  await consoleView.locator('details[data-receipt-fold] > summary').click();
  assert.match(await consoleView.locator('[data-intent-log]').innerText(),/削边[^\n]*790/);
  await consoleView.locator('[data-intent-log]').scrollIntoViewIfNeeded();
  await page.screenshot({path:join(root,'real-z-clipped.png')});
  assert.deepEqual(errors,[]);
});


test('Real console Z limit indicators show only fitted axis independently', {timeout:90000}, async t=>{
  const upperOnly=await start(t,'real',{width:1024,height:600},{
    kioskConfig:{pin:null,z_upper_limit_fitted:true,z_lower_limit_fitted:false},
    zLimits:{up:false,down:true},
  });
  await upperOnly.openDirections();
  const upperGroup=upperOnly.consoleView.getByRole('group',{name:'Z 轴限位状态'});
  await upperGroup.waitFor();
  assert.equal(await upperGroup.locator('.jog-console-z-limit').count(),1);
  assert.equal(await upperGroup.locator('[data-limit-axis="down"]').count(),0);
  const upOnly=upperGroup.locator('[data-limit-axis="up"]');
  assert.match(await upOnly.innerText(),/上限位[\s\S]*未触发/);
  assert.equal(await upOnly.getAttribute('data-limit-state'),'clear');

  await writeFile(join(upperOnly.root,'z_limits.json'),JSON.stringify({up:true,down:false}),'utf8');
  await upperOnly.page.waitForFunction(()=>document.querySelector('[data-limit-axis="up"]')?.classList.contains('triggered'));
  assert.match(await upOnly.innerText(),/上限位[\s\S]*已触发/);
  assert.equal(await upOnly.getAttribute('data-limit-state'),'triggered');
  assert.equal(await upperGroup.locator('[data-limit-axis="down"]').count(),0);
  assert.deepEqual(upperOnly.errors,[]);

  const lowerOnly=await start(t,'real',{width:1024,height:600},{
    kioskConfig:{pin:null,z_upper_limit_fitted:false,z_lower_limit_fitted:true},
    zLimits:{up:true,down:false},
  });
  await lowerOnly.openDirections();
  const lowerGroup=lowerOnly.consoleView.getByRole('group',{name:'Z 轴限位状态'});
  await lowerGroup.waitFor();
  assert.equal(await lowerGroup.locator('.jog-console-z-limit').count(),1);
  assert.equal(await lowerGroup.locator('[data-limit-axis="up"]').count(),0);
  const downOnly=lowerGroup.locator('[data-limit-axis="down"]');
  assert.match(await downOnly.innerText(),/下限位[\s\S]*未触发/);
  assert.equal(await downOnly.getAttribute('data-limit-state'),'clear');

  await writeFile(join(lowerOnly.root,'z_limits.json'),JSON.stringify({up:false,down:true}),'utf8');
  await lowerOnly.page.waitForFunction(()=>document.querySelector('[data-limit-axis="down"]')?.classList.contains('triggered'));
  assert.match(await downOnly.innerText(),/下限位[\s\S]*已触发/);
  assert.equal(await downOnly.getAttribute('data-limit-state'),'triggered');
  assert.equal(await lowerGroup.locator('[data-limit-axis="up"]').count(),0);
  assert.deepEqual(lowerOnly.errors,[]);
});

test('Real console Z limit indicators appear and highlight when both switches are true', {timeout:90000}, async t=>{
  const {root,page,consoleView,errors,openDirections}=await start(t,'real',{width:1024,height:600},{
    kioskConfig:{pin:null,z_upper_limit_fitted:true,z_lower_limit_fitted:true},
    zLimits:{up:false,down:false},
  });
  await openDirections();
  const group=consoleView.getByRole('group',{name:'Z 轴限位状态'});
  const indicators=group.locator('.jog-console-z-limit');
  const upper=group.locator('[data-limit-axis="up"]');
  const lower=group.locator('[data-limit-axis="down"]');

  await group.waitFor();
  assert.equal(await indicators.count(),2);
  assert.match(await upper.innerText(),/上限位[\s\S]*未触发/);
  assert.match(await lower.innerText(),/下限位[\s\S]*未触发/);
  assert.equal(await upper.getAttribute('data-limit-state'),'clear');
  assert.equal(await lower.getAttribute('data-limit-state'),'clear');

  await writeFile(join(root,'z_limits.json'),JSON.stringify({up:true,down:false}),'utf8');
  await page.waitForFunction(()=>document.querySelector('[data-limit-axis="up"]')?.classList.contains('triggered'));
  assert.match(await upper.innerText(),/上限位[\s\S]*已触发/);
  assert.equal(await upper.getAttribute('data-limit-state'),'triggered');
  assert.equal(await lower.getAttribute('data-limit-state'),'clear');

  await writeFile(join(root,'z_limits.json'),JSON.stringify({up:false,down:true}),'utf8');
  await page.waitForFunction(()=>document.querySelector('[data-limit-axis="down"]')?.classList.contains('triggered'));
  assert.equal(await upper.getAttribute('data-limit-state'),'clear');
  assert.match(await lower.innerText(),/下限位[\s\S]*已触发/);
  assert.equal(await lower.getAttribute('data-limit-state'),'triggered');
  assert.deepEqual(errors,[]);
});


for(const viewport of [{width:800,height:480},{width:1920,height:1080}]){
  test('One-screen manual console at '+viewport.width+' × '+viewport.height,{timeout:60000},async t=>{
    const {page,root,errors,posts,zero,armOnce,consoleView,direction}=await start(t,'real',viewport,{
      kioskConfig:{z_upper_limit_fitted:true,z_lower_limit_fitted:false},zLimits:{up:false},
    });
    await zero();
    await armOnce();
    await page.locator('.manual-control-heading [data-arm-status]').filter({hasText:'单次已武装'}).waitFor();
    await page.waitForFunction(()=>document.querySelector('[data-limit-axis=up]')?.dataset.limitState==='clear');
    await page.locator('#modal .overlay').waitFor({state:'hidden'});
    await page.evaluate(()=>document.fonts.ready);
    assert.equal(await direction('Z−').isDisabled(),true);
    assert.match(await consoleView.locator('.manual-limits').innerText(),/未装（软件限位未启用）/);
    const visibleText=await consoleView.innerText();
    assert.doesNotMatch(visibleText,/[XY] 限位|三轴控制|占位/);
    for(const label of ['Z 上限位','Z 下限位','软件限位未启用','电机电源已接通']){
      assert.equal(visibleText.split(label).length-1,1,label+' should appear once');
    }
    assert.equal(await consoleView.locator('[data-manual-camera] img').count(),0);
    await consoleView.locator('[data-no-signal]').waitFor();
    const slider=consoleView.locator('[data-manual-light] input');
    await slider.press('ArrowRight');
    await page.waitForFunction(()=>document.querySelector('mcv-shell').state.light.percent===37);
    assert.equal(await slider.inputValue(),'37');
    assert.equal(posts.at(-1).intent,'light.set');
    await slider.press('ArrowLeft');
    await page.waitForFunction(()=>document.querySelector('mcv-shell').state.light.percent===36);
    await slider.evaluate(node=>node.blur());
    await page.waitForTimeout(300);
    const geometry=await consoleView.evaluate(root=>{
      const visible=n=>n.getClientRects().length && !n.closest('details:not([open]) > :not(summary)');
      const all=[...root.querySelectorAll('button,input,summary')].filter(visible);
      const bounds=n=>{const {x,y,width,height}=n.getBoundingClientRect();return {x,y,width,height}};
      const hit=all.map(n=>({label:n.textContent||n.type,...bounds(n)}));
      const bad=hit.filter(b=>b.width<44||b.height<44||b.x<0||b.y<0||b.y+b.height>innerHeight||b.x+b.width>innerWidth);
      const overlap=hit.filter((a,i)=>hit.some((b,j)=>j>i&&a.x<b.x+b.width&&b.x<a.x+a.width&&a.y<b.y+b.height&&b.y<a.y+a.height));
      const overflow=[document.documentElement,root,...root.querySelectorAll('.manual-control-heading,.manual-axes,.manual-foot,.manual-direction-grid,.manual-limits,button')].filter(n=>
        visible(n)&&(n.scrollWidth>n.clientWidth+1||n.scrollHeight>n.clientHeight+1)).map(n=>({name:n.className, w:n.clientWidth, h:n.clientHeight, sw:n.scrollWidth, sh:n.scrollHeight}));
      return {hit,bad,overlap,overflow};
    });
    const prefix='manual-'+viewport.width+'x'+viewport.height;
    await page.screenshot({path:join(root,prefix+'.png')});
    await writeFile(join(root,prefix+'.json'),JSON.stringify({viewport,...geometry},null,2));
    assert.deepEqual(geometry.bad,[]);
    assert.deepEqual(geometry.overlap,[]);
    assert.deepEqual(geometry.overflow,[]);
    // Exercise the additional fields from the separate soft-limit task without
    // altering firmware, bridge inventory, or sending motion to this substitute.
    const checks=await page.locator('mcv-jog').evaluate(host=>{
      const view=host.view, original=view.state, result=[];
      const down=host.querySelector('.jog-console-lower');
      const check=(changes={})=>{
        view.state={...original,position:{...original.position,z_steps:2000},
          z_limit_fitted:{up:true,down:false},z_limits:{up:false},
          z_soft_limit:{enabled:true,ready:true,remaining_steps:150,max_down_steps:100},...changes};
        view._renderControls();
        result.push([down.disabled,down.title]);
      };
      try {
        check();
        check({z_limits:{up:true}});
        check({z_limits:{up:null}});
        check({z_soft_limit:{enabled:true,ready:true,remaining_steps:90,max_down_steps:100}});
        check({z_soft_limit:{enabled:true,ready:true,remaining_steps:150,max_down_steps:50}});
        check({motor_power_required:true,motor_power:null});
        check({motor_power_required:true,motor_power:false});
      } finally { view.state=original; view._renderControls(); }
      return result;
    });
    assert.deepEqual(checks.map(c=>c[0]),[false,true,true,true,true,true,true]);
    assert.match(checks[3][1],/余量/);
    assert.match(checks[4][1],/50 步/);
    assert.equal(geometry.hit.filter(b=>/^[XYZ][+−]$/.test(b.label)).length,6);
    assert.deepEqual(errors,[]);
  });
}

test('Power interruptions revoke grants and require a new reference in the live bridge fixture',
  {timeout:60000},async t=>{
    const {page,root,zero,armOnce,direction,consoleView,wire,errors}=await start(t,'real',
      {width:800,height:480},{kioskConfig:{z_upper_limit_fitted:true,z_lower_limit_fitted:false,
        z_soft_limit:{enabled:true,floor_steps:0,max_down_steps:100}},zLimits:{power:false}});
    const grant=consoleView.locator('[data-arm-status]'), power=consoleView.locator('[data-motor-power]');
    const arm=consoleView.locator('.manual-arm');
    const setPower=async (power,loss)=>{
      await writeFile(join(root,'z_limits.json'),JSON.stringify({power,loss}),'utf8');
      await page.waitForFunction(value=>document.querySelector('mcv-shell').state.motor_power===value,power);
    };
    await power.filter({hasText:'电机电源未接通'}).waitFor();
    assert.ok(await arm.isDisabled());
    assert.ok(await direction('X+').isDisabled());
    await setPower(true,0);
    await zero();
    await armOnce();
    assert.ok(await direction('X+').isEnabled());
    await setPower(false,1);
    await page.waitForFunction(()=>{
      const s=document.querySelector('mcv-shell').state;
      return !s.armed&&!s.position.known;
    });
    assert.equal(await grant.innerText(),'未武装');
    assert.ok(await arm.isDisabled());
    await setPower(true,1);
    assert.ok(await arm.isDisabled());
    assert.match(await consoleView.locator('[data-manual-reason]').innerText(),/重新归零/);
    await zero();
    assert.equal(await grant.innerText(),'未武装');
    assert.ok(await direction('X+').isDisabled());
    await armOnce();
    assert.ok(await direction('X+').isEnabled());
    assert.equal((await wire()).some(r=>/^(ARM|PULSEZ |MOVEXY )/.test(r.command)),false);
    assert.deepEqual(errors,[]);
  });
