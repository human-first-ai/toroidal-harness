# SPDX-License-Identifier: MIT
# Contributor: Grok (Grokbot). Beta 0.4: woven-thread keepsakes (mirrors web/keepsake.mjs).
# Co-signatures: ECDSA P-256 with SHA-256 over the shared fields (never the note). Public keys are
# raw uncompressed points and signatures raw r||s, both base64url, exactly as WebCrypto makes them.
# No server and no public record: links are sent by the people themselves.
import json

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature, encode_dss_signature

from .records import KEEPSAKE_V, errors
from .share import b64url_decode, b64url_encode, pack_json, unpack_json

ASK_PREFIX, REPLY_PREFIX = "k1.", "k2."


def keepsake_for(plan, keepsake_id, date):
    return {"id": keepsake_id, "plan_id": plan["id"], "date": date, "title": plan["title"],
            "kind": plan["offline_step"], "threads": min(7, len(plan.get("people") or []) + 1)}


def keepsake_message(k):
    return b"screen-to-room keepsake v1\n" + json.dumps(
        [k["id"], k["title"], k["date"], k["kind"], k["threads"]], ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def new_device_key():
    return ec.generate_private_key(ec.SECP256R1())


def public_raw(private_key):
    return b64url_encode(private_key.public_key().public_bytes(serialization.Encoding.X962,
                                                               serialization.PublicFormat.UncompressedPoint))


def sign(k, private_key):
    r, s = decode_dss_signature(private_key.sign(keepsake_message(k), ec.ECDSA(hashes.SHA256())))
    return {"pub": public_raw(private_key), "sig": b64url_encode(r.to_bytes(32, "big") + s.to_bytes(32, "big"))}


def verify(k, sig):
    try:
        key = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), b64url_decode(sig["pub"]))
        raw = b64url_decode(sig["sig"])
        if len(raw) != 64:
            return False
        key.verify(encode_dss_signature(int.from_bytes(raw[:32], "big"), int.from_bytes(raw[32:], "big")),
                   keepsake_message(k), ec.ECDSA(hashes.SHA256()))
        return True
    except (InvalidSignature, ValueError, KeyError, TypeError):
        return False


def _sig_ok(sig):
    return not errors(KEEPSAKE_V, {"id": "000000000000", "date": "2000-01-01", "title": "x", "kind": "in_person",
                                   "threads": 1, "sigs": [sig]})


def ask_fragment(k, sig):
    return ASK_PREFIX + pack_json({"v": 1, "id": k["id"], "t": k["title"], "d": k["date"], "k": k["kind"],
                                   "n": k["threads"], "pub": sig["pub"], "sig": sig["sig"]})


def fragment_to_ask(fragment):
    frag = str(fragment or "").split("#", 1)[-1]
    if not frag.startswith(ASK_PREFIX) or len(frag) > 4000:
        raise ValueError("not a co-sign link")
    o = unpack_json(frag[len(ASK_PREFIX):])
    if o.get("v") != 1 or sorted(o) != ["d", "id", "k", "n", "pub", "sig", "t", "v"]:
        raise ValueError("unknown co-sign link")
    k = {"id": o["id"], "date": o["d"], "title": o["t"], "kind": o["k"], "threads": o["n"]}
    sig = {"pub": o["pub"], "sig": o["sig"]}
    if errors(KEEPSAKE_V, k) or not _sig_ok(sig):
        raise ValueError("bad co-sign link")
    return k, sig


def reply_fragment(keepsake_id, sig):
    return REPLY_PREFIX + pack_json({"v": 1, "id": keepsake_id, "pub": sig["pub"], "sig": sig["sig"]})


def fragment_to_reply(fragment):
    frag = str(fragment or "").split("#", 1)[-1]
    if not frag.startswith(REPLY_PREFIX) or len(frag) > 2000:
        raise ValueError("not a reply link")
    o = unpack_json(frag[len(REPLY_PREFIX):])
    if o.get("v") != 1 or sorted(o) != ["id", "pub", "sig", "v"]:
        raise ValueError("unknown reply link")
    sig = {"pub": o["pub"], "sig": o["sig"]}
    if not _sig_ok(sig) or errors(KEEPSAKE_V, {"id": o["id"], "date": "2000-01-01", "title": "x", "kind": "in_person", "threads": 1}):
        raise ValueError("bad reply link")
    return o["id"], sig
