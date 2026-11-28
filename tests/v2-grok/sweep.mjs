// [GROK V2] Stability sweep of the adaptive origin, using the exact model functions extracted from the page.
import fs from 'fs';
import { loadModel } from './extract.mjs';
const { model: M } = loadModel();
const SCN = { none: null, crisis: [1.45, 1.0, 0.4, 0.14], ego: [0.1, 1.5, 0.5, 0.15], tribal: [0.05, 0.3, 1.0, 1.4], gratitude: 'g', sustained: [1.45, 1.0, 0.4, 0.14] };
const env = q => { if (q < 0 || q >= 1) return 0; const v = q < 0.15 ? q / 0.15 : q > 0.75 ? (1 - q) / 0.25 : 1; return v * v * (3 - 2 * v); };
function run({ alpha, beta, kappa, rate, depth, scn, weak = false, pre = 30, post = 300 }) {
  const O0 = Object.assign({}, M.RING_DEFAULTS, { kappa, mode: 'living' }, weak ? { lambda0: 0.3, gain: 1, spread: 1.0 } : {});
  const A = { alpha, beta, seed: [0, 0, 0, 0], tilt: 0.35 };
  let x = [0,0,0,0], o = [0,0,0,0], w = 1, u = [1,0,0], ph = 0, folds = 0, acc = [0,0,0,0], n = 0;
  const dt = 1 / 60, T = pre + (scn === 'sustained' ? 300 : 14) + post, steps = Math.round(T / dt);
  let maxO = 0, minW = 1, uErr = 0, maxEl = 0, clampHits = 0, peakMeanO = 0, peakDev = 0, endScn = pre + (scn === 'sustained' ? 300 : 14);
  for (let i = 0; i < steps; i++) {
    const t = i * dt;
    let e = 0;
    if (scn === 'sustained') { if (t >= pre && t < endScn) e = env(((t - pre) % 20) / 14); }
    else if (scn) e = env((t - pre) / 14);
    const g = scn === 'gratitude' ? e : 0;
    const P = (SCN[scn] && SCN[scn] !== 'g' ? SCN[scn] : [0,0,0,0]).map(v => 0.01 + v * e * 0.7);
    ph += 2 * Math.PI * rate * (1 - 0.5 * g) * dt;
    const b = Math.sin(ph);
    x = M.ringStep(x, P, b, Object.assign({}, O0, { settle: g }), o);
    if (x.some(v => Math.abs(v) >= 2.999)) clampHits++;
    if (b < 0) { acc = acc.map((a, k) => a + x[k]); n++; }
    if (Math.floor(ph / (2 * Math.PI)) > folds) {
      const ret = n ? acc.map(a => a / n) : x.slice();
      const dev = ret.reduce((s, r, k) => s + r - o[k], 0) / 4;
      const sl = M.sliceStep(u, dev, M.foldRadius(folds % depth, depth), { alpha, kappa, tilt: 0.35 });
      const fu = M.foldUpdate(o, w, ret, A); o = fu.origin; w = fu.seedW; u = sl.u; folds++; acc = [0,0,0,0]; n = 0;
      if (!u.every(Number.isFinite) || !o.every(Number.isFinite)) return { nan: true };
    }
    const mo = o.reduce((a, v) => a + Math.abs(v), 0) / 4;
    maxO = Math.max(maxO, ...o.map(Math.abs)); minW = Math.min(minW, w);
    uErr = Math.max(uErr, Math.abs(Math.hypot(...u) - 1)); maxEl = Math.max(maxEl, Math.atan2(u[2], Math.hypot(u[0], u[1])) * 180 / Math.PI);
    if (t <= endScn + 2) peakMeanO = Math.max(peakMeanO, mo);
    peakDev = Math.max(peakDev, Math.abs(x.reduce((a, v, k) => a + v - o[k], 0) / 4));
  }
  const finalMeanO = o.reduce((a, v) => a + Math.abs(v), 0) / 4;
  const fixedPoint = (1 - beta) * 0.01 / Math.max(beta, 1e-9);   // rough scale only; not used for pass/fail
  return { maxO, minW, uErr, maxEl, clampHits, peakMeanO, finalMeanO, folds, peakDev, nan: false };
}
const grid = { alpha: [0, 0.05, 0.15, 0.3, 0.5, 0.8, 1.0], beta: [0, 0.1, 0.25, 0.5, 1.0], kappa: [0, 0.3, 0.6, 1.0], rate: [0.05, 0.18, 0.6], depth: [1, 3, 6] };
const rows = [];
for (const scn of Object.keys(SCN)) for (const alpha of grid.alpha) for (const beta of grid.beta) for (const kappa of grid.kappa) for (const rate of grid.rate) for (const depth of grid.depth)
  rows.push({ scn, alpha, beta, kappa, rate, depth, weak: false, ...run({ alpha, beta, kappa, rate, depth, scn }) });
// weak-return corner (the v1 sweep's failure corner): lambda0 = 0.3, g = 1, s = 1.0, kappa = 0
for (const scn of Object.keys(SCN)) for (const alpha of grid.alpha) for (const beta of grid.beta) for (const rate of grid.rate)
  rows.push({ scn, alpha, beta, kappa: 0, rate, depth: 3, weak: true, ...run({ alpha, beta, kappa: 0, rate, depth: 3, scn, weak: true }) });
fs.writeFileSync('sweep_rows.json', JSON.stringify(rows));
const S = (f) => rows.filter(f).length;
const sum = {
  runs: rows.length, nan: S(r => r.nan),
  invariant_seed_violations: S(r => r.minW < r.beta - 1e-12),
  origin_exceeds_3: S(r => r.maxO > 3 + 1e-12),
  u_norm_err_max: Math.max(...rows.map(r => r.uErr)),
  u_elev_max_deg: Math.max(...rows.map(r => r.maxEl)),
  clamp_hit_runs: S(r => r.clampHits > 0), clamp_hit_runs_weak: S(r => r.weak && r.clampHits > 0), clamp_hit_runs_default: S(r => !r.weak && r.clampHits > 0),
  maxO_overall: Math.max(...rows.map(r => r.maxO)),
};
// recovery: after a single 14 s scenario, has the origin come back to <= 25% of its peak (or < 0.02)?
const single = rows.filter(r => ['crisis', 'ego', 'tribal'].includes(r.scn) && r.alpha > 0);
const rec = r => r.finalMeanO <= Math.max(0.02, 0.25 * r.peakMeanO);
sum.recovery = {};
for (const beta of grid.beta) { const g = single.filter(r => r.beta === beta); sum.recovery['beta=' + beta] = `${g.filter(rec).length}/${g.length}`; }
sum.recovery_by_rate = {};
for (const rate of grid.rate) { const g = single.filter(r => r.rate === rate && r.beta > 0); sum.recovery_by_rate['rate=' + rate + ' (beta>0)'] = `${g.filter(rec).length}/${g.length}`; }
sum.beta0_finalMeanO_range = [Math.min(...single.filter(r => r.beta === 0).map(r => r.finalMeanO)), Math.max(...single.filter(r => r.beta === 0).map(r => r.finalMeanO))];
sum.betaPos_finalMeanO_max = Math.max(...single.filter(r => r.beta > 0).map(r => r.finalMeanO));
sum.alpha0_maxO = Math.max(...rows.filter(r => r.alpha === 0).map(r => r.maxO));
sum.sustained_maxO_default_beta025 = Math.max(...rows.filter(r => r.scn === 'sustained' && r.beta === 0.25 && !r.weak).map(r => r.maxO));
sum.sustained_maxO_beta0 = Math.max(...rows.filter(r => r.scn === 'sustained' && r.beta === 0 && !r.weak).map(r => r.maxO));
console.log(JSON.stringify(sum, null, 1));
// long quiet run with no tether: does the origin creep?
for (const beta of [0, 0.1, 0.25]) { const r = run({ alpha: 0.15, beta, kappa: 0.6, rate: 0.6, depth: 3, scn: 'none', pre: 0, post: 6000 }); console.log('long quiet 6000 s (3600 folds), alpha 0.15, beta', beta, '-> final mean|o|', r.finalMeanO.toFixed(4), 'max|o|', r.maxO.toFixed(4), 'clampHits', r.clampHits); }
// breakdowns
const by = (f, keyf) => { const o = {}; rows.filter(f).forEach(r => { const k = keyf(r); o[k] = (o[k] || 0) + 1; }); return o; };
console.log('clamp-hit runs by scenario (default constants):', JSON.stringify(by(r => !r.weak && r.clampHits > 0, r => r.scn)));
console.log('clamp-hit runs by beta (default constants):', JSON.stringify(by(r => !r.weak && r.clampHits > 0, r => 'b' + r.beta)));
console.log('clamp-hit runs alpha=0 (= v1 fixed origin) default constants:', rows.filter(r => !r.weak && r.alpha === 0 && r.clampHits > 0).length, 'of', rows.filter(r => !r.weak && r.alpha === 0).length);
console.log('clamp-hit runs alpha>0, beta>0, default constants, by scenario:', JSON.stringify(by(r => !r.weak && r.alpha > 0 && r.beta > 0 && r.clampHits > 0, r => r.scn)));
const notRec = single.filter(r => r.beta === 0.25 && !rec(r));
console.log('beta=0.25 non-recovered by alpha:', JSON.stringify(by(r => notRec.includes(r), r => 'a' + r.alpha)), 'by rate:', JSON.stringify(by(r => notRec.includes(r), r => 'f' + r.rate)), 'by weak:', JSON.stringify(by(r => notRec.includes(r), r => 'weak' + r.weak)));
const dflt = rows.filter(r => !r.weak && r.alpha === 0.15 && r.beta === 0.25 && r.kappa === 0.6 && r.rate === 0.18 && r.depth === 3);
console.log('default settings per scenario:', JSON.stringify(dflt.map(r => ({ scn: r.scn, peakMeanO: +r.peakMeanO.toFixed(3), finalMeanO: +r.finalMeanO.toFixed(4), maxO: +r.maxO.toFixed(3), clamp: r.clampHits, folds: r.folds, minW: +r.minW.toFixed(3) }))));
