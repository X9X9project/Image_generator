"""
photo_modes.py - shared photo generation/fetch modes.
"""

from __future__ import annotations

DEFAULT_PHOTO_MODE = "stock_fetch"

PHOTO_MODE_OPTIONS = [
    {
        "key": "stock_fetch",
        "label": "图库抓图",
        "summary": "从 Pexels / Unsplash / Pixabay 等来源抓竖屏背景图。",
    },
    {
        "key": "text_cards",
        "label": "互动话题卡",
        "summary": "不抓图，直接生成带互动文案的社媒笔记风格背景图。",
    },
]

PHOTO_MODE_MAP = {item["key"]: item for item in PHOTO_MODE_OPTIONS}


def normalize_photo_mode(value: str | None) -> str:
    key = str(value or "").strip().lower()
    if key in PHOTO_MODE_MAP:
        return key
    return DEFAULT_PHOTO_MODE


def photo_mode_label(value: str | None) -> str:
    return PHOTO_MODE_MAP[normalize_photo_mode(value)]["label"]
