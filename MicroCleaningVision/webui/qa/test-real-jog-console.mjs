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

with patch('serial.Serial', side_effect=fake_port):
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
    try{await browser?.close()}finally{
      if(processFixture.exitCode===null&&processFixture.stdin.writable)processFixture.stdin.end();
      const timeout=setTimeout(()=>processFixture.kill(),5000);
      let result;
      try{result=await closed}finally{clearTimeout(timeout)}
      assert.equal(result[0],0,stderr||'bridge fixture failed');
    }
  });
  const lines=createInterface({input:processFixture.stdout});
  let url;
  for await(const line of lines){if(line.startsWith('READY ')){url=line.slice(6);break}}
  assert.ok(url,stderr||'bridge did not report a loopback address');
  browser=await chromium.launch({headless:true,executablePath});
  const page=await browser.newPage({viewport});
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
  return {root,page,consoleView,posts,answer,zero,wire,errors};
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

test('Real console uses the existing confirmation, ledger and same-connection STOP', {timeout:90000}, async t=>{
  const {root,page,consoleView,posts,answer,zero,wire,errors}=await start(t,'real',{width:1024,height:600});
  const direction=name=>consoleView.getByRole('button',{name,exact:true});
  const stop=consoleView.getByRole('button',{name:'停止',exact:true});
  assert.match(await consoleView.innerText(),/实机 · 位置为脉冲账本/);
  assert.equal(await consoleView.locator('[data-action="slide.open"]').count(),0);
  assert.equal(await consoleView.locator('button[data-action="jog"]').count(),0,
    'console clicks use their local auto-arm handler, not the raw shell action');
  assert.equal(await direction('→ X+ 右').isDisabled(),true);
  assert.match(await consoleView.locator('.jog-console-reason').innerText(),/位置未知/);
  await zero();
  assert.equal(await consoleView.getByRole('button',{name:'1 mm · 320 步',exact:true}).getAttribute('aria-pressed'),'true');
  const gears=consoleView.locator('[data-action="gear"]');
  assert.deepEqual(await gears.allTextContents(),['0.1 mm · 32 步','0.5 mm · 160 步','1 mm · 320 步','5 mm · 1600 步']);
  await consoleView.getByRole('button',{name:'0.5 mm · 160 步',exact:true}).click();
  for(const [name,dx,dy] of [['↑ Y− 后',0,-1],['← X− 左',-1,0],['→ X+ 右',1,0],['↓ Y+ 前',0,1]]){
    const control=direction(name),box=await control.boundingBox();
    assert.ok(box.width>=44&&box.height>=44, name+' must be a touch target');
    assert.deepEqual(JSON.parse(await control.getAttribute('data-args')),{dx,dy,steps:160});
  }
  await page.locator('#modal .overlay').waitFor({state:'hidden'});
  await page.screenshot({path:join(root,'real-ready.png')});

  let startIndex=posts.length;
  await direction('→ X+ 右').click();
  await page.locator('mcv-confirm').waitFor();
  assert.equal(await direction('↓ Y+ 前').isDisabled(),true);
  assert.deepEqual(await wire(),[],'confirmation must precede opening the serial replacement');
  await answer('motion');
  await page.waitForFunction(()=>{const s=document.querySelector('mcv-shell').state;return !s.busy&&s.position.x_steps===160&&s.position.y_steps===0});
  assertIntents(posts,startIndex,['arm','jog','confirm']);
  assert.deepEqual(posts[startIndex+1].args,{dx:1,dy:0,steps:160});
  assert.equal(posts[startIndex+2].args.answer,true);
  assert.match(await consoleView.locator('.jog-console-reading').first().innerText(),/0\.50 mm[\s\S]*160 步/);

  startIndex=posts.length;
  await direction('↑ Y− 后').click();
  await page.locator('mcv-confirm').waitFor();
  await stop.click(); // Local STOP must remain reachable over the confirmation.
  await page.waitForFunction(()=>{const s=document.querySelector('mcv-shell').state;return s.stopped&&!s.busy&&!s.confirmation});
  assertIntents(posts,startIndex,['arm','jog','stop']);
  assert.equal((await wire()).filter(row=>row.event==='open').length,1);
  await zero();

  startIndex=posts.length;
  await direction('↓ Y+ 前').click();
  await answer('motion');
  await waitForWire(wire,rows=>rows.some(row=>row.event==='waiting_for_move_reply'));
  assert.equal(await direction('→ X+ 右').isDisabled(),true);
  await stop.click();
  await page.waitForFunction(()=>{const s=document.querySelector('mcv-shell').state;return !s.busy&&s.stopped&&!s.position.known});
  assertIntents(posts,startIndex,['arm','jog','confirm','stop']);
  assert.deepEqual(posts[startIndex+1].args,{dx:0,dy:1,steps:160},'step selection must survive state updates');
  assert.match(await consoleView.locator('.jog-console-readings').innerText(),/位置未知/);
  const second=(await wire()).filter(row=>row.port===2);
  assert.deepEqual(second.slice(0,5).map(row=>row.command||row.event),
    ['open','HELLO','MOVEXY 0 FWD 160 FWD','waiting_for_move_reply','STOP']);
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
  assert.deepEqual(stopped.error.sent_lines,[]);
  assert.equal(stopped.position_after.known,false);
  assert.deepEqual(errors,[]);
});

test('Mock console keeps the slide entry, uses an existing arm, and suppresses jog on arm failure', {timeout:90000}, async t=>{
  const {root,page,consoleView,posts,answer,zero,wire,errors}=await start(t,'mock',{width:600,height:1024});
  assert.match(await consoleView.innerText(),/MOCK · 未接实机 · 位置为脉冲估算/);
  assert.equal(await consoleView.getByRole('button',{name:'无目标滑动微调 →',exact:true}).count(),1);
  await zero();
  await page.locator('mcv-shell').evaluate(shell=>shell.send('arm'));
  let startIndex=posts.length;
  await consoleView.getByRole('button',{name:'← X− 左',exact:true}).click();
  await answer('motion');
  await page.waitForFunction(()=>{const s=document.querySelector('mcv-shell').state;return !s.busy&&s.position.x_steps===-320});
  assertIntents(posts,startIndex,['jog','confirm']);
  await page.locator('#modal .overlay').waitFor({state:'hidden'});
  await page.screenshot({path:join(root,'mock-ready.png')});

  await page.route('**/api/intents',route=>route.request().postDataJSON().intent==='arm'?
    route.fulfill({status:409,json:{message:'测试：武装请求被拒绝'}}):route.continue());
  startIndex=posts.length;
  await consoleView.getByRole('button',{name:'↓ Y+ 前',exact:true}).click();
  await page.getByRole('status').filter({hasText:'测试：武装请求被拒绝'}).waitFor();
  assertIntents(posts,startIndex,['arm']);
  await page.unroute('**/api/intents');
  let responseReady,releaseResponse;
  const armed=new Promise(resolve=>{responseReady=resolve});
  const deliverArm=new Promise(resolve=>{releaseResponse=resolve});
  await page.route('**/api/intents',async route=>{
    if(route.request().postDataJSON().intent!=='arm')return route.continue();
    const response=await route.fetch();
    responseReady(response.ok());
    await deliverArm;
    await route.fulfill({response});
  });
  startIndex=posts.length;
  try{
    await consoleView.getByRole('button',{name:'→ X+ 右',exact:true}).click();
    assert.equal(await armed,true);
    await consoleView.getByRole('button',{name:'停止',exact:true}).click();
    await page.waitForFunction(()=>document.querySelector('mcv-shell').state?.stopped);
  }finally{
    releaseResponse();
  }
  await page.waitForFunction(()=>!document.querySelector('.jog-console-gears button')?.disabled);
  assertIntents(posts,startIndex,['arm','stop']);
  assert.deepEqual(await wire(),[],'Mock must never use the pyserial replacement factory');
  assert.deepEqual(errors,[]);
});

test('Real console Z panel shares confirmation and reads back both travel boundaries', {timeout:90000}, async t=>{
  const {root,page,consoleView,posts,answer,wire,errors}=await start(t,'real',{width:1024,height:600});
  const panel=consoleView.getByRole('region',{name:'Z 轴点动'});
  const up=panel.getByRole('button',{name:'Z+ 上',exact:true});
  const down=panel.getByRole('button',{name:'Z− 下',exact:true});
  const gear=label=>panel.getByRole('button',{name:label,exact:true});
  const zeroDialog=page.getByRole('dialog',{name:'记录人工零点？',exact:true});
  const motionDialog=page.getByRole('dialog',{name:'确认点动？',exact:true});
  const reading=panel.locator('.jog-console-z-reading');
  const waitAt=z=>page.waitForFunction(steps=>{
    const s=document.querySelector('mcv-shell').state;
    return !s.busy&&!s.confirmation&&s.position.known&&
      s.position.z_steps===steps&&s.position.z_mm===steps/1000;
  },z);

  assert.equal(await up.isDisabled(),true);
  assert.equal(await down.isDisabled(),true);
  assert.equal(await panel.locator('.jog-console-z-limits').count(),0,
    'limit indicators must remain hidden when both z_upper_limit_fitted and z_lower_limit_fitted are false');
  assert.match(await reading.innerText(),/位置未知[\s\S]*0–20\.00mm/);
  assert.deepEqual(await panel.getByRole('group',{name:'Z 轴点动步长'}).getByRole('button').allTextContents(),
    ['10μm','100μm','1mm','5mm']);
  assert.equal(await gear('10μm').getAttribute('aria-pressed'),'true');

  await consoleView.getByRole('button',{name:'人工归零',exact:true}).click();
  await zeroDialog.waitFor();
  assert.match(await zeroDialog.innerText(),/Z 已在最低点/);
  await answer('zero');
  await waitAt(0);
  assert.equal(await up.isEnabled(),true);
  assert.equal(await down.isDisabled(),true);
  assert.match(await reading.innerText(),/0\.000 mm[\s\S]*0 步/);
  for(const control of [up,down,gear('5mm')]){
    const box=await control.boundingBox();
    assert.ok(box.width>=44&&box.height>=44,'Z controls must be touch targets');
  }
  await page.locator('#modal .overlay').waitFor({state:'hidden'});
  await page.screenshot({path:join(root,'real-z-ready.png')});

  let startIndex=posts.length;
  await up.click();
  await motionDialog.waitFor();
  assert.match(await motionDialog.innerText(),/Z 轴上行 10 步（≈0\.010 mm）/);
  assert.equal(await consoleView.getByRole('button',{name:'→ X+ 右',exact:true}).isDisabled(),true);
  assert.deepEqual(await wire(),[],'Z confirmation must precede opening the serial replacement');
  await motionDialog.getByRole('button',{name:'取消',exact:true}).click();
  await waitAt(0);
  assertIntents(posts,startIndex,['arm','jog','confirm']);
  assert.equal(posts[startIndex+2].args.answer,false);
  assert.deepEqual(await wire(),[]);

  const move=async(control,direction,steps,target)=>{
    startIndex=posts.length;
    await control.click();
    await answer('motion');
    await waitAt(target);
    assertIntents(posts,startIndex,['arm','jog','confirm']);
    assert.deepEqual(posts[startIndex+1].args,{direction,steps});
  };
  await move(up,'UP',10,10);
  assert.match(await reading.innerText(),/0\.010 mm[\s\S]*10 步/);
  assert.equal(await down.isEnabled(),true);
  const first=(await wire()).filter(row=>row.event==='write').map(row=>row.command);
  assert.deepEqual(first.slice(0,2),['HELLO','PULSEZ 10 UP']);
  assert.ok(first.includes('READZ'));
  assert.ok(first.every(command=>!command.startsWith('MOVEXY')));

  await move(down,'DOWN',10,0);
  await gear('5mm').click();
  for(let target=5000;target<=20000;target+=5000)await move(up,'UP',5000,target);
  assert.equal(await gear('5mm').getAttribute('aria-pressed'),'true');
  assert.equal(await up.isDisabled(),true);
  assert.equal(await down.isEnabled(),true);
  assert.match(await reading.innerText(),/20\.000 mm[\s\S]*20000 步/);
  assert.equal(await consoleView.getByRole('button',{name:'→ X+ 右',exact:true}).isEnabled(),true);
  assert.deepEqual(errors,[]);
});

test('Real console Z limit indicators show only fitted axis independently', {timeout:90000}, async t=>{
  const upperOnly=await start(t,'real',{width:1024,height:600},{
    kioskConfig:{pin:null,z_upper_limit_fitted:true,z_lower_limit_fitted:false},
    zLimits:{up:false,down:true},
  });
  const upperPanel=upperOnly.consoleView.getByRole('region',{name:'Z 轴点动'});
  const upperGroup=upperPanel.getByRole('group',{name:'Z 轴限位状态'});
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
  const lowerPanel=lowerOnly.consoleView.getByRole('region',{name:'Z 轴点动'});
  const lowerGroup=lowerPanel.getByRole('group',{name:'Z 轴限位状态'});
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
  const {root,page,consoleView,errors}=await start(t,'real',{width:1024,height:600},{
    kioskConfig:{pin:null,z_upper_limit_fitted:true,z_lower_limit_fitted:true},
    zLimits:{up:false,down:false},
  });
  const panel=consoleView.getByRole('region',{name:'Z 轴点动'});
  const group=panel.getByRole('group',{name:'Z 轴限位状态'});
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
