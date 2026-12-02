// Startup/event behavior in Node; native touch scrolling and history run in headless QA.
import test from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';

const registry=new Map();
class Element extends EventTarget {
 constructor(){super();this.innerHTML='';this.style={}}
}
globalThis.HTMLElement=Element;
globalThis.customElements={define:(name,ctor)=>registry.set(name,ctor)};
globalThis.window=new EventTarget();
globalThis.document={documentElement:{style:{}}};
globalThis.localStorage={getItem:()=>null};
globalThis.EventSource=class extends EventTarget {close(){this.closed=true}};
await import('../app.js');

function startup(hash='#work'){
 globalThis.location=new URL('http://127.0.0.1:8765/?display=kiosk'+hash);
 const entries=[location.href],calls=[];
 globalThis.history={
  pushState(state,title,url){location.href=new URL(url,location.href).href;entries.push(location.href);calls.push({type:'push',url:location.href})},
  replaceState(state,title,url){location.href=new URL(url,location.href).href;entries[entries.length-1]=location.href;calls.push({type:'replace',url:location.href})},
  back(){if(entries.length<2)return;entries.pop();location.href=entries.at(-1);window.dispatchEvent(new Event('popstate'))},
 };
 const shell=new (registry.get('mcv-shell'))();
 let renders=0;
 shell.renderPage=()=>{renders++};shell.load=()=>{};
 shell.connectedCallback();
 return {shell,entries,calls,renders:()=>renders};
}

test('CSS disables overscroll and root gestures while every existing scroller keeps pan-y',async()=>{
 const css=await readFile(new URL('../styles.css',import.meta.url),'utf8');
 const rules=[...css.replace(/\/\*[\s\S]*?\*\//g,'').matchAll(/([^{}]+)\{([^{}]*)\}/g)];
 function has(selector,declaration){return rules.some(([,selectors,body])=>selectors.trim().split(',').map(s=>s.trim()).includes(selector)&&new RegExp(declaration).test(body))}
 for(const selector of ['html','body'])assert.ok(has(selector,'overscroll-behavior\\s*:\\s*none'));
 assert.ok(has('mcv-shell','touch-action\\s*:\\s*none'));
 const scrollers=['.rail','.deck>.card','.page','.dialog','.drawer','.content','.adjust-console','.adjust-confirm-wrap','.adjust-main','.panorama-rail','.panorama-main','.recheck-main','.report-rounds','mcv-dataset-capture-panel'];
 for(const selector of scrollers){assert.ok(has(selector,'touch-action\\s*:\\s*pan-y'),selector);assert.ok(has(selector,'overscroll-behavior\\s*:\\s*none'),selector)}
 // Pin all existing overflow:auto selectors, including portrait wrappers.
 for(const [,selectors,body] of rules){
  if(!/\boverflow\s*:\s*auto\b/.test(body))continue;
  for(const selector of selectors.trim().split(','))assert.ok(scrollers.includes(selector.trim()),`Unprotected scroller: ${selector}`);
 }
});

test('startup adds exactly one same-URL guard and repeated Back retains the active view',()=>{
 const qa=startup();
 try{
  assert.deepEqual(qa.entries,['http://127.0.0.1:8765/?display=kiosk#work','http://127.0.0.1:8765/?display=kiosk#work']);
  qa.shell.navigate('report');assert.equal(qa.entries.length,2);assert.equal(location.hash,'#report');
  for(let i=0;i<5;i++){history.back();assert.equal(qa.shell.route,'report');assert.equal(location.hash,'#report');assert.equal(qa.entries.length,2)}
  assert.equal(qa.renders(),2,'Back must not execute a page transition');
  assert.equal(location.search,'?display=kiosk');
  window.dispatchEvent(new Event('popstate'));assert.equal(qa.shell.route,'report');assert.equal(location.hash,'#report');
 }finally{qa.shell.disconnectedCallback()}
});

test('all normal navigation stays usable without growing browser history',()=>{
 const qa=startup();
 try{
  for(const route of ['report','home','work','review','jog']){qa.shell.navigate(route);assert.equal(qa.shell.route,route);assert.equal(location.hash,'#'+route);assert.equal(qa.entries.length,2)}
  qa.shell.state={adjustment:{active:true}};qa.shell.navigate('report');assert.equal(qa.shell.route,'work');
  qa.shell.state={};qa.shell.notify=()=>{};qa.shell.navigate('gallery');assert.equal(qa.shell.route,'work');
 }finally{qa.shell.disconnectedCallback()}
});

test('automatic loop routing replaces the URL and Back cannot undo it',()=>{
 const qa=startup();
 try{
  qa.shell.network=()=>{};qa.shell.renderConfirmation=()=>{};
  qa.shell.accept({session:'test',revision:1,phase:'review',panorama:{},adjustment:null});
  assert.equal(qa.shell.route,'review');assert.equal(location.hash,'#review');assert.equal(qa.entries.length,2);
  history.back();assert.equal(qa.shell.route,'review');assert.equal(location.hash,'#review');
 }finally{qa.shell.disconnectedCallback()}
});

test('root contextmenu is canceled and disconnect removes the window history trap',()=>{
 const qa=startup();
 try{
  const event=new Event('contextmenu',{bubbles:true,cancelable:true});qa.shell.dispatchEvent(event);assert.equal(event.defaultPrevented,true);
 }finally{qa.shell.disconnectedCallback()}
 const count=qa.calls.length;window.dispatchEvent(new Event('popstate'));assert.equal(qa.calls.length,count);assert.equal(qa.shell.events.closed,true);
});
