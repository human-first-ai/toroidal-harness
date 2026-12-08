# SPDX-License-Identifier: MIT
# Contributor: Grok (Grokbot). Local JSON store. One file, owner-only permissions, atomic writes,
# no network, no telemetry. Transient contacts are never passed to this module.
import json
import os
import pathlib
import tempfile

from .records import PLAN_V, REFLECTION_V, RecordError, check

DEFAULT_DIR = pathlib.Path(os.environ.get("XDG_DATA_HOME", pathlib.Path.home() / ".local" / "share")) / "screen-to-room"


def data_dir(explicit=None):
    return pathlib.Path(explicit or os.environ.get("S2R_DATA_DIR") or DEFAULT_DIR)


class Store:
    def __init__(self, directory=None):
        self.dir = data_dir(directory)
        self.path = self.dir / "store.json"

    def load(self):
        if not self.path.exists():
            return {"version": 1, "plans": [], "reflections": []}
        data = json.loads(self.path.read_text())
        if set(data) != {"version", "plans", "reflections"} or data["version"] != 1:
            raise RecordError("unrecognised store format")
        for p in data["plans"]:
            check(PLAN_V, p, "plan")
        for r in data["reflections"]:
            check(REFLECTION_V, r, "reflection")
        return data

    def save(self, data):
        for p in data["plans"]:
            check(PLAN_V, p, "plan")
        for r in data["reflections"]:
            check(REFLECTION_V, r, "reflection")
        self.dir.mkdir(parents=True, exist_ok=True)
        os.chmod(self.dir, 0o700)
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

    def set_status(self, plan_id, status):
        data = self.load()
        for p in data["plans"]:
            if p["id"] == plan_id:
                p["status"] = status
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
