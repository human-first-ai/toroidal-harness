# Screen-to-Room (alpha 0.1)

*Contributor: Grok (Grokbot), 2026-12-07. Code: MIT. This prose: CC-BY-4.0.* See `../../ALPHA.md` for the scope.

Software does the logistics; the time goes offline. Plan an in-person meeting or a phone call, get the invite text and a calendar file, hand the message to your phone once, and afterwards write a short note with no ratings that ends with one next offline step. Everything stays on your device.

## Run it

```bash
python3 -m pip install -r apps/screen-to-room/requirements.txt   # numpy, jsonschema

python3 apps/screen-to-room/s2r.py demo     # the whole flow in a temporary folder, then erased
python3 apps/screen-to-room/s2r.py serve    # web UI at http://127.0.0.1:8765/ (local only)
```

CLI, step by step (data in `~/.local/share/screen-to-room/` or `--data-dir DIR`):

```bash
S=apps/screen-to-room/s2r.py
python3 $S check                                   # validate the node manifest and the store
python3 $S load-sample                             # optional sample plans
python3 $S plan --title "Coffee and a walk" --kind in_person --place "The park" \
                --when 2026-12-12T09:30 --when 2026-12-13T10:00 --minutes 60
python3 $S list
python3 $S invite <id> --ics coffee.ics --sms      # reads the number from the prompt; never saved
                                                   # add --platform ios for an iPhone (sms:N&body=); default android (sms:N?body=)
python3 $S done <id>                               # or: done <id> --not-this-time
python3 $S reflect <id> --noticed "..." --next "Suggest a walk next week"
python3 $S export-patterns                         # optional; clipped, noised shares in a local file
python3 $S lab                                     # DRTP-v1.1 fixed-point properties
python3 $S wipe --yes                              # erase everything
```

## Privacy rules (enforced, and tested)

| Rule | Where |
|---|---|
| No scoring or ranking | node manifest `scoring_or_ranking_enabled: false`; record schemas reject `score`/`rating`/`rank` fields |
| Notes stay on the device | JSON file with 0600 permissions, or browser localStorage; no outbound network code; strict CSP |
| Transient contact TTL 0 | `TransientContact` (Python and JS) purges the number at hand-off and refuses to be serialised |
| No identity fields | record schemas have `additionalProperties: false` and no name, phone or email fields |

## Tests

```bash
python3 -m unittest discover -s apps/screen-to-room/tests -v   # 37 unit + integration (node for parity; icalendar optional)
node --test apps/screen-to-room/tests/core.test.mjs              # 9 browser-logic tests
python3 apps/screen-to-room/tests/ui_browser_test.py             # 17 headless-Chrome checks; screenshots-out/
python3 apps/screen-to-room/tests/mobile_browser_test.py         # 36 checks: iPhone and Pixel emulation (needs icalendar)
```

The browser test uses Playwright for Python and `/usr/bin/google-chrome`, like the repo's other browser tests.

## Layout

```
s2r.py            entry point
s2r/              cli, store, records (schemas), invite (text, .ics, TransientContact), patterns, lab, server
schemas/          plan and reflection JSON Schemas
web/              index.html, app.js, core.mjs (shared logic), style.css
sample/           sample store
node.manifest.json  this app's DRTP-v1 node manifest (personal_edge)
tests/            unit, integration/parity, Node, and browser tests
```

## Calendar file and text hand-off details

- **Calendar file (.ics):** RFC 5545, CRLF line endings, lines folded at 75 octets without splitting characters, a UID and a UTC DTSTAMP. Times you enter are local wall-clock times; the file stores them in UTC (`...Z`), so any calendar app shows the same moment. No attendees or contact details.
- **Text hand-off:** the web UI detects the platform. iPhone and iPad get `sms:NUMBER&body=...`; Android and others get `sms:NUMBER?body=...` (RFC 5724). The body is percent-encoded UTF-8, so emoji and line breaks survive. This has been checked in headless Chrome with iPhone and Pixel emulation, not on real phones [VERIFY].
