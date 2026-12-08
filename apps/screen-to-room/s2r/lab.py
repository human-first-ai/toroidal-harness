# SPDX-License-Identifier: MIT
# Contributor: Grok (Grokbot). A short, honest look at the DRTP-v1.1 equilibrium layer: the
# contraction constant, and how two different inputs settle to two different points.
# It is a property demo of the math only; the planner does not depend on it.
import numpy as np

from . import paths  # noqa: F401
from drtp_node import ContinuousToroidalMirror


def run(seed=7):
    m = ContinuousToroidalMirror(8, input_dim=4, seed=seed)
    x1 = np.array([1.0, 0.0, 0.0, 0.0])
    x2 = np.array([0.0, 1.0, 0.0, 0.0])
    z1, k1, ok1 = m.settle(x1)
    z2, k2, ok2 = m.settle(x2)
    z1b, _, _ = m.settle(x1, z0=np.full(8, 3.0))
    return {
        "lipschitz_L": round(m.lipschitz(), 4),
        "input_sensitivity_bound": round(m.input_sensitivity_bound(), 4),
        "x1_steps": k1, "x1_converged": ok1,
        "x2_steps": k2, "x2_converged": ok2,
        "distance_between_fixed_points": round(float(np.linalg.norm(z1 - z2)), 4),
        "bound_on_that_distance": round(m.input_sensitivity_bound() * float(np.linalg.norm(x1 - x2)), 4),
        "same_input_other_start_distance": float(f"{np.linalg.norm(z1 - z1b):.1e}"),
    }
