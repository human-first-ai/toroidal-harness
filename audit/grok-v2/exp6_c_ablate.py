# [GROK AUDIT V2] Ablation: can any setting of fold_steps / tau_prune give the order-sensitivity the report needs (margin >= 0.15)?
import torch, json, math
import torch.nn.functional as F
from sfm import StructuralFoldingMemory
D, M = 32, 64
res = []
for steps in (0, 1, 3, 12, 48):
    for tau in (0.25, 0.5, 0.7):
        dist, rec = [], []
        for seed in range(4):
            torch.manual_seed(seed); m = StructuralFoldingMemory(fold_steps=steps, tau_prune=tau).eval()
            g = torch.Generator().manual_seed(seed); cb = F.normalize(torch.randn(M, D, generator=g), dim=-1)
            vo = F.normalize(torch.randn(1, 1, D, generator=g), dim=-1)
            L = 8; idx = torch.stack([torch.randperm(M, generator=g)[:L] for _ in range(300)]); s = cb[idx]
            sw = s.clone(); sw[:, [3, 4]] = s[:, [4, 3]]
            with torch.no_grad():
                a = m(s, vo.expand(300, 1, D))[1][:, 0]; b = m(sw, vo.expand(300, 1, D))[1][:, 0]
            dist.append(float((1 - (a * b).sum(-1)).mean()))
        res.append({"fold_steps": steps, "tau_prune": tau, "adjacent_swap_cos_distance(L=8)": float("%.2e" % (sum(dist) / 4))})
print(json.dumps(res))
