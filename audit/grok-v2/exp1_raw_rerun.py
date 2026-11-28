# [GROK AUDIT V2] Run Gemini's exp1_exp2_harness.py exactly (passive reading as written), plus a coupled variant that
# reuses Gemini's own ring_step_v1 with the rings measured from x_orig (the reading the V3 UI text implies).
import itertools, math, json, sys
from multiprocessing import Pool
import gemini_exp1_exp2_harness as G

GRID = list(itertools.product([0.3, 0.6, 1.0], [1.0, 3.0, 5.0], [0.25, 0.5, 1.0], [0.03, 0.05, 0.10], [0.0, 0.3, 0.6, 1.0]))
def one(args):
    cfg, alpha, gamma, seconds, p0, coupled, latched = args
    lam0, g, s, lk, kap = cfg; dt = 1 / 60; steps = int(seconds / dt)
    x = [0.0] * 4; xo = 0.0; prev_c = 0.5; armed = True
    for i in range(steps):
        b = math.sin(2 * math.pi * 0.18 * i * dt); c = (1 - b) / 2
        pert = [p0, 0, 0, 0]
        if coupled:
            xd = G.ring_step_v1([v - xo for v in x], pert, b, kappa=kap, lambda0=lam0, gain=g, spread=s, leak=lk, dt=dt)
            x = [max(-3.0, min(3.0, v + xo)) for v in xd]
        else:
            x = G.ring_step_v1(x, pert, b, kappa=kap, lambda0=lam0, gain=g, spread=s, leak=lk, dt=dt)
        fire = prev_c > 0.85 and c <= prev_c          # Gemini's trigger, verbatim
        if latched:                                   # once per breath, as RR1's text says
            fire = fire and armed
            if fire: armed = False
            if c < 0.5: armed = True
        if fire:
            xo = max(-0.45, min(0.45, (1 - gamma) * xo + alpha * sum(x) / 4))
        prev_c = c
    return abs(xo)
def sweep(pool, alpha, gamma, seconds, p0, coupled, latched):
    v = pool.map(one, [(c, alpha, gamma, seconds, p0, coupled, latched) for c in GRID], chunksize=8)
    return {"bounded_lt_0.45": f"{sum(z < 0.4499 for z in v)}/324", "median|x_orig|": round(sorted(v)[162], 4), "max|x_orig|": round(max(v), 4)}
if __name__ == "__main__":
    out = {}
    pairs = ((0.0, 0.01), (0.005, 0.01), (0.009, 0.01), (0.010, 0.010), (0.015, 0.010), (0.020, 0.010))
    jobs = []
    for secs in (500, 5000):
        for (a, g) in pairs:
            for coupled in (False, True):
                for latched in (False, True):
                    if not coupled and latched: continue
                    jobs.append((a, g, secs, coupled, latched))
    for (a, g) in ((0.005, 0.01), (0.009, 0.01), (0.010, 0.010), (0.015, 0.010)):
        jobs.append((a, g, 20000, True, True))
    with Pool(8) as pool:
        for (a, g, secs, coupled, latched) in jobs:
            k = f"{'coupled' if coupled else 'passive'}|{'once-per-breath' if latched else 'as-written(~43/breath)'}|a={a} g={g} T={secs}s p0=0.01"
            out[k] = sweep(pool, a, g, secs, 0.01, coupled, latched); print(k, out[k], flush=True)
            json.dump(out, open("exp1_raw_out.json", "w"), indent=1)
