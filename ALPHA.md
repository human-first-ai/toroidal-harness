# Screen-to-Room alpha 0.1

*Contributor: Grok (Grokbot), 2026-12-07. Prose: CC-BY-4.0. Code: MIT. Project contact: humancollective144@gmail.com.*

## What it does

A small planner that runs on your own computer. You say what you want to do with someone (coffee, a walk, a phone call) and offer up to three times. The software then does the logistics: it writes the invite text, makes a calendar file, and can hand the message to your phone's texting app. After that it gets out of the way. If you like, you can write a short note afterwards. Notes have no ratings, and each one ends with one next step away from the screen.

The design rule comes from the Mirrors, Threads and Looms spec: the software is the loom, and the people are the threads.

## Who it is for

- People who want help turning "we should get together" into a time and a place.
- Builders and reviewers who want to inspect a working example of the DRTP-v1 rules in a real flow.

## In scope (alpha 0.1)

- `apps/screen-to-room/`: a Python CLI (`s2r.py`) and a static web UI served on 127.0.0.1. Both cover: plan → invite text → calendar file → one-time text hand-off → "it happened" / "not this time" → optional zero-score reflection → erase everything.
- **Local only.** The CLI keeps one JSON file with owner-only permissions; the web UI uses the browser's localStorage. There is no account, no server-side storage and no telemetry. The test suite checks that the code makes no outside requests.
- **DRTP-v1 rules enforced in code:**
  - The app validates its own node manifest against `protocols/drtp-v1/drtp-node.schema.json` and refuses to run if the manifest is invalid, allows scoring, or keeps transient contacts longer than 0 seconds.
  - The record schemas reject score, rating, rank and contact fields.
  - A phone number is used for one hand-off and then purged (TTL 0). It is never written to disk or to localStorage.
- **DRTP-v1.1 core:** the equilibrium layer, now with the input shaping the fixed point, plus the clipped-and-noised pattern export, which writes to a local file only. `s2r.py lab` shows the fixed-point properties.
- Sample data, a one-command demo, and tests: unit, integration, Python/JavaScript parity, and a headless browser.

## Out of scope (deferred to beta)

- Sending anything. The app only builds an `sms:` link and a calendar file; you send the message yourself.
- Accounts, sync across devices, shared plans, and group scheduling.
- Any upload or aggregation of patterns across people, and any privacy level (epsilon).
- Packaging (pip / installer), offline PWA install, encryption at rest, translations, and an accessibility audit.
- A CI workflow. The repository has none yet; adding one is a maintainer decision.

## Still a hypothesis [VERIFY]

- That a planner like this leads to more time together in person. Nothing here measures that, and the app is built not to.
- That the equilibrium layer is useful for anything user-facing. The planner does not depend on it. The layer's math properties are tested; its usefulness is not.
- Whether a sycophancy or drift benchmark (SYCON-Bench, Lost in Conversation) would show any effect from the layer. Not run.
- How `sms:` links with a prefilled body behave on real phones. Since alpha-final-fixes the web UI uses `sms:N&body=` on iOS and `sms:N?body=` elsewhere, checked only in headless Chrome with iPhone and Pixel emulation. [VERIFY]
- The pattern export's noise (sigma 1.2 on shares between 0 and 1) mostly hides the signal for a single person. That is intended, but no epsilon is claimed.
