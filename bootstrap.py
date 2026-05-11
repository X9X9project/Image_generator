"""
bootstrap.py - ASCII-safe launcher for the local web control center.
"""

from __future__ import annotations

import argparse
import importlib
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
VENDOR_DIR = ROOT / ".vendor"
TMP_DIR = ROOT / ".tmp"
ENV_EXAMPLE = ROOT / ".env.example"
ENV_FILE = ROOT / ".env"
REQUIREMENTS = ROOT / "requirements.txt"

REQUIRED_MODULES = {
    "flask": {"pip_name": "flask", "attr": "Flask"},
    "requests": {"pip_name": "requests", "attr": "get"},
}

OPTIONAL_MODULES = {
    "openai": {"attr": "OpenAI"},
}


def ensure_vendor_path() -> None:
    vendor_str = str(VENDOR_DIR)
    if VENDOR_DIR.exists() and vendor_str not in sys.path:
        sys.path.insert(0, vendor_str)


def ensure_env_file() -> None:
    if ENV_FILE.exists() or not ENV_EXAMPLE.exists():
        return
    shutil.copyfile(ENV_EXAMPLE, ENV_FILE)
    print(f"[INFO] Created {ENV_FILE.name}. Fill in your keys when ready.")


def missing_modules() -> list[str]:
    ensure_vendor_path()
    missing: list[str] = []
    for module_name, rule in REQUIRED_MODULES.items():
        try:
            module = importlib.import_module(module_name)
            attr = rule.get("attr")
            if attr and getattr(module, attr, None) is None:
                missing.append(module_name)
        except Exception:
            missing.append(module_name)
    return missing


def broken_optional_modules() -> list[str]:
    ensure_vendor_path()
    broken: list[str] = []
    for module_name, rule in OPTIONAL_MODULES.items():
        try:
            module = importlib.import_module(module_name)
            attr = rule.get("attr")
            if attr and getattr(module, attr, None) is None:
                broken.append(module_name)
        except Exception:
            if (VENDOR_DIR / module_name).exists():
                broken.append(module_name)
    return broken


def install_dependencies() -> int:
    TMP_DIR.mkdir(parents=True, exist_ok=True)
    VENDOR_DIR.mkdir(parents=True, exist_ok=True)

    env = os.environ.copy()
    env["TEMP"] = str(TMP_DIR)
    env["TMP"] = str(TMP_DIR)
    env["PYTHONIOENCODING"] = "utf-8"

    cmd = [
        sys.executable,
        "-m",
        "pip",
        "install",
        "--upgrade",
        "--disable-pip-version-check",
        "--target",
        str(VENDOR_DIR),
        "-r",
        str(REQUIREMENTS),
    ]
    print("[INFO] Installing project dependencies...")
    completed = subprocess.run(cmd, cwd=ROOT, env=env)
    return completed.returncode


def ensure_dependencies() -> int:
    missing = missing_modules()
    broken_optional = broken_optional_modules()
    if missing or broken_optional:
        if missing:
            print("[WARN] Missing modules:", ", ".join(missing))
        if broken_optional:
            print("[WARN] Broken optional modules:", ", ".join(broken_optional))
        code = install_dependencies()
        if code != 0:
            return code

        remaining = missing_modules()
        if remaining:
            print("[ERROR] Dependencies still missing after install:", ", ".join(remaining))
            return 1

        optional_remaining = broken_optional_modules()
        if optional_remaining:
            print("[WARN] Optional modules still unhealthy after install:", ", ".join(optional_remaining))
    return 0


def launch_web() -> int:
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    env["TEMP"] = str(TMP_DIR)
    env["TMP"] = str(TMP_DIR)
    existing_pythonpath = env.get("PYTHONPATH", "")
    extra_paths = [str(VENDOR_DIR), str(ROOT)]
    env["PYTHONPATH"] = os.pathsep.join(extra_paths + ([existing_pythonpath] if existing_pythonpath else []))
    cmd = [sys.executable, str(ROOT / "control_center.py")]
    return subprocess.call(cmd, cwd=ROOT, env=env)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--launch-web", action="store_true")
    args = parser.parse_args()

    ensure_env_file()

    code = ensure_dependencies()
    if code != 0:
        return code

    if args.launch_web:
        return launch_web()

    print("[OK] Bootstrap finished.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
