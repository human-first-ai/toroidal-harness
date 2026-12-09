# SPDX-License-Identifier: MIT
# Contributor: Grok (Grokbot). Unit tests for the Screen-to-Room alpha (Python side).
# Run from the repo root: python3 -m unittest discover -s apps/screen-to-room/tests -v
import copy
import json
import os
import pathlib
import pickle
import stat
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request

import numpy as np

APP = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP))
from s2r import invite, patterns  # noqa: E402
from s2r.paths import SAMPLE_STORE, SCHEMA_DIR  # noqa: E402
from s2r.records import PLAN_V, REFLECTION_V, RecordError, errors, load_node_manifest  # noqa: E402
from s2r.server import make_server  # noqa: E402
from s2r.store import Store  # noqa: E402

from zoneinfo import ZoneInfo  # noqa: E402

CHICAGO = ZoneInfo("America/Chicago")
SAMPLE = json.loads(SAMPLE_STORE.read_text())
PLAN = SAMPLE["plans"][0]


class RecordTests(unittest.TestCase):
    def test_sample_store_is_valid(self):
        for p in SAMPLE["plans"]:
            self.assertEqual(errors(PLAN_V, p), [])
        for r in SAMPLE["reflections"]:
            self.assertEqual(errors(REFLECTION_V, r), [])

    def test_plan_must_name_an_offline_step(self):
        p = copy.deepcopy(PLAN); del p["offline_step"]
        self.assertTrue(errors(PLAN_V, p))
        p["offline_step"] = "video_feed"
        self.assertTrue(errors(PLAN_V, p))

    def test_no_score_or_identity_fields_can_be_added(self):
        for extra in ({"score": 3}, {"rating": 5}, {"rank": 1}, {"phone": "555-0123"}, {"email": "a@example.org"}):
            p = dict(PLAN, **extra)
            with self.subTest(extra=extra):
                self.assertTrue(errors(PLAN_V, p))
                r = dict(SAMPLE["reflections"][0], **extra)
                self.assertTrue(errors(REFLECTION_V, r))

    def test_schemas_define_no_score_rating_rank_or_contact_fields(self):
        banned = ("score", "rating", "rank", "phone", "email", "name")
        for f in SCHEMA_DIR.glob("*.json"):
            props = json.loads(f.read_text())["properties"]
            with self.subTest(schema=f.name):
                self.assertFalse([k for k in props if any(b in k for b in banned)])

    def test_reflection_needs_a_next_offline_step(self):
        r = copy.deepcopy(SAMPLE["reflections"][0]); r["next_offline_step"] = ""
        self.assertTrue(errors(REFLECTION_V, r))
        del r["next_offline_step"]
        self.assertTrue(errors(REFLECTION_V, r))

    def test_plan_limits(self):
        for bad in ({"options": []}, {"options": ["2026-12-12T09:30"] * 4}, {"options": ["tomorrow"]},
                    {"duration_minutes": 5}, {"duration_minutes": 600}, {"title": ""}):
            with self.subTest(bad=bad):
                self.assertTrue(errors(PLAN_V, dict(PLAN, **bad)))


class NodeManifestTests(unittest.TestCase):
    def test_app_manifest_passes(self):
        m = load_node_manifest()
        self.assertEqual(m["domain_lane"], "personal_edge")
        self.assertIs(m["scoring_or_ranking_enabled"], False)

    def test_app_refuses_a_permissive_manifest(self):
        good = load_node_manifest()
        cases = {"scoring on": dict(good, scoring_or_ranking_enabled=True),
                 "contacts kept 30s": dict(good, privacy_policy=dict(good["privacy_policy"], transient_contact_ttl_seconds=30))}
        for label, m in cases.items():
            with self.subTest(label), tempfile.TemporaryDirectory() as d:
                f = pathlib.Path(d) / "m.json"; f.write_text(json.dumps(m))
                with self.assertRaises(RecordError):
                    load_node_manifest(f)


class TransientContactTests(unittest.TestCase):
    def test_ttl_must_be_zero(self):
        with self.assertRaises(ValueError):
            invite.TransientContact("555-0123", ttl_seconds=60)

    def test_number_is_purged_at_hand_off(self):
        c = invite.TransientContact("555-0123")
        self.assertFalse(c.purged)
        link = c.hand_off("hello there")
        self.assertEqual(link, "sms:5550123?body=hello%20there")
        self.assertTrue(c.purged)
        self.assertNotIn("5550123", repr(c) + str(c) + str(vars(c)))
        with self.assertRaises(RuntimeError):
            c.hand_off("again")

    def test_platform_link_formats_and_encoding(self):
        body = "Dinner 🍝?\nYes & no #1"
        a = invite.TransientContact("555-0123").hand_off(body, "android")
        i = invite.TransientContact("555-0123").hand_off(body, "ios")
        self.assertTrue(a.startswith("sms:5550123?body="))
        self.assertTrue(i.startswith("sms:5550123&body="))
        enc = "Dinner%20%F0%9F%8D%9D%3F%0AYes%20%26%20no%20%231"
        self.assertTrue(a.endswith(enc) and i.endswith(enc))
        with self.assertRaises(ValueError):
            invite.TransientContact("555-0123").hand_off(body, "desktop")

    def test_number_cannot_be_printed_or_serialised(self):
        c = invite.TransientContact("555-0123")
        self.assertNotIn("0123", repr(c))
        with self.assertRaises(TypeError):
            pickle.dumps(c)
        with self.assertRaises(TypeError):
            json.dumps(c)

    def test_rejects_non_numbers(self):
        for bad in ("hello", "", "12", "a@example.org"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                invite.TransientContact(bad)


class InviteTests(unittest.TestCase):
    def test_invite_text(self):
        t = invite.invite_text(PLAN, tz="America/Chicago")  # explicit: CI machines run in UTC
        self.assertIn("Coffee and a walk, in person.", t)
        self.assertIn("1. Sat Dec 12, 2026, 9:30 AM", t)  # beta 0.4: the year is in the invite
        self.assertIn("2. Sun Dec 13, 2026, 10:00 AM", t)
        self.assertIn("\nTime zone: Chicago (UTC-6)\n", t)  # and the time zone
        self.assertTrue(t.endswith("Reply with what works for you."))
        self.assertIn("\nTime zone: UTC\n", invite.invite_text(PLAN, tz="UTC"))

    def test_ics_is_minimal_and_correct(self):
        s = invite.ics(PLAN, 0, tz=CHICAGO)
        self.assertTrue(s.startswith("BEGIN:VCALENDAR\r\n") and s.endswith("END:VCALENDAR\r\n"))
        # Beta 0.4: wall-clock time in the plan's zone, with a VTIMEZONE (09:30 CST = 15:30 UTC).
        self.assertIn("DTSTART;TZID=America/Chicago:20261212T093000\r\n", s)
        self.assertIn("DTEND;TZID=America/Chicago:20261212T103000\r\n", s)
        self.assertIn("BEGIN:VTIMEZONE\r\nTZID:America/Chicago\r\n", s)
        self.assertIn("PRODID:-//human-first-ai//screen-to-room 0.5//EN\r\n", s)
        self.assertIn("LOCATION:The park by the library [sample]\r\n", s)
        for banned in ("ATTENDEE", "ORGANIZER", "MAILTO", "TEL"):
            self.assertNotIn(banned, s.upper())

    def test_ics_escapes_text(self):
        s = invite.ics(dict(PLAN, title="Tea, cake; talk"), 1, tz=CHICAGO)
        self.assertIn("SUMMARY:Tea\\, cake\\; talk", s)
        self.assertIn("DTSTART;TZID=America/Chicago:20261213T100000", s)

    def test_ics_daylight_saving_offset(self):
        s = invite.ics(dict(PLAN, options=["2026-07-04T09:30"]), 0, tz=CHICAGO)
        self.assertIn("DTSTART;TZID=America/Chicago:20260704T093000", s)
        # CDT is UTC-5 in July. Beta 0.5.1: the change is a yearly rule (second Sunday of March), from the year before.
        self.assertIn("BEGIN:DAYLIGHT\r\nDTSTART:20250309T020000\r\nRRULE:FREQ=YEARLY;BYMONTH=3;BYDAY=2SU\r\nTZOFFSETFROM:-0600\r\nTZOFFSETTO:-0500", s)

    def test_ics_folds_long_lines_at_75_octets_without_splitting_characters(self):
        title = "🍝" * 40 + " plus a long tail of plain words to push past the limit"
        s = invite.ics(dict(PLAN, title=title), 0, tz=CHICAGO)
        lines = s.split("\r\n")
        self.assertTrue(all(len(line.encode()) <= 75 for line in lines))
        self.assertTrue(any(line.startswith(" ") for line in lines))
        unfolded = s.replace("\r\n ", "")
        self.assertIn("SUMMARY:" + title + "\r\n", unfolded)

    def test_ics_parses_with_icalendar_if_available(self):
        try:
            import icalendar
        except ImportError:
            self.skipTest("icalendar not installed")
        import datetime as dt
        title = "Dinner 🍝, long enough that the summary line has to be folded by the writer"
        cal = icalendar.Calendar.from_ical(invite.ics(dict(PLAN, title=title), 0, tz=CHICAGO))
        ev = list(cal.walk("VEVENT"))[0]
        self.assertEqual(ev.decoded("DTSTART"), dt.datetime(2026, 12, 12, 15, 30, tzinfo=dt.timezone.utc))
        self.assertEqual(str(ev["SUMMARY"]), title)
        self.assertEqual(ev.decoded("DTSTAMP").utcoffset(), dt.timedelta(0))


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(pathlib.Path(self.tmp.name) / "data")

    def tearDown(self):
        self.tmp.cleanup()

    def test_owner_only_permissions(self):
        self.store.add_plan(dict(PLAN))
        self.assertEqual(stat.S_IMODE(os.stat(self.store.path).st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(os.stat(self.store.dir).st_mode), 0o700)

    def test_refuses_invalid_records(self):
        with self.assertRaises(RecordError):
            self.store.add_plan(dict(PLAN, score=4))
        self.assertFalse(self.store.path.exists())

    def test_reflection_must_refer_to_a_plan(self):
        with self.assertRaises(RecordError):
            self.store.add_reflection(dict(SAMPLE["reflections"][0]))

    def test_status_and_wipe(self):
        self.store.add_plan(dict(PLAN))
        self.assertEqual(self.store.set_status(PLAN["id"], "happened")["status"], "happened")
        self.assertTrue(self.store.wipe())
        self.assertFalse(self.store.path.exists())
        self.assertFalse(self.store.wipe())

    def test_tampered_store_is_rejected(self):
        self.store.add_plan(dict(PLAN))
        d = json.loads(self.store.path.read_text()); d["plans"][0]["rating"] = 5
        self.store.path.write_text(json.dumps(d))
        with self.assertRaises(RecordError):
            self.store.load()


class PatternTests(unittest.TestCase):
    def test_structural_vector(self):
        v = patterns.structural_vector(SAMPLE)
        np.testing.assert_allclose(v, [0.5, 0.0, 0.5, 0.5, 0.5])
        np.testing.assert_allclose(patterns.structural_vector({"plans": [], "reflections": []}), np.zeros(5))

    def test_export_contains_only_noised_shares(self):
        out = patterns.export(SAMPLE, load_node_manifest(), rng=np.random.default_rng(0))
        self.assertEqual(list(out["fields"]), patterns.FIELDS)
        blob = json.dumps(out)
        for p in SAMPLE["plans"]:
            for v in (p["id"], p["title"], p.get("place", "@@"), *p["options"]):
                self.assertNotIn(v, blob)
        self.assertEqual(out["noise_multiplier"], 1.2)


class ServerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.httpd = make_server(0)
        cls.port = cls.httpd.server_address[1]
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown(); cls.httpd.server_close()

    def get(self, path):
        return urllib.request.urlopen(f"http://127.0.0.1:{self.port}{path}", timeout=5)

    def test_binds_loopback_only(self):
        self.assertEqual(self.httpd.server_address[0], "127.0.0.1")

    def test_serves_allow_list_with_csp(self):
        for path in ("/", "/app.js", "/core.mjs", "/style.css", "/node.manifest.json"):
            with self.subTest(path=path):
                r = self.get(path)
                self.assertEqual(r.status, 200)
                self.assertIn("connect-src 'self'", r.headers["Content-Security-Policy"])
                self.assertEqual(r.headers["Cache-Control"], "no-store")

    def test_everything_else_is_404(self):
        for path in ("/s2r/cli.py", "/../README.md", "/%2e%2e/LICENSE", "/sample/sample-store.json", "/api"):
            with self.subTest(path=path), self.assertRaises(urllib.error.HTTPError) as cm:
                self.get(path)
            self.assertEqual(cm.exception.code, 404)


class NoNetworkTests(unittest.TestCase):
    def test_no_outbound_network_code_or_external_urls(self):
        allowed = ("http://127.0.0.1", "https://json-schema.org/draft/2020-12/schema",
                   "http://www.w3.org/2000/svg")  # the SVG XML namespace name (never fetched)
        web = [f for f in (APP / "web").rglob("*") if f.suffix in (".html", ".js", ".mjs", ".css", ".webmanifest", ".json")]
        files = list((APP / "s2r").glob("*.py")) + web + [APP / "s2r.py"]
        self.assertTrue(any(f.name == "sw.js" for f in files))
        for f in files:
            text = f.read_text()
            with self.subTest(f=f.name):
                for banned in ("urllib.request", "import requests", "from requests", "socket.create_connection",
                               "XMLHttpRequest", "WebSocket", "sendBeacon", "EventSource", "RTCPeerConnection"):
                    self.assertNotIn(banned, text)
                for token in text.replace('"', " ").replace("'", " ").replace("(", " ").split():
                    if token.startswith(("http://", "https://")):
                        self.assertTrue(token.startswith(allowed), token)


if __name__ == "__main__":
    unittest.main()
