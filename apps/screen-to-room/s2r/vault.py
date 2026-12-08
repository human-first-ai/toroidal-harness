# SPDX-License-Identifier: MIT
# Contributor: Grok (Grokbot). Beta 0.2: optional passphrase encryption at rest for the local store.
# PBKDF2-HMAC-SHA256 (600,000 rounds, 16-byte random salt) -> AES-256-GCM (12-byte random IV per
# save). Same envelope format as web/vault.mjs. Uses hashlib (stdlib) for the key and the
# `cryptography` package for AES-GCM. There is no recovery: a forgotten passphrase means the data
# cannot be decrypted.
import base64
import hashlib
import json
import os
import unicodedata

FORMAT = "s2r-envelope-1"
KDF = "PBKDF2-HMAC-SHA256"
CIPHER = "AES-256-GCM"
DEFAULT_ITERATIONS = 600_000
MIN_ITERATIONS = 100_000
MAX_ITERATIONS = 10_000_000
MIN_PASSPHRASE = 8
AAD = b"screen-to-room store v1"
KEYS = {"cipher", "ciphertext", "format", "iterations", "iv", "kdf", "salt"}
# Beta 0.5: optional key check (separate IV, empty AES-GCM message) tells a wrong passphrase from damage.
CHECK_AAD = b"screen-to-room key check v1"


class VaultError(ValueError):
    pass


def _aesgcm():
    try:
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    except ImportError as e:  # pragma: no cover
        raise VaultError("encryption needs the 'cryptography' package: pip install -r requirements.txt") from e
    return AESGCM


def is_envelope(x):
    return isinstance(x, dict) and x.get("format") == FORMAT


def passphrase_errors(p, confirm=None):
    e = []
    if not isinstance(p, str) or len(p) < MIN_PASSPHRASE:
        e.append(f"use at least {MIN_PASSPHRASE} characters")
    if confirm is not None and p != confirm:
        e.append("the two passphrases do not match")
    return e


class Key:
    """A derived AES key with the salt and round count it came from."""
    __slots__ = ("key", "salt", "iterations")

    def __init__(self, key, salt, iterations):
        self.key, self.salt, self.iterations = key, salt, iterations


def derive_key(passphrase, salt, iterations=DEFAULT_ITERATIONS):
    if type(iterations) is not int or not MIN_ITERATIONS <= iterations <= MAX_ITERATIONS:
        raise VaultError("unsupported key-derivation settings")
    if len(salt) != 16:
        raise VaultError("bad salt")
    pw = unicodedata.normalize("NFC", passphrase).encode("utf-8")
    return Key(hashlib.pbkdf2_hmac("sha256", pw, salt, iterations, dklen=32), salt, iterations)


def new_key(passphrase, iterations=DEFAULT_ITERATIONS):
    return derive_key(passphrase, os.urandom(16), iterations)


def seal(obj, key):
    iv = os.urandom(12)
    pt = json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    ct = _aesgcm()(key.key).encrypt(iv, pt, AAD)
    civ = os.urandom(12)
    check = civ + _aesgcm()(key.key).encrypt(civ, b"", CHECK_AAD)
    b = lambda v: base64.b64encode(v).decode("ascii")  # noqa: E731
    return {"format": FORMAT, "kdf": KDF, "iterations": key.iterations, "salt": b(key.salt),
            "cipher": CIPHER, "iv": b(iv), "ciphertext": b(ct), "check": b(check)}


def open_envelope(env, passphrase):
    """Return (data, key). Raises VaultError on a wrong passphrase, tampering or an unknown format."""
    if not is_envelope(env) or set(env) not in (KEYS, KEYS | {"check"}) or env["kdf"] != KDF or env["cipher"] != CIPHER:
        raise VaultError("unrecognised encrypted store")
    try:
        salt, iv, ct = (base64.b64decode(env[k], validate=True) for k in ("salt", "iv", "ciphertext"))
        check = base64.b64decode(env["check"], validate=True) if "check" in env else None
    except (ValueError, TypeError) as e:
        raise VaultError("unrecognised encrypted store") from e
    if len(iv) != 12 or len(ct) < 16 or (check is not None and len(check) != 28):
        raise VaultError("unrecognised encrypted store")
    key = derive_key(passphrase, salt, env["iterations"])
    from cryptography.exceptions import InvalidTag
    if check is not None:
        try:
            _aesgcm()(key.key).decrypt(check[:12], check[12:], CHECK_AAD)
        except InvalidTag as e:
            raise VaultError("wrong passphrase") from e
    try:
        pt = _aesgcm()(key.key).decrypt(iv, ct, AAD)
    except InvalidTag as e:
        raise VaultError("damaged data" if check is not None else "wrong passphrase or damaged data") from e
    return json.loads(pt.decode("utf-8")), key
