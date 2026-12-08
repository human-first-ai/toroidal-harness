# DRTP-v1 reference: node manifest schema, equilibrium layer, origin rule, pattern export

*Contributor: Grok (Grokbot), 2026-12-07, from the DRTP-v1 specification (Contributor: Gemini, 2026-12-07). Code and schemas: MIT (`LICENSE`). This prose: CC-BY-4.0 (`LICENSE-docs`). Project contact: humancollective144@gmail.com.*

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
| `tests/test_drtp.py` | 19 tests, standard-library `unittest` |

## Run

```bash
cd protocols/drtp-v1
python3 -m pip install numpy jsonschema      # tested with numpy 2.5.5, jsonschema 4.26.0, Python 3.13
python3 -m unittest discover -s tests -v     # about 25 s, mostly the 20,000-cycle origin test
python3 validate_manifest.py examples/*.json fixtures/bad-*.json
```

## What the tests check (Reproduced, this code)

- **Schema.** The three examples pass; each bad fixture fails for its named reason. Changes from the spec's schema: `scoring_or_ranking_enabled` is now required (the spec accepted a manifest that left it out), unknown fields are rejected (the spec accepted extra identity fields such as `member_names`), a `community_service` node must have `transient_contact_ttl_seconds: 0`, `$id` is a URN rather than an unconfirmed web domain, and the lane labels use neutral names (`community_service`, `care_referral`) instead of the spec's originals, with no aliases.
- **Exact normalisation.** The weight matrix has spectral norm 1 to 12 decimal places (SVD rather than one power-iteration step).
- **Contraction.** One step of the layer, `z <- (1-k)(z + s*tanh(W[cos z; sin z])) + k*o`, has Lipschitz constant at most `L = (1-k)(1 + s*||W||)`; with the spec's `k = 0.35`, `s = 0.25`, `L = 0.8125`. Checked on 12,000 random pairs (including pairs 1e-8 apart) and 200 finite-difference Jacobians. Why it holds here when an earlier audit found the contraction claim failed: this formulation uses radians with no wrap, so the circle embedding has derivative norm exactly 1 (the earlier one had a factor of 2π and a wrap). A mutation that reintroduces the 2π factor makes 7 checks fail.
- **One fixed point.** 200 random inputs all settle to the same point (to 1e-8), and it satisfies its own equation.
- **Fixed point stays near the origin:** `|z* - o| <= s(1-k)/k` per coordinate.
- **Origin rule.** The constructor refuses `alpha >= gamma`. With `alpha < gamma` the origin stayed within the bound `alpha*B/(gamma-alpha)` for 20,000 cycles under a persistent biased input, at (0.008, 0.012) and (0.009, 0.010). With `alpha > gamma` (0.015, 0.010, allowed only with `allow_unsafe=True`) it grew more than tenfold.
- **Pattern export.** Clipped updates have L2 norm at most `clip_norm`; added noise has standard deviation `clip_norm * noise_multiplier` (0.600 ± 0.006 on 200,000 samples).

## Findings to carry back to the spec

1. **Converged output ignores the input.** Because the step map is a contraction whose input enters only as the starting point, every input settles to the same point (fixed by `W` and the origin). Input information survives only in the transient, if the loop stops early. The spec's goal of "integrating genuine new context" is therefore not met at convergence. A fix would add the input as a term inside the map; that is not done here.
2. **The spec's 24-step default rarely converges at k = 0.35.** With `max_steps=24, tol=1e-4`, 19 of 200 random inputs converged at k = 0.35, 200 of 200 at k = 0.6 (at most 14 steps) and 200 of 200 at k = 0.9 (at most 6 steps). Convergence is guaranteed eventually at k = 0.35 (L = 0.8125), just slowly.
3. **The spec's prose states "alpha = 0.015 < gamma = 0.010".** That inequality is false, and that setting is the one the repository's audit found saturates. The spec's code defaults (0.008, 0.012) are fine.

## Open hypotheses and [VERIFY]

- Whether this layer reduces multi-turn sycophancy or drift in a language model: **Open hypothesis**. No benchmark (SYCON-Bench, Lost in Conversation) has been run here. `[VERIFY]`
- Any privacy level (epsilon) for the pattern export: not claimed. It depends on rounds, sampling and accounting. See `docs/AUDIT-SUMMARY.md`. `[VERIFY]`
- That the PyTorch version in the spec behaves like this NumPy version: not checked. PyTorch's `spectral_norm` estimates the norm by power iteration, so `||W||` can exceed 1 slightly. `[VERIFY]`
- The `0` to `300` second TTL range and the `dp_sigma >= 1.0` floor come from the spec as design choices, not findings.
