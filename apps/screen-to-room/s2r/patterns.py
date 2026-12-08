# SPDX-License-Identifier: MIT
# Contributor: Grok (Grokbot). Optional structural-pattern export. Turns the local store into a
# few shares (fractions of plans by status and by kind), clips and noises them with the DRTP
# export function, and writes the result to a local file. Nothing is sent anywhere. No titles,
# places, notes, dates or ids leave the store. No privacy level (epsilon) is claimed.
import json

import numpy as np

from . import paths  # noqa: F401  (puts the protocol on sys.path)
from drtp_node import export_dp_structural_pattern

FIELDS = ["share_happened", "share_not_this_time", "share_still_planned", "share_in_person",
          "share_with_reflection"]


def structural_vector(data):
    plans = data["plans"]
    n = len(plans)
    if n == 0:
        return np.zeros(len(FIELDS))
    reflected = {r["plan_id"] for r in data["reflections"]}
    return np.array([
        sum(p["status"] == "happened" for p in plans) / n,
        sum(p["status"] == "not_this_time" for p in plans) / n,
        sum(p["status"] == "planned" for p in plans) / n,
        sum(p["offline_step"] == "in_person" for p in plans) / n,
        sum(p["id"] in reflected for p in plans) / n,
    ])


def export(data, manifest, clip_norm=1.0, rng=None):
    sigma = float(manifest["privacy_policy"]["dp_sigma"])
    noisy, _ = export_dp_structural_pattern(structural_vector(data), clip_norm=clip_norm,
                                            noise_multiplier=sigma, rng=rng)
    return {
        "format": "screen-to-room/structural-pattern/v0",
        "note": "Clipped and noised shares only. Written locally; never uploaded. No epsilon is claimed.",
        "clip_norm": clip_norm,
        "noise_multiplier": sigma,
        "fields": dict(zip(FIELDS, [round(float(v), 4) for v in noisy])),
    }


def write_export(data, manifest, out_path, rng=None):
    payload = export(data, manifest, rng=rng)
    out_path.write_text(json.dumps(payload, indent=2))
    return payload
