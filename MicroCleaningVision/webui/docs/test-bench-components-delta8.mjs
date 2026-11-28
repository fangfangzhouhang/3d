import test from 'node:test';
import assert from 'node:assert/strict';
const registry=new Map();
globalThis.HTMLElement=class extends EventTarget{};
globalThis.customElements={define:(name,ctor)=>registry.set(name,ctor)};
globalThis.document={documentElement:{style:{}}};
const {residualCutX,targetCropSVG,treatmentHTML}=await import('../treatment.js');
await import('../app.js');
const near=(a,b)=>assert.ok(Math.abs(a-b)<1e-8,`${a} != ${b}`);

test('residual crops solve the original contour area, including a concave polygon',()=>{
 const box=[[0,0],[8,0],[8,4],[0,4]];
 near(residualCutX({shape:'rect',points:box},.25),2);
 near(residualCutX({shape:'ellipse',points:box},.5),4);
 near(residualCutX({shape:'circle',cx:7,cy:9,r:4},.5),7);
 // L shape: area 12; its left 2x4 rectangle has area 8.
 const concave={shape:'polygon',points:[[0,0],[4,0],[4,2],[2,2],[2,4],[0,4]]};
 near(residualCutX(concave,2/3),2);near(residualCutX({...concave,points:[...concave.points].reverse()},2/3),2);
 near(residualCutX(concave,0),0);near(residualCutX(concave,1),4);
});

test('before and current crops share coordinates and change only residual area from the ledger',()=>{
 const t={id:'T3',gx:12,gy:8,area_before:100,shape:'rect',points:[[100,100],[200,100],[200,200],[100,200]]};
 const s={panorama:{width_px:1200,height_px:800,range_mm:{width:30,height:20}}};
 const before=targetCropSVG(t,s,{area_after:100},{key:'a'}),after=targetCropSVG(t,s,{area_after:30},{key:'b'});
 assert.equal(before.match(/viewBox="([^"]+)/)[1],after.match(/viewBox="([^"]+)/)[1]);
 assert.match(before,/data-residual-ratio="1"/);assert.match(after,/data-residual-ratio="0.3"/);
 near(Number(after.match(/data-cut-x="([^"]+)/)[1]),130);
 assert.match(after,/MOCK/);assert.doesNotMatch(after,/<image/,'does not reuse a stale camera frame');
});

test('treatment page keeps stain evidence on the left and history entry on the right without jog or spray controls',()=>{
 const t={id:'T3',gx:12,gy:8,area_before:100,history:[{kind:'initial',source:'脚本轮次',area_after:100,rate:0,round:0,sequence:0}]};
 const html=treatmentHTML({targets:[t],treatment:{target_id:'T3',active:true},panorama:{width_px:1200,height_px:800,range_mm:{width:30,height:20}}});
 assert.match(html,/treatment-list/);assert.match(html,/treatment-history/);
 assert.match(html,/target-crop/);assert.match(html,/slide\.open/);
 assert.doesNotMatch(html,/data-action="jog"|data-action="target\.spray"|treatment-pad|treatment-knob/);
});

test('navigation keeps the actual destination while guarding a draft or an unfinished adjustment',async()=>{
 const shell=new (registry.get('mcv-shell'))();shell.route='annotation';shell.annotationDraft={};let cancelled=0;
 shell.cancelAnnotation=()=>cancelled++;await shell.navigate('report');assert.equal(cancelled,1);assert.deepEqual(shell.pendingNavigation,{id:'report',mode:null});
 shell.annotationDraft=null;shell.state={adjustment:{active:true}};shell.showOverlay=html=>shell.dialog=html;shell.renderPage=()=>{};globalThis.history={replaceState(){}};
 await shell.navigate('review','recheck');assert.equal(shell.route,'work');assert.equal(shell.overlay,'adjust-navigation');assert.match(shell.dialog,/核对偏移后离开/);assert.deepEqual(shell.pendingNavigation,{id:'review',mode:'recheck'});
});

test('invalidated distance stays unknown and bench page exposes no legacy spray or jog controls',()=>{
 const h={kind:'initial',source:'脚本轮次',area_after:100,rate:0,round:0,sequence:0},t={id:'T3',gx:12,gy:8,area_before:100,history:[h]};
 const html=treatmentHTML({targets:[t],treatment:{target_id:'T3',invalidated:true,distance_mm:null,nozzle_mm:null},panorama:{width_px:1200,height_px:800,range_mm:{width:30,height:20}}});
 assert.match(html,/当前偏差 <b>—<\/b>/);assert.match(html,/喷点偏移 ΔX — · ΔY — mm/);
 assert.match(html,/data-action="slide\.open"/);
 assert.doesNotMatch(html,/data-action="target\.spray"|data-action="target\.recheck"|data-action="jog"/);
});
