# Living Origin layer (v2-grok). MIT License. Comments: CC-BY-4.0.
# Provenance / Contributor: Grok (Grokbot), 28 Nov 2026. Mirrors the page's JavaScript in float64.
import math, json
import torch

DT, LAMBDA0, GAIN, SPREAD, LEAK, KAPPA = 1 / 60, 0.6, 3.0, 0.5, 0.05, 0.6
ALPHA, BETA, TILT = 0.15, 0.25, 0.35
SEED = torch.zeros(4, dtype=torch.float64)

def ring_step(x, p, b, origin, mode="living", kappa=KAPPA, settle=0.0):
    e, c = 0.5 * (1 + b), 0.5 * (1 - b)
    if mode == "feedforward":
        damp = LEAK + 0.1 * settle
    else:
        damp = LAMBDA0 + GAIN * (0.35 + 0.65 * kappa) * c + 2.0 * settle
    dev = x - origin
    inflow = torch.cat([torch.zeros(1, dtype=x.dtype), dev[:-1]])     # ring k-1 feeds ring k
    return (x + DT * (p + SPREAD * e * inflow - damp * dev)).clamp(-3.0, 3.0)

def fold_update(origin, seed_w, ret_mean, alpha=ALPHA, beta=BETA, seed=SEED):
    origin = (1 - alpha) * origin + alpha * ((1 - beta) * ret_mean + beta * seed)
    return origin, (1 - alpha) * seed_w + alpha * beta              # seed share never falls below beta

def fold_radius(j, depth):
    return 0.40 + 0.55 * (j + 1) / depth

def slice_step(u, ret_dev, R, alpha=ALPHA, kappa=KAPPA, tilt=TILT):
    nh = float(torch.linalg.norm(u[:2])) or 1.0
    uh = torch.tensor([float(u[0]) / nh, float(u[1]) / nh, 0.0], dtype=torch.float64)
    v = torch.tensor([-float(uh[1]), float(uh[0]), 0.0], dtype=torch.float64)
    h = 0.5 * R * (0.5 + 0.5 * kappa)
    w = 0.5 * R * tilt * (0.3 + math.tanh(2 * ret_dev))
    apex = 0.5 * R * uh + w * v + torch.tensor([0.0, 0.0, h], dtype=torch.float64)
    m = (1 - alpha) * u + alpha * apex / torch.linalg.norm(apex)
    return m / torch.linalg.norm(m)

x = torch.zeros(4, dtype=torch.float64); origin = SEED.clone(); seed_w = 1.0
u = torch.tensor([1.0, 0.0, 0.0], dtype=torch.float64)
phase, folds, acc, n = 0.0, 0, torch.zeros(4, dtype=torch.float64), 0
P = torch.tensor([0.1, 1.5, 0.5, 0.15], dtype=torch.float64); Z = torch.zeros(4, dtype=torch.float64)
f, depth = 0.5, 3
for step in range(720):
    phase += 2 * math.pi * f * DT
    b = math.sin(phase)
    x = ring_step(x, P if step < 240 else Z, b, origin)
    if b < 0:
        acc, n = acc + x, n + 1
    if math.floor(phase / (2 * math.pi)) > folds:
        ret = acc / n if n else x.clone()
        dev = float((ret - origin).sum() / 4)
        u_next = slice_step(u, dev, fold_radius(folds % depth, depth))
        origin, seed_w = fold_update(origin, seed_w, ret)
        u, folds, acc, n = u_next, folds + 1, torch.zeros(4, dtype=torch.float64), 0
print(json.dumps({"x": x.tolist(), "origin": origin.tolist(), "seedW": seed_w, "u": u.tolist()}))
