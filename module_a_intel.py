"""
module_a_intel.py — 爆款情报分析模块
默认抓取美国本土社媒公开元数据（Reddit / TikTok），GPT分析视觉规律
输出：viral_rules.json（驱动模块C的图片筛选）
"""

import os, json, time, datetime
from pathlib import Path

from bootstrap_vendor import ensure_vendor_path

ensure_vendor_path()

import requests

from config import env_value, load_local_env, workspace_path
from openai_compat import build_client
from visual_preferences import DEFAULT_VISUAL_PREFERENCE, normalize_visual_preference, visual_preference_label, visual_preference_profile

load_local_env()
client = build_client(env_value("OPENAI_API_KEY"))
MARKET_REGION = "us"

# ============================================================
# 目标话题标签 & Subreddit（只看美国本土高热内容，不限制产品类目）
# ============================================================
TIKTOK_HASHTAGS = [
    "photomode", "storytime", "relatable", "fyp", "viral",
    "dayinmylife", "cozyathome", "aesthetic", "cleantok",
    "selfcare", "asmr", "homeinspo", "interiordesign", "roomdecor", "cozycorner"
]

REDDIT_SUBS = [
    "pics", "aww", "MadeMeSmile", "funny", "mildlyinteresting",
    "interestingasfuck", "cozyplaces", "itookapicture", "OldSchoolCool", "TikTokTrends"
]

# ============================================================
# Reddit 公开 API（无需 Key）
# ============================================================
def fetch_reddit(sub: str, limit: int = 25) -> list[dict]:
    url = f"https://www.reddit.com/r/{sub}/top.json?t=week&limit={limit}"
    headers = {"User-Agent": "X9ContentResearch/1.0"}
    try:
        r = requests.get(url, headers=headers, timeout=10)
        posts = r.json()["data"]["children"]
        results = []
        for p in posts:
            d = p["data"]
            results.append({
                "platform": "reddit",
                "market": MARKET_REGION,
                "source": f"r/{sub}",
                "title": d.get("title", ""),
                "score": d.get("score", 0),
                "comments": d.get("num_comments", 0),
                "upvote_ratio": d.get("upvote_ratio", 0),
                "flair": d.get("link_flair_text", ""),
                "selftext": d.get("selftext", "")[:300],
            })
        return results
    except Exception as e:
        print(f"  [WARN] Reddit r/{sub} 抓取失败: {e}")
        return []

# ============================================================
# TikTok 公开 Hashtag（通过第三方公开数据，无需登录）
# ============================================================
def fetch_tiktok_hashtag(tag: str) -> list[dict]:
    """
    通过 TikTok 公开的 Discover 页面爬取话题热度数据
    注意：此为公开页面元数据，不下载视频/图片
    """
    url = f"https://www.tiktok.com/tag/{tag}"
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
        "Accept-Language": "en-US,en;q=0.9",
    }
    try:
        r = requests.get(url, headers=headers, timeout=10)
        # 解析页面内的 SIGI_STATE JSON 数据块（TikTok 公开渲染数据）
        import re
        match = re.search(r'<script id="SIGI_STATE"[^>]*>(.*?)</script>', r.text, re.S)
        if not match:
            # 降级：返回话题存在的信号
            return [{"platform": "tiktok", "tag": tag, "signal": "tag_exists",
                     "title": f"#{tag} content trend", "score": 1000, "market": MARKET_REGION}]
        data = json.loads(match.group(1))
        # 提取挑战/话题信息
        challenge = data.get("ChallengePage", {}).get("challengeInfo", {}).get("challenge", {})
        view_count = challenge.get("stats", {}).get("viewCount", 0)
        return [{
            "platform": "tiktok",
            "market": MARKET_REGION,
            "tag": tag,
            "title": f"#{tag}",
            "view_count": view_count,
            "score": view_count // 1000,
        }]
    except Exception as e:
        print(f"  [WARN] TikTok #{tag} 解析失败（降级处理）: {e}")
        return [{"platform": "tiktok", "market": MARKET_REGION, "tag": tag, "title": f"#{tag}", "score": 500}]

# ============================================================
# GPT 爆款规律分析
# ============================================================
ANALYSIS_PROMPT = """You are a viral content strategist analyzing high-performing US social media metadata for static text-overlay posts.

Do not bias toward any specific product category. Focus only on what visual backgrounds and framing patterns repeatedly appear in high-heat US social content and would work well behind big overlay text.
Target visual preference for this run: {preference_hint}

Given the following trending posts metadata, extract actionable visual content rules:

{posts_json}

Output ONLY valid JSON with this structure:
{{
  "top_emotional_hooks": ["list of 5 strongest emotional triggers found"],
  "visual_styles": [
    {{"style": "style name", "description": "what it looks like", "why_it_works": "psychology"}}
  ],
  "scene_categories": [
    {{"scene": "scene name", "keywords": ["search keywords for stock photos"], "emotion": "target emotion"}}
  ],
  "color_moods": ["warm and cozy", "clean clinical white", ...],
  "composition_rules": ["5 concise image composition rules for text-overlay posts"],
  "avoid": ["visual clichés to avoid"],
  "top_search_queries": ["12-20 specific English search queries for stock libraries to find matching backgrounds"],
  "ai_image_directions": ["5 DALL-E prompt directions for original viral-style images"]
}}"""

def build_fallback_rules(posts: list[dict], visual_preference: str = DEFAULT_VISUAL_PREFERENCE) -> dict:
    preference = normalize_visual_preference(visual_preference)
    profile = visual_preference_profile(preference)
    top_queries = [
        "vertical living room wall background copy space",
        "bedroom background for text vertical",
        "bedroom wall background lifestyle vertical",
        "window light couch corner background copy space",
        "bathroom doorway background vertical",
        "home hallway doorway background vertical",
        "home interior text overlay background vertical",
        "bed bedding background negative space vertical",
        "kitchen morning light background vertical",
        "stair hallway home interior background copy space",
        "laundry room home interior vertical background",
        "backyard patio background vertical",
        "balcony window light background copy space",
        "desk corner home interior background vertical",
        "nursery room interior background vertical",
        "home interior negative space vertical",
        "american apartment interior background for quote post",
    ]
    top_queries.extend(profile.get("extra_queries", []))
    return {
        "top_emotional_hooks": [
            "relatable everyday honesty",
            "quiet comfort and relief",
            "cute or funny domestic chaos",
            "warmth, nostalgia, and softness",
            "micro-drama that makes people stop scrolling",
        ],
        "visual_styles": [
            {
                "style": "authentic UGC lifestyle",
                "description": "phone-like framing, natural light, lived-in home environments",
                "why_it_works": "feels believable and scroll-stopping instead of polished advertising",
            }
        ],
        "scene_categories": [
            {"scene": "bright interior pause", "keywords": ["bright living room wall background copy space", "sunlit couch corner background vertical"], "emotion": "comfort"},
            {"scene": "clean colorful room mood", "keywords": ["vibrant bedroom wall background", "bright home interior negative space"], "emotion": "clarity"},
            {"scene": "daily home routine", "keywords": ["bright bathroom doorway background copy space", "colorful kitchen morning light background vertical"], "emotion": "familiarity"},
            {"scene": "bright domestic atmosphere", "keywords": ["warm hallway home background", "desk corner colorful home interior vertical"], "emotion": "calm"},
            {"scene": "sunny outdoor reset", "keywords": ["backyard patio bright morning background vertical", "balcony colorful window light background copy space"], "emotion": "relief"},
        ],
        "color_moods": profile.get("color_moods", []),
        "composition_rules": [
            "Always prefer portrait or vertical-feeling frames.",
            "Prefer interiors and environmental backgrounds where no single person or animal is the visual hero.",
            profile.get("composition_rule", "Use text-safe lifestyle backgrounds with readable space."),
            "Avoid giant faces, centered pets, or any subject that fights the text overlay.",
            "Choose background images that read as room mood and spatial atmosphere first, not character portraits.",
        ],
        "avoid": ["white-background studio shots", "obvious stock smiles", "product-only closeups", "text-heavy graphics", "tight close-up faces", "centered hero subjects"],
        "top_search_queries": top_queries,
        "ai_image_directions": [
            "Vertical bright American living room background with colorful details, warm lamp light, generous negative space for text, no hero subject",
            "Sunlit bedroom background with layered bedding and fresh color accents, room for large headline text",
            "Bright kitchen or bathroom doorway background, vertical framing, lived-in but uncluttered, text-safe empty area",
            "Window-lit colorful home interior scene, no dominant person or pet, clean background and readable upper-frame negative space",
            "Warm vivid home background with emotional mood, designed for large text overlay, not a hero portrait",
        ],
        "visual_preference": preference,
        "market": MARKET_REGION,
        "intel_scope": "broad_high_heat_us_social",
        "source_policy": "us_social_metadata_only",
        "analysis_mode": "fallback_local",
        "post_count": len(posts),
    }

def analyze_with_gpt(posts: list[dict], visual_preference: str = DEFAULT_VISUAL_PREFERENCE) -> dict:
    preference = normalize_visual_preference(visual_preference)
    profile = visual_preference_profile(preference)
    if client is None:
        print("  [WARN] 未检测到 OPENAI_API_KEY，使用本地兜底爆款规则")
        return build_fallback_rules(posts, preference)

    # 只取分数最高的50条
    top = sorted(posts, key=lambda x: x.get("score", 0), reverse=True)[:50]
    sample = json.dumps(top, ensure_ascii=False)[:6000]  # 控制token
    
    print("  [AI] GPT正在分析爆款规律...")
    try:
        resp = client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[{"role": "user", "content": ANALYSIS_PROMPT.format(posts_json=sample, preference_hint=profile["gpt_hint"])}],
            temperature=0.3,
            max_tokens=1500,
            response_format={"type": "json_object"}
        )
        return json.loads(resp.choices[0].message.content)
    except Exception as e:
        print(f"  [ERROR] GPT分析失败: {e}")
        return build_fallback_rules(posts, preference)

# ============================================================
# 主流程
# ============================================================
def run_intel(output_dir: Path, visual_preference: str = DEFAULT_VISUAL_PREFERENCE) -> dict:
    output_dir.mkdir(parents=True, exist_ok=True)
    all_posts = []
    preference = normalize_visual_preference(visual_preference)
    
    print(f"\n[Intel] [模块A] 美国本土高热社媒情报收集开始（不限产品类目，market={MARKET_REGION}，偏好={visual_preference_label(preference)}）...")
    
    # 1. Reddit
    print(f"\n  Reddit 抓取（{len(REDDIT_SUBS)} 个板块）...")
    for sub in REDDIT_SUBS:
        posts = fetch_reddit(sub, limit=20)
        all_posts.extend(posts)
        print(f"    r/{sub}: {len(posts)} 条")
        time.sleep(1)
    
    # 2. TikTok 话题信号
    print(f"\n  TikTok 话题信号（{len(TIKTOK_HASHTAGS)} 个标签）...")
    for tag in TIKTOK_HASHTAGS:
        posts = fetch_tiktok_hashtag(tag)
        all_posts.extend(posts)
        time.sleep(0.5)
    print(f"    完成，共 {len([p for p in all_posts if p['platform']=='tiktok'])} 个话题信号")
    
    # 3. 保存原始数据
    raw_path = workspace_path(output_dir, "intel", "raw_intel.json")
    raw_path.parent.mkdir(parents=True, exist_ok=True)
    with open(raw_path, "w", encoding="utf-8") as f:
        json.dump(all_posts, f, ensure_ascii=False, indent=2)
    print(f"\n  [OK] 原始数据已保存：{len(all_posts)} 条")
    
    # 4. GPT分析
    rules = analyze_with_gpt(all_posts, preference)
    rules["market"] = MARKET_REGION
    rules["intel_scope"] = "broad_high_heat_us_social"
    rules["source_policy"] = "us_social_metadata_only"
    rules["visual_preference"] = preference
    rules["generated_at"] = datetime.datetime.now().isoformat()
    rules["post_count"] = len(all_posts)
    
    rules_path = workspace_path(output_dir, "viral_rules.json")
    with open(rules_path, "w", encoding="utf-8") as f:
        json.dump(rules, f, ensure_ascii=False, indent=2)
    
    print(f"\n  [OK] 爆款规律提炼完成 -> viral_rules.json")
    print(f"  [Info] 发现 {len(rules.get('scene_categories', []))} 个场景类别")
    print(f"  [Info] 生成 {len(rules.get('top_search_queries', []))} 个图片搜索词")
    
    return rules

if __name__ == "__main__":
    from pathlib import Path
    rules = run_intel(Path("./output/intel"))
    print(json.dumps(rules, indent=2, ensure_ascii=False))
