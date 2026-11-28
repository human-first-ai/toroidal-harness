import fs from 'fs';
export function loadModel() {
  const html = fs.readFileSync(new URL('../../apps/toroidal-resonant-network/v2-grok/index.html', import.meta.url), 'utf8');
  const m = html.match(/\/\* \[GROK V2\] MODEL-BEGIN[\s\S]*?\*\/([\s\S]*?)\/\* \[GROK V2\] MODEL-END/);
  const usage = html.match(/const USAGE_JS = `([\s\S]*?)`;/)[1];
  const py = html.match(/const PY = `([\s\S]*?)`;/)[1];
  const src = m[1] + '\nreturn { RING_DEFAULTS, ORIGIN_DEFAULTS, ringStep, foldUpdate, foldRadius, sliceStep };';
  return { model: new Function(src)(), modelSrc: m[1], usage, py };
}
export function loadV1() {
  const html = fs.readFileSync(new URL('../../apps/toroidal-resonant-network/index.html', import.meta.url), 'utf8');
  const a = html.indexOf('const RING_DEFAULTS'), b = html.indexOf('/* -----', a);
  return new Function(html.slice(a, b) + '\nreturn { RING_DEFAULTS, ringStep };')();
}
