"""
module_text_cards.py - generate note-style interactive topic cards instead of fetching stock images.
"""

from __future__ import annotations

import json
import math
import time
from html import escape
from pathlib import Path

from bootstrap_vendor import ensure_vendor_path

ensure_vendor_path()

from config import env_value, load_local_env, workspace_path
from openai_compat import build_client
from photo_modes import photo_mode_label
from visual_preferences import DEFAULT_VISUAL_PREFERENCE, normalize_visual_preference, visual_preference_label

load_local_env()
client = build_client(env_value("OPENAI_API_KEY"))

CARD_BATCH_SIZE = 20
PHOTO_FETCH_REPORT_FILE = "photos/fetch_report.json"
CANVAS_W = 1080
CANVAS_H = 1440

LOCAL_BADGES = [
    "REAL TALK",
    "HOT TAKE",
    "BE HONEST",
    "COMMENT CHECK",
    "ADULTING",
    "LIFE LATELY",
    "RELATABLE?",
    "LOWKEY TRUE",
]

LOCAL_HEADLINES = [
    "what tiny thing instantly changes your whole mood?",
    "what is one habit that made life easier lately?",
    "what adulting task still drains you every time?",
    "what small comfort do you never skip anymore?",
    "what is something you outgrew but still miss?",
    "what is the most relatable part of your routine?",
    "what is one thing nobody warned you about?",
    "what tiny win made your week feel lighter?",
    "what is your most irrational everyday annoyance?",
    "what is one thing that feels way harder than it should?",
    "what is a soft life habit you wish you started sooner?",
    "what random moment makes you feel at peace instantly?",
    "what is one opinion you will defend every time?",
    "what is your most honest late-night thought lately?",
    "what home ritual makes you feel reset again?",
    "what is something people pretend is easy but is not?",
    "what simple thing feels like luxury to you now?",
    "what is one daily struggle nobody talks about enough?",
    "what is your biggest low-stakes daily frustration?",
    "what feeling are you secretly chasing this month?",
]

LOCAL_FOOTERS = [
    "drop one honest answer below",
    "I know the comments will be too real",
    "tell me yours in one line",
    "someone else definitely feels this too",
    "no judgment, just honesty",
    "this comment section might get personal",
]

THEMES = {
    "bright_saturated": [
        {"bg1": "#ff7a59", "bg2": "#ffce52", "panel": "#fff8ef", "ink": "#1e1c1a", "accent": "#ff4f7b", "shape": "#ffd9e2"},
        {"bg1": "#07b7ff", "bg2": "#38ef7d", "panel": "#fcfffd", "ink": "#16222e", "accent": "#1256ff", "shape": "#b8f0ff"},
        {"bg1": "#ff5f6d", "bg2": "#ffc371", "panel": "#fffaf5", "ink": "#201b18", "accent": "#ff385c", "shape": "#ffd2c7"},
    ],
    "balanced": [
        {"bg1": "#7ec8a5", "bg2": "#f6d365", "panel": "#fffdf8", "ink": "#1a231f", "accent": "#2d6a4f", "shape": "#d7f2d7"},
        {"bg1": "#8ec5fc", "bg2": "#e0c3fc", "panel": "#fffdfd", "ink": "#202235", "accent": "#5a4fcf", "shape": "#e2ddff"},
        {"bg1": "#f6bd60", "bg2": "#f7ede2", "panel": "#fffaf7", "ink": "#2b221c", "accent": "#c76b29", "shape": "#ffe2c3"},
    ],
    "soft_airy": [
        {"bg1": "#dfe9f3", "bg2": "#ffffff", "panel": "#ffffff", "ink": "#22303a", "accent": "#7b8fa1", "shape": "#f4d8ff"},
        {"bg1": "#fdfbfb", "bg2": "#ebedee", "panel": "#ffffff", "ink": "#2c3035", "accent": "#7aa6c2", "shape": "#ffe7ef"},
        {"bg1": "#fcefee", "bg2": "#f6f9fc", "panel": "#ffffff", "ink": "#2a2d33", "accent": "#d788a3", "shape": "#fff3cf"},
    ],
    "minimal_text_safe": [
        {"bg1": "#f6f3ef", "bg2": "#ece7df", "panel": "#fffdf9", "ink": "#1d1a17", "accent": "#222222", "shape": "#ddd5c9"},
        {"bg1": "#f3f5f7", "bg2": "#e5e9ee", "panel": "#ffffff", "ink": "#17202a", "accent": "#5c6770", "shape": "#d8dee6"},
        {"bg1": "#fbf8f3", "bg2": "#f0ece6", "panel": "#fffefa", "ink": "#1f1d1a", "accent": "#9c7a5b", "shape": "#ebe1d4"},
    ],
}


def load_existing_photos(output_dir: Path) -> list[dict]:
    meta_path = workspace_path(output_dir, "photos_meta.json")
    if not meta_path.exists():
        return []
    try:
        payload = json.loads(meta_path.read_text(encoding="utf-8"))
        return payload if isinstance(payload, list) else []
    except Exception:
        return []


def save_photos_meta(output_dir: Path, items: list[dict]) -> None:
    meta_path = workspace_path(output_dir, "photos_meta.json")
    with open(meta_path, "w", encoding="utf-8") as f:
        json.dump(items, f, ensure_ascii=False, indent=2)


def export_review_csv(photos: list[dict], output_dir: Path) -> None:
    csv_path = workspace_path(output_dir, "photos_review.csv")
    with open(csv_path, "w", encoding="utf-8-sig") as f:
        f.write("编号,来源,搜索词,情绪分,场景分,爆款分,留白分,主体平衡分,综合分,适配产品,评分理由,本地路径,版权\n")
        for p in photos:
            def esc(s): return f'"{str(s).replace(chr(34), chr(34)*2)}"'
            f.write(
                f"{p.get('final_id','')},{p.get('source','')},{esc(p.get('query',''))},"
                f"{p.get('emotion_score',0)},{p.get('scene_score',0)},{p.get('viral_potential',0)},{p.get('text_safe_score',0)},{p.get('subject_balance_score',0)},{p.get('vision_total',0)},"
                f"{esc(p.get('product_match',''))},{esc(p.get('vision_reason',''))},"
                f"{esc(p.get('local_path',''))},{esc(p.get('license',''))}\n"
            )


def save_photo_fetch_report(output_dir: Path, report: dict) -> None:
    report_path = workspace_path(output_dir, PHOTO_FETCH_REPORT_FILE)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    with open(report_path, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)


def numeric_suffix(value: str) -> int:
    digits = "".join(ch for ch in str(value or "") if ch.isdigit())
    return int(digits) if digits else 0


def next_photo_index(existing: list[dict]) -> int:
    if not existing:
        return 1
    return max((numeric_suffix(item.get("final_id") or item.get("id", "")) for item in existing), default=0) + 1


def build_local_card_text(index: int) -> dict:
    badge = LOCAL_BADGES[(index - 1) % len(LOCAL_BADGES)]
    headline = LOCAL_HEADLINES[(index - 1) % len(LOCAL_HEADLINES)]
    footer = LOCAL_FOOTERS[(index - 1) % len(LOCAL_FOOTERS)]
    title = headline.rstrip("?").title()
    return {
        "badge": badge,
        "headline": headline,
        "footer": footer,
        "title": title,
    }


def generate_local_card_batch(count: int, start_index: int) -> list[dict]:
    return [build_local_card_text(start_index + offset) for offset in range(count)]


def normalize_card_text(raw: dict, index: int) -> dict:
    fallback = build_local_card_text(index)
    badge = str(raw.get("badge") or fallback["badge"]).strip().upper()[:24]
    headline = str(raw.get("headline") or fallback["headline"]).strip()
    footer = str(raw.get("footer") or fallback["footer"]).strip()[:64]
    title = str(raw.get("title") or headline.rstrip("?").title()).strip()[:120]
    return {
        "badge": badge,
        "headline": headline,
        "footer": footer,
        "title": title,
    }


def generate_openai_card_batch(batch_count: int, start_index: int, viral_rules: dict | None) -> list[dict]:
    if client is None:
        return generate_local_card_batch(batch_count, start_index)

    hooks = (viral_rules or {}).get("top_emotional_hooks", [])[:6]
    scenes = [item.get("scene", "") for item in (viral_rules or {}).get("scene_categories", [])[:6]]
    prompt = f"""Create {batch_count} text-only social note card concepts for US audiences.

Requirements:
- Language: English
- Format: each card should feel like a highly commentable single-image social note
- No product mention, no medical claims, no fear tactics
- Headline must be a short question or statement that invites comments
- Keep headline under 14 words and easy to read on a mobile image
- Badge should be 1-2 short words
- Footer should be a short comment CTA
- Draw inspiration from these emotional hooks: {hooks}
- Draw inspiration from these everyday scene moods: {scenes}

Return JSON only:
{{
  "cards": [
    {{
      "badge": "REAL TALK",
      "headline": "what tiny thing instantly changes your whole mood?",
      "footer": "drop one honest answer below",
      "title": "internal title"
    }}
  ]
}}"""
    try:
        response = client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[{"role": "user", "content": prompt}],
            temperature=0.95,
            max_tokens=2200,
            response_format={"type": "json_object"},
        )
        payload = json.loads(response.choices[0].message.content)
        cards = payload.get("cards", [])
        return [
            normalize_card_text(cards[offset] if offset < len(cards) else {}, start_index + offset)
            for offset in range(batch_count)
        ]
    except Exception as exc:
        print(f"  [WARN] 互动话题卡批次生成失败，已切换本地模板：{exc}")
        return generate_local_card_batch(batch_count, start_index)


def generate_card_texts(count: int, start_index: int, viral_rules: dict | None) -> list[dict]:
    items: list[dict] = []
    for offset in range(0, count, CARD_BATCH_SIZE):
        batch_count = min(CARD_BATCH_SIZE, count - offset)
        batch_start = start_index + offset
        items.extend(generate_openai_card_batch(batch_count, batch_start, viral_rules))
    return items


def wrap_text_lines(text: str, max_chars: int) -> list[str]:
    words = text.split()
    if not words:
        return [""]
    lines: list[str] = []
    current: list[str] = []
    current_len = 0
    for word in words:
        add_len = len(word) if not current else len(word) + 1
        if current and current_len + add_len > max_chars:
            lines.append(" ".join(current))
            current = [word]
            current_len = len(word)
        else:
            current.append(word)
            current_len += add_len
    if current:
        lines.append(" ".join(current))
    return lines[:4]


def render_card_svg(card: dict, index: int, visual_preference: str) -> str:
    preference = normalize_visual_preference(visual_preference)
    theme = THEMES[preference][(index - 1) % len(THEMES[preference])]
    headline_lines = wrap_text_lines(card["headline"], 17 if preference == "minimal_text_safe" else 19)
    line_count = max(1, len(headline_lines))
    font_size = 104 - (line_count - 1) * 12
    font_size = max(70, min(108, font_size))
    line_height = font_size + 18
    headline_y = 410
    panel_x = 92
    panel_y = 118
    panel_w = CANVAS_W - 184
    panel_h = CANVAS_H - 236
    text_block = "".join(
        f'<tspan x="{panel_x + 74}" dy="{line_height if i else 0}">{escape(line)}</tspan>'
        for i, line in enumerate(headline_lines)
    )
    footer_y = headline_y + (line_count - 1) * line_height + 230
    accent_w = 210 + ((index * 37) % 180)
    circle_r = 120 + ((index * 13) % 60)
    shadow_opacity = "0.18" if preference != "minimal_text_safe" else "0.09"
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{CANVAS_W}" height="{CANVAS_H}" viewBox="0 0 {CANVAS_W} {CANVAS_H}">
  <defs>
    <linearGradient id="bg" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="{theme['bg1']}"/>
      <stop offset="100%" stop-color="{theme['bg2']}"/>
    </linearGradient>
    <filter id="shadow" x="-20%" y="-20%" width="140%" height="140%">
      <feDropShadow dx="0" dy="22" stdDeviation="28" flood-color="#000000" flood-opacity="{shadow_opacity}"/>
    </filter>
  </defs>
  <rect width="{CANVAS_W}" height="{CANVAS_H}" rx="44" fill="url(#bg)"/>
  <circle cx="150" cy="190" r="{circle_r}" fill="{theme['shape']}" opacity="0.82"/>
  <circle cx="920" cy="1230" r="{circle_r - 34}" fill="{theme['shape']}" opacity="0.66"/>
  <rect x="{panel_x}" y="{panel_y}" width="{panel_w}" height="{panel_h}" rx="42" fill="{theme['panel']}" filter="url(#shadow)"/>
  <rect x="{panel_x + 74}" y="250" width="{accent_w}" height="56" rx="28" fill="{theme['accent']}" opacity="0.96"/>
  <text x="{panel_x + 112}" y="287" font-family="Arial, Helvetica, sans-serif" font-size="28" font-weight="700" fill="#ffffff" letter-spacing="1.8">{escape(card['badge'])}</text>
  <text x="{panel_x + 74}" y="{headline_y}" font-family="Arial, Helvetica, sans-serif" font-size="{font_size}" font-weight="700" fill="{theme['ink']}" letter-spacing="-1.6">
    {text_block}
  </text>
  <rect x="{panel_x + 74}" y="{footer_y - 34}" width="{panel_w - 148}" height="2" fill="{theme['accent']}" opacity="0.24"/>
  <text x="{panel_x + 74}" y="{footer_y + 34}" font-family="Arial, Helvetica, sans-serif" font-size="34" font-weight="600" fill="{theme['ink']}" opacity="0.82">{escape(card['footer'])}</text>
  <text x="{panel_x + 74}" y="1260" font-family="Arial, Helvetica, sans-serif" font-size="24" font-weight="700" fill="{theme['accent']}" opacity="0.9">SAVE THIS IF IT HIT TOO CLOSE</text>
</svg>"""


def card_color_energy(visual_preference: str) -> int:
    return {
        "bright_saturated": 96,
        "balanced": 84,
        "soft_airy": 76,
        "minimal_text_safe": 68,
    }.get(normalize_visual_preference(visual_preference), 84)


def build_card_record(card: dict, index: int, svg_path: Path, visual_preference: str) -> dict:
    preference = normalize_visual_preference(visual_preference)
    final_id = f"IMG-{index:04d}"
    source_id = f"text_card_{index:04d}"
    return {
        "id": source_id,
        "final_id": final_id,
        "source": "template_card",
        "query": "interactive social note template card",
        "alt": card["headline"],
        "photographer": "",
        "license": "Generated locally by X9 template card renderer",
        "local_path": str(svg_path),
        "title": card["title"],
        "embedded_badge": card["badge"],
        "embedded_text": card["headline"],
        "embedded_footer": card["footer"],
        "visual_preference": preference,
        "emotion_score": 92,
        "scene_score": 88,
        "viral_potential": 94,
        "text_safe_score": 100,
        "subject_balance_score": 100,
        "color_energy_score": card_color_energy(preference),
        "vision_total": 95 if preference == "bright_saturated" else 92,
        "vision_reason": f"Note-style interactive template card generated locally with {visual_preference_label(preference)} preference and comment-driving text.",
        "product_match": "general_conversation_card",
    }


def run_text_card_generation(
    output_dir: Path,
    target: int,
    viral_rules: dict | None = None,
    visual_preference: str = DEFAULT_VISUAL_PREFERENCE,
) -> list[dict]:
    output_dir.mkdir(parents=True, exist_ok=True)
    preference = normalize_visual_preference(visual_preference)
    existing_photos = load_existing_photos(output_dir)
    start_index = next_photo_index(existing_photos)
    batch_target = max(0, int(target))

    print("\n[Cards] [模块C-替代模式] 互动话题卡生成开始...")
    print(f"  [Mode] {photo_mode_label('text_cards')}")
    print(f"  [Pref] 当前图片偏好：{visual_preference_label(preference)}")
    print(f"  [Target] 本次新增 {batch_target} 张互动话题卡")

    if batch_target <= 0:
        print("  [OK] 本次新增目标为 0，本轮未执行互动话题卡生成")
        export_review_csv(existing_photos, output_dir)
        return existing_photos

    cards_dir = workspace_path(output_dir, "photos")
    cards_dir.mkdir(parents=True, exist_ok=True)
    card_texts = generate_card_texts(batch_target, start_index, viral_rules)
    new_items: list[dict] = []

    for offset, card in enumerate(card_texts):
        index = start_index + offset
        svg_name = f"IMG-{index:04d}_template_card.svg"
        svg_path = cards_dir / svg_name
        svg_markup = render_card_svg(card, index, preference)
        svg_path.write_text(svg_markup, encoding="utf-8")
        new_items.append(build_card_record(card, index, svg_path, preference))
        if (offset + 1) % 50 == 0:
            print(f"  [Build] 已生成 {offset + 1}/{batch_target} 张互动话题卡")

    final_items = existing_photos + new_items
    save_photos_meta(output_dir, final_items)
    export_review_csv(final_items, output_dir)

    report = {
        "date": output_dir.name,
        "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "photo_mode": "text_cards",
        "photo_mode_label": photo_mode_label("text_cards"),
        "visual_preference": preference,
        "visual_preference_label": visual_preference_label(preference),
        "target_this_run": batch_target,
        "desired_candidates": batch_target,
        "existing_before_run": len(existing_photos),
        "candidate_pool_total": batch_target,
        "history_skips": 0,
        "near_duplicate_skips": 0,
        "passed_quality_total": batch_target,
        "selected_total": batch_target,
        "final_library_total": len(final_items),
        "sources": [
            {
                "source": "template_card",
                "label": "Interactive Cards",
                "raw_candidates": batch_target,
                "kept_after_dedup": batch_target,
                "passed_quality": batch_target,
                "selected_this_run": batch_target,
                "downloaded_this_run": batch_target,
            }
        ],
    }
    save_photo_fetch_report(output_dir, report)

    print(f"  [OK] 已生成 {batch_target} 张互动话题卡")
    print(f"  [Info] 当前累计图片：{len(final_items)} 张")
    return final_items
