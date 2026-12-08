# SPDX-License-Identifier: MIT
# Contributor: Grok (Grokbot). Validation for the node manifest and the local records.
import json
import secrets

from jsonschema import Draft202012Validator

from .paths import NODE_MANIFEST, PROTOCOL_DIR, SCHEMA_DIR


def _validator(path):
    schema = json.loads(path.read_text())
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema)


NODE_V = _validator(PROTOCOL_DIR / "drtp-node.schema.json")
PLAN_V = _validator(SCHEMA_DIR / "plan.schema.json")
REFLECTION_V = _validator(SCHEMA_DIR / "reflection.schema.json")
KEEPSAKE_V = _validator(SCHEMA_DIR / "keepsake.schema.json")


def errors(validator, obj):
    return sorted(f"{'/'.join(map(str, e.absolute_path)) or '(root)'}: {e.message}"
                  for e in validator.iter_errors(obj))


class RecordError(ValueError):
    pass


def check(validator, obj, what):
    errs = errors(validator, obj)
    if errs:
        raise RecordError(f"invalid {what}: " + "; ".join(errs))
    return obj


def load_node_manifest(path=NODE_MANIFEST):
    """Load and validate this app's own DRTP node manifest. The app refuses to run if it fails,
    or if it would allow scoring, uploads, or keeping transient contacts."""
    manifest = json.loads(path.read_text())
    check(NODE_V, manifest, "node manifest")
    if manifest["privacy_policy"]["transient_contact_ttl_seconds"] != 0:
        raise RecordError("this app requires transient_contact_ttl_seconds = 0")
    return manifest


def new_id():
    return secrets.token_hex(6)
