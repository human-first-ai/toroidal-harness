# [GROK AUDIT] kuramotoStep reimplementation for Gemini EXP-2 (Research_Report_V2 §2). Gemini gave equations only, no code.
# Assumptions (Gemini left these open): rotating frame (omega_0 = 0); theta_origin fixed at 0 in that frame;
# noise eta=0.1 enters as 0.1*sqrt(dt)*N(0,1) (Euler-Maruyama); T_sync = first time R >= 0.8 held for 5 s; R_inf = mean R over last 20 s.
import numpy as np, json
N, G, dt, T, SIG, ETA = 100, 4, 0.02, 120.0, 0.25, 0.1
grp = np.repeat(np.arange(G), N // G)
def kuramotoStep(th, om, Kl, Kc, ko, rng):
    z = np.exp(1j * th); zall = z.mean()
    zg = np.array([z[grp == g].mean() for g in range(G)])[grp]
    drift = om + Kl * np.imag(zg * np.conj(z)) + Kc * np.imag(zall * np.conj(z)) + ko * np.sin(0.0 - th)
    return th + dt * drift + ETA * np.sqrt(dt) * rng.standard_normal(N)
def run(Kl, Kc, ko, seeds=50):
    Rs, Ts = [], []
    n = int(T / dt); hold = int(5 / dt)
    for s in range(seeds):
        rng = np.random.default_rng(s); om = rng.normal(0, SIG, N); th = rng.uniform(-np.pi, np.pi, N)
        R = np.empty(n)
        for i in range(n):
            th = kuramotoStep(th, om, Kl, Kc, ko, rng); R[i] = abs(np.exp(1j * th).mean())
        Rs.append(R[-int(20 / dt):].mean())
        ok = R >= 0.8; t = None
        for i in range(n - hold):
            if ok[i] and ok[i:i + hold].all(): t = i * dt; break
        Ts.append(t)
    got = [t for t in Ts if t is not None]
    return {"K_local": Kl, "K_cross": Kc, "kappa_origin": ko, "R_inf_mean": round(float(np.mean(Rs)), 3), "R_inf_sd": round(float(np.std(Rs)), 3),
            "synced_runs": f"{len(got)}/{seeds}", "T_sync_median_s": round(float(np.median(got)), 1) if got else None}
out = {"Kc_theory_infinite_N": round(2 / (np.pi * (1 / (SIG * np.sqrt(2 * np.pi)))), 4), "regimes": [], "scan": [], "forcing_only": []}
for Kl in (0.0, 0.5):
    for Kc, ko in ((0, 0), (0.2, 0), (0.6, 0), (0.35, 0.25)):
        out["regimes"].append(run(Kl, Kc, ko))
for Kc in (0.3, 0.4, 0.5, 0.8, 1.0): out["scan"].append(run(0.0, Kc, 0.0, seeds=20))
for ko in (0.1, 0.25): out["forcing_only"].append(run(0.0, 0.0, ko, seeds=20))
print(json.dumps(out, indent=1))
