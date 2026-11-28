import test from 'node:test';
import assert from 'node:assert/strict';

const registry=new Map();
class Element extends EventTarget{constructor(){super();this.innerHTML='';this.style={}}}
globalThis.HTMLElement=Element;
globalThis.customElements={define:(name,ctor)=>registry.set(name,ctor)};
globalThis.document={documentElement:{style:{}}};
await import('../app.js');

test('slide.open preserves explicit null beside a residual target and passes an explicit target ID',async()=>{
 const Shell=registry.get('mcv-shell');assert.ok(Shell,'real application shell is registered');
 const shell=new Shell(),opened=[];
 shell.state={treatment:{active:true,target_id:'T3'}};
 shell.route='treatment';shell.suppressClickUntil=0;
 shell.openSlide=async id=>{opened.push(id)};
 const clickFor=id=>{
  const actionNode={disabled:false,dataset:{action:'slide.open',args:JSON.stringify({id})}};
  return {target:{closest:selector=>selector==='[data-action]'?actionNode:null},preventDefault(){},stopPropagation(){}};
 };
 await shell.click(clickFor(null));
 await shell.click(clickFor('T6'));
 assert.deepEqual(opened,[null,'T6']);
});
