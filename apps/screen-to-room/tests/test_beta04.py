# SPDX-License-Identifier: MIT
# Contributor: Grok (Grokbot), 2026-12-08. Beta 0.4: time zones in invites and calendar files, the
# backup file, share-a-plan links and woven-thread keepsakes. Parity: the browser code (Node) and the
# Python code must produce and accept the same bytes for every format that crosses between them.
import datetime as dt
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest

APP = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP))
from s2r import __version__, invite, keepsake, share, vault  # noqa: E402
from s2r.records import KEEPSAKE_V, PLAN_V, RecordError, errors  # noqa: E402
from s2r.store import Store  # noqa: E402

ENV = {k: v for k, v in dict(os.environ, TZ="America/Chicago").items() if k not in ("S2R_PASSPHRASE", "S2R_LANG")}
CLI = [sys.executable, str(APP / "s2r.py")]
PLAN = {"id": "a1b2c3d4e5f6", "title": "Café con Ana 🍝", "offline_step": "in_person", "place": "Parque; banco 3",
        "people": ["Ana", "Beto"], "options": ["2026-12-12T09:30", "2026-03-08T02:30", "2026-11-01T01:30"],
        "duration_minutes": 90, "status": "planned", "created": "2026-12-07", "tz": "America/Chicago"}
ZONES = ["America/Chicago", "Europe/Madrid", "Australia/Sydney", "Asia/Kolkata", "America/Sao_Paulo", "UTC", "Pacific/Chatham"]
KS = {"id": "0a1b2c3d4e5f", "plan_id": "a1b2c3d4e5f6", "date": "2026-12-12", "title": "Café 🍝 \"quoted\" \\ end",
      "kind": "phone_call", "threads": 3}


def node(script):
    r = subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, text=True,
                       cwd=APP / "web", timeout=120, env=ENV)
    if r.returncode:
        raise AssertionError(r.stderr)
    return json.loads(r.stdout)


class TimeZoneTests(unittest.TestCase):
    def test_offset_labels(self):
        self.assertEqual([invite.offset_label(m) for m in (0, -360, 330, 765, -210)],
                         ["UTC", "UTC-6", "UTC+5:30", "UTC+12:45", "UTC-3:30"])

    def test_zone_label_names_city_and_offsets(self):
        self.assertEqual(invite.zone_label("America/Chicago", ["2026-12-12T09:30"]), "Chicago (UTC-6)")
        self.assertEqual(invite.zone_label("America/Chicago", ["2026-12-12T09:30", "2026-07-01T09:30"]), "Chicago (UTC-6 / UTC-5)")
        self.assertEqual(invite.zone_label("America/Argentina/Buenos_Aires", ["2026-12-12T09:30"]), "Buenos Aires (UTC-3)")
        self.assertEqual(invite.zone_label("UTC", ["2026-12-12T09:30"]), "UTC")
        self.assertEqual(invite.zone_label("Europe/Madrid", ["2026-12-12T19:00"], "es"), "Madrid (UTC+1)")

    def test_transitions_found_to_the_minute(self):
        self.assertEqual(invite.zone_transitions("Asia/Kolkata", 2026), [])
        tr = invite.zone_transitions("America/Chicago", 2026)
        self.assertEqual([(x["from"], x["to"]) for x in tr], [(-360, -300), (-300, -360)])
        self.assertEqual(dt.datetime.fromtimestamp(tr[0]["at"] / 1000, dt.timezone.utc), dt.datetime(2026, 3, 8, 8, 0, tzinfo=dt.timezone.utc))

    def test_ics_instant_is_right_in_every_zone_icalendar(self):
        try:
            import icalendar
        except ImportError:
            self.skipTest("icalendar not installed")
        for tz in ZONES:
            with self.subTest(tz=tz):
                p = dict(PLAN, tz=tz)
                cal = icalendar.Calendar.from_ical(invite.ics(p, 0))
                ev = list(cal.walk("VEVENT"))[0]
                want = dt.datetime.fromtimestamp(invite.zone_instant(p["options"][0], tz) / 1000, dt.timezone.utc)
                self.assertEqual(ev.decoded("DTSTART").astimezone(dt.timezone.utc), want)
                self.assertEqual(ev.decoded("DTEND") - ev.decoded("DTSTART"), dt.timedelta(minutes=90))
                self.assertEqual(len(list(cal.walk("VTIMEZONE"))), 1)

    def test_one_file_per_option_and_description(self):
        files = [invite.ics(PLAN, i, description="hello, world") for i in range(3)]
        self.assertEqual(len({f.split("UID:")[1].split("\r\n")[0] for f in files}), 3)
        self.assertIn("DTSTART;TZID=America/Chicago:20260308T033000", files[1])  # 02:30 does not exist that day
        self.assertIn("DTSTART;TZID=America/Chicago:20261101T013000", files[2])  # 01:30 happens twice: the first
        self.assertIn("DESCRIPTION:hello\\, world", files[0])

    def test_prodid_follows_the_version(self):
        self.assertIn(f"PRODID:-//human-first-ai//screen-to-room {'.'.join(__version__.split('.')[:2])}//EN", invite.ics(PLAN))

    def test_file_slug(self):
        self.assertEqual([invite.file_slug(t) for t in ("Café con Ñandú", "¿Qué tal? — día", "🍝🍝", "", "a" * 80)],
                         ["cafe-con-nandu", "que-tal-dia", "plan", "plan", "a" * 60])

    def test_plan_tz_in_schema(self):
        self.assertEqual(errors(PLAN_V, PLAN), [])
        for bad in ("Not a zone!", "a" * 70, "../etc/passwd", 5):
            self.assertTrue(errors(PLAN_V, dict(PLAN, tz=bad)), bad)


@unittest.skipUnless(shutil.which("node"), "node not installed")
class ParityTests(unittest.TestCase):
    def test_invite_text_and_calendar_files_agree_in_many_zones(self):
        now = dt.datetime(2026, 12, 7, 12, 0, tzinfo=dt.timezone.utc)
        plans = [dict(PLAN, tz=z) for z in ZONES] + [dict(PLAN, tz=z, options=["2026-12-31T23:30"], people=["Ana"], offline_step="phone_call") for z in ZONES[:3]] \
            + [dict(PLAN, options=["2026-12-31T23:30"]), {k: v for k, v in PLAN.items() if k not in ("people", "place")}]
        for lang in ("en", "es"):
            with self.subTest(lang=lang):
                got = node("import {inviteText, ics, zoneLabel} from './core.mjs'; import {merge} from './i18n.mjs'; import {readFileSync} from 'node:fs';"
                           "const rd = (l) => JSON.parse(readFileSync(`./i18n/${l}.json`, 'utf8'));"
                           f"const S = merge(rd('en'), rd('{lang}')); const ps = {json.dumps(plans)};"
                           "console.log(JSON.stringify(ps.map(p => [inviteText(p, S), p.options.map((o, i) => ics(p, i, new Date(Date.UTC(2026,11,7,12,0,0)), {description: inviteText(p, S)}))])))")
                want = [[invite.invite_text(p, lang), [invite.ics(p, i, now=now, description=invite.invite_text(p, lang)) for i in range(len(p["options"]))]] for p in plans]
                self.assertEqual(got, want)

    def test_wall_clock_to_instant_agrees_including_clock_changes(self):
        cases = [(z, o) for z in ZONES for o in ("2026-03-08T02:30", "2026-11-01T01:30", "2026-10-04T02:30", "2026-04-05T02:30", "2026-06-15T12:00")]
        got = node("import {zoneInstant} from './core.mjs';"
                   f"console.log(JSON.stringify({json.dumps(cases)}.map(([z, o]) => zoneInstant(o, z))))")
        self.assertEqual(got, [invite.zone_instant(o, z) for z, o in cases])

    def test_versions_and_slugs_agree(self):
        titles = ["Café con Ñandú", "¿Qué tal? — día", "🍝🍝", "", "Ünïcödé façade 東京", "a" * 80]
        got = node("import {APP_VERSION, fileSlug} from './core.mjs';"
                   f"console.log(JSON.stringify([APP_VERSION, {json.dumps(titles)}.map(fileSlug)]))")
        self.assertTrue(__version__.startswith(got[0]))
        self.assertEqual(got[1], [invite.file_slug(t) for t in titles])

    def test_share_links_are_byte_identical(self):
        plans = [PLAN, dict(PLAN, place="", people=None), {k: v for k, v in PLAN.items() if k not in ("place", "people")},
                 dict(PLAN, title="Line\nbreak \u2028 sep", offline_step="phone_call")]
        plans = [{k: v for k, v in p.items() if v not in ("", None)} for p in plans]
        for names in (False, True):
            got = node("import {planToFragment} from './share.mjs';"
                       f"console.log(JSON.stringify({json.dumps(plans)}.map(p => planToFragment(p, {{includeNames: {str(names).lower()}, tz: p.tz}}))))")
            want = [share.plan_to_fragment(p, p["tz"], include_names=names) for p in plans]
            self.assertEqual(got, want)
            for f, p in zip(want, plans):
                back = share.fragment_to_plan(f)
                self.assertEqual("people" in back, names and "people" in p)
                self.assertEqual(back["tz"], p["tz"])

    def test_both_sides_refuse_the_same_bad_links(self):
        good = share.plan_to_fragment(PLAN, "America/Chicago")
        o = json.loads(share.b64url_decode(good[3:]))
        bad = [good[:-4], "p2." + good[3:], "p1.@@@", "p1." + share.pack_json(dict(o, v=2)), "p1." + share.pack_json(dict(o, extra=1)),
               "p1." + share.pack_json(dict(o, z="Not a zone!")), "p1." + share.pack_json(dict(o, m=5)),
               "p1." + share.pack_json(dict(o, n=["555-0101"])), "p1." + share.pack_json(dict(o, o=[])), "p1." + "A" * 9000, "p1.W10"]
        got = node("import {fragmentToPlan} from './share.mjs';"
                   f"console.log(JSON.stringify({json.dumps(bad + [good])}.map(f => {{ try {{ fragmentToPlan(f); return true; }} catch {{ return false; }} }})))")
        want = []
        for f in bad + [good]:
            try:
                share.fragment_to_plan(f)
                want.append(True)
            except (ValueError, UnicodeDecodeError):
                want.append(False)
        self.assertEqual(got, want)
        self.assertEqual(want, [False] * len(bad) + [True])

    def test_backup_crosses_both_ways(self):
        data = {"version": 1, "plans": [PLAN], "reflections": [{"id": "b1b2b3b4b5b6", "plan_id": "a1b2c3d4e5f6", "date": "2026-12-12",
                                                               "noticed": "ñ 🍝", "next_offline_step": "Again"}],
                "keepsakes": [dict(KS, note="private")]}
        env = share.export_backup(data, "backup passphrase")
        got = node("import * as vault from './vault.mjs'; import {checkBackup} from './share.mjs';"
                   f"const {{data}} = await vault.open({json.dumps(env)}, 'backup passphrase'); console.log(JSON.stringify(checkBackup(data)))")
        self.assertEqual(got, data)
        js_env = node("import * as vault from './vault.mjs'; import {backupData} from './share.mjs';"
                      f"console.log(JSON.stringify(await vault.seal(backupData({json.dumps(data)}), await vault.newKey('backup passphrase'))))")
        self.assertEqual(share.open_backup(js_env, "backup passphrase"), data)
        with self.assertRaises(vault.VaultError):
            share.open_backup(js_env, "wrong passphrase")
        # A backup file is also a valid store file for the CLI.
        with tempfile.TemporaryDirectory() as d:
            (pathlib.Path(d) / "store.json").write_text(json.dumps(js_env))
            self.assertEqual(Store(d, "backup passphrase").load(), data)

    def test_merge_and_preview_agree(self):
        local = {"version": 1, "plans": [PLAN], "reflections": [], "keepsakes": [KS]}
        other = dict(PLAN, id="ffffffffffff", title="Other")
        incoming = {"version": 1, "plans": [dict(PLAN, title="changed elsewhere"), other], "reflections": [], "keepsakes": [KS, dict(KS, id="1234567890ab")]}
        got = node("import {mergeById, backupPreview} from './share.mjs';"
                   f"const l = {json.dumps(local)}, i = {json.dumps(incoming)}; console.log(JSON.stringify([mergeById(l, i), backupPreview(l, i)]))")
        merged, added = share.merge_by_id(local, incoming)
        self.assertEqual(got, [{"data": merged, "added": added}, share.backup_preview(local, incoming)])
        self.assertEqual(added, 2)
        self.assertEqual(merged["plans"][0]["title"], PLAN["title"])  # what is here is kept

    def test_backup_check_refuses_bad_contents(self):
        good = {"version": 1, "plans": [PLAN], "reflections": [], "keepsakes": []}
        bad = [dict(good, version=2), dict(good, extra=[]), dict(good, plans=[dict(PLAN, score=1)]), dict(good, keepsakes=[dict(KS, rank=1)]),
               dict(good, keepsakes="x"), {"version": 1, "plans": []}]
        got = node("import {checkBackup} from './share.mjs';"
                   f"console.log(JSON.stringify({json.dumps(bad + [good])}.map(d => {{ try {{ checkBackup(d); return true; }} catch {{ return false; }} }})))")
        want = []
        for d in bad + [good]:
            try:
                share.check_backup(d)
                want.append(True)
            except ValueError:
                want.append(False)
        self.assertEqual(got, want)
        self.assertEqual(want, [False] * len(bad) + [True])

    def test_keepsake_rules_agree(self):
        sig = {"pub": "A" * 87, "sig": "B" * 86}
        cases = [KS, dict(KS, note="n" * 500), dict(KS, note="n" * 501), dict(KS, threads=0), dict(KS, threads=8), dict(KS, kind="video"),
                 dict(KS, score=3), dict(KS, sigs=[sig]), dict(KS, sigs=[sig, sig, sig]), dict(KS, sigs=[dict(sig, extra=1)]),
                 dict(KS, sigs=[dict(sig, pub="A" * 86)]), {k: v for k, v in KS.items() if k != "plan_id"}, {k: v for k, v in KS.items() if k != "date"}]
        got = node("import {keepsakeErrors} from './keepsake.mjs';"
                   f"console.log(JSON.stringify({json.dumps(cases)}.map(k => keepsakeErrors(k).length === 0)))")
        self.assertEqual(got, [not errors(KEEPSAKE_V, k) for k in cases])
        self.assertEqual(got, [True, True, False, False, False, False, False, True, False, False, False, True, False])

    def test_signatures_cross_both_ways(self):
        js = node("import {newDeviceKey, signKeepsake, askFragment} from './keepsake.mjs';"
                  f"const k = {json.dumps(KS)}; const d = await newDeviceKey(); const s = await signKeepsake(k, d);"
                  "console.log(JSON.stringify({ s, ask: askFragment(k, s) }))")
        self.assertTrue(keepsake.verify(KS, js["s"]))
        self.assertFalse(keepsake.verify(dict(KS, title="changed"), js["s"]))
        self.assertFalse(keepsake.verify(dict(KS, note="the note is not signed"), dict(js["s"], sig=js["s"]["sig"][:-2] + "AA")))
        self.assertEqual(js["ask"], keepsake.ask_fragment(KS, js["s"]))  # same bytes from both sides
        self.assertEqual(keepsake.fragment_to_ask(js["ask"]), ({k: KS[k] for k in ("id", "date", "title", "kind")}, js["s"]))  # beta 0.5: no count
        priv = keepsake.new_device_key()
        py = keepsake.sign(KS, priv)
        reply = keepsake.reply_fragment(KS["id"], py)
        got = node("import {verifySig, fragmentToReply, replyFragment} from './keepsake.mjs';"
                   f"const k = {json.dumps(KS)}; const s = {json.dumps(py)};"
                   f"console.log(JSON.stringify([await verifySig(k, s), await verifySig({{...k, title: 'changed'}}, s), fragmentToReply({json.dumps(reply)}), replyFragment(k.id, s)]))")
        self.assertEqual(got, [True, False, {"id": KS["id"], "sig": py}, reply])

    def test_keepsake_art_is_deterministic_and_varies(self):
        got = node("import {weave, PALETTE} from './keepsake.mjs';"
                   f"const k = {json.dumps(KS)}; const a = weave(k), b = weave(k), c = weave({{...k, id: 'ffffffffffff'}});"
                   "console.log(JSON.stringify([JSON.stringify(a) === JSON.stringify(b), JSON.stringify(a) === JSON.stringify(c), a.paths.length, a.colors, PALETTE.map(p => p[0]), a.paths.some(p => p.dash)]))")
        self.assertEqual(got[:3], [True, False, 11])
        self.assertTrue(set(got[3]) <= set(got[4]) and len(set(got[3])) == 3)
        self.assertTrue(got[5])  # a phone call draws dashed crossing threads


class StoreAndCliTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = pathlib.Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def run_cli(self, args, extra_env=None):
        return subprocess.run(CLI + ["--data-dir", str(self.d / "data")] + args, capture_output=True, text=True, timeout=120,
                              env=dict(ENV, **(extra_env or {})))

    def test_happened_weaves_a_keepsake_and_undo_removes_it(self):
        s = Store(self.d / "data")
        s.add_plan(dict(PLAN))
        s.set_status(PLAN["id"], "happened", today="2026-12-12")
        ks = s.load()["keepsakes"]
        self.assertEqual(len(ks), 1)
        self.assertEqual({k: ks[0][k] for k in ("plan_id", "date", "title", "kind")},
                         {"plan_id": PLAN["id"], "date": "2026-12-12", "title": PLAN["title"], "kind": "in_person"})
        self.assertNotIn("threads", ks[0])  # beta 0.5: no people count
        s.set_status(PLAN["id"], "happened")
        self.assertEqual(len(s.load()["keepsakes"]), 1)  # once per plan
        s.set_status(PLAN["id"], "planned")
        self.assertEqual(s.load()["keepsakes"], [])

    def test_store_refuses_bad_keepsakes_and_unknown_keys(self):
        s = Store(self.d / "data")
        with self.assertRaises(RecordError):
            s.save({"version": 1, "plans": [], "reflections": [], "keepsakes": [dict(KS, score=1)]})
        (self.d / "data").mkdir(exist_ok=True)
        (self.d / "data" / "store.json").write_text(json.dumps({"version": 1, "plans": [], "reflections": [], "streak": 3}))
        with self.assertRaises(RecordError):
            s.load()

    def test_cli_backup_restore_share_and_undo(self):
        r = self.run_cli(["plan", "--title", "Té con Ana", "--when", "2026-12-20T17:00", "--person", "Ana", "--tz", "Europe/Madrid"])
        self.assertEqual(r.returncode, 0, r.stderr)
        pid = r.stdout.split()[1].rstrip(":")
        r = self.run_cli(["share", pid, "--base", "http://127.0.0.1:8765/"])
        link = r.stdout.splitlines()[0]
        self.assertEqual(share.fragment_to_plan(link)["tz"], "Europe/Madrid")
        self.assertNotIn("people", share.fragment_to_plan(link))
        self.assertIn("no names", r.stdout)
        r = self.run_cli(["open-link", link])
        self.assertIn("already in your plans", r.stdout)  # beta 0.5: the sender's own plan is recognised
        self.assertIn("Time zone: Madrid (UTC+1)", r.stdout)
        self.assertEqual(self.run_cli(["done", pid]).returncode, 0)
        self.assertEqual(len(json.loads((self.d / "data" / "store.json").read_text())["keepsakes"]), 1)
        out = self.d / "b.json"
        r = self.run_cli(["backup", "--out", str(out)], {"S2R_BACKUP_PASSPHRASE": "backup passphrase"})
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(vault.is_envelope(json.loads(out.read_text())))
        self.assertNotIn("Ana", out.read_text())
        self.assertEqual(oct(out.stat().st_mode & 0o777), "0o600")
        r = self.run_cli(["done", pid, "--undo"])
        self.assertEqual(json.loads((self.d / "data" / "store.json").read_text())["keepsakes"], [])
        r = self.run_cli(["restore", str(out)], {"S2R_BACKUP_PASSPHRASE": "backup passphrase"})
        self.assertIn("backup holds: plans, keepsakes; some of it is not here yet", r.stdout)  # beta 0.5: no counts
        self.assertNotRegex(r.stdout, r"\d")
        self.assertIn("nothing changed", r.stdout)
        r = self.run_cli(["restore", str(out), "--yes"], {"S2R_BACKUP_PASSPHRASE": "backup passphrase"})
        self.assertIn("merged: what was new was added", r.stdout)
        r = self.run_cli(["restore", str(out), "--yes"], {"S2R_BACKUP_PASSPHRASE": "wrong passphrase!"})
        self.assertEqual(r.returncode, 2)
        r = self.run_cli(["open-link", link, "--save"])
        self.assertEqual(r.returncode, 0, r.stderr)
        r = self.run_cli(["keepsakes"])
        self.assertIn("signatures: 0  valid", r.stdout)


if __name__ == "__main__":
    unittest.main()
