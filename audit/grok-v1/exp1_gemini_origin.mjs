// [GROK AUDIT] Reproduce Gemini EXP-1 (Research_Report_V1 §2): x_orig(n+1) = clamp((1-γ)x_orig + α·mean_k x_k, ±0.45),
// applied once per breath when contraction c first reaches 0.85. Gemini's V2 code is not readable, so we test two readings:
//  A "passive": rings follow the v1 rule (origin is a readout only)
//  B "coupled": rings relax toward x_orig (v2-grok ringStep with origin = [x_orig]*4)
import { loadModel } from '../../tests/v2-grok/extract.mjs';
const { model: M } = loadModel();
const grid = []; for (const l of [0.3, 0.6, 1.0]) for (const g of [1, 3, 5]) for (const s of [0.25, 0.5, 1.0]) for (const lk of [0.03, 0.05, 0.1]) for (const k of [0, 0.3, 0.6, 1]) grid.push({ lambda0: l, gain: g, spread: s, leak: lk, kappa: k });
function run(cfg, alpha, gamma, p0, T, coupled) {
  const o = Object.assign({}, M.RING_DEFAULTS, cfg, { mode: 'toroidal' });
  let x = [0,0,0,0], xo = 0, ph = 0, armed = true; const dt = 1/60, P = [p0, 0, 0, 0];
  for (let i = 0, n = Math.round(T / dt); i < n; i++) {
    ph += 2 * Math.PI * 0.18 * dt; const b = Math.sin(ph), c = 0.5 * (1 - b);
    x = M.ringStep(x, P, b, o, coupled ? [xo, xo, xo, xo] : [0,0,0,0]);
    if (c >= 0.85 && armed) { armed = false; const xb = x.reduce((a, v) => a + v, 0) / 4; xo = Math.max(-0.45, Math.min(0.45, (1 - gamma) * xo + alpha * xb)); }
    if (c < 0.5) armed = true;
  }
  return xo;
}
const pairs = [[0, 0], [0.005, 0.01], [0.02, 0.01], [0.08, 0], [0.25, 0], [0.015, 0.01]];
const which = process.argv[2] || 'short';
const res = {};
if (which === 'short') {
  for (const coupled of [false, true]) for (const p0 of [0.01, 0.1, 1.0]) for (const [a, g] of pairs) {
    const v = grid.map(cfg => Math.abs(run(cfg, a, g, p0, 500, coupled)));
    res[`${coupled ? 'B_coupled' : 'A_passive'} p0=${p0} a=${a} g=${g}`] = { bounded_lt_0_45: `${v.filter(z => z < 0.4499).length}/324`, min: +Math.min(...v).toFixed(4), max: +Math.max(...v).toFixed(4) };
  }
} else {
  for (const coupled of [false, true]) for (const [a, g] of [[0.015, 0.01], [0.005, 0.01]]) for (const T of [500, 5000]) {
    const v = grid.map(cfg => Math.abs(run(cfg, a, g, 0.1, T, coupled)));
    res[`${coupled ? 'B_coupled' : 'A_passive'} p0=0.1 a=${a} g=${g} T=${T}s`] = { bounded_lt_0_45: `${v.filter(z => z < 0.4499).length}/324`, min: +Math.min(...v).toFixed(4), max: +Math.max(...v).toFixed(4) };
  }
}
console.log(JSON.stringify(res, null, 1));
