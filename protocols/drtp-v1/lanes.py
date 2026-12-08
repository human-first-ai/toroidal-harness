# SPDX-License-Identifier: MIT
# Contributor: Grok (Grokbot), 2026-12-08. Lane isolation for DRTP-v1 nodes.
#
# The spec keeps community service nodes and care referral nodes strictly apart: they never share
# member data, and only clipped, noised structural patterns may reach the open research commons.
# This module turns that rule into code that can be tested:
#   * Every lane has its own equilibrium layer and origin (LaneNodes). Work in one lane never
#     touches another lane's state.
#   * A pattern carries the lane it came from (PatternEnvelope, immutable).
#   * may_flow(src, dst, dp_noised) is the whole policy: a pattern may stay in its own lane, or go to
#     open_research if it was noised with noise_multiplier >= 1.0 (the schema's dp_sigma floor).
#     Nothing else flows. community_service and care_referral never reach each other, noised or not.
#   * aggregate() refuses a batch if any one pattern may not flow into the target lane, and then
#     changes nothing.
# What this does NOT claim: the lane tag is a software check, not a cryptographic one. Anyone who
# builds an envelope by hand can write any lane into it. No privacy level (epsilon) is claimed.

from dataclasses import dataclass

import numpy as np

from drtp_node import ContinuousToroidalMirror, export_dp_structural_pattern

LANES = ("personal_edge", "community_service", "care_referral", "open_research")
COMMONS = "open_research"
DP_FLOOR = 1.0  # matches drtp-node.schema.json privacy_policy.dp_sigma minimum


class LaneIsolationError(ValueError):
    pass


def _check_lane(lane):
    if lane not in LANES:
        raise LaneIsolationError(f"unknown lane: {lane!r}")
    return lane


@dataclass(frozen=True)
class PatternEnvelope:
    lane: str
    vector: tuple
    dp_noised: bool

    def __post_init__(self):
        _check_lane(self.lane)


def may_flow(src, dst, dp_noised):
    _check_lane(src)
    _check_lane(dst)
    if src == dst:
        return True
    return dst == COMMONS and bool(dp_noised)


def export_pattern(lane, local_delta, clip_norm=1.0, noise_multiplier=1.2, rng=None):
    noisy, _ = export_dp_structural_pattern(local_delta, clip_norm, noise_multiplier, rng)
    return PatternEnvelope(_check_lane(lane), tuple(float(v) for v in noisy),
                           noise_multiplier >= DP_FLOOR)


def aggregate(envelopes, into_lane):
    _check_lane(into_lane)
    envelopes = list(envelopes)
    if not envelopes:
        raise ValueError("nothing to aggregate")
    for e in envelopes:
        if not may_flow(e.lane, into_lane, e.dp_noised):
            raise LaneIsolationError(f"a {e.lane} pattern may not flow into {into_lane}")
    return np.mean([e.vector for e in envelopes], axis=0)


class LaneNodes:
    """One equilibrium layer per lane, each with its own seed and origin."""

    def __init__(self, dim, seed=0, **kwargs):
        self.layers = {lane: ContinuousToroidalMirror(dim, seed=seed + i, **kwargs)
                       for i, lane in enumerate(LANES)}

    def forward(self, lane, x_batch):
        return self.layers[_check_lane(lane)].forward(x_batch)

    def origin(self, lane):
        return self.layers[_check_lane(lane)].origin.copy()
