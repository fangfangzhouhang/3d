import {escape, View} from './components.js';

const required = {
  part_id: '零件编号',
  design_id: '设计编号',
  batch_id: '样本批次',
  resin_batch: '树脂批次',
};
const optional = {
  operator: '操作员',
  calibration_id: '标定编号',
  scale_um_per_px: '成像尺度（μm/px）',
  device: '设备',
  notes: '备注',
};
const roles = {
  pre_develop: '显影前',
  golden_clean: '干净参考',
  post_spray: '喷射后',
  recheck: '复检',
};
const scanLabels = {
  running: '正在对焦扫描',
  complete: '对焦扫描完成',
  exposure_failed: '曝光未进合格带',
  failed: '对焦扫描失败',
  cancelled: '对焦扫描已停止',
  interrupted: '对焦扫描已中断',
};
const exposureLabels = {
  running: '正在自动调光',
  qualified: '自动调光合格',
  exposure_failed: '自动调光失败 · 曝光未进合格带',
};
const autofocusLabels = {
  running: '自动对焦运行中',
  complete: '自动对焦批次结束',
  cancelled: '自动对焦已停止',
  failed: '自动对焦中断',
};
const autofocusViewLabels = {
  focused: '已拍正式图',
  exposure_failed: '曝光失败，已跳过',
  low_confidence: '对焦置信不足，已跳过',
  cancelled: '已停止',
  failed: '执行失败',
  not_run: '未执行',
};
const recognitionLabels = {
  not_connected: '识别模型未连接',
  connected: '已调用识别模型',
  error: '识别调用失败',
};

function field([name, label]) {
  const requiredAttribute = Object.hasOwn(required, name) ? ' required' : '';
  const attributes = name === 'scale_um_per_px' ? ' type="number" inputmode="decimal" step="any" min="0"'
    : ` maxlength="${name === 'part_id' ? 48 : 128}"`;
  const control = name === 'notes' ? `<textarea name="${name}" rows="2" maxlength="1000"></textarea>`
    : `<input name="${name}"${attributes}${requiredAttribute}>`;
  return `<label>${label}${control}</label>`;
}

function scanBlock(state, preview, scan) {
  if (scan?.status === 'running') return '扫描进行中';
  if (scan?.status === 'complete') return '本组扫描已完成';
  if (scan) return '请先结束未完成组';
  if (!state.position?.known || !Number.isInteger(state.position.z_steps) || state.stopped) {
    return '请到手动控制人工归零，并移动至扫描中心';
  }
  if (state.busy || state.confirmation) return '请等待当前操作结束';
  if (state.arm_mode !== 'session' || !state.armed) return '请到手动控制启用持续武装';
  if (!preview || (state.mode === 'real' && preview.source !== 'camera')) return '请等待有效实时相机画面';
  return '';
}

function autofocusCoordinates(text) {
  let value;
  try {
    value = JSON.parse(text);
  } catch {
    throw new Error('请输入有效的 JSON 视野列表或网格');
  }
  if (Array.isArray(value)) {
    if (!value.length || value.some(entry => !entry || typeof entry.id !== 'string' || !entry.id.trim()
        || !Number.isSafeInteger(entry.x_pulses) || !Number.isSafeInteger(entry.y_pulses))) {
      throw new Error('每个视野需要 id 和整数脉冲坐标 x_pulses、y_pulses');
    }
    return {targets: value};
  }
  if (!value || ![value.x_pulses, value.y_pulses].every(axis =>
    Array.isArray(axis) && axis.length && axis.every(Number.isSafeInteger))) {
    throw new Error('网格需要两个非空整数数组 x_pulses、y_pulses');
  }
  return {grid: value};
}

function autofocusItems(views) {
  return (views || []).map(view => {
    const status = autofocusViewLabels[view.status] || view.status;
    const details = [
      view.exposure_status === 'qualified' ? '曝光合格' : '',
      Number.isFinite(view.z_focus_um) ? `焦点 Z ${view.z_focus_um} μm` : '',
      Number.isFinite(view.peak_score) ? `峰分 ${view.peak_score.toFixed(2)}` : '',
      Number.isFinite(view.confidence) ? `置信 ${view.confidence.toFixed(3)}` : '',
      recognitionLabels[view.recognition], view.reason, view.photo,
    ].filter(Boolean).join(' · ');
    return `<li><strong>${escape(view.id)} · ${escape(status)}</strong>${details ? `<small>${escape(details)}</small>` : ''}</li>`;
  }).join('');
}

class DatasetCapturePanel extends View {
  bindForm() {
    this.innerHTML = `<section class="live-dataset card" aria-label="数据采集">
      <p data-dataset-group role="status" aria-label="当前样本组"></p>
      <form autocomplete="off" novalidate>
        <fieldset class="dataset-form" data-dataset-controls disabled>
          <div class="dataset-fields" data-dataset-required>
            <label class="dataset-group-type">样本组类型
              <select name="group_type">
                <option value="process" selected>工艺采集组</option>
                <option value="focus_stack">对焦扫描组</option>
              </select>
            </label>
            ${Object.entries(required).map(field).join('')}
          </div>
          <div class="dataset-capture-row" data-dataset-active hidden>
            <label>照片角色
              <select name="role">
                <option value="" disabled selected>请选择</option>
                ${Object.entries(roles).map(([role, label]) => `<option value="${role}">${label}</option>`).join('')}
              </select>
            </label>
            <button type="button" class="btn primary" data-dataset-capture>拍数据图</button>
          </div>
          <details data-dataset-autofocus hidden>
            <summary>自动对焦</summary>
            <div class="dataset-autofocus-inputs">
              <label>目标 XY（绝对账本脉冲）
                <textarea name="autofocus_coordinates" rows="3" spellcheck="false"
                  aria-describedby="dataset-autofocus-format dataset-autofocus-error" placeholder='[{"id":"V1","x_pulses":0,"y_pulses":0}]'></textarea>
              </label>
              <small id="dataset-autofocus-format">可填 JSON 视野列表，或填网格 <code>{"x_pulses":[0,10],"y_pulses":[0,10]}</code>。网格逐行蛇形走位。</small>
              <p class="muted" data-dataset-autofocus-ready></p>
              <p id="dataset-autofocus-error" data-dataset-autofocus-error role="alert" hidden></p>
              <button type="button" class="btn primary" data-dataset-autofocus-start>开始自动对焦</button>
            </div>
          </details>
          <p data-dataset-autofocus-status role="status" hidden></p>
          <ul class="dataset-autofocus-results" data-dataset-autofocus-views aria-label="逐视野结果" hidden></ul>
          <div class="dataset-focus-stack" data-dataset-focus-stack role="group" aria-labelledby="dataset-focus-stack-title" hidden>
            <h2 id="dataset-focus-stack-title">对焦扫描组</h2>
            <p class="muted" data-dataset-scan-ready></p>
            <button type="button" class="btn primary" data-dataset-scan aria-label="开始对焦扫描"
              aria-describedby="dataset-scan-state">开始扫描</button>
          </div>
          <p data-dataset-source class="muted" hidden></p>
          <p data-dataset-exposure class="muted" role="status" hidden></p>
          <p id="dataset-scan-state" data-dataset-scan-status role="status" hidden></p>
          <p data-dataset-scan-settings class="muted" hidden></p>
          <p data-dataset-focus role="status" hidden></p>
          <p data-dataset-archive class="muted" role="status" hidden></p>
          <details data-dataset-metadata>
            <summary>补充登记</summary>
            <div class="dataset-fields">${Object.entries(optional).map(field).join('')}</div>
          </details>
          <button type="submit" class="btn primary" data-dataset-open>开组</button>
          <button type="button" class="btn" data-dataset-close hidden>关组</button>
          <small data-dataset-close-note hidden>未完成的扫描仅留本机。</small>
        </fieldset>
      </form>
    </section>`;
    this.form = this.querySelector('form');
    this.controls = this.form.querySelector('[data-dataset-controls]');
    this.roleSelect = this.form.elements.namedItem('role');
    this.capture = this.form.querySelector('[data-dataset-capture]');
    this.scanButton = this.form.querySelector('[data-dataset-scan]');
    this.closeButton = this.form.querySelector('[data-dataset-close]');
    this.autofocusFold = this.form.querySelector('[data-dataset-autofocus]');
    this.autofocusButton = this.form.querySelector('[data-dataset-autofocus-start]');
    this.autofocusInput = this.form.elements.namedItem('autofocus_coordinates');
    this.autofocusError = this.form.querySelector('[data-dataset-autofocus-error]');
    this.scale = this.form.elements.namedItem('scale_um_per_px');
    this.scale.addEventListener('input', () => this.scale.setCustomValidity(''));
    this.form.addEventListener('submit', event => {
      event.preventDefault();
      if (!this.groupId && event.submitter?.matches('[data-dataset-open]')) {
        void this.request('dataset.open', {
          ...this.registration(Object.keys(required)),
          group_type: this.form.elements.namedItem('group_type').value,
        });
      }
    });
    this.roleSelect.addEventListener('change', () => this.render());
    this.capture.addEventListener('click', () => {
      void this.request('dataset.capture', {group_id: this.groupId, role: this.roleSelect.value});
    });
    this.autofocusInput.addEventListener('input', () => { this.autofocusError.hidden = true; });
    this.autofocusButton.addEventListener('click', () => {
      let coordinates;
      try {
        coordinates = autofocusCoordinates(this.autofocusInput.value);
      } catch (error) {
        this.autofocusError.textContent = error.message;
        this.autofocusError.hidden = false;
        this.autofocusInput.focus();
        return;
      }
      void this.request('dataset.autofocus', {group_id: this.groupId, role: this.roleSelect.value, ...coordinates});
    });
    this.scanButton.addEventListener('click', () => {
      void this.request('dataset.scan', {group_id: this.groupId});
    });
    this.closeButton.addEventListener('click', () => {
      void this.request('dataset.close', {group_id: this.groupId, ...this.registration()});
    });
  }

  registration(requiredNames = []) {
    return Object.fromEntries([...requiredNames, ...Object.keys(optional)].map(name => {
      const value = this.form.elements.namedItem(name).value.trim();
      return [name, name === 'scale_um_per_px' ? (value === '' ? null : Number(value)) : value];
    }));
  }

  async request(intent, args) {
    if (!this.data.online || this.pending || !this.data.send) return;
    if (intent === 'dataset.open' || intent === 'dataset.close') {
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
    const {state, online, preview} = this.data;
    const {group, last_photo: lastPhoto, focus_threshold: threshold,
      archive_enabled: archiveEnabled, archive_ready: archiveReady, archive_pending: archivePending,
      scan, exposure, autofocus} = state?.dataset || {};
    const groupId = group?.group_id ?? null;
    const focusStack = group?.group_type === 'focus_stack';
    const scanning = scan?.status === 'running';
    const focusing = autofocus?.status === 'running';
    const autoLighting = exposure?.status === 'running';
    const incomplete = focusStack && scan?.status !== 'complete';
    if (this.groupId !== groupId) {
      this.groupId = groupId;
      this.form.reset();
      this.scale.setCustomValidity('');
      this.form.querySelector('[data-dataset-metadata]').open = false;
      this.autofocusFold.open = false;
      this.autofocusError.hidden = true;
      for (const name of [...Object.keys(required), ...Object.keys(optional)]) {
        this.form.elements.namedItem(name).value = group?.[name] ?? '';
      }
    }

    this.controls.disabled = !online || this.pending;
    this.controls.setAttribute('aria-busy', String(Boolean(this.pending)));
    this.form.querySelector('[data-dataset-required]').hidden = Boolean(groupId);
    this.form.querySelector('[data-dataset-open]').hidden = Boolean(groupId);
    this.form.querySelector('[data-dataset-active]').hidden = !groupId || focusStack;
    this.closeButton.hidden = !groupId;
    this.closeButton.disabled = scanning || focusing || autoLighting;
    const closeLabel = incomplete ? '结束未完成组' : '关组';
    if (this.closeButton.textContent !== closeLabel) this.closeButton.textContent = closeLabel;
    this.form.querySelector('[data-dataset-close-note]').hidden = !incomplete || scanning;
    const summary = this.form.querySelector('[data-dataset-metadata] summary');
    const summaryLabel = groupId ? '补充登记（关组时保存）' : '补充登记（选填）';
    if (summary.textContent !== summaryLabel) summary.textContent = summaryLabel;

    this.roleSelect.disabled = focusing;
    this.capture.disabled = !preview || !this.roleSelect.value || focusing || autoLighting;
    this.capture.title = !preview ? '暂无实时帧' : !this.roleSelect.value ? '请选择照片角色' : '';
    this.renderScan(state, preview, focusStack, scan, exposure);
    this.renderAutofocus(state, preview, Boolean(groupId) && !focusStack, autofocus, autoLighting);
    const groupStatus = this.querySelector('[data-dataset-group]');
    const groupLabel = groupId || '新建样本组';
    if (groupStatus.textContent !== groupLabel) groupStatus.textContent = groupLabel;
    const source = this.querySelector('[data-dataset-source]');
    const frameLabel = !preview ? '暂无实时帧' : preview.source === 'camera' ? '' : '模拟帧仅供联调';
    if (source.textContent !== frameLabel) source.textContent = frameLabel;
    source.hidden = !groupId || !frameLabel;

    const archive = this.querySelector('[data-dataset-archive]');
    const closedForArchive = lastPhoto && !groupId && (!scan || scan.status === 'complete');
    const queueLabel = archivePending > 0 ? `待归档 ${archivePending} 组` :
      !archiveReady ? '归档待核对' : closedForArchive ? '归档队列已清空' : '';
    const archiveLabel = archiveEnabled ? [groupId && !incomplete ? '本组关组后归档' : '', queueLabel].filter(Boolean).join(' · ')
      : groupId || lastPhoto ? '归档未配置，照片存本机' : '';
    if (archive.textContent !== archiveLabel) archive.textContent = archiveLabel;
    archive.hidden = !archiveLabel;

    const focus = this.querySelector('[data-dataset-focus]');
    focus.hidden = !lastPhoto;
    if (lastPhoto) {
      const scanPhoto = lastPhoto.role === 'focus_frame';
      const quality = lastPhoto.qualified ? '合格' : scanPhoto ? '偏糊，扫描帧已保存' : '偏糊，照片已保存，可重拍';
      const text = `${scanPhoto ? '对焦帧' : roles[lastPhoto.role]} · 清晰度 ${lastPhoto.focus_score} · ${quality}`;
      focus.dataset.quality = lastPhoto.qualified ? 'qualified' : 'blurry';
      focus.title = `暂定阈值 ${threshold} · ${lastPhoto.file}`;
      if (focus.textContent !== text) focus.textContent = text;
    }
  }

  renderAutofocus(state, preview, processGroup, batch, autoLighting) {
    this.autofocusFold.hidden = !processGroup;
    if (processGroup) {
      const focusing = batch?.status === 'running';
      const position = state.position;
      const validXY = Number.isInteger(position?.x_steps) && Number.isInteger(position?.y_steps);
      const reason = focusing || autoLighting ? '请等待当前采集结束'
        : !this.roleSelect.value ? '请先选择正式照片角色'
          : !validXY ? '请到手动控制人工归零，并粗定位至对焦范围'
            : scanBlock(state, preview, null);
      this.autofocusButton.disabled = Boolean(reason);
      this.autofocusInput.disabled = focusing;
      const ready = this.autofocusFold.querySelector('[data-dataset-autofocus-ready]');
      const text = reason || `当前 XY ${position.x_steps} / ${position.y_steps} 脉冲。运动逐次确认。`;
      if (ready.textContent !== text) ready.textContent = text;
      if (focusing && this.visibleBatchId !== batch.batch_id) this.autofocusFold.open = false;
      this.visibleBatchId = batch?.batch_id;
    }

    const status = this.querySelector('[data-dataset-autofocus-status]');
    const label = autofocusLabels[batch?.status];
    const text = label ? `${label} · 已处理 ${batch.processed}/${batch.total} · 成功 ${batch.completed}` : '';
    if (status.textContent !== text) status.textContent = text;
    status.hidden = !text;
    status.dataset.status = batch?.status ?? '';

    const results = this.querySelector('[data-dataset-autofocus-views]');
    const html = autofocusItems(batch?.views);
    if (this.autofocusResults !== html) {
      results.innerHTML = html;
      this.autofocusResults = html;
    }
    results.hidden = !html;
  }

  renderScan(state, preview, focusStack, scan, exposure) {
    this.querySelector('[data-dataset-focus-stack]').hidden = !focusStack;
    if (focusStack) {
      const blocked = scanBlock(state, preview, scan);
      this.scanButton.disabled = Boolean(blocked);
      this.scanButton.hidden = Boolean(scan) && scan.status !== 'running';
      const ready = this.querySelector('[data-dataset-scan-ready]');
      const text = blocked || '固定 XY，沿 Z 逐点拍摄';
      if (ready.textContent !== text) ready.textContent = text;
      ready.hidden = Boolean(scan);
    }

    const scanStatus = this.querySelector('[data-dataset-scan-status]');
    const status = scanLabels[scan?.status];
    const count = scan?.total > 0 ? `${scan.captured}/${scan.total} 张` : '';
    const failure = scan && !['running', 'complete'].includes(scan.status) ? scan.message : '';
    const text = status ? [status, count, failure].filter(Boolean).join(' · ') : '';
    if (scanStatus.textContent !== text) scanStatus.textContent = text;
    scanStatus.hidden = !text;
    scanStatus.dataset.status = scan?.status ?? '';

    const settings = this.querySelector('[data-dataset-scan-settings]');
    const locked = scan?.settings;
    const settingsLabel = scan?.status === 'running' ? '参数已锁定' : '本组拍摄参数';
    const settingsText = locked ? `${settingsLabel} · 灯光 ${locked.light_percent}% · 曝光 ${locked.exposure_us} μs · 增益 ${locked.gain}` : '';
    if (settings.textContent !== settingsText) settings.textContent = settingsText;
    settings.hidden = !settingsText;

    const exposureStatus = this.querySelector('[data-dataset-exposure]');
    const label = exposureLabels[exposure?.status];
    const frames = exposure?.frames?.length;
    const exposureText = label && frames ? `${label} · 测光 ${frames} 帧` : label || '';
    if (exposureStatus.textContent !== exposureText) exposureStatus.textContent = exposureText;
    exposureStatus.hidden = !exposureText;
    exposureStatus.dataset.status = exposure?.status ?? '';
  }
}

customElements.define('mcv-dataset-capture-panel', DatasetCapturePanel);
