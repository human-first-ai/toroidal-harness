# SPDX-License-Identifier: MIT
# Contributor: Grok (Grokbot). Beta 0.2 tests for passphrase encryption at rest: the Python vault,
# the encrypted Store, the CLI (protect / unprotect / wipe), and Python <-> browser compatibility.
import base64
import json
import os
import pathlib
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest

APP = pathlib.Path(__file__).resolve().parents[1]
CLI = [sys.executable, str(APP / "s2r.py")]
sys.path.insert(0, str(APP))
from s2r import vault  # noqa: E402
from s2r.records import RecordError  # noqa: E402
from s2r.store import Store  # noqa: E402

PASS = "correct horse 🐴 battery"
FAST = vault.MIN_ITERATIONS
DATA = {"version": 1, "plans": [], "reflections": []}
PLAN = {"id": "a1b2c3d4e5f6", "title": "Dinner 🍝 at ours", "offline_step": "in_person",
        "options": ["2026-12-18T18:30"], "duration_minutes": 120, "status": "planned", "created": "2026-12-08"}
BASE_ENV = {k: v for k, v in os.environ.items() if k != "S2R_PASSPHRASE"}


class VaultTests(unittest.TestCase):
    def test_round_trip_and_fields(self):
        k = vault.new_key(PASS, FAST)
        env = vault.seal({"x": "café 🍝"}, k)
        self.assertEqual(set(env), vault.KEYS | {"check"})  # beta 0.5: key check
        self.assertEqual(len(base64.b64decode(env["check"])), 28)
        self.assertEqual((env["format"], env["kdf"], env["cipher"]), ("s2r-envelope-1", "PBKDF2-HMAC-SHA256", "AES-256-GCM"))
        self.assertEqual(len(base64.b64decode(env["salt"])), 16)
        self.assertEqual(len(base64.b64decode(env["iv"])), 12)
        data, key = vault.open_envelope(env, PASS)
        self.assertEqual(data, {"x": "café 🍝"})
        self.assertEqual(key.iterations, FAST)

    def test_default_rounds(self):
        self.assertEqual(vault.DEFAULT_ITERATIONS, 600_000)

    def test_wrong_passphrase_and_tampering_refused(self):
        env = vault.seal(DATA, vault.new_key(PASS, FAST))
        with self.assertRaisesRegex(vault.VaultError, "wrong passphrase"):
            vault.open_envelope(env, PASS + "!")
        for field in ("ciphertext", "iv", "salt"):
            raw = bytearray(base64.b64decode(env[field]))
            raw[0] ^= 1
            with self.assertRaises(vault.VaultError, msg=field):
                vault.open_envelope(dict(env, **{field: base64.b64encode(raw).decode()}), PASS)

    def test_unknown_format_and_bounds_refused(self):
        env = vault.seal(DATA, vault.new_key(PASS, FAST))
        for bad in (dict(env, kdf="MD5"), dict(env, extra=1), dict(env, iterations=1000), dict(env, iterations=10**9),
                    dict(env, iterations=True), dict(env, iv="!!notbase64")):
            with self.assertRaises(vault.VaultError):
                vault.open_envelope(bad, PASS)

    def test_fresh_iv_each_seal(self):
        k = vault.new_key(PASS, FAST)
        a, b = vault.seal(DATA, k), vault.seal(DATA, k)
        self.assertNotEqual(a["iv"], b["iv"])
        self.assertEqual(a["salt"], b["salt"])

    def test_nfc_normalisation(self):
        env = vault.seal(DATA, vault.new_key("caf\u00e9 au lait!", FAST))
        self.assertEqual(vault.open_envelope(env, "cafe\u0301 au lait!")[0], DATA)

    def test_passphrase_rules(self):
        self.assertEqual(vault.passphrase_errors("correct horse", "correct horse"), [])
        self.assertEqual(len(vault.passphrase_errors("short")), 1)
        self.assertEqual(len(vault.passphrase_errors("correct horse", "correct hose")), 1)


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = pathlib.Path(self.tmp.name) / "data"

    def tearDown(self):
        self.tmp.cleanup()

    def test_protect_encrypts_and_later_saves_stay_encrypted(self):
        Store(self.d).add_plan(dict(PLAN))
        s = Store(self.d, PASS)
        s.protect()
        raw = (self.d / "store.json").read_text()
        self.assertNotIn("Dinner", raw)
        self.assertTrue(vault.is_envelope(json.loads(raw)))
        self.assertEqual(stat.S_IMODE(os.stat(self.d / "store.json").st_mode), 0o600)
        s2 = Store(self.d, PASS)
        s2.set_status(PLAN["id"], "happened")
        raw2 = (self.d / "store.json").read_text()
        self.assertNotIn("Dinner", raw2)
        self.assertNotEqual(json.loads(raw)["iv"], json.loads(raw2)["iv"])
        self.assertEqual(Store(self.d, PASS).get_plan(PLAN["id"])["status"], "happened")

    def test_missing_or_wrong_passphrase(self):
        Store(self.d, PASS).protect()
        with self.assertRaisesRegex(RecordError, "passphrase-protected"):
            Store(self.d).load()
        with self.assertRaisesRegex(vault.VaultError, "wrong passphrase"):
            Store(self.d, "not the passphrase").load()

    def test_short_passphrase_refused(self):
        with self.assertRaisesRegex(RecordError, "at least 8"):
            Store(self.d, "short").protect()
        self.assertFalse((self.d / "store.json").exists())

    def test_unprotect_and_double_calls(self):
        Store(self.d).add_plan(dict(PLAN))
        Store(self.d, PASS).protect()
        with self.assertRaisesRegex(RecordError, "already"):
            Store(self.d, PASS).protect()
        Store(self.d, PASS).unprotect()
        self.assertIn("Dinner", (self.d / "store.json").read_text())
        with self.assertRaisesRegex(RecordError, "not passphrase-protected"):
            Store(self.d, PASS).unprotect()

    def test_wipe_needs_no_passphrase(self):
        Store(self.d, PASS).protect()
        self.assertTrue(Store(self.d).wipe())
        self.assertFalse((self.d / "store.json").exists())


class CliTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = pathlib.Path(self.tmp.name) / "data"

    def tearDown(self):
        self.tmp.cleanup()

    def run_cli(self, args, passphrase=None):
        env = dict(BASE_ENV, **({"S2R_PASSPHRASE": passphrase} if passphrase else {}))
        return subprocess.run(CLI + ["--data-dir", str(self.d)] + args, capture_output=True, text=True, timeout=60, env=env)

    def test_cli_protect_use_unprotect_wipe(self):
        self.assertEqual(self.run_cli(["load-sample"]).returncode, 0)
        r = self.run_cli(["protect"], PASS)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("cannot be recovered", r.stdout)
        self.assertNotIn("Coffee", (self.d / "store.json").read_text())
        r = self.run_cli(["list"])
        self.assertEqual(r.returncode, 2)
        self.assertIn("passphrase-protected", r.stderr)
        r = self.run_cli(["list"], "wrong passphrase")
        self.assertEqual(r.returncode, 2)
        self.assertIn("wrong passphrase", r.stderr)
        r = self.run_cli(["check"], PASS)
        self.assertIn("passphrase-encrypted", r.stdout)
        r = self.run_cli(["plan", "--title", "Lunch", "--when", "2026-12-20T12:00"], PASS)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn("Lunch", (self.d / "store.json").read_text())
        self.assertIn("Lunch", self.run_cli(["list"], PASS).stdout)
        self.assertEqual(self.run_cli(["unprotect"], PASS).returncode, 0)
        self.assertIn("Lunch", (self.d / "store.json").read_text())
        self.assertEqual(self.run_cli(["protect"], PASS).returncode, 0)
        r = self.run_cli(["wipe", "--yes"])
        self.assertEqual((r.returncode, r.stdout.strip()), (0, "erased"))


@unittest.skipUnless(shutil.which("node"), "node not installed")
class CrossLanguageTests(unittest.TestCase):
    """A store sealed by the browser code opens in Python, and the other way round."""

    def node(self, script):
        r = subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, text=True, timeout=60,
                           cwd=APP)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout

    def test_browser_to_python(self):
        payload = {"version": 1, "plans": [PLAN], "reflections": []}
        out = self.node(f"""import * as v from './web/vault.mjs';
const k = await v.newKey({json.dumps(PASS)}, {FAST});
console.log(JSON.stringify(await v.seal({json.dumps(payload)}, k)));""")
        data, _ = vault.open_envelope(json.loads(out), PASS)
        self.assertEqual(data, payload)
        with self.assertRaises(vault.VaultError):
            vault.open_envelope(json.loads(out), "wrong passphrase")

    def test_python_to_browser(self):
        payload = {"version": 1, "plans": [PLAN], "reflections": []}
        env = vault.seal(payload, vault.new_key(PASS, FAST))
        out = self.node(f"""import * as v from './web/vault.mjs';
const r = await v.open({json.dumps(env)}, {json.dumps(PASS)});
let wrong = 'accepted';
try {{ await v.open({json.dumps(env)}, 'wrong passphrase'); }} catch (e) {{ wrong = e.message; }}
console.log(JSON.stringify({{ data: r.data, wrong }}));""")
        res = json.loads(out)
        self.assertEqual(res["data"], payload)
        self.assertEqual(res["wrong"], "wrong passphrase")  # beta 0.5: told apart from damage

    def test_python_store_file_opens_in_browser_code(self):
        with tempfile.TemporaryDirectory() as t:
            s = Store(pathlib.Path(t), PASS)
            Store(pathlib.Path(t)).add_plan(dict(PLAN))
            s.protect()
            env = json.loads((pathlib.Path(t) / "store.json").read_text())
        self.assertEqual(env["iterations"], 600_000)
        out = self.node(f"""import * as v from './web/vault.mjs';
console.log(JSON.stringify((await v.open({json.dumps(env)}, {json.dumps(PASS)})).data));""")
        self.assertEqual(json.loads(out)["plans"][0]["title"], PLAN["title"])


if __name__ == "__main__":
    unittest.main()
