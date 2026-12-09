# SPDX-License-Identifier: MIT
# Contributor: Grok (Grokbot), 2026-12-08. Beta 0.5: fixes from beta round 2. Parity between the browser
# code (Node) and the Python code for every changed format, plus the CLI side of each fix:
# - the key check in s2r-envelope-1 (a wrong passphrase is told apart from damaged data),
# - passphrase-locked share links ("s1."),
# - co-sign links and signatures with no people count (v2), older v1 links still accepted,
# - keepsake date from the plan, duplicate-link detection, duplicate names, recap invites,
# - translated city names, 12/24-hour clock, calendar files per option, folding that keeps escapes.
import base64
import json
import pathlib
import re
import subprocess
import sys
import tempfile
import unittest
import unicodedata

APP = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP))
sys.path.insert(0, str(APP / "tests"))
from s2r import __version__, invite, keepsake, share, vault  # noqa: E402
from s2r.records import KEEPSAKE_V, errors  # noqa: E402
from s2r.store import Store  # noqa: E402
from test_beta04 import CLI, ENV, KS, PLAN, node  # noqa: E402

WEB = APP / "web"
EN = json.loads((WEB / "i18n/en.json").read_text(encoding="utf-8"))
ES = json.loads((WEB / "i18n/es.json").read_text(encoding="utf-8"))
FAST = vault.MIN_ITERATIONS
PASS = "correct horse battery"
SHARE_PASS = "a share passphrase"


def ms(iso):
    import datetime as dt
    return int(dt.datetime.fromisoformat(iso).replace(tzinfo=dt.timezone.utc).timestamp() * 1000)


class EnvelopeCheckTests(unittest.TestCase):
    def setUp(self):
        self.env = vault.seal({"x": "café"}, vault.new_key(PASS, FAST))

    def err(self, env, pw=PASS):
        with self.assertRaises(vault.VaultError) as c:
            vault.open_envelope(env, pw)
        return str(c.exception)

    def test_wrong_passphrase_and_damage_are_told_apart(self):
        self.assertEqual(len(base64.b64decode(self.env["check"])), 28)
        self.assertEqual(self.err(self.env, "not the passphrase"), "wrong passphrase")
        ct = bytearray(base64.b64decode(self.env["ciphertext"])); ct[3] ^= 1
        self.assertEqual(self.err(dict(self.env, ciphertext=base64.b64encode(bytes(ct)).decode())), "damaged data")
        iv = bytearray(base64.b64decode(self.env["iv"])); iv[0] ^= 1
        self.assertEqual(self.err(dict(self.env, iv=base64.b64encode(bytes(iv)).decode())), "damaged data")

    def test_older_envelopes_without_check_still_open(self):
        old = {k: v for k, v in self.env.items() if k != "check"}
        self.assertEqual(vault.open_envelope(old, PASS)[0], {"x": "café"})
        self.assertEqual(self.err(old, "not the passphrase"), "wrong passphrase or damaged data")

    def test_shape_rules_still_strict(self):
        self.assertEqual(self.err(dict(self.env, extra=1)), "unrecognised encrypted store")
        self.assertEqual(self.err(dict(self.env, check=base64.b64encode(b"short").decode())), "unrecognised encrypted store")

    def test_fresh_check_iv_every_seal(self):
        k = vault.new_key(PASS, FAST)
        self.assertNotEqual(vault.seal({}, k)["check"], vault.seal({}, k)["check"])

    def test_browser_and_python_agree_on_the_reasons(self):
        ct = bytearray(base64.b64decode(self.env["ciphertext"])); ct[0] ^= 1
        bad = dict(self.env, ciphertext=base64.b64encode(bytes(ct)).decode())
        old = {k: v for k, v in self.env.items() if k != "check"}
        got = node(f"""import * as v from './vault.mjs';
const why = async (env, pw) => {{ try {{ await v.open(env, pw); return 'opened'; }} catch (e) {{ return [e.message, v.failure(e)]; }} }};
const js = await v.seal({{ y: 1 }}, await v.newKey({json.dumps(PASS)}, {FAST}));
console.log(JSON.stringify({{ wrong: await why({json.dumps(self.env)}, 'nope nope'), damaged: await why({json.dumps(bad)}, {json.dumps(PASS)}),
  old: await why({json.dumps(old)}, 'nope nope'), ok: await why({json.dumps(self.env)}, {json.dumps(PASS)}), js }}));""")
        self.assertEqual(got["wrong"], ["wrong passphrase", "wrong"])
        self.assertEqual(got["damaged"], ["damaged data", "damaged"])
        self.assertEqual(got["old"], ["wrong passphrase or damaged data", "wrong_or_damaged"])
        self.assertEqual(got["ok"], "opened")
        self.assertEqual(vault.open_envelope(got["js"], PASS)[0], {"y": 1})
        self.assertEqual(self.err(got["js"], "nope nope"), "wrong passphrase")


class LockedLinkTests(unittest.TestCase):
    def setUp(self):
        self.p1 = share.plan_to_fragment(PLAN, "America/Chicago", include_names=True)

    def test_same_bytes_both_sides_and_both_open_each_other(self):
        salt, iv = bytes(range(16)), bytes(range(100, 112))
        py = share.lock_fragment(self.p1, SHARE_PASS, salt, iv)
        got = node(f"""import {{ lockFragment, unlockFragment }} from './share.mjs';
const js = await lockFragment({json.dumps(self.p1)}, {json.dumps(SHARE_PASS)}, {{ salt: new Uint8Array({list(salt)}), iv: new Uint8Array({list(iv)}) }});
const rnd = await lockFragment({json.dumps(self.p1)}, {json.dumps(SHARE_PASS)});
let wrong = 'opened'; try {{ await unlockFragment({json.dumps(py)}, 'wrong one!'); }} catch (e) {{ wrong = e.message; }}
console.log(JSON.stringify({{ js, rnd, back: await unlockFragment({json.dumps(py)}, {json.dumps(SHARE_PASS)}), wrong }}));""")
        self.assertEqual(got["js"], py)
        self.assertTrue(py.startswith("s1."))
        self.assertEqual(got["back"], self.p1)
        self.assertEqual(share.unlock_fragment(got["rnd"], SHARE_PASS), self.p1)
        self.assertEqual(got["wrong"], "wrong passphrase or damaged link")
        with self.assertRaises(vault.VaultError):
            share.unlock_fragment(py, "wrong one!")

    def test_the_plan_cannot_be_read_from_a_locked_link(self):
        link = share.lock_fragment(self.p1, SHARE_PASS)
        raw = share.b64url_decode(link[3:])
        self.assertNotIn(b"Ana", raw)
        self.assertNotIn("Caf".encode(), raw)
        self.assertEqual(share.fragment_to_plan(share.unlock_fragment("http://x/#" + link, SHARE_PASS))["people"], ["Ana", "Beto"])
        with self.assertRaises(ValueError):
            share.fragment_to_plan(link)  # a locked link is not a plain plan link
        with self.assertRaises(ValueError):
            share.unlock_fragment("s1." + "A" * 20, SHARE_PASS)
        with self.assertRaises(ValueError):
            share.lock_fragment("k1.abc", SHARE_PASS)


class NoCountTests(unittest.TestCase):
    """6a: no people count in keepsakes, co-sign links or signatures."""

    def test_keepsakes_and_links_carry_no_count(self):
        k = keepsake.keepsake_for(PLAN, "0a1b2c3d4e5f", "2026-12-12")
        self.assertNotIn("threads", k)
        self.assertEqual(errors(KEEPSAKE_V, k), [])
        priv = keepsake.new_device_key()
        s = keepsake.sign(k, priv)
        frag = keepsake.ask_fragment(k, s)
        o = json.loads(share.b64url_decode(frag[3:]))
        self.assertEqual(sorted(o), ["d", "id", "k", "pub", "sig", "t", "v"])
        self.assertEqual(o["v"], 2)
        self.assertEqual(keepsake.fragment_to_ask(frag), ({x: k[x] for x in ("id", "date", "title", "kind")}, s))
        self.assertTrue(keepsake.verify(k, s))
        self.assertTrue(keepsake.verify(dict(k, threads=9), s))  # the count is not signed any more
        self.assertNotIn(b'"n"', share.b64url_decode(frag[3:]))

    def test_js_and_python_make_the_same_count_free_link(self):
        k = {x: KS[x] for x in ("id", "plan_id", "date", "title", "kind")}
        got = node(f"""import {{ keepsakeFor, newKeepsakeKey, signKeepsake, askFragment, fragmentToAsk, keepsakeMessage }} from './keepsake.mjs';
const k = keepsakeFor({{ id: {json.dumps(k['plan_id'])}, title: {json.dumps(k['title'])}, offline_step: {json.dumps(k['kind'])}, people: ['a', 'b', 'c'] }}, {json.dumps(k['id'])}, {json.dumps(k['date'])});
const s = await signKeepsake(k, await newKeepsakeKey());
console.log(JSON.stringify({{ k, s, ask: askFragment(k, s), msg: new TextDecoder().decode(keepsakeMessage(k)), back: fragmentToAsk(askFragment(k, s)) }}));""")
        self.assertEqual(got["k"], k)
        self.assertEqual(got["ask"], keepsake.ask_fragment(k, got["s"]))
        self.assertEqual(got["msg"].encode(), keepsake.keepsake_message(k))
        self.assertTrue(keepsake.verify(k, got["s"]))
        self.assertEqual(got["back"]["keepsake"], {x: k[x] for x in ("id", "date", "title", "kind")})

    def test_older_v1_links_and_signatures_still_work(self):
        from cryptography.hazmat.primitives import hashes
        from cryptography.hazmat.primitives.asymmetric import ec
        from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
        priv = keepsake.new_device_key()
        r, s_ = decode_dss_signature(priv.sign(keepsake.keepsake_message(KS, 1), ec.ECDSA(hashes.SHA256())))
        old = {"pub": keepsake.public_raw(priv), "sig": share.b64url_encode(r.to_bytes(32, "big") + s_.to_bytes(32, "big"))}
        frag = keepsake.ask_fragment(KS, old, legacy=True)
        k, sig = keepsake.fragment_to_ask(frag)
        self.assertEqual(k["threads"], 3)
        self.assertTrue(keepsake.verify(k, sig))
        self.assertFalse(keepsake.verify(dict(k, threads=4), sig))
        got = node(f"""import {{ fragmentToAsk, verifySig }} from './keepsake.mjs';
const a = fragmentToAsk({json.dumps(frag)}); console.log(JSON.stringify([a.keepsake.threads, await verifySig(a.keepsake, a.sig), await verifySig({{ ...a.keepsake, threads: 4 }}, a.sig)]));""")
        self.assertEqual(got, [3, True, False])


class PlanFixTests(unittest.TestCase):
    def test_keepsake_date_is_the_plans_date(self):
        p = dict(PLAN, options=["2026-12-01T18:30", "2026-12-03T18:30", "2026-12-20T18:30"], tz="America/Chicago")
        now = ms("2026-12-08T12:00")
        cases = [(p, now), (p, ms("2026-11-01T00:00")), (dict(p, options=["2026-12-03T23:30"], tz="Pacific/Auckland"), ms("2026-12-03T11:00"))]
        py = [invite.happened_date(x, n) for x, n in cases]
        js = node("import { happenedDate } from './core.mjs';" + f"console.log(JSON.stringify({json.dumps([[x, n] for x, n in cases])}.map(([x, n]) => happenedDate(x, n))))")
        self.assertEqual(py, ["2026-12-03", "2026-12-01", "2026-12-03"])
        self.assertEqual(js, py)
        with tempfile.TemporaryDirectory() as t:
            s = Store(pathlib.Path(t))
            s.add_plan(dict(p, options=["2026-01-05T10:00"]))
            s.set_status(p["id"], "happened")
            self.assertEqual(s.load()["keepsakes"][0]["date"], "2026-01-05")

    def test_plan_key_spots_the_same_link(self):
        a = dict(share.fragment_to_plan(share.plan_to_fragment(PLAN, "America/Chicago")), id="ffffffffffff", status="planned", created="2026-12-08")
        b = dict(PLAN, options=list(reversed(PLAN["options"])))
        self.assertEqual(invite.plan_key(a), invite.plan_key(b))  # names and option order do not matter
        self.assertNotEqual(invite.plan_key(a), invite.plan_key(dict(b, place="elsewhere")))
        self.assertNotEqual(invite.plan_key(a), invite.plan_key(dict(b, tz="Europe/Madrid")))
        js = node("import { planKey } from './core.mjs';" + f"console.log(JSON.stringify([planKey({json.dumps(a)}), planKey({json.dumps(b)})]))")
        self.assertEqual(js, [invite.plan_key(a), invite.plan_key(b)])

    def test_duplicate_names_ignore_case_and_composition(self):
        cases = [["Ana", "ANA"], ["José", unicodedata.normalize("NFD", "José")], ["Ana", "Ann"], ["Iñaki", "iñaki"]]
        py = [invite.has_duplicate_name(c) for c in cases]
        js = node("import { hasDuplicateName, planFieldErrors } from './core.mjs';"
                  f"console.log(JSON.stringify({json.dumps(cases)}.map(hasDuplicateName)))")
        self.assertEqual(py, [True, True, False, True])
        self.assertEqual(js, py)
        self.assertEqual(invite.parse_people("Jose\u0301"), ["José"])

    def test_code_point_lengths(self):
        title = "🍝" * 120
        got = node("import { planErrors, planFieldErrors, clen } from './core.mjs';"
                   f"const p = {json.dumps(dict(PLAN, title=title))}; console.log(JSON.stringify([clen(p.title), planErrors(p), planErrors({{...p, title: p.title + 'x'}}).length > 0]))")
        self.assertEqual(got, [120, [], True])

    def test_recap_for_a_plan_that_happened(self):
        p = dict(PLAN, status="happened")
        for lang, S in (("en", EN), ("es", ES)):
            text = invite.invite_text(p, lang)
            first = text.splitlines()[0]
            self.assertEqual(first, invite.fmt(S["invite.recap"], title=p["title"], step=S["step.in_person"]))
            self.assertNotIn(S["invite.reply_group"], text)
            self.assertNotIn("Want to get together", text)
            js = node("import { inviteText } from './core.mjs';"
                      f"const S = {json.dumps(S, ensure_ascii=False)}; console.log(JSON.stringify(inviteText({json.dumps(p)}, S)))")
            self.assertEqual(js, text)
        self.assertIn("With Ana and Beto.", invite.invite_text(p, "en"))

    def test_spanish_reply_lines(self):
        self.assertIn("Avísenme cuál les queda mejor.", invite.invite_text(PLAN, "es"))
        self.assertIn("Avísame cuál te queda mejor.", invite.invite_text(dict(PLAN, people=["Ana"]), "es"))


class LocaleTests(unittest.TestCase):
    def test_city_names_translated_and_no_double_brackets(self):
        cases = [("America/New_York", "es", "Nueva York (UTC-5)"), ("America/Mexico_City", "es", "Ciudad de México (UTC-6)"),
                 ("Europe/London", "es", "Londres (UTC)"), ("America/New_York", "en", "New York (UTC-5)"),
                 ("America/Argentina/Buenos_Aires", "es", "Buenos Aires (UTC-3)"), ("Atlantic/Canary", "es", "Canarias (UTC)"),
                 ("Etc/GMT+5", "es", "UTC-5"), ("UTC", "es", "UTC")]
        for tz, lang, want in cases:
            self.assertEqual(invite.zone_label(tz, ["2026-12-12T09:30"], lang), want, tz)
        js = node("import { zoneLabel } from './core.mjs';"
                  f"const L = {{ en: {json.dumps(EN, ensure_ascii=False)}, es: {json.dumps(ES, ensure_ascii=False)} }};"
                  f"console.log(JSON.stringify({json.dumps(cases)}.map(([tz, l]) => zoneLabel(tz, ['2026-12-12T09:30'], {{...L.en, ...L[l]}}))))")
        self.assertEqual(js, [w for *_, w in cases])
        val = invite.fmt(ES["link.your_time_value"], times="x", zone=invite.zone_label("America/New_York", ["2026-12-12T09:30"], "es"))
        self.assertNotIn("((", val)
        self.assertNotIn("))", val)

    def test_every_city_key_is_a_real_translation(self):
        cities = [k for k in ES if k.startswith("city.")]
        self.assertGreater(len(cities), 20)
        for k in cities:
            self.assertIn(k, EN)
            self.assertNotEqual(ES[k], k[5:].replace("_", " "), k)

    def test_clock_choice(self):
        self.assertTrue(invite.human_time("2026-12-12T19:05", "es").endswith(", 19:05"))  # Spanish default: 24-hour
        self.assertIn("7:05 p. m.", invite.human_time("2026-12-12T19:05", "es", clock="12h"))
        self.assertIn("19:05", invite.human_time("2026-12-12T19:05", "en", clock="24h"))
        js = node("import { humanTime } from './core.mjs';"
                  f"const S = {{...{json.dumps(ES, ensure_ascii=False)}, 'time.clock': '12h'}}; console.log(JSON.stringify(humanTime('2026-12-12T19:05', S)))")
        self.assertEqual(js, invite.human_time("2026-12-12T19:05", "es", clock="12h"))

    def test_file_words_translated(self):
        self.assertEqual((EN["file.option"], ES["file.option"]), ("option-{n}", "opcion-{n}"))
        self.assertEqual(share.backup_file_name("2026-12-08", ES["file.backup_word"]), "copia-2026-12-08.json")
        self.assertEqual(share.backup_file_name("2026-12-08"), "backup-2026-12-08.json")
        for word in (ES["file.backup_word"], invite.fmt(ES["file.option"], n=1)):
            self.assertRegex(word, r"^[a-z0-9-]+$")  # plain ASCII, safe in any file system

    def test_manifest_in_spanish(self):
        en = json.loads((WEB / "manifest.webmanifest").read_text())
        es = json.loads((WEB / "manifest.es.webmanifest").read_text())
        self.assertEqual((en["lang"], es["lang"]), ("en", "es"))
        self.assertEqual({k: v for k, v in es.items() if k not in ("lang", "description")}, {k: v for k, v in en.items() if k not in ("lang", "description")})
        from s2r.server import ALLOWED
        self.assertIn("/manifest.es.webmanifest", ALLOWED)
        self.assertIn('"manifest.es.webmanifest"', (WEB / "sw.js").read_text())

    def test_spanish_corrections(self):
        self.assertEqual(ES["plan.fix"], "Corrige los campos marcados.")
        self.assertEqual(EN["plan.fix"], "Please fix the marked fields.")
        self.assertIn("navegador", ES["data.erase"])
        self.assertIn("navegador", ES["data.erase_confirm"])
        for k in ("plans.hint", "loom.hint", "node.ok", "footer"):
            self.assertNotIn("puntu", ES[k], k)
        for k in ES:
            self.assertNotIn("ocurrido", ES[k], k)
        self.assertNotIn("Uno de esos", ES["sms.bad_number"])


class CalendarTests(unittest.TestCase):
    def test_fold_never_splits_an_escape(self):
        line = "DESCRIPTION:" + "a" * 62 + "\\,b" + "é\\;" * 40 + "\\n" * 30
        py = invite.fold(line)
        js = node("import { fold } from './core.mjs';" + f"console.log(JSON.stringify(fold({json.dumps(line)})))")
        self.assertEqual(js, py)
        for part in py.split("\r\n "):
            self.assertLessEqual(len(part.encode()), 75)
            self.assertIsNone(re.search(r"(?<!\\)(\\\\)*\\$", part), part)  # no line ends inside an escape
        self.assertEqual(py.replace("\r\n ", ""), line)


class CliTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = pathlib.Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def cli(self, args, extra=None):
        return subprocess.run(CLI + ["--data-dir", str(self.d / "data")] + args, capture_output=True, text=True, timeout=180,
                              env=dict(ENV, **(extra or {})))

    def plan(self, *extra):
        r = self.cli(["plan", "--title", "Té con Ana", "--when", "2026-12-20T17:00", "--when", "2026-12-21T19:30",
                      "--person", "Ana", "--tz", "Europe/Madrid", *extra])
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout.split()[1].rstrip(":")

    def test_version_is_05(self):
        self.assertTrue(__version__.startswith("0.5."))
        self.assertIn("0.5", self.cli(["--version"]).stdout)
        self.assertEqual(invite.prodid(), "PRODID:-//human-first-ai//screen-to-room 0.5//EN")
        self.assertRegex((WEB / "core.mjs").read_text(), r'APP_VERSION = "0\.5\.\d+"')
        self.assertIn('"s2r-shell-0.5.', (WEB / "sw.js").read_text())
        self.assertIn("0.5", EN["app.tag"])
        self.assertIn("0.5", ES["app.tag"])

    def test_calendar_file_describes_only_its_option(self):
        pid = self.plan()
        out = self.d / "o.ics"
        r = self.cli(["invite", pid, "--ics", str(out), "--option", "1"])
        self.assertEqual(r.returncode, 0, r.stderr)
        desc = out.read_text().replace("\r\n ", "").split("DESCRIPTION:")[1].split("\r\n")[0]
        self.assertIn("Dec 21", desc)
        self.assertNotIn("Dec 20", desc)
        self.assertIn("Dec 20", r.stdout)  # the printed invite still lists every option
        self.assertEqual(self.cli(["invite", pid, "--ics", str(out), "--option", "5"]).returncode, 2)

    def test_locked_share_link_and_duplicate_detection(self):
        pid = self.plan()
        r = self.cli(["share", pid, "--lock", "--base", "http://127.0.0.1:8765/"], {"S2R_SHARE_PASSPHRASE": SHARE_PASS})
        self.assertEqual(r.returncode, 0, r.stderr)
        link = r.stdout.splitlines()[0]
        self.assertIn("#s1.", link)
        self.assertIn("only someone with the passphrase", r.stdout)
        r = self.cli(["share", pid])
        self.assertIn("anyone who has this link can read", r.stdout)
        other = self.d / "other"
        r = subprocess.run(CLI + ["--data-dir", str(other), "open-link", link], capture_output=True, text=True, timeout=180,
                           env=dict(ENV, S2R_SHARE_PASSPHRASE="wrong passphrase"))
        self.assertEqual(r.returncode, 2)
        self.assertIn("wrong passphrase or damaged link", r.stderr)
        run = lambda *a: subprocess.run(CLI + ["--data-dir", str(other), "open-link", link, *a], capture_output=True, text=True,  # noqa: E731
                                        timeout=180, env=dict(ENV, S2R_SHARE_PASSPHRASE=SHARE_PASS))
        r = run("--save")
        self.assertIn("saved", r.stdout)
        r = run("--save")
        self.assertIn("already in your plans; nothing new was saved", r.stdout)
        self.assertEqual(len(json.loads((other / "store.json").read_text())["plans"]), 1)
        r = self.cli(["share", pid, "--lock"], {"S2R_SHARE_PASSPHRASE": "short"})
        self.assertEqual(r.returncode, 2)

    def test_restore_says_no_numbers_and_names_damage(self):
        pid = self.plan()
        self.cli(["done", pid])
        out = self.d / "b.json"
        self.assertEqual(self.cli(["backup", "--out", str(out)], {"S2R_BACKUP_PASSPHRASE": "backup passphrase"}).returncode, 0)
        r = self.cli(["restore", str(out)], {"S2R_BACKUP_PASSPHRASE": "backup passphrase"})
        self.assertIn("all of it is already here", r.stdout)
        self.assertNotRegex(r.stdout, r"\d")
        r = self.cli(["restore", str(out), "--yes"], {"S2R_BACKUP_PASSPHRASE": "backup passphrase"})
        self.assertIn("nothing new to add", r.stdout)
        self.assertNotRegex(r.stdout, r"\d")
        env = json.loads(out.read_text())
        ct = bytearray(base64.b64decode(env["ciphertext"])); ct[5] ^= 1
        out.write_text(json.dumps(dict(env, ciphertext=base64.b64encode(bytes(ct)).decode())))
        r = self.cli(["restore", str(out)], {"S2R_BACKUP_PASSPHRASE": "backup passphrase"})
        self.assertEqual(r.returncode, 2)
        self.assertIn("damaged data", r.stderr)
        self.assertNotIn("wrong", r.stderr)
        r = self.cli(["restore", str(out)], {"S2R_BACKUP_PASSPHRASE": "not the backup passphrase"})
        self.assertIn("error: wrong passphrase\n", r.stderr)

    def test_spanish_backup_name_and_clock_flag(self):
        self.plan()
        r = subprocess.run(CLI + ["--data-dir", str(self.d / "data"), "--lang", "es", "backup"], capture_output=True, text=True, timeout=180,
                           cwd=self.d, env=dict(ENV, S2R_BACKUP_PASSPHRASE="backup passphrase"))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertRegex(r.stdout, r"copia-\d{4}-\d{2}-\d{2}\.json")
        self.assertIn("7:30 PM", self.cli(["list"]).stdout)
        self.assertIn("19:30", self.cli(["--clock", "24h", "list"]).stdout)
        self.assertIn("7:30 p. m.", self.cli(["--lang", "es", "--clock", "12h", "list"]).stdout)


if __name__ == "__main__":
    unittest.main()
