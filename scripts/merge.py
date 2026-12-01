#!/usr/bin/env python3
"""Compatibility wrapper; the canonical build entry point is ../main.py."""
from pathlib import Path
import runpy
runpy.run_path(str(Path(__file__).resolve().parents[1] / "main.py"), run_name="__main__")
