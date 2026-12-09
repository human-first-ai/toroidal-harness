# Screen-to-Room (beta 0.5.1)

*Contributor: Grok (Grokbot), 2026-12-07 / 2026-12-08. Code: MIT. This prose: CC-BY-4.0.* See `../../ALPHA.md` for the alpha scope and `../../BETA.md` for the beta plan.

Software does the logistics; the time goes offline. Plan an in-person meeting or a phone call, get the invite text and a calendar file, hand the message to your phone once, and afterwards write a short note with no ratings that ends with one next offline step. Everything stays on your device.

## Run it

```bash
python3 -m pip install -r apps/screen-to-room/requirements.txt   # numpy, jsonschema, cryptography

python3 apps/screen-to-room/s2r.py demo     # the whole flow in a temporary folder, then erased
python3 apps/screen-to-room/s2r.py serve    # web UI at http://127.0.0.1:8765/ (local only)
```

CLI, step by step (data in `~/.local/share/screen-to-room/` or `--data-dir DIR`):

```bash
S=apps/screen-to-room/s2r.py
python3 $S check                                   # validate the node manifest and the store
python3 $S load-sample                             # optional sample plans
python3 $S plan --title "Coffee and a walk" --kind in_person --place "The park" \
                --when 2026-12-12T09:30 --when 2026-12-13T10:00 --minutes 60 \
                --person Ana --person Ben                # optional: up to 6 first names
python3 $S list
python3 $S invite <id> --ics coffee.ics --sms      # reads up to 6 numbers (comma-separated) from the prompt; never saved
                                                   # add --platform ios for an iPhone; default android
python3 $S --lang es invite <id>                   # invite text and times in Spanish (or S2R_LANG=es)
python3 $S done <id>                               # or: done <id> --not-this-time; undo with: done <id> --undo
python3 $S reflect <id> --noticed "..." --next "Suggest a walk next week"
                --outside "..." --mine "..."                # optional: what you couldn't control / one small step that's yours
python3 $S export-patterns                         # optional; clipped, noised shares in a local file
python3 $S lab                                     # DRTP-v1.1 fixed-point properties
python3 $S backup --out my-backup.json             # encrypted backup file (asks for a backup passphrase,
                                                   # or S2R_BACKUP_PASSPHRASE); restore FILE [--replace] [--yes]
python3 $S share <id> --base http://127.0.0.1:8765/ # a link that carries the plan; add --names to include names
python3 $S open-link '<link>'                      # read a shared plan; nothing is saved unless you add --save
python3 $S keepsakes                               # woven-thread keepsakes and their signatures
python3 $S wipe --yes                              # erase everything (never needs the passphrase)
```

## Beta 0.2: passphrase lock, offline app, accessibility

- **Passphrase lock (optional, encryption at rest).**
  - The key comes from your passphrase through PBKDF2-HMAC-SHA256 (600,000 rounds, random 16-byte salt) and encrypts with AES-256-GCM (a fresh 12-byte IV on every save).
  - The web UI uses WebCrypto with a key that cannot be exported. Turn it on under "Your data". The page then opens on a lock screen each time.
  - The CLI uses the same envelope format, so a store moves between the two in either direction:
    ```bash
    S2R_PASSPHRASE='...' python3 $S protect      # or: python3 $S --ask-passphrase protect
    S2R_PASSPHRASE='...' python3 $S list         # every command then needs the passphrase
    S2R_PASSPHRASE='...' python3 $S unprotect    # back to plain JSON
    ```
  - **There is no recovery.** If you forget the passphrase, the data cannot be decrypted. "Erase everything" (`wipe --yes`) still works without it.
- **Installable and works offline.**
  - `manifest.webmanifest`, icons, and a service worker (`web/sw.js`) that caches the app files for this version.
  - Opened from 127.0.0.1, Chrome offers to install it, and it keeps working with no network.
  - Bump `VERSION` in `sw.js` whenever a cached file changes, or installed copies keep the old files.
  - Icons are drawn by `tools/make_icons.py`.
- **Accessibility.**
  - Checked against WCAG 2.0, 2.1 and 2.2 A/AA rules with axe-core, in every UI state, at desktop and phone sizes.
  - The whole flow works by keyboard, with visible focus, and opening a panel moves focus to it.
  - Every control has a screen-reader name, and status and error messages use live regions.
  - The layout reflows at 320 px and reduced motion is respected.
  - Real screen readers have not been tested [VERIFY].

## Beta 0.3: Spanish, and plans for up to 6 people

- **Translation.** Every UI string is in `web/i18n/en.json` and `web/i18n/es.json`. The page picks your saved choice, then your browser's language, then English, and has a language switch in the header. The CLI's `--lang` uses the same files for invite text and times. The Spanish text is machine-assisted and needs a native speaker's review [VERIFY].
- **Group plans.** A plan can name up to 6 people by first name or nickname. Names that look like phone numbers or emails are refused. With the passphrase lock on, names are encrypted with everything else. "Erase everything" removes them.
- **Group text hand-off.** Up to 6 numbers go into one text (`sms:N1,N2?body=` on Android, `sms:/open?addresses=N1,N2&body=` on iPhone [VERIFY on real phones]) and every number is purged straight after. Numbers are never stored, not even encrypted. In a group text everyone sees everyone's number, and the app says so.

## Beta 0.4 pass: what's in my hands

- The reflection step can ask two optional questions: "What happened that you couldn't control?" and "What's one small step that's yours?" No scores or ratings. The answers are encrypted with the passphrase lock when it is on, and "Erase everything" removes them.
- An optional writing timer (10 or 20 minutes) suggests writing freely, then rereading to keep the one line that matters. Nothing about the timer is stored, and it stops on save, lock and erase.

## Beta 0.4 fixes: what testers asked for, backups, share links, keepsakes

- **Invites and calendar files.**
  - Every time shows its year and the plan's time zone ("Time zone: Chicago (UTC-6)"). A plan keeps the zone it was made in (`tz`, an IANA name; `plan --tz` in the CLI).
  - One calendar file per time option, with a proper time zone block (`VTIMEZONE`) and `DTSTART;TZID=...`. The invite text goes into the event description. File names drop accents ("Café" becomes `cafe.ics`).
  - With one time option the closing line asks "Let me know if that works for you." Phone calls start "Want to talk?".
- **The form and the list.**
  - Each field gets its own error message, linked to the field and announced; focus moves to the first problem. Long titles are not cut off: a counter warns past 120 characters.
  - "It happened" and "Not this time" can be undone ("Back to planned"). Every change is announced and focus goes somewhere sensible. Buttons name their plan ("It happened: Coffee").
  - The invite box grows with its text. The layout holds at 200% zoom and 320 px. The focus ring and field borders meet 3:1 contrast.
  - The writing timer stays off until started, can pause and resume, and speaks only at start, pause, resume, 5 minutes left, 1 minute left and the end.
  - "Erase everything" keeps your language choice (it is a setting, not personal data).
- **Encrypted backup.** "Save backup file" writes `backup-YYYY-MM-DD.json`, sealed with its own passphrase in the same format as the lock (PBKDF2 600,000 rounds, AES-256-GCM). Opening one shows what it holds first, then merges by id (nothing already here changes) or replaces. A lost backup passphrase cannot be recovered, and the app says so. The app asks the browser to keep its data (`navigator.storage.persist()`) after you save your first plan or a backup; the browser decides.
- **Share a plan by link.** The plan travels in the part of the link after `#`, which browsers never send to a server. Names are left out unless you tick the box. The time zone travels too. Opening a link shows the plan in your own language and saves nothing until you choose to; the app makes no network call. (Beta 0.5: the link stays in the address bar until you decide, so a reload shows it again.)
- **Woven-thread keepsakes.** When a plan is marked "It happened", the app weaves a small picture with colours chosen from the plan's id, so the same plan always gives the same picture. (Beta 0.5: it no longer shows how many people came.) You can add a private note. Keepsakes are encrypted with the lock, go into backups, and are removed by "Erase everything". "Your loom" shows them together, with no counts. Every picture has alt text and a written description.
  - **Co-signing (optional, no server).** You can sign a keepsake (ECDSA P-256) and send a link; the other person checks it, adds their signature and sends a link back. Notes are never signed or shared. Beta 0.5: each keepsake gets its own key, encrypted with the lock and never in backups.
- **Not done here.** The 36 suggested Spanish wording changes wait for a native speaker. Only clear errors flagged by testers were fixed. All new Spanish strings need review [VERIFY].

## Beta 0.5.1 fixes: tester round 3

Fixes only; see `../../BETA.md` for the full list and what is deferred.

- **Safer delete.** Deleting a plan that has a reflection or a keepsake asks first and says what goes, and names a keepsake you both signed. "Undo delete" survives a reload: the last 5 deleted plans stay on this device for 24 hours (encrypted with the lock, never in backups), and each Undo brings back the newest.
- **Update notice only for a real update.** The page compares its version with the service worker's; a first install or the same version never shows "new version, reload".
- **Large text on narrow screens.** No sideways scrolling at 195 px with a 24 px or 32 px root font, in English and Spanish.
- **Screen readers.** Each "Show passphrase" button names its field. A wrong passphrase on a locked link is announced, again on a second try, and stays when the language changes. "Close" on the link panel goes back to the keepsake or plan it came from.
- **Older keepsakes.** Keepsakes made in beta 0.4 take their plan's date once ("Date corrected from the plan"), and their signatures and picture stay valid (the signed date is kept in `date_was`; `s2r keepsakes` shows it too).
- **Keepsake date.** For a plan with several times, an unsigned keepsake can say which time it happened at ("When did it happen?").
- **Texting on a computer.** "Open in messages" copies the invite and opens nothing; "Copy invite" is the main action.
- **Calendar files.** Yearly daylight-saving rules in the time zone block (see below).
- **Sample plans** follow the language until you edit them. Spanish strings [VERIFY native review].

## Beta 0.5 fixes: tester round 2

Bugs and privacy only; see `../../BETA.md` for the full list and what is deferred.

- **Links wait for you.** A shared link stays in the address bar until you save it, decline it, sign it or close it, so a reload shows it again. A link opened while the app is locked waits, and the lock screen says so. Opening a plan you already saved says "This plan is already in your plans". A plan can be deleted, with "Undo delete".
- **Who can read a link.** Anyone who has a plain link can read what is in it (title, place, times, and names if included); the app now says so. Tick "Lock the link with a passphrase" to make an `s1.` link that only opens with a passphrase you give the other person some other way (in the CLI: `share --lock`, and `open-link` asks for it or reads `$S2R_SHARE_PASSPHRASE`).
- **Fewer details in links and keepsakes.** Co-sign links, signatures and keepsakes no longer carry a people count. Every keepsake is signed with its own key. Backup screens say what kinds of things a backup holds, with no numbers.
- **Clearer errors.** A damaged backup says it is damaged; a wrong passphrase says so. Keepsakes carry the plan's date.
- **Easier to use.** Show/hide passphrase, text that follows your browser's font size, the time written out under each date field, a 12- or 24-hour clock setting ("Display", or `--clock` in the CLI), calmer timer focus, a "new version, reload" notice, and Spanish city names, file names and manifest [VERIFY native review].

## Privacy rules (enforced, and tested)

| Rule | Where |
|---|---|
| No scoring or ranking | node manifest `scoring_or_ranking_enabled: false`; record schemas reject `score`/`rating`/`rank` fields |
| Notes stay on the device | JSON file with 0600 permissions, or browser localStorage; no outbound network code; strict CSP; optional passphrase encryption (AES-256-GCM) |
| Transient contact TTL 0 | `TransientContact` and `TransientGroup` (Python and JS) purge every number at hand-off (max 6) and refuse to be serialised |
| No contact fields | record schemas have `additionalProperties: false` and no phone or email fields; optional `people` holds up to 6 first names and refuses digit runs and `@` |

## Tests

```bash
python3 -m unittest discover -s apps/screen-to-room/tests -v   # 154 unit + integration + parity (node for parity; icalendar optional)
node --test apps/screen-to-room/tests/core.test.mjs apps/screen-to-room/tests/vault.test.mjs apps/screen-to-room/tests/groups_i18n.test.mjs \
            apps/screen-to-room/tests/beta04.test.mjs apps/screen-to-room/tests/beta05.test.mjs \
            apps/screen-to-room/tests/beta051.test.mjs   # 56 tests
python3 apps/screen-to-room/tests/ui_browser_test.py             # 17 headless-Chrome checks; screenshots-out/
python3 apps/screen-to-room/tests/mobile_browser_test.py         # 36 checks: iPhone and Pixel emulation (needs icalendar)
python3 apps/screen-to-room/tests/encryption_browser_test.py     # 16 checks: passphrase lock, Python <-> browser
python3 apps/screen-to-room/tests/pwa_browser_test.py            # 22 checks: installable, offline (desktop + Pixel)
(cd apps/screen-to-room/tests && npm ci)                         # test-only axe-core 4.14.1, pinned
python3 apps/screen-to-room/tests/a11y_browser_test.py           # 35 checks: 14 axe scans, keyboard, names, reflow
python3 apps/screen-to-room/tests/i18n_browser_test.py           # 27 checks: pseudo-locale, Spanish at 320 px, 12 axe scans in Spanish
python3 apps/screen-to-room/tests/group_browser_test.py          # 24 checks: groups on iPhone + Pixel (cap, links, purge, encryption, erase)
python3 apps/screen-to-room/tests/reflect_browser_test.py        # 40 checks: reflection questions + timer (encryption, erase, pseudo-locale, Spanish 320 px, 8 axe scans)
python3 apps/screen-to-room/tests/fixes_browser_test.py          # 58 checks: beta 0.4 fixes (zones, calendar files, undo, field errors, 200% zoom, timer, contrast, axe en+es)
python3 apps/screen-to-room/tests/sharing_browser_test.py        # 64 checks: backups, share links, keepsakes and co-signing across two browsers, axe en+es at 320 px
python3 apps/screen-to-room/tests/fixes05_browser_test.py        # 62 checks: beta 0.5 fixes (hidden states, keepsake dates, delete + undo, timer focus, 195 px dates, backup wording, Spanish clock and cities)
python3 apps/screen-to-room/tests/links05_browser_test.py        # 52 checks: pending and duplicate links, locked links, per-keepsake keys, signatures, update notice
python3 apps/screen-to-room/tests/fixes051_browser_test.py       # 54 checks: beta 0.5.1 fixes (delete question + lasting undo, update notice, 195 px large text, toggle names, link errors, focus, 0.4 keepsakes, desktop texting, calendar rules, keepsake time, samples)
```

The browser tests use Playwright for Python and `/usr/bin/google-chrome`, like the repo's other browser tests. CI runs all of them.

## Layout

```
s2r.py            entry point
s2r/              cli, store, vault (encryption), records (schemas), invite (text, times, zones, .ics, TransientContact, TransientGroup),
                  share (links, backups), keepsake (weave, signatures), patterns, lab, server
schemas/          plan, reflection and keepsake JSON Schemas
web/              index.html, app.js, core.mjs (shared logic), vault.mjs (encryption), share.mjs, keepsake.mjs, i18n.mjs, i18n/ (en.json, es.json), style.css,
                  sw.js (offline), manifest.webmanifest, manifest.es.webmanifest, icons/
tools/            make_icons.py
sample/           sample store
node.manifest.json  this app's DRTP-v1 node manifest (personal_edge)
tests/            unit, integration/parity, Node, and browser tests
```

## Calendar file and text hand-off details

- **Calendar file (.ics):** RFC 5545, CRLF line endings, lines folded at 75 octets without splitting characters, a UID and a UTC DTSTAMP. Times are wall-clock times in the plan's time zone (`DTSTART;TZID=America/Chicago:...`), with a `VTIMEZONE` block, so any calendar app shows the same moment. Beta 0.5.1: the block has yearly rules (`RRULE`, e.g. `BYMONTH=3;BYDAY=2SU`) when the zone's clock changes follow one rule from the year before the event to five years after; otherwise it lists the real changes from the year before to the year after [VERIFY imports in Apple Calendar, Google Calendar and Outlook]. One file per time option; the invite text is the description. No attendees or contact details. A time that does not exist (skipped by a clock change) moves forward; a time that happens twice uses the first [VERIFY in more calendar apps].
- **Text hand-off:** the web UI detects the platform. iPhone and iPad get `sms:NUMBER&body=...`; Android and others get `sms:NUMBER?body=...` (RFC 5724). Groups use `sms:/open?addresses=N1,N2&body=...` on iPhone and `sms:N1,N2?body=...` elsewhere. The body is percent-encoded UTF-8, so emoji and line breaks survive. This has been checked in headless Chrome with iPhone and Pixel emulation, not on real phones [VERIFY].
