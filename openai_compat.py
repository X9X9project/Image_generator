"""
Helpers for using the OpenAI SDK as an optional dependency.
"""

from __future__ import annotations

import importlib
import sys
from pathlib import Path
from typing import Any

from bootstrap_vendor import ensure_vendor_path

ROOT = Path(__file__).resolve().parent
VENDOR_DIR = ROOT / ".vendor"


def _purge_openai_modules() -> None:
    for key in list(sys.modules):
        if key == "openai" or key.startswith("openai."):
            sys.modules.pop(key, None)


def get_openai_class() -> type[Any] | None:
    ensure_vendor_path()
    vendor_str = str(VENDOR_DIR)

    search_modes = [
        ("vendor-first", True),
        ("system-only", False),
    ]

    for _, use_vendor in search_modes:
        had_vendor = vendor_str in sys.path
        if use_vendor and not had_vendor:
            sys.path.insert(0, vendor_str)
        if not use_vendor and had_vendor:
            sys.path = [entry for entry in sys.path if entry != vendor_str]

        _purge_openai_modules()
        try:
            module = importlib.import_module("openai")
            client_cls = getattr(module, "OpenAI", None)
            if client_cls is not None:
                return client_cls
        except Exception:
            pass
        finally:
            if use_vendor and not had_vendor:
                sys.path = [entry for entry in sys.path if entry != vendor_str]
            if not use_vendor and had_vendor and vendor_str not in sys.path:
                sys.path.insert(0, vendor_str)

    _purge_openai_modules()
    return None


def sdk_available() -> bool:
    return get_openai_class() is not None


def build_client(api_key: str | None):
    if not api_key:
        return None
    client_cls = get_openai_class()
    if client_cls is None:
        return None
    try:
        return client_cls(api_key=api_key)
    except Exception:
        return None
