# SPDX-License-Identifier: MIT
# Contributor: Grok (Grokbot). Command-line interface for the Screen-to-Room alpha.
import argparse
import datetime as dt
import getpass
import json
import os
import pathlib
import shutil
import sys
import tempfile

from . import __version__, invite, keepsake, lab, patterns, share, vault
from .paths import SAMPLE_STORE
from .records import RecordError, load_node_manifest, new_id
from .store import Store


def _today():
    return dt.date.today().isoformat()


def cmd_check(args, store):
    m = load_node_manifest()
    print(f"node manifest OK: {m['node_id']} ({m['domain_lane']}), scoring off, "
          f"raw text local only, transient-contact TTL {m['privacy_policy']['transient_contact_ttl_seconds']}s")
    data = store.load()
    lock = "passphrase-encrypted" if store.is_encrypted() else "not encrypted"
    print(f"store OK: {store.path} ({len(data['plans'])} plans, {len(data['reflections'])} reflections, {lock})")


def cmd_protect(args, store):
    store.protect()
    print(f"store encrypted with your passphrase ({vault.CIPHER}, {vault.KDF}, {vault.DEFAULT_ITERATIONS:,} rounds).")
    print("If you forget the passphrase the data cannot be recovered. `wipe --yes` still works without it.")


def cmd_unprotect(args, store):
    store.unprotect()
    print("store decrypted: it is plain JSON on this device again")


def cmd_plan(args, store):
    plan = {"id": new_id(), "title": args.title, "offline_step": args.kind, "options": args.when,
            "duration_minutes": args.minutes, "status": "planned", "created": _today()}
    if args.place:
        plan["place"] = args.place
    if args.note:
        plan["note"] = args.note
    if args.person:
        plan["people"] = [x.strip() for x in args.person]
    plan["tz"] = args.tz or invite.device_zone()
    if not invite.valid_zone(plan["tz"]):
        raise RecordError(f"unknown time zone {plan['tz']!r}")
    store.add_plan(plan)
    print(f"planned {plan['id']}: {plan['title']} ({invite.STEP_WORDS[plan['offline_step']]})")
    return plan


def cmd_list(args, store):
    data = store.load()
    reflected = {r["plan_id"] for r in data["reflections"]}
    if not data["plans"]:
        print("no plans yet")
    for p in data["plans"]:
        when = ", ".join(invite.human_time(o, args.lang, clock=args.clock) for o in p["options"])
        mark = " (reflected)" if p["id"] in reflected else ""
        who = " " + invite.fmt(invite.strings(args.lang)["plans.with"], names=invite.join_names(p["people"], args.lang)) \
            if p.get("people") else ""
        print(f"{p['id']}  {p['status']:<13} {p['title']}: {when}{who}{mark}")


def cmd_invite(args, store):
    plan = store.get_plan(args.plan_id)
    text = invite.invite_text(plan, args.lang, clock=args.clock)
    print(text)
    if args.ics:
        if not 0 <= args.option < len(plan["options"]):
            raise RecordError(f"--option must be 0 to {len(plan['options']) - 1}")
        out = pathlib.Path(args.ics)
        # Beta 0.5: the calendar file describes only its own time option.
        one = invite.invite_text(dict(plan, options=[plan["options"][args.option]]), args.lang, clock=args.clock)
        out.write_text(invite.ics(plan, args.option, description=one))
        print(f"\ncalendar file written: {out}")
    if args.sms:
        prompt = "Phone number(s) for this one message, up to 6, comma-separated (not saved): "
        numbers = getpass.getpass(prompt) if sys.stdin.isatty() else sys.stdin.readline()
        try:
            contact = invite.TransientGroup.parse(numbers)
        finally:
            numbers = None  # drop the local reference too, whatever happens
        link = contact.hand_off(text, args.platform)
        print(f"\nopen this on your phone to send: {link}")
        if contact.size > 1:
            print(f"recipients: {contact.size} (in a group text everyone sees everyone's number)")
        print(f"contact purged: {contact.purged}")


def cmd_done(args, store):
    status = "planned" if args.undo else "not_this_time" if args.not_this_time else "happened"
    p = store.set_status(args.plan_id, status)
    print(f"{p['id']} marked {p['status']}")
    if p["status"] == "happened":
        print("a keepsake was woven for this plan (kept on this device)")
        print("optional: s2r reflect " + p["id"] + " --next \"...\"")


def _new_passphrase(env_name, prompt):
    p = os.environ.get(env_name)
    if p:
        return p
    p = getpass.getpass(prompt)
    if getpass.getpass("Type it again: ") != p:
        raise RecordError("the two passphrases do not match")
    return p


def cmd_backup(args, store):
    """Write an encrypted backup file (s2r-envelope-1). Its passphrase is separate from the store's."""
    word = invite.strings(args.lang)["file.backup_word"]
    out = pathlib.Path(args.out) if args.out else pathlib.Path(share.backup_file_name(_today(), word))
    pw = _new_passphrase("S2R_BACKUP_PASSPHRASE", "Passphrase for this backup (at least 8 characters): ")
    env = share.export_backup(store.load(), pw)
    out.write_text(json.dumps(env))
    os.chmod(out, 0o600)
    print(f"backup written: {out}")
    print("If you lose this passphrase, nobody can open the backup, not even you. There is no reset.")


def cmd_restore(args, store):
    """Preview a backup, then merge it by id (default) or replace everything (--replace). Needs --yes."""
    env = json.loads(pathlib.Path(args.file).read_text())
    pw = os.environ.get("S2R_BACKUP_PASSPHRASE") or getpass.getpass("Passphrase of that backup: ")
    try:
        incoming = share.open_backup(env, pw)
    except vault.VaultError as e:
        # "wrong passphrase", "damaged data", or (older backups) "wrong passphrase or damaged data"
        raise RecordError(str(e))
    local = store.load()
    pv = share.backup_preview(local, incoming)
    # Beta 0.5: which kinds of records it holds and whether any are new here; no numbers.
    kinds = [c for c in share.COLLECTIONS if pv[c]["total"]]
    if not kinds:
        print("backup holds: nothing (it is empty)")
    else:
        fresh = any(pv[c]["fresh"] for c in kinds)
        print("backup holds: " + ", ".join(kinds) + ("; some of it is not here yet" if fresh else "; all of it is already here"))
    if not args.yes:
        print(f"nothing changed; add --yes to {'replace everything' if args.replace else 'merge by id'}")
        return
    if args.replace:
        store.save(incoming)
        print("everything here was replaced with the backup")
    else:
        merged, added = share.merge_by_id(local, incoming)
        store.save(merged)
        print("merged: what was new was added; everything already here was kept" if added
              else "merged: nothing new to add; everything in the backup was already here")


def cmd_share(args, store):
    plan = store.get_plan(args.plan_id)
    tz = invite.safe_zone(plan.get("tz"))
    frag = share.plan_to_fragment(plan, tz, include_names=args.names)
    if args.lock:
        pw = _new_passphrase("S2R_SHARE_PASSPHRASE", "Passphrase for this link (at least 8 characters): ")
        errs = vault.passphrase_errors(pw)
        if errs:
            raise RecordError("passphrase: " + "; ".join(errs))
        frag = share.lock_fragment(frag, pw)
    print(f"{args.base or ''}#{frag}")
    if not args.base:
        print("(add the web app's address in front of the # part, or pass --base)")
    print("names included" if args.names and plan.get("people") else "no names in this link")
    print("locked: only someone with the passphrase can read it; give the passphrase some other way" if args.lock
          else "anyone who has this link can read what is in it")


def cmd_open_link(args, store):
    link = str(args.link).split("#", 1)[-1]
    if link.startswith(share.LOCKED_PREFIX):
        pw = os.environ.get("S2R_SHARE_PASSPHRASE") or getpass.getpass("Passphrase for this link: ")
        try:
            link = share.unlock_fragment(link, pw)
        except vault.VaultError as e:
            raise RecordError(str(e))
    shared = share.fragment_to_plan(link)
    print(f"shared plan (not saved): {shared['title']}")
    tmp = dict(shared, id="000000000000", status="planned", created=_today())
    print(invite.invite_text(tmp, args.lang, tz=shared["tz"], clock=args.clock))
    # Beta 0.5: the same link saved twice is noticed by its content (no id travels in the link).
    if any(invite.plan_key(p) == invite.plan_key(shared) for p in store.load()["plans"]):
        print("this plan is already in your plans; nothing new was saved")
        return
    if not args.save:
        print("nothing saved; add --save to keep it")
        return
    plan = dict(shared, id=new_id(), status="planned", created=_today())
    store.add_plan(plan)
    print(f"saved {plan['id']}")


def cmd_cosign_check(args, store):
    """Verify the signatures on the keepsakes in this store (no network)."""
    for k in store.load().get("keepsakes", []):
        sigs = k.get("sigs", [])
        ok = all(keepsake.verify(k, s) for s in sigs)
        note = f"  (date corrected from the plan; was {k['date_was']})" if k.get("date_was") else ""
        print(f"{k['id']}  {k['date']}  signatures: {len(sigs)}  {'valid' if ok else 'INVALID'}{note}")


def cmd_reflect(args, store):
    r = {"id": new_id(), "plan_id": args.plan_id, "date": _today(), "noticed": args.noticed or "",
         "next_offline_step": args.next}
    if args.carry:
        r["carry_forward"] = args.carry
    if args.outside:
        r["outside_control"] = args.outside
    if args.mine:
        r["in_my_hands"] = args.mine
    store.add_reflection(r)
    print(f"reflection saved on this device. Next offline step: {r['next_offline_step']}")


def cmd_export(args, store):
    out = pathlib.Path(args.out) if args.out else store.dir / "patterns-export.json"
    store.dir.mkdir(parents=True, exist_ok=True)
    payload = patterns.write_export(store.load(), load_node_manifest(), out)
    print(json.dumps(payload, indent=2))
    print(f"written locally to {out} (not sent anywhere)")


def cmd_lab(args, store):
    for k, v in lab.run().items():
        print(f"{k}: {v}")


def cmd_wipe(args, store):
    if not args.yes:
        print("add --yes to erase all plans and reflections on this device")
        return
    print("erased" if store.wipe() else "nothing to erase")


def cmd_load_sample(args, store):
    if store.load()["plans"]:
        raise RecordError("store is not empty; run wipe --yes first")
    store.save(json.loads(SAMPLE_STORE.read_text()))
    print(f"sample data loaded into {store.path}")


def cmd_serve(args, store):
    from .server import make_server
    httpd = make_server(args.port)
    print(f"Screen-to-Room alpha: http://127.0.0.1:{args.port}/  (local only; Ctrl+C to stop)", flush=True)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()


def cmd_demo(args, store):
    tmp = pathlib.Path(args.keep) if args.keep else pathlib.Path(tempfile.mkdtemp(prefix="s2r-demo-"))
    s = Store(tmp)
    run = lambda argv, stdin=None: main(["--data-dir", str(tmp)] + argv, stdin=stdin)  # noqa: E731
    print(f"== Screen-to-Room alpha {__version__} demo (data in {tmp}) ==\n")
    print("-- 1. check this node's manifest against the DRTP-v1 schema"); run(["check"])
    print("\n-- 2. load the sample data"); run(["load-sample"]); run(["list"])
    print("\n-- 3. plan something offline")
    run(["plan", "--title", "Dinner at our place", "--kind", "in_person", "--place", "Home [sample]",
         "--when", "2026-12-18T18:30", "--when", "2026-12-19T18:00", "--minutes", "120"])
    pid = s.load()["plans"][-1]["id"]
    print("\n-- 4. software does the logistics: invite text, calendar file, one-time text hand-off")
    run(["invite", pid, "--ics", str(tmp / "dinner.ics"), "--sms"], stdin="555-0123\n")
    raw = (tmp / "store.json").read_text()
    print(f"phone number present in the store file: {'5550123' in raw.replace('-', '') or '555-0123' in raw}")
    print("\n-- 5. it happened offline; a zero-score reflection ends with the next offline step")
    run(["done", pid])
    run(["reflect", pid, "--noticed", "Setting the date early made it easy.", "--next", "Invite them to the Saturday market."])
    print("\n-- 6. optional: clipped, noised structural pattern, written locally only")
    run(["export-patterns"])
    print("\n-- 7. the DRTP-v1.1 equilibrium layer: distinct inputs, distinct fixed points"); run(["lab"])
    print("\n-- 8. erase everything on this device"); run(["wipe", "--yes"])
    if not args.keep:
        shutil.rmtree(tmp)
    print("\ndemo complete")


def build_parser():
    p = argparse.ArgumentParser(prog="s2r", description="Screen-to-Room alpha: software does the logistics, the time goes offline.")
    p.add_argument("--data-dir", help="where the store lives (default: $S2R_DATA_DIR or ~/.local/share/screen-to-room)")
    p.add_argument("--ask-passphrase", action="store_true",
                   help="prompt for the store passphrase (otherwise $S2R_PASSPHRASE is used if set)")
    p.add_argument("--lang", choices=list(invite.LANGUAGES), default=os.environ.get("S2R_LANG", "en")
                   if os.environ.get("S2R_LANG") in invite.LANGUAGES else "en",
                   help="language for invite text and times (default: $S2R_LANG or en; CLI messages stay in English)")
    p.add_argument("--clock", choices=["12h", "24h"],
                   help="12- or 24-hour times (default: what the language usually uses)")
    p.add_argument("--version", action="version", version=__version__)
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("check", help="validate the node manifest and the local store").set_defaults(fn=cmd_check)
    sp = sub.add_parser("plan", help="plan an in-person meeting or a phone call")
    sp.add_argument("--title", required=True)
    sp.add_argument("--kind", choices=["in_person", "phone_call"], default="in_person")
    sp.add_argument("--place")
    sp.add_argument("--when", action="append", required=True, help="YYYY-MM-DDTHH:MM, up to 3 times")
    sp.add_argument("--minutes", type=int, default=60)
    sp.add_argument("--note")
    sp.add_argument("--person", action="append",
                    help="first name or nickname of someone coming (repeat, up to 6; no numbers or emails)")
    sp.add_argument("--tz", help="IANA time zone of the times (default: this computer's)")
    sp.set_defaults(fn=cmd_plan)
    sub.add_parser("list", help="list plans").set_defaults(fn=cmd_list)
    sp = sub.add_parser("invite", help="print invite text; optionally write a calendar file or hand off to messages")
    sp.add_argument("plan_id")
    sp.add_argument("--ics")
    sp.add_argument("--option", type=int, default=0)
    sp.add_argument("--sms", action="store_true", help="read a phone number from stdin, build an sms: link, purge it")
    sp.add_argument("--platform", choices=["android", "ios"], default="android",
                    help="sms: link format for the phone that will open it (default: android)")
    sp.set_defaults(fn=cmd_invite)
    sp = sub.add_parser("done", help="mark a plan as happened (or not this time)")
    sp.add_argument("plan_id")
    sp.add_argument("--not-this-time", action="store_true")
    sp.add_argument("--undo", action="store_true", help="move the plan back to planned (removes its keepsake)")
    sp.set_defaults(fn=cmd_done)
    sp = sub.add_parser("backup", help="write an encrypted backup file ($S2R_BACKUP_PASSPHRASE or a prompt)")
    sp.add_argument("--out")
    sp.set_defaults(fn=cmd_backup)
    sp = sub.add_parser("restore", help="preview a backup file, then merge it by id or --replace (needs --yes)")
    sp.add_argument("file")
    sp.add_argument("--replace", action="store_true")
    sp.add_argument("--yes", action="store_true")
    sp.set_defaults(fn=cmd_restore)
    sp = sub.add_parser("share", help="print a share-a-plan link (no names unless --names)")
    sp.add_argument("plan_id")
    sp.add_argument("--names", action="store_true")
    sp.add_argument("--lock", action="store_true",
                    help="encrypt the link with a passphrase ($S2R_SHARE_PASSPHRASE or asked); give it some other way")
    sp.add_argument("--base", help="the web app's address, put in front of the #fragment")
    sp.set_defaults(fn=cmd_share)
    sp = sub.add_parser("open-link", help="preview a share-a-plan link; --save keeps it")
    sp.add_argument("link")
    sp.add_argument("--save", action="store_true")
    sp.set_defaults(fn=cmd_open_link)
    sub.add_parser("keepsakes", help="list keepsakes and check their co-signatures").set_defaults(fn=cmd_cosign_check)
    sp = sub.add_parser("reflect", help="zero-score reflection that ends with a next offline step")
    sp.add_argument("plan_id")
    sp.add_argument("--next", required=True)
    sp.add_argument("--noticed")
    sp.add_argument("--carry")
    sp.add_argument("--outside", help="optional: what happened that you couldn't control?")
    sp.add_argument("--mine", help="optional: what's one small step that's yours? (up to 500 characters)")
    sp.set_defaults(fn=cmd_reflect)
    sp = sub.add_parser("export-patterns", help="write a clipped, noised structural pattern to a local file")
    sp.add_argument("--out")
    sp.set_defaults(fn=cmd_export)
    sub.add_parser("protect", help="encrypt the local store with a passphrase (no recovery if forgotten)").set_defaults(fn=cmd_protect)
    sub.add_parser("unprotect", help="decrypt the local store back to plain JSON").set_defaults(fn=cmd_unprotect)
    sub.add_parser("lab", help="show the DRTP-v1.1 fixed-point properties").set_defaults(fn=cmd_lab)
    sp = sub.add_parser("wipe", help="erase all local data")
    sp.add_argument("--yes", action="store_true")
    sp.set_defaults(fn=cmd_wipe)
    sub.add_parser("load-sample", help="load sample data into an empty store").set_defaults(fn=cmd_load_sample)
    sp = sub.add_parser("serve", help="serve the web UI on 127.0.0.1")
    sp.add_argument("--port", type=int, default=8765)
    sp.set_defaults(fn=cmd_serve)
    sp = sub.add_parser("demo", help="run the whole flow in a temporary folder")
    sp.add_argument("--keep", help="keep the demo data in this folder")
    sp.set_defaults(fn=cmd_demo)
    return p


def _passphrase(args):
    if not args.ask_passphrase:
        return os.environ.get("S2R_PASSPHRASE") or None
    p = getpass.getpass("Store passphrase: ")
    if args.cmd == "protect" and getpass.getpass("Type it again: ") != p:
        raise RecordError("the two passphrases do not match")
    return p


def main(argv=None, stdin=None):
    args = build_parser().parse_args(argv)
    old = sys.stdin
    if stdin is not None:
        import io
        sys.stdin = io.StringIO(stdin)
    try:
        load_node_manifest()  # refuse to run with an invalid or permissive manifest
        args.fn(args, Store(args.data_dir, _passphrase(args)))
        return 0
    except (RecordError, ValueError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    finally:
        sys.stdin = old
