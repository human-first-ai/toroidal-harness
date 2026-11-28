# [GROK AUDIT V2] Parts E-H: collapse, order sensitivity vs mean pool, capacity vs L, recursion/forgetting, inversion.
import torch, json, math
import torch.nn.functional as F
from sfm import StructuralFoldingMemory, trace_fold
D, M = 32, 64
def codebook(seed): g = torch.Generator().manual_seed(seed); return F.normalize(torch.randn(M, D, generator=g), dim=-1)
def sample(cb, B, L, g):  # L distinct items per sequence
    idx = torch.stack([torch.randperm(M, generator=g)[:L] for _ in range(B)]); return idx, cb[idx]
def ridge(X, Y, lam=1e-2): return torch.linalg.solve(X.T @ X + lam * torch.eye(X.shape[1]), X.T @ Y)
def hrr_trace(tok, P):  # Plate 1995: bind each token to its position vector with circular convolution, sum
    fa = torch.fft.rfft(tok, dim=-1); fp = torch.fft.rfft(P[: tok.shape[1]], dim=-1)[None]
    return F.normalize(torch.fft.irfft(fa * fp, n=D, dim=-1).sum(1), dim=-1)
def encoders(seed):
    torch.manual_seed(seed); m = StructuralFoldingMemory().eval()
    vo = F.normalize(torch.randn(1, 1, D), dim=-1); g = torch.Generator().manual_seed(seed + 7)
    P = F.normalize(torch.randn(256, D, generator=g), dim=-1)
    def fold(s):
        with torch.no_grad(): return m(s, vo.expand(s.shape[0], 1, D))[1][:, 0]
    return {"fold(StructuralFoldingMemory)": fold, "mean-pool": lambda s: F.normalize(s.mean(1), dim=-1),
            "HRR(Plate 1995)": lambda s: hrr_trace(s, P)}, m, vo
out = {}
# E. collapse: do the folded tokens stay distinct?
res = []
for L in (8, 32):
    torch.manual_seed(1); m = StructuralFoldingMemory().eval(); cb = codebook(1); g = torch.Generator().manual_seed(1)
    _, s = sample(cb, 64, L, g); vo = F.normalize(torch.randn(1, 1, D), dim=-1).expand(64, 1, D)
    with torch.no_grad(): c, zs = trace_fold(m, s, vo)
    def pc(z): zz = z @ z.transpose(1, 2); return float(((zz.sum((1, 2)) - L) / (L * (L - 1))).mean())
    res.append({"L": L, "mean_pairwise_cos_before": round(pc(zs[0]), 3), "after_12_steps": round(pc(zs[-1]), 3)})
out["E_collapse"] = res
# F. order sensitivity (the report's own falsification test: margin >= 0.15 over naive mean-pool)
rows = []
for L in (4, 8, 16, 32, 64):
    ms = {"fold": [], "mean": []}
    for seed in range(5):
        enc, _, _ = encoders(seed); cb = codebook(seed); g = torch.Generator().manual_seed(seed)
        idx, s = sample(cb, 200, L, g)
        sw = s.clone(); j = torch.randint(0, L - 1, (200,), generator=g)
        for b in range(200): sw[b, [j[b], j[b] + 1]] = s[b, [j[b] + 1, j[b]]]   # swap two adjacent events
        for k, e in (("fold", enc["fold(StructuralFoldingMemory)"]), ("mean", enc["mean-pool"])):
            ms[k].append(float((1 - (e(s) * e(sw)).sum(-1)).mean()))
    rows.append({"L": L, "adjacent_swap_cos_distance_fold": float("%.3e" % (sum(ms["fold"]) / 5)), "mean_pool": float("%.3e" % (sum(ms["mean"]) / 5))})
out["F_order_sensitivity"] = rows
# order classification: was token A before token B? linear probe on v (A,B fixed pair at random positions)
rows = []
for L in (4, 8, 16, 32):
    acc = {"fold": [], "mean": [], "HRR": []}
    for seed in range(3):
        enc, _, _ = encoders(seed); cb = codebook(seed); g = torch.Generator().manual_seed(seed + 50)
        def make(N):
            idx, s = sample(cb, N, L, g); y = torch.randint(0, 2, (N,), generator=g).float()
            for b in range(N):
                p = torch.randperm(L, generator=g)[:2].sort().values; a, c2 = (p[0], p[1]) if y[b] == 1 else (p[1], p[0])
                s[b, a] = cb[0]; s[b, c2] = cb[1]
            return s, y
        tr, ytr = make(3000); te, yte = make(1500)
        for k, e in (("fold", enc["fold(StructuralFoldingMemory)"]), ("mean", enc["mean-pool"]), ("HRR", enc["HRR(Plate 1995)"])):
            Xtr, Xte = e(tr), e(te); w = ridge(torch.cat([Xtr, torch.ones(len(Xtr), 1)], 1), (ytr * 2 - 1)[:, None])
            pred = (torch.cat([Xte, torch.ones(len(Xte), 1)], 1) @ w)[:, 0] > 0; acc[k].append(float((pred.float() == yte).float().mean()))
    rows.append({"L": L, **{k: round(sum(v) / 3, 3) for k, v in acc.items()}})
out["F2_is_A_before_B_probe_accuracy(chance 0.5)"] = rows
# G. capacity: which of 64 items were in the sequence? precision@L from a trained linear readout
rows = []
for L in (1, 2, 4, 8, 16, 32):
    pr = {k: [] for k in ("fold(StructuralFoldingMemory)", "mean-pool", "HRR(Plate 1995)")}; first = {k: [] for k in pr}
    for seed in range(3):
        enc, _, _ = encoders(seed); cb = codebook(seed); g = torch.Generator().manual_seed(seed + 90)
        itr, tr = sample(cb, 5000, L, g); ite, te = sample(cb, 1500, L, g)
        Ytr = torch.zeros(5000, M).scatter_(1, itr, 1.0); Yte = torch.zeros(1500, M).scatter_(1, ite, 1.0)
        F0 = torch.zeros(5000, M).scatter_(1, itr[:, :1], 1.0)
        for k, e in enc.items():
            Xtr, Xte = e(tr), e(te); w = ridge(Xtr, Ytr); sc = Xte @ w
            top = sc.topk(L, dim=1).indices; hit = Yte.gather(1, top).mean(); pr[k].append(float(hit))
            w0 = ridge(Xtr, F0); first[k].append(float(((Xte @ w0).argmax(1) == ite[:, 0]).float().mean()))
    rows.append({"L": L, "chance_precision": round(L / M, 3), **{k: round(sum(v) / 3, 3) for k, v in pr.items()},
                 "first_token_top1_fold": round(sum(first['fold(StructuralFoldingMemory)']) / 3, 3), "first_token_top1_mean": round(sum(first['mean-pool']) / 3, 3)})
out["G_recall_precision_at_L(M=64 items,d=32)"] = rows
# H. recursion: chunk 1 folded, then n-1 more chunks (L=8 each) folded with v as the next origin; can chunk-1 members still be read out?
rows = []
for n in (1, 2, 3, 4, 6):
    pr = []
    for seed in range(3):
        torch.manual_seed(seed); m = StructuralFoldingMemory().eval(); cb = codebook(seed); g = torch.Generator().manual_seed(seed + 5); v0 = F.normalize(torch.randn(1, 1, D, generator=g), dim=-1)
        def run(N):
            i1, s1 = sample(cb, N, 8, g); v = v0.expand(N, 1, D)
            with torch.no_grad():
                v = m(s1, v)[1]
                for _ in range(n - 1): v = m(sample(cb, N, 8, g)[1], v)[1]
            return v[:, 0], i1
        Xtr, itr = run(4000); Xte, ite = run(1500)
        w = ridge(Xtr, torch.zeros(4000, M).scatter_(1, itr, 1.0)); top = (Xte @ w).topk(8, 1).indices
        pr.append(float(torch.zeros(1500, M).scatter_(1, ite, 1.0).gather(1, top).mean()))
    rows.append({"cycles_since_chunk": n, "precision@8": round(sum(pr) / 3, 3), "chance": 0.125})
out["H_forgetting_across_recursive_cycles"] = rows
print(json.dumps(out, indent=1))
