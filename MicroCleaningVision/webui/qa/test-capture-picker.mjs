// Production Web Components, isolated in a browser with all requests intercepted.
// Synthetic chart bytes stay in memory. No device, external share or real bridge.
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {mkdir, mkdtemp, readFile, writeFile} from 'node:fs/promises';
import {createRequire} from 'node:module';
import {tmpdir} from 'node:os';
import {dirname, join, resolve} from 'node:path';
import test from 'node:test';
import {fileURLToPath} from 'node:url';
import {DEFAULT_XY_STEPS_PER_MM, Z_STEPS_PER_MM} from '../xy-scale-constants.js';

const ui = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const {chromium} = createRequire(import.meta.url)(process.env.MCV_PLAYWRIGHT_PATH || 'playwright');
const origin = 'http://127.0.0.1:18081';
const sha = bytes => createHash('sha256').update(bytes).digest('hex');

async function exercise(browser, viewport, output, result) {
  const context = await browser.newContext({viewport,hasTouch:true,locale:'zh-CN',timezoneId:'Asia/Shanghai',serviceWorkers:'block'});
  const page = await context.newPage();
  page.setDefaultTimeout(6000);
  page.on('pageerror', e => result.errors.push(e.message));
  const charts = await page.evaluate(() => Array.from({length:8}, (_,i) => {
    const c = document.createElement('canvas');
    c.width=720; c.height=480;
    const x=c.getContext('2d');
    x.fillStyle='rgb('+[70+i*11,70+i*11,70+i*11]+')'; x.fillRect(0,0,720,480);
    x.lineWidth=5; x.strokeStyle='#ddd';
    for(let n=0;n<8;++n) {
      x.beginPath(); x.arc(360,240,50+n*25,0,2*Math.PI); x.stroke();
    }
    x.fillStyle='#171718'; x.fillRect(0,205,720,70);
    x.fillStyle='#eee'; x.font='32px serif'; x.textAlign='center';
    x.fillText('离线测试图　'+(i+1),360,251);
    return c.toDataURL();
  }));
  const photos = new Map(), groups = [], token = 'offline-test-'+viewport.width;
  const state={mode:'real',phase:'live',session:'offline-charts',camera:true,evidence:'camera',frame:charts[0],
    light:{available:true,enabled:true,percent:50,restore_percent:50},csrf_token:token,
    capture:{archive_enabled:true},dataset:{group:null,archive_enabled:true,focus_threshold:20},
    position:{known:false},panorama:null,armed:false,busy:false,stopped:false,motor_power:true,
    z_limit_fitted:{up:true,down:false},z_limits:{up:false},logs:[],targets:[],revision:1};
  let lost = false;
  const send = async patch => {
    Object.assign(state,patch);state.revision++;
    await page.evaluate(s => document.querySelector('mcv-shell').events.dispatchEvent(
      new MessageEvent('state',{data:JSON.stringify(s)})),state);
  };
  await context.addInitScript(() => {
    window.EventSource = class extends EventTarget {
      constructor(path) {
        super();
        if (path!=='/api/events') throw Error('unexpected events');
        this.t=setInterval(()=>{
          const s=document.querySelector('mcv-shell')?.state;
          if (s) this.dispatchEvent(new MessageEvent('heartbeat',{data:JSON.stringify({session:s.session,revision:s.revision})}));
        },1000);
      }
      close(){clearInterval(this.t)}
    };
  });
  await context.route('**/*', async route => {
    const req=route.request(), url=new URL(req.url()), path=url.pathname;
    const reject=()=>{
      result.unexpected.push(req.method()+' '+path);
      return route.abort('blockedbyclient');
    };
    if (url.origin !== origin) return reject();
    if (req.method()==='GET' && path === '/api/state') return route.fulfill({json:state});
    if (path.startsWith('/api/capture/') || path === '/api/intents') {
      if (req.headers()['x-mcv-token']!==token) return reject();
      if (req.method()==='GET' && path==='/api/capture/groups') {
        return lost ? route.fulfill({status:503,json:{}}) :
          route.fulfill({json:{groups,archive_enabled:true}});
      }
      if (req.method()==='GET' && path==='/api/capture/photo') {
        const gid=url.searchParams.get('group_id'), file=url.searchParams.get('file');
        if (!groups.find(g => g.group_id===gid && g.photos.some(f=>f.file===file))) return reject();
        return route.fulfill({body:photos.get(file),contentType:'image/png'});
      }
      if (req.method()!=='POST'||path!=='/api/intents') return reject();
      const {intent,args,protocol}=req.postDataJSON();
      if (protocol!=='mcv-web-v1') return reject();
      const g=groups.find(group=>group.group_id===args.group_id);
      result.intents.push(intent);
      if (intent==='dataset.open' && !state.dataset.group) {
        const group={...args,group_id:'grp-20261219-TEST-0000000000000000000'+groups.length};
        state.dataset.group=group;
        groups.unshift({...group,state:'local',photos:[],closed:false,selection_sha256:'e'.repeat(64)});
      } else if (intent==='dataset.capture' && g && !g.closed && state.camera && state.evidence==='camera') {
        const i=photos.size;
        const file='test-camera-'+i+'.png';
        photos.set(file,Buffer.from(charts[i].split(',')[1],'base64'));
        g.photos.push({file,role:args.role,notes:'',focus_score:29+i,light_percent:state.light.percent,
          selected:true,retake:false,removed:false,source:'camera'});
        state.dataset.last_photo={file,role:args.role,qualified:true,focus_score:29+i};
      } else if (intent==='dataset.close' && g && !g.closed) {
        state.dataset.group=null;g.closed=true;g.notes=args.notes;
      } else if (intent==='dataset.edit' && g?.state==='local') {
        const {file,category,group_id,...change}=args;
        const f=g.photos.find(p=>p.file===file);
        if (!f) return reject();
        if (category) g.category=category;
        Object.assign(f,change);
        if (f.removed || f.retake) f.selected=false;
      } else if (intent==='dataset.send' && g?.state==='local') {
        const selected=g.photos.filter(p=>p.selected&&!p.removed&&!p.retake).map(p=>p.file);
        if (args.selection_sha256!==g.selection_sha256 || args.count!==selected.length || Object.hasOwn(args,'files')) return reject();
        result.files=selected;g.submission_id='a'.repeat(32);g.state='queued';g.closed=true;
        state.dataset.group=null;
      } else if (intent==='dataset.retry' && g && g.state!=='received') {
        g.state='published';
      } else return reject();
      state.revision++;
      return route.fulfill({json:{accepted:true}});
    }
    if (req.method()!=='GET') return reject();
    if (path==='/favicon.ico') return route.fulfill({status:204});
    if (path==='/xy-scale-constants.js') {
      return route.fulfill({contentType:'text/javascript',body:'export const DEFAULT_XY_STEPS_PER_MM = '+
        DEFAULT_XY_STEPS_PER_MM+'; export const Z_STEPS_PER_MM = '+Z_STEPS_PER_MM+';'});
    }
    const asset=path==='/'?'index.html':path.slice(1);
    if (!/^(?:index\.html|[\w-]+\.(?:js|css)|assets\/(?:icons\/)?[\w.-]+\.(?:svg|webp))$/.test(asset)) return reject();
    const src=join(ui,asset);
    result.inputs[asset]=sha(await readFile(src));
    return route.fulfill({path:src});
  });
  const locator=selector=>page.locator(selector);
  const tap=selector=>locator(selector).tap();
  const action=(k,i)=>'[data-pick="'+k+'"]'+(i===undefined?'':'[data-index="'+i+'"]');
  const click=(k,i)=>tap(action(k,i));
  const screen=kind=>locator('[data-cp-screen="'+kind+'"]').waitFor();
  const waitText=t=>page.getByText(t,{exact:false}).first().waitFor();
  const openGroup=async batch=>{
    await locator('mcv-dataset-capture-panel select[name=category]').selectOption('未固化');
    for(const [id,value] of Object.entries({design_id:'离线标样',batch_id:batch,resin_batch:'R1'}))
      await locator('mcv-dataset-capture-panel input[name='+id+']').fill(value);
    await tap('[data-dataset-open]');
    await locator('[data-dataset-capture]').waitFor();
    await locator('select[name=role]').selectOption('pre_develop');
  };
  const checkSignal=async (selector, retake=false)=>{
    const before=result.intents.length;
    for (const patch of [{camera:false},{frame:null},{evidence:'fallback'},
      {frame:'data:image/png;base64,bm90LXBuZw=='},{capture_frame_stale:true},{busy:true}]) {
      await send({camera:true,frame:charts[0],evidence:'camera',capture_frame_stale:false,busy:false,...patch});
      assert(await locator(selector).isDisabled(), 'no capture during '+JSON.stringify(patch));
      if (retake) assert.equal(await locator('[data-cp-live]').getAttribute('src'), null);
    }
    assert.equal(result.intents.length,before,'invalid states cannot cause intents');
    await send({busy:false});
    assert(await locator(selector).isEnabled());
  };
  const inspect=async name=>{
    await page.waitForFunction(()=>[...document.querySelectorAll('.cp-sheet img[data-photo-index]')].every(img=>img.naturalWidth>0));
    const geometry=await page.evaluate(()=>{
      const r=document.querySelector('[data-picker-open]').getBoundingClientRect();
      const stop=document.querySelector('#header .global-stop').getBoundingClientRect();
      const cuts=[...document.querySelectorAll('.cp-sheet button')].filter(el=>{
        const b=el.getBoundingClientRect();
        return b.width>0 && (b.width<43.9 || b.height<43.9 || b.left<0 || b.right>innerWidth+.5 ||
          b.top<r.top-.5 || b.bottom>innerHeight+.5 || el.scrollWidth>el.clientWidth+2);
      }).map(el=>el.innerText);
      return {cuts,stopExposed:r.top>=stop.bottom-.5 && !!document.elementFromPoint(
        stop.x+stop.width/2,stop.y+stop.height/2)?.closest('.global-stop')};
    });
    result.screens[name]=geometry;
    const filename=viewport.width+'-'+name+'.png';
    await page.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(()=>resolve()))));
    const png=await page.screenshot({path:join(output,filename),animations:'disabled'});
    result.screenshots[filename]=sha(png);
    assert.deepEqual(geometry.cuts,[],name);
    assert(geometry.stopExposed,'STOP must stay exposed');
  };
  try {
    await page.goto(origin+'/#capture');
    await locator('[data-open-picker]').waitFor();
    await page.waitForFunction(()=>!document.querySelector('.d6-view-enter'));
    await page.screenshot({path:join(output,viewport.width+'-intake.png'),animations:'disabled'});
    await openGroup('B01');
    await checkSignal('[data-dataset-capture]');
    for(let i=0;i<5;i++) {
      await tap('[data-dataset-capture]');
      await page.waitForFunction(k=>document.querySelector('mcv-shell').state.dataset.last_photo?.file===k,
        'test-camera-'+i+'.png');
    }
    await tap('[data-open-picker]'); await screen('tray');
    assert.equal(await locator('.cp-film').count(),5);
    await inspect('selection');
    await click('photo',0);await tap('button.btn[data-pick=zoom]');await click('swap');await click('rotate');await click('magnify');
    await locator('[name=cpLight]').fill('141');
    await locator('.cp-compare figure div').first().tap({position:{x:45,y:70}});
    const transforms=await locator('.cp-compare img').evaluateAll(images=>images.map(img=>[
      img.style.transformOrigin,img.style.transform,img.style.filter]));
    assert.deepEqual(transforms[0],transforms[1]);
    assert.match(transforms[0][1],/translate\(.*px, [1-9][\d.]*px\)/);
    assert.match(transforms[0][1],/rotate\(90deg\) scale\(2\)/);
    assert.equal(transforms[0][2],'brightness(141%)');
    assert.equal(await locator('.cp-compare figure').count(),2);
    await locator('.cp-compare figure div').first().tap();
    await inspect('compare');
    await click('back');await click('edit');
    await locator('[name=cpNotes]').fill('本机备注 <无渲染>');
    await click('save');await screen('tray');
    assert.equal(groups[0].photos[0].notes,'本机备注 <无渲染>');
    await click('tick',1);await waitText('核对选片 4 / 5');
    await click('photo',3);await click('remove');await waitText('核对选片 3 / 5');
    await click('remove');await screen('tray');assert.equal(groups[0].photos[3].removed,false);
    await click('remove');await screen('tray');assert.equal(groups[0].photos[3].removed,true);
    assert.equal(result.intents.includes('dataset.send'),false);
    await click('review');await inspect('review');
    assert.equal(await locator('.cp-batch-id strong').innerText(),'批次 · #'+groups[0].group_id.slice(-6));
    await send({busy:true});assert(await locator(action('submit')).isDisabled());
    await send({busy:false});await click('submit');await waitText('等待同步');
    assert.deepEqual(result.files,[0,2,4].map(i=>'test-camera-'+i+'.png'));
    await inspect('waiting');
    assert.equal(await locator('[data-pick=tick]').count(),0);
    lost=true;await waitText('选片记录暂时不可用');
    assert(await locator(action('retry')).isDisabled());
    lost=false;groups[0].state='published';await waitText('等工作台确认');
    groups[0].state='issue';groups[0].reason='回执不匹配';await waitText('回执不匹配');
    await click('retry');await waitText('等工作台确认');
    groups[0].state='rejected';groups[0].reason='工作台拒收缺失的配套记录';
    await waitText('工作台拒收缺失的配套记录');
    await click('retry');await waitText('等工作台确认');
    groups[0].state='received';groups[0].received_at='2026-12-19T11:22:33.000Z';
    await waitText('尚未人工审核');await inspect('received');
    assert.equal(await locator('.cp-batch-id strong').innerText(),'批次 · #'+groups[0].group_id.slice(-6));
    assert.equal(await locator('.cp-body time').innerText(),'2026-12-19 19:22:33');
    assert.equal(await locator('.cp-body time').getAttribute('title'),'UTC · '+groups[0].received_at);
    assert.equal(await locator('.cp-batch figure').count(),3);
    assert.equal(await locator('[data-pick=retry]').count(),0);
    assert.equal(result.intents.filter(k=>k==='dataset.send').length,1);
    await page.reload();await tap('[data-open-picker]');await click('group',0);
    await waitText('尚未人工审核');await tap('.cp-sheet header [data-pick=close]');
    await openGroup('B02');await tap('[data-dataset-capture]');await tap('[data-open-picker]');
    await click('flag');await waitText('准备重拍');
    await click('retake');await checkSignal(action('shoot'), true);
    await click('shoot');await waitText('重拍对照');await inspect('retake');
    await click('original');await waitText('核对选片 1 / 2');
    assert.deepEqual(groups[0].photos.map(f=>f.selected),[true,false]);
    await click('flag');await click('retake');await click('shoot');await waitText('重拍对照');
    await click('replacement');await waitText('核对选片 1 / 3');
    assert.deepEqual(groups[0].photos.map(f=>f.selected),[false,false,true]);
    await click('edit');
    await locator('[name=cpCategory]').selectOption('已固化的标准件');
    await locator('[name=cpRole]').selectOption('golden_clean');
    await click('save');await screen('tray');
    assert.equal(groups[0].category,'已固化的标准件');
    assert.equal(groups[0].photos[2].role,'golden_clean');
    await tap('.cp-sheet header [data-pick=close]');
    await tap('[data-dataset-metadata] summary');
    await locator('textarea[name=notes]').fill('补充的组备注');
    await tap('[data-open-picker]');await click('review');
    assert.equal(await locator(action('submit')).count(),0);
    await click('register');await locator(action('submit')).waitFor();
    assert.equal(groups[0].notes,'补充的组备注');
    assert.equal(groups[0].closed,true);
    await click('back');await click('list');await click('group',1);await waitText('尚未人工审核');
    await tap('.cp-sheet header [data-pick=close]');await locator('[data-dataset-open]').waitFor();
    assert.equal(result.intents.filter(k=>k==='dataset.send').length,1);
    groups[0].photos[2].source='mock';
    await tap('[data-open-picker]');await click('group',0);await click('review');
    assert(await locator(action('submit')).isDisabled());
    await send({stopped:true});
    await locator('[data-picker-open]').waitFor({state:'detached'});
    assert.deepEqual(result.unexpected,[]);
    assert.deepEqual(result.errors,[]);
    result.passed=true;
  } catch (err) {
    console.error('screen:',(await locator('body').innerText()).slice(0,600),result.errors,result.unexpected);
    await page.screenshot({path:join(output,viewport.width+'-failure.png')});
    throw err;
  } finally { await context.close(); }
}

test('Touch picker in formal kiosk with injected signals only', async t=>{
  const base=resolve(process.env.MCV_PICKER_OUTPUT || tmpdir());
  await mkdir(base,{recursive:true});
  const output=await mkdtemp(join(base,'capture-picker-'));
  console.log('Picker evidence',output);
  const browser=await chromium.launch({headless:true,executablePath:process.env.MCV_QA_BROWSER,
    args:['--disable-background-networking','--disable-gpu','--host-resolver-rules=MAP * ~NOTFOUND']});
  const report={scope:'Purely synthetic charts and intercepted browser traffic. No hardware, share or live server.',cases:[]};
  try {
    for(const viewport of [{width:800,height:480},{width:1920,height:1080}]) {
      await t.test(viewport.width+'x'+viewport.height,async()=>{
        const result={viewport,passed:false,errors:[],unexpected:[],inputs:{},intents:[],screens:{},screenshots:{}};
        report.cases.push(result);
        await exercise(browser,viewport,output,result);
      });
    }
  } finally {
    await browser.close();
    report.passed=report.cases.length===2 && report.cases.every(c=>c.passed);
    report.test=sha(await readFile(fileURLToPath(import.meta.url)));
    await writeFile(join(output,'summary.json'),JSON.stringify(report,null,2)+'\n');
  }
});
