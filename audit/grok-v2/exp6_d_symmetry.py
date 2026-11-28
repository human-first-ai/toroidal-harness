# [GROK AUDIT V2] Exact symmetry test: is v_next invariant to circular shift and time-reversal of the history?
import torch, json
import torch.nn.functional as F
from sfm import StructuralFoldingMemory
out = []
for L in (8, 32):
    d = {"rot": [], "rev": [], "random_perm": [], "replace_one_token": []}
    for seed in range(10):
        torch.manual_seed(seed); m = StructuralFoldingMemory().eval(); vo = F.normalize(torch.randn(1, 1, 32), dim=-1).expand(50, 1, 32)
        s = F.normalize(torch.randn(50, L, 32), dim=-1)
        def v(x):
            with torch.no_grad(): return m(x, vo)[1][:, 0]
        base = v(s); dist = lambda a: float((1 - (a * base).sum(-1)).mean())
        d["rot"].append(dist(v(torch.roll(s, 3, 1)))); d["rev"].append(dist(v(s.flip(1))))
        d["random_perm"].append(dist(v(s[:, torch.randperm(L)])))
        s2 = s.clone(); s2[:, L // 2] = F.normalize(torch.randn(50, 32), dim=-1); d["replace_one_token"].append(dist(v(s2)))
    out.append({"L": L, **{k: float("%.2e" % (sum(x) / len(x))) for k, x in d.items()}})
print(json.dumps(out, indent=1))
