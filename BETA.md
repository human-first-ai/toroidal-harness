# Screen-to-Room beta: plan (0.2 and 0.3 merged, 0.4 in review)

<!-- Text: CC-BY-4.0. Contributor: Grok (Grokbot). -->

Status: beta 0.2 (M1 to M3) is merged on `main`. The M6 sync design document has not been written yet. Beta 0.3 (M4 and M5) is **in review** in pull request #6 (branch `beta-v0.3`). A beta 0.4 pass (DRTP drift tests and the "what's in my hands" reflection, below) is stacked on it in branch `beta-v0.4-pass` and depends on #6. The alpha (0.1) shipped on `main`. This plan takes the items the alpha put off (see `ALPHA.md`, "Out of scope") and orders them by how much they help the person using the app, weighed against how much privacy risk they add or remove.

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
**Status: built in beta 0.2 (merged), with tests.**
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
**Status: built in beta 0.2 (merged), with tests.**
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
**Status: built in beta 0.2 (merged), with tests.**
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
**Status: built on `beta-v0.3`, with tests.**
- Every UI string lives in `web/i18n/en.json` and `web/i18n/es.json` (120 keys each, the same keys in both). `index.html` marks text with `data-i18n`, `data-i18n-placeholder` and `data-i18n-aria-label`. `app.js` looks everything up through `t()`, including errors, status messages and sample plans.
- Missing keys fall back to English. Times use per-language day and month names, word order and 12- or 24-hour clocks from the same files. Lists ("A, B and C" or "A, B y C") do too.
- Language choice: the saved choice first, then the browser's languages, then English. A switch in the header shows each language in its own name (English, Español). The choice is kept in `localStorage` (not encrypted, since it is a preference rather than a note) and "Erase everything" removes it.
- The Python CLI reads the same JSON files. `--lang es` (or `S2R_LANG=es`) localizes the invite text and times. The CLI's own console messages stay in English for now.
- **Default, changeable:** the second language is **Spanish (es)**. The translations were written carefully but are **machine-assisted and need a native speaker's review [VERIFY]**. The file says so in `_meta.status`.
- Tests (all in CI):
  - Key parity, value types, placeholders and length limits between `en.json` and `es.json`. Spanish values must really differ from English.
  - No hard-coded UI strings: every text node, placeholder and aria-label in `index.html` is keyed and matches `en.json`. `app.js` assigns no literal text. Every key the code uses exists.
  - A pseudo-locale run (every string swapped for a marked, longer version) across 13 UI states finds 0 untranslated strings.
  - Spanish at 320 px: no sideways scrolling, no clipped text, tap targets at least 44 px.
  - axe-core in Spanish: 12 scans (desktop and phone), 0 violations, with `<html lang="es">`.
  - Python and JavaScript produce the same invite text and times in both languages.

### M5: Small-group plans, up to 6 people (e)
**Status: built on `beta-v0.3`, with tests.** The "who can make which time" grid is **not built**. It is left for later.
- A plan can name up to 6 people (`people`, first names or nicknames, 1 to 40 characters each, no duplicates). There are still no accounts, scores or contact storage.
- The schema and the web form refuse anything that looks like contact details in a name: a run of 3 or more digits, or an `@`.
- **Names are encrypted at rest** with the M1 passphrase lock when it is on. They are hidden while the app is locked, and "Erase everything" (`wipe --yes`) removes them with everything else.
- **Phone numbers are never stored**, not even encrypted. This is stronger than encrypting them. A hand-off takes up to 6 numbers, builds one group text, then purges every number (`TransientGroup`, in Python and JavaScript, refuses to be serialized). A 7th number is refused.
- Group text per platform:
  - Android: `sms:N1,N2?body=...`.
  - iPhone: `sms:/open?addresses=N1,N2&body=...`.
  - One recipient keeps the alpha formats.
  - Checked in headless iPhone and Pixel emulation only. The iPhone group format especially needs a real-phone test [VERIFY].
- In a group text everyone sees everyone's number. The UI and the CLI say so before the hand-off.
- Invite text greets the group by name ("Hi Ana, Ben and Cara!" or "¡Hola, Ana, Ben y Cara!"), with group wording for 2 or more people. Plans without people produce the same English text as the alpha.
- The calendar file still lists no attendees or contact details, by design.
- CLI: `plan --person NAME` (repeat up to 6 times). `invite <id> --sms` accepts numbers separated by commas.
- Tests (all in CI): schema cap and contact guard (with the same results in Python and JavaScript), the hand-off cap, purge and link formats on both platforms, Spanish group invites, names encrypted at rest and removed by erase, and the pattern export containing no names. These run in Python, Node, and the browser on iPhone and Pixel emulation.


### Beta 0.4 pass: "what's in my hands" reflection and writing timer
**Status: built on `beta-v0.4-pass` (stacked on `beta-v0.3`), with tests.**
- The reflection step can ask two optional, neutral questions:
  - "What happened that you couldn't control?" (up to 2,000 characters)
  - "What's one small step that's yours?" (up to 500 characters)
- There are no scores, no ratings and no labels. The answers are saved with the reflection, so they are encrypted with the passphrase lock when it is on and removed by "Erase everything" (`wipe --yes`). The pattern export never reads them.
- An optional writing timer offers 10 or 20 minutes. It suggests writing freely first, then rereading to keep the one line that matters.
  - **Nothing about the timer is stored**: no start time, no length, no count. The schema has no field for it.
  - When the time is up it says so in a status message and does not move keyboard focus away from someone who is writing.
  - It stops when the reflection is saved, when the app is locked, and on erase.
- The CLI's `reflect` command gains `--outside` and `--mine`. There is no CLI timer.
- English and Spanish strings (Spanish machine-assisted, needs native review [VERIFY]).
- Tests (all in CI): schema rules with the same answers in Python and the browser code, the CLI, encryption at rest (decrypted again in Python), erase, the pattern export, a pseudo-locale run over 5 new states, Spanish at 320 px, and 8 axe-core scans (English and Spanish, desktop and phone, timer running and time up) with 0 violations.

### Beta 0.4 fixes: tester findings, backups, share links, keepsakes
*Contributor: Grok (Grokbot), 2026-12-08.* Details in `apps/screen-to-room/README.md`.
- All 15 first-tier tester fixes: one calendar file per option; year and time zone in invites and a proper calendar time zone block; undo; buttons that name their plan; 200% zoom; a growing invite box; a long-title warning instead of cutting; focus and announcements after every change; focus ring and field border contrast at least 3:1; one error per field; the one-option closing line; accent-safe file names; the language kept after erase; plainer wording; the calendar file's app version. The timer is off until started, pauses and resumes, and speaks only at a few points.
- Encrypted backup file with a preview, then merge by id or replace.
- Share-a-plan links that carry the plan in the link itself; names only by choice; nothing saved without a confirm.
- Woven-thread keepsakes with optional co-signing by link (no server).
- Tests: Python 91 → 113, Node 28 → 35, two new browser suites (58 and 63 checks). The formats that cross between the browser and Python (invite text, calendar files, links, backups, signatures) are checked byte for byte. Twelve deliberate breaks were each caught by at least one test (two gaps found and closed).
- [VERIFY]:
  - All new Spanish strings.
  - Calendar import of the time zone block in Apple Calendar, Google Calendar and Outlook.
  - Zones with no city (Etc/...) show only the offset.
  - Rare zone data may differ between the browser and Python.
  - Two clock changes in one day are not handled.
  - City names are not translated.
  - `navigator.storage.persist()` behaviour differs by browser.

### M6: Device sync, design document only (f)
- Write `docs/sync-design.md`:
  - End-to-end encryption.
  - Any relay server only ever sees ciphertext.
  - Devices are paired with a QR code or a short code.
  - No accounts.
  - A threat model, metadata exposure (timing, size), conflict handling, and an option to switch it off.
- **No code in beta 0.2 or 0.3.** Building it needs a separate review.

## Decisions for the maintainer
- Passphrase UX:
  - The minimum length (currently 8 characters).
  - Whether to auto-lock after some idle time.
  - ~~Whether to offer an encrypted export as a backup~~ (done in beta 0.4).
- PBKDF2 or argon2id. PBKDF2 is built into WebCrypto and needs no extra code. argon2id resists GPU attacks better but needs a WebAssembly library (more code to audit, and the CSP would need `wasm-unsafe-eval`). **Default kept for 0.3, changeable:** PBKDF2 (600,000 rounds) and the current passphrase rules (at least 8 characters, typed twice).
- The second language. **Default for 0.3, changeable:** Spanish. It needs a native speaker's review before release [VERIFY].
- Group text or one message per person. A group text shows everyone's number to everyone; separate messages would avoid that but mean several hand-offs.
- Whether the cap of 6 counts the person using the app (currently it does not: up to 6 other people).
- Whether the CLI's console messages should be translated too.
- Whether to build the "who can make which time" grid.
- Whether the writing timer should also have a CLI form, and whether 10 and 20 minutes are the right choices.
- Beta 0.4: whether share links should ever carry names by default (now: never); whether a co-sign should allow more than two signatures (now: two); whether backups should also be offered from the CLI on a schedule (now: by hand only).
- Whether to test on real devices (iPhone and Android: `sms:` hand-off, calendar import, PWA install, screen readers) before calling it beta.

## Not changing
- No accounts, no scores, rankings or streaks, and nothing sent anywhere by the app.
- Code: MIT. Docs: CC-BY-4.0.
