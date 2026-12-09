# SPDX-License-Identifier: MIT
# Contributor: Grok (Grokbot), 2026-12-08. Beta 0.5.1: fixes from beta round 3, Python side and parity:
# - calendar files: VTIMEZONE with yearly RRULEs (checked against Python's own zone data, date by date),
#   the same bytes from the browser code, and a safe fallback for zones without one rule;
# - beta 0.4 keepsakes re-dated from their plan, with "date_was" keeping the date their signatures cover;
# - the version (0.5.1) and the page/worker version handshake constant.
import datetime as dt
import json
import pathlib
import re
import subprocess
import sys
import tempfile
import unittest
import zoneinfo

APP = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP))
sys.path.insert(0, str(APP / "tests"))
from cryptography.hazmat.primitives import hashes  # noqa: E402
from cryptography.hazmat.primitives.asymmetric import ec  # noqa: E402
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature  # noqa: E402
from s2r import __version__, invite, keepsake  # noqa: E402
from s2r.records import KEEPSAKE_V, errors  # noqa: E402
from s2r.share import b64url_encode  # noqa: E402
from s2r.store import Store  # noqa: E402
from test_beta04 import CLI, ENV, node  # noqa: E402

WEB = APP / "web"
EN = json.loads((WEB / "i18n/en.json").read_text(encoding="utf-8"))
ES = json.loads((WEB / "i18n/es.json").read_text(encoding="utf-8"))
BASE = {"id": "a1b2c3d4e5f6", "title": "Cena", "offline_step": "in_person", "duration_minutes": 60,
        "status": "planned", "created": "2026-01-01"}
RULE_ZONES = ["America/Chicago", "America/New_York", "Europe/Madrid", "Europe/London", "Australia/Sydney",
              "Pacific/Auckland", "Pacific/Chatham", "America/St_Johns"]
FIXED_ZONES = ["America/Mexico_City", "America/Bogota", "Asia/Kolkata", "UTC"]


def vcal(tz, option="2026-07-04T09:30"):
    import icalendar
    return icalendar.Calendar.from_ical(invite.ics(dict(BASE, options=[option]), 0, tz=tz))


def sign_v1(k, key):
    """A beta 0.4 (v1) signature, made the way beta 0.4 made it."""
    r, s = decode_dss_signature(key.sign(keepsake.keepsake_message(k, 1), ec.ECDSA(hashes.SHA256())))
    return {"pub": keepsake.public_raw(key), "sig": b64url_encode(r.to_bytes(32, "big") + s.to_bytes(32, "big"))}


class VtimezoneTests(unittest.TestCase):
    def test_rule_zones_use_yearly_rrules(self):
        lines = invite.vtimezone("America/Chicago", 2026)
        self.assertIn("RRULE:FREQ=YEARLY;BYMONTH=3;BYDAY=2SU", lines)
        self.assertIn("RRULE:FREQ=YEARLY;BYMONTH=11;BYDAY=1SU", lines)
        self.assertIn("RRULE:FREQ=YEARLY;BYMONTH=3;BYDAY=-1SU", invite.vtimezone("Europe/Madrid", 2026))
        self.assertIn("RRULE:FREQ=YEARLY;BYMONTH=10;BYDAY=1SU", invite.vtimezone("Australia/Sydney", 2026))
        # Starts the year before the event, so early-year events are covered too.
        self.assertIn("DTSTART:20250309T020000", lines)
        for z in RULE_ZONES:
            self.assertEqual(sum(x.startswith("RRULE:") for x in invite.vtimezone(z, 2026)), 2, z)

    def test_calendar_apps_get_every_year_right(self):
        # Read the file the way a calendar library does and compare with Python's zone data, 2025 to 2031.
        for z in RULE_ZONES + FIXED_ZONES:
            tz, ref, bad = vcal(z).walk("VTIMEZONE")[0].to_tz(), zoneinfo.ZoneInfo(z), []
            for y in range(2025, 2032):
                for m in range(1, 13):
                    for d in (1, 8, 15, 22, 28):
                        t = dt.datetime(y, m, d, 12)
                        if t.replace(tzinfo=tz).utcoffset() != t.replace(tzinfo=ref).utcoffset():
                            bad.append(t.date().isoformat())
            self.assertEqual(bad, [], z)

    def test_zones_without_changes_get_one_fixed_observance(self):
        for z in FIXED_ZONES:
            lines = invite.vtimezone(z, 2026)
            self.assertFalse(any(x.startswith("RRULE:") for x in lines), z)
            self.assertEqual(lines.count("BEGIN:STANDARD"), 1, z)

    def test_zones_without_one_rule_fall_back_to_actual_changes(self):
        # Casablanca's changes move with Ramadan: no RRULE, the real changes from the year before to the year after.
        lines = invite.vtimezone("Africa/Casablanca", 2026)
        self.assertFalse(any(x.startswith("RRULE:") for x in lines))
        starts = [x for x in lines if x.startswith("DTSTART:20")]
        real = [invite._wall_stamp(x["at"], x["from"]) for y in (2025, 2026, 2027) for x in invite.zone_transitions("Africa/Casablanca", y)]
        self.assertEqual([x[len("DTSTART:"):] for x in starts], real)
        self.assertTrue(any(x.startswith("2025") for x in real))
        tz, ref = vcal("Africa/Casablanca", "2026-03-01T12:00").walk("VTIMEZONE")[0].to_tz(), zoneinfo.ZoneInfo("Africa/Casablanca")
        for day in ("2026-01-10", "2026-03-01", "2026-06-01", "2026-12-01"):
            t = dt.datetime.fromisoformat(day + "T12:00")
            self.assertEqual(t.replace(tzinfo=tz).utcoffset(), t.replace(tzinfo=ref).utcoffset(), day)

    def test_browser_and_python_write_the_same_vtimezone(self):
        zones = RULE_ZONES + FIXED_ZONES + ["Africa/Casablanca"]
        js = node("import { vtimezone } from './core.mjs';"
                  f"console.log(JSON.stringify({json.dumps(zones)}.map((z) => vtimezone(z, 2026))))")
        self.assertEqual(js, [invite.vtimezone(z, 2026) for z in zones])


class RedateTests(unittest.TestCase):
    def setUp(self):
        self.key = ec.generate_private_key(ec.SECP256R1())
        self.plan = dict(BASE, options=["2025-12-05T18:00", "2025-12-06T18:00"], status="happened")
        self.k = {"id": "0a1b2c3d4e5f", "plan_id": BASE["id"], "date": "2025-12-20", "title": "Cena", "kind": "in_person", "threads": 3}

    def test_04_keepsake_takes_the_plan_date_and_keeps_its_signature(self):
        k = dict(self.k); k["sigs"] = [sign_v1(k, self.key)]
        self.assertTrue(keepsake.redate(k, self.plan, invite.happened_date(self.plan)))
        self.assertEqual((k["date"], k["date_was"]), ("2025-12-06", "2025-12-20"))
        self.assertEqual(errors(KEEPSAKE_V, k), [])
        self.assertTrue(keepsake.verify(k, k["sigs"][0]))
        self.assertEqual(keepsake.sig_form(k, k["sigs"][0]), {"version": 1, "date": "2025-12-20"})
        # Once only, and a tampered title still fails.
        self.assertFalse(keepsake.redate(k, self.plan, "2025-12-05"))
        self.assertFalse(keepsake.verify(dict(k, title="Otra"), k["sigs"][0]))

    def test_only_04_keepsakes_of_happened_plans_change(self):
        new = {x: v for x, v in self.k.items() if x != "threads"}
        self.assertFalse(keepsake.redate(new, self.plan, "2025-12-06"))
        self.assertFalse(keepsake.redate(dict(self.k), dict(self.plan, status="planned"), "2025-12-06"))
        self.assertFalse(keepsake.redate(dict(self.k, date="2025-12-06"), self.plan, "2025-12-06"))
        self.assertFalse(keepsake.redate(dict(self.k), None, "2025-12-06"))

    def test_schema_accepts_date_was_only_as_a_date(self):
        self.assertEqual(errors(KEEPSAKE_V, dict(self.k, date_was="2025-12-01")), [])
        self.assertTrue(errors(KEEPSAKE_V, dict(self.k, date_was="Dec 1")))

    def test_browser_and_python_agree_on_redate_and_signatures(self):
        k = dict(self.k); k["sigs"] = [sign_v1(k, self.key)]
        got = node("import { redate, verifySig, sigForm } from './keepsake.mjs';"
                   f"const k = {json.dumps(k)}, plan = {json.dumps(self.plan)};"
                   "const changed = redate(k, plan, '2025-12-06');"
                   "console.log(JSON.stringify([changed, k.date, k.date_was, await verifySig(k, k.sigs[0]), await sigForm(k, k.sigs[0]),"
                   " await verifySig({ ...k, date_was: undefined }, k.sigs[0])]))")
        self.assertEqual(got, [True, "2025-12-06", "2025-12-20", True, {"version": 1, "date": "2025-12-20"}, False])

    def test_store_redates_once_on_load_and_cli_says_so(self):
        k = dict(self.k); k["sigs"] = [sign_v1(k, self.key)]
        with tempfile.TemporaryDirectory() as t:
            d = pathlib.Path(t) / "data"; d.mkdir()
            (d / "store.json").write_text(json.dumps({"version": 1, "plans": [self.plan], "reflections": [], "keepsakes": [k]}))
            got = Store(d).load()["keepsakes"][0]
            self.assertEqual((got["date"], got["date_was"]), ("2025-12-06", "2025-12-20"))
            self.assertEqual(json.loads((d / "store.json").read_text())["keepsakes"][0]["date_was"], "2025-12-20")  # saved
            r = subprocess.run(CLI + ["--data-dir", str(d), "keepsakes"], capture_output=True, text=True, env=ENV, timeout=120)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("2025-12-06", r.stdout); self.assertIn("valid", r.stdout)
            self.assertIn("date corrected from the plan; was 2025-12-20", r.stdout)


class VersionTests(unittest.TestCase):
    def test_version_051(self):
        self.assertEqual(__version__, "0.5.1-beta.dev0")
        self.assertIn('APP_VERSION = "0.5.1"', (WEB / "core.mjs").read_text())
        self.assertEqual(EN["app.tag"], "beta 0.5.1 preview")
        self.assertEqual(ES["app.tag"], "beta 0.5.1 preliminar")
        self.assertIn("beta 0.5.1 preview", (WEB / "index.html").read_text())

    def test_page_and_worker_versions_match(self):
        sw = re.search(r'const VERSION = "([^"]+)"', (WEB / "sw.js").read_text()).group(1)
        page = re.search(r'const SHELL_VERSION = "([^"]+)"', (WEB / "app.js").read_text()).group(1)
        self.assertEqual(sw, page)
        self.assertRegex(sw, r"^s2r-shell-0\.5\.1-\d+$")

    def test_new_strings_in_both_languages(self):
        keys = ["pass.show_named", "pass.show_in", "sms.desktop_note", "btn.undo_delete_named", "delete.confirm", "delete.item_reflection",
                "delete.item_keepsake", "delete.item_keepsake_signed", "delete.item_keepsake_cosigned", "delete.kept",
                "keepsake.redated", "keepsake.when_label", "keepsake.when_hint", "keepsake.date_saved"]
        for k in keys:
            self.assertIn(k, EN); self.assertIn(k, ES); self.assertNotEqual(EN[k], ES[k], k)
        self.assertIn("24", EN["status.deleted"]); self.assertIn("24", ES["status.deleted"])


if __name__ == "__main__":
    unittest.main()
