#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Contributor: Grok (Grokbot). CI wrapper for the legacy page tests (tests/v1/test_sim.py and
# tests/v2-grok/test_v2.py). Those scripts print a JSON report but exit 0 even when a check
# fails, so this wrapper runs one of them, creates the screenshots-out/ folder they write to,
# reads the report, and exits 1 if any check failed or the report could not be read.
import json
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
TOP_LEVEL_CHECKS = ["raf_advances", "tor_more_coherent_than_ff_after", "blueprint_open", "bp_js_has_ringStep",
                    "pause_holds", "mobile_no_hscroll"]


def main(script):
    (ROOT / "screenshots-out").mkdir(exist_ok=True)
    r = subprocess.run([sys.executable, str(ROOT / script)], cwd=ROOT, capture_output=True, text=True)
    print(r.stdout)
    if r.stderr:
        print(r.stderr, file=sys.stderr)
    if r.returncode != 0:
        print(f"FAIL {script}: exited {r.returncode}")
        return 1
    try:
        report = json.loads(r.stdout[r.stdout.index("{"):])
    except (ValueError, json.JSONDecodeError):
        print(f"FAIL {script}: no JSON report")
        return 1
    failed = []
    if "checks" in report:
        failed += [k for k, v in report["checks"].items() if v is not True]
        passed, total = report.get("passed"), report.get("total")
        if passed != total:
            failed.append(f"passed {passed} of {total}")
    else:  # v1: boolean checks and error lists at the top level
        failed += [k for k in TOP_LEVEL_CHECKS if report.get(k) is not True]
        if report.get("errors"):
            failed.append(f"errors: {report['errors']}")
        if report.get("external_requests"):
            failed.append(f"external requests: {report['external_requests']}")
        passed = sum(report.get(k) is True for k in TOP_LEVEL_CHECKS)
        total = len(TOP_LEVEL_CHECKS)
    print(f"{'FAIL' if failed else 'OK'} {script}: {passed}/{total} checks passed; failed: {failed}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
