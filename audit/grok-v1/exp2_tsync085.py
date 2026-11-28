# [GROK AUDIT] Same reimplementation as exp2_kuramoto.py, T_sync = first time R >= 0.85 (Gemini's stated threshold), K_local = 0.
import numpy as np, json
src = open("exp2_kuramoto.py").read().split("def run")[0]; exec(src)
def tsync(Kc, ko, seeds=50):
    Ts, n = [], int(T / dt)
    for s in range(seeds):
        rng = np.random.default_rng(s); om = rng.normal(0, SIG, N); th = rng.uniform(-np.pi, np.pi, N); t = None
        for i in range(n):
            th = kuramotoStep(th, om, 0.0, Kc, ko, rng)
            if abs(np.exp(1j * th).mean()) >= 0.85: t = i * dt; break
        Ts.append(t)
    got = [t for t in Ts if t is not None]
    return {"K_cross": Kc, "kappa_origin": ko, "reached_0.85": f"{len(got)}/{seeds}", "T_sync_median_s": round(float(np.median(got)), 1) if got else None}
print(json.dumps([tsync(0.6, 0), tsync(0.35, 0.25)], indent=1))
