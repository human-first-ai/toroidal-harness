# SPDX-License-Identifier: MIT
# Contributor: Grok (Grokbot). Local JSON store. One file, owner-only permissions, atomic writes,
# no network, no telemetry. Transient contacts are never passed to this module.
# Beta 0.2: the file can be passphrase-encrypted (see vault.py). An encrypted store stays encrypted
# on every save until `unprotect` is run; wipe never needs the passphrase.
import json
import os
import pathlib
import tempfile

from . import vault
from .records import KEEPSAKE_V, PLAN_V, REFLECTION_V, RecordError, check, new_id

DEFAULT_DIR = pathlib.Path(os.environ.get("XDG_DATA_HOME", pathlib.Path.home() / ".local" / "share")) / "screen-to-room"


def data_dir(explicit=None):
    return pathlib.Path(explicit or os.environ.get("S2R_DATA_DIR") or DEFAULT_DIR)


class Store:
    def __init__(self, directory=None, passphrase=None):
        self.dir = data_dir(directory)
        self.path = self.dir / "store.json"
        self.passphrase = passphrase
        self._key = None        # vault.Key once derived (cached so one command derives once)
        self._encrypt = None    # None: keep the file's current state; True/False: change it

    def is_encrypted(self):
        if not self.path.exists():
            return False
        try:
            return vault.is_envelope(json.loads(self.path.read_text()))
        except ValueError:
            return False

    def _need_passphrase(self):
        if not self.passphrase:
            raise RecordError("this store is passphrase-protected: set S2R_PASSPHRASE or use --ask-passphrase")
        return self.passphrase

    def load(self):
        if not self.path.exists():
            return {"version": 1, "plans": [], "reflections": []}
        data = json.loads(self.path.read_text())
        if vault.is_envelope(data):
            data, self._key = vault.open_envelope(data, self._need_passphrase())
        # Beta 0.4: an optional "keepsakes" list (woven-thread keepsakes, see schemas/keepsake.schema.json).
        if not isinstance(data, dict) or set(data) - {"keepsakes"} != {"version", "plans", "reflections"} or data["version"] != 1:
            raise RecordError("unrecognised store format")
        self._check(data)
        if self._redate(data):
            self.save(data)
        return data

    @staticmethod
    def _redate(data):
        """Beta 0.5.1: keepsakes made in beta 0.4 take their plan's date once (the old date stays in
        "date_was", which their signatures cover). Same rule as the web app."""
        from . import keepsake
        from .invite import happened_date
        plans = {p["id"]: p for p in data["plans"]}
        changed = False
        for k in data.get("keepsakes", []):
            plan = plans.get(k.get("plan_id"))
            if plan and keepsake.redate(k, plan, happened_date(plan)):
                changed = True
        return changed

    @staticmethod
    def _check(data):
        for p in data["plans"]:
            check(PLAN_V, p, "plan")
        for r in data["reflections"]:
            check(REFLECTION_V, r, "reflection")
        if not isinstance(data.get("keepsakes", []), list):
            raise RecordError("unrecognised store format")
        for k in data.get("keepsakes", []):
            check(KEEPSAKE_V, k, "keepsake")

    def save(self, data):
        self._check(data)
        self.dir.mkdir(parents=True, exist_ok=True)
        os.chmod(self.dir, 0o700)
        encrypt = self.is_encrypted() if self._encrypt is None else self._encrypt
        if encrypt:
            if self._key is None:
                self._key = vault.new_key(self._need_passphrase())
            data = vault.seal(data, self._key)
        fd, tmp = tempfile.mkstemp(dir=self.dir, prefix=".store-", suffix=".json")
        with os.fdopen(fd, "w") as f:
            json.dump(data, f, indent=2)
        os.chmod(tmp, 0o600)
        os.replace(tmp, self.path)

    def wipe(self):
        existed = self.path.exists()
        if existed:
            self.path.unlink()
        return existed

    def protect(self):
        """Encrypt the store with self.passphrase (a fresh salt). Creates an empty store if none."""
        if self.is_encrypted():
            raise RecordError("this store is already passphrase-protected")
        errs = vault.passphrase_errors(self.passphrase or "")
        if errs:
            raise RecordError("passphrase: " + "; ".join(errs))
        data = self.load()
        self._key = vault.new_key(self.passphrase)
        self._encrypt = True
        self.save(data)

    def unprotect(self):
        """Decrypt the store back to plain JSON (needs the passphrase)."""
        if not self.is_encrypted():
            raise RecordError("this store is not passphrase-protected")
        data = self.load()
        self._encrypt, self._key = False, None
        self.save(data)

    # ---- operations ---------------------------------------------------------------------
    def add_plan(self, plan):
        data = self.load()
        check(PLAN_V, plan, "plan")
        data["plans"].append(plan)
        self.save(data)
        return plan

    def get_plan(self, plan_id):
        for p in self.load()["plans"]:
            if p["id"] == plan_id:
                return p
        raise RecordError(f"no plan with id {plan_id}")

    def set_status(self, plan_id, status, today=None):
        """Beta 0.4: "happened" also weaves a keepsake for the plan (once); going back to "planned"
        (undo) removes that keepsake again. Beta 0.5: the keepsake carries the plan's date (the latest
        option already past), not the day it was marked; `today` overrides it."""
        from . import keepsake
        from .invite import happened_date
        data = self.load()
        for p in data["plans"]:
            if p["id"] == plan_id:
                p["status"] = status
                ks = [k for k in data.get("keepsakes", []) if k.get("plan_id") != plan_id]
                mine = [k for k in data.get("keepsakes", []) if k.get("plan_id") == plan_id]
                if status == "happened":
                    ks += mine or [keepsake.keepsake_for(p, new_id(), today or happened_date(p))]
                if ks or "keepsakes" in data:
                    data["keepsakes"] = ks
                self.save(data)
                return p
        raise RecordError(f"no plan with id {plan_id}")

    def add_reflection(self, reflection):
        data = self.load()
        check(REFLECTION_V, reflection, "reflection")
        if not any(p["id"] == reflection["plan_id"] for p in data["plans"]):
            raise RecordError("reflection refers to an unknown plan")
        data["reflections"].append(reflection)
        self.save(data)
        return reflection
