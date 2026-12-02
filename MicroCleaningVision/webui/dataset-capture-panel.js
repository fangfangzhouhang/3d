import {View} from './components.js';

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

function field([name, label]) {
  const requiredAttribute = Object.hasOwn(required, name) ? ' required' : '';
  const attributes = name === 'scale_um_per_px' ? ' type="number" inputmode="decimal" step="any" min="0"'
    : ` maxlength="${name === 'part_id' ? 48 : 128}"`;
  const control = name === 'notes' ? `<textarea name="${name}" rows="2" maxlength="1000"></textarea>`
    : `<input name="${name}"${attributes}${requiredAttribute}>`;
  return `<label>${label}${control}</label>`;
}

class DatasetCapturePanel extends View {
  bindForm() {
    this.innerHTML = `<section class="live-dataset card" aria-label="数据采集">
      <p data-dataset-group role="status" aria-label="当前样本组"></p>
      <form autocomplete="off" novalidate>
        <fieldset class="dataset-form" data-dataset-controls disabled>
          <div class="dataset-fields" data-dataset-required>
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
          <p data-dataset-source class="muted" hidden></p>
          <p data-dataset-focus role="status" hidden></p>
          <p data-dataset-archive class="muted" role="status" hidden></p>
          <details data-dataset-metadata>
            <summary>补充登记</summary>
            <div class="dataset-fields">${Object.entries(optional).map(field).join('')}</div>
          </details>
          <button type="submit" class="btn primary" data-dataset-open>开组</button>
          <button type="button" class="btn" data-dataset-close hidden>关组</button>
        </fieldset>
      </form>
    </section>`;
    this.form = this.querySelector('form');
    this.controls = this.form.querySelector('[data-dataset-controls]');
    this.roleSelect = this.form.elements.namedItem('role');
    this.capture = this.form.querySelector('[data-dataset-capture]');
    this.scale = this.form.elements.namedItem('scale_um_per_px');
    this.scale.addEventListener('input', () => this.scale.setCustomValidity(''));
    this.form.addEventListener('submit', event => {
      event.preventDefault();
      if (!this.groupId && event.submitter?.matches('[data-dataset-open]')) {
        void this.request('dataset.open', this.registration(Object.keys(required)));
      }
    });
    this.roleSelect.addEventListener('change', () => this.render());
    this.capture.addEventListener('click', () => {
      void this.request('dataset.capture', {group_id: this.groupId, role: this.roleSelect.value});
    });
    this.form.querySelector('[data-dataset-close]').addEventListener('click', () => {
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
    const {state, online, preview} = this.data;
    const {group, last_photo: lastPhoto, focus_threshold: threshold,
      archive_enabled: archiveEnabled, archive_ready: archiveReady, archive_pending: archivePending} = state?.dataset || {};
    const groupId = group?.group_id ?? null;
    if (this.groupId !== groupId) {
      this.groupId = groupId;
      this.form.reset();
      this.scale.setCustomValidity('');
      this.form.querySelector('[data-dataset-metadata]').open = false;
      for (const name of [...Object.keys(required), ...Object.keys(optional)]) {
        this.form.elements.namedItem(name).value = group?.[name] ?? '';
      }
    }

    this.controls.disabled = !online || this.pending;
    this.controls.setAttribute('aria-busy', String(Boolean(this.pending)));
    this.form.querySelector('[data-dataset-required]').hidden = Boolean(groupId);
    this.form.querySelector('[data-dataset-open]').hidden = Boolean(groupId);
    this.form.querySelector('[data-dataset-active]').hidden = !groupId;
    this.form.querySelector('[data-dataset-close]').hidden = !groupId;
    const summary = this.form.querySelector('[data-dataset-metadata] summary');
    const summaryLabel = groupId ? '补充登记（关组时保存）' : '补充登记（选填）';
    if (summary.textContent !== summaryLabel) summary.textContent = summaryLabel;

    this.capture.disabled = !preview || !this.roleSelect.value;
    this.capture.title = !preview ? '暂无实时帧' : !this.roleSelect.value ? '请选择照片角色' : '';
    const groupStatus = this.querySelector('[data-dataset-group]');
    const groupLabel = groupId || '新建样本组';
    if (groupStatus.textContent !== groupLabel) groupStatus.textContent = groupLabel;
    const source = this.querySelector('[data-dataset-source]');
    const frameLabel = !preview ? '暂无实时帧' : preview.source === 'camera' ? '' : '模拟帧仅供联调';
    if (source.textContent !== frameLabel) source.textContent = frameLabel;
    source.hidden = !groupId || !frameLabel;

    const archive = this.querySelector('[data-dataset-archive]');
    const queueLabel = archivePending > 0 ? `待归档 ${archivePending} 组` :
      !archiveReady ? '归档待核对' : lastPhoto && !groupId ? '归档队列已清空' : '';
    const archiveLabel = archiveEnabled ? [groupId ? '本组关组后归档' : '', queueLabel].filter(Boolean).join(' · ')
      : groupId || lastPhoto ? '归档未配置，照片存本机' : '';
    if (archive.textContent !== archiveLabel) archive.textContent = archiveLabel;
    archive.hidden = !archiveLabel;

    const focus = this.querySelector('[data-dataset-focus]');
    focus.hidden = !lastPhoto;
    if (lastPhoto) {
      const quality = lastPhoto.qualified ? '合格' : '偏糊，照片已保存，可重拍';
      const text = `${roles[lastPhoto.role]} · 清晰度 ${lastPhoto.focus_score} · ${quality}`;
      focus.dataset.quality = lastPhoto.qualified ? 'qualified' : 'blurry';
      focus.title = `暂定阈值 ${threshold} · ${lastPhoto.file}`;
      if (focus.textContent !== text) focus.textContent = text;
    }
  }
}

customElements.define('mcv-dataset-capture-panel', DatasetCapturePanel);
