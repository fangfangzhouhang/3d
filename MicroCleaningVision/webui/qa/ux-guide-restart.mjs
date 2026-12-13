// A kiosk may discard its browser profile on every launch. Reuse only the
// operator's local runtime directory across two entirely separate processes.
import assert from 'node:assert/strict';
import {once} from 'node:events';
import {randomInt} from 'node:crypto';
import {spawn} from 'node:child_process';
import {mkdir, mkdtemp, readFile, writeFile} from 'node:fs/promises';
import {createInterface} from 'node:readline';
import {tmpdir} from 'node:os';
import {dirname,join,resolve} from 'node:path';
import {fileURLToPath,pathToFileURL} from 'node:url';
const project=resolve(dirname(fileURLToPath(import.meta.url)),'../..');
const pw=process.env.MCV_PLAYWRIGHT_PATH||join(project,'node_modules/playwright');
const {chromium}=await import(pathToFileURL(join(pw,'index.mjs')).href);
const root=await mkdtemp(join(tmpdir(),'mcv-guide-restart-'));
const screens=process.env.MCV_SIX_SCREENS||join(root,'screens');
await mkdir(screens,{recursive:true});
const pin=String(randomInt(100000,1000000));
await writeFile(join(root,'kiosk.local.json'),JSON.stringify({pin,port:0}));
const fixture=[
  'import sys,threading',
  'from pathlib import Path',
  'from demo.web_bridge import Bridge, Server, IntentError',
  'from unittest.mock import patch',
  'root=Path(sys.argv[1])',
  'bridge=Bridge(root/"bridge",mode="mock",config_path=root/"kiosk.json")',
  'assert bridge.mode=="mock"',
  'with patch("demo.capture_store._write_json",side_effect=PermissionError()):',
  '    try: bridge.hide_guide({"topic":"6"})',
  '    except IntentError as exc: assert exc.code=="GUIDE_SAVE_FAILED"',
  '    else: raise AssertionError("write failure was ignored")',
  'assert "6" not in bridge.snapshot()["hidden_guides"]',
  'server=Server(("127.0.0.1",0),bridge)',
  'threading.Thread(target=server.serve_forever,daemon=True).start()',
  'print("http://127.0.0.1:"+str(server.server_port),flush=True)',
  'try: sys.stdin.buffer.read(1)',
  'finally:',
  '    bridge.close()',
  '    server.shutdown()',
  '    server.server_close()',
  '    assert not any(b"PUMP" in line for line in bridge.serial.writes)',
].join('\n');
let lastSession;
for(const pass of ['before','after']){
  const child=spawn(process.env.MCV_QA_PYTHON||'python',['-B','-u','-c',fixture,root],{
    cwd:project,windowsHide:true,stdio:['pipe','pipe','inherit'],
    env:{...process.env,PYTHONUTF8:'1',MCV_DATA_DIR:join(root,'dataset')},
  });
  const closed=once(child,'close');
  let browser,page;
  try{
    const {value:base}=await createInterface({input:child.stdout})[Symbol.asyncIterator]().next();
    assert.match(base,/^http:\/\/127\.0\.0\.1:\d+$/);
    browser=await chromium.launch({headless:true,executablePath:process.env.MCV_QA_BROWSER||undefined});
    page=await browser.newPage({viewport:{width:1024,height:600},locale:'zh-CN',hasTouch:true});
    page.setDefaultTimeout(10000);
    const tap=name=>page.getByRole('button',{name,exact:true}).tap();
    const errors=[];
    page.on('pageerror',error=>errors.push(error.message));
    await page.goto(base+'/#work');
    await page.waitForFunction(()=>document.querySelector('mcv-shell')?.state?.mode==='mock');
    const session=await page.evaluate(()=>document.querySelector('mcv-shell').state.session);
    assert.ok(session&&session!==lastSession);
    lastSession=session;
    const requestHide=(data,headers)=>page.request.post(base+'/api/guide-hide',{data,headers});
    assert.equal((await requestHide({topic:'1'},{})).status(),403);
    const headers={'X-MCV-Token':await page.evaluate(()=>document.querySelector('mcv-shell').state.csrf_token)};
    assert.equal((await requestHide({topic:'1'},{...headers,Origin:'https://example.invalid'})).status(),403);
    assert.equal((await requestHide({topic:'1',other:true},headers)).status(),400);
    assert.equal((await requestHide({topic:'other'},headers)).status(),400);
    await tap('MOCK 全流程');
    const scanGuide=page.locator('[data-guide="1"]');
    await scanGuide.waitFor();
    if(pass==='before'){
      await page.route('**/api/guide-hide',route=>route.fulfill({status:500,json:{error:'GUIDE_SAVE_FAILED'}}),{times:1});
      await scanGuide.locator('summary').tap();
      await tap('本步不再提示');
      await page.getByText(/未能保存偏好/).waitFor();
      await tap('操作指引');
      await scanGuide.locator('summary').tap();
      await tap('本步不再提示');
      await scanGuide.getByText('操作指引',{exact:true}).waitFor();
    }
    await page.screenshot({path:join(screens,pass+'-scan.png')});
    const scanHidden=await scanGuide.getByText('操作指引',{exact:true}).isVisible();
    const logo=page.locator('[data-logo]');
    await logo.click({delay:4300});
    await page.locator('#modal input').fill(pin);
    await page.locator('#modal [data-action="pin.submit"]').tap();
    await tap('XY 标定');
    if(pass==='before'){
      await tap('不再提示');
      await page.getByRole('button',{name:'查看教程'}).waitFor();
    }
    await page.screenshot({path:join(screens,pass+'-xy.png')});
    const xyHidden=await page.getByRole('button',{name:'查看教程'}).isVisible();
    console.log(pass,JSON.stringify({scanHidden,xyHidden}));
    assert.deepEqual({scanHidden,xyHidden},{scanHidden:true,xyHidden:true});
    const stored=JSON.parse(await readFile(join(root,'bridge','hidden-guides.json'),'utf8'));
    assert.deepEqual(stored,{'1':true,xy:true});
    assert.deepEqual(errors,[]);
  }finally{
    await browser?.close();
    child.stdin.end();
    assert.equal((await closed)[0],0);
  }
}
