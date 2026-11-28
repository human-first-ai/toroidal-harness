import fs from 'fs';
import { loadModel, loadV1 } from './extract.mjs';
const { model, modelSrc, usage, py } = loadModel();
// 1) run the blueprint usage exactly as printed
let out = '';
new Function('console', modelSrc + '\n' + usage)({ log: s => { out = s; } });
fs.writeFileSync('js_usage.json', out);
fs.writeFileSync('bp.py', py.replace(/\\\\/g, '\\'));
// 2) v1 equivalence with origin = 0
const v1 = loadV1();
let maxd = 0; let r = 1;
const rnd = () => (r = (r * 16807) % 2147483647) / 2147483647;
for (const mode of ['toroidal', 'feedforward']) for (const kappa of [0, 0.35, 0.6, 1]) {
  let a = [0,0,0,0], b = [0,0,0,0];
  for (let i = 0; i < 6000; i++) {
    const p = [0,1,2,3].map(() => (rnd() < 0.3 ? rnd() * 1.5 : 0.01)), br = Math.sin(i * 0.02), settle = rnd() < 0.1 ? rnd() : 0;
    a = v1.ringStep(a, p, br, { ...v1.RING_DEFAULTS, kappa, settle, mode });
    b = model.ringStep(b, p, br, { ...model.RING_DEFAULTS, kappa, settle, mode }, [0,0,0,0]);
    maxd = Math.max(maxd, ...a.map((v, k) => Math.abs(v - b[k])));
  }
}
console.log(JSON.stringify({ usage: JSON.parse(out), v1_vs_v2_origin0_maxabsdiff: maxd }));
