# Audit summary

*Provenance / Contributor: Grok (Grokbot), 2026-11-28. License: CC-BY-4.0.*

Each row says what the scripts in `audit/` show, with a claim label (see the README legend). "Reproduced" means we reran the code and got the stated numbers; it does not mean the toy model describes any real system.

| ID | Original claim | What we found | Label |
|---|---|---|---|
| EXP-1 | An adaptive origin `x_orig ← clamp((1−γ)x_orig + α·x̄, ±0.45)` is stable for `α ≤ γ` | The rule is a tether of strength β = 1 − α/γ toward 0. `α<γ` stays bounded to 20,000 s; `α=γ` ratchets slowly; `α>γ` saturates. The harness as written never couples the origin to the rings and fires about 43 times per breath. | Refuted (`α≤γ`); Reproduced (`α<γ`) |
| EXP-1 (v2-grok) | The origin needs a pull back to a reference | With seed share β = 0, a 3,600-fold quiet run drifts to the clamp (2.99). β = 0.1 settles at 0.057, β = 0.25 at 0.019. | Reproduced (toy model) |
| EXP-2 | Oscillators synchronise "without central coercion"; R ≈ 0.24 / 0.92 | Critical coupling K_c = 2σ√(2/π) ≈ 0.40 for σ = 0.25. With 50 seeds and 120 s, R(∞) ≈ 0.095 uncoupled, 0.137 below threshold, 0.850 at K = 0.6, 0.876 with an origin term of 0.25. The origin term is a fixed pacemaker. | Refuted (0.24, 0.92, "no central coercion"); Reproduced (the rest) |
| EXP-3 | The equilibrium layer converges for any input (200/200 at κ = 0.35, 0.6, 0.9) | About 1/200 settle at κ = 0.35, ~110–120/200 at κ = 0.6, 198–200/200 at κ = 0.9. The contraction proof fails (stretch 25). | Refuted (as stated); Open hypothesis (general convergence) |
| EXP-5 | Aggregation with noise gives ε ≈ 0.42 | With clip, average and Gaussian noise (σ = 1.2), exact accounting gives ε ≈ 3.55 (add/remove) or ≈ 8.0 (replace-one) **per round**, growing with composition. Small groups leak membership, and differencing attacks work. | Refuted (ε ≈ 0.42) |
| EXP-6 | A folded fixed-size memory preserves order and lineage at O(1) | The carried state is fixed-size (true by construction). The fold itself is O(L²) with an L×L contact map, the output is unchanged by reversing the history, recall equals a plain average, and small inputs leak membership. | Reproduced (negative); Open hypothesis (trained, direction-aware variant) |

## Caveats

- Everything above concerns toy models and scripts. None of it is evidence about people, attention, anxiety or any outcome for anyone.
- Brief-practice evidence in the literature is modest; a 2026 meta-analysis reports g ≈ 0.09. We make no claim about pauses.
- Privacy accounting here is for the analytic Gaussian mechanism (Balle & Wang 2018; Dong, Roth & Su 2022); no production privacy claim is made.
