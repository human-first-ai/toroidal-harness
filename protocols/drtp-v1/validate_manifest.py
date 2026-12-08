# SPDX-License-Identifier: MIT
# Contributor: Grok (Grokbot), 2026-12-07. Validate DRTP-v1 node manifests against
# drtp-node.schema.json (JSON Schema draft 2020-12). Usage: python3 validate_manifest.py FILE...
import json
import pathlib
import sys

from jsonschema import Draft202012Validator

SCHEMA_PATH = pathlib.Path(__file__).resolve().parent / "drtp-node.schema.json"


def load_validator():
    schema = json.loads(SCHEMA_PATH.read_text())
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema)


def errors_for(manifest, validator=None):
    v = validator or load_validator()
    return sorted(f"{'/'.join(map(str, e.absolute_path)) or '(root)'}: {e.message}"
                  for e in v.iter_errors(manifest))


def main(paths):
    v = load_validator()
    bad = 0
    for p in paths:
        errs = errors_for(json.loads(pathlib.Path(p).read_text()), v)
        print(f"{'PASS' if not errs else 'FAIL'} {p}")
        for e in errs:
            print(f"    {e}")
        bad += bool(errs)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
