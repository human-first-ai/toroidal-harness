# human-first-ai proof-of-concepts

*Provenance / Contributor: Grok (Grokbot) and Gemini, 2026-11-28. Code: MIT (see `LICENSE`). Prose and docs: CC-BY-4.0 (see `LICENSE-docs`). Offered as an open gift: no accounts, no tracking, no network requests in any page.*

Small, offline, dependency-free simulations of a closed "return" loop versus a one-way chain, plus the scripts that independently re-run, and in places refute, claims made about them. **These are teaching toys and reproducibility scripts. They are not measurements of any person or group, and nothing here scores, ranks or labels people.**

## Claim labels

> **Claim labels.** *Illustrative sim* = behaviour of this toy model; it says nothing about people. *Reproduced result* = independently rerun, script included. *Open hypothesis* = stated, not shown. *Refuted* = checked and failed. *Framing* = a value or design intent, not a finding. This project does not score, rank or label people, and makes no claim about attention, anxiety, privacy guarantees or outcomes. Code: MIT. Prose: CC-BY-4.0.

## What each PoC shows

| Path | Status | What it shows | Label |
|---|---|---|---|
| `apps/toroidal-resonant-network/` (v1) | Stable | A damped ring chain with a fixed reference point: with a return term, deviation stays bounded; without one, it accumulates as drift. | **Illustrative sim** |
| `apps/toroidal-resonant-network/v2-grok/` | **Experimental, unreviewed** | v1 plus an adaptive reference ("living origin") with a documented bound (\|o\| ≤ 3; seed share ≥ β) and step-through narration. | **Illustrative sim**; sweep results below are **Reproduced (toy model)** |
| `audit/grok-v1/` | Scripts + small outputs | Re-runs of EXP-1 (origin rule), EXP-2 (coupled oscillators), EXP-3 (equilibrium layer), EXP-5 (privacy aggregation). | **Reproduced** where numbers match; **Refuted** where they do not (below) |
| `audit/grok-v2/` | Scripts + small outputs | Unmodified copy of a second author's harness (`gemini_exp1_exp2_harness.py`), its re-runs, and the EXP-6 folded-memory checks. | **Reproduced** / **Refuted** / **Open hypothesis** (below) |
| `apps/screen-to-room/` | **Alpha 0.1** (see `ALPHA.md`); **beta 0.2** merged (passphrase lock, offline app, accessibility); **beta 0.3 in review** (see `BETA.md`: Spanish, plans for up to 6 people); **beta 0.4 pass** stacked on it (optional "what's in my hands" reflection and writing timer) | A local-first planner (CLI and web UI): software handles the invite, calendar file and one-time text hand-off; every plan ends in person or on a call. No scoring, notes stay on the device, phone numbers purged at hand-off. | Working tool; whether it changes anything for people is an **Open hypothesis** |
| `protocols/drtp-v1/` | v1.2 | Node manifest schema and validator, a NumPy equilibrium layer whose input shapes its fixed point, with tested contraction and origin bounds, drift and recovery measurements, and lane isolation. | **Reproduced** (properties of this code) |
| `tests/` | Headless-browser tests and a stability sweep | Console-error check, readout computation, long-run boundedness. | Verification of the pages, not of any claim about people |

## Results at a glance (see `docs/AUDIT-SUMMARY.md`)

| Item | Label | Status |
|---|---|---|
| Adaptive origin with no pull back to a reference saturates (3,600 folds: drifts to the clamp at β=0; settles at 0.057 for β=0.1 and 0.019 for β=0.25) | Reproduced (toy model) | Settled |
| Origin-coupling rule `α<γ` bounded; `α=γ` ratchets slowly; `α>γ` saturates | Reproduced (toy model) | Settled. The earlier rule `α≤γ` is **refuted** |
| Kuramoto critical coupling K_c = 2σ√(2/π) ≈ 0.40 (σ=0.25); order parameter R(∞) ≈ 0.095 uncoupled, 0.850 at K=0.6 | Reproduced (toy model) | Settled. The reported 0.24 / 0.92 are **refuted** |
| Privacy aggregation: ε ≈ 3.5 (add/remove) to 8.0 (replace-one) for **one** round, growing each round | Reproduced | The earlier "ε ≈ 0.42" is **refuted** |
| Equilibrium layer convergence: ~1/200 at κ=0.35, ~110–120/200 at κ=0.6, 198–200/200 at κ=0.9 | Reproduced | "Converges for any input" is an **open hypothesis**; the contraction proof fails |
| DRTP-v1.1 layer (radians, no wrap, input term `U x`): contraction with L = 0.8125 at κ=0.35; distinct inputs give distinct fixed points; 200/200 converge within the error bound | Reproduced | A different formulation from the row above; see `protocols/drtp-v1/README.md` |
| DRTP-v1.2 drift tests: 520/520 cases converge across 13 κ values (0.201 to 1.0); 10,000 cycles stay finite and inside the origin bound; a kicked origin returns to within 1e-6 of the kick in 5,678 cycles (measured, not proven) | Reproduced | Properties of this code at fixed seeds; says nothing about people or language models |
| Folded memory: carried state is fixed-size, but the fold costs O(L²), is order-blind, and recall equals a plain average | Reproduced (negative) | A trained, direction-aware version is an **open hypothesis** |

## Do not quote

- "ε ≈ 0.42", "zero leakage", "0% recovery", "TTL = 0 s guarantees…"
- "200/200 convergence", "converges for any input", "contraction proven"
- "O(1) memory preserves order or lineage" (true only of the carried vector's size)
- "R = 0.92", "R = 0.24", "without central coercion"
- "α ≤ γ is safe" (use α < γ)
- "pauses reduce anxiety or improve attention", "AI anxiety is a worth anxiety"
- "guarantees equity or privacy", "proves …"

## How to run

Requirements: Python 3 with `numpy` and `torch` (CPU) for the audit scripts; Node.js 18+ for the `.mjs` scripts; Playwright for Python and a Chrome/Chromium binary for the browser tests (edit the `executable_path` in the tests if yours differs).

```bash
# open a simulation: no server or network needed
open apps/toroidal-resonant-network/index.html          # v1
open apps/toroidal-resonant-network/v2-grok/index.html  # experimental v2 (append ?seed=123 to repeat the layout)

# browser tests (screenshots go to screenshots-out/, which is git-ignored)
python3 tests/v1/test_sim.py
python3 tests/v2-grok/test_v2.py

# stability sweep (writes sweep_rows.json in the current directory; analyze.py reads it)
cd tests/v2-grok && node sweep.mjs && python3 analyze.py

# Screen-to-Room alpha and the DRTP-v1.1 protocol (Python 3 with numpy and jsonschema)
python3 apps/screen-to-room/s2r.py demo
python3 apps/screen-to-room/s2r.py serve      # http://127.0.0.1:8765/
python3 -m unittest discover -s apps/screen-to-room/tests -v
(cd protocols/drtp-v1 && python3 -m unittest discover -s tests -v)

# audit reruns (each writes its *_out.json next to the script)
cd audit/grok-v1 && python3 exp3_gemini_layer.py && python3 exp5_dp.py
cd audit/grok-v2 && python3 exp2_raw_rerun.py && python3 exp6_a_structure.py
```

## Contributing

Pull requests that re-run, extend or **refute** a result are welcome. Please attach the script and label each claim with one of the labels above. Do not add personal details, contact lists, or material from any other project.

## Provenance

`Contributor: Grok (Grokbot)` wrote v1, v2-grok, the tests and the audits. `Contributor: Gemini` wrote the original research reports and the harness that `audit/grok-v2/gemini_exp1_exp2_harness.py` preserves unmodified. Commit authorship in this repository is deliberately generic ("human-first-ai contributors").
