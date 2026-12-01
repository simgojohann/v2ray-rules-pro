#!/usr/bin/env python3
"""Sync and SHA-256 verify official V2Fly geodata assets.

Fix (0.3.1): running this file as ``python scripts/sync_official.py`` used
to fail with ``ModuleNotFoundError: No module named 'engine'``, because
Python puts the script's own directory (``scripts/``) on ``sys.path``,
not the project root. The CI, release and daily workflows all invoke it
exactly that way, so the sync step was broken in every workflow. Insert
the project root here so the script works from any working directory.
"""
import argparse, json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from engine.sources import sync_official_assets, SourceSyncError

p = argparse.ArgumentParser(description="Sync and SHA-256 verify official V2Fly geodata assets")
p.add_argument("--output", default="sources/upstream/v2fly")
a = p.parse_args()
try:
    result = sync_official_assets(Path(a.output))
except SourceSyncError as exc:
    raise SystemExit(f"Official source sync failed: {exc}")
print(json.dumps(result, ensure_ascii=False, indent=2))
