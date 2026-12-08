# SPDX-License-Identifier: MIT
# Contributor: Grok (Grokbot), 2026-12-08. Drift and equilibrium tests for protocols/drtp-v1:
# determinism, convergence across a kappa sweep, bounded drift over long runs, recovery after a
# perturbation, input sensitivity after long runs, lane isolation, and the v1.2 fixes.
# Run from protocols/drtp-v1:  python3 -m unittest discover -s tests -v
# The measured numbers are printed at the end (stderr) so CI logs carry them.
# None of these tests measures people.
import json
import pathlib
import sys
import unittest

import numpy as np

HERE = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
from drtp_node import ContinuousToroidalMirror as Mirror, export_dp_structural_pattern  # noqa: E402
from lanes import (LANES, LaneIsolationError, LaneNodes, PatternEnvelope, aggregate,  # noqa: E402
                   export_pattern, may_flow)

RESULTS = {}
KAPPAS = [0.201, 0.21, 0.225, 0.25, 0.3, 0.35, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0]


def tearDownModule():
    print("\nDRTP drift/equilibrium measurements: " + json.dumps(RESULTS, sort_keys=True), file=sys.stderr)


def reference_fixed_point(m, x, z0):
    """Iterate far past the stopping rule (tol 1e-13) for an independent reference."""
    z, _, ok = m.settle(x, z0=z0, max_steps=20000, tol=1e-13)
    assert ok
    return z


class DeterminismTests(unittest.TestCase):
    def test_same_seed_gives_bit_identical_weights_and_outputs(self):
        xs = np.random.default_rng(100).standard_normal((50, 8))
        a, b = Mirror(8, seed=7), Mirror(8, seed=7)
        self.assertTrue(np.array_equal(a.W, b.W) and np.array_equal(a.U, b.U))
        for x in xs:
            self.assertTrue(np.array_equal(a.forward(x[None]), b.forward(x[None])))
        self.assertTrue(np.array_equal(a.origin, b.origin))
        RESULTS["determinism_cycles_bit_identical"] = len(xs)

    def test_different_seed_gives_different_layer(self):
        self.assertFalse(np.array_equal(Mirror(8, seed=7).W, Mirror(8, seed=8).W))

    def test_seeded_pattern_export_repeats(self):
        v = np.arange(16.0)
        n1, _ = export_dp_structural_pattern(v, rng=np.random.default_rng(5))
        n2, _ = export_dp_structural_pattern(v, rng=np.random.default_rng(5))
        self.assertTrue(np.array_equal(n1, n2))


class KappaSweepTests(unittest.TestCase):
    def test_converges_within_tolerance_for_every_valid_kappa(self):
        rng = np.random.default_rng(101)
        steps, worst_err, cases = {}, 0.0, 0
        for k in KAPPAS:
            m = Mirror(8, kappa=k, seed=3)
            self.assertLess(m.lipschitz(), 1.0)
            most = 0
            for _ in range(40):
                x, z0 = rng.standard_normal(8), rng.uniform(-np.pi, np.pi, 8)
                z, n, ok = m.settle(x, z0=z0, tol=1e-6)
                with self.subTest(kappa=k):
                    self.assertTrue(ok)
                err = float(np.linalg.norm(z - reference_fixed_point(m, x, z0)))
                self.assertLess(err, 1e-6)
                worst_err, most, cases = max(worst_err, err), max(most, n), cases + 1
            steps[str(k)] = most
        RESULTS["kappa_sweep"] = {"kappas": len(KAPPAS), "cases": cases,
                                  "worst_error_vs_reference": worst_err, "max_steps_by_kappa": steps}

    def test_kappa_at_or_below_contraction_limit_is_refused(self):
        # With step 0.25 and ||W|| = 1, L = (1-k) * 1.25 < 1 needs k > 0.2.
        for k in (0.05, 0.1, 0.2):
            with self.subTest(kappa=k), self.assertRaises(ValueError):
                Mirror(8, kappa=k)


class LongRunDriftTests(unittest.TestCase):
    def test_10k_cycles_random_inputs_stay_bounded_and_finite(self):
        rng = np.random.default_rng(102)
        m = Mirror(8, seed=4)
        bound, worst_origin, worst_offset = m.origin_bound(), 0.0, 0.0
        for _ in range(10000):
            x = rng.standard_normal(8) * rng.choice([0.1, 1.0, 10.0, 1e6])
            z = m.forward(x[None])[0]
            self.assertTrue(np.all(np.isfinite(z)))
            worst_origin = max(worst_origin, float(np.max(np.abs(m.origin))))
            worst_offset = max(worst_offset, float(np.max(np.abs(z - m.origin))))
        self.assertTrue(np.all(np.isfinite(m.origin)))
        self.assertLessEqual(worst_origin, bound + 1e-9)
        RESULTS["long_run"] = {"cycles": 10000, "worst_abs_origin": worst_origin,
                               "origin_bound": bound, "worst_offset_from_origin": worst_offset,
                               "offset_bound": m.offset_bound()}

    def test_50k_cycles_persistent_input_no_ratchet(self):
        m = Mirror(8, seed=5)
        x = np.full(8, 3.0)
        snapshots = []
        for c in range(1, 50001):
            z, _, ok = m.settle(x, tol=1e-10)
            self.assertTrue(ok)
            m.update_origin(z)
            if c in (25000, 50000):
                snapshots.append(m.origin.copy())
        change = float(np.max(np.abs(snapshots[1] - snapshots[0])))
        self.assertLess(change, 1e-8)  # settled: no slow ratchet in the second 25k cycles
        self.assertLessEqual(float(np.max(np.abs(m.origin))), m.origin_bound() + 1e-9)
        RESULTS["persistent_input_50k_change_after_25k"] = change


class RecoveryTests(unittest.TestCase):
    def test_state_kick_returns_to_same_fixed_point(self):
        rng = np.random.default_rng(103)
        m = Mirror(8, seed=6)
        x = rng.standard_normal(8)
        z_star, _, _ = m.settle(x, tol=1e-12)
        worst = 0.0
        for size in (0.1, 1.0, 10.0, 1e3):
            kicked = z_star + rng.standard_normal(8) * size
            z, _, ok = m.settle(x, z0=kicked, tol=1e-12)
            self.assertTrue(ok)
            worst = max(worst, float(np.linalg.norm(z - z_star)))
        self.assertLess(worst, 1e-11)
        RESULTS["state_kick_worst_return_error"] = worst

    def test_origin_perturbation_decays_back_to_settled_origin(self):
        m = Mirror(8, seed=7)
        x = np.full(8, 0.5)
        def cycle():
            z, _, ok = m.settle(x, tol=1e-12)
            self.assertTrue(ok)
            m.update_origin(z)
        for _ in range(15000):
            cycle()
        settled = m.origin.copy()
        m.origin = settled + m.origin_bound()  # kick to the edge of the bound
        d0 = float(np.max(np.abs(m.origin - settled)))
        recovered_at, dists = None, {}
        for c in range(1, 15001):
            cycle()
            d = float(np.max(np.abs(m.origin - settled)))
            if c in (1000, 5000, 10000):
                dists[str(c)] = d
            if recovered_at is None and d < 1e-6 * d0:
                recovered_at = c
        self.assertIsNotNone(recovered_at)
        RESULTS["origin_recovery"] = {"kick": d0, "cycles_to_1e-6_of_kick": recovered_at,
                                      "distance_after": dists}


class InputSensitivityTests(unittest.TestCase):
    def test_distinct_inputs_still_distinct_after_long_run(self):
        rng = np.random.default_rng(104)
        m = Mirror(8, seed=8)
        for _ in range(5000):
            m.forward(rng.standard_normal((1, 8)))
        smallest_ratio, pairs = np.inf, 0
        for gap in (1e-4, 1e-2, 1.0):
            for _ in range(100):
                x1 = rng.standard_normal(8)
                x2 = x1 + rng.standard_normal(8) * gap
                z1, _, _ = m.settle(x1, tol=1e-12)
                z2, _, _ = m.settle(x2, tol=1e-12)
                d_in, d_out = np.linalg.norm(x1 - x2), np.linalg.norm(z1 - z2)
                self.assertGreater(d_out, 0.0)
                self.assertLessEqual(d_out, m.input_sensitivity_bound() * d_in + 1e-10)
                smallest_ratio, pairs = min(smallest_ratio, d_out / d_in), pairs + 1
        RESULTS["input_sensitivity_after_5k"] = {"pairs": pairs, "min_out_over_in": smallest_ratio,
                                                 "bound": m.input_sensitivity_bound()}


class LaneIsolationTests(unittest.TestCase):
    def test_lanes_match_the_schema(self):
        schema = json.loads((HERE / "drtp-node.schema.json").read_text())
        self.assertEqual(tuple(schema["properties"]["domain_lane"]["enum"]), LANES)

    def test_community_service_and_care_referral_never_flow_into_each_other(self):
        for a, b in (("community_service", "care_referral"), ("care_referral", "community_service")):
            for noised in (False, True):
                self.assertFalse(may_flow(a, b, noised))
                with self.assertRaises(LaneIsolationError):
                    aggregate([PatternEnvelope(a, (0.0,), noised)], b)

    def test_flow_policy_table(self):
        allowed = []
        for src in LANES:
            for dst in LANES:
                for noised in (False, True):
                    if may_flow(src, dst, noised):
                        allowed.append((src, dst, noised))
                        self.assertTrue(src == dst or (dst == "open_research" and noised))
        RESULTS["lane_flows_allowed_of_32"] = len(allowed)
        self.assertEqual(len(allowed), 4 * 2 + 3)  # same lane (noised or not), or noised to commons

    def test_un_noised_or_weakly_noised_patterns_stay_home(self):
        rng = np.random.default_rng(105)
        weak = export_pattern("care_referral", np.ones(4), noise_multiplier=0.5, rng=rng)
        self.assertFalse(weak.dp_noised)
        with self.assertRaises(LaneIsolationError):
            aggregate([weak], "open_research")
        strong = export_pattern("care_referral", np.ones(4), noise_multiplier=1.2, rng=rng)
        self.assertTrue(strong.dp_noised)
        self.assertEqual(aggregate([strong], "open_research").shape, (4,))

    def test_one_bad_pattern_refuses_the_whole_batch(self):
        rng = np.random.default_rng(106)
        good = [export_pattern("community_service", np.ones(4), rng=rng) for _ in range(5)]
        bad = export_pattern("care_referral", np.ones(4), rng=rng)
        with self.assertRaises(LaneIsolationError):
            aggregate(good + [bad], "community_service")

    def test_envelopes_are_immutable_and_lanes_checked(self):
        e = export_pattern("community_service", np.ones(3), rng=np.random.default_rng(1))
        with self.assertRaises(Exception):
            e.lane = "care_referral"
        with self.assertRaises(LaneIsolationError):
            PatternEnvelope("fellowship_service", (0.0,), True)

    def test_work_in_one_lane_never_moves_another_lanes_state(self):
        nodes = LaneNodes(8, seed=20)
        before = {lane: nodes.origin(lane) for lane in LANES}
        weights = {lane: nodes.layers[lane].W.copy() for lane in LANES}
        rng = np.random.default_rng(107)
        for _ in range(10000):
            nodes.forward("community_service", rng.standard_normal((1, 8)) * 5)
        self.assertGreater(np.max(np.abs(nodes.origin("community_service"))), 0.0)
        for lane in ("personal_edge", "care_referral", "open_research"):
            self.assertTrue(np.array_equal(nodes.origin(lane), before[lane]))
            self.assertTrue(np.array_equal(nodes.layers[lane].W, weights[lane]))
        self.assertFalse(np.array_equal(nodes.layers["community_service"].W,
                                        nodes.layers["care_referral"].W))
        RESULTS["lane_isolation_cycles"] = 10000


class V12FixTests(unittest.TestCase):
    def test_non_finite_input_refused_and_origin_untouched(self):
        m = Mirror(8, seed=9)
        m.forward(np.ones((1, 8)))
        o = m.origin.copy()
        for bad in (np.nan, np.inf, -np.inf):
            x = np.zeros(8)
            x[0] = bad
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                m.forward(x[None])
            self.assertTrue(np.array_equal(m.origin, o))
        with self.assertRaises(ValueError):
            m.settle(np.zeros(8), z0=np.full(8, np.nan))
        with self.assertRaises(ValueError):
            m.update_origin(np.full((2, 8), np.nan))

    def test_forward_refuses_to_update_origin_from_unsettled_state(self):
        m = Mirror(8, kappa=0.21, seed=10)
        o = m.origin.copy()
        with self.assertRaises(RuntimeError):
            m.forward(np.ones((1, 8)) * 3, max_steps=3)
        self.assertTrue(np.array_equal(m.origin, o))


if __name__ == "__main__":
    unittest.main()
