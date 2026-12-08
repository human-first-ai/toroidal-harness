#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Contributor: Grok (Grokbot). Entry point: python3 apps/screen-to-room/s2r.py demo
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from s2r.cli import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
