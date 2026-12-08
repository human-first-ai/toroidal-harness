# SPDX-License-Identifier: MIT
# Contributor: Grok (Grokbot). Beta 0.4: moving data with no server (mirrors web/share.mjs).
# - Share-a-plan link: the plan inside the link's fragment (after "#"), no names unless asked,
#   the plan's time zone included. The receiver previews it and decides whether to save it.
# - Backup file: an s2r-envelope-1 (see vault.py) around {version, plans, reflections, keepsakes}.
#   Restoring previews first, then merges by id or replaces.
import base64
import json
import os
import re

from . import vault
from .records import KEEPSAKE_V, PLAN_V, REFLECTION_V, errors
from .invite import ZONE

PLAN_PREFIX = "p1."
MAX_FRAGMENT = 8000
COLLECTIONS = ("plans", "reflections", "keepsakes")
_CHECKS = {"plans": PLAN_V, "reflections": REFLECTION_V, "keepsakes": KEEPSAKE_V}


def b64url_encode(data):
    return base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")


def b64url_decode(text):
    if not re.fullmatch(r"[A-Za-z0-9_-]*", text):
        raise ValueError("not base64url")
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def pack_json(obj):
    """Compact JSON in the given key order: byte-identical to JSON.stringify in the browser."""
    return b64url_encode(json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))


def unpack_json(text):
    obj = json.loads(b64url_decode(text).decode("utf-8"))
    if not isinstance(obj, dict):
        raise ValueError("not an object")
    return obj


def plan_to_fragment(plan, tz, include_names=False):
    o = {"v": 1, "t": plan["title"], "k": plan["offline_step"], "o": plan["options"],
         "m": plan["duration_minutes"], "z": tz}
    if plan.get("place"):
        o["pl"] = plan["place"]
    if include_names and plan.get("people"):
        o["n"] = plan["people"]
    return PLAN_PREFIX + pack_json(o)


def fragment_to_plan(fragment):
    frag = str(fragment or "").split("#", 1)[-1]
    if not frag.startswith(PLAN_PREFIX) or len(frag) > MAX_FRAGMENT:
        raise ValueError("not a plan link")
    o = unpack_json(frag[len(PLAN_PREFIX):])
    if o.get("v") != 1 or set(o) - {"v", "t", "k", "o", "m", "z", "pl", "n"}:
        raise ValueError("unknown plan link version or field")
    if not (isinstance(o.get("z"), str) and len(o["z"]) <= 64 and ZONE.match(o["z"])):
        raise ValueError("bad time zone")
    shared = {"title": o.get("t"), "offline_step": o.get("k"), "options": o.get("o"),
              "duration_minutes": o.get("m"), "tz": o["z"]}
    if "pl" in o:
        shared["place"] = o["pl"]
    if "n" in o:
        shared["people"] = o["n"]
    errs = errors(PLAN_V, {"id": "000000000000", "status": "planned", "created": "2000-01-01", **shared})
    if errs:
        raise ValueError("bad plan: " + "; ".join(errs))
    return shared


# ---- locked share link (beta 0.5; mirrors lockFragment / unlockFragment in web/share.mjs) ----------
LOCKED_PREFIX = "s1."
MAX_LOCKED = 11000
SHARE_AAD = b"screen-to-room share v1"


def lock_fragment(fragment, passphrase, salt=None, iv=None):
    if not str(fragment).startswith(PLAN_PREFIX):
        raise ValueError("not a plan link")
    salt, iv = salt or os.urandom(16), iv or os.urandom(12)
    key = vault.derive_key(passphrase, salt, vault.DEFAULT_ITERATIONS)
    ct = vault._aesgcm()(key.key).encrypt(iv, b64url_decode(fragment[len(PLAN_PREFIX):]), SHARE_AAD)
    return LOCKED_PREFIX + b64url_encode(salt + iv + ct)


def unlock_fragment(fragment, passphrase):
    frag = str(fragment or "").split("#", 1)[-1]
    if not frag.startswith(LOCKED_PREFIX) or len(frag) > MAX_LOCKED:
        raise ValueError("not a locked link")
    raw = b64url_decode(frag[len(LOCKED_PREFIX):])
    if len(raw) < 28 + 16:
        raise ValueError("not a locked link")
    key = vault.derive_key(passphrase, raw[:16], vault.DEFAULT_ITERATIONS)
    from cryptography.exceptions import InvalidTag
    try:
        pt = vault._aesgcm()(key.key).decrypt(raw[16:28], raw[28:], SHARE_AAD)
    except InvalidTag as e:
        raise vault.VaultError("wrong passphrase or damaged link") from e
    return PLAN_PREFIX + b64url_encode(pt)


# ---- backup file ------------------------------------------------------------------------------
def backup_data(data):
    return {"version": 1, "plans": data["plans"], "reflections": data["reflections"],
            "keepsakes": data.get("keepsakes", [])}


def backup_file_name(iso_date, word="backup"):
    return f"{word}-{iso_date}.json"


def check_backup(data):
    if not isinstance(data, dict) or data.get("version") != 1 or not isinstance(data.get("plans"), list) \
            or not isinstance(data.get("reflections"), list):
        raise ValueError("not a backup")
    extra = set(data) - {"version", *COLLECTIONS}
    if extra:
        raise ValueError(f"unknown field {sorted(extra)[0]}")
    out = backup_data(data)
    if not isinstance(out["keepsakes"], list):
        raise ValueError("not a backup")
    for c in COLLECTIONS:
        for r in out[c]:
            if errors(_CHECKS[c], r):
                raise ValueError(f"bad {c} record")
    return out


def export_backup(data, passphrase):
    errs = vault.passphrase_errors(passphrase)
    if errs:
        raise ValueError("passphrase: " + "; ".join(errs))
    return vault.seal(backup_data(data), vault.new_key(passphrase))


def open_backup(envelope, passphrase):
    if not vault.is_envelope(envelope):
        raise ValueError("not a backup file")
    data, _ = vault.open_envelope(envelope, passphrase)
    return check_backup(data)


def backup_preview(local, incoming):
    out = {}
    for c in COLLECTIONS:
        ids = {r["id"] for r in local.get(c, [])}
        out[c] = {"total": len(incoming[c]), "fresh": sum(r["id"] not in ids for r in incoming[c])}
    return out


def merge_by_id(local, incoming):
    """Everything here stays as it is; records from the backup with a new id are added."""
    out, added = dict(local), 0
    for c in COLLECTIONS:
        ids = {r["id"] for r in local.get(c, [])}
        fresh = [r for r in incoming[c] if r["id"] not in ids]
        out[c] = list(local.get(c, [])) + fresh
        added += len(fresh)
    return out, added
