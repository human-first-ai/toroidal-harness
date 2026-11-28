# [GROK AUDIT] Run Gemini's aggregate_macro_patterns (Research_Report_V3 §2.3) verbatim and check the epsilon claim.
import math, json
import numpy as np
# ---- verbatim from Research_Report_V3 (Gemini, MIT) ----
def aggregate_macro_patterns(local_updates, clip_norm=1.0, noise_sigma=1.2, min_quorum=25, rng=None):
    if len(local_updates) < min_quorum:
        raise ValueError(f"Quorum not met: requires at least {min_quorum} local nodes.")
    rng = np.random.default_rng() if rng is None else rng
    clipped = [vec * min(1.0, clip_norm / (float(np.linalg.norm(vec)) + 1e-12)) for vec in local_updates]
    mean_update = np.mean(clipped, axis=0)
    noise = rng.normal(0.0, (noise_sigma * clip_norm) / len(local_updates), size=mean_update.shape)
    return mean_update + noise
# ---- end verbatim ----
Phi = lambda t: 0.5 * (1 + math.erf(t / math.sqrt(2)))
def delta_of(eps, mu):  # analytic Gaussian mechanism / mu-GDP (Balle & Wang 2018; Dong, Roth & Su 2022): mu = sensitivity / noise std
    return Phi(-eps / mu + mu / 2) - math.exp(eps) * Phi(-eps / mu - mu / 2)
def eps_of(mu, delta=1e-5):
    lo, hi = 0.0, 700.0
    for _ in range(200):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if delta_of(mid, mu) > delta else (lo, mid)
    return hi
def sigma_for(eps, ratio, delta=1e-5):  # noise multiplier needed; ratio = sensitivity/C
    lo, hi = 0.01, 1000
    for _ in range(200):
        mid = (lo + hi) / 2
        lo, hi = (lo, mid) if eps_of(ratio / mid, delta) < eps else (mid, hi)
    return hi
out = {}
s = 1.2
out["classical_gaussian_eps_add_remove"] = round(math.sqrt(2 * math.log(1.25 / 1e-5)) / s, 3)
for name, ratio in (("add_remove(Delta=C/|G|)", 1.0), ("replace_one(Delta=2C/|G|, Gemini's own Delta_2)", 2.0)):
    out[name] = {f"T={T}": round(eps_of(ratio / s * math.sqrt(T)), 3) for T in (1, 10, 100, 365)}
    out[name]["noise_multiplier_needed_for_eps_0.42_single_round"] = round(sigma_for(0.42, ratio), 2)
# Run the code, and two leakage demos
rng = np.random.default_rng(0); d = 8
ups = [rng.normal(0, 0.05, d) for _ in range(25)]
out["runs_with_25_nodes"] = list(np.round(aggregate_macro_patterns(ups, rng=rng), 3))
try: aggregate_macro_patterns(ups[:24])
except ValueError as e: out["24_nodes"] = f"ValueError: {e} (refusal itself reveals |G|<25)"
# Demo 1: one distinctive participant among 25 quiet ones, repeated rounds (no budget accounting in the code)
target = np.zeros(d); target[0] = 5.0  # clipped to norm 1 by the aggregator
def detect(rounds):
    hits = 0
    for trial in range(200):
        r = np.random.default_rng(trial)
        with_t = np.mean([aggregate_macro_patterns([r.normal(0, 0.05, d) for _ in range(24)] + [target], rng=r)[0] for _ in range(rounds)])
        without = np.mean([aggregate_macro_patterns([r.normal(0, 0.05, d) for _ in range(25)], rng=r)[0] for _ in range(rounds)])
        hits += with_t > without
    return hits / 200
out["membership_test_accuracy(target_present_vs_absent, 50%=chance)"] = {f"rounds={k}": detect(k) for k in (1, 10, 50)}
# Demo 2: differencing attack. Rounds with the same 25 people, then 26 incl. target: 26*m26 - 25*m25 estimates target's clipped vector
r = np.random.default_rng(1); base = [r.normal(0, 0.3, d) for _ in range(25)]; tv = r.normal(0, 1, d); tv /= np.linalg.norm(tv)
def diff_est(R):
    est = np.mean([26 * aggregate_macro_patterns(base + [tv], rng=r) - 25 * aggregate_macro_patterns(base, rng=r) for _ in range(R)], axis=0)
    return round(float(est @ tv / np.linalg.norm(est)), 3)
out["differencing_attack_cosine_to_target_vector"] = {f"rounds={k}": diff_est(k) for k in (1, 10, 100, 1000)}
print(json.dumps(out, indent=1, default=float))
