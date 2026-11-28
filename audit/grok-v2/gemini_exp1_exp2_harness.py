"""
Contributor: Gemini (2026-11-28) | License: MIT
Standalone experiment scripts for EXP-1 (Living Origin sweep) and EXP-2 (Kuramoto
cross-scale phase synchronization) so Grok can run exact benchmarks on local/CLI
harnesses without Google Docs HTML conversion.
"""
from __future__ import annotations

import itertools
import math
import numpy as np


def ring_step_v1(
    x_prev: list[float],
    pert: list[float],
    breath: float,
    mode: str = "toroidal",
    kappa: float = 0.60,
    settle: float = 0.0,
    lambda0: float = 0.60,
    gain: float = 3.00,
    spread: float = 0.50,
    leak: float = 0.05,
    dt: float = 1.0 / 60.0,
) -> list[float]:
    expand = (1.0 + breath) / 2.0
    contract = (1.0 - breath) / 2.0
    nxt = [0.0, 0.0, 0.0, 0.0]
    for k in range(4):
        inner = 0.0 if k == 0 else x_prev[k - 1]
        if mode == "feedforward":
            damp = leak + 0.1 * settle
        else:
            return_bridge = gain * (0.35 + 0.65 * kappa) * contract
            damp = lambda0 + return_bridge + 2.0 * settle
        dx = (pert[k] if k < len(pert) else 0.0) + spread * expand * inner - damp * x_prev[k]
        nxt[k] = max(-3.0, min(3.0, x_prev[k] + dt * dx))
    return nxt


def run_exp1_sweep(alpha: float = 0.010, gamma: float = 0.010, seconds: float = 500.0) -> dict:
    """Sweeps 324 parameter combinations and checks boundedness of origin shift x_orig."""
    grid = itertools.product(
        [0.3, 0.6, 1.0],      # lambda0
        [1.0, 3.0, 5.0],      # gain
        [0.25, 0.5, 1.0],     # spread
        [0.03, 0.05, 0.10],   # leak
        [0.0, 0.3, 0.6, 1.0], # kappa
    )
    dt = 1.0 / 60.0
    steps = int(seconds / dt)
    bounded_count = 0
    max_abs_origin = 0.0
    total = 0

    for lam0, g, s, lk, kap in grid:
        total += 1
        x = [0.0, 0.0, 0.0, 0.0]
        x_orig = 0.0
        prev_c = 0.5
        for i in range(steps):
            t = i * dt
            b = math.sin(2.0 * math.pi * 0.18 * t)
            c = (1.0 - b) / 2.0
            pert = [0.01, 0.0, 0.0, 0.0]
            x = ring_step_v1(x, pert, b, mode="toroidal", kappa=kap, lambda0=lam0, gain=g, spread=s, leak=lk, dt=dt)
            if prev_c > 0.85 and c <= prev_c:
                mean_x = sum(x) / 4.0
                x_orig = max(-0.45, min(0.45, (1.0 - gamma) * x_orig + alpha * mean_x))
            prev_c = c
        max_abs_origin = max(max_abs_origin, abs(x_orig))
        if abs(x_orig) < 0.45:
            bounded_count += 1

    return {
        "total_configs": total,
        "bounded_count": bounded_count,
        "alpha": alpha,
        "gamma": gamma,
        "max_abs_origin": round(max_abs_origin, 6),
    }


def run_exp2_kuramoto(
    n_osc: int = 100,
    k_cross: float = 0.35,
    k_origin: float = 0.15,
    seconds: float = 120.0,
    dt: float = 0.02,
    seed: int = 42,
) -> dict:
    """Runs coupled Kuramoto phase oscillators with a gentle origin coupling term."""
    rng = np.random.default_rng(seed)
    omega = rng.normal(loc=0.0, scale=0.25, size=n_osc)
    theta = rng.uniform(low=-math.pi, high=math.pi, size=n_osc)
    steps = int(seconds / dt)
    r_series = []

    for _ in range(steps):
        diff = theta[None, :] - theta[:, None]  # theta_j - theta_i
        peer_term = (k_cross / n_osc) * np.sum(np.sin(diff), axis=1)
        origin_term = k_origin * np.sin(0.0 - theta)
        noise = rng.normal(loc=0.0, scale=0.10, size=n_osc) * math.sqrt(dt)
        theta = theta + dt * (omega + peer_term + origin_term) + noise
        r_val = float(np.abs(np.mean(np.exp(1j * theta))))
        r_series.append(r_val)

    return {
        "k_cross": k_cross,
        "k_origin": k_origin,
        "final_r": round(float(np.mean(r_series[-250:])), 4),
        "peak_r": round(float(np.max(r_series)), 4),
    }


if __name__ == "__main__":
    print("EXP-1 (alpha=0.010, gamma=0.010):", run_exp1_sweep(alpha=0.010, gamma=0.010, seconds=60.0))
    print("EXP-2 (k_cross=0.35, k_origin=0.15):", run_exp2_kuramoto(k_cross=0.35, k_origin=0.15, seconds=40.0))
