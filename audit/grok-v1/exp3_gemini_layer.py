# [GROK AUDIT] Run Gemini's ContinuousToroidalEquilibriumLayer verbatim (Research_Report_V1 §3.2) and try to reproduce §3.3.
import math, json, statistics
import torch
import torch.nn as nn
import torch.nn.functional as F

# ---- verbatim from Research_Report_V1 (Gemini, MIT) ----
class ContinuousToroidalEquilibriumLayer(nn.Module):
    def __init__(self, dim: int, kappa: float = 0.35, max_steps: int = 50, tol: float = 1e-5):
        super().__init__()
        self.dim = dim
        self.kappa = kappa
        self.max_steps = max_steps
        self.tol = tol
        self.proj = nn.utils.parametrizations.spectral_norm(nn.Linear(dim * 2, dim * 2, bias=False))
        self.input_proj = nn.Linear(dim, dim * 2, bias=False)
        self.register_buffer("u_origin", torch.cat([torch.zeros(1, dim), torch.ones(1, dim)], dim=-1))

    def normalize_circles(self, u: torch.Tensor) -> torch.Tensor:
        sin_part, cos_part = torch.chunk(u, 2, dim=-1)
        norm = torch.sqrt(sin_part.pow(2) + cos_part.pow(2) + 1e-8)
        return torch.cat([sin_part / norm, cos_part / norm], dim=-1)

    def forward(self, x: torch.Tensor):
        u = self.u_origin.expand(x.size(0), -1)
        bx = self.input_proj(x)
        final_delta = 0.0
        for step in range(1, self.max_steps + 1):
            candidate = self.normalize_circles(self.proj(u) + 0.25 * bx)
            u_next = self.normalize_circles((1.0 - self.kappa) * candidate + self.kappa * self.u_origin)
            final_delta = (u_next - u).abs().max().item()
            u = u_next
            if final_delta < self.tol:
                return u, step, final_delta
        return u, self.max_steps, final_delta
# ---- end verbatim ----

def trial(kappa, dim=16, draws=200, xscale=1.0, train=True, max_steps=50):
    conv, steps, deltas, fps = 0, [], [], []
    for d in range(draws):
        torch.manual_seed(1000 + d)
        L = ContinuousToroidalEquilibriumLayer(dim, kappa=kappa, max_steps=max_steps)
        L.train(train)
        x = torch.randn(1, dim) * xscale
        with torch.no_grad():
            u, s, dl = L(x)
        conv += dl < L.tol; steps.append(s); deltas.append(dl); fps.append(u)
    # how much does the fixed point depend on the input? distance to u_origin
    dist_origin = statistics.median(float((u - L.u_origin).norm()) for u in fps)
    return {"kappa": kappa, "dim": dim, "xscale": xscale, "train": train, "converged": f"{conv}/{draws}",
            "median_steps": statistics.median(steps), "median_final_delta": statistics.median(deltas),
            "median_dist_from_u_origin": round(dist_origin, 3)}

out = []
for k in (0.35, 0.6, 0.9): out.append(trial(k))                    # Gemini's table
for k in (0.35, 0.6, 0.9): out.append(trial(k, train=False))       # eval mode (fixed spectral estimate)
for k in (0.05, 0.1, 0.2): out.append(trial(k))                    # edge: weak anchor
for k in (0.35,): out.append(trial(k, xscale=10.0)); out.append(trial(k, dim=64))
for k in (0.05,): out.append(trial(k, dim=64)); out.append(trial(k, xscale=10.0))

# Input sensitivity: same weights, many inputs -> spread of fixed points
torch.manual_seed(7); L = ContinuousToroidalEquilibriumLayer(16, kappa=0.35, max_steps=200); L.eval()
with torch.no_grad():
    us = [L(torch.randn(1, 16))[0] for _ in range(100)]
U = torch.cat(us); spread = float(U.std(dim=0).mean())
# Empirical local Lipschitz of one iteration map (eval mode), worst over random pairs
def T(u, bx, kappa=0.35):
    c = L.normalize_circles(L.proj(u) + 0.25 * bx); return L.normalize_circles((1 - kappa) * c + kappa * L.u_origin)
worst = 0.0
with torch.no_grad():
    torch.manual_seed(3)
    for _ in range(4000):
        bx = L.input_proj(torch.randn(1, 16))
        a = L.normalize_circles(torch.randn(1, 32)); b = L.normalize_circles(a + 0.01 * torch.randn(1, 32))
        r = float((T(a, bx) - T(b, bx)).norm() / (a - b).norm()); worst = max(worst, r)
    sigma = float(torch.linalg.matrix_norm(L.proj.weight, ord=2))
print(json.dumps({"trials": out, "fixed_point_spread_over_inputs(eval,k=0.35)": round(spread, 4),
                  "worst_local_lipschitz_one_step(eval,k=0.35)": round(worst, 3), "bound_claimed": 0.65,
                  "spectral_norm_of_W_sn_eval": round(sigma, 4)}, indent=1))
