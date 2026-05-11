"""
module_ai_gen.py — AI原创图片生成模块
基于 viral_rules.json 的爆款视觉规律，用 DALL-E 3 生成 50 张原创图片
100% 版权安全，风格贴合爆款模板
"""

import json
import time
import urllib.request
from pathlib import Path

from bootstrap_vendor import ensure_vendor_path

ensure_vendor_path()

from config import env_value, load_local_env, workspace_path
from openai_compat import build_client
from visual_preferences import DEFAULT_VISUAL_PREFERENCE, normalize_visual_preference, visual_preference_label, visual_preference_profile

load_local_env()
client = build_client(env_value("OPENAI_API_KEY"))

AI_COUNT = 50  # 生成数量
PLACEHOLDER_LICENSE_PREFIX = "Placeholder only"
STYLE_VARIANTS = [
    "bright golden hour window light, fresh saturated color accents, generous negative space for text",
    "cozy handheld phone camera energy, lively warm tones, clean text-safe upper area",
    "clean vertical storytelling composition with colorful lived-in home details and an uncluttered background",
    "sunlit cinematic contrast, subject low in frame, readable open area for headline text",
    "bright natural morning atmosphere, vivid but realistic mood, minimal background distraction",
]


def ai_numeric_id(value: str) -> int:
    try:
        return int(str(value).split("-")[-1])
    except Exception:
        return 0


def sort_ai_records(records: list[dict]) -> list[dict]:
    return sorted(records, key=lambda item: ai_numeric_id(item.get("id", "")))


def save_ai_meta(output_dir: Path, records: list[dict]) -> None:
    meta_path = workspace_path(output_dir, "ai_images_meta.json")
    with open(meta_path, "w", encoding="utf-8") as f:
        json.dump(sort_ai_records(records), f, ensure_ascii=False, indent=2)

# ============================================================
# 内置爆款视觉方向（模块A分析的兜底方案）
# ============================================================
FALLBACK_DIRECTIONS = [
    # 女性护理
    "Authentic home background with a young American woman in her 20s-30s positioned near the edge of frame, holding a coffee mug, warm golden morning light, cozy room atmosphere, generous copy space for text, no products visible",
    "Real lifestyle background of a woman in athletic wear doing yoga at home, subject small in frame, soft morning light through windows, minimalist living room, open area for text overlay",
    "Candid bedroom background with a woman lying in bed reading, warm lighting, cozy and relaxed atmosphere, subject secondary to the scene, negative space for headline text",
    
    # 母婴
    "Soft nursery background with a parent beside a crib at 3am, authentic postpartum mood, subject off-center, gentle lamp light, room for large text overlay",
    "Toddler laughing while running on grass in backyard, golden hour light, wide vertical framing with open sky and lawn for text",
    "Mom and baby doing tummy time on a play mat, bright natural light home setting, wide composition with clear negative space",
    "Warm family bathroom background after bedtime routine, parent and baby low in frame, authentic candid moment, open upper space for text",
    
    # 宠物
    "Golden retriever puppy sleeping curled up on cozy couch with soft blanket, warm indoor light, wide vertical frame with copy space",
    "Dog owner sitting on floor with large senior dog, natural living room light, subject placed low in frame, emotional and authentic, background-friendly",
    "Puppy causing a relatable home mess, owner in the distance, real home setting, wide composition with space for bold text",
    
    # 成人护理
    "Active senior woman in her 60s doing morning stretches in bright kitchen, natural window light, wide vertical frame with text-safe space",
    "Daughter and elderly mother sharing a supportive morning routine, warm home lighting, wide gentle composition, emotional authenticity",
    
    # 爆款情绪钩子
    "Split composition lifestyle background with stress on one side and relief on the other, open center space for text, relatable emotion",
    "Warm home scene with a woman off-center and a relieved expression, background mood stronger than the face, no products",
    "Woman texting on phone, laughing on couch in pajamas, relatable late night home moment, side placement and negative space for overlay text",
]

# ============================================================
# 从 viral_rules 生成 DALL-E Prompt
# ============================================================
def build_dalle_prompt(
    direction: str,
    style_modifier: str = "",
    visual_preference: str = DEFAULT_VISUAL_PREFERENCE,
) -> str:
    preference = normalize_visual_preference(visual_preference)
    profile = visual_preference_profile(preference)
    base_style = (
        "hyperrealistic lifestyle photography, shot on iPhone, UGC authentic style, "
        "natural lighting, NOT a professional ad, NO product packaging visible, "
        "NO text overlays, NO watermarks, vertical 9:16 composition, "
        "cinematic color grading, genuine human emotion, generous negative space for headline text, "
        "subject placed to one side or lower in frame, avoid close-up faces, avoid centered hero subject"
    )
    base_style += f", {profile['style_modifier']}"
    if style_modifier:
        base_style += f", {style_modifier}"
    
    return f"{direction}. Style: {base_style}."


def make_policy_safe_direction(direction: str) -> str:
    lower = direction.lower()
    if "newborn" in lower or "postpartum" in lower or "crib" in lower:
        return (
            "Warm late-night nursery scene with a fully clothed parent sitting in an armchair beside a crib, "
            "while a swaddled sleeping baby rests safely in the crib, soft lamp light, cozy family-friendly "
            "documentary lifestyle photography, non-medical everyday home moment"
        )
    if "bathroom" in lower or "coffee mug" in lower:
        return (
            "Fully clothed adult woman sitting in a sunlit living room with a coffee mug, "
            "warm golden light, candid lifestyle photography, family-friendly everyday moment, no nudity, no bathroom, no medical context"
        )

    safe = direction
    replacements = {
        "sitting on a bathroom counter": "standing near a bathroom mirror",
        "holding sleeping newborn at 3am": "sitting beside a crib while a bundled sleeping baby rests safely nearby",
        "Proud dad giving baby a bath, both laughing, water splashing, authentic family candid moment, warm bathroom light": "Proud dad in a warm bathroom after bedtime routine, smiling beside a fully wrapped baby in a towel, authentic family candid moment",
        "Daughter helping elderly mother with morning routine, tender genuine family care moment, warm home lighting, emotional authenticity": "Daughter and elderly mother sharing a calm supportive morning moment in a bright kitchen, warm home lighting, emotional authenticity",
        "Close-up of woman's face showing pure relief and satisfaction, eyes closed, soft smile, warm light, emotional authentic portrait, no products": "Head-and-shoulders portrait of a fully clothed woman with a soft relieved smile, warm light, emotional authentic portrait, no products",
    }
    for old, new in replacements.items():
        safe = safe.replace(old, new)

    if "bathroom" in safe and "fully clothed" not in safe:
        safe += ", fully clothed"
    if "baby" in safe and "bundled" not in safe and "towel" not in safe:
        safe += ", baby fully clothed and family-friendly"
    if "elderly" in safe and "supportive" not in safe:
        safe += ", supportive non-medical family moment"

    safe += ", family-friendly, non-intimate, everyday lifestyle moment"
    return safe

def create_placeholder_image(direction: str, index: int, output_dir: Path) -> dict:
    filename = f"AI-{index:04d}.svg"
    filepath = output_dir / filename
    safe_text = (
        direction[:140]
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )
    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" width="1024" height="1792" viewBox="0 0 1024 1792">
<rect width="1024" height="1792" fill="#101820"/>
<rect x="72" y="72" width="880" height="1648" rx="36" fill="#162133" stroke="#32d296" stroke-width="4"/>
<text x="120" y="180" fill="#32d296" font-family="Arial" font-size="52">AI Prompt Queue</text>
<text x="120" y="260" fill="#d6dfeb" font-family="Arial" font-size="34">OpenAI key missing, prompt saved for later generation.</text>
<foreignObject x="120" y="340" width="780" height="1200">
  <div xmlns="http://www.w3.org/1999/xhtml" style="font-family: Arial; font-size: 30px; line-height: 1.5; color: #f6f7fb;">
    {safe_text}
  </div>
</foreignObject>
</svg>"""
    filepath.write_text(svg, encoding="utf-8")
    return {
        "id": f"AI-{index:04d}",
        "source": "prompt_queue",
        "direction": direction,
        "revised_prompt": direction,
        "local_path": str(filepath),
        "license": "Placeholder only - generate later with OpenAI image API",
        "cost_usd": 0.0,
    }


def is_placeholder_record(item: dict) -> bool:
    license_text = str(item.get("license", ""))
    local_path = str(item.get("local_path", "")).lower()
    return (
        item.get("source") == "prompt_queue"
        or license_text.startswith(PLACEHOLDER_LICENSE_PREFIX)
        or local_path.endswith(".svg")
    )


def ensure_direction_count(directions: list[str], count: int) -> list[str]:
    base = [direction.strip() for direction in directions if direction and direction.strip()]
    if not base:
        base = FALLBACK_DIRECTIONS[:]

    expanded: list[str] = []
    base_len = len(base)
    for index in range(count):
        direction = base[index % base_len]
        cycle = index // base_len
        if cycle > 0:
            modifier = STYLE_VARIANTS[(cycle - 1) % len(STYLE_VARIANTS)]
            direction = f"{direction}, {modifier}"
        expanded.append(direction)
    return expanded[:count]


def purge_placeholder_assets(output_dir: Path, ai_dir: Path) -> tuple[int, int]:
    removed_files = 0
    removed_records = 0
    meta_path = workspace_path(output_dir, "ai_images_meta.json")
    existing_records = []
    if meta_path.exists():
        try:
            existing_records = json.loads(meta_path.read_text(encoding="utf-8"))
        except Exception:
            existing_records = []

    kept_records = []
    for record in existing_records if isinstance(existing_records, list) else []:
        if is_placeholder_record(record):
            local_path = Path(record.get("local_path", ""))
            if local_path.exists():
                local_path.unlink()
                removed_files += 1
            removed_records += 1
        else:
            kept_records.append(record)

    for svg_file in ai_dir.glob("AI-*.svg"):
        svg_file.unlink()
        removed_files += 1

    save_ai_meta(output_dir, kept_records)

    return removed_files, removed_records


def recover_orphan_images(ai_dir: Path, directions: list[str], existing_ids: set[str]) -> list[dict]:
    recovered = []
    for file_path in sorted(ai_dir.glob("AI-*.png")):
        image_id = file_path.stem
        if image_id in existing_ids:
            continue
        index = ai_numeric_id(image_id)
        direction = directions[index - 1] if 0 < index <= len(directions) else ""
        recovered.append(
            {
                "id": image_id,
                "source": "dalle3_recovered",
                "direction": direction,
                "revised_prompt": direction,
                "local_path": str(file_path),
                "license": "OpenAI DALL-E Generated - Commercial Use OK per OpenAI ToS",
                "cost_usd": 0.04,
            }
        )
    return recovered


def load_existing_real_images(output_dir: Path, directions: list[str]) -> list[dict]:
    meta_path = workspace_path(output_dir, "ai_images_meta.json")
    data = []
    if meta_path.exists():
        try:
            data = json.loads(meta_path.read_text(encoding="utf-8"))
        except Exception:
            data = []

    ai_dir = workspace_path(output_dir, "ai_generated")
    records = []
    existing_ids: set[str] = set()
    for item in data if isinstance(data, list) else []:
        if is_placeholder_record(item):
            continue
        if Path(item.get("local_path", "")).exists():
            records.append(item)
            if item.get("id"):
                existing_ids.add(str(item["id"]))

    records.extend(recover_orphan_images(ai_dir, directions, existing_ids))
    return sort_ai_records(records)


def validate_openai_api_access() -> None:
    if client is None:
        raise RuntimeError("OpenAI image client unavailable. Check OPENAI_API_KEY, SDK install, and API billing before running AI generation.")
    try:
        client.models.list()
    except Exception as e:
        error_text = str(e)
        if "invalid_api_key" in error_text or "Incorrect API key" in error_text:
            raise RuntimeError("OpenAI API key is invalid for image generation.") from e
        raise

def generate_directions_from_rules(
    rules: dict,
    count: int,
    visual_preference: str = DEFAULT_VISUAL_PREFERENCE,
) -> list[str]:
    """用GPT基于viral_rules生成更多方向"""
    preference = normalize_visual_preference(visual_preference or (rules.get("visual_preference") if rules else None))
    profile = visual_preference_profile(preference)
    if not rules:
        return ensure_direction_count(FALLBACK_DIRECTIONS, count)
    
    directions_needed = max(0, count - len(FALLBACK_DIRECTIONS))
    if directions_needed <= 0:
        return ensure_direction_count(FALLBACK_DIRECTIONS, count)
    
    ai_directions = rules.get("ai_image_directions", [])
    scene_categories = rules.get("scene_categories", [])
    emotional_hooks = rules.get("top_emotional_hooks", [])
    color_moods = rules.get("color_moods", [])
    
    prompt = f"""Based on these viral content insights for high-performing US static social posts:
Emotional hooks: {emotional_hooks}
Scene categories: {[s['scene'] for s in scene_categories[:5]]}
Color moods: {color_moods}
Target visual preference: {profile['gpt_hint']}

Generate {directions_needed} unique DALL-E 3 image directions. Each should describe:
- A specific relatable American lifestyle background or scene (NO product shots)
- Text-overlay-friendly vertical composition with clear negative space
- Specific lighting and setting details matched to the target preference
- Why it would stop scrolling on TikTok or Instagram without the subject overpowering the text

Output as JSON array of strings."""
    
    try:
        resp = client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[{"role": "user", "content": prompt}],
            max_tokens=1000,
            response_format={"type": "json_object"}
        )
        extra = json.loads(resp.choices[0].message.content)
        extra_list = extra if isinstance(extra, list) else extra.get("directions", extra.get("items", []))
        return ensure_direction_count(FALLBACK_DIRECTIONS + extra_list, count)
    except Exception:
        return ensure_direction_count(FALLBACK_DIRECTIONS, count)

# ============================================================
# DALL-E 3 生成
# ============================================================
def generate_single_image(
    direction: str,
    index: int,
    output_dir: Path,
    visual_preference: str = DEFAULT_VISUAL_PREFERENCE,
) -> dict | None:
    if client is None:
        raise RuntimeError("OpenAI image client unavailable, refusing to create placeholder SVG in ai_generated.")

    attempts = [
        ("dalle3", direction),
        ("dalle3_safe_retry", make_policy_safe_direction(direction)),
    ]

    for source_name, attempt_direction in attempts:
        prompt = build_dalle_prompt(attempt_direction, visual_preference=visual_preference)
        try:
            resp = client.images.generate(
                model="dall-e-3",
                prompt=prompt,
                size="1024x1792",   # 9:16 竖版，适配TK/IG
                quality="standard",  # hd 质量更高但$0.08/张
                n=1,
            )
            image_url = resp.data[0].url
            revised_prompt = resp.data[0].revised_prompt  # DALL-E 3 会修正prompt

            filename = f"AI-{index:04d}.png"
            filepath = output_dir / filename
            urllib.request.urlretrieve(image_url, filepath)

            return {
                "id": f"AI-{index:04d}",
                "source": source_name,
                "direction": attempt_direction,
                "revised_prompt": revised_prompt,
                "local_path": str(filepath),
                "license": "OpenAI DALL-E Generated - Commercial Use OK per OpenAI ToS",
                "cost_usd": 0.04,
                "visual_preference": normalize_visual_preference(visual_preference),
            }
        except Exception as e:
            error_text = str(e)
            if "invalid_api_key" in error_text or "Incorrect API key" in error_text:
                raise RuntimeError("OpenAI API key is invalid for image generation.") from e
            if "content_policy_violation" in error_text and source_name == "dalle3":
                print(f"    [WARN] AI-{index:04d} 触发内容过滤，正在使用安全改写重试")
                continue
            print(f"    [WARN] AI-{index:04d} 生成失败: {e}")
            return None

    return None

# ============================================================
# 主流程
# ============================================================
def run_ai_generation(
    output_dir: Path,
    viral_rules: dict = None,
    count: int = AI_COUNT,
    visual_preference: str = DEFAULT_VISUAL_PREFERENCE,
) -> list[dict]:
    ai_dir = workspace_path(output_dir, "ai_generated")
    ai_dir.mkdir(parents=True, exist_ok=True)
    preference = normalize_visual_preference(visual_preference or (viral_rules or {}).get("visual_preference"))

    if count <= 0:
        return load_existing_real_images(output_dir, [])

    validate_openai_api_access()

    removed_files, removed_records = purge_placeholder_assets(output_dir, ai_dir)
    existing_results = load_existing_real_images(output_dir, [])
    desired_total = len(existing_results) + count
    directions = generate_directions_from_rules(viral_rules or {}, desired_total, visual_preference=preference)
    existing_results = load_existing_real_images(output_dir, directions)
    if existing_results:
        save_ai_meta(output_dir, existing_results)
    
    print(f"\n[AI Images] 本次新增生成 {count} 张原创图片...")
    print(f"  [Cost] 预计费用：${count * 0.04:.2f} USD（DALL-E 3 standard）")
    print(f"  [Pref] 当前图片偏好：{visual_preference_label(preference)}")
    if removed_files or removed_records:
        print(f"  [Clean] 已清理占位文件 {removed_files} 个，占位记录 {removed_records} 条")
    if existing_results:
        print(f"  [Resume] 已恢复真实AI图片：{len(existing_results)} 张")
    
    # 生成方向列表
    print(f"  [Info] 图片方向：{len(directions)} 个")

    results = list(existing_results)
    existing_ids = {item.get("id", "") for item in results}
    for num, direction in enumerate(directions[:desired_total], start=1):
        image_id = f"AI-{num:04d}"
        if image_id in existing_ids:
            continue
        display_index = len(results) + 1
        print(f"  [Run] 生成新增 {display_index}/{desired_total}：{direction[:60]}...")
        
        result = generate_single_image(direction, num, ai_dir, visual_preference=preference)
        if result:
            results.append(result)
            existing_ids.add(result["id"])
            save_ai_meta(output_dir, results)
            print(f"    [OK] AI-{num:04d} 完成")
        
        # DALL-E 3 有速率限制，需要间隔
        time.sleep(12)  # ~5 images/min for standard tier
    
    # 保存元数据
    save_ai_meta(output_dir, results)
    
    total_cost = sum(r.get("cost_usd", 0.04) for r in results)
    if not results:
        raise RuntimeError("AI image generation produced 0 images. Check OpenAI API key, image API access, and billing status.")
    print(f"\n  [OK] AI生图完成：{len(results)} 张")
    print(f"  [Cost] 实际费用：${total_cost:.2f} USD")
    
    return results

if __name__ == "__main__":
    rules = {}
    rules_path = Path("./output/intel/viral_rules.json")
    if rules_path.exists():
        with open(rules_path) as f:
            rules = json.load(f)
    run_ai_generation(Path("./output"), viral_rules=rules)
