# SPDX-License-Identifier: MIT
# Contributor: Grok (Grokbot), 2026-12-08. Beta 0.4 "what's in my hands" reflection questions:
# schema rules (same answers from the Python schema and the browser code), the CLI flags,
# encryption at rest, erase, the pattern export, and the new strings in English and Spanish.
# Nothing about the writing timer is stored; the schema has no field for it.
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest

APP = pathlib.Path(__file__).resolve().parents[1]
CLI = [sys.executable, str(APP / "s2r.py")]
sys.path.insert(0, str(APP))
from s2r import vault  # noqa: E402
from s2r.records import REFLECTION_V, errors  # noqa: E402

ENV = {k: v for k, v in dict(os.environ, TZ="America/Chicago").items() if k not in ("S2R_PASSPHRASE", "S2R_LANG")}
BASE = {"id": "a1b2c3d4e5f6", "plan_id": "0123456789ab", "date": "2026-12-08", "noticed": "",
        "next_offline_step": "Walk again on Sunday"}
CASES = [
    {}, {"outside_control": "The bus was late"}, {"in_my_hands": "Leave earlier"},
    {"outside_control": "Lluvia 🌧", "in_my_hands": "Llevar paraguas"},
    {"outside_control": "x" * 2000}, {"outside_control": "x" * 2001},
    {"in_my_hands": "x" * 500}, {"in_my_hands": "x" * 501},
    {"in_my_hands": 5}, {"outside_control": None},
    {"timer_minutes": 10}, {"writing_minutes": 20}, {"score": 3}, {"rating": 1},
]
EXPECTED = [True, True, True, True, True, False, True, False, False, False, False, False, False, False]
OUTSIDE, MINE, PASS = "The bus was late and it rained", "Leave ten minutes earlier", "a long test passphrase"


class SchemaTests(unittest.TestCase):
    def test_cases(self):
        self.assertEqual([not errors(REFLECTION_V, dict(BASE, **c)) for c in CASES], EXPECTED)

    def test_schema_has_no_timer_score_or_contact_field(self):
        props = set(json.loads((APP / "schemas/reflection.schema.json").read_text())["properties"])
        self.assertEqual(props, {"id", "plan_id", "date", "noticed", "carry_forward", "outside_control",
                                 "in_my_hands", "next_offline_step"})

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_browser_code_agrees_with_schema(self):
        rs = [dict(BASE, **c) for c in CASES]
        r = subprocess.run(["node", "--input-type=module", "-e",
                            "import {reflectionErrors} from './core.mjs';"
                            f"console.log(JSON.stringify({json.dumps(rs)}.map(r => reflectionErrors(r).length === 0)))"],
                           capture_output=True, text=True, cwd=APP / "web", timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(r.stdout), EXPECTED)


class StringTests(unittest.TestCase):
    def test_new_strings_in_both_languages(self):
        en = json.loads((APP / "web/i18n/en.json").read_text(encoding="utf-8"))
        es = json.loads((APP / "web/i18n/es.json").read_text(encoding="utf-8"))
        keys = [k for k in en if k.startswith(("hands.", "timer."))]
        self.assertEqual(len(keys), 19)  # beta 0.4 adds pause, resume and the coarse announcements
        for k in keys:
            self.assertIn(k, es)
            self.assertNotEqual(en[k], es[k], k)
        self.assertEqual(en["hands.outside"], "What happened that you couldn't control?")
        self.assertEqual(en["hands.mine"], "What's one small step that's yours?")
        self.assertIn("[VERIFY]", es["_meta"]["status"])
        for k in ("timer.left", "timer.started", "timer.paused"):
            self.assertEqual(sorted(__import__("re").findall(r"\{(\w+)\}", en[k])),
                             sorted(__import__("re").findall(r"\{(\w+)\}", es[k])))

    def test_no_preachy_or_out_of_scope_words_in_new_strings(self):
        banned = ("faith", "god", "pray", "sponsor", "step work", "surrender", "higher power", "therapy",
                  "clinical", "patient", "diagnos", "recovery", "fe ", "dios", "orar", "padrino", "terapia")
        for lang in ("en", "es"):
            s = json.loads((APP / f"web/i18n/{lang}.json").read_text(encoding="utf-8"))
            text = " ".join(v for k, v in s.items() if k.startswith(("hands.", "timer."))).lower() + " "
            for w in banned:
                self.assertNotIn(w, text, (lang, w))


class CliTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = pathlib.Path(self.tmp.name) / "data"

    def tearDown(self):
        self.tmp.cleanup()

    def run_cli(self, args, passphrase=None):
        env = dict(ENV, **({"S2R_PASSPHRASE": passphrase} if passphrase else {}))
        return subprocess.run(CLI + ["--data-dir", str(self.d)] + args, capture_output=True, text=True,
                              timeout=120, env=env)

    def reflect(self, passphrase=None):
        r = self.run_cli(["plan", "--title", "Lake walk", "--when", "2026-12-20T09:30"], passphrase)
        self.assertEqual(r.returncode, 0, r.stderr)
        pid = r.stdout.split()[1].rstrip(":")
        self.assertEqual(self.run_cli(["done", pid], passphrase).returncode, 0)
        r = self.run_cli(["reflect", pid, "--next", "Walk again on Sunday", "--outside", OUTSIDE, "--mine", MINE], passphrase)
        self.assertEqual(r.returncode, 0, r.stderr)
        return pid

    def test_cli_saves_both_answers(self):
        self.reflect()
        r = json.loads((self.d / "store.json").read_text())["reflections"][0]
        self.assertEqual((r["outside_control"], r["in_my_hands"]), (OUTSIDE, MINE))

    def test_cli_refuses_an_over_long_step(self):
        r = self.run_cli(["plan", "--title", "Lake walk", "--when", "2026-12-20T09:30"])
        pid = r.stdout.split()[1].rstrip(":")
        r = self.run_cli(["reflect", pid, "--next", "x", "--mine", "y" * 501])
        self.assertNotEqual(r.returncode, 0)
        self.assertEqual(json.loads((self.d / "store.json").read_text())["reflections"], [])

    def test_encrypted_at_rest_then_erased(self):
        self.assertEqual(self.run_cli(["protect"], PASS).returncode, 0)
        self.reflect(PASS)
        raw = (self.d / "store.json").read_text()
        for s in (OUTSIDE, MINE, "outside_control", "in_my_hands"):
            self.assertNotIn(s, raw)
        data, _ = vault.open_envelope(json.loads(raw), PASS)
        self.assertEqual(data["reflections"][0]["in_my_hands"], MINE)
        self.assertEqual(self.run_cli(["wipe", "--yes"]).returncode, 0)  # no passphrase needed
        self.assertFalse((self.d / "store.json").exists())

    def test_pattern_export_carries_no_answer_text(self):
        self.reflect()
        out = pathlib.Path(self.tmp.name) / "patterns.json"
        r = self.run_cli(["export-patterns", "--out", str(out)])
        self.assertEqual(r.returncode, 0, r.stderr)
        text = out.read_text()
        for s in (OUTSIDE, MINE, "outside", "hands", "Lake walk"):
            self.assertNotIn(s, text)


if __name__ == "__main__":
    unittest.main()
