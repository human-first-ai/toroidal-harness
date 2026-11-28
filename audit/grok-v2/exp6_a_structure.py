# [GROK AUDIT V2] Parts A-C: shapes / what is O(1) / pruning at init / convergence / energy.
import torch, time, json, math
import torch.nn.functional as F
from sfm import StructuralFoldingMemory, trace_fold
out = {}
torch.manual_seed(0)
m = StructuralFoldingMemory().eval()
vo = F.normalize(torch.randn(1, 1, 32), dim=-1)
# A. what is constant, what is not
rows = []
for L in (4, 16, 64, 256, 1024, 2048):
    s = F.normalize(torch.randn(1, L, 32), dim=-1)
    t0 = time.perf_counter()
    with torch.no_grad(): z, v = m(s, vo)
    dt = time.perf_counter() - t0
    rows.append({"L": L, "v_next_shape": list(v.shape), "z_shape": list(z.shape), "contact_map_entries": L * L,
                 "contact_map_MB_fp32": round(L * L * 4 / 1e6, 3), "forward_ms": round(dt * 1000, 1)})
out["A_scaling"] = rows
# trace equals verbatim forward
s = F.normalize(torch.randn(3, 16, 32), dim=-1)
with torch.no_grad():
    z, v = m(s, vo.expand(3, 1, 32)); c, zs = trace_fold(m, s, vo)
out["A_trace_matches_forward_max_abs_diff"] = float((zs[-1] - z).abs().max())
# B. pruning at init
fr, mean_c = [], []
for seed in range(10):
    torch.manual_seed(seed); mm = StructuralFoldingMemory().eval(); s = F.normalize(torch.randn(8, 32, 32), dim=-1)
    with torch.no_grad(): c = mm.contact_map(s)
    fr.append(float((c > 0).float().mean())); mean_c.append(float(c.mean()))
out["B_pruning_at_init"] = {"fraction_of_contact_entries_surviving(10 seeds, unit-norm tokens)": [round(min(fr), 3), round(sum(fr)/10, 3), round(max(fr), 3)],
                              "mean_contact_value": round(sum(mean_c)/10, 3), "tau_prune": 0.25, "sigmoid(0)": 0.5}
fr2 = []
for sc in (1.0, 3.0, 10.0):
    torch.manual_seed(1); mm = StructuralFoldingMemory().eval(); s = sc * F.normalize(torch.randn(8, 32, 32), dim=-1)
    with torch.no_grad(): c = mm.contact_map(s)
    fr2.append({"token_scale": sc, "surviving": round(float((c > 0).float().mean()), 3)})
out["B_pruning_vs_token_scale"] = fr2
# C. convergence + energy (energy of the Gemini report, adapted to unit vectors in R^d: no angles exist in the code)
def energy(z, c, vo, kappa=0.25):
    back = ((z[:, 1:] - z[:, :-1]) ** 2).sum((1, 2))                       # open chain, as in the report
    contact = -(torch.triu(c, 1) * torch.matmul(z, z.transpose(1, 2))).sum((1, 2))
    origin = kappa * ((z - vo) ** 2).sum((1, 2))
    return back + contact + origin
resid, mono, Ls, edrop = [], 0, 0, []
for seed in range(20):
    torch.manual_seed(100 + seed); mm = StructuralFoldingMemory().eval(); s = F.normalize(torch.randn(4, 24, 32), dim=-1)
    with torch.no_grad():
        c, zs = trace_fold(mm, s, vo.expand(4, 1, 32))
        resid.append(float((zs[-1] - zs[-2]).norm(dim=-1).max()) / max(float((zs[1] - zs[0]).norm(dim=-1).max()), 1e-9))
        E = torch.stack([energy(z, c, vo) for z in zs])                          # [steps+1, B]
        up = (E[1:] - E[:-1] > 1e-6).any(0); mono += int(up.sum()); Ls += 4
        edrop.append(float((E[0] - E[-1]).mean()))
out["C_convergence_energy"] = {"last_step_move_over_first_step_move(median)": round(sorted(resid)[len(resid)//2], 3),
    "runs_where_report_energy_INCREASED_at_some_step": f"{mono}/{Ls}", "mean_energy_change_first_to_last": round(sum(edrop)/len(edrop), 3)}
# D. roll wraps: ends of the chain are coupled although the report's energy is an open chain
torch.manual_seed(5); mm = StructuralFoldingMemory(fold_steps=12).eval()
s = F.normalize(torch.randn(1, 16, 32), dim=-1); s2 = s.clone(); s2[:, 0] = F.normalize(torch.randn(32), dim=-1)
with torch.no_grad(): za, _ = mm(s, vo); zb, _ = mm(s2, vo)
out["D_roll_wrap"] = {"change_at_last_token_when_only_FIRST_token_changed": round(float((za[:, -1] - zb[:, -1]).norm()), 4),
                      "note": "nonzero partly via contact map and partly via periodic roll; see exp6_b for the isolating test"}
print(json.dumps(out, indent=1))
