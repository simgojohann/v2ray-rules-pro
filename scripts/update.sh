#!/usr/bin/env bash
set -euo pipefail
python scripts/sync_official.py
python -m unittest discover -s tests -v
python main.py --compile-binaries
