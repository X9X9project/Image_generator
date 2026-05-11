"""
module_pairing.py - Pair copy items with images and export final TW deliverables.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import shutil
from pathlib import Path

from config import PUBLIC_CATEGORY_DIRS, WORKSPACE_DIR_NAME, get_date_str, workspace_path

FINAL_JSON_NAME = "final_pairs.json"
FINAL_CSV_NAME = "final_pairs.csv"
PAIRING_REPORT_NAME = "pairing_report.json"

STOPWORDS = {
    "a",
    "an",
    "and",
    "are",
    "at",
    "be",
    "before",
    "by",
    "for",
    "from",
    "has",
    "have",
    "her",
    "his",
    "in",
    "into",
    "is",
    "it",
    "its",
    "just",
    "like",
    "of",
    "on",
    "or",
    "our",
    "she",
    "that",
    "the",
    "their",
    "them",
    "there",
    "they",
    "this",
    "to",
    "up",
    "was",
    "we",
    "with",
    "you",
    "your",
}

TOKEN_NORMALIZATION = {
    "women": "woman",
    "girls": "girl",
    "moms": "mom",
    "mothers": "mom",
    "dads": "dad",
    "parents": "parent",
    "caregivers": "caregiver",
    "seniors": "senior",
    "elderly": "senior",
    "grandparents": "grandparent",
    "babies": "baby",
    "newborns": "newborn",
    "toddlers": "toddler",
    "dogs": "dog",
    "puppies": "puppy",
    "pets": "pet",
    "bathrooms": "bathroom",
    "beds": "bed",
    "windows": "window",
    "couches": "couch",
    "homes": "home",
    "families": "family",
    "laughing": "laugh",
    "sleeping": "sleep",
    "resting": "rest",
    "relieved": "relief",
    "comfortable": "comfort",
    "cozy": "comfort",
    "wellness": "selfcare",
    "self": "selfcare",
}

CATEGORY_KEYWORDS = {
    "feminine_care": [
        "woman",
        "girl",
        "bathroom",
        "selfcare",
        "period",
        "coffee",
        "yoga",
        "loungewear",
        "comfort",
        "relief",
    ],
    "baby": [
        "baby",
        "newborn",
        "nursery",
        "toddler",
        "mom",
        "dad",
        "parent",
        "postpartum",
        "diaper",
        "playmat",
    ],
    "adult_care": [
        "senior",
        "grandparent",
        "caregiver",
        "mature",
        "elder",
        "family",
        "stretch",
        "confidence",
        "support",
        "window",
    ],
    "pet": [
        "pet",
        "dog",
        "puppy",
        "owner",
        "cuddle",
        "mess",
        "leash",
        "tail",
        "paw",
        "couch",
    ],
}

SCENE_BONUSES = {
    "feminine_care": ["bathroom", "coffee", "yoga", "bed", "morning", "relief", "comfort"],
    "baby": ["baby", "newborn", "nursery", "toddler", "mom", "dad", "diaper", "sleep"],
    "adult_care": ["senior", "caregiver", "grandparent", "window", "stretch", "family", "outdoor"],
    "pet": ["dog", "puppy", "pet", "couch", "floor", "mess", "cuddle", "sleep"],
}


def load_json(path: Path, default):
    if not path.exists():
        return default
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        return data
    except Exception:
        return default


def save_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def numeric_suffix(value: str) -> int:
    match = re.search(r"(\d+)$", value or "")
    return int(match.group(1)) if match else 0


def sort_by_id(items: list[dict]) -> list[dict]:
    return sorted(items, key=lambda item: (numeric_suffix(str(item.get("id", ""))), str(item.get("id", ""))))


def normalize_text(value: str) -> str:
    return re.sub(r"\s+", " ", (value or "").strip()).lower()


def normalize_token(token: str) -> str:
    return TOKEN_NORMALIZATION.get(token, token)


def tokenize(value: str) -> set[str]:
    tokens = []
    for raw in re.findall(r"[a-z0-9]+", normalize_text(value)):
        token = normalize_token(raw)
        if len(token) <= 2 or token in STOPWORDS:
            continue
        tokens.append(token)
    return set(tokens)


def normalize_category(value: str) -> str:
    text = normalize_text(value)
    if any(token in text for token in ["baby", "newborn", "parent", "nursery", "toddler", "diaper"]):
        return "baby"
    if any(token in text for token in ["senior", "elder", "caregiver", "grandparent", "adult care", "adult_care", "mature"]):
        return "adult_care"
    if any(token in text for token in ["pet", "dog", "puppy", "cat"]):
        return "pet"
    if any(token in text for token in ["feminine", "period", "woman", "women", "self care", "selfcare", "girl"]):
        return "feminine_care"
    return text.replace(" ", "_")


def join_text(parts: list[str]) -> str:
    return " ".join(normalize_text(part) for part in parts if part)


def infer_category_scores(text: str) -> dict[str, int]:
    tokens = tokenize(text)
    phrase_text = normalize_text(text)
    scores: dict[str, int] = {}
    for category, keywords in CATEGORY_KEYWORDS.items():
        score = 0
        for keyword in keywords:
            normalized_keyword = normalize_token(keyword)
            if " " in keyword:
                if keyword in phrase_text:
                    score += 3
            elif normalized_keyword in tokens:
                score += 2
        scores[category] = score
    return scores


def primary_category_from_scores(scores: dict[str, int]) -> str:
    ordered = sorted(scores.items(), key=lambda item: item[1], reverse=True)
    if not ordered or ordered[0][1] <= 0:
        return ""
    return ordered[0][0]


def review_key_for_image(image: dict) -> str:
    return str(image.get("review_key") or image.get("id") or image.get("final_id") or image.get("local_path") or "")


def manifest_match_key(image: dict) -> str:
    return str(image.get("id") or image.get("final_id") or Path(image.get("local_path", "")).name)


def resolve_asset_path(output_dir: Path, path_value: str) -> str:
    if not path_value:
        return ""

    current = Path(path_value)
    if current.exists():
        return str(current)

    filename = current.name
    if not filename:
        return path_value

    candidates = [
        workspace_path(output_dir, "approved", filename),
        workspace_path(output_dir, "photos", filename),
        workspace_path(output_dir, "ai_generated", filename),
        output_dir / "approved" / filename,
        output_dir / "photos" / filename,
        output_dir / "photo" / filename,
        output_dir / "ai_generated" / filename,
    ]
    for candidate in candidates:
        if candidate.exists():
            return str(candidate)
    return path_value


def build_manifest_lookup(output_dir: Path, approved_manifest: list[dict]) -> dict[str, dict]:
    lookup: dict[str, dict] = {}
    for item in approved_manifest:
        row = dict(item)
        row["local_path"] = resolve_asset_path(output_dir, str(row.get("local_path", "")))
        keys = {
            str(row.get("id", "")),
            str(row.get("final_id", "")),
            Path(row.get("local_path", "")).name,
        }
        for key in keys:
            if key:
                lookup[key] = row
    return lookup


def enrich_images_with_review_state(
    output_dir: Path,
    images: list[dict],
    decisions: dict[str, str],
    approved_manifest: list[dict],
) -> list[dict]:
    manifest_lookup = build_manifest_lookup(output_dir, approved_manifest)
    enriched = []
    seen_manifest_keys: set[str] = set()

    for image in images:
        row = dict(image)
        row["local_path"] = resolve_asset_path(output_dir, str(row.get("local_path", "")))
        review_key = review_key_for_image(row)
        row["review_key"] = review_key
        manifest_item = manifest_lookup.get(manifest_match_key(row))
        if manifest_item:
            row["approved_local_path"] = manifest_item.get("local_path", "")
            seen_manifest_keys.add(manifest_match_key(row))

        decision = decisions.get(review_key)
        if decision == "reject":
            row["approval_status"] = "rejected"
        elif decision == "approve" or manifest_item:
            row["approval_status"] = "approved"
        else:
            row["approval_status"] = "unreviewed"

        row["pair_local_path"] = row.get("approved_local_path") or row.get("local_path", "")
        row["display_score"] = int(row.get("display_score") or row.get("vision_total") or 0)
        enriched.append(row)

    for manifest_item in approved_manifest:
        key = str(manifest_item.get("id", "")) or Path(manifest_item.get("local_path", "")).name
        if not key or key in seen_manifest_keys:
            continue
        row = dict(manifest_item)
        row["local_path"] = resolve_asset_path(output_dir, str(row.get("local_path", "")))
        row.setdefault("type", manifest_item.get("type", "stock"))
        row.setdefault("source", manifest_item.get("source", "approved"))
        row["approval_status"] = "approved"
        row["pair_local_path"] = row.get("local_path", "")
        row["display_score"] = int(row.get("display_score") or 0)
        row["review_key"] = review_key_for_image(row)
        enriched.append(row)

    return enriched


def load_copy_items(output_dir: Path) -> list[dict]:
    items = load_json(workspace_path(output_dir, "copywriting", "copy_items.json"), [])
    return sort_by_id(items if isinstance(items, list) else [])


def load_existing_pairs(output_dir: Path) -> list[dict]:
    pairs = load_json(workspace_path(output_dir, FINAL_JSON_NAME), [])
    return sort_by_id(pairs if isinstance(pairs, list) else [])


def is_placeholder_ai_image(image: dict) -> bool:
    license_text = str(image.get("license", ""))
    local_path = str(image.get("local_path", "")).lower()
    return (
        image.get("source") == "prompt_queue"
        or license_text.startswith("Placeholder only")
        or local_path.endswith(".svg")
    )


def load_first_list(paths: list[Path]) -> list[dict]:
    for path in paths:
        payload = load_json(path, [])
        if isinstance(payload, list) and payload:
            return payload
    for path in paths:
        if path.exists():
            payload = load_json(path, [])
            return payload if isinstance(payload, list) else []
    return []


def load_images(output_dir: Path) -> list[dict]:
    photos = load_first_list(
        [
            workspace_path(output_dir, "photos_meta.json"),
            output_dir / "photo" / "photos_meta.json",
            output_dir / "photos" / "photos_meta.json",
            output_dir / "photos_meta.json",
        ]
    )
    ai_images = load_first_list(
        [
            workspace_path(output_dir, "ai_images_meta.json"),
            output_dir / "ai_generated" / "ai_images_meta.json",
            output_dir / "ai_images_meta.json",
        ]
    )
    decisions = load_json(workspace_path(output_dir, "review_decisions.json"), {})
    approved_manifest = load_json(workspace_path(output_dir, "approved", "approved_manifest.json"), [])

    stock_rows = []
    for photo in photos if isinstance(photos, list) else []:
        row = dict(photo)
        row.setdefault("type", "stock")
        row.setdefault("display_score", row.get("vision_total", 0))
        stock_rows.append(row)

    ai_rows = []
    for image in ai_images if isinstance(ai_images, list) else []:
        if is_placeholder_ai_image(image):
            continue
        row = dict(image)
        row.setdefault("type", "ai_generated")
        row.setdefault("display_score", 95)
        ai_rows.append(row)

    images = enrich_images_with_review_state(
        output_dir,
        stock_rows + ai_rows,
        decisions if isinstance(decisions, dict) else {},
        approved_manifest if isinstance(approved_manifest, list) else [],
    )

    valid_images = []
    for image in images:
        pair_path = Path(image.get("pair_local_path", ""))
        if pair_path.exists():
            valid_images.append(image)
    return valid_images


def image_lookup_keys(image: dict) -> set[str]:
    keys = {
        str(image.get("review_key", "")),
        str(image.get("id", "")),
        str(image.get("final_id", "")),
        Path(image.get("pair_local_path", "")).name,
        Path(image.get("local_path", "")).name,
    }
    return {key for key in keys if key}


def build_image_lookup(images: list[dict]) -> dict[str, dict]:
    lookup: dict[str, dict] = {}
    for image in images:
        for key in image_lookup_keys(image):
            lookup[key] = image
    return lookup


def build_copy_descriptor(item: dict) -> dict:
    row = dict(item)
    row["_category"] = normalize_category(str(item.get("product_category", "")))
    row["_text"] = join_text(
        [
            str(item.get("scene_hint", "")),
            str(item.get("title", "")),
            str(item.get("overlay_text", "")),
            str(item.get("audience", "")),
            str(item.get("caption", "")),
            str(item.get("comment_prompt", "")),
        ]
    )
    row["_tokens"] = tokenize(row["_text"])
    return row


def build_image_descriptor(image: dict) -> dict:
    row = dict(image)
    row["_text"] = join_text(
        [
            str(image.get("query", "")),
            str(image.get("alt", "")),
            str(image.get("direction", "")),
            str(image.get("revised_prompt", "")),
            str(image.get("vision_reason", "")),
            str(image.get("product_match", "")),
            str(image.get("type", "")),
            str(image.get("source", "")),
        ]
    )
    row["_tokens"] = tokenize(row["_text"])
    row["_category_scores"] = infer_category_scores(
        " ".join([row["_text"], str(image.get("product_match", ""))])
    )
    row["_primary_category"] = normalize_category(str(image.get("product_match", ""))) if image.get("product_match") else ""
    if not row["_primary_category"] or row["_primary_category"] == str(image.get("product_match", "")).replace(" ", "_"):
        inferred = primary_category_from_scores(row["_category_scores"])
        if inferred:
            row["_primary_category"] = inferred
    return row


def approval_bonus(status: str) -> int:
    if status == "approved":
        return 18
    if status == "unreviewed":
        return 5
    return -1000


def score_pair(copy_item: dict, image: dict) -> tuple[int, list[str]]:
    score = 0
    reasons: list[str] = []
    category = copy_item.get("_category", "")
    image_categories = image.get("_category_scores", {})
    primary_category = image.get("_primary_category", "")

    if category and primary_category == category:
        score += 70
        reasons.append("category exact")
    elif category and image_categories.get(category, 0) > 0:
        score += 42 + image_categories.get(category, 0) * 3
        reasons.append("category inferred")
    elif category:
        score += min(image_categories.get(category, 0) * 2, 12)

    overlap = copy_item.get("_tokens", set()) & image.get("_tokens", set())
    if overlap:
        score += min(len(overlap) * 5, 35)
        reasons.append("scene token overlap")

    for bonus_token in SCENE_BONUSES.get(category, []):
        normalized_bonus = normalize_token(bonus_token)
        if normalized_bonus in overlap:
            score += 4

    scene_hint = normalize_text(str(copy_item.get("scene_hint", "")))
    if scene_hint and scene_hint in image.get("_text", ""):
        score += 16
        reasons.append("scene phrase hit")

    if copy_item.get("overlay_text") and normalize_text(str(copy_item["overlay_text"])) in image.get("_text", ""):
        score += 8

    score += min(int(image.get("display_score", 0)) // 6, 16)
    if image.get("type") == "ai_generated":
        score -= 4
    else:
        score += 2

    score += approval_bonus(str(image.get("approval_status", "unreviewed")))
    if image.get("approval_status") == "approved":
        reasons.append("review approved")

    return score, reasons


def choose_best_image(copy_item: dict, available_images: list[dict]) -> tuple[dict | None, int, list[str]]:
    best_image = None
    best_score = -10**9
    best_reasons: list[str] = []

    preferred = [image for image in available_images if image.get("_primary_category") == copy_item.get("_category")]
    candidates = preferred or available_images

    for image in candidates:
        score, reasons = score_pair(copy_item, image)
        if score > best_score:
            best_image = image
            best_score = score
            best_reasons = reasons

    return best_image, best_score, best_reasons


def build_pair_record(
    copy_item: dict,
    image: dict,
    date_str: str,
    pairing_score: int,
    match_reason: str,
) -> dict:
    return {
        "id": copy_item["id"],
        "date": date_str,
        "product_category": copy_item.get("product_category", ""),
        "audience": copy_item.get("audience", ""),
        "scene_hint": copy_item.get("scene_hint", ""),
        "title": copy_item.get("title", ""),
        "overlay_text": copy_item.get("overlay_text", ""),
        "caption": copy_item.get("caption", ""),
        "comment_prompt": copy_item.get("comment_prompt", ""),
        "hashtags": copy_item.get("hashtags", ""),
        "generation_mode": copy_item.get("generation_mode", ""),
        "image_id": image.get("final_id") or image.get("id", ""),
        "image_source": image.get("source", ""),
        "image_type": image.get("type", ""),
        "image_path": image.get("pair_local_path", ""),
        "approval_status": image.get("approval_status", "unreviewed"),
        "pairing_score": pairing_score,
        "image_query": image.get("query", ""),
        "image_product_match": image.get("product_match", ""),
        "image_context": join_text(
            [
                str(image.get("query", "")),
                str(image.get("direction", "")),
                str(image.get("alt", "")),
                str(image.get("vision_reason", "")),
            ]
        ),
        "match_reason": match_reason or "fallback match",
    }


def preserve_existing_pairs(
    output_dir: Path,
    date_str: str,
    copy_items: list[dict],
    images: list[dict],
) -> tuple[list[dict], set[str], set[str]]:
    existing_pairs = load_existing_pairs(output_dir)
    if not existing_pairs:
        return [], set(), set()

    copy_lookup = {str(item.get("id", "")): item for item in copy_items}
    image_lookup = build_image_lookup(images)
    preserved_pairs: list[dict] = []
    preserved_ids: set[str] = set()
    used_review_keys: set[str] = set()

    for pair in existing_pairs:
        pair_id = str(pair.get("id", ""))
        copy_item = copy_lookup.get(pair_id)
        if not copy_item:
            continue

        image = None
        for key in (str(pair.get("image_id", "")), Path(str(pair.get("image_path", ""))).name):
            if key and key in image_lookup:
                image = image_lookup[key]
                break
        if image is None or image.get("approval_status") == "rejected":
            continue

        review_key = str(image.get("review_key", ""))
        if not review_key or review_key in used_review_keys:
            continue

        used_review_keys.add(review_key)
        preserved_ids.add(pair_id)
        preserved_pairs.append(
            build_pair_record(
                copy_item,
                image,
                date_str,
                int(pair.get("pairing_score", 0) or 0),
                str(pair.get("match_reason", "")),
            )
        )

    return sort_by_id(preserved_pairs), preserved_ids, used_review_keys


def safe_suffix(path: Path) -> str:
    return path.suffix if path.suffix else ".jpg"


def write_pair_bundle(pair: dict, final_dir: Path) -> None:
    bundle_dir = final_dir / pair["id"]
    bundle_dir.mkdir(parents=True, exist_ok=True)

    source_image = Path(pair["image_path"])
    image_target = bundle_dir / f"{pair['id']}{safe_suffix(source_image)}"
    shutil.copy2(source_image, image_target)

    copy_txt = bundle_dir / "copy.txt"
    copy_txt.write_text(
        "\n".join(
            [
                f"ID: {pair['id']}",
                f"Date: {pair['date']}",
                f"Product: {pair['product_category']}",
                f"Image Source: {pair['image_source']}",
                f"Image Type: {pair['image_type']}",
                f"Approval Status: {pair['approval_status']}",
                f"Pairing Score: {pair['pairing_score']}",
                "",
                "Scene:",
                pair["scene_hint"],
                "",
                "Overlay:",
                pair["overlay_text"],
                "",
                "Caption:",
                pair["caption"],
                "",
                "Comment Prompt:",
                pair["comment_prompt"],
                "",
                "Hashtags:",
                pair["hashtags"],
                "",
                "Image Context:",
                pair["image_context"],
                "",
            ]
        ),
        encoding="utf-8",
    )

    metadata = dict(pair)
    metadata["bundle_image_path"] = str(image_target)
    save_json(bundle_dir / "metadata.json", metadata)


def cleanup_public_date_dir(output_dir: Path) -> None:
    for legacy_file in (
        "final_pairs.json",
        "final_pairs.csv",
        "pairing_report.json",
        "photos_meta.json",
        "photos_fetch_state.json",
        "photos_review.csv",
        "raw_intel.json",
        "review_decisions.json",
        "viral_rules.json",
        "ai_images_meta.json",
    ):
        legacy_path = output_dir / legacy_file
        if legacy_path.exists():
            legacy_path.unlink()

    for legacy_dir in (
        "final_content",
        "final_content_by_category",
        "copywriting",
        "photo",
        "photos",
        "ai_generated",
        "approved",
    ):
        legacy_path = output_dir / legacy_dir
        if legacy_path.exists():
            shutil.rmtree(legacy_path)

    for category in PUBLIC_CATEGORY_DIRS:
        category_dir = output_dir / category
        if category_dir.exists():
            shutil.rmtree(category_dir)

    for child in output_dir.iterdir():
        if child.name == WORKSPACE_DIR_NAME:
            continue
        if child.is_dir() and child.name.startswith("paired_"):
            shutil.rmtree(child)
        if child.is_dir() and child.name.startswith("TW-"):
            shutil.rmtree(child)


def export_pairs(output_dir: Path, pairs: list[dict], unmatched_items: list[dict], report: dict) -> None:
    cleanup_public_date_dir(output_dir)

    final_json = workspace_path(output_dir, FINAL_JSON_NAME)
    final_csv = workspace_path(output_dir, FINAL_CSV_NAME)
    report_path = workspace_path(output_dir, PAIRING_REPORT_NAME)

    save_json(final_json, pairs)
    save_json(report_path, report)

    with open(final_csv, "w", encoding="utf-8-sig", newline="") as f:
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
                "image_id",
                "image_source",
                "image_type",
                "image_path",
                "approval_status",
                "pairing_score",
                "image_query",
                "image_product_match",
                "image_context",
                "match_reason",
            ],
        )
        writer.writeheader()
        writer.writerows(pairs)

    for pair in pairs:
        write_pair_bundle(pair, output_dir)

    if unmatched_items:
        save_json(workspace_path(output_dir, "unmatched_copy_items.json"), unmatched_items)


def run_pairing(output_dir: Path, date_str: str | None = None) -> list[dict]:
    date_str = get_date_str(date_str or output_dir.name)
    copy_items = [build_copy_descriptor(item) for item in load_copy_items(output_dir)]
    images = [build_image_descriptor(image) for image in load_images(output_dir)]

    if not copy_items:
        raise RuntimeError("copywriting/copy_items.json 不存在或为空，无法执行图文配对")
    if not images:
        raise RuntimeError("可用于配对的图片为空，请先运行抓图/生图或检查审核导出结果")

    available_images = [image for image in images if image.get("approval_status") != "rejected"]
    pairs, preserved_ids, used_review_keys = preserve_existing_pairs(output_dir, date_str, copy_items, available_images)
    unmatched_items: list[dict] = []

    for copy_item in copy_items:
        if copy_item["id"] in preserved_ids:
            continue
        candidate_pool = [image for image in available_images if image.get("review_key") not in used_review_keys]
        if not candidate_pool:
            unmatched_items.append(
                {
                    "id": copy_item["id"],
                    "product_category": copy_item.get("product_category", ""),
                    "scene_hint": copy_item.get("scene_hint", ""),
                    "reason": "No remaining non-rejected images available.",
                }
            )
            continue

        image, pairing_score, reasons = choose_best_image(copy_item, candidate_pool)
        if image is None:
            unmatched_items.append(
                {
                    "id": copy_item["id"],
                    "product_category": copy_item.get("product_category", ""),
                    "scene_hint": copy_item.get("scene_hint", ""),
                    "reason": "No image matched this copy item.",
                }
            )
            continue

        used_review_keys.add(str(image.get("review_key")))
        pair = build_pair_record(copy_item, image, date_str, pairing_score, ", ".join(reasons))
        pairs.append(pair)

    pairs = sort_by_id(pairs)
    report = {
        "date": date_str,
        "copy_items": len(copy_items),
        "usable_images": len(available_images),
        "paired": len(pairs),
        "unmatched": len(unmatched_items),
        "preserved_pairs": len(preserved_ids),
        "approved_pairs": len([pair for pair in pairs if pair["approval_status"] == "approved"]),
        "unreviewed_pairs": len([pair for pair in pairs if pair["approval_status"] == "unreviewed"]),
        "unmatched_items": unmatched_items,
    }

    export_pairs(output_dir, pairs, unmatched_items, report)

    print(f"\n[Pairing] 已完成图文一一配对：{len(pairs)} 组")
    if unmatched_items:
        print(f"  [WARN] 仍有 {len(unmatched_items)} 条文案未匹配到可用图片，请补图后重新运行 Pairing")
    print(f"  [OK] 日期目录已直接输出分类成品：{output_dir}")
    print(f"  [OK] 内部清单已保存：{workspace_path(output_dir, FINAL_JSON_NAME)}")
    return pairs


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--output-dir", default=".")
    parser.add_argument("--date", default=None)
    args = parser.parse_args()
    run_pairing(Path(args.output_dir).resolve(), date_str=args.date)
