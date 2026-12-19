import {escape as e} from './components.js';

const states = {
  local: '本机已保存', queued: '等待同步', published: '已送达共享目录 · 等工作台确认',
  received: '工作台已接收', issue: '需处理', rejected: '需处理 · 工作台拒收',
};
const selected = f => f.selected === true && !f.removed && !f.retake;
const originals = g => g.photos.filter(selected);
const label = g => [g.design_id, g.batch_id].filter(Boolean).join(' / ') || g.group_id;
const button = (action, text, mode = '', disabled = false) =>
  `<button type="button" class="btn ${mode}" data-pick="${action}" ${disabled ? 'disabled' : ''}>${e(text)}</button>`;
const photo = (n, alt) => `<img data-photo-index="${n}" alt="${e(alt)}" draggable="false">`;
const editable = g => g?.state === 'local' && !g.submission_id;
const pageSize = 6;
const batchId = g => `<div class="cp-info cp-batch-id">
  <strong>批次 · #${e(g.group_id.slice(-6))}</strong><span>${e(g.group_id)}</span></div>`;

function receiptTime(utc) {
  if (!utc) return '';
  const d = new Date(utc);
  if (!Number.isFinite(d.getTime())) return '';
  const pad = n => String(n).padStart(2,'0');
  return [d.getFullYear(),pad(d.getMonth()+1),pad(d.getDate())].join('-')+' '+
    [d.getHours(),d.getMinutes(),d.getSeconds()].map(pad).join(':');
}

// A sheet inside the normal live page keeps the shell's stop and status bar exposed.
// The bridge owns originals, choices, frozen submissions and receipt validation.
export class CapturePicker {
  constructor(panel, roles, categories) {
    this.panel = panel;
    this.roles = roles;
    this.categories = categories;
    this.generation = 0;
    this.groupId = '';
  }

  get group() { return this.groups?.find(g => g.group_id === this.groupId); }
  get current() { return this.group?.photos.find(f => f.file === this.file); }
  get writable() {
    return this.root && !this.pending && !this.error && !this.panel.pending && !this.panel.blocked;
  }

  async open(id) {
    const {online, state} = this.panel.data;
    if (this.root || !online || !state?.csrf_token || this.panel.pending) return;
    this.session = state.session;
    this.token = state.csrf_token;
    this.groupId = id || '';
    this.file = null;
    this.pending = false;
    this.error = this.notice = '';
    this.groups = [];
    this.urls = new Map();
    this.controller = new AbortController();
    this.view = 'loading';
    const root = this.root = document.createElement('section');
    root.className = 'cp-layer';
    root.setAttribute('data-picker-open', '');
    root.setAttribute('role', 'dialog');
    root.setAttribute('aria-label', '本机选片与发送');
    root.addEventListener('click', event => {
      const b = event.target.closest('[data-pick]');
      if (b && !b.disabled) void this.act(b.dataset.pick, Number(b.dataset.index));
    });
    root.addEventListener('keydown', event => {
      if (event.key === 'Escape') { event.stopPropagation(); this.close(); }
    });
    root.addEventListener('input', event => {
      if (event.target.name === 'cpLight') {
        this.light = Number(event.target.value);
        this.transform();
      }
    });
    // Keep both enlarged images aligned while inspecting corners and edges.
    root.addEventListener('pointerdown', event => {
      const area = event.target.closest('.cp-compare figure div');
      if (!area || !event.isPrimary || this.zoom === 1) return;
      const {left,top,width,height} = area.getBoundingClientRect();
      const pan = ev => {
        const offset = ratio => 1 - 2 * Math.max(0, Math.min(1,ratio));
        this.panX = offset((ev.clientX-left)/width);
        this.panY = offset((ev.clientY-top)/height);
        this.transform();
      };
      area.setPointerCapture(event.pointerId);
      area.addEventListener('pointermove',pan);
      area.addEventListener('lostpointercapture',()=>area.removeEventListener('pointermove',pan),{once:true});
      pan(event);
    });
    this.panel.querySelector('.live-dataset').inert = true;
    this.panel.append(root);
    this.draw();
    await this.refresh(true);
  }

  close() {
    if (!this.root) return;
    clearTimeout(this.timer);
    this.controller.abort();
    this.deactivateImages();
    this.root.remove();
    this.root = null;
    this.panel.querySelector('.live-dataset').inert = false;
    if (this.panel.isConnected && !this.panel.hidden) this.panel.browse.focus({preventScroll:true});
  }

  update() {
    if (!this.root) return;
    const {state, online} = this.panel.data;
    if (this.panel.hidden || state?.session !== this.session || state?.csrf_token !== this.token) {
      this.close();
      return;
    }
    if (state?.confirmation || state?.stopped || state?.phase === 'stopped' || state?.pump || state?.adjustment?.active) {
      this.close();
      return;
    }
    const live = this.root.querySelector('[data-cp-live]');
    if (live) {
      if (this.panel.canCapture && this.panel.data.preview?.src) {
        if (live.getAttribute('src') !== this.panel.data.preview.src) live.src = this.panel.data.preview.src;
      } else live.removeAttribute('src');
    }
    const feedback = this.root.querySelector('[data-cp-message]');
    const message = !online ? '桥未连接，已暂停操作' : this.pending ? '正在保存…'
      : this.error || this.notice || (state?.busy ? '设备忙，请稍候' :
        live && !this.panel.canCapture ? '暂无可用实时帧，无法重拍' : '');
    if (feedback.textContent !== message) feedback.textContent = message;
    feedback.hidden = !message;
    for (const b of this.root.querySelectorAll('[data-write]')) {
      b.disabled = !this.writable || b.hasAttribute('data-denied') ||
        (b.dataset.pick === 'shoot' && (!this.panel.canCapture || this.panel.groupId !== this.groupId)) ||
        (['submit','retry'].includes(b.dataset.pick) && state.mode !== 'real');
    }
    if (this.wasOffline && online) this.schedule(0);
    this.wasOffline = !online;
  }

  request(path, signal) {
    return fetch('/api/capture/' + path, {cache:'no-store', credentials:'same-origin', redirect:'error',
      headers:{'X-MCV-Token':this.token}, signal});
  }

  schedule(delay = 1800) {
    clearTimeout(this.timer);
    if (this.root && (this.error || ['status', 'list','loading'].includes(this.view))) {
      this.timer = setTimeout(() => this.refresh(), delay);
    }
  }

  async refresh(first = false) {
    const root = this.root;
    if (!root || this.pending || !this.panel.data.online) return;
    const generation = ++this.generation;
    const request = AbortSignal.any([this.controller.signal, AbortSignal.timeout(8000)]);
    try {
      const response = await this.request('groups', request);
      if (!response.ok) throw Error();
      const result = await response.json();
      if (root !== this.root || generation !== this.generation || this.pending) return;
      if (!Array.isArray(result.groups) || result.groups.some(g => !Array.isArray(g.photos))) throw Error();
      const changed = this.error || JSON.stringify(this.groups) !== JSON.stringify(result.groups);
      this.error = '';
      this.enabled = result.archive_enabled === true;
      this.groups = result.groups;
      if (first || this.view === 'loading') this.showGroup(this.groupId,this.file);
      else if (changed && ['status','list'].includes(this.view)) this.draw();
      else this.update();
    } catch {
      if (root !== this.root || generation !== this.generation) return;
      this.error = '选片记录暂时不可用，正在重试';
      this.update();
    } finally {
      if (root === this.root && generation === this.generation) this.schedule();
    }
  }

  showGroup(id, file) {
    this.groupId = id;
    this.notice = '';
    const g = this.group;
    if (!g) this.view = 'list';
    else {
      this.file = g.photos.find(f => f.file === file)?.file ?? g.photos.at(-1)?.file;
      this.view = editable(g) ? 'tray' : 'status';
    }
    this.draw();
    this.schedule();
  }

  // Only one local command at a time. Never retry a write automatically in the UI.
  async write(commands, after) {
    if (!this.writable) return;
    const root = this.root, group_id = this.groupId;
    const generation = ++this.generation;
    this.pending = true;
    clearTimeout(this.timer);
    this.update();
    let failed = false;
    try {
      for (const [intent, args] of commands) {
        if (root !== this.root || this.panel.blocked ||
            !await this.panel.data.send(intent, {group_id, ...args})) {
          failed = true;
          break;
        }
      }
    } catch { failed = true; }
    if (root !== this.root || generation !== this.generation) return;
    this.pending = false;
    this.view = 'loading';
    this.draw();
    await this.refresh(true);
    if (root !== this.root) return;
    if (failed) this.notice = '操作未完成，请核对本机记录后再试';
    else if (this.group && !this.error && after) after(this.group);
    this.update();
  }

  deactivateImages() {
    this.imageLoads?.abort();
    this.observer?.disconnect();
    for (const url of this.urls.values()) URL.revokeObjectURL(url);
    this.urls.clear();
  }

  bindImages(g) {
    this.imageLoads?.abort();
    this.observer?.disconnect();
    const photos = [...this.root.querySelectorAll('[data-photo-index]')];
    const visible = new Set(photos.map(img => g.photos[Number(img.dataset.photoIndex)]?.file));
    for (const [file,url] of this.urls) {
      if (!visible.has(file)) {
        URL.revokeObjectURL(url);
        this.urls.delete(file);
      }
    }
    const signal = (this.imageLoads = new AbortController()).signal;
    const loading = new Map();
    const load = async img => {
      const file = g.photos[Number(img.dataset.photoIndex)]?.file;
      if (!file) return;
      try {
        if (!this.urls.has(file) && !loading.has(file)) {
          const query = new URLSearchParams({group_id:g.group_id, file});
          loading.set(file, (async () => {
            const r = await this.request('photo?' + query, signal);
            if (!r.ok || r.headers.get('Content-Type')?.split(';')[0] !== 'image/png') throw Error();
            const blob = await r.blob();
            if (!signal.aborted) this.urls.set(file, URL.createObjectURL(blob));
          })());
        }
        if (loading.has(file)) await loading.get(file);
        if (!signal.aborted) img.src = this.urls.get(file);
      } catch { if (!signal.aborted) img.alt = '原片暂不可读'; }
    };
    this.observer = new IntersectionObserver(entries => entries.forEach(entry => {
      if (!entry.isIntersecting) return;
      this.observer.unobserve(entry.target);
      void load(entry.target);
    }));
    for (const img of photos) this.observer.observe(img);
  }

  draw() {
    if (!this.root) return;
    const g = this.group;
    if (!g && this.view !== 'loading') this.view = 'list';
    if (g && !editable(g) && this.view !== 'list') this.view = 'status';
    const {heading, body, footer = '', aside = ''} = this[this.view + 'Page'](g);
    this.root.innerHTML = `<div class="cp-sheet" data-cp-screen="${this.view}">
      <header><h2>${e(heading)}</h2><span>${e(aside)}</span>${button('close','关闭','cp-quiet')}</header>
      <p role="status" data-cp-message hidden></p>
      <div class="cp-body">${body}</div>
      ${footer ? `<footer>${footer}</footer>` : ''}</div>`;
    for (const b of this.root.querySelectorAll('[data-pick]')) {
      if (['tick','remove','flag','save','register','shoot','original','replacement','submit','retry'].includes(b.dataset.pick)) {
        b.setAttribute('data-write', '');
        if (b.disabled) b.setAttribute('data-denied', '');
      }
    }
    // Keep the visible originals cached through the local write/read round trip.
    if (this.view !== 'loading') this.bindImages(g);
    this.update();
  }

  loadingPage() {
    return {heading:'本机选片', body:'<p class="cp-blank">读取本机记录…</p>'};
  }

  listPage() {
    return {heading:'本机采集组', aside:this.groups.length + ' 组',
      body: this.groups.length ? '<div class="cp-list">' + this.groups.map((g,i) =>
        `<button type="button" data-pick="group" data-index="${i}"><span><strong>${e(label(g))}</strong>
          <small>${e(g.group_id)}</small></span><span>${originals(g).length} / ${g.photos.length} 张</span>
          <span>${e(states[g.state] || '状态待核对')}　›</span></button>`).join('') + '</div>'
        : '<p class="cp-blank">还没有照片。开组后，拍摄的照片会出现在这里。</p>',
      footer:button('close', this.panel.groupId ? '回到画面' : '去开组','primary')};
  }

  trayPage(g) {
    const current = this.current, n = g.photos.indexOf(current), count = originals(g).length;
    const heading = '本机选片　' + count + ' / ' + g.photos.length;
    const aside = label(g);
    if (!current) return {heading, aside, body:'<p class="cp-blank">本组暂无照片</p>',
      footer:button('list','切换组') + button('close','回到画面','primary')};
    const page = Math.floor(n / pageSize), first = page * pageSize;
    const strip = g.photos.slice(first, first + pageSize).map((f,index) => {
      const i = first + index;
      return `<div class="cp-film ${n === i ? 'cp-current' : ''} ${f.removed ? 'cp-removed' : ''}">
        <button type="button" data-pick="photo" data-index="${i}" aria-label="查看第 ${i+1} 张">
          ${photo(i, '照片 '+(i+1))}<span>${i+1}${f.removed ? ' 移除' : f.retake ? ' 重拍' : ''}</span></button>
        <button type="button" data-pick="tick" data-index="${i}" aria-label="选择第 ${i+1} 张"
          aria-pressed="${selected(f)}" ${f.removed || f.retake ? 'disabled' : ''}>${selected(f) ? '✓' : '○'}</button></div>`;
    }).join('');
    const pages = g.photos.length > pageSize ?
      `<div class="cp-pages">${button('previous','上一页','cp-quiet',!first)}
        <span>${page+1} / ${Math.ceil(g.photos.length/pageSize)}</span>
        ${button('next','下一页','cp-quiet',first+pageSize>=g.photos.length)}</div>` : '';
    const state = current.removed ? '已移除' : current.retake ? '待重拍' : selected(current) ? '已勾选' : '未勾选';
    const meta = [n+1, this.roles[current.role] || '历史照片',
      Number.isFinite(current.focus_score) ? '清晰度 '+Number(current.focus_score.toFixed(1)) : '',
      current.source !== 'camera' ? '模拟' : '', state].filter(Boolean).join(' · ');
    const open = this.panel.groupId === g.group_id && !g.closed;
    return {heading, aside,
      body:`<div class="cp-tray">
        <div class="cp-thumbs"><div class="cp-grid">${strip}</div>${pages}</div>
        <div class="cp-selected">
          <button type="button" class="cp-main" data-pick="zoom" aria-label="查看原片">${photo(n,'当前原件')}</button>
          <p>${e(meta)}</p>
          <div class="cp-tools">${button('zoom','放大对比')}${button('edit','编辑','',current.removed)}
          ${button('remove',current.removed ? '撤销移除' : '移除')}</div>
        </div></div>`,
      footer:button('list','切换组','cp-quiet') +
        button('flag',current.retake ? '取消重拍' : '标记重拍','',current.removed || (!current.retake && !open)) +
        (current.retake && open && this.roles[current.role] ? button('retake','准备重拍') : button('close','回到画面')) +
        button('review','核对选片 '+count+' / '+g.photos.length,'primary',!count)};
  }

  editPage(g) {
    const f = this.current;
    const options = (map, value) => Object.entries(map).map(([k,t]) =>
      `<option value="${e(k)}" ${k === value ? 'selected' : ''}>${e(t)}</option>`).join('');
    const roles = f.role === 'post_spray' ? {...this.roles, post_spray:'喷射后（历史）'} : this.roles;
    return {heading:'编辑照片', aside:label(g),
      body:`<div class="cp-editor">
        <label>全组分类<select name="cpCategory">${options(Object.fromEntries(this.categories.map(t=>[t,t])),g.category)}</select></label>
        <label>当前照片角色<select name="cpRole">${options(roles,f.role)}</select></label>
        <label>照片备注<textarea name="cpNotes" maxlength="1000" rows="3" autocomplete="off">${e(f.notes)}</textarea></label>
        </div>`,
      footer:button('back','返回选片')+button('save','保存修改','primary')};
  }

  comparePage(g) {
    const a = g.photos.indexOf(this.current);
    const b = g.photos.findIndex(f => f.file === this.other);
    const figure = (n, text) => `<figure><div>${photo(n, text+' '+(n+1))}</div>
      <figcaption>${text} ${n+1}${Number.isFinite(g.photos[n].light_percent) ?
        '　照明 ' + g.photos[n].light_percent + '%' : ''}</figcaption></figure>`;
    const replacing = this.stage === 'choose', live = this.stage === 'retake';
    const left = figure(a, this.stage ? '原片' : '照片');
    const right = live ? '<figure><div><img data-cp-live alt="暂无实时画面"></div><figcaption>当前画面</figcaption></figure>'
      : b < 0 ? '' : figure(b, replacing ? '重拍' : '对照');
    return {heading:live ? '确认取景' : replacing ? '重拍对照' : '清晰度对照', aside:'仅调整预览，原图不变',
      body:`<div class="cp-compare">${left}${right}</div>
        <div class="cp-preview">${button('magnify','放大 2×')}${button('rotate','旋转')}
        <label>预览亮度<input name="cpLight" type="range" min="40" max="180" step="1" value="100"></label></div>`,
      footer:live ? button('back','返回选片')+button('shoot','确认重拍','primary') : replacing ?
        button('original','用原片')+button('replacement','用重拍','primary') :
        button('swap',b < 0 ? '并排对比' : '换对照','',!g.photos.some(f=>f!==this.current && !f.removed))+
        (b >= 0 ? button('single','单张放大') : '')+button('back','返回选片','primary')};
  }

  transform() {
    this.root.querySelector('[data-pick="magnify"]').textContent = this.zoom === 1 ? '放大 2×' : '还原 1×';
    for (const img of this.root.querySelectorAll('.cp-compare img')) {
      const {clientWidth:w,clientHeight:h} = img.parentElement;
      const turned = this.rotation % 180 !== 0;
      const width = turned ? h : w, height = turned ? w : h;
      img.style.width = width+'px';
      img.style.height = height+'px';
      const ratio = img.naturalWidth / img.naturalHeight || 1;
      const fittedWidth = Math.min(width,height*ratio), fittedHeight = fittedWidth/ratio;
      const x = this.panX * Math.max(0,(this.zoom*(turned ? fittedHeight : fittedWidth)-w)/2);
      const y = this.panY * Math.max(0,(this.zoom*(turned ? fittedWidth : fittedHeight)-h)/2);
      img.style.transform = `translate(${x}px, ${y}px) rotate(${this.rotation}deg) scale(${this.zoom})`;
      img.style.filter = `brightness(${this.light}%)`;
    }
  }

  previews(g, frames) {
    return '<div class="cp-batch">' + frames.map(f => {
      const n = g.photos.indexOf(f);
      return `<figure>${photo(n,'入选照片 '+(n+1))}<figcaption>第 ${n+1} 张</figcaption></figure>`;
    }).join('') + '</div>';
  }

  reviewPage(g) {
    const frames = originals(g);
    this.plan = frames.map(f => f.file);
    this.reviewDigest = g.selection_sha256;
    const dirty = this.panel.groupId === g.group_id && this.panel.unsavedRegistration;
    const valid = this.panel.registrationValid;
    const reason = !this.enabled ? '未配置共享目录，请联系管理员。'
      : frames.some(f => f.source !== 'camera') ? '选中组含模拟图，不能发送到工作台。'
      : this.panel.data.state.mode !== 'real' ? '模拟模式禁止向标注工作台发送。'
      : dirty ? (valid ? '补充登记尚未保存，请先关组，再核对发送。' : '成像尺度须为正数，请返回补充登记。') : '';
    return {heading:'发送前核对', aside:'选中 '+frames.length+' / '+g.photos.length+' 张',
      body:`${batchId(g)}
        ${this.previews(g, frames)}
        <p>${e(g.category)}　未选和移除的照片留在本机。发送后本组将锁定。</p>
        ${reason ? `<p role="alert">${e(reason)}</p>` : ''}`,
      footer:button('back','返回选片') + (dirty ?
        (valid ? button('register','保存登记并关组','primary') : button('close','返回登记','primary')) :
        button('submit','发送选中 '+frames.length+' 张到标注工作台','primary',!!reason))};
  }

  statusPage(g) {
    const localTime = receiptTime(g.received_at), frames = originals(g);
    const received = g.state === 'received' && !!localTime && !!g.submission_id && frames.length > 0;
    const note = received ? '已进入标注工作台，尚未人工审核。' : g.state === 'queued' ?
      '选片已锁定，恢复连接后自动重试。' : g.state === 'published' ?
      '已发布整组文件，等待工作台核对入库。' : g.reason || '请核对提交和接收记录。';
    return {heading:(g.state === 'received' && !received) ? '接收记录不完整，需处理' :
        states[g.state] || '需处理', aside:frames.length+' / '+g.photos.length+' 张',
      body:`${batchId(g)}
        ${this.previews(g,frames)}<p>${e(note)}</p>
        ${received ? `<p>接收时间（本地）　<time datetime="${e(g.received_at)}" title="UTC · ${e(g.received_at)}">${localTime}</time></p>` : ''}
        <details class="cp-info"><summary>查看提交号</summary>${e(g.submission_id)}</details>`,
      footer:button('list','切换组') + (received ? button('close','完成','primary') :
        button('retry','重试本次提交','primary',!g.submission_id || this.panel.data.state.mode !== 'real'))};
  }

  async act(action, index) {
    const g = this.group, f = this.current;
    if (action === 'close') return this.close();
    if (this.pending) return;
    this.notice = '';
    if (action === 'list') {
      this.view = 'list';
      this.draw();
      return this.refresh();
    }
    if (action === 'group') return this.showGroup(this.groups[index]?.group_id);
    if (!g) return;
    if (action === 'retry' && !editable(g) && g.state !== 'received' && g.submission_id &&
        this.panel.data.state.mode === 'real') return this.write([['dataset.retry',{}]]);
    if (!editable(g) || !f) return;
    const edit = (fields, target = f) => ['dataset.edit',{file:target.file,...fields}];
    const n = g.photos.indexOf(f);
    const compare = (other, stage = '') => {
      this.other = other?.file;
      this.stage = stage;
      this.panX = this.panY = 0;
      this.light = 100;
      this.rotation = 0;
      this.zoom = 1;
      this.view = 'compare';
      this.draw();
    };
    switch (action) {
      case 'back': return this.showGroup(this.groupId,this.file);
      case 'previous': case 'next': case 'photo': {
        const target = action === 'photo' ? index : (Math.floor(n / pageSize) + (action === 'next' ? 1 : -1)) * pageSize;
        if (g.photos[target]) this.showGroup(this.groupId,g.photos[target].file);
        return;
      }
      case 'tick': {
        const v = g.photos[index];
        if (!v || v.removed || v.retake) return;
        return this.write([edit({selected:!selected(v)},v)]);
      }
      case 'remove':
        return this.write([edit(f.removed ? {removed:false, selected:false} : {removed:true})]);
      case 'flag':
        return this.write([edit(f.retake ? {retake:false, selected:true} : {retake:true})]);
      case 'edit': this.view = 'edit'; return this.draw();
      case 'save': {
        const value = name => this.root.querySelector('[name="'+name+'"]').value;
        return this.write([edit({category:value('cpCategory'),role:value('cpRole'),notes:value('cpNotes')})]);
      }
      case 'zoom': case 'single': return compare();
      case 'retake': return compare(null,'retake');
      case 'shoot': {
        if (!f.retake || this.panel.groupId !== g.group_id || !this.panel.canCapture || !this.roles[f.role]) return;
        const files = new Set(g.photos.map(v => v.file));
        return this.write([['dataset.capture',{role:f.role}]],updated => {
          const more = updated.photos.filter(v => !files.has(v.file));
          if (more.length === 1 && more[0].role === f.role && this.file === f.file) compare(more[0],'choose');
          else this.notice = '本组照片已变化，请核对新旧原片';
        });
      }
      case 'original': case 'replacement': {
        const other = g.photos.find(p => p.file === this.other);
        if (!other || this.stage !== 'choose' || !f.retake) return;
        const old = action === 'original';
        const commands = old ? [edit({selected:false},other), edit({retake:false,selected:true})] :
          [edit({retake:false,selected:false}),edit({selected:true},other)];
        return this.write(commands, updated => this.showGroup(updated.group_id,old ? f.file : other.file));
      }
      case 'swap': {
        const others = g.photos.filter(v => !v.removed && v !== f);
        const j = others.findIndex(v => v.file === this.other);
        return compare(others[(j+1) % others.length]);
      }
      case 'rotate': case 'magnify':
        this.panX = this.panY = 0;
        if (action === 'rotate') this.rotation = (this.rotation + 90) % 360;
        else this.zoom = this.zoom === 1 ? 2 : 1;
        return this.transform();
      case 'review': this.view = 'review'; return this.draw();
      case 'register':
        if (this.view !== 'review' || this.panel.groupId !== g.group_id || !this.panel.registrationValid) return;
        return this.write([['dataset.close',this.panel.registration()]], updated => {
          if (!updated.closed || !editable(updated)) return;
          this.view = 'review';
          this.draw();
        });
      case 'submit': {
        if (this.view !== 'review' || !this.enabled || !this.plan.length || this.panel.data.state.mode !== 'real' ||
            (this.panel.groupId === g.group_id && this.panel.unsavedRegistration) ||
            originals(g).some(p => p.source !== 'camera')) return;
        // The bridge recomputes the entire review digest under its group lock.
        // Keep the existing filename contract for older bridges with short lists.
        const args = this.reviewDigest ? {selection_sha256:this.reviewDigest,count:this.plan.length} : {files:this.plan};
        if (new TextEncoder().encode(JSON.stringify({...args,group_id:g.group_id})).length > 7900) {
          this.notice = '选片清单过长，请重新打开选片以更新清单，或减少勾选数量。';
          return this.update();
        }
        return this.write([['dataset.send',args]]);
      }
    }
  }
}
