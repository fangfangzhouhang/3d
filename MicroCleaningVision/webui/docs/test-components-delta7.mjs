// Independent geometry oracles. No UI state, devices, or calibration files are changed.
import test from 'node:test';
import assert from 'node:assert/strict';
import {areaPx,areaMm,simplifyFreehand,geometryBounds,geometryFromTarget,createDraft,draftDirty,isSimplePolygon} from '../shape-geometry.js';

const panorama={width_px:1200,height_px:800,range_mm:{width:30,height:20}};
const factor=(panorama.range_mm.width/panorama.width_px)*(panorama.range_mm.height/panorama.height_px);
const near=(actual,expected,epsilon=1e-9)=>assert.ok(Math.abs(actual-expected)<=epsilon,`${actual} != ${expected}`);
const box=[[100,100],[260,100],[260,180],[100,180]];
const cases=[
 ['circle',{shape:'circle',cx:300,cy:240,r:40},Math.PI*40*40],
 ['rect',{shape:'rect',points:box},160*80],
 ['ellipse',{shape:'ellipse',points:box},Math.PI*80*40],
 ['polygon',{shape:'polygon',points:[[0,0],[120,0],[0,80]]},120*80/2],
];
for(const [name,geometry,pixels] of cases){
 test(`${name}: known analytic image area and existing panorama dimensions give the same mm²`,()=>{
  const snapshot=JSON.stringify(geometry);
  near(areaPx(geometry),pixels);near(areaMm(geometry,panorama),pixels*factor);
  assert.equal(JSON.stringify(geometry),snapshot);
 });
}

test('concave polygons and either contour orientation retain the same positive area',()=>{
 const points=[[0,0],[6,0],[6,2],[2,2],[2,6],[0,6]],before=JSON.stringify(points);
 near(areaPx({shape:'polygon',points}),20);
 near(areaPx({shape:'polygon',points:[...points].reverse()}),20);
 near(areaPx({shape:'polygon',points:points.map(([x,y])=>[x+411.75,y+219.125])}),20);
 assert.equal(JSON.stringify(points),before);
});

test('rectangles and ellipses use the full bounding box without depending on drag direction',()=>{
 for(const [name,geometry,pixels] of cases.filter(c=>['rect','ellipse'].includes(c[0]))){
  near(areaPx({...geometry,points:[...box].reverse()}),pixels);
  near(areaPx({...geometry,points:box.map(([x,y])=>[x+17,y-19])}),pixels);
 }
 const circle=cases[0][1],bounds=geometryBounds(circle);
 assert.ok(bounds,'circle has finite extent');
 assert.equal(JSON.stringify(circle),JSON.stringify(cases[0][1]));
});

test('freehand simplification removes sub-epsilon wobble and preserves the real corner',()=>{
 const input=[];
 for(let x=0;x<=200;x++)input.push([x,Math.sin(x)*.35]);
 for(let y=1;y<=100;y++)input.push([200+Math.sin(y)*.35,y]);
 input.push([0,100]);
 const snapshot=JSON.stringify(input),result=simplifyFreehand(input,2.2,48);
 assert.ok(result.length>=3&&result.length<=48);
 assert.ok(result.some(([x,y])=>Math.hypot(x-200,y)<=2.2),'right-angle corner remains');
 assert.equal(JSON.stringify(input),snapshot,'simplification does not mutate the captured input');
});

test('dense freehand contours stay within 48 vertices and retain circular area within 3 percent',()=>{
 const input=Array.from({length:1440},(_,i)=>{const t=2*Math.PI*i/1440;return [550+180*Math.cos(t),350+180*Math.sin(t)]});
 const result=simplifyFreehand(input,2.2,48);
 assert.ok(result.length>=3&&result.length<=48);
 const area=areaPx({shape:'polygon',points:result});
 assert.ok(Math.abs(area-Math.PI*180**2)/(Math.PI*180**2)<.03);
 assert.equal(new Set(result.map(p=>p.join(','))).size,result.length,'no duplicate closing vertex');
});

test('legacy manual target starts a redraw without inventing a radius or migrating its source record',()=>{
 const legacy={id:'T6',source:'manual',gx:17.4,gy:11.9,area_before:150},snapshot=JSON.stringify(legacy);
 const geometry=geometryFromTarget(legacy,panorama);
 assert.equal(geometry,null,'scripted area does not prove a recorded circle geometry');
 const draft=createDraft(legacy,panorama);assert.equal(draftDirty(draft),false);assert.equal(draft.legacy,true);
 assert.equal(JSON.stringify(legacy),snapshot);
});

test('a nonzero shoelace area does not make a crossing contour a valid simple polygon',()=>{
 const crossing=[[0,0],[80,60],[0,60],[120,0]];
 near(areaPx({shape:'polygon',points:crossing}),1200);
 assert.equal(isSimplePolygon(crossing),false);
 assert.equal(isSimplePolygon(box),true);
 assert.equal(isSimplePolygon([[0,0],[6,0],[6,2],[2,2],[2,6],[0,6]]),true);
});
