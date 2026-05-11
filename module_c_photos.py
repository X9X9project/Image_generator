"""
module_c_photos.py — 合规图片获取 + 视觉智能筛选模块
数据源：Pexels API + Unsplash API + Pixabay API + 人工导入源
筛选：GPT Vision 评分（情绪真实感 + 场景相关度）
目标：从候选池中筛出 350 张爆款潜力图
"""

import os, json, time, base64
from io import BytesIO
from pathlib import Path

from bootstrap_vendor import ensure_vendor_path

ensure_vendor_path()

import requests
try:
    from PIL import Image
    PIL_AVAILABLE = True
except Exception:
    Image = None
    PIL_AVAILABLE = False

from config import env_value, load_local_env, workspace_path
from openai_compat import build_client
from photo_modes import photo_mode_label
from visual_preferences import DEFAULT_VISUAL_PREFERENCE, normalize_visual_preference, visual_preference_label, visual_preference_profile

load_local_env()
client = build_client(env_value("OPENAI_API_KEY"))

PEXELS_KEY   = env_value("PEXELS_API_KEY")       # https://www.pexels.com/api/
UNSPLASH_KEY = env_value("UNSPLASH_ACCESS_KEY")  # https://unsplash.com/developers
PIXABAY_KEY  = env_value("PIXABAY_API_KEY")      # https://pixabay.com/api/docs/
WARNED_PEXELS_MISSING = False
WARNED_UNSPLASH_MISSING = False
WARNED_PIXABAY_MISSING = False

TARGET_COUNT      = 420   # 最终目标张数
FETCH_MULTIPLIER  = 4     # 抓取倍率（抓1680张 → 筛出420张）
MIN_VISION_SCORE  = 65    # 视觉评分阈值（0-100），低于此分丢弃
MIN_TEXT_SAFE_SCORE = 72  # 留白/可放字阈值
MIN_SUBJECT_BALANCE_SCORE = 68  # 主体不要压住文案
VISION_BATCH      = 5     # 每次发送给Claude Vision的图片数
FETCH_STATE_FILE  = "photos_fetch_state.json"
PHOTOS_META_FILE  = "photos_meta.json"
GLOBAL_HISTORY_FILE = "photo_global_history.json"
PHOTO_FETCH_REPORT_FILE = "photos/fetch_report.json"
MAX_PAGES_PER_QUERY_PER_RUN = 3
HASH_SIZE = 8
HASH_DISTANCE_THRESHOLD = 6
WARNED_PIL_MISSING = False
MANUAL_SOURCE_DIRS = ("stocksnap", "kaboompics", "nappy", "other")

# ============================================================
# 基础爆款背景关键词（不限制产品类目，优先适合放字的竖屏观感）
# ============================================================
BASE_VISUAL_QUERIES = [
    "living room wall background copy space vertical",
    "bedroom background for text vertical",
    "couch corner home interior copy space",
    "bathroom doorway background vertical",
    "hallway home interior vertical background",
    "home interior text overlay background vertical",
    "bedding background negative space vertical",
    "kitchen morning light background vertical",
    "stair hallway home interior background copy space",
    "laundry room home interior vertical background",
    "backyard patio background vertical",
    "balcony window light background copy space",
    "desk corner home interior background vertical",
    "nursery room interior background vertical",
    "apartment interior background for quote post",
    "home interior negative space vertical",
    "wall decor home background copy space vertical",
]

# ============================================================
# Pexels API
# ============================================================
def fetch_pexels(query: str, per_page: int = 40, page: int = 1) -> list[dict]:
    global WARNED_PEXELS_MISSING
    if not PEXELS_KEY:
        if not WARNED_PEXELS_MISSING:
            print("  [WARN] PEXELS_API_KEY 未设置，Pexels 数据源将被跳过")
            WARNED_PEXELS_MISSING = True
        return []
    url = "https://api.pexels.com/v1/search"
    headers = {"Authorization": PEXELS_KEY}
    params = {"query": query, "per_page": per_page, "page": page,
              "orientation": "portrait", "size": "medium"}
    try:
        r = requests.get(url, headers=headers, params=params, timeout=10)
        photos = r.json().get("photos", [])
        return [{
            "id": f"pexels_{p['id']}",
            "source": "pexels",
            "query": query,
            "url_thumb": p["src"]["medium"],
            "url_full": p["src"]["large2x"],
            "photographer": p.get("photographer", ""),
            "alt": p.get("alt", ""),
            "license": "CC0/Pexels License - Commercial Use OK",
        } for p in photos]
    except Exception as e:
        print(f"  [WARN] Pexels '{query}': {e}")
        return []

# ============================================================
# Unsplash API
# ============================================================
def fetch_unsplash(query: str, per_page: int = 30, page: int = 1) -> list[dict]:
    global WARNED_UNSPLASH_MISSING
    if not UNSPLASH_KEY:
        if not WARNED_UNSPLASH_MISSING:
            print("  [WARN] UNSPLASH_ACCESS_KEY 未设置，Unsplash 数据源将被跳过")
            WARNED_UNSPLASH_MISSING = True
        return []
    url = "https://api.unsplash.com/search/photos"
    params = {"query": query, "per_page": per_page, "page": page,
              "orientation": "portrait", "content_filter": "high"}
    headers = {"Authorization": f"Client-ID {UNSPLASH_KEY}"}
    try:
        r = requests.get(url, headers=headers, params=params, timeout=10)
        results = r.json().get("results", [])
        return [{
            "id": f"unsplash_{p['id']}",
            "source": "unsplash",
            "query": query,
            "url_thumb": p["urls"]["small"],
            "url_full": p["urls"]["regular"],
            "photographer": p.get("user", {}).get("name", ""),
            "alt": p.get("alt_description", "") or p.get("description", ""),
            "license": "Unsplash License - Commercial Use OK",
        } for p in results]
    except Exception as e:
        print(f"  [WARN] Unsplash '{query}': {e}")
        return []

# ============================================================
# Pixabay API
# ============================================================
def fetch_pixabay(query: str, per_page: int = 40, page: int = 1) -> list[dict]:
    global WARNED_PIXABAY_MISSING
    if not PIXABAY_KEY:
        if not WARNED_PIXABAY_MISSING:
            print("  [WARN] PIXABAY_API_KEY 未设置，Pixabay 数据源将被跳过")
            WARNED_PIXABAY_MISSING = True
        return []

    url = "https://pixabay.com/api/"
    params = {
        "key": PIXABAY_KEY,
        "q": query,
        "image_type": "photo",
        "orientation": "vertical",
        "safesearch": "true",
        "order": "popular",
        "lang": "en",
        "per_page": per_page,
        "page": page,
    }
    try:
        r = requests.get(url, params=params, timeout=10)
        hits = r.json().get("hits", [])
        return [
            {
                "id": f"pixabay_{p['id']}",
                "source": "pixabay",
                "query": query,
                "url_thumb": p.get("webformatURL", ""),
                "url_full": p.get("largeImageURL") or p.get("webformatURL", ""),
                "photographer": p.get("user", ""),
                "alt": p.get("tags", ""),
                "license": "Pixabay Content License - Commercial Use OK",
                "source_popularity": int(p.get("downloads", 0) or 0) + int(p.get("likes", 0) or 0) * 10,
            }
            for p in hits
            if p.get("webformatURL")
        ]
    except Exception as e:
        print(f"  [WARN] Pixabay '{query}': {e}")
        return []

# ============================================================
# GPT Vision 批量评分（情绪真实感 + 场景相关度）
# ============================================================
VISION_PROMPT = """You are a viral content strategist. Score these images for TikTok/Instagram static text-overlay posts targeting US audiences.

For EACH image, evaluate:
1. EMOTION_SCORE (0-100): How authentic, relatable, and mood-rich is this as a background for viral text-overlay content? High = believable lived-in atmosphere. Low = generic stock-photo energy.
2. SCENE_SCORE (0-100): How well does this scene work as a versatile viral background for text-overlay content? High = relatable everyday setting, clear atmosphere, easy context.
3. VIRAL_POTENTIAL (0-100): Would this image make someone stop scrolling on TikTok or Instagram? Consider: composition, lighting, relatability, storytelling.
4. TEXT_SAFE_SCORE (0-100): Is there clean negative space for large overlay text? High = open wall, bedding, sky, blurred room, off-center subject, easy-to-read text zone.
5. SUBJECT_BALANCE_SCORE (0-100): Is the subject small enough or subtle enough that the text will still be the hero? High = room/interior first, subject secondary or absent. Low = giant face, centered pet, close-up portrait, clutter competing with text.
6. COLOR_ENERGY_SCORE (0-100): Is the palette bright, colorful, fresh, or pleasantly saturated without becoming messy? High = visually vivid and scroll-stopping. Low = dull, gray, muddy, or lifeless.

Return JSON only using this schema:
{
  "results": [
    {
      "index": 0,
      "emotion_score": 85,
      "scene_score": 72,
      "viral_potential": 78,
      "text_safe_score": 88,
      "subject_balance_score": 84,
      "color_energy_score": 80,
      "total": 82,
      "reason": "one-line reason",
      "best_product_match": "which broad theme or audience fit is strongest"
    }
  ]
}"""

def download_image_b64(source: str) -> str | None:
    """下载图片或读取本地图片并转base64（用于 Vision 评分）"""
    try:
        if not source:
            return None
        if source.startswith("http://") or source.startswith("https://"):
            r = requests.get(source, timeout=10)
            payload = r.content
        else:
            payload = Path(source).read_bytes()
        return base64.b64encode(payload).decode()
    except:
        return None

BASE_POSITIVE_TOKENS = [
    "home",
    "interior",
    "room",
    "wall",
    "window",
    "doorway",
    "hallway",
    "corner",
    "bathroom",
    "bed",
    "bedroom",
    "living room",
    "kitchen",
    "couch",
    "bedding",
    "lamp",
    "patio",
    "balcony",
    "backyard",
    "cozy",
    "copy space",
    "negative space",
    "background",
    "vertical",
    "soft light",
    "soft natural light",
    "uncluttered",
    "text safe",
]

BASE_NEGATIVE_TOKENS = [
    "studio",
    "isolated",
    "product",
    "white background",
    "mockup",
    "advertising",
    "close up",
    "portrait",
    "headshot",
    "selfie",
    "centered",
    "face",
    "person",
    "people",
    "woman",
    "man",
    "girl",
    "boy",
    "dog portrait",
    "cat portrait",
    "pet portrait",
    "puppy",
    "kitten",
    "animal close up",
]


def clamp_score(value: int, low: int, high: int) -> int:
    return max(low, min(high, value))


def normalize_source_key(source: str | None) -> str:
    key = str(source or "").strip().lower()
    return key or "unknown"


def source_label(source_key: str) -> str:
    source_key = normalize_source_key(source_key)
    labels = {
        "pexels": "Pexels",
        "unsplash": "Unsplash",
        "pixabay": "Pixabay",
        "manual_stocksnap": "StockSnap",
        "manual_kaboompics": "Kaboompics",
        "manual_nappy": "Nappy",
        "manual_other": "Manual Other",
        "unknown": "Unknown",
    }
    return labels.get(source_key, source_key.replace("_", " ").title())


def ensure_source_stats(stats: dict[str, dict], source_key: str) -> dict:
    source_key = normalize_source_key(source_key)
    if source_key not in stats:
        stats[source_key] = {
            "source": source_key,
            "label": source_label(source_key),
            "raw_candidates": 0,
            "kept_after_dedup": 0,
            "passed_quality": 0,
            "selected_this_run": 0,
            "downloaded_this_run": 0,
        }
    return stats[source_key]


def bump_source_stat(stats: dict[str, dict], source_key: str, field: str, amount: int = 1) -> None:
    row = ensure_source_stats(stats, source_key)
    row[field] = int(row.get(field, 0)) + int(amount)


def source_stats_rows(stats: dict[str, dict]) -> list[dict]:
    rows = list(stats.values())
    rows.sort(
        key=lambda item: (
            -(item.get("downloaded_this_run", 0)),
            -(item.get("selected_this_run", 0)),
            -(item.get("kept_after_dedup", 0)),
            item.get("label", ""),
        )
    )
    return rows


def save_photo_fetch_report(output_dir: Path, report: dict) -> None:
    report_path = workspace_path(output_dir, PHOTO_FETCH_REPORT_FILE)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    with open(report_path, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)


def build_query_variants(queries: list[str], visual_preference: str) -> list[str]:
    profile = visual_preference_profile(visual_preference)
    prefix = {
        "bright_saturated": "bright colorful",
        "balanced": "natural warm",
        "soft_airy": "soft airy",
        "minimal_text_safe": "minimal uncluttered",
    }.get(visual_preference, "")

    variants = list(queries)
    if prefix:
        variants.extend(f"{prefix} {query}" for query in queries[: min(12, len(queries))])
    variants.extend(profile.get("extra_queries", []))
    return list(dict.fromkeys(" ".join(query.split()) for query in variants if query))


def build_effective_queries(viral_rules: dict | None, visual_preference: str) -> list[str]:
    queries = list(BASE_VISUAL_QUERIES)
    if viral_rules:
        queries.extend(viral_rules.get("top_search_queries", []))
    return build_query_variants(queries, visual_preference)


def build_vision_prompt(visual_preference: str) -> str:
    profile = visual_preference_profile(visual_preference)
    return f"{VISION_PROMPT}\n\nPreference note: {profile['vision_hint']}"


def heuristic_scores(photo: dict, visual_preference: str = DEFAULT_VISUAL_PREFERENCE) -> dict:
    preference = normalize_visual_preference(visual_preference)
    profile = visual_preference_profile(preference)
    text = " ".join(
        [
            photo.get("query", ""),
            photo.get("alt", ""),
            photo.get("photographer", ""),
        ]
    ).lower()
    positive_hits = sum(
        token in text
        for token in BASE_POSITIVE_TOKENS + profile.get("positive_tokens", [])
    )
    negative_hits = sum(
        token in text
        for token in BASE_NEGATIVE_TOKENS + profile.get("negative_tokens", [])
    )

    emotion = clamp_score(58 + positive_hits * 4 - negative_hits * 6, 45, 95)
    scene = clamp_score(55 + positive_hits * 5 - negative_hits * 5, 40, 95)
    source_bonus = 3 if photo.get("source") == "unsplash" else 2 if photo.get("source") == "pixabay" else 0
    viral = clamp_score(54 + positive_hits * 4 - negative_hits * 4 + source_bonus, 42, 95)
    text_safe = clamp_score(52 + positive_hits * 5 - negative_hits * 7, 38, 96)
    subject_balance = clamp_score(50 + positive_hits * 4 - negative_hits * 8, 35, 94)
    color_energy = clamp_score(48 + positive_hits * 5 - negative_hits * 6, 32, 96)

    if preference == "bright_saturated":
        color_energy = clamp_score(color_energy + 8, 32, 98)
        viral = clamp_score(viral + 4, 42, 96)
    elif preference == "balanced":
        emotion = clamp_score(emotion + 3, 45, 95)
        scene = clamp_score(scene + 2, 40, 95)
    elif preference == "soft_airy":
        emotion = clamp_score(emotion + 4, 45, 96)
        text_safe = clamp_score(text_safe + 2, 38, 97)
        color_energy = clamp_score(color_energy - 2, 32, 92)
    elif preference == "minimal_text_safe":
        text_safe = clamp_score(text_safe + 10, 38, 99)
        subject_balance = clamp_score(subject_balance + 8, 35, 98)
        color_energy = clamp_score(color_energy - 3, 28, 90)

    popularity_bonus = min(8, int(photo.get("source_popularity", 0) or 0) // 5000)
    total = round((emotion * 0.16) + (scene * 0.16) + (viral * 0.18) + (text_safe * 0.22) + (subject_balance * 0.14) + (color_energy * 0.14) + popularity_bonus)

    return {
        "emotion_score": emotion,
        "scene_score": scene,
        "viral_potential": viral,
        "text_safe_score": text_safe,
        "subject_balance_score": subject_balance,
        "color_energy_score": color_energy,
        "vision_total": total,
        "vision_reason": f"Local heuristic score used because vision API was unavailable. Prioritized {profile['label']} preference, text readability, and background usability.",
        "product_match": "general_viral_background",
    }

def warn_hash_unavailable_once() -> None:
    global WARNED_PIL_MISSING
    if not PIL_AVAILABLE and not WARNED_PIL_MISSING:
        print("  [WARN] Pillow 不可用，近似图去重将跳过，仅使用 ID/URL 去重")
        WARNED_PIL_MISSING = True

def hash_to_int(hash_value: str | None) -> int | None:
    if not hash_value:
        return None
    try:
        return int(hash_value, 16)
    except ValueError:
        return None

def hamming_distance(hash_a: int, hash_b: int) -> int:
    return (hash_a ^ hash_b).bit_count()

def compute_dhash_from_bytes(image_bytes: bytes) -> str | None:
    if not PIL_AVAILABLE:
        warn_hash_unavailable_once()
        return None
    try:
        with Image.open(BytesIO(image_bytes)) as img:
            gray = img.convert("L").resize((HASH_SIZE + 1, HASH_SIZE))
            pixels = list(gray.getdata())
    except Exception:
        return None

    bits = []
    width = HASH_SIZE + 1
    for row in range(HASH_SIZE):
        row_offset = row * width
        for col in range(HASH_SIZE):
            left = pixels[row_offset + col]
            right = pixels[row_offset + col + 1]
            bits.append(1 if left > right else 0)

    value = 0
    for bit in bits:
        value = (value << 1) | bit
    return f"{value:016x}"

def compute_hash_from_file(path: str) -> str | None:
    file_path = Path(path)
    if not file_path.exists():
        return None
    try:
        return compute_dhash_from_bytes(file_path.read_bytes())
    except Exception:
        return None

def compute_hash_from_url(url: str) -> str | None:
    if not url:
        return None
    try:
        response = requests.get(url, timeout=10)
        return compute_dhash_from_bytes(response.content)
    except Exception:
        return None

def compute_photo_hash(photo: dict, allow_remote: bool = False) -> str | None:
    if photo.get("image_hash"):
        return photo["image_hash"]

    image_hash = None
    local_path = photo.get("local_path", "")
    if local_path:
        image_hash = compute_hash_from_file(local_path)

    if image_hash is None and allow_remote:
        image_hash = compute_hash_from_url(photo.get("url_thumb", "")) or compute_hash_from_url(photo.get("url_full", ""))

    if image_hash:
        photo["image_hash"] = image_hash
    return image_hash

def is_near_duplicate_hash(candidate_hash: str | None, seen_hash_ints: list[int]) -> bool:
    candidate_int = hash_to_int(candidate_hash)
    if candidate_int is None:
        return False
    return any(hamming_distance(candidate_int, seen_hash) <= HASH_DISTANCE_THRESHOLD for seen_hash in seen_hash_ints)

def score_images_vision(photos: list[dict], visual_preference: str = DEFAULT_VISUAL_PREFERENCE) -> list[dict]:
    """用 GPT Vision 对一批图片评分，失败时回退到本地启发式。"""
    preference = normalize_visual_preference(visual_preference)
    if client is None:
        for photo in photos:
            photo.update(heuristic_scores(photo, preference))
        return photos

    # 构建多图片消息
    content = [{"type": "text", "text": build_vision_prompt(preference)}]
    
    valid_indices = []
    for i, photo in enumerate(photos):
        b64 = download_image_b64(photo.get("local_path") or photo.get("url_thumb") or photo.get("url_full", ""))
        if b64:
            content.append({
                "type": "image_url",
                "image_url": {"url": f"data:image/jpeg;base64,{b64}", "detail": "low"}
            })
            valid_indices.append(i)
    
    if not valid_indices:
        for photo in photos:
            photo.update(heuristic_scores(photo, preference))
        return photos
    
    try:
        resp = client.chat.completions.create(
            model="gpt-4o-mini",  # vision capable
            messages=[{"role": "user", "content": content}],
            max_tokens=800,
            response_format={"type": "json_object"}
        )
        raw = resp.choices[0].message.content
        # 解析JSON数组（包在对象里）
        parsed = json.loads(raw)
        scores = parsed if isinstance(parsed, list) else parsed.get("results", parsed.get("scores", []))
        
        for score_obj in scores:
            idx = score_obj.get("index", 0)
            if idx < len(valid_indices):
                photo_idx = valid_indices[idx]
                photos[photo_idx].update({
                    "emotion_score":   score_obj.get("emotion_score", 0),
                    "scene_score":     score_obj.get("scene_score", 0),
                    "viral_potential": score_obj.get("viral_potential", 0),
                    "text_safe_score": score_obj.get("text_safe_score", 0),
                    "subject_balance_score": score_obj.get("subject_balance_score", 0),
                    "color_energy_score": score_obj.get("color_energy_score", 0),
                    "vision_total":    score_obj.get("total", 0),
                    "vision_reason":   score_obj.get("reason", ""),
                    "product_match":   score_obj.get("best_product_match", ""),
                })
    except Exception as e:
        print(f"    [WARN] Vision评分失败: {e}")
        for photo in photos:
            photo.update(heuristic_scores(photo, preference))
    
    return photos

# ============================================================
# 增量抓取状态
# ============================================================
def normalize_url(url: str) -> str:
    return (url or "").strip().split("?", 1)[0].lower()

def photo_identity(photo: dict) -> str:
    if photo.get("id"):
        return f"id:{photo['id']}"
    if photo.get("url_full"):
        return f"url_full:{normalize_url(photo['url_full'])}"
    if photo.get("url_thumb"):
        return f"url_thumb:{normalize_url(photo['url_thumb'])}"
    return ""

def photo_dedup_keys(photo: dict) -> list[str]:
    keys = []
    identity = photo_identity(photo)
    if identity:
        keys.append(identity)

    url_full = normalize_url(photo.get("url_full", ""))
    url_thumb = normalize_url(photo.get("url_thumb", ""))
    if url_full:
        keys.append(f"url_full:{url_full}")
    if url_thumb:
        keys.append(f"url_thumb:{url_thumb}")
    return sorted(set(keys))

def load_existing_photos(output_dir: Path) -> list[dict]:
    meta_path = workspace_path(output_dir, PHOTOS_META_FILE)
    if not meta_path.exists():
        return []
    try:
        with open(meta_path, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, list) else []
    except Exception as e:
        print(f"  [WARN] 读取既有 photos_meta.json 失败，将按空目录处理: {e}")
        return []

def load_fetch_state(output_dir: Path) -> dict:
    state_path = workspace_path(output_dir, FETCH_STATE_FILE)
    default = {"pexels_pages": {}, "unsplash_pages": {}, "pixabay_pages": {}}
    if not state_path.exists():
        return default
    try:
        with open(state_path, encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            return default
        data.setdefault("pexels_pages", {})
        data.setdefault("unsplash_pages", {})
        data.setdefault("pixabay_pages", {})
        return data
    except Exception as e:
        print(f"  [WARN] 读取抓取状态失败，将重新从第一页开始: {e}")
        return default

def save_fetch_state(output_dir: Path, state: dict) -> None:
    state_path = workspace_path(output_dir, FETCH_STATE_FILE)
    with open(state_path, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)

def build_history_entry(photo: dict, used_date: str) -> dict | None:
    identity = photo_identity(photo)
    if not identity:
        return None

    image_hash = compute_photo_hash(photo, allow_remote=False)
    return {
        "identity": identity,
        "dedup_keys": photo_dedup_keys(photo),
        "id": photo.get("id", ""),
        "source": photo.get("source", ""),
        "url_full": photo.get("url_full", ""),
        "url_thumb": photo.get("url_thumb", ""),
        "local_path": photo.get("local_path", ""),
        "photographer": photo.get("photographer", ""),
        "alt": photo.get("alt", ""),
        "image_hash": image_hash or "",
        "first_used_date": used_date,
        "last_used_date": used_date,
        "dates": [used_date],
        "use_count": 1,
    }

def merge_history_entries(entries: list[dict], photos: list[dict], used_date: str) -> list[dict]:
    merged: dict[str, dict] = {}
    for entry in entries:
        identity = entry.get("identity", "")
        if identity:
            merged[identity] = entry

    for photo in photos:
        new_entry = build_history_entry(photo, used_date)
        if not new_entry:
            continue

        identity = new_entry["identity"]
        existing = merged.get(identity)
        if existing is None:
            merged[identity] = new_entry
            continue

        existing_keys = set(existing.get("dedup_keys", []))
        existing_keys.update(new_entry["dedup_keys"])
        existing["dedup_keys"] = sorted(existing_keys)
        existing["last_used_date"] = used_date
        existing["source"] = existing.get("source") or new_entry["source"]
        existing["id"] = existing.get("id") or new_entry["id"]
        existing["url_full"] = existing.get("url_full") or new_entry["url_full"]
        existing["url_thumb"] = existing.get("url_thumb") or new_entry["url_thumb"]
        existing["local_path"] = existing.get("local_path") or new_entry["local_path"]
        existing["photographer"] = existing.get("photographer") or new_entry["photographer"]
        existing["alt"] = existing.get("alt") or new_entry["alt"]
        existing["image_hash"] = existing.get("image_hash") or new_entry["image_hash"]

        dates = list(existing.get("dates", []))
        if used_date not in dates:
            dates.append(used_date)
        dates.sort()
        existing["dates"] = dates
        existing["use_count"] = len(dates)

    return sorted(merged.values(), key=lambda item: (item.get("last_used_date", ""), item.get("identity", "")))

def rebuild_global_history(output_root: Path) -> list[dict]:
    entries: list[dict] = []
    for child in sorted(output_root.iterdir()):
        if not child.is_dir():
            continue
        meta_path = workspace_path(child, PHOTOS_META_FILE)
        if not meta_path.exists():
            meta_path = child / PHOTOS_META_FILE
        if not meta_path.exists():
            continue
        try:
            with open(meta_path, encoding="utf-8") as f:
                photos = json.load(f)
            if isinstance(photos, list):
                entries = merge_history_entries(entries, photos, child.name)
        except Exception:
            continue
    return entries

def load_global_history(output_dir: Path) -> list[dict]:
    output_root = output_dir.parent
    history_path = output_root / GLOBAL_HISTORY_FILE
    if history_path.exists():
        try:
            with open(history_path, encoding="utf-8") as f:
                payload = json.load(f)
            if isinstance(payload, dict):
                entries = payload.get("entries", [])
            else:
                entries = payload
            return entries if isinstance(entries, list) else []
        except Exception as e:
            print(f"  [WARN] 读取全局去重历史失败，将尝试重建: {e}")

    entries = rebuild_global_history(output_root)
    save_global_history(output_dir, entries)
    return entries

def save_global_history(output_dir: Path, entries: list[dict]) -> None:
    output_root = output_dir.parent
    history_path = output_root / GLOBAL_HISTORY_FILE
    payload = {
        "version": 1,
        "updated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "entries": entries,
    }
    with open(history_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)

def enrich_history_hashes(entries: list[dict]) -> tuple[list[dict], bool]:
    changed = False
    for entry in entries:
        if entry.get("image_hash"):
            continue
        image_hash = compute_photo_hash(entry, allow_remote=False)
        if image_hash:
            entry["image_hash"] = image_hash
            changed = True
    return entries, changed

def build_history_key_set(entries: list[dict]) -> set[str]:
    keys: set[str] = set()
    for entry in entries:
        for key in entry.get("dedup_keys", []):
            if key:
                keys.add(key)
    return keys

def build_history_hash_ints(entries: list[dict]) -> list[int]:
    hash_ints: list[int] = []
    for entry in entries:
        hash_int = hash_to_int(entry.get("image_hash", ""))
        if hash_int is not None:
            hash_ints.append(hash_int)
    return hash_ints


def manual_sources_root(output_dir: Path) -> Path:
    return workspace_path(output_dir, "manual_sources")


def manual_license_label(source_name: str) -> str:
    mapping = {
        "stocksnap": "StockSnap imported manually - verify site license at download time",
        "kaboompics": "Kaboompics imported manually - verify site license at download time",
        "nappy": "Nappy imported manually - verify site license at download time",
        "other": "Manual imported source - verify license at download time",
    }
    return mapping.get(source_name, "Manual imported source - verify license at download time")


def load_manual_import_candidates(output_dir: Path) -> list[dict]:
    root = manual_sources_root(output_dir)
    candidates: list[dict] = []
    for source_name in MANUAL_SOURCE_DIRS:
        source_dir = root / source_name
        if not source_dir.exists():
            continue
        for path in sorted(source_dir.rglob("*")):
            if not path.is_file():
                continue
            if path.suffix.lower() not in {".jpg", ".jpeg", ".png", ".webp"}:
                continue
            candidates.append(
                {
                    "id": f"manual_{source_name}_{path.stem.lower()}",
                    "source": f"manual_{source_name}",
                    "query": f"manual import {source_name}",
                    "url_thumb": "",
                    "url_full": "",
                    "photographer": "",
                    "alt": path.stem.replace("_", " ").replace("-", " "),
                    "license": manual_license_label(source_name),
                    "local_path": str(path),
                }
            )
    return candidates

def export_review_csv(photos: list[dict], output_dir: Path) -> None:
    csv_path = workspace_path(output_dir, "photos_review.csv")
    with open(csv_path, "w", encoding="utf-8-sig") as f:
        f.write("编号,来源,搜索词,情绪分,场景分,爆款分,留白分,主体平衡分,综合分,适配产品,评分理由,本地路径,版权\n")
        for p in photos:
            def esc(s): return f'"{str(s).replace(chr(34), chr(34)*2)}"'
            f.write(f"{p.get('final_id','')},{p.get('source','')},{esc(p.get('query',''))},"
                    f"{p.get('emotion_score',0)},{p.get('scene_score',0)},{p.get('viral_potential',0)},{p.get('text_safe_score',0)},{p.get('subject_balance_score',0)},{p.get('vision_total',0)},"
                    f"{esc(p.get('product_match',''))},{esc(p.get('vision_reason',''))},"
                    f"{esc(p.get('local_path',''))},{esc(p.get('license',''))}\n")

# ============================================================
# 图片下载（仅最终筛选通过的）
# ============================================================
def download_final_photos(photos: list[dict], output_dir: Path, start_num: int = 1):
    img_dir = workspace_path(output_dir, "photos")
    img_dir.mkdir(parents=True, exist_ok=True)
    
    print(f"\n  [Save] 下载 {len(photos)} 张图片...")
    success = 0
    for i, photo in enumerate(photos):
        num = start_num + i
        ext = "jpg"
        local_source = photo.get("local_path", "")
        if local_source and Path(local_source).suffix:
            ext = Path(local_source).suffix.lower().lstrip(".")
        elif photo.get("url_full"):
            raw_suffix = Path(str(photo["url_full"]).split("?", 1)[0]).suffix.lower().lstrip(".")
            if raw_suffix in {"jpg", "jpeg", "png", "webp"}:
                ext = raw_suffix
        filename = f"IMG-{num:04d}_{photo['source']}.{ext}"
        filepath = img_dir / filename
        
        try:
            if local_source and Path(local_source).exists() and str(photo.get("source", "")).startswith("manual_"):
                filepath.write_bytes(Path(local_source).read_bytes())
            else:
                r = requests.get(photo["url_full"], timeout=15)
                filepath.write_bytes(r.content)
            photo["local_path"] = str(filepath)
            photo["final_id"] = f"IMG-{num:04d}"
            success += 1
            if success % 50 == 0:
                print(f"    [OK] {success}/{len(photos)} 张已下载")
        except Exception as e:
            print(f"    [WARN] 下载失败 {photo['id']}: {e}")
        
        time.sleep(0.2)  # 限速，防止被封
    
    print(f"  [OK] 下载完成：{success} 张")
    return photos

# ============================================================
# 主流程
# ============================================================
def run_photo_fetch(
    output_dir: Path,
    viral_rules: dict = None,
    target: int = TARGET_COUNT,
    visual_preference: str = DEFAULT_VISUAL_PREFERENCE,
) -> list[dict]:
    output_dir.mkdir(parents=True, exist_ok=True)
    preference = normalize_visual_preference(visual_preference or (viral_rules or {}).get("visual_preference"))
    source_stats: dict[str, dict] = {}
    
    print(f"\n[Photos] [模块C] 合规图片获取 + 视觉筛选...")
    print(f"  目标：本次新增 {target} 张，抓取约 {target * FETCH_MULTIPLIER} 张候选")
    print(f"  [Pref] 当前图片偏好：{visual_preference_label(preference)}")

    used_date = output_dir.name
    existing_photos = load_existing_photos(output_dir)
    global_history = load_global_history(output_dir)
    global_history, history_hashes_changed = enrich_history_hashes(global_history)
    if history_hashes_changed:
        save_global_history(output_dir, global_history)
    global_history_keys = build_history_key_set(global_history)
    seen_hash_ints = build_history_hash_ints(global_history)
    batch_target = max(0, target)
    fetch_state = load_fetch_state(output_dir)

    if existing_photos:
        print(f"  [Info] 已有入库图片：{len(existing_photos)} 张")
    if global_history:
        print(f"  [Info] 全局历史去重库：{len(global_history)} 张已用图片")
    if PIL_AVAILABLE:
        print(f"  [Info] 近似图去重已启用（哈希阈值 <= {HASH_DISTANCE_THRESHOLD}）")
    if batch_target == 0:
        print("  [OK] 本次新增目标为 0，本轮未执行抓图")
        export_review_csv(existing_photos, output_dir)
        return existing_photos
    print(f"  [Info] 本次计划新增：{batch_target} 张")
    
    gpt_queries = viral_rules.get("top_search_queries", []) if viral_rules else []
    if gpt_queries:
        print(f"  [Info] GPT爆款词追加：{len(gpt_queries)} 个")
    all_queries = build_effective_queries(viral_rules, preference)
    print(f"  [Info] 总搜索词：{len(all_queries)} 个")
    
    # 抓取候选图
    manual_candidates = load_manual_import_candidates(output_dir)
    all_photos = []
    seen_keys = set(global_history_keys)
    desired_candidates = max(batch_target * FETCH_MULTIPLIER, batch_target)
    history_skips = 0
    near_duplicate_skips = 0

    if manual_candidates:
        print(f"  [Info] 检测到人工导入图库：{len(manual_candidates)} 张候选")
    for photo in manual_candidates:
        bump_source_stat(source_stats, photo.get("source", "unknown"), "raw_candidates", 1)
        candidate_keys = photo_dedup_keys(photo)
        if candidate_keys and any(key in seen_keys for key in candidate_keys):
            history_skips += 1
            continue
        candidate_hash = compute_photo_hash(photo, allow_remote=False)
        if is_near_duplicate_hash(candidate_hash, seen_hash_ints):
            near_duplicate_skips += 1
            continue
        seen_keys.update(candidate_keys)
        candidate_hash_int = hash_to_int(candidate_hash)
        if candidate_hash_int is not None:
            seen_hash_ints.append(candidate_hash_int)
        all_photos.append(photo)
        bump_source_stat(source_stats, photo.get("source", "unknown"), "kept_after_dedup", 1)
    
    for i, query in enumerate(all_queries):
        for _ in range(MAX_PAGES_PER_QUERY_PER_RUN):
            pexels_page = int(fetch_state["pexels_pages"].get(query, 1))
            unsplash_page = int(fetch_state["unsplash_pages"].get(query, 1))
            pixabay_page = int(fetch_state["pixabay_pages"].get(query, 1))

            pexels_imgs = fetch_pexels(query, per_page=30, page=pexels_page)
            unsplash_imgs = fetch_unsplash(query, per_page=20, page=unsplash_page)
            pixabay_imgs = fetch_pixabay(query, per_page=30, page=pixabay_page)

            fetch_state["pexels_pages"][query] = pexels_page + 1
            fetch_state["unsplash_pages"][query] = unsplash_page + 1
            fetch_state["pixabay_pages"][query] = pixabay_page + 1

            bump_source_stat(source_stats, "pexels", "raw_candidates", len(pexels_imgs))
            bump_source_stat(source_stats, "unsplash", "raw_candidates", len(unsplash_imgs))
            bump_source_stat(source_stats, "pixabay", "raw_candidates", len(pixabay_imgs))

            batch_results = pexels_imgs + unsplash_imgs + pixabay_imgs
            batch_new = 0
            if not batch_results:
                break

            for photo in batch_results:
                source_key = photo.get("source", "unknown")
                candidate_keys = photo_dedup_keys(photo)
                if candidate_keys and any(key in seen_keys for key in candidate_keys):
                    history_skips += 1
                    continue

                candidate_hash = compute_photo_hash(photo, allow_remote=True)
                if is_near_duplicate_hash(candidate_hash, seen_hash_ints):
                    near_duplicate_skips += 1
                    continue

                seen_keys.update(candidate_keys)
                candidate_hash_int = hash_to_int(candidate_hash)
                if candidate_hash_int is not None:
                    seen_hash_ints.append(candidate_hash_int)
                all_photos.append(photo)
                bump_source_stat(source_stats, source_key, "kept_after_dedup", 1)
                batch_new += 1

            if len(all_photos) >= desired_candidates:
                print(f"  [Info] 候选池已达到补量目标，提前结束抓取")
                break

            # 同一关键词拿到新图后就切换到下一个关键词，优先保证多样性。
            if batch_new > 0:
                break

        if len(all_photos) >= desired_candidates:
            break

        if (i + 1) % 10 == 0:
            print(f"  [Fetch] 已抓取 {len(all_photos)} 张候选（{i+1}/{len(all_queries)} 词，历史重复跳过 {history_skips} 张，近似重复跳过 {near_duplicate_skips} 张）")
        
        time.sleep(0.3)

    save_fetch_state(output_dir, fetch_state)
    
    print(f"\n  [Pool] 候选池总量：{len(all_photos)} 张，开始视觉评分...")
    
    # Vision 批量评分
    for batch_start in range(0, len(all_photos), VISION_BATCH):
        batch = all_photos[batch_start:batch_start + VISION_BATCH]
        score_images_vision(batch, visual_preference=preference)
        
        if (batch_start // VISION_BATCH) % 20 == 0:
            scored = sum(1 for p in all_photos[:batch_start + VISION_BATCH] if "vision_total" in p)
            print(f"  [AI] 已评分 {scored}/{len(all_photos)} 张...")
        
        time.sleep(0.5)
    
    # 按综合分排序，仅补缺口，不覆盖既有图片
    scored_photos = [
        p
        for p in all_photos
        if p.get("vision_total", 0) >= MIN_VISION_SCORE
        and p.get("text_safe_score", 0) >= MIN_TEXT_SAFE_SCORE
        and p.get("subject_balance_score", 0) >= MIN_SUBJECT_BALANCE_SCORE
    ]
    for photo in scored_photos:
        bump_source_stat(source_stats, photo.get("source", "unknown"), "passed_quality", 1)
    scored_photos.sort(
        key=lambda x: (
            x.get("text_safe_score", 0),
            x.get("subject_balance_score", 0),
            x.get("color_energy_score", 0),
            x.get("vision_total", 0),
        ),
        reverse=True,
    )
    new_photos = scored_photos[:batch_target]
    for photo in new_photos:
        bump_source_stat(source_stats, photo.get("source", "unknown"), "selected_this_run", 1)
    
    print(
        f"\n  [OK] 评分通过：{len(scored_photos)} 张"
        f"（综合>={MIN_VISION_SCORE}，留白>={MIN_TEXT_SAFE_SCORE}，主体平衡>={MIN_SUBJECT_BALANCE_SCORE}）"
    )
    print(f"  [Pick] 本次新增：{len(new_photos)} 张（目标新增 {batch_target}）")
    
    if new_photos:
        new_photos = download_final_photos(new_photos, output_dir, start_num=len(existing_photos) + 1)
        for photo in new_photos:
            local_path = Path(photo.get("local_path", ""))
            if local_path.exists():
                bump_source_stat(source_stats, photo.get("source", "unknown"), "downloaded_this_run", 1)
    else:
        print("  [WARN] 本轮没有筛出新的合格图片，建议继续下一轮增量抓取")

    final_photos = existing_photos + new_photos
    updated_history = merge_history_entries(global_history, final_photos, used_date)

    meta_path = workspace_path(output_dir, PHOTOS_META_FILE)
    with open(meta_path, "w", encoding="utf-8") as f:
        json.dump(final_photos, f, ensure_ascii=False, indent=2)

    save_global_history(output_dir, updated_history)
    export_review_csv(final_photos, output_dir)

    report = {
        "date": used_date,
        "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "photo_mode": "stock_fetch",
        "photo_mode_label": photo_mode_label("stock_fetch"),
        "visual_preference": preference,
        "target_this_run": batch_target,
        "desired_candidates": desired_candidates,
        "existing_before_run": len(existing_photos),
        "candidate_pool_total": len(all_photos),
        "history_skips": history_skips,
        "near_duplicate_skips": near_duplicate_skips,
        "passed_quality_total": len(scored_photos),
        "selected_total": len(new_photos),
        "final_library_total": len(final_photos),
        "sources": source_stats_rows(source_stats),
    }
    save_photo_fetch_report(output_dir, report)
    
    print(f"\n  [OK] 审核表已导出：photos_review.csv")
    print(f"  [Info] 当前累计图片：{len(final_photos)} / {target}")
    print(f"  [Info] 历史重复共跳过：{history_skips} 张")
    print(f"  [Info] 近似重复共跳过：{near_duplicate_skips} 张")
    if report["sources"]:
        print("  [Source] 本次抓图来源统计：")
        for row in report["sources"]:
            print(
                "    "
                f"{row['label']}: 原始 {row['raw_candidates']} / 入池 {row['kept_after_dedup']} / "
                f"通过 {row['passed_quality']} / 新增 {row['downloaded_this_run']}"
            )
    return final_photos

if __name__ == "__main__":
    rules = {}
    rules_path = Path("./output/intel/viral_rules.json")
    if rules_path.exists():
        with open(rules_path) as f:
            rules = json.load(f)
    run_photo_fetch(Path("./output/photos"), viral_rules=rules)
