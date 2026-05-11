"""
visual_preferences.py - shared visual preference presets for fetch, intel, and AI.
"""

from __future__ import annotations

DEFAULT_VISUAL_PREFERENCE = "bright_saturated"

VISUAL_PREFERENCE_OPTIONS = [
    {
        "key": "bright_saturated",
        "label": "鲜艳饱和",
        "summary": "更亮、更暖、更抓眼，适合强停留感。",
    },
    {
        "key": "balanced",
        "label": "均衡自然",
        "summary": "真实生活感优先，不过分浓烈，也不过分寡淡。",
    },
    {
        "key": "soft_airy",
        "label": "柔和通透",
        "summary": "更轻、更柔、更有空气感，适合舒服细腻路线。",
    },
    {
        "key": "minimal_text_safe",
        "label": "极简留白",
        "summary": "优先大面积留白和背景感，最适合压大字。",
    },
]

VISUAL_PREFERENCE_MAP = {
    "bright_saturated": {
        "label": "鲜艳饱和",
        "ui_summary": "更亮、更暖、更抓眼，适合强停留感。",
        "gpt_hint": "Lean bright, vivid, colorful, sunlit, pleasantly saturated, and scroll-stopping while keeping negative space for text.",
        "vision_hint": "Strongly reward bright color energy, fresh saturation, and warm scroll-stopping backgrounds.",
        "style_modifier": "bright, colorful, vivid, fresh, pleasantly saturated, sunlit, warm, lively but still realistic",
        "extra_queries": [
            "bright colorful living room wall background copy space vertical",
            "vibrant bedroom background for text vertical",
            "sunlit couch corner colorful home interior copy space",
            "golden hour home interior text overlay background vivid",
            "bright saturated home interior negative space vertical",
            "colorful wall decor home background copy space vertical",
        ],
        "positive_tokens": [
            "bright",
            "vibrant",
            "colorful",
            "sunlit",
            "golden hour",
            "saturated",
            "fresh",
            "warm",
            "vivid",
            "lively",
        ],
        "negative_tokens": [
            "dark",
            "dim",
            "gray",
            "grey",
            "muted",
            "desaturated",
            "monochrome",
            "muddy",
        ],
        "color_moods": [
            "bright sunlit interiors",
            "fresh colorful home tones",
            "warm saturated morning light",
        ],
        "composition_rule": "Use bright, lively backgrounds that still leave clean readable space for large overlay text.",
    },
    "balanced": {
        "label": "均衡自然",
        "ui_summary": "真实生活感优先，不过分浓烈，也不过分寡淡。",
        "gpt_hint": "Lean natural, warm, clean, relatable, and balanced rather than highly stylized or overly muted.",
        "vision_hint": "Reward natural warmth, realism, and text-safe composition over extreme saturation.",
        "style_modifier": "natural, warm, balanced, inviting, realistic, clean, not over-stylized",
        "extra_queries": [
            "natural warm living room background copy space vertical",
            "cozy bedroom background for text vertical",
            "clean home interior background natural light vertical",
            "warm window light hallway background copy space",
            "lived in apartment interior background vertical",
        ],
        "positive_tokens": [
            "natural",
            "warm",
            "clean",
            "cozy",
            "lifestyle",
            "inviting",
            "window light",
        ],
        "negative_tokens": [
            "harsh flash",
            "overprocessed",
            "neon",
            "oversaturated",
            "dramatic set",
        ],
        "color_moods": [
            "natural warm home tones",
            "clean everyday interior light",
            "soft but still lively domestic color",
        ],
        "composition_rule": "Keep the image believable and lived-in, with enough warmth and openness for readable text.",
    },
    "soft_airy": {
        "label": "柔和通透",
        "ui_summary": "更轻、更柔、更有空气感，适合舒服细腻路线。",
        "gpt_hint": "Lean soft, airy, light, calm, and breathable. Favor gentle daylight, pastel or neutral color accents, and a spacious feel.",
        "vision_hint": "Reward airy brightness, clean softness, and calm visual breathing room more than high saturation.",
        "style_modifier": "soft, airy, light-filled, gentle, calm, breathable, pastel or neutral accents, delicate natural light",
        "extra_queries": [
            "soft airy bedroom background for text vertical",
            "light neutral living room wall background copy space",
            "pastel home interior background vertical negative space",
            "gentle morning light apartment background vertical",
            "airy window light home scene text overlay background",
        ],
        "positive_tokens": [
            "soft",
            "airy",
            "light",
            "gentle",
            "neutral",
            "pastel",
            "calm",
            "bright",
        ],
        "negative_tokens": [
            "heavy shadow",
            "neon",
            "busy pattern",
            "dark",
            "harsh",
            "oversaturated",
        ],
        "color_moods": [
            "soft daylight interiors",
            "airy neutral room tones",
            "gentle morning glow",
        ],
        "composition_rule": "Favor light breathable scenes with soft brightness and a calm text-safe atmosphere.",
    },
    "minimal_text_safe": {
        "label": "极简留白",
        "ui_summary": "优先大面积留白和背景感，最适合压大字。",
        "gpt_hint": "Maximize negative space, uncluttered walls, simple backgrounds, and clean text-safe zones. Keep subjects subtle or absent.",
        "vision_hint": "Strongly reward copy space, uncluttered backgrounds, blank wall area, and low subject dominance.",
        "style_modifier": "minimal, uncluttered, copy-space-first, negative-space heavy, clean background, subtle scene depth",
        "extra_queries": [
            "minimal wall background copy space vertical",
            "uncluttered home interior background for text vertical",
            "blank wall living room background vertical",
            "minimal bedroom wall background negative space vertical",
            "clean doorway background copy space portrait orientation",
        ],
        "positive_tokens": [
            "minimal",
            "copy space",
            "negative space",
            "background",
            "uncluttered",
            "blank wall",
            "clean",
            "open area",
            "text safe",
        ],
        "negative_tokens": [
            "busy",
            "clutter",
            "portrait",
            "close up",
            "centered subject",
            "crowded",
            "pattern heavy",
        ],
        "color_moods": [
            "clean open interior tones",
            "quiet minimal backgrounds",
            "clear readable negative space",
        ],
        "composition_rule": "Treat the background as a text stage first: large open zones, low clutter, and no dominant hero subject.",
    },
}


def normalize_visual_preference(value: str | None) -> str:
    key = str(value or "").strip().lower()
    if key in VISUAL_PREFERENCE_MAP:
        return key
    return DEFAULT_VISUAL_PREFERENCE


def visual_preference_profile(value: str | None) -> dict:
    return VISUAL_PREFERENCE_MAP[normalize_visual_preference(value)]


def visual_preference_label(value: str | None) -> str:
    return visual_preference_profile(value)["label"]
