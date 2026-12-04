import { DEFAULT_XY_STEPS_PER_MM, Z_STEPS_PER_MM } from './xy-scale-constants.js';

export { DEFAULT_XY_STEPS_PER_MM, Z_STEPS_PER_MM };
export const XY_GEAR_MM = [0.1, 0.5, 1, 5, 10, 20];
export const KNOB_XY_GEAR_MM = [0.1, 0.5, 1, 5];

export function validStepsPerMm(value, fallback = DEFAULT_XY_STEPS_PER_MM) {
  return typeof value === 'number' && Number.isFinite(value) && value > 0 ? value : fallback;
}

export function formatMmValue(mm) {
  return Number.isInteger(mm) ? String(mm) : String(Number(mm.toFixed(2)));
}

export function gearStepsForMm(mm, stepsPerMm = DEFAULT_XY_STEPS_PER_MM) {
  const scale = validStepsPerMm(stepsPerMm);
  return Math.max(1, Math.round(mm * scale));
}

export function xyGearsForScale(stepsPerMm = DEFAULT_XY_STEPS_PER_MM, mmList = XY_GEAR_MM) {
  const scale = validStepsPerMm(stepsPerMm);
  return mmList.map(mm => {
    const value = gearStepsForMm(mm, scale);
    const actualMm = value / scale;
    const shownMm = Math.abs(actualMm - mm) < 1e-3 ? mm : actualMm;
    const mmLabel = formatMmValue(shownMm) + ' mm';
    return {
      value,
      mm,
      mmLabel,
      detail: `${value} 步`,
      label: `${mmLabel} · ${value} 步`,
    };
  });
}

export function xyKnobGears(stepsPerMm = DEFAULT_XY_STEPS_PER_MM) {
  return xyGearsForScale(stepsPerMm, KNOB_XY_GEAR_MM).map(g => ({
    value: g.value,
    label: g.mmLabel,
    detail: g.detail,
  }));
}
