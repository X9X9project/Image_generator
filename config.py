"""
config.py - Shared runtime configuration helpers.
"""

from __future__ import annotations

import datetime as _dt
import os
import shutil
from pathlib import Path

DEFAULT_OUTPUT_BASE = r"\\192.168.1.3\x9产品资料库\TK矩阵推广成片\图文内容"
WORKSPACE_DIR_NAME = "_workspace"
PUBLIC_CATEGORY_DIRS = ("feminine_care", "baby", "adult_care", "pet", "uncategorized")
_MIGRATED_OUTPUT_DIRS: set[str] = set()
_MIGRATING_OUTPUT_DIRS: set[str] = set()

LEGACY_FILE_MAP = {
    "raw_intel.json": ("intel", "raw_intel.json"),
    "viral_rules.json": ("viral_rules.json",),
    "photos_meta.json": ("photos_meta.json",),
    "photos_fetch_state.json": ("photos_fetch_state.json",),
    "photos_review.csv": ("photos_review.csv",),
    "ai_images_meta.json": ("ai_images_meta.json",),
    "review_decisions.json": ("review_decisions.json",),
    "final_pairs.json": ("final_pairs.json",),
    "final_pairs.csv": ("final_pairs.csv",),
    "pairing_report.json": ("pairing_report.json",),
    "unmatched_copy_items.json": ("unmatched_copy_items.json",),
}

LEGACY_DIR_MAP = {
    "copywriting": ("copywriting",),
    "photo": ("photos",),
    "photos": ("photos",),
    "ai_generated": ("ai_generated",),
    "approved": ("approved",),
}


def project_root() -> Path:
    return Path(__file__).resolve().parent


def load_local_env(env_path: Path | None = None, override: bool = True) -> Path:
    """Load a simple KEY=VALUE .env file without extra dependencies."""
    env_file = env_path or (project_root() / ".env")
    if not env_file.exists():
        return env_file

    for raw_line in env_file.read_text(encoding="utf-8-sig").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue

        key, value = line.split("=", 1)
        key = key.strip().removeprefix("export ").strip()
        value = value.strip().strip('"').strip("'")
        if key:
            current = os.environ.get(key)
            if override or current is None or not str(current).strip():
                os.environ[key] = value

    return env_file


def get_date_str(date_str: str | None = None) -> str:
    return date_str or _dt.date.today().strftime("%Y-%m-%d")


def env_value(name: str, default: str = "") -> str:
    load_local_env()
    return os.environ.get(name, default).strip()


def has_env(name: str) -> bool:
    return bool(env_value(name))


def get_output_base() -> Path:
    return Path(env_value("X9_OUTPUT", DEFAULT_OUTPUT_BASE))


def get_output_dir(date_str: str | None = None) -> Path:
    return get_output_base() / get_date_str(date_str)


def ensure_output_dir(date_str: str | None = None) -> Path:
    output_dir = get_output_dir(date_str)
    output_dir.mkdir(parents=True, exist_ok=True)
    ensure_workspace_layout(output_dir)
    return output_dir


def get_workspace_dir(output_dir: Path | str) -> Path:
    output_path = Path(output_dir)
    work_dir = output_path / WORKSPACE_DIR_NAME
    work_dir.mkdir(parents=True, exist_ok=True)
    hide_path_on_windows(work_dir)
    return work_dir


def workspace_path(output_dir: Path | str, *parts: str) -> Path:
    migrate_legacy_date_dir(output_dir)
    return get_workspace_dir(output_dir).joinpath(*parts)


def ensure_workspace_layout(output_dir: Path | str) -> Path:
    work_dir = get_workspace_dir(output_dir)
    for child in ("intel", "photos", "ai_generated", "copywriting", "approved"):
        (work_dir / child).mkdir(parents=True, exist_ok=True)
    manual_root = work_dir / "manual_sources"
    for child in ("stocksnap", "kaboompics", "nappy", "other"):
        (manual_root / child).mkdir(parents=True, exist_ok=True)
    hide_path_on_windows(work_dir)
    return work_dir


def hide_path_on_windows(path: Path) -> None:
    if os.name != "nt":
        return
    try:
        import ctypes

        FILE_ATTRIBUTE_HIDDEN = 0x2
        FILE_ATTRIBUTE_SYSTEM = 0x4
        current = ctypes.windll.kernel32.GetFileAttributesW(str(path))
        if current == -1:
            return
        target = current | FILE_ATTRIBUTE_HIDDEN
        if current & FILE_ATTRIBUTE_SYSTEM:
            target = target | FILE_ATTRIBUTE_SYSTEM
        ctypes.windll.kernel32.SetFileAttributesW(str(path), target)
    except Exception:
        return


def should_copy_file(src: Path, dst: Path) -> bool:
    if not dst.exists():
        return True
    try:
        return src.stat().st_mtime > dst.stat().st_mtime
    except Exception:
        return True


def migrate_legacy_date_dir(output_dir: Path | str) -> Path:
    output_path = Path(output_dir)
    key = str(output_path).lower()
    if key in _MIGRATED_OUTPUT_DIRS or key in _MIGRATING_OUTPUT_DIRS:
        return output_path

    _MIGRATING_OUTPUT_DIRS.add(key)
    try:
        work_dir = ensure_workspace_layout(output_path)

        for legacy_name, dest_parts in LEGACY_FILE_MAP.items():
            src = output_path / legacy_name
            if not src.exists() or not src.is_file():
                continue
            dst = work_dir.joinpath(*dest_parts)
            dst.parent.mkdir(parents=True, exist_ok=True)
            if should_copy_file(src, dst):
                shutil.copy2(src, dst)

        for legacy_name, dest_parts in LEGACY_DIR_MAP.items():
            src_dir = output_path / legacy_name
            if not src_dir.exists() or not src_dir.is_dir() or src_dir == work_dir:
                continue
            dst_dir = work_dir.joinpath(*dest_parts)
            dst_dir.parent.mkdir(parents=True, exist_ok=True)
            shutil.copytree(src_dir, dst_dir, dirs_exist_ok=True)

        hide_path_on_windows(work_dir)
        _MIGRATED_OUTPUT_DIRS.add(key)
        return output_path
    finally:
        _MIGRATING_OUTPUT_DIRS.discard(key)


def mask_secret(value: str) -> str:
    if not value:
        return "(missing)"
    if len(value) <= 8:
        return "*" * len(value)
    return f"{value[:4]}...{value[-4:]}"
