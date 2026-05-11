"""
Ensure local vendored dependencies are importable before third-party imports.
"""

from __future__ import annotations

import sys
from pathlib import Path


def ensure_vendor_path() -> None:
    vendor_dir = Path(__file__).resolve().parent / ".vendor"
    vendor_str = str(vendor_dir)
    if vendor_dir.exists() and vendor_str not in sys.path:
        sys.path.insert(0, vendor_str)
