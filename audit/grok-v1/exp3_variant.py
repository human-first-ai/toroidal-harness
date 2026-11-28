# [GROK AUDIT] Diagnose EXP-3 non-convergence: period-2 oscillation? and does shrinking W help?
import torch, statistics, json, importlib.util, sys
spec = importlib.util.spec_from_file_location("g", "exp3_gemini_layer.py")
src = open("exp3_gemini_layer.py").read().split("def trial")[0]
ns = {}; exec(src, ns); Cls = ns["ContinuousToroidalEquilibriumLayer"]
def run(kappa, wscale, draws=200, dim=16, steps=200):
    conv = p2 = 0
    for d in range(draws):
        torch.manual_seed(1000 + d); L = Cls(dim, kappa=kappa); L.eval(); x = torch.randn(1, dim)
        with torch.no_grad():
            u = L.u_origin.clone(); bx = L.input_proj(x); hist = []
            for s in range(steps):
                c = L.normalize_circles(wscale * L.proj(u) + 0.25 * bx)
                un = L.normalize_circles((1 - kappa) * c + kappa * L.u_origin); hist.append(un); dl = float((un - u).abs().max()); u = un
            conv += dl < 1e-5
            p2 += (dl > 1e-2) and float((hist[-1] - hist[-3]).abs().max()) < 1e-4
    return {"kappa": kappa, "W_scale": wscale, "steps": steps, "converged": f"{conv}/{draws}", "period2_cycles": f"{p2}/{draws}"}
print(json.dumps([run(0.35, 1.0), run(0.35, 0.5), run(0.35, 0.25), run(0.6, 1.0)], indent=1))
