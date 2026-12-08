# SPDX-License-Identifier: MIT
# Contributor: Grok (Grokbot). Beta 0.3 tests for plans with up to 6 people: the cap and name rules
# (Python schema and browser code agree), the group text hand-off (formats, purge, TTL 0), the CLI,
# encryption of names at rest, the pattern export, and erase.
import json
import os
import pathlib
import pickle
import shutil
import subprocess
import sys
import tempfile
import unittest
import urllib.parse

APP = pathlib.Path(__file__).resolve().parents[1]
CLI = [sys.executable, str(APP / "s2r.py")]
sys.path.insert(0, str(APP))
from s2r import invite, patterns, vault  # noqa: E402
from s2r.records import PLAN_V, errors, load_node_manifest  # noqa: E402
from s2r.store import Store  # noqa: E402

BASE = {"id": "a1b2c3d4e5f6", "title": "Picnic", "offline_step": "in_person", "options": ["2026-12-20T12:00"],
        "duration_minutes": 90, "status": "planned", "created": "2026-12-08"}
ENV = {k: v for k, v in dict(os.environ, TZ="America/Chicago").items() if k not in ("S2R_PASSPHRASE", "S2R_LANG")}
PEOPLE_CASES = [
    ["Ana"], ["Ana", "Ben", "Cara", "Dee", "Eli", "Fay"], ["José", "Zoë 🌻", "Mary Ann", "O'Neil", "Li-Na", "R2"],
    ["Ana", "Ben", "Cara", "Dee", "Eli", "Fay", "Gus"],  # 7: over the cap
    [], ["Ana", "Ana"], [""], [" Ana"], ["Ana "], ["555-0101"], ["5550101"], ["ana@example.org"], ["Ana\nBen"],
    ["x" * 40], ["x" * 41], ["🌻" * 40], ["Room 101"], [7],
]


class CapAndNameRuleTests(unittest.TestCase):
    def test_schema_cases(self):
        valid = [not errors(PLAN_V, dict(BASE, people=c)) for c in PEOPLE_CASES]
        self.assertEqual(valid, [True, True, True, False, False, False, False, False, False, False, False, False, False,
                                 True, False, True, False, False])

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_browser_code_agrees_with_schema(self):
        plans = [dict(BASE, people=c) for c in PEOPLE_CASES]
        r = subprocess.run(["node", "--input-type=module", "-e",
                            "import {planErrors} from './core.mjs';"
                            f"console.log(JSON.stringify({json.dumps(plans)}.map(p => planErrors(p).length === 0)))"],
                           capture_output=True, text=True, cwd=APP / "web", timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(r.stdout), [not errors(PLAN_V, p) for p in plans])


class TransientGroupTests(unittest.TestCase):
    def test_cap_ttl_and_bad_numbers(self):
        for numbers, code in ((["555-0101"] * 7, "too_many"), ([], "none"), (["555-0101", "hello"], "bad_number")):
            with self.assertRaises(invite.TransientGroupError) as cm:
                invite.TransientGroup(numbers)
            self.assertEqual(cm.exception.code, code)
        with self.assertRaises(invite.TransientGroupError):
            invite.TransientGroup(["555-0101"], ttl_seconds=60)
        self.assertEqual(invite.TransientGroup.parse("555-0101; 555-0102,\n555-0103").size, 3)

    def test_hand_off_purges_every_number(self):
        g = invite.TransientGroup.parse(", ".join(f"555-01{i:02d}" for i in range(1, 7)))
        self.assertEqual(g.size, 6)
        with self.assertRaises(TypeError):
            pickle.dumps(g)
        link = g.hand_off("hi", "android")
        self.assertTrue(link.startswith("sms:5550101,5550102,5550103,5550104,5550105,5550106?body="))
        self.assertTrue(g.purged)
        self.assertNotIn("0101", repr(g) + str(vars(g)))
        with self.assertRaises(RuntimeError):
            g.hand_off("again")

    def test_link_formats(self):
        body = "¡Hola, Ana y Ben! 🍝\nCena & más #1"
        enc = urllib.parse.quote(body, safe="")
        self.assertEqual(invite.sms_group_link(["5550101", "+15550102"], body, "android"), f"sms:5550101,+15550102?body={enc}")
        self.assertEqual(invite.sms_group_link(["5550101", "+15550102"], body, "ios"),
                         f"sms:/open?addresses=5550101,%2B15550102&body={enc}")
        self.assertEqual(invite.sms_group_link(["5550101"], body, "ios"), f"sms:5550101&body={enc}")  # one person: as before
        self.assertEqual(urllib.parse.unquote(invite.sms_group_link(["1234567", "7654321"], body, "ios").split("body=")[1]), body)

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_browser_links_agree(self):
        body = "¡Hola! 🍝\nA & B #1"
        cases = [(["5550101"], p) for p in ("ios", "android")] + [(["5550101", "+15550102", "5550103"], p) for p in ("ios", "android")]
        r = subprocess.run(["node", "--input-type=module", "-e",
                            "import {smsGroupLink} from './core.mjs';"
                            f"console.log(JSON.stringify({json.dumps(cases)}.map(([l, p]) => smsGroupLink(l, {json.dumps(body)}, p))))"],
                           capture_output=True, text=True, cwd=APP / "web", timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(r.stdout), [invite.sms_group_link(l, body, p) for l, p in cases])


class CliGroupTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = pathlib.Path(self.tmp.name) / "data"

    def tearDown(self):
        self.tmp.cleanup()

    def run_cli(self, args, stdin=None, passphrase=None):
        env = dict(ENV, **({"S2R_PASSPHRASE": passphrase} if passphrase else {}))
        return subprocess.run(CLI + ["--data-dir", str(self.d)] + args, input=stdin, capture_output=True, text=True,
                              timeout=60, env=env)

    def plan(self, people, **kw):
        args = ["plan", "--title", "Picnic", "--when", "2026-12-20T12:00"]
        for p in people:
            args += ["--person", p]
        return self.run_cli(args, **kw)

    def test_cap_enforced_and_nothing_stored(self):
        r = self.plan([f"P{c}" for c in "ABCDEFG"])
        self.assertEqual(r.returncode, 2)
        self.assertIn("too long", r.stderr)
        r = self.plan(["555-0101"])
        self.assertEqual(r.returncode, 2)
        self.assertFalse((self.d / "store.json").exists())

    def test_group_invite_in_spanish_and_purge(self):
        self.assertEqual(self.plan(["Ana", "Beto", "Cata"]).returncode, 0)
        pid = json.loads((self.d / "store.json").read_text())["plans"][0]["id"]
        r = self.run_cli(["--lang", "es", "list"])
        self.assertIn("con Ana, Beto y Cata", r.stdout)
        for platform, prefix in (("android", "sms:5550101,5550102,5550103?body="),
                                 ("ios", "sms:/open?addresses=5550101,5550102,5550103&body=")):
            r = self.run_cli(["--lang", "es", "invite", pid, "--sms", "--platform", platform], stdin="555-0101, 555-0102, 555-0103\n")
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("¡Hola, Ana, Beto y Cata!", r.stdout)
            link = next(line for line in r.stdout.splitlines() if "sms:" in line).split(": ", 1)[1]
            self.assertTrue(link.startswith(prefix), link[:60])
            self.assertIn("recipients: 3", r.stdout)
            self.assertIn("contact purged: True", r.stdout)
        raw = (self.d / "store.json").read_text()
        self.assertNotIn("0101", raw)
        self.assertNotIn("555", raw)
        r = self.run_cli(["invite", pid, "--sms"], stdin=", ".join(["555-0101"] * 7) + "\n")
        self.assertEqual(r.returncode, 2)
        self.assertIn("up to 6", r.stderr)

    def test_names_encrypted_at_rest_and_erased(self):
        self.assertEqual(self.plan(["Ana", "Beto"]).returncode, 0)
        pw = "group names are private"
        self.assertEqual(self.run_cli(["protect"], passphrase=pw).returncode, 0)
        self.assertEqual(self.plan(["Cata"], passphrase=pw).returncode, 0)
        raw = (self.d / "store.json").read_text()
        for name in ("Ana", "Beto", "Cata", "Picnic"):
            self.assertNotIn(name, raw)
        data, _ = vault.open_envelope(json.loads(raw), pw)
        self.assertEqual([p.get("people") for p in data["plans"]], [["Ana", "Beto"], ["Cata"]])
        self.assertIn("with Ana and Beto", self.run_cli(["list"], passphrase=pw).stdout)
        r = self.run_cli(["wipe", "--yes"])
        self.assertEqual(r.stdout.strip(), "erased")
        self.assertFalse((self.d / "store.json").exists())

    def test_pattern_export_has_no_names(self):
        Store(self.d).add_plan(dict(BASE, people=["Ana", "Beto"]))
        payload = patterns.export(Store(self.d).load(), load_node_manifest())
        self.assertNotIn("Ana", json.dumps(payload))
        self.assertNotIn("people", json.dumps(payload))


if __name__ == "__main__":
    unittest.main()
