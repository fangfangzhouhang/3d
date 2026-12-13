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
const evidence=join(project,'output','real-jog-console-qa');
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

root, mode = Path(sys.argv[1]), sys.argv[2]
wire = root / 'wire.jsonl'
opened = 0

def record(value):
    with wire.open('a', encoding='utf-8') as stream:
        stream.write(json.dumps(value) + '\n')

def fake_port(**settings):
    from demo.closed_loop_fixture import MockF103Serial

    global opened
    assert mode == 'real' and settings['port'] == 'COM987', settings
    opened += 1
    number = opened
    record({'port': number, 'event': 'open'})

    class Port(MockF103Serial):
        release = threading.Event()
        waiting = False

        def write(self, payload):
            command = payload.decode('ascii').strip()
            record({'port': number, 'event': 'write', 'command': command})
            if command == 'READZ' and (root / 'z_limits.json').exists():
                limits = json.loads((root / 'z_limits.json').read_text(encoding='utf-8'))
                self.z_up = bool(limits.get('up', False))
                self.z_down = bool(limits.get('down', False))
            count = super().write(payload)
            if command == 'STOP':
                self.release.set()
            return count

        def readline(self):
            if number == 2 and self.writes[-1].startswith(b'MOVEXY ') and not self.waiting:
                self.waiting = True
                record({'port': number, 'event': 'waiting_for_move_reply'})
                if not self.release.wait(15):
                    raise TimeoutError('fixture did not receive STOP')
            return super().readline()

    return Port(None)

def unexpected_camera(*args, **kwargs):
    raise AssertionError('console fixture must never open a camera')

with patch('serial.Serial', side_effect=fake_port), \
     patch('demo.mv_camera.MindVisionFrames', side_effect=unexpected_camera):
    from demo.web_bridge import Bridge, Server

    bridge = Bridge(root / 'bridge', mode=mode, serial_port='COM987' if mode == 'real' else None,
                    config_path=root / 'kiosk.json', timeout=12, tick=.01)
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
  if(options.kioskConfig!==undefined){
    await writeFile(join(root,'kiosk.json'),JSON.stringify(options.kioskConfig),'utf8');
  }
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
  const page=await browser.newPage({viewport});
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
  const zero=async()=>{
    await consoleView.getByRole('button',{name:'人工归零',exact:true}).click();
    await answer('zero');
    await page.waitForFunction(()=>{const s=document.querySelector('mcv-shell').state;return s.position.known&&!s.busy});
  };
  const wire=async()=>{
    try{return (await readFile(join(root,'wire.jsonl'),'utf8')).split('\n').slice(0,-1).map(JSON.parse)}
    catch(error){if(error.code==='ENOENT')return [];throw error}
  };
  const onceButton=consoleView.getByRole('button',{name:'一次性武装',exact:true});
  const arm=async (button,mode)=>{
    await button.click();
    await page.waitForFunction(expected=>{
      const state=document.querySelector('mcv-shell').state;
      return state.armed&&state.arm_mode===expected&&!state.busy;
    },mode);
  };
  const openDirections=async()=>{
    const fold=consoleView.locator('details[data-direction-fold]');
    if(await fold.getAttribute('open')===null)await fold.locator('summary').click();
  };
  const axis=name=>consoleView.locator('[data-axes]').getByRole('button',{name,exact:true});
  const gear=name=>consoleView.locator('[data-gears]').getByRole('button',{name,exact:true});
  const direction=name=>consoleView.getByRole('button',{name,exact:true});
  const reading=name=>consoleView.locator(`[data-axis-reading="${name}"]`);
  const armOnce=()=>arm(onceButton,'once');
  const armSession=()=>arm(consoleView.getByRole('button',{name:'武装（持续）',exact:true}),'session');
  t.diagnostic(`Substitute console artifacts in ${root}`);
  return {root,page,consoleView,posts,answer,zero,wire,errors,openDirections,armOnce,armSession,onceButton,axis,gear,direction,reading};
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
  const {root,page,consoleView,posts,answer,zero,wire,errors,openDirections,armOnce,axis,gear,direction,reading}=await start(t,'real',{width:1024,height:600});
  const stop=page.locator('#header button.global-stop');
  await openDirections();
  const mode=page.locator('#header [data-bridge-mode]');
  assert.ok(await mode.isVisible());
  assert.equal(await mode.textContent(),'实机');
  assert.equal(await page.evaluate(()=>document.querySelector('mcv-shell').state.mode),'real');
  assert.equal(await consoleView.locator('[data-action="slide.open"]').count(),0);
  assert.equal(await consoleView.locator('button[data-action="jog"]').count(),0,
    'direction buttons must use the bound motion action and never bypass it');
  assert.equal(await direction('→ X+ 右').isDisabled(),true);
  assert.match(await reading('X').innerText(),/位置未知/);
  await zero();
  assert.equal(await direction('→ X+ 右').isDisabled(),true,'zeroing does not automatically arm');
  assert.equal(await gear('1 mm · 320 步').getAttribute('aria-pressed'),'true');
  assert.deepEqual(await consoleView.getByRole('group',{name:'步长档位'}).getByRole('button').allTextContents(),
    ['0.1 mm · 32 步','0.5 mm · 160 步','1 mm · 320 步','5 mm · 1600 步']);
  await gear('0.5 mm · 160 步').click();
  await axis('Y 轴').click();
  await gear('0.5 mm · 160 步').click();
  await axis('X 轴').click();
  for(const [name,axis,sign] of [['↑ Y− 后','Y',-1],['← X− 左','X',-1],['→ X+ 右','X',1],['↓ Y+ 前','Y',1]]){
    const control=direction(name),box=await control.boundingBox();
    assert.ok(box&&box.width>=44&&box.height>=44,name+' must be a touch target');
    const args=JSON.parse(await control.getAttribute('data-args'));
    assert.deepEqual(args,{axis,sign});
  }
  await page.locator('#modal .overlay').waitFor({state:'hidden'});
  await page.screenshot({path:join(root,'real-ready.png')});

  let startIndex=posts.length;
  await armOnce();
  await direction('→ X+ 右').click();
  await page.locator('mcv-confirm').waitFor();
  assert.equal(await direction('↓ Y+ 前').isDisabled(),true);
  assert.deepEqual(await wire(),[],'confirmation must precede opening the serial replacement');
  await answer('motion');
  await waitForPosition(page,{x_steps:160,y_steps:0,armMode:null});
  assertIntents(posts,startIndex,['arm','jog','confirm']);
  assert.deepEqual(posts[startIndex].args,{});
  assert.deepEqual(posts[startIndex+1].args,{dx:1,dy:0,steps:160,source:'knob'});
  assert.equal(posts[startIndex+2].args.answer,true);
  assert.match(await reading('X').innerText(),/0\.50 mm[\s\S]*160 步/);

  startIndex=posts.length;
  await armOnce();
  await direction('↑ Y− 后').click();
  await page.locator('mcv-confirm').waitFor();
  await stop.click(); // The global STOP must remain reachable over confirmation.
  await page.waitForFunction(()=>{const s=document.querySelector('mcv-shell').state;return s.stopped&&!s.busy&&!s.confirmation});
  assertIntents(posts,startIndex,['arm','jog','stop']);
  assert.equal((await wire()).filter(row=>row.event==='open').length,1);
  await zero();

  startIndex=posts.length;
  await armOnce();
  await direction('↓ Y+ 前').click();
  await answer('motion');
  await waitForWire(wire,rows=>rows.some(row=>row.event==='waiting_for_move_reply'));
  assert.equal(await direction('→ X+ 右').isDisabled(),true);
  await stop.click();
  await page.waitForFunction(()=>{const s=document.querySelector('mcv-shell').state;return !s.busy&&s.stopped&&!s.position.known});
  assertIntents(posts,startIndex,['arm','jog','confirm','stop']);
  assert.deepEqual(posts[startIndex+1].args,{dx:0,dy:1,steps:160,source:'knob'},'per-axis selection must survive bridge state updates');
  assert.match(await reading('X').innerText(),/位置未知/);
  const second=(await wire()).filter(row=>row.port===2);
   assert.deepEqual(second.slice(0,7).map(row=>row.command||row.event),
     ['open','HELLO','MCV1|INFO','MCV1|STATUS','MOVEXY 0 FWD 160 FWD','waiting_for_move_reply','STOP']);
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
  assert.equal(await page.locator('#header [data-bridge-mode]').textContent(),'MOCK');
  const returnToFlow=consoleView.getByRole('button',{name:'← 返回流程',exact:true});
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
  assert.equal(await consoleView.getByRole('button',{name:'无目标滑动微调 →',exact:true}).count(),1);
  await zero();
  await armOnce();
  let startIndex=posts.length;
  await direction('← X− 左').click();
  await answer('motion');
  await waitForPosition(page,{x_steps:-320,armMode:null});
  assertIntents(posts,startIndex,['jog','confirm']);
  assert.deepEqual(posts[startIndex].args,{dx:-1,dy:0,steps:320,source:'knob'});
  await page.locator('#modal .overlay').waitFor({state:'hidden'});
  await page.screenshot({path:join(root,'mock-ready.png')});

  await page.route('**/api/intents',route=>route.request().postDataJSON().intent==='arm'?
    route.fulfill({status:409,json:{message:'测试：武装请求被拒绝'}}):route.continue());
  startIndex=posts.length;
  await onceButton.click();
  await page.getByRole('status').filter({hasText:'测试：武装请求被拒绝'}).waitFor();
  assert.equal(await direction('↓ Y+ 前').isDisabled(),true);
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
    await page.locator('#header button.global-stop').click();
    await page.waitForFunction(()=>document.querySelector('mcv-shell').state?.stopped);
  }finally{
    releaseResponse();
    await page.unrouteAll({behavior:'wait'});
  }
  await page.waitForFunction(()=>{
    const state=document.querySelector('mcv-shell').state;
    return state.stopped&&!state.armed&&!state.busy&&!state.position.known;
  });
  assert.equal(await direction('→ X+ 右').isDisabled(),true);
  assertIntents(posts,startIndex,['arm','stop']);
  assert.deepEqual(await wire(),[],'Mock must never use the pyserial replacement factory');
  assert.deepEqual(errors,[]);
});

test('Real Z shares sustained arm and ledger across rotary and buttons, with confirmation, clipping and limits', {timeout:90000}, async t=>{
  const {root,page,consoleView,posts,answer,wire,errors,openDirections,armOnce,armSession,axis,gear,direction,reading}=await start(t,'real',{width:1024,height:600});
  const up=direction('Z+ 上'),down=direction('Z− 下');
  const zeroDialog=page.getByRole('dialog',{name:'记录人工零点？',exact:true});
  const motionDialog=page.getByRole('dialog',{name:'确认点动？',exact:true});
  const waitAt=(z,armMode=null)=>waitForPosition(page,{z_steps:z,z_mm:z/1000,armMode});

  await openDirections();
  await axis('Z 轴').click();
  assert.equal(await up.isDisabled(),true);
  assert.equal(await down.isDisabled(),true);
  assert.equal(await consoleView.locator('.jog-console-z-limits').count(),0,
    'indicators are hidden with neither fitted switch');
  assert.match(await reading('Z').innerText(),/位置未知/);
  assert.deepEqual(await consoleView.getByRole('group',{name:'步长档位'}).getByRole('button').allTextContents(),
    ['10 μm · 10 步','100 μm · 100 步','1 mm · 1000 步','5 mm · 5000 步']);
  assert.equal(await gear('10 μm · 10 步').getAttribute('aria-pressed'),'true');
  assert.match(await consoleView.innerText(),/计数零点（人工）.*非物理限位/);

  await consoleView.getByRole('button',{name:'人工归零',exact:true}).click();
  await zeroDialog.waitFor();
  assert.match(await zeroDialog.innerText(),/Z 已在最低点/);
  await answer('zero');
  await waitAt(0);
  assert.equal(await up.isDisabled(),true,'zero sets the ledger without arming');
  assert.equal(await down.isDisabled(),true);
  assert.match(await reading('Z').innerText(),/0\.000 mm[\s\S]*0 步/);
  for(const control of [up,down,gear('5 mm · 5000 步')]){
    const box=await control.boundingBox();
    assert.ok(box&&box.width>=44&&box.height>=44,'Z controls must be touch targets');
  }
  await page.locator('#modal .overlay').waitFor({state:'hidden'});
  const viewport = page.viewportSize();
  const previewBox = await consoleView.locator('[data-manual-camera]').boundingBox();
  const knobBox = await consoleView.locator('mcv-touch-knob .knob-dial').boundingBox();
  assert.ok(previewBox && knobBox && previewBox.x + previewBox.width <= knobBox.x,
    'the preview and rotary dial share the screen side by side');
  assert.ok(knobBox.y >= 0 && knobBox.y + knobBox.height <= viewport.height,
    'the rotary dial is visible without scrolling at 1024 × 600');
  await page.screenshot({path:join(root,'real-z-ready.png')});

  let startIndex=posts.length;
  await armOnce();
  await up.click();
  await motionDialog.waitFor();
  assert.match(await motionDialog.innerText(),/Z 轴上行 10 步（≈0\.010 mm）/);
  assert.equal(await direction('→ X+ 右').isDisabled(),true);
  assert.deepEqual(await wire(),[],'Z confirmation must precede opening the serial replacement');
  await motionDialog.getByRole('button',{name:'取消',exact:true}).click();
  await waitAt(0);
  assertIntents(posts,startIndex,['arm','jog','confirm']);
  assert.equal(posts[startIndex+2].args.answer,false);
  assert.deepEqual(await wire(),[],'a rejected motion writes no serial commands');

  startIndex=posts.length;
  await armOnce();
  await up.click();
  await answer('motion');
  await waitAt(10);
  assertIntents(posts,startIndex,['arm','jog','confirm']);
  assert.deepEqual(posts[startIndex+1].args,{direction:'UP',steps:10,source:'knob'});
  assert.match(await reading('Z').innerText(),/0\.010 mm[\s\S]*10 步/);
  const first=(await wire()).filter(row=>row.event==='write').map(row=>row.command);
   assert.deepEqual(first.slice(0,4),['HELLO','MCV1|INFO','MCV1|STATUS','PULSEZ 10 UP']);
  assert.ok(first.includes('READZ'));
  assert.ok(first.every(command=>!command.startsWith('MOVEXY')));

  const dial=consoleView.locator('mcv-touch-knob .knob-dial');
  const rotate=direction=>dial.press(direction>0?'ArrowRight':'ArrowLeft');
  startIndex=posts.length;
  await armSession();
  await rotate(-1);
  await waitAt(0,'session');
  assert.equal(await down.isDisabled(),true);
  const beforeLowerEdge=posts.length;
  await rotate(-1);
  assert.equal(posts.length,beforeLowerEdge,'an outward detent at the lower edge sends no intent');
  assert.equal(await consoleView.locator('mcv-touch-knob').evaluate(knob=>knob.data.swallowedDetents.lower),1);

  await gear('5 mm · 5000 步').click();
  await rotate(1);
  await waitAt(5000,'session');
  await rotate(1);
  await waitAt(10000,'session');
  await up.click();
  await waitAt(15000,'session');
  await gear('10 μm · 10 步').click();
  await up.click();
  await waitAt(15010,'session');
  await gear('5 mm · 5000 步').click();
  const beforeClip=(await wire()).length;
  await rotate(1);
  await waitAt(20000,'session');
  const sustained=posts.slice(startIndex);
  assertIntents(posts,startIndex,['arm','jog','jog','jog','jog','jog','jog']);
  assert.deepEqual(sustained[0].args,{mode:'session'});
  assert.deepEqual(sustained.slice(1).map(post=>[post.args.direction,post.args.steps,post.args.source]),
    [['DOWN',10,'knob'],['UP',5000,'knob'],['UP',5000,'knob'],['UP',5000,'knob'],['UP',10,'knob'],['UP',5000,'knob']]);
  const lastRequest=sustained.at(-1).request_id;
  await page.waitForFunction(id=>document.querySelector('mcv-shell').state.logs.some(row=>row.knob_jog?.request_id===id),lastRequest);
  const receipt=await page.evaluate(id=>document.querySelector('mcv-shell').state.logs.find(row=>row.knob_jog?.request_id===id).knob_jog,lastRequest);
  assert.equal(receipt.outcome,'clipped');
  assert.equal(receipt.requested_steps,5000);
  assert.equal(receipt.actual_steps,4990);
  const clipWires=(await wire()).slice(beforeClip).filter(row=>row.command?.startsWith('PULSEZ '));
  assert.deepEqual(clipWires.map(row=>row.command),['PULSEZ 4990 UP']);
  assert.match(await reading('Z').innerText(),/20\.000 mm[\s\S]*20000 步/);
  assert.equal(await up.isDisabled(),true);
  assert.equal(await down.isEnabled(),true);
  assert.equal(await direction('→ X+ 右').isEnabled(),true);
  const beforeUpperEdge=posts.length;
  await rotate(1);
  assert.equal(posts.length,beforeUpperEdge,'an outward detent at the upper edge sends no intent');
  assert.equal(await consoleView.locator('mcv-touch-knob').evaluate(knob=>knob.data.swallowedDetents.upper),1);
  await consoleView.locator('details[data-receipt-fold] > summary').click();
  assert.match(await consoleView.locator('[data-intent-log]').innerText(),/削边[^\n]*(?:4990|4,990)/);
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
