import { button, escape as e } from './components.js';

const previewPhases = new Set(['idle', 'live', 'stopped']);
const sourceLabels = {
  camera: '相机实时画面',
  fallback: 'MOCK · 模拟替代画面',
  mock: '模拟显微画面',
  panorama: '模拟扫描全图',
  real_scan: 'REAL · 实机拼接全图',
  mock_scan: 'MOCK · 模拟拼接全图',
  real_still: 'REAL · 保留相机帧',
  still: '预览暂停 · 保留画面',
};

export function cameraPreview(state) {
  if (state?.phase === 'scanning') {
    const live = state.scan_preview;
    if (!state.camera || !live?.src || live.source !== (state.mode === 'real' ? 'camera' : 'mock')) return null;
    return {...live, label:sourceLabels[live.source]};
  }
  if (!state?.camera || !state.frame || state.panorama || !previewPhases.has(state.phase)
      || (state.mode === 'real' && state.capture_frame_stale)) return null;
  const source = state.evidence === 'camera' ? 'camera' : state.mode === 'real' ? 'fallback' : 'mock';
  return { src: state.frame, source, label: sourceLabels[source] };
}

export function cameraStatus(state, online) {
  if (!online || !state) return '相机 · 未连接';
  if (!state.camera) return '相机 · 未开启';
  if (state.phase === 'scanning') return cameraPreview(state)
    ? (state.mode==='real'?'相机 · 实时':'相机 · 模拟') : '相机 · 等待扫描画面';
  if (state.panorama || !previewPhases.has(state.phase)) return '相机 · 预览暂停';
  const preview = cameraPreview(state);
  if (!preview) return '相机 · 等待画面';
  if (preview.source === 'camera') return '相机 · 实时';
  return preview.source === 'fallback' ? '相机 · 替代帧' : '相机 · 模拟';
}

function displayFrame(state, { workflow, online }) {
  if (state.mode === 'real' && !state.panorama && (!online ||
      (state.capture_frame_stale && state.phase !== 'scanning'))) return null;
  const preview = cameraPreview(state);
  // Never relabel the prior preview, a substitute or a panorama as the live scan.
  if (!workflow || state.phase === 'scanning') return online ? preview : null;
  if (preview || !state.frame) return preview;
  if (state.phase === 'live' && state.panorama) {
    const mode = state.mode === 'real' ? 'REAL · 实机' : 'MOCK · 模拟';
    return { src: state.frame, source: 'partial', label: mode + '扫描未完成 · 仅保留已采区域' };
  }
  const evidence = state.panorama?.evidence;
  const source = evidence === 'real_scan' || evidence === 'mock_scan' ? evidence
    : state.panorama ? 'panorama'
    : state.mode === 'real' && state.evidence === 'camera' ? 'real_still'
    : state.mode === 'real' && (state.evidence === 'mock' || state.evidence === 'fallback') ? 'fallback' : 'still';
  return { src: state.frame, source, label: sourceLabels[source] };
}

export function scanSafetyHTML(state, modeInHeader=false) {
  return state.mode === 'real'
    ? '<div class="safety-pill"><mcv-dot state="near" label="物理急停待现场验收"></mcv-dot>物理急停待现场验收</div>'
    : modeInHeader?'<mcv-safety data-mode-in-header></mcv-safety>':'<mcv-safety></mcv-safety>';
}

export function cameraFrameLabel(state) {
  return displayFrame(state, { workflow: true, online: true })?.label;
}

export function cameraViewHTML(state, { workflow = false, online = true, showOpen = true } = {}) {
  const frame = displayFrame(state, { workflow, online });
  if (frame) {
    return '<img class="frame' + ((state.preview_light ?? state.light) === false ? ' dim' : '') +
      '" data-camera-frame data-camera-source="' + frame.source +
      '" src="' + e(frame.src) + '" alt="' + e(frame.label) + '">' +
      (workflow ? '' : '<span class="stage-caption" data-camera-caption>' + e(frame.label) + '</span>');
  }
  const status = cameraStatus(state, online);
  return '<div class="scene-empty" data-camera-empty><strong>' +
    e(workflow && !state.camera ? '摄像头未打开' : status) + '</strong>' +
    (workflow && showOpen && !state.camera
      ? button('打开摄像头', 'camera.open', {}, 'primary', state.busy || state.stopped || !online)
      : '') + '</div>';
}

export function updateCameraView(host, state, { online = true } = {}) {
  const preview = online && cameraPreview(state);
  const image = host.querySelector('[data-camera-frame]');
  if (image && preview) {
    if (image.getAttribute('src') !== preview.src) image.setAttribute('src', preview.src);
    if (image.alt !== preview.label) {
      image.alt = preview.label;
      host.querySelector('[data-camera-caption]').textContent = preview.label;
    }
    image.dataset.cameraSource = preview.source;
    image.classList.toggle('dim', (state.preview_light ?? state.light) === false);
    return;
  }
  const emptyLabel = host.querySelector('[data-camera-empty] strong');
  if (!preview && emptyLabel) {
    emptyLabel.textContent = cameraStatus(state, online);
    return;
  }
  host.innerHTML = cameraViewHTML(state, { online });
}
