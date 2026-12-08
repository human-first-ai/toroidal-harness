# SPDX-License-Identifier: MIT
# Contributor: Grok (Grokbot). Integration tests: the real CLI as a subprocess, and parity
# between the Python and browser (JavaScript) logic.
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest

APP = pathlib.Path(__file__).resolve().parents[1]
REPO = APP.parents[1]
CLI = [sys.executable, str(APP / "s2r.py")]
sys.path.insert(0, str(APP))
from s2r import invite  # noqa: E402
from s2r.records import NODE_V, PLAN_V, REFLECTION_V, errors  # noqa: E402


ENV = {k: v for k, v in dict(os.environ, TZ="America/Chicago").items() if k != "S2R_PASSPHRASE"}


def run(args, data_dir, stdin=None):
    return subprocess.run(CLI + ["--data-dir", str(data_dir)] + args, input=stdin, capture_output=True,
                          text=True, timeout=60, env=ENV)


class CliFlowTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = pathlib.Path(self.tmp.name) / "data"

    def tearDown(self):
        self.tmp.cleanup()

    def test_full_flow_ends_offline_and_keeps_no_number(self):
        r = run(["plan", "--title", "Lunch", "--kind", "in_person", "--place", "Corner cafe [sample]",
                 "--when", "2026-12-15T12:00", "--minutes", "45"], self.d)
        self.assertEqual(r.returncode, 0, r.stderr)
        pid = r.stdout.split()[1].rstrip(":")
        r = run(["invite", pid, "--ics", str(self.d / "lunch.ics"), "--sms"], self.d, stdin="555-0142\n")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("When: Tue Dec 15, 2026, 12:00 PM (45 min)\nTime zone: Chicago (UTC-6)\nLet me know if that works for you.", r.stdout)
        self.assertIn("sms:5550142?body=", r.stdout)
        self.assertIn("contact purged: True", r.stdout)
        for f in self.d.iterdir():
            if f.suffix == ".json":
                self.assertNotIn("0142", f.read_text(), f.name)
        self.assertIn("DTSTART;TZID=America/Chicago:20261215T120000", (self.d / "lunch.ics").read_text())  # 12:00 CST
        r = run(["invite", pid, "--sms", "--platform", "ios"], self.d, stdin="555-0142\n")
        self.assertIn("sms:5550142&body=", r.stdout)
        self.assertEqual(run(["done", pid], self.d).returncode, 0)
        r = run(["reflect", pid, "--next", "Ask about a hike"], self.d)
        self.assertEqual(r.returncode, 0, r.stderr)
        store = json.loads((self.d / "store.json").read_text())
        self.assertEqual(store["plans"][0]["status"], "happened")
        self.assertEqual(store["reflections"][0]["next_offline_step"], "Ask about a hike")
        r = run(["export-patterns"], self.d)
        self.assertEqual(r.returncode, 0, r.stderr)
        exported = (self.d / "patterns-export.json").read_text()
        self.assertNotIn("Lunch", exported); self.assertNotIn("Corner", exported)
        self.assertEqual(run(["wipe", "--yes"], self.d).returncode, 0)
        self.assertFalse((self.d / "store.json").exists())

    def test_bad_input_is_refused_with_exit_code_2(self):
        r = run(["plan", "--title", "X", "--when", "next week"], self.d)
        self.assertEqual(r.returncode, 2)
        self.assertIn("invalid plan", r.stderr)
        r = run(["reflect", "a1b2c3d4e5f6", "--next", "walk"], self.d)
        self.assertEqual(r.returncode, 2)

    def test_demo_runs_end_to_end(self):
        r = subprocess.run(CLI + ["demo"], capture_output=True, text=True, timeout=120)
        self.assertEqual(r.returncode, 0, r.stderr)
        for line in ("node manifest OK: screen-to-room-alpha (personal_edge)", "contact purged: True",
                     "phone number present in the store file: False", "x1_converged: True",
                     "x2_converged: True", "erased", "demo complete"):
            self.assertIn(line, r.stdout)


@unittest.skipUnless(shutil.which("node"), "node not installed")
class PythonJavaScriptParityTests(unittest.TestCase):
    # Both sides run with TZ=America/Chicago so local wall-clock times map to the same UTC instant.
    """The browser UI must enforce exactly what the Python side enforces."""

    def js(self, script):
        r = subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, text=True,
                           cwd=APP / "web", timeout=60, env=ENV)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    def test_manifest_checks_agree_on_every_protocol_example_and_fixture(self):
        files = sorted((REPO / "protocols/drtp-v1/examples").glob("*.json")) + \
            sorted((REPO / "protocols/drtp-v1/fixtures").glob("bad-*.json")) + [APP / "node.manifest.json"]
        docs = [json.loads(f.read_text()) for f in files]
        got = self.js("import {manifestErrors} from './core.mjs';"
                      f"console.log(JSON.stringify({json.dumps(docs)}.map(m => manifestErrors(m).length === 0)))")
        want = [not errors(NODE_V, d) for d in docs]
        self.assertEqual(got, want)
        self.assertEqual(sum(want), 4)  # 3 examples + the app manifest pass; 9 bad fixtures fail

    def test_record_checks_agree(self):
        sample = json.loads((APP / "sample/sample-store.json").read_text())
        p0 = sample["plans"][0]
        plans = sample["plans"] + [dict(p0, score=1), dict(p0, options=[]), dict(p0, duration_minutes=10),
                                   dict(p0, offline_step="video_feed"), {k: v for k, v in p0.items() if k != "title"}]
        r0 = sample["reflections"][0]
        refl = sample["reflections"] + [dict(r0, next_offline_step=""), dict(r0, rating=4),
                                        {k: v for k, v in r0.items() if k != "next_offline_step"}]
        got = self.js("import {planErrors, reflectionErrors} from './core.mjs';"
                      f"console.log(JSON.stringify([{json.dumps(plans)}.map(p => planErrors(p).length === 0),"
                      f"{json.dumps(refl)}.map(r => reflectionErrors(r).length === 0)]))")
        self.assertEqual(got, [[not errors(PLAN_V, p) for p in plans], [not errors(REFLECTION_V, r) for r in refl]])

    def test_sms_links_agree(self):
        body = "Dinner 🍝?\nYes & no #1"
        got = self.js("import {smsLink} from './core.mjs';"
                      f"console.log(JSON.stringify(['ios','android'].map(p => smsLink('5550123', {json.dumps(body)}, p))))")
        self.assertEqual(got, [invite.sms_link("5550123", body, p) for p in ("ios", "android")])

    def test_invite_text_and_calendar_file_agree(self):
        import datetime as dt
        sample = json.loads((APP / "sample/sample-store.json").read_text())
        from zoneinfo import ZoneInfo
        plans = sample["plans"] + [
            dict(sample["plans"][0], title="Tea, cake; talk", options=["2026-02-28T23:45"], duration_minutes=30),
            dict(sample["plans"][0], title="🍝 " * 30 + "folded", place="Home; the blue door 🚪", options=["2026-07-04T09:30"])]
        plans += [dict(sample["plans"][0], people=["Ana"]), dict(sample["plans"][0], people=["Ana", "Ben 🌻", "Cara"]),
                  dict(sample["plans"][1], people=["Dee", "Eli"], options=["2026-12-31T00:00"])]
        now = dt.datetime(2026, 12, 7, 12, 0, 0, tzinfo=dt.timezone.utc)
        for lang in ("en", "es"):
            with self.subTest(lang=lang):
                got = self.js("import {inviteText, ics} from './core.mjs'; import {merge} from './i18n.mjs';"
                              "import {readFileSync} from 'node:fs';"
                              "const rd = (l) => JSON.parse(readFileSync(`./i18n/${l}.json`, 'utf8'));"
                              f"const S = merge(rd('en'), rd('{lang}'));"
                              f"const ps = {json.dumps(plans)};"
                              "console.log(JSON.stringify(ps.map(p => [inviteText(p, S), ics(p, 0, new Date(Date.UTC(2026,11,7,12,0,0)))])))")
                want = [[invite.invite_text(p, lang, tz="America/Chicago"), invite.ics(p, 0, now=now, tz=ZoneInfo("America/Chicago"))] for p in plans]
                self.assertEqual(got, want)


if __name__ == "__main__":
    unittest.main()
