# SPDX-License-Identifier: MIT
# Contributor: Grok (Grokbot), 2026-12-07. Reference implementation of the DRTP-v1 equilibrium
# layer, origin update and structural-pattern export, ported from the DRTP-v1 spec (Gemini,
# 2026-12-07) to NumPy so every property below can be checked exactly, without PyTorch.
#
# What this file claims (each item is checked in tests/test_drtp.py):
#   * The weight matrix is normalised to spectral norm exactly 1 (SVD, not power iteration).
#   * One equilibrium step, z <- (1-kappa)(z + step*tanh(W[cos z; sin z] + U x)) + kappa*o,
#     is a contraction in z with Lipschitz constant
#         L = (1 - kappa) * (1 + step * ||W||_2)
#     in the Euclidean norm, because the embedding theta -> (cos theta, sin theta) has a Jacobian
#     of norm exactly 1 and |tanh'| <= 1. The spec's defaults give L = 0.65 * 1.25 = 0.8125 < 1.
#     The constructor refuses settings with L >= 1.
#   * Consequently, for a given input x, origin and W there is exactly one fixed point z*(x),
#     and every starting point converges to it geometrically (Banach fixed-point theorem).
#   * The input shapes the fixed point (v1.1 fix): U has full column rank, so distinct inputs
#     give distinct fixed points (tanh is injective), and
#         |z*(x1) - z*(x2)| <= (1-kappa) * step * ||U||_2 / (1 - L) * |x1 - x2|.
#     In v1.0 (the spec), the input was only the starting point, so every input settled to
#     the same point.
#   * settle() stops only when the a-posteriori bound L/(1-L) * |z_k - z_{k-1}| < tol, which
#     guarantees |z_k - z*| < tol. The default step budget (500) covers the spec's kappa = 0.35;
#     the spec's 24-step default converged for only 19 of 200 random starts there.
#   * At that fixed point, |z* - origin|_inf <= step * (1 - kappa) / kappa.
#   * With alpha < gamma (strictly; for example alpha = 0.008, gamma = 0.012) the origin stays within alpha * B / (gamma - alpha) of zero, where
#     B = step * (1 - kappa) / kappa, for any number of cycles. alpha >= gamma is refused.
#   * v1.2 (2026-12-08): non-finite inputs, starting points and origin batches are refused. In v1.1
#     a single NaN input made the origin NaN for every later cycle. forward() now raises if any
#     input fails to settle within its step budget, instead of updating the origin from an
#     unsettled point.
# What this file does NOT claim: anything about people, sycophancy, drift in language models,
# or privacy levels. See README.md for open hypotheses.

import numpy as np


class ContinuousToroidalMirror:
    """Equilibrium layer on angle coordinates with a bounded, slowly updated origin."""

    def __init__(self, dim, kappa=0.35, alpha=0.008, gamma=0.012, step=0.25, seed=0,
                 input_dim=None, allow_unsafe=False):
        if dim < 1:
            raise ValueError("dim must be >= 1")
        if not 0.0 < kappa <= 1.0:
            raise ValueError("kappa must be in (0, 1]")
        if not (0.0 <= alpha and 0.0 < gamma <= 1.0):
            raise ValueError("need alpha >= 0 and 0 < gamma <= 1")
        if alpha >= gamma and not allow_unsafe:
            # alpha == gamma is neutral (integrates any persistent offset); alpha > gamma grows.
            raise ValueError("origin stability requires alpha < gamma (strict)")
        self.dim, self.kappa, self.alpha, self.gamma, self.step = dim, kappa, alpha, gamma, step
        rng = np.random.default_rng(seed)
        w = rng.standard_normal((dim, 2 * dim))
        self.W = w / np.linalg.svd(w, compute_uv=False)[0]  # exact spectral norm 1
        self.input_dim = dim if input_dim is None else int(input_dim)
        if not 1 <= self.input_dim <= dim:
            raise ValueError("input_dim must be between 1 and dim (U needs full column rank)")
        # U: orthonormal columns (full column rank, ||U||_2 = 1), so U x1 != U x2 when x1 != x2.
        q, _ = np.linalg.qr(rng.standard_normal((dim, self.input_dim)))
        self.U = q[:, : self.input_dim]
        self.origin = np.zeros(dim)
        if self.lipschitz() >= 1.0 and not allow_unsafe:
            raise ValueError("step map is not a contraction: (1-kappa)*(1+step*||W||) >= 1")

    # ---- analytic constants -------------------------------------------------------------
    def spectral_norm(self):
        return float(np.linalg.svd(self.W, compute_uv=False)[0])

    def lipschitz(self):
        return (1.0 - self.kappa) * (1.0 + self.step * self.spectral_norm())

    def offset_bound(self):
        """Bound on |z* - origin|_inf at the fixed point."""
        return self.step * (1.0 - self.kappa) / self.kappa

    def input_sensitivity_bound(self):
        """Bound on |z*(x1) - z*(x2)| / |x1 - x2| (Euclidean)."""
        u = float(np.linalg.svd(self.U, compute_uv=False)[0])
        return (1.0 - self.kappa) * self.step * u / (1.0 - self.lipschitz())

    def origin_bound(self):
        """Bound on |origin|_inf for alpha < gamma, starting from origin = 0."""
        return self.alpha * self.offset_bound() / (self.gamma - self.alpha)

    # ---- dynamics ----------------------------------------------------------------------
    @staticmethod
    def _to_circle(theta):
        return np.concatenate([np.cos(theta), np.sin(theta)], axis=-1)

    def _drive(self, x):
        if x is None:
            return np.zeros(self.dim)
        x = np.asarray(x, dtype=float)
        if x.shape != (self.input_dim,):
            raise ValueError(f"input must have shape ({self.input_dim},)")
        if not np.all(np.isfinite(x)):
            raise ValueError("input must be finite (no NaN or infinity)")
        return self.U @ x

    def step_map(self, z, x=None, origin=None):
        o = self.origin if origin is None else origin
        delta = np.tanh(self._to_circle(z) @ self.W.T + self._drive(x))
        return (1.0 - self.kappa) * (z + self.step * delta) + self.kappa * o

    def settle(self, x=None, z0=None, max_steps=500, tol=1e-6):
        """Find the fixed point for input x, starting from z0 (default: the origin).
        Stops when the guaranteed error bound L/(1-L)*|z_k - z_{k-1}|_2 < tol.
        Returns (z, steps_taken, converged)."""
        L = self.lipschitz()
        z = self.origin.copy() if z0 is None else np.array(z0, dtype=float)
        if z.shape != (self.dim,) or not np.all(np.isfinite(z)):
            raise ValueError(f"starting point must be a finite vector of shape ({self.dim},)")
        for k in range(1, max_steps + 1):
            z_new = self.step_map(z, x)
            if L / (1.0 - L) * np.linalg.norm(z_new - z) < tol:
                return z_new, k, True
            z = z_new
        return z, max_steps, False

    def update_origin(self, z_batch):
        """Once-per-cycle origin update: o <- (1 - gamma) o + alpha * mean(z)."""
        z_batch = np.atleast_2d(np.asarray(z_batch, dtype=float))
        if z_batch.shape[1] != self.dim or not np.all(np.isfinite(z_batch)):
            raise ValueError("origin update needs finite states of the layer's dimension")
        m = z_batch.mean(axis=0)
        self.origin = (1.0 - self.gamma) * self.origin + self.alpha * m
        return self.origin

    def forward(self, x_batch, max_steps=500, tol=1e-6):
        x_batch = np.atleast_2d(x_batch)
        results = [self.settle(x, max_steps=max_steps, tol=tol) for x in x_batch]
        if not all(ok for _, _, ok in results):
            raise RuntimeError("an input did not settle within max_steps; origin left unchanged")
        out = np.stack([z for z, _, _ in results])
        self.update_origin(out)
        return out


def export_dp_structural_pattern(local_delta, clip_norm=1.0, noise_multiplier=1.2, rng=None):
    """Clip a structural update to L2 norm <= clip_norm, then add N(0, (clip_norm*noise_multiplier)^2)
    noise per coordinate (the Gaussian mechanism). Returns (noisy, clipped).
    No privacy level (epsilon) is claimed here; it depends on rounds, sampling and accounting."""
    if clip_norm <= 0 or noise_multiplier < 0:
        raise ValueError("clip_norm must be > 0 and noise_multiplier >= 0")
    rng = np.random.default_rng() if rng is None else rng
    v = np.asarray(local_delta, dtype=float)
    norm = max(float(np.linalg.norm(v)), 1e-12)
    clipped = v * min(1.0, clip_norm / norm)
    noisy = clipped + rng.standard_normal(v.shape) * (clip_norm * noise_multiplier)
    return noisy, clipped
