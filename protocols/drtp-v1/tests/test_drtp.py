# SPDX-License-Identifier: MIT
# Contributor: Grok (Grokbot), 2026-12-07. Tests for protocols/drtp-v1.
# Run from protocols/drtp-v1:  python3 -m unittest discover -s tests -v
# Every test checks one concrete, defined property. None of them measures people.
import json
import pathlib
import sys
import unittest

import numpy as np
from jsonschema import Draft202012Validator

HERE = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
from drtp_node import ContinuousToroidalMirror, export_dp_structural_pattern  # noqa: E402
from validate_manifest import errors_for, load_validator  # noqa: E402


class SchemaTests(unittest.TestCase):
    def setUp(self):
        self.v = load_validator()

    def test_schema_is_valid_draft_2020_12(self):
        Draft202012Validator.check_schema(json.loads((HERE / "drtp-node.schema.json").read_text()))

    def test_examples_pass(self):
        files = sorted((HERE / "examples").glob("*.json"))
        self.assertEqual(len(files), 3)
        for f in files:
            with self.subTest(f=f.name):
                self.assertEqual(errors_for(json.loads(f.read_text()), self.v), [])

    def test_bad_fixtures_fail_for_the_named_reason(self):
        expect = {
            "bad-scoring-enabled.json": "scoring_or_ranking_enabled",
            "bad-scoring-missing.json": "scoring_or_ranking_enabled",
            "bad-raw-text-uploaded.json": "raw_text_retention",
            "bad-dp-sigma-low.json": "dp_sigma",
            "bad-ttl-too-long.json": "transient_contact_ttl_seconds",
            "bad-extra-identity-field.json": "member_names",
            "bad-node-id-format.json": "node_id",
            "bad-unknown-lane.json": "domain_lane",
            "bad-community-ttl-nonzero.json": "transient_contact_ttl_seconds",
        }
        found = {p.name for p in (HERE / "fixtures").glob("bad-*.json")}
        self.assertEqual(found, set(expect))
        for name, field in expect.items():
            with self.subTest(fixture=name):
                errs = errors_for(json.loads((HERE / "fixtures" / name).read_text()), self.v)
                self.assertTrue(errs, f"{name} should fail")
                self.assertTrue(any(field in e for e in errs), errs)

    def test_original_spec_schema_had_two_gaps_this_one_closes(self):
        # Documents why the schema changed: the spec's version accepts a manifest that omits
        # the no-scoring flag, and one that adds an identity field.
        orig = Draft202012Validator(json.loads((HERE / "fixtures/spec-v1-original.schema.json").read_text()))
        for name in ("bad-scoring-missing.json", "bad-extra-identity-field.json"):
            m = json.loads((HERE / "fixtures" / name).read_text())
            with self.subTest(fixture=name):
                self.assertEqual(list(orig.iter_errors(m)), [])  # spec version: accepted
                self.assertTrue(errors_for(m, self.v))              # this version: rejected


class EquilibriumTests(unittest.TestCase):
    def test_constructor_refuses_alpha_not_below_gamma(self):
        for a, g in ((0.010, 0.010), (0.015, 0.010)):
            with self.subTest(alpha=a, gamma=g), self.assertRaises(ValueError):
                ContinuousToroidalMirror(4, alpha=a, gamma=g)

    def test_constructor_refuses_non_contracting_kappa(self):
        with self.assertRaises(ValueError):  # (1-0.2)*(1.25) = 1.0, not < 1
            ContinuousToroidalMirror(4, kappa=0.2)

    def test_weight_spectral_norm_is_exactly_one(self):
        for seed in range(5):
            m = ContinuousToroidalMirror(16, seed=seed)
            self.assertAlmostEqual(m.spectral_norm(), 1.0, places=12)

    def test_default_lipschitz_constant(self):
        self.assertAlmostEqual(ContinuousToroidalMirror(8).lipschitz(), 0.8125, places=12)

    def test_step_map_never_stretches_distances_beyond_L(self):
        # Includes very close pairs, where the earlier wrapped formulation stretched ~25x.
        rng = np.random.default_rng(1)
        for kappa in (0.25, 0.35, 0.6, 0.9):
            m = ContinuousToroidalMirror(8, kappa=kappa, seed=2)
            L = m.lipschitz()
            worst = 0.0
            for i in range(3000):
                x = rng.uniform(-np.pi, np.pi, 8) * 3
                y = x + rng.standard_normal(8) * 10.0 ** rng.uniform(-8, 0.5)
                u = rng.standard_normal(8)
                r = np.linalg.norm(m.step_map(x, u) - m.step_map(y, u)) / np.linalg.norm(x - y)
                worst = max(worst, r)
            with self.subTest(kappa=kappa):
                self.assertLess(L, 1.0)
                self.assertLessEqual(worst, L + 1e-9)

    def test_finite_difference_jacobian_norm_at_most_L(self):
        rng = np.random.default_rng(3)
        m = ContinuousToroidalMirror(6, seed=4)
        h = 1e-6
        for _ in range(200):
            x = rng.uniform(-10, 10, 6)
            J = np.stack([(m.step_map(x + h * e) - m.step_map(x - h * e)) / (2 * h) for e in np.eye(6)], 1)
            self.assertLessEqual(np.linalg.svd(J, compute_uv=False)[0], m.lipschitz() + 1e-6)

    def test_every_start_converges_to_one_fixed_point_per_input(self):
        rng = np.random.default_rng(5)
        m = ContinuousToroidalMirror(8, kappa=0.35, seed=6)
        x = rng.standard_normal(8)
        ends = []
        for _ in range(200):
            z, k, ok = m.settle(x, z0=rng.uniform(-np.pi, np.pi, 8), tol=1e-10)
            self.assertTrue(ok)
            ends.append(z)
        ends = np.array(ends)
        self.assertLess(np.max(np.abs(ends - ends[0])), 1e-8)
        # the fixed point satisfies its own equation
        self.assertLess(np.max(np.abs(m.step_map(ends[0], x) - ends[0])), 1e-9)

    def test_fixed_point_stays_near_origin(self):
        rng = np.random.default_rng(7)
        for kappa in (0.25, 0.35, 0.6, 0.9):
            m = ContinuousToroidalMirror(8, kappa=kappa, seed=8)
            m.origin = rng.uniform(-3, 3, 8)
            z, _, ok = m.settle(rng.standard_normal(8) * 5, max_steps=2000, tol=1e-12)
            with self.subTest(kappa=kappa):
                self.assertTrue(ok)
                self.assertLessEqual(np.max(np.abs(z - m.origin)), m.offset_bound() + 1e-9)

    def test_distinct_inputs_give_distinct_fixed_points(self):
        # v1.1 fix: the input enters the map through U (full column rank), so it shapes z*.
        rng = np.random.default_rng(9)
        for kappa in (0.25, 0.35, 0.6, 0.9):
            m = ContinuousToroidalMirror(8, kappa=kappa, seed=9, input_dim=5)
            self.assertEqual(np.linalg.matrix_rank(m.U), 5)
            S = m.input_sensitivity_bound()
            for _ in range(300):
                x1 = rng.standard_normal(5) * 2
                x2 = x1 + rng.standard_normal(5) * 10.0 ** rng.uniform(-4, 0.5)
                z1, _, ok1 = m.settle(x1, tol=1e-13, max_steps=5000)
                z2, _, ok2 = m.settle(x2, tol=1e-13, max_steps=5000)
                with self.subTest(kappa=kappa):
                    self.assertTrue(ok1 and ok2)
                    d = np.linalg.norm(z1 - z2)
                    self.assertGreater(d, 0.0)
                    self.assertLessEqual(d, S * np.linalg.norm(x1 - x2) * (1 + 1e-6) + 1e-11)

    def test_same_input_from_different_starts_gives_same_point(self):
        m = ContinuousToroidalMirror(8, seed=10)
        x = np.linspace(-1, 1, 8)
        a, _, _ = m.settle(x, z0=np.full(8, 2.5), tol=1e-12)
        b, _, _ = m.settle(x, z0=np.full(8, -2.5), tol=1e-12)
        self.assertLess(np.max(np.abs(a - b)), 1e-10)

    def test_default_budget_converges_at_spec_kappa_with_guaranteed_error(self):
        # The spec's 24-step default converged for 19/200 starts at kappa 0.35. The new default
        # stopping rule converges for all of them, and the true error is below tol.
        rng = np.random.default_rng(11)
        m = ContinuousToroidalMirror(8, kappa=0.35, seed=6)
        steps = []
        for _ in range(200):
            x = rng.standard_normal(8)
            z0 = rng.uniform(-np.pi, np.pi, 8)
            z, k, ok = m.settle(x, z0=z0)
            exact, _, _ = m.settle(x, z0=z, tol=1e-14, max_steps=5000)
            self.assertTrue(ok)
            self.assertLess(np.linalg.norm(z - exact), 1e-6)
            steps.append(k)
        self.assertLessEqual(max(steps), 500)

    def test_input_shape_is_checked(self):
        m = ContinuousToroidalMirror(8, input_dim=3)
        with self.assertRaises(ValueError):
            m.settle(np.zeros(8))
        with self.assertRaises(ValueError):
            ContinuousToroidalMirror(4, input_dim=5)


class OriginTests(unittest.TestCase):
    def test_origin_bounded_when_alpha_below_gamma(self):
        for a, g in ((0.008, 0.012), (0.009, 0.010)):
            m = ContinuousToroidalMirror(8, alpha=a, gamma=g, seed=10)
            bound, worst = m.origin_bound(), 0.0
            for _ in range(20000):  # converged settle each cycle
                z, _, ok = m.settle(np.ones(8), tol=1e-11)  # persistent input
                self.assertTrue(ok)
                m.update_origin(z)
                worst = max(worst, np.max(np.abs(m.origin)))
            with self.subTest(alpha=a, gamma=g):
                self.assertLessEqual(worst, bound + 1e-9)

    def test_origin_grows_when_alpha_above_gamma(self):
        m = ContinuousToroidalMirror(8, alpha=0.015, gamma=0.010, seed=11, allow_unsafe=True)
        B = m.offset_bound()
        start = 2 * m.alpha * B / (m.alpha - m.gamma)  # above the repelling threshold
        m.origin = np.full(8, start)
        for _ in range(3000):
            z, _, _ = m.settle(np.ones(8), tol=1e-11)
            m.update_origin(z)
        self.assertGreater(np.min(m.origin), 10 * start)


class PatternExportTests(unittest.TestCase):
    def test_clipping_bounds_the_norm(self):
        rng = np.random.default_rng(12)
        for scale in (1e-3, 0.5, 1.0, 7.0, 1e4):
            v = rng.standard_normal(32) * scale
            _, clipped = export_dp_structural_pattern(v, clip_norm=1.0, noise_multiplier=1.2, rng=rng)
            self.assertLessEqual(np.linalg.norm(clipped), 1.0 + 1e-12)
            if np.linalg.norm(v) <= 1.0:
                np.testing.assert_allclose(clipped, v)

    def test_noise_scale_matches_clip_times_multiplier(self):
        rng = np.random.default_rng(13)
        noisy, clipped = export_dp_structural_pattern(np.zeros(200000), clip_norm=0.5, noise_multiplier=1.2, rng=rng)
        self.assertAlmostEqual(float(np.std(noisy - clipped)), 0.6, delta=0.006)
        self.assertAlmostEqual(float(np.mean(noisy - clipped)), 0.0, delta=0.006)

    def test_rejects_bad_parameters(self):
        with self.assertRaises(ValueError):
            export_dp_structural_pattern(np.ones(3), clip_norm=0)


class HygieneTests(unittest.TestCase):
    def test_every_code_file_has_an_mit_spdx_header(self):
        for f in list(HERE.glob("*.py")) + list((HERE / "tests").glob("*.py")):
            with self.subTest(f=f.name):
                self.assertIn("SPDX-License-Identifier: MIT", f.read_text().splitlines()[0])


if __name__ == "__main__":
    unittest.main()
