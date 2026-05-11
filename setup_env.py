"""
setup_env.py - Lightweight environment validation for local deployment.
"""

from __future__ import annotations

import argparse
from pathlib import Path

from config import ensure_output_dir, ensure_workspace_layout, env_value, get_date_str, get_output_base, load_local_env, mask_secret

load_local_env()


def show_status(name: str, required: bool) -> bool:
    value = env_value(name)
    ok = bool(value)
    status = "OK" if ok else ("MISSING" if required else "OPTIONAL")
    shown = mask_secret(value) if "KEY" in name else (value or "(not set)")
    print(f"{name:<24} {status:<9} {shown}")
    return ok


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--date", default=None)
    parser.add_argument("--prepare-date-dir", action="store_true")
    args = parser.parse_args()

    date_str = get_date_str(args.date)
    print("\nX9 环境检查")
    print("-" * 60)
    show_status("OPENAI_API_KEY", required=True)
    show_status("PEXELS_API_KEY", required=False)
    show_status("UNSPLASH_ACCESS_KEY", required=False)
    show_status("PIXABAY_API_KEY", required=False)
    show_status("X9_OUTPUT", required=True)
    print("-" * 60)

    output_base = get_output_base()
    print(f"输出根目录: {output_base}")
    print(f"目标日期目录: {output_base / date_str}")

    if args.prepare_date_dir:
        try:
            target = ensure_output_dir(date_str)
            ensure_workspace_layout(target)
            print(f"已准备目录: {target}")
        except Exception as exc:
            print(f"目录准备失败: {exc}")
            return 1

    env_file = Path(__file__).resolve().with_name(".env")
    print(f".env 文件: {env_file}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
