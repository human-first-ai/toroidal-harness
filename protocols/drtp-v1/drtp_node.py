# SPDX-License-Identifier: MIT
# Contributor: Grok (Grokbot), 2026-12-07. Reference implementation of the DRTP-v1 equilibrium
# layer, origin update and structural-pattern export, ported from the DRTP-v1 spec (Gemini,
# 2026-12-07) to NumPy so every property below can be checked exactly, without PyTorch.
#
# What this file claims (each item is checked in tests/test_drtp.py):
#   * The weight matrix is normalised to spectral norm exactly 1 (SVD, not power iteration).
#   * One equilibrium step is a contraction with Lipschitz constant
#         L = (1 - kappa) * (1 + step * ||W||_2)
#     in the Euclidean norm, because the embedding theta -> (cos theta, sin theta) has a Jacobian
#     of norm exactly 1 and |tanh'| <= 1. The spec's defaults give L = 0.65 * 1.25 = 0.8125 < 1.
#     The constructor refuses settings with L >= 1.
#   * Consequently there is exactly one fixed point for a given origin and W, and every
#     input converges to it geometrically (Banach fixed-point theorem).
#   * At that fixed point, |z* - origin|_inf <= step * (1 - kappa) / kappa.
#   * With alpha < gamma the origin stays within alpha * B / (gamma - alpha) of zero, where
#     B = step * (1 - kappa) / kappa, for any number of cycles. alpha >= gamma is refused.
# What this file does NOT claim: anything about people, sycophancy, drift in language models,
# or privacy levels. See README.md for open hypotheses.

import numpy as np


class ContinuousToroidalMirror:
    """Equilibrium layer on angle coordinates with a bounded, slowly updated origin."""

    def __init__(self, dim, kappa=0.35, alpha=0.008, gamma=0.012, step=0.25, seed=0,
                 allow_unsafe=False):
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

    def origin_bound(self):
        """Bound on |origin|_inf for alpha < gamma, starting from origin = 0."""
        return self.alpha * self.offset_bound() / (self.gamma - self.alpha)

    # ---- dynamics ----------------------------------------------------------------------
    @staticmethod
    def _to_circle(theta):
        return np.concatenate([np.cos(theta), np.sin(theta)], axis=-1)

    def step_map(self, z, origin=None):
        o = self.origin if origin is None else origin
        delta = np.tanh(self._to_circle(z) @ self.W.T)
        return (1.0 - self.kappa) * (z + self.step * delta) + self.kappa * o

    def settle(self, theta, max_steps=24, tol=1e-4):
        """Iterate the step map. Returns (z, steps_taken, converged)."""
        z = np.array(theta, dtype=float)
        for k in range(1, max_steps + 1):
            z_new = self.step_map(z)
            if np.max(np.abs(z_new - z)) < tol:
                return z_new, k, True
            z = z_new
        return z, max_steps, False

    def update_origin(self, z_batch):
        """Once-per-cycle origin update: o <- (1 - gamma) o + alpha * mean(z)."""
        m = np.atleast_2d(z_batch).mean(axis=0)
        self.origin = (1.0 - self.gamma) * self.origin + self.alpha * m
        return self.origin

    def forward(self, theta_batch, max_steps=24, tol=1e-4):
        theta_batch = np.atleast_2d(theta_batch)
        out = np.stack([self.settle(t, max_steps, tol)[0] for t in theta_batch])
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
