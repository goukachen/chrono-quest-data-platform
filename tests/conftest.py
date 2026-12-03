"""Shared pytest configuration and import path setup for Chrono Quest tests."""

from __future__ import annotations

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
AI_DEMO_DIR = PROJECT_ROOT / "ai_demo"

for _path in (AI_DEMO_DIR, PROJECT_ROOT):
    _path_str = str(_path)
    if _path_str not in sys.path:
        sys.path.insert(0, _path_str)
