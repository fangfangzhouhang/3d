// Loaded from demo/xy_scale.py in Node unit tests; overridden live at /xy-scale-constants.js by web_bridge.py.
async function readPythonSingleSource() {
  if (!globalThis.process?.versions?.node) {
    throw new Error('xy-scale-constants.js requires web_bridge.py HTTP server or Node test runtime');
  }
  const { readFile } = await import('node:fs/promises');
  const source = await readFile(new URL('../demo/xy_scale.py', import.meta.url), 'utf8');
  const xyMatch = source.match(/^STEPS_PER_MM\s*=\s*([0-9]+(?:\.[0-9]+)?)/m);
  const zMatch = source.match(/^Z_STEPS_PER_MM\s*=\s*([0-9]+(?:\.[0-9]+)?)/m);
  if (!xyMatch || !zMatch) {
    throw new Error('Cannot resolve STEPS_PER_MM or Z_STEPS_PER_MM from demo/xy_scale.py');
  }
  return { xy: Number(xyMatch[1]), z: Number(zMatch[1]) };
}

const resolved = await readPythonSingleSource();
export const DEFAULT_XY_STEPS_PER_MM = resolved.xy;
export const Z_STEPS_PER_MM = resolved.z;
