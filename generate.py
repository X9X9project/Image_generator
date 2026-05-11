"""
generate.py - Generate numbered TW copy items and save them by date.
"""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

from bootstrap_vendor import ensure_vendor_path

ensure_vendor_path()

from config import ensure_output_dir, env_value, get_date_str, load_local_env, workspace_path
from openai_compat import build_client

load_local_env()

MODEL_NAME = "gpt-4o-mini"
BATCH_SIZE = 25

PILLARS = [
    {
        "product_category": "feminine_care",
        "audience": "women dealing with period discomfort or daily hygiene stress",
        "scenes": [
            "bathroom morning routine before work",
            "quiet bed rest moment with coffee",
            "late-night self-care after a long day",
            "gym bag or yoga reset moment",
        ],
        "hooks": [
            "Every woman knows this exact feeling",
            "The tiny moment nobody talks about",
            "If your body has ever betrayed your plans",
            "This kind of comfort changes your whole day",
        ],
    },
    {
        "product_category": "baby",
        "audience": "new moms, dads, and caregivers",
        "scenes": [
            "3am nursery moment with a sleeping baby",
            "tummy-time play mat at home",
            "messy but loving diaper-change routine",
            "first-time parent trying to stay calm",
        ],
        "hooks": [
            "Only parents will understand this in one second",
            "This is the face of surviving newborn life",
            "The sweetest part is also the hardest part",
            "Nobody warns you about this tiny daily battle",
        ],
    },
    {
        "product_category": "adult_care",
        "audience": "active seniors and family caregivers",
        "scenes": [
            "confident morning stretch near a bright window",
            "gentle family support during a daily routine",
            "grandparent enjoying time outside without worry",
            "quiet moment of relief after feeling anxious",
        ],
        "hooks": [
            "Dignity lives in moments like this",
            "Confidence can come back one day at a time",
            "A lot of families need this reminder",
            "Relief looks different when it feels real",
        ],
    },
    {
        "product_category": "pet",
        "audience": "dog owners and pet parents",
        "scenes": [
            "dog sleeping on the couch after chaos",
            "owner reacting to a relatable home mess",
            "soft cuddle moment on the floor",
            "puppy energy turning the house upside down",
        ],
        "hooks": [
            "Pet parents will laugh before they admit it",
            "This is cute until you have to clean it",
            "The chaos is why we love them",
            "Every dog owner has lived this exact scene",
        ],
    },
]

HASHTAG_SETS = {
    "feminine_care": ["#ForYou", "#GirlTalk", "#Relatable", "#SelfCare", "#WomensHealth"],
    "baby": ["#ForYou", "#MomLife", "#Newborn", "#Parenting", "#Relatable"],
    "adult_care": ["#ForYou", "#Caregiver", "#Wellness", "#FamilyCare", "#DailyLife"],
    "pet": ["#ForYou", "#DogMom", "#PetParent", "#Relatable", "#DogLife"],
}

LOCAL_CTA = [
    "Comment the one word that describes this feeling.",
    "Be honest: how many times has this happened to you?",
    "Tell me I am not the only one.",
    "Which part is the most relatable to you?",
]

client = build_client(env_value("OPENAI_API_KEY"))


def tw_id(index: int) -> str:
    return f"TW-{index:03d}"


def numeric_suffix(value: str) -> int:
    try:
        return int(str(value).split("-")[-1])
    except Exception:
        return 0


def load_existing_items(output_dir: Path) -> list[dict]:
    json_path = workspace_path(output_dir, "copywriting", "copy_items.json")
    if not json_path.exists():
        return []
    try:
        payload = json.loads(json_path.read_text(encoding="utf-8"))
        return payload if isinstance(payload, list) else []
    except Exception:
        return []


def next_copy_start_index(output_dir: Path) -> int:
    existing = load_existing_items(output_dir)
    if not existing:
        return 1
    return max((numeric_suffix(item.get("id", "")) for item in existing), default=0) + 1


def build_local_item(index: int, date_str: str) -> dict:
    pillar = PILLARS[(index - 1) % len(PILLARS)]
    hook = pillar["hooks"][(index - 1) % len(pillar["hooks"])]
    scene = pillar["scenes"][(index // len(PILLARS)) % len(pillar["scenes"])]
    hashtags = " ".join(HASHTAG_SETS[pillar["product_category"]])
    cta = LOCAL_CTA[(index - 1) % len(LOCAL_CTA)]

    title = f"{hook} | {scene}"
    overlay_text = hook
    caption = (
        f"{hook}. "
        f"Picture a real {scene} with zero fake posing and a feeling people instantly recognize. "
        f"That mix of honesty, relief, and lived-in detail is what makes this kind of image stop the scroll. "
        f"{cta} {hashtags}"
    )

    return {
        "id": tw_id(index),
        "date": date_str,
        "product_category": pillar["product_category"],
        "audience": pillar["audience"],
        "scene_hint": scene,
        "title": title,
        "overlay_text": overlay_text,
        "caption": caption,
        "comment_prompt": cta,
        "hashtags": hashtags,
        "generation_mode": "local_template",
    }


def generate_local_batch(count: int, date_str: str, start_index: int = 1) -> list[dict]:
    return [build_local_item(start_index + offset, date_str) for offset in range(count)]


def normalize_item(raw: dict, index: int, date_str: str) -> dict:
    item = build_local_item(index, date_str)
    item.update(
        {
            "id": raw.get("id") or tw_id(index),
            "title": raw.get("title") or item["title"],
            "overlay_text": raw.get("overlay_text") or item["overlay_text"],
            "caption": raw.get("caption") or item["caption"],
            "comment_prompt": raw.get("comment_prompt") or item["comment_prompt"],
            "scene_hint": raw.get("scene_hint") or item["scene_hint"],
            "product_category": raw.get("product_category") or item["product_category"],
            "audience": raw.get("audience") or item["audience"],
            "hashtags": raw.get("hashtags") or item["hashtags"],
            "generation_mode": "openai",
        }
    )
    return item


def generate_openai_batch(batch_count: int, date_str: str, start_index: int) -> list[dict]:
    if client is None:
        return generate_local_batch(batch_count, date_str, start_index=start_index)

    prompt = f"""Create {batch_count} viral-style social image copy items for TikTok/Instagram static-image posts.

Requirements:
- Market: United States
- Language: English
- Each item should feel like a relatable, high-engagement, single-image social post
- The background image should support big readable text, with soft negative space and no dominant centered subject
- Avoid direct medical claims, fear mongering, fake urgency, and explicit product packaging mentions
- Use authentic everyday scenarios for feminine care, baby care, adult care, and pet life
- Include a strong emotional hook and a comment-driving CTA
- IDs must continue from {tw_id(start_index)} upward

Return JSON only with this schema:
{{
  "items": [
    {{
      "id": "TW-001",
      "product_category": "feminine_care|baby|adult_care|pet",
      "audience": "short audience description",
      "scene_hint": "what the image should depict",
      "title": "internal working title",
      "overlay_text": "short text shown on image",
      "caption": "1 caption paragraph with CTA and hashtags",
      "comment_prompt": "one question that invites comments",
      "hashtags": "#ForYou #Relatable ..."
    }}
  ]
}}"""

    response = client.chat.completions.create(
        model=MODEL_NAME,
        messages=[{"role": "user", "content": prompt}],
        temperature=0.9,
        max_tokens=4000,
        response_format={"type": "json_object"},
    )
    payload = json.loads(response.choices[0].message.content)
    raw_items = payload.get("items", [])

    items = []
    for offset in range(batch_count):
        raw = raw_items[offset] if offset < len(raw_items) else {}
        items.append(normalize_item(raw, start_index + offset, date_str))
    return items


def generate_batch(
    count: int,
    date_str: str | None = None,
    start_index: int = 1,
    local_only: bool = False,
) -> list[dict]:
    date_str = get_date_str(date_str)
    if local_only:
        return generate_local_batch(count, date_str, start_index=start_index)

    items: list[dict] = []
    for offset in range(0, count, BATCH_SIZE):
        batch_count = min(BATCH_SIZE, count - offset)
        batch_start = start_index + offset
        try:
            items.extend(generate_openai_batch(batch_count, date_str, batch_start))
        except Exception as exc:
            print(f"  [WARN] 文案批次 {tw_id(batch_start)} 生成失败，已切换本地模板：{exc}")
            items.extend(generate_local_batch(batch_count, date_str, start_index=batch_start))
    return items


def save_results(items: list[dict], output_dir: Path, append: bool = False) -> Path:
    copy_dir = workspace_path(output_dir, "copywriting")
    copy_dir.mkdir(parents=True, exist_ok=True)

    json_path = copy_dir / "copy_items.json"
    csv_path = copy_dir / "copy_items.csv"

    final_items = items
    if append:
        final_items = load_existing_items(output_dir) + items

    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(final_items, f, ensure_ascii=False, indent=2)

    with open(csv_path, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=[
                "id",
                "date",
                "product_category",
                "audience",
                "scene_hint",
                "title",
                "overlay_text",
                "caption",
                "comment_prompt",
                "hashtags",
                "generation_mode",
            ],
        )
        writer.writeheader()
        writer.writerows(final_items)

    for item in final_items:
        item_path = copy_dir / f"{item['id']}.md"
        item_path.write_text(
            "\n".join(
                [
                    f"# {item['id']}",
                    "",
                    f"- Date: {item['date']}",
                    f"- Product: {item['product_category']}",
                    f"- Audience: {item['audience']}",
                    f"- Scene Hint: {item['scene_hint']}",
                    f"- Generation Mode: {item['generation_mode']}",
                    "",
                    "## Overlay Text",
                    item["overlay_text"],
                    "",
                    "## Caption",
                    item["caption"],
                    "",
                    "## Comment Prompt",
                    item["comment_prompt"],
                    "",
                    "## Hashtags",
                    item["hashtags"],
                    "",
                ]
            ),
            encoding="utf-8",
        )

    return copy_dir


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--count", type=int, default=400)
    parser.add_argument("--date", default=None)
    parser.add_argument("--start-index", type=int, default=1)
    parser.add_argument("--output", default=None)
    parser.add_argument("--local-only", action="store_true")
    parser.add_argument("--append", action="store_true")
    args = parser.parse_args()

    date_str = get_date_str(args.date)
    output_dir = Path(args.output) if args.output else ensure_output_dir(date_str)
    output_dir.mkdir(parents=True, exist_ok=True)
    start_index = args.start_index if args.start_index > 0 else next_copy_start_index(output_dir)

    print(f"\n[Copy] 生成 {args.count} 条 TW 图文文案...")
    items = generate_batch(
        count=args.count,
        date_str=date_str,
        start_index=start_index,
        local_only=args.local_only,
    )
    copy_dir = save_results(items, output_dir, append=args.append)
    print(f"  [OK] 已保存 {len(items)} 条至：{copy_dir}")


if __name__ == "__main__":
    main()
