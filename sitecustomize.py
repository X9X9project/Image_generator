"""
Auto-load local vendored dependencies when present.
"""

from __future__ import annotations

import sys
from pathlib import Path

vendor_dir = Path(__file__).resolve().parent / ".vendor"
if vendor_dir.exists():
    sys.path.insert(0, str(vendor_dir))
