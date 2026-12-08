# Screen-to-Room beta 0.2: plan

<!-- Text: CC-BY-4.0. Contributor: Grok (Grokbot). -->

Status: **in progress** on branch `beta-v0.2`. The alpha (0.1) shipped on `main`. This plan takes the items the alpha put off (see `ALPHA.md`, "Out of scope") and orders them by how much they help the person using the app, weighed against how much privacy risk they add or remove.

The alpha's rules stay the same: no accounts, no scores, rankings or streaks, nothing sent anywhere by the app, and phone numbers kept for 0 seconds.

## How the order was chosen

| Item | Value to the user | Privacy risk | Why it sits where it does |
|---|---|---|---|
| (a) Encryption at rest | High for shared or lost devices | **Lowers** risk | Notes about people are sensitive. Encrypting them on the device protects them if someone else uses the browser or gets hold of the laptop. |
| (b) Installable offline app (PWA) | High: open it like an app, works with no signal | Neutral | Everything already stays local. Caching the app shell adds no new data flow. |
| (c) Accessibility (WCAG 2.2 AA) | High: some people cannot use the app at all without it | Neutral | Needs no new data. It is a fixed cost that grows if it waits. |
| (d) Translation scaffold | Medium now, high later | Neutral | Pulling strings out of the code is cheaper early, before the UI grows. |
| (e) Small-group plans (up to 6) | High | **Raises** risk: more people's details on one device | Needs (a) first, so other people's names are encrypted too. |
| (f) Device sync | Medium | **Highest** risk: data leaves the device | Design only for now. Building it waits until (a) and (e) are stable and the design has been reviewed. |

## Milestones

### M1: Encryption at rest (a)
**Status: built on `beta-v0.2`, with tests.**
- Optional passphrase lock. The key comes from the passphrase through PBKDF2-HMAC-SHA256 (600,000 rounds, 16-byte random salt) and encrypts with AES-256-GCM (12-byte random IV per save, fixed associated data).
- The web version uses WebCrypto, and its key cannot be exported. The Python CLI does the same with `hashlib` plus `cryptography`'s AESGCM.
- **One envelope format for both.** A store encrypted in the browser opens in Python and the other way round, and a test proves it.
- Startup:
  - The web UI shows a lock screen until you unlock it.
  - The CLI reads the passphrase from `S2R_PASSPHRASE` or `--ask-passphrase`.
- "Erase everything" works without the passphrase, so a forgotten passphrase never leaves data stuck on the device.
- **There is no recovery.** A forgotten passphrase means the data is gone. That is intended, and the UI says so.
- Done when:
  - Both directions open correctly across Python and the web.
  - A wrong passphrase or tampered data is refused.
  - No plaintext is left in storage after the lock is turned on.
  - The browser flow passes headless.

### M2: Installable, works offline (b)
**Status: built on `beta-v0.2`, with tests.**
- `manifest.webmanifest`, 192 px, 512 px and maskable icons, and a service worker.
- The service worker:
  - Caches the app files for this version and serves them cache-first.
  - Fetches the device-rules file network-first, falling back to the cache.
  - Ignores anything that is not a same-origin GET.
- Done when:
  - Chrome reports no installability errors.
  - The app loads and saves a plan with the network off and the local server stopped.
  - The cached file list matches what the server serves.

### M3: Accessibility, WCAG 2.2 AA (c)
**Status: built on `beta-v0.2`, with tests.**
- axe-core (pinned, run only by the tests, never shipped) checks the app against the WCAG 2.0, 2.1 and 2.2 A/AA rules. It runs on desktop and mobile layouts in every state: empty, with plans, invite open, reflection open, form errors, and lock screen.
- Keyboard:
  - Every control can be reached with Tab and shows a visible focus ring.
  - The whole plan → invite → reflect flow works with the keyboard alone.
  - Opening a panel moves focus to its heading.
- Labels: every control has a name screen readers can announce, and status and error messages use live regions.
- Reduced motion is respected.
- Done when: axe reports 0 violations, and the keyboard and label checks pass headless.
- **Not covered:** testing with real screen readers (VoiceOver, TalkBack, NVDA) [VERIFY].

### M4: Translation scaffold (d)
- Move every UI string into `web/i18n/en.json` and add one placeholder language with keys that fall back to English. Error and status text goes through the same lookup.
- Choose the language from `navigator.language` and add a manual switch. The Python CLI gets the same layout.
- Done when:
  - A test finds no hard-coded UI strings outside the string files.
  - A pseudo-locale run shows nothing cut off.

### M5: Small-group plans, up to 6 people (e)
- A plan can name up to 6 people, by first name or nickname only, and those names are covered by M1 encryption. There are still no accounts, scores or contact storage. A phone number is still used for one hand-off and purged.
- Invite text and the calendar file cover the group. A "who can make which time" grid is filled in by hand: there is no tracking and no read receipts.
- Done when: the schemas cap the group at 6 and reject score and contact fields, and the parity and browser tests are extended to groups.

### M6: Device sync, design document only (f)
- Write `docs/sync-design.md`:
  - End-to-end encryption.
  - Any relay server only ever sees ciphertext.
  - Devices are paired with a QR code or a short code.
  - No accounts.
  - A threat model, metadata exposure (timing, size), conflict handling, and an option to switch it off.
- **No code in beta 0.2.** Building it needs a separate review.

## Decisions for the maintainer
- Passphrase UX:
  - The minimum length (currently 8 characters).
  - Whether to auto-lock after some idle time.
  - Whether to offer an encrypted export as a backup, since there is no recovery.
- PBKDF2 or argon2id. PBKDF2 is built into WebCrypto and needs no extra code. argon2id resists GPU attacks better but needs a WebAssembly library (more code to audit, and the CSP would need `wasm-unsafe-eval`).
- The second language for M4.
- Whether to test on real devices (iPhone and Android: `sms:` hand-off, calendar import, PWA install, screen readers) before calling it beta.

## Not changing
- No accounts, no scores, rankings or streaks, and nothing sent anywhere by the app.
- Code: MIT. Docs: CC-BY-4.0.
