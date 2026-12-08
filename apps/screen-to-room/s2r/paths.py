# SPDX-License-Identifier: MIT
# Contributor: Grok (Grokbot). Locations inside the repository.
import pathlib
import sys

APP_DIR = pathlib.Path(__file__).resolve().parents[1]
REPO_DIR = APP_DIR.parents[1]
PROTOCOL_DIR = REPO_DIR / "protocols" / "drtp-v1"
WEB_DIR = APP_DIR / "web"
SCHEMA_DIR = APP_DIR / "schemas"
SAMPLE_STORE = APP_DIR / "sample" / "sample-store.json"
NODE_MANIFEST = APP_DIR / "node.manifest.json"

if str(PROTOCOL_DIR) not in sys.path:
    sys.path.insert(0, str(PROTOCOL_DIR))
