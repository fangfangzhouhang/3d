// The real kiosk already publishes closed groups to dataset_inbox.
// This exercise has no real-device adapter. Its packets fail closed under Store.ingest.
const workbenchPort = (()=>{
  const folders={'未固化':'uncured','已固化的标准件':'cured_standard'};
  const identity=['part_id','device','setup_id'];
  const encoder=new TextEncoder();
  const bytes=t=>encoder.encode(t);
  const json=o=>bytes(JSON.stringify(o,null,2)+'\n');
  const asBytes=dataURL=>Uint8Array.from(atob(dataURL.split(',')[1]),s=>s.charCodeAt(0));
  const prefix=g=>identity.map((k,i)=>g[k]?['part','device','setup'][i]+'-'+g[k]+'__':'').join('');
  const schema=Object.freeze({producer:'5952fa7',consumer:'055bd59',legacy_consumer:'439e432',channel:'closed_group_directory',simulation:true,write_to_share:false});
  function plan(group){
    if(!group||!Object.hasOwn(folders,group.category)||!group.group_id||!Object.keys(mcvForms.required).every(k=>String(group[k]||'').trim()))throw Error('请完整登记样本组。');
    return { ...schema, directory:'dataset_inbox/'+group.group_id+'/'+folders[group.category]+'/',manifest:'group.json',needs_camera:true,held:true };
  }
  function registration(form){
    const values=Object.fromEntries(new FormData(form));
    for(const k of Object.keys(values))values[k]=values[k].trim()||null;
    for(const [k,v] of Object.entries(mcvForms.required))if(!values[k])throw Error('请填写'+v);
    for(const k of identity)if(values[k]&&!/^[\p{L}\p{N}_-][\p{L}\p{N}_.-]{0,47}$/u.test(values[k]))throw Error('请核对零件、设备和设置编号。');
    if(values.scale_um_per_px!=null){values.scale_um_per_px=Number(values.scale_um_per_px);if(!Number.isFinite(values.scale_um_per_px)||values.scale_um_per_px<=0)throw Error('成像尺度需为正数。')}
    const at=new Date();
    const id='grp-'+at.toISOString().slice(0,10).replaceAll('-','')+'-'+(values.part_id||'unassigned')+'-'+String(BigInt(Date.now())*100000000n+BigInt(Math.floor(Math.random()*100000000)));
    const g={...values,group_id:id,created_at:at.toISOString(),simulation_only:true};
    plan(g);return {group:g,frames:[],role:'',closed:false}
  }
  function makeFrame(data,run,g,role){
    const now=new Date(), stamp=now.toISOString().slice(0,19).replace(/[-:]/g,'')+'Z';
    const name=(g?'camera-'+stamp+'-sim-':'mock-'+stamp+'-')+crypto.randomUUID().slice(0,12)+'.png';
    const [x,y]=run.pos;
    return {png:asBytes(data),sidecar:{file:name,role:role||null,captured_at:now.toISOString(),source:'mock',simulation_only:true,run_id:run.run,
      stage_x:null,stage_y:null,stage_z:null,simulated_steps:run.known?[x,y,run.z]:null,reference_epoch:run.known?run.epoch:null,
      exposure_us:null,gain:null,light_percent:run.light,focus_score:null,focus_state:run.focus||'manual',frame_kind:'synthetic_preview',
      width:900,height:600,physical_effect_verified:false,pump_connected:false}};
  }
  // ZIP STORE, UTF-8 names. Small bundles only, no external libraries or network.
  const lut=Uint32Array.from({length:256},(_,i)=>{let n=i;for(let k=0;k<8;k++)n=n&1?(n>>>1)^0xedb88320:n>>>1;return n>>>0});
  function crc(data){let n=0xffffffff;for(const v of data)n=lut[(n^v)&255]^(n>>>8);return (n^0xffffffff)>>>0}
  function zip(files){
    const data=[],directory=[];let offset=0,size=0;
    const u16=n=>[n&255,(n>>>8)&255],u32=n=>[...u16(n),...u16(n>>>16)];
    for(const [path,content] of files){
      const name=bytes(path),meta=[...u16(20),...u16(2048),0,0,0,0,33,0,...u32(crc(content)),...u32(content.length),...u32(content.length),...u16(name.length),0,0];
      const head=Uint8Array.from([80,75,3,4,...meta,...name]);
      const rec=Uint8Array.from([80,75,1,2,20,0,...meta,...Array(10).fill(0),...u32(offset),...name]);
      directory.push(rec);data.push(head,content);size+=rec.length;offset+=head.length+content.length;
    }
    return new Blob([...data,...directory,Uint8Array.from([80,75,5,6,0,0,0,0,...u16(files.length),...u16(files.length),...u32(size),...u32(offset),0,0])],{type:'application/zip'});
  }
  function packet(entry){
    if(!entry.tx)throw Error('必须确认选片后才能打包。');
    const group=entry.tx.group,frames=entry.tx.frames;const info=plan(group);
    if(!frames.length)throw Error('暂无采集图。');
    const path='simulation_only/'+group.group_id+'/'+folders[group.category]+'/';
    const files=[[path+info.manifest,json(group)]];
    for(const {sidecar:m,png} of frames){
      if(!m.simulation_only||m.source!=='mock'||!Object.hasOwn(mcvForms.roles,m.role)||m.role==='post_spray')throw Error('演练包角色或来源不正确。');
      files.push([path+m.file,png],[path+m.file.replace(/\.png$/,'.json'),json(m)]);
    }
    return zip(files);
  }
  function download(blob,name){
    const a=document.createElement('a');a.href=URL.createObjectURL(blob);a.download=name;document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(a.href),5000);
  }
  const digest=async png=>Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',png)),v=>v.toString(16).padStart(2,'0')).join('');
  async function freeze(g,frames){
    if(g.tx||!frames.length||frames.some(f=>!f.selected||f.removed||f.retake||!Object.hasOwn(mcvForms.roles,f.sidecar.role)))throw Error('请先检查选片。');
    const selected=structuredClone(frames);
    const photos=[];
    for(const f of selected){
      f.sidecar.ordinal=f.number;
      const sha256=await digest(f.png);
      if(photos.some(p=>p.sha256===sha256))throw Error('有相同原图。请只选其中一张，或改变取景后重拍。');
      photos.push({file:f.sidecar.file,sha256});
    }
    const workbench={submission_id:crypto.randomUUID().replaceAll('-',''),photos};
    return {group:{...structuredClone(g.group),workbench},frames:selected,state:'queued',attempts:0,created_at:new Date().toISOString()};
  }
  function utc(v){
    if(typeof v!=='string'||!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,9})?(?:Z|\+00:00)$/.test(v)||!Number.isFinite(Date.parse(v)))return false;
    return new Date(v).toISOString().slice(0,19)===v.slice(0,19);
  }
  // Parse syntax first. Before accepting the result, reject duplicate keys in every
  // object, including escaped equivalents that JSON.parse would silently overwrite.
  function parseRecord(raw){
    const data=JSON.parse(raw),levels=[];
    for(const match of raw.matchAll(/"(?:\\[\s\S]|[^"\\])*"|[{}\[\]]/g)){
      const token=match[0];
      if(token==='{'||token==='[')levels.push(new Set());
      else if(token==='}'||token===']')levels.pop();
      else if(/^\s*:/.test(raw.slice(match.index+token.length))){
        const key=JSON.parse(token),keys=levels.at(-1);
        if(keys.has(key))throw Error('回执包含重复字段');
        keys.add(key);
      }
    }
    return data;
  }
  function validate(tx,r){
    const w=tx.group.workbench;
    if(!r||r.group_id!==tx.group.group_id||r.submission_id!==w.submission_id)throw Error('组号或提交号不匹配');
    const receipt=r.schema==='mcv-workbench-receipt-v1';
    if(receipt&&r.status==='rejected'&&typeof r.reason==='string'&&r.reason.trim())return {state:'rejected',reason:r.reason.slice(0,240)};
    if(receipt?r.status!=='received'||!utc(r.received_at):r.schema!=='mcv-touch-delivery-v1'||r.status!=='published'||!utc(r.published_at))throw Error('记录类型、状态或 UTC 时间无效');
    if(r.count!==w.photos.length||!Array.isArray(r.photos)||r.photos.length!==r.count)throw Error('照片数量不匹配');
    const wanted=new Map(w.photos.map(v=>[v.file,v.sha256]));
    for(const p of r.photos){if(!p||!wanted.has(p.file)||wanted.get(p.file)!==p.sha256)throw Error('原图文件名或哈希不匹配');wanted.delete(p.file)}
    if(wanted.size)throw Error('照片清单缺项');
    if(receipt)return {state:'received',received_at:r.received_at};
    return {state:'published',published_at:r.published_at};
  }
  return {registration,makeFrame,plan,packet,download,schema,freeze,parseRecord,validate,digest};
})();
