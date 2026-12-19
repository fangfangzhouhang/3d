import {View} from './components.js';
import {CapturePicker} from './capture-picker.js';

const required = {
  design_id: '设计编号',
  batch_id: '样本批次',
  resin_batch: '树脂批次',
};
const identifiers = {
  part_id: '零件编号（选填）',
  device: '设备编号（选填）',
  setup_id: '设置编号（选填）',
};
const optional = {
  operator: '操作员',
  calibration_id: '标定编号',
  scale_um_per_px: '成像尺度（μm/px）',
  notes: '备注',
};
const categories = ['已固化的标准件', '未固化'];
const roles = {
  pre_develop: '显影前',
  golden_clean: '干净参考',
  recheck: '复检',
};

function field([name, label]) {
  const requiredAttribute = Object.hasOwn(required, name) ? ' required' : '';
  let attributes = ' maxlength="128"';
  if (name === 'scale_um_per_px') {
    attributes = ' type="number" inputmode="decimal" step="any" min="0"';
  } else if (Object.hasOwn(identifiers, name)) {
    attributes = ' maxlength="48" pattern="[A-Za-z0-9_\\-][A-Za-z0-9_.\\-]{0,47}"'
      + ' title="最多 48 个字母、数字、下划线、连字符或点，首位不能是点"';
  }
  const control = name === 'notes' ? '<textarea name="notes" rows="2" maxlength="1000"></textarea>'
    : '<input name="' + name + '"' + attributes + requiredAttribute + '>';
  return '<label>' + label + control + '</label>';
}

class DatasetCapturePanel extends View {
  bindForm() {
    this.innerHTML = [
      '<section class="live-dataset card" aria-label="数据采集">',
      '<div class="cp-entry"><h2>新建采集组</h2><button type="button" class="btn" data-open-picker aria-haspopup="dialog"><svg viewBox="0 0 24 24" width="19" height="19" fill="none" stroke="currentColor" stroke-width="1.65" aria-hidden="true"><rect x="3" y="5" width="18" height="14" rx="3"/><circle cx="9" cy="10" r="1.5"/><path d="m4 17 4-4 3 3 5-6 5 6"/></svg><span>本机选片</span></button></div><p data-dataset-group role="status" aria-label="当前样本组"></p>',
      '<form autocomplete="off" novalidate><fieldset class="dataset-form" data-dataset-controls disabled>',
      '<div class="dataset-fields" data-dataset-required>',
      '<label>样本分类<select name="category" required><option value="" disabled selected>请选择分类</option>',
      ...categories.map(category => '<option value="' + category + '">' + category + '</option>'),
      '</select></label>',
      ...Object.entries(required).map(field),
      '</div><div class="dataset-capture-row" data-dataset-active hidden>',
      '<label>照片角色<select name="role"><option value="" disabled selected>请选择角色</option>',
      ...Object.entries(roles).map(([role, label]) => '<option value="' + role + '">' + label + '</option>'),
      '</select></label><button type="button" class="btn primary" data-dataset-capture>拍数据图</button></div>',
      '<p data-dataset-source class="muted" hidden></p><p data-dataset-focus role="status" hidden></p>',
      '<p data-dataset-archive class="muted" role="status" hidden></p>',
      '<details data-dataset-metadata><summary>补充登记</summary><div class="dataset-fields">',
      '<div class="dataset-fields cp-identifiers" data-identifiers>',
      ...Object.entries(identifiers).map(field),
      '</div>', ...Object.entries(optional).map(field),
      '</div></details><button type="submit" class="btn primary" data-dataset-open>确认开组</button>',
      '<button type="button" class="btn" data-dataset-close hidden>保存并关组</button>',
      '</fieldset></form></section>',
    ].join('');
    this.picker = new CapturePicker(this, roles, categories);
    this.browse = this.querySelector('[data-open-picker]');
    this.browse.addEventListener('click', () => this.picker.open(this.groupId));
    this.form = this.querySelector('form');
    this.controls = this.form.querySelector('[data-dataset-controls]');
    this.roleSelect = this.form.elements.namedItem('role');
    this.capture = this.form.querySelector('[data-dataset-capture]');
    this.scale = this.form.elements.namedItem('scale_um_per_px');
    this.scale.addEventListener('input', () => this.scale.setCustomValidity(''));
    this.form.addEventListener('submit', event => {
      event.preventDefault();
      if (this.groupId) return;
      void this.request('dataset.open', this.registration(['category', ...Object.keys(required), ...Object.keys(identifiers)]));
    });
    this.roleSelect.addEventListener('change', () => this.render());
    this.capture.addEventListener('click', () => {
      void this.request('dataset.capture', {group_id: this.groupId, role: this.roleSelect.value});
    });
    this.form.querySelector('[data-dataset-close]').addEventListener('click', () => {
      void this.request('dataset.close', {group_id: this.groupId, ...this.registration()});
    });
  }

  registration(openOnly = []) {
    return Object.fromEntries([...openOnly, ...Object.keys(optional)].map(name => {
      const value = this.form.elements.namedItem(name).value.trim();
      return [name, name === 'scale_um_per_px' ? (value === '' ? null : Number(value)) : value];
    }));
  }

  // The operator may have filled optional registration after opening the group.
  // Never let automatic close-on-send silently lose these edits.
  get unsavedRegistration() {
    const group = this.data.state?.dataset?.group;
    return !!group && (this.scale.validity.badInput || Object.entries(this.registration()).some(
      ([key,value]) => (value ?? '') !== (group[key] ?? '')));
  }

  get registrationValid() {
    return this.scale.validity.valid && this.scale.valueAsNumber !== 0;
  }

  disconnectedCallback() {
    this.picker?.close();
  }

  static get observedAttributes() { return ['hidden']; }

  attributeChangedCallback(name, previous, value) {
    if (name === 'hidden' && value !== null) this.picker?.close();
  }

  get blocked() {
    const {online, state, send} = this.data;
    return !online || !send || !state || !!(state.busy || state.confirmation || state.stopped ||
      state.adjustment?.active || state.pump || ['stopped','scanning','cleaning','rechecking'].includes(state.phase));
  }

  get canCapture() {
    const {preview, state} = this.data;
    if (this.blocked || !this.groupId || !state.camera || !preview?.src || state.panorama ||
        !['live','idle'].includes(state.phase) || preview.src !== state.frame) return false;
    if (state.mode === 'mock') return preview.source === 'mock';
    return state.mode === 'real' && state.capture_frame_stale !== true && state.evidence === 'camera' && preview.source === 'camera' &&
      typeof state.frame === 'string' && state.frame.startsWith('data:image/png;base64,iVBORw0KGgo');
  }

  async request(intent, args) {
    if (this.blocked || this.pending || this.picker.root) return;
    if (intent === 'dataset.capture' && (!this.canCapture || !args.role)) return;
    if (intent !== 'dataset.capture') {
      this.scale.setCustomValidity(this.scale.valueAsNumber === 0 ? '成像尺度必须大于零' : '');
      if (!this.scale.validity.valid) this.form.querySelector('[data-dataset-metadata]').open = true;
      const valid = intent === 'dataset.open' ? this.form.reportValidity() : this.scale.reportValidity();
      if (!valid) return;
    }
    this.pending = true;
    this.render();
    try {
      await this.data.send(intent, args);
    } finally {
      this.pending = false;
      this.render();
    }
  }

  render() {
    if (!this.form) this.bindForm();
    const {state, preview} = this.data;
    const {group, last_photo: lastPhoto, focus_threshold: threshold,
      archive_enabled: archiveEnabled} = state?.dataset || {};
    const groupId = group?.group_id ?? null;
    if (this.groupId !== groupId || this.session !== state?.session) {
      this.session = state?.session;
      this.groupId = groupId;
      this.form.reset();
      this.scale.setCustomValidity('');
      this.form.querySelector('[data-dataset-metadata]').open = false;
      for (const name of ['category', ...Object.keys(required), ...Object.keys(identifiers), ...Object.keys(optional)]) {
        this.form.elements.namedItem(name).value = group?.[name] ?? '';
      }
    }

    this.picker.update();
    this.browse.disabled = this.blocked || !state?.csrf_token || !!this.pending;
    this.controls.disabled = this.blocked || !!this.pending;
    this.form.querySelector('[data-identifiers]').hidden = Boolean(groupId);
    this.controls.setAttribute('aria-busy', String(Boolean(this.pending)));
    this.form.querySelector('[data-dataset-required]').hidden = Boolean(groupId);
    this.form.querySelector('[data-dataset-open]').hidden = Boolean(groupId);
    this.form.querySelector('[data-dataset-active]').hidden = !groupId;
    this.form.querySelector('[data-dataset-close]').hidden = !groupId;
    const summary = this.form.querySelector('[data-dataset-metadata] summary');
    const summaryLabel = groupId ? '补充登记（关组时保存）' : '补充登记（选填）';
    if (summary.textContent !== summaryLabel) summary.textContent = summaryLabel;

    const groupStatus = this.querySelector('[data-dataset-group]');
    const heading = this.querySelector('h2');
    const headingLabel = groupId ? '正在采集' : '新建采集组';
    if (heading.textContent !== headingLabel) heading.textContent = headingLabel;
    groupStatus.hidden = !groupId;
    groupStatus.title = groupId || '';
    const category = this.picker.groups?.find(g => g.group_id === groupId)?.category ?? group?.category;
    const groupLabel = groupId ? [group.design_id, group.batch_id, category].filter(Boolean).join(' · ') : '';
    if (groupStatus.textContent !== groupLabel) groupStatus.textContent = groupLabel;
    const source = this.querySelector('[data-dataset-source]');
    const fallback = preview?.source === 'fallback';
    const frameLabel = !preview ? '暂无实时帧' : fallback ? '替代画面不能采集，请重连相机' : preview.source === 'camera' ? '' : 'MOCK · 模拟帧';
    if (source.textContent !== frameLabel) source.textContent = frameLabel;
    source.hidden = !groupId || !frameLabel;
    this.capture.disabled = !this.canCapture || !this.roleSelect.value;
    this.capture.title = !preview || fallback ? frameLabel : !this.roleSelect.value ? '请选择照片角色' : '';

    const archive = this.querySelector('[data-dataset-archive]');
    const archiveLabel = groupId
      ? archiveEnabled ? '仅存本机，选片确认后发送' : '仅存本机 · 未配置共享目录'
      : '';
    if (archive.textContent !== archiveLabel) archive.textContent = archiveLabel;
    archive.hidden = !archiveLabel;

    const focus = this.querySelector('[data-dataset-focus]');
    focus.hidden = !groupId || !lastPhoto;
    if (lastPhoto) {
      const quality = lastPhoto.qualified ? '已保存' : '偏糊，可重拍';
      const text = (roles[lastPhoto.role] ?? lastPhoto.role) + ' · 清晰度 ' + lastPhoto.focus_score + ' · ' + quality;
      focus.dataset.quality = lastPhoto.qualified ? 'qualified' : 'blurry';
      focus.title = '暂定阈值 ' + threshold + ' · ' + lastPhoto.file;
      if (focus.textContent !== text) focus.textContent = text;
    }
  }
}

customElements.define('mcv-dataset-capture-panel', DatasetCapturePanel);
