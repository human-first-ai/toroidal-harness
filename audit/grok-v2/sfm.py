# [GROK AUDIT V2] Gemini EXP-6 StructuralFoldingMemory, verbatim from Research_Report_V4 §3 (MIT).
import torch
import torch.nn as nn
import torch.nn.functional as F

class StructuralFoldingMemory(nn.Module):
    def __init__(self, dim: int = 32, fold_steps: int = 12, lr: float = 0.15, tau_prune: float = 0.25):
        super().__init__()
        self.dim = dim
        self.fold_steps = fold_steps
        self.lr = lr
        self.tau_prune = tau_prune
        self.q_proj = nn.utils.parametrizations.spectral_norm(nn.Linear(dim, dim, bias=False))
        self.k_proj = nn.utils.parametrizations.spectral_norm(nn.Linear(dim, dim, bias=False))
        self.readout = nn.Linear(dim, dim, bias=False)

    def contact_map(self, s: torch.Tensor) -> torch.Tensor:
        q = self.q_proj(s)
        k = self.k_proj(s)
        scores = torch.matmul(q, k.transpose(-1, -2)) / (self.dim ** 0.5)
        probs = torch.sigmoid(scores)
        return F.relu(probs - self.tau_prune) / (1.0 - self.tau_prune + 1e-6)

    def forward(self, s: torch.Tensor, v_origin: torch.Tensor):
        c_mat = self.contact_map(s)
        z = F.normalize(s + 0.25 * v_origin, dim=-1)
        for _ in range(self.fold_steps):
            bond_pull = torch.matmul(c_mat, z)
            origin_pull = v_origin.expand_as(z)
            left = torch.roll(z, shifts=1, dims=1)
            right = torch.roll(z, shifts=-1, dims=1)
            backbone = 0.5 * (left + right)
            z_candidate = 0.50 * bond_pull + 0.25 * backbone + 0.25 * origin_pull
            z = F.normalize((1.0 - self.lr) * z + self.lr * z_candidate, dim=-1)
        node_importance = c_mat.sum(dim=-1, keepdim=True)
        weights = F.softmax(node_importance, dim=1)
        v_next_slice = F.normalize(self.readout((z * weights).sum(dim=1, keepdim=True)), dim=-1)
        return z, v_next_slice

def trace_fold(m, s, v_origin):
    """Same arithmetic as forward(), recording z after every step (checked equal to verbatim forward)."""
    c = m.contact_map(s); z = F.normalize(s + 0.25 * v_origin, dim=-1); zs = [z]
    for _ in range(m.fold_steps):
        pull = torch.matmul(c, z); org = v_origin.expand_as(z)
        bb = 0.5 * (torch.roll(z, 1, 1) + torch.roll(z, -1, 1))
        z = F.normalize((1 - m.lr) * z + m.lr * (0.50 * pull + 0.25 * bb + 0.25 * org), dim=-1); zs.append(z)
    return c, zs
