# DRTP-v1 reference: node manifest schema, equilibrium layer, origin rule, pattern export

*Version 1.1. Contributor: Grok (Grokbot), 2026-12-07, from the DRTP-v1 specification (Contributor: Gemini, 2026-12-07). Code and schemas: MIT (`LICENSE`). This prose: CC-BY-4.0 (`LICENSE-docs`). Project contact: humancollective144@gmail.com.*

> **Claim labels** follow the repository README. Everything here is a property of this code, checked by a test. Nothing here measures, scores, ranks or labels people, and nothing here is a privacy guarantee.

## Files

| File | What it is |
|---|---|
| `drtp-node.schema.json` | JSON Schema (draft 2020-12) for a node manifest |
| `validate_manifest.py` | CLI: `python3 validate_manifest.py FILE...` prints PASS/FAIL and the reasons |
| `drtp_node.py` | NumPy reference for the equilibrium layer, the origin update and the structural-pattern export |
| `examples/` | Three manifests that must pass (personal edge, community service, open research). All sample data |
| `fixtures/bad-*.json` | Nine manifests that must fail, each for one named reason |
| `fixtures/spec-v1-original.schema.json` | The spec's schema, unchanged, kept only so a test can show the two gaps below |
| `lanes.py` | Lane isolation: one layer and origin per lane, lane-tagged patterns, and the flow policy (v1.2) |
| `tests/test_drtp.py` | 22 tests, standard-library `unittest` |
| `tests/test_drift_equilibrium.py` | 19 tests: determinism, kappa sweep, long runs, recovery, input sensitivity, lane isolation, v1.2 fixes. Prints its measurements at the end |

## Run

```bash
cd protocols/drtp-v1
python3 -m pip install numpy jsonschema      # tested with numpy 2.5.5, jsonschema 4.26.0, Python 3.13
python3 -m unittest discover -s tests -v     # 41 tests, about 110 s (mostly the long-run tests)
python3 validate_manifest.py examples/*.json fixtures/bad-*.json
```

## What the tests check (Reproduced, this code)

- **Schema.** The three examples pass; each bad fixture fails for its named reason. Changes from the spec's schema: `scoring_or_ranking_enabled` is now required (the spec accepted a manifest that left it out), unknown fields are rejected (the spec accepted extra identity fields such as `member_names`), a `community_service` node must have `transient_contact_ttl_seconds: 0`, `$id` is a URN rather than an unconfirmed web domain, and the lane labels use neutral names (`community_service`, `care_referral`) instead of the spec's originals, with no aliases.
- **Exact normalisation.** The weight matrix has spectral norm 1 to 12 decimal places (SVD rather than one power-iteration step).
- **Contraction.** One step of the layer, `z <- (1-k)(z + s*tanh(W[cos z; sin z] + U x)) + k*o`, has Lipschitz constant at most `L = (1-k)(1 + s*||W||)`; with the spec's `k = 0.35`, `s = 0.25`, `L = 0.8125`. Checked on 12,000 random pairs (including pairs 1e-8 apart) and 200 finite-difference Jacobians. Why it holds here when an earlier audit found the contraction claim failed: this formulation uses radians with no wrap, so the circle embedding has derivative norm exactly 1 (the earlier one had a factor of 2π and a wrap). A mutation that reintroduces the 2π factor makes 7 checks fail.
- **One fixed point per input.** For a fixed input `x`, 200 random starting points all settle to the same point (to 1e-8), and it satisfies its own equation.
- **The input shapes the fixed point (v1.1).** `U` has orthonormal columns (full column rank), so distinct inputs give distinct fixed points, and `|z*(x1) - z*(x2)| <= (1-k) s ||U|| / (1-L) |x1 - x2|` (0.867 at the defaults). Checked on 1,200 input pairs across four kappa values, from 1e-4 apart to about 3 apart. Setting `U` to zero makes this test fail.
- **Convergence with a guaranteed error (v1.1).** `settle()` stops when `L/(1-L) |z_k - z_(k-1)| < tol`, which bounds the true error by `tol` (default 1e-6, budget 500 steps). At kappa = 0.35, all 200 random cases converged in 37 to 50 steps, each within 1e-6 of the exact fixed point.
- **Fixed point stays near the origin:** `|z* - o| <= s(1-k)/k` per coordinate.
- **Origin rule.** The constructor refuses `alpha >= gamma`. With `alpha < gamma` the origin stayed within the bound `alpha*B/(gamma-alpha)` for 20,000 cycles under a persistent biased input, at (0.008, 0.012) and (0.009, 0.010). With `alpha > gamma` (0.015, 0.010, allowed only with `allow_unsafe=True`) it grew more than tenfold.
- **Pattern export.** Clipped updates have L2 norm at most `clip_norm`; added noise has standard deviation `clip_norm * noise_multiplier` (0.600 ± 0.006 on 200,000 samples).

## Drift and equilibrium measurements (v1.2, 2026-12-08)

All numbers come from `tests/test_drift_equilibrium.py` at its fixed seeds, dimension 8, and default step 0.25.

| Property | Result |
|---|---|
| Determinism | Same seed: bit-identical weights, outputs and origin over 50 cycles. Seeded pattern export repeats exactly. Different seeds give different layers. |
| Kappa sweep | 13 values from 0.201 to 1.0, 40 random cases each (520 total). All converged; worst error against an independent 1e-13 reference was 8.0e-7, under the 1e-6 tolerance. The most steps needed ranged from 141 at kappa 0.201 to 1 at kappa 1.0. kappa ≤ 0.2 (L ≥ 1) is refused. |
| Long run | 10,000 cycles of random inputs scaled up to 1e6: every state finite. The largest origin coordinate was 0.319, inside the proven bound of 0.929. The largest offset from the origin was 0.462, inside the bound of 0.464. |
| No ratchet | 50,000 cycles of one persistent input: the origin did not move at all (change 0.0) between cycle 25,000 and cycle 50,000. |
| Recovery | A state kicked by up to 1,000 returns to the same fixed point within 9.0e-13. An origin kicked to the edge of its bound (0.929) fell to 0.055 after 1,000 cycles, 4.6e-6 after 5,000 and 3.3e-11 after 10,000; it was within one millionth of the kick after 5,678 cycles. This recovery rate is measured, not proven. The proof covers boundedness only. |
| Input sensitivity | After 5,000 cycles of origin drift, 300 input pairs (1e-4 to about 1 apart) all gave distinct outputs. The output-to-input distance ratio ran from 0.087 up to at most the bound of 0.867. |
| Lane isolation | `community_service` and `care_referral` never flow into each other, noised or not. Of 32 lane, target and noise combinations, 11 are allowed: a pattern stays in its own lane, or goes to `open_research` if it was noised with a multiplier of at least 1.0. One bad pattern refuses the whole batch. 10,000 cycles in one lane left the other three lanes' origins and weights bit-identical. |

## Bugs found by these tests and fixed in v1.2

1. **One non-finite input poisoned the origin for good.** In v1.1, a single NaN input made the origin NaN, and every later cycle stayed NaN. v1.2 refuses non-finite inputs, starting points and origin batches, and leaves the origin unchanged.
2. **`forward()` ignored non-convergence.** If an input ran out of steps, v1.1 still updated the origin from the unsettled point, with no warning. v1.2 raises `RuntimeError` and leaves the origin unchanged. With the default budget of 500 steps this never happened in the sweep (worst case 141 steps), so it only matters for callers who pass a small budget.

The lane rule is a software check, not a cryptographic one: anyone who builds an envelope by hand can write any lane into it. `[VERIFY]` if lanes ever cross a trust boundary.

## Spec findings and their status in v1.1

1. **The converged output ignored the input (fixed).** In the spec (v1.0), the input was only the starting point of a contraction, so every input settled to the same point. v1.1 adds the input term `U x` inside the map, and a test shows distinct inputs give distinct fixed points within the bound above.
2. **The spec's 24-step default rarely converged at k = 0.35 (fixed).** It converged for 19 of 200 random starts (tol 1e-4). v1.1 uses an error-bound stopping rule with a 500-step budget; all 200 converge.
3. **The alpha/gamma inequality (corrected).** The spec's prose read "alpha = 0.015 < gamma = 0.010", which is false; that setting is the one this repository's audit found saturates. The correct rule is **alpha strictly below gamma**, for example alpha = 0.008 and gamma = 0.012, which are this code's defaults. alpha = gamma is neutral, not safe.

## Open hypotheses and [VERIFY]

- Whether this layer reduces multi-turn sycophancy or drift in a language model: **Open hypothesis**. No benchmark (SYCON-Bench, Lost in Conversation) has been run here. `[VERIFY]`
- Any privacy level (epsilon) for the pattern export: not claimed. It depends on rounds, sampling and accounting. See `docs/AUDIT-SUMMARY.md`. `[VERIFY]`
- That the PyTorch version in the spec behaves like this NumPy version: not checked. PyTorch's `spectral_norm` estimates the norm by power iteration, so `||W||` can exceed 1 slightly. `[VERIFY]`
- The `0` to `300` second TTL range and the `dp_sigma >= 1.0` floor come from the spec as design choices, not findings.
