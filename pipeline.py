"""
pipeline.py — 主流程编排器
将模块A（情报）、模块C（选图）、AI生图、文案生成串联起来
"""

import argparse
import json
from pathlib import Path

from config import ensure_output_dir, get_date_str, load_local_env, workspace_path
from photo_modes import DEFAULT_PHOTO_MODE, normalize_photo_mode, photo_mode_label
from visual_preferences import DEFAULT_VISUAL_PREFERENCE, normalize_visual_preference

load_local_env()

DEFAULT_PHOTO_TARGET = 420
DEFAULT_AI_COUNT = 0
DEFAULT_COPY_COUNT = 0
DEFAULT_VISUAL_STYLE = DEFAULT_VISUAL_PREFERENCE
DEFAULT_PHOTO_FETCH_MODE = DEFAULT_PHOTO_MODE


def resolve_copy_count(photo_target: int, ai_count: int, copy_count: int | None = None) -> int:
    if copy_count is None or copy_count <= 0:
        return max(1, photo_target + ai_count)
    return max(1, copy_count)

def load_rules(output_dir: Path) -> dict:
    rules_path = workspace_path(output_dir, "viral_rules.json")
    if rules_path.exists():
        with open(rules_path, encoding="utf-8") as f:
            return json.load(f)
    return {}

def run_full(
    date_str: str,
    photo_target: int = DEFAULT_PHOTO_TARGET,
    ai_count: int = DEFAULT_AI_COUNT,
    copy_count: int = DEFAULT_COPY_COUNT,
    visual_preference: str = DEFAULT_VISUAL_STYLE,
    photo_mode: str = DEFAULT_PHOTO_FETCH_MODE,
):
    print("\n" + "="*55)
    print("  X9 完整生产线启动")
    print("="*55)
    output_dir = ensure_output_dir(date_str)
    resolved_copy_count = resolve_copy_count(photo_target, ai_count, copy_count)
    visual_preference = normalize_visual_preference(visual_preference)
    photo_mode = normalize_photo_mode(photo_mode)
    
    # Step 1: 爆款情报分析
    print("\n[1/5] 爆款情报分析...")
    from module_a_intel import run_intel
    rules = run_intel(output_dir, visual_preference=visual_preference)
    
    # Step 2: 合规图片获取（350张）
    print("\n[2/5] 合规图片获取 + 视觉筛选...")
    if photo_mode == "text_cards":
        from module_text_cards import run_text_card_generation
        photos = run_text_card_generation(output_dir, target=photo_target, viral_rules=rules, visual_preference=visual_preference)
    else:
        from module_c_photos import run_photo_fetch
        photos = run_photo_fetch(output_dir, viral_rules=rules, target=photo_target, visual_preference=visual_preference)
    
    # Step 3: AI图片生成（50张）
    ai_imgs = []
    if ai_count > 0:
        print("\n[3/5] AI原创图片生成...")
        from module_ai_gen import run_ai_generation
        ai_imgs = run_ai_generation(output_dir, viral_rules=rules, count=ai_count, visual_preference=visual_preference)
    else:
        print("\n[3/5] AI原创图片生成...")
        print("  [Skip] 当前默认 AI 数量为 0，本轮跳过 AI 生图以降低成本")
    
    # Step 4: 文案生成（默认跟随总图数）
    print("\n[4/5] 图文文案生成...")
    from generate import generate_batch, next_copy_start_index, save_results
    copy_start_index = next_copy_start_index(output_dir)
    items = generate_batch(resolved_copy_count, date_str, start_index=copy_start_index)
    save_results(items, output_dir, append=True)

    # Step 5: 图文配对导出
    print("\n[5/5] 图文一一配对 + 成品导出...")
    from module_pairing import run_pairing
    pairs = run_pairing(output_dir, date_str=date_str)
    
    print("\n" + "="*55)
    print(f"  [OK] 全部完成！输出目录：{output_dir}")
    print(f"  [Photos] 合规图片：{len(photos)} 张")
    print(f"  [Photo Mode] 图像产出模式：{photo_mode_label(photo_mode)}")
    print(f"  [AI] AI图片：{len(ai_imgs)} 张")
    print(f"  [Copy] 文案：{len(items)} 条")
    print(f"  [Pairs] 成品配对：{len(pairs)} 组")
    print(f"  [Pref] 图片偏好：{visual_preference}")
    print(f"\n  下一步：运行 review_dashboard.py 进行人工审核")
    print("="*55)

def run_intel_only(date_str: str, visual_preference: str = DEFAULT_VISUAL_STYLE):
    from module_a_intel import run_intel
    run_intel(ensure_output_dir(date_str), visual_preference=visual_preference)

def run_photos_only(
    date_str: str,
    photo_target: int = DEFAULT_PHOTO_TARGET,
    visual_preference: str = DEFAULT_VISUAL_STYLE,
    photo_mode: str = DEFAULT_PHOTO_FETCH_MODE,
):
    output_dir = ensure_output_dir(date_str)
    rules = load_rules(output_dir)
    photo_mode = normalize_photo_mode(photo_mode)
    if photo_mode == "text_cards":
        from module_text_cards import run_text_card_generation
        run_text_card_generation(output_dir, target=photo_target, viral_rules=rules, visual_preference=visual_preference)
    else:
        from module_c_photos import run_photo_fetch
        run_photo_fetch(output_dir, viral_rules=rules, target=photo_target, visual_preference=visual_preference)

def run_ai_only(
    date_str: str,
    ai_count: int = DEFAULT_AI_COUNT,
    visual_preference: str = DEFAULT_VISUAL_STYLE,
):
    if ai_count <= 0:
        print("\n[OK] AI 数量为 0，本轮未执行 AI 生图")
        return
    output_dir = ensure_output_dir(date_str)
    rules = load_rules(output_dir)
    from module_ai_gen import run_ai_generation
    run_ai_generation(output_dir, viral_rules=rules, count=ai_count, visual_preference=visual_preference)

def run_copy_only(
    date_str: str,
    copy_count: int = DEFAULT_COPY_COUNT,
    photo_target: int = DEFAULT_PHOTO_TARGET,
    ai_count: int = DEFAULT_AI_COUNT,
):
    output_dir = ensure_output_dir(date_str)
    from generate import generate_batch, next_copy_start_index, save_results
    resolved_copy_count = resolve_copy_count(photo_target, ai_count, copy_count)
    copy_start_index = next_copy_start_index(output_dir)
    items = generate_batch(resolved_copy_count, date_str, start_index=copy_start_index)
    save_results(items, output_dir, append=True)
    print(f"\n[OK] 已生成 {len(items)} 条文案：{workspace_path(output_dir, 'copywriting')}")

def run_pair_only(date_str: str):
    output_dir = ensure_output_dir(date_str)
    from module_pairing import run_pairing
    pairs = run_pairing(output_dir, date_str=date_str)
    print(f"\n[OK] 已输出 {len(pairs)} 组图文成品：{output_dir}")

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=["full", "intel", "photos", "ai_gen", "copy", "pair"], default="full")
    parser.add_argument("--date", default=None)
    parser.add_argument("--photo-target", type=int, default=DEFAULT_PHOTO_TARGET)
    parser.add_argument("--ai-count", type=int, default=DEFAULT_AI_COUNT)
    parser.add_argument("--copy-count", type=int, default=DEFAULT_COPY_COUNT)
    parser.add_argument("--visual-preference", default=DEFAULT_VISUAL_STYLE)
    parser.add_argument("--photo-mode", default=DEFAULT_PHOTO_FETCH_MODE)
    args = parser.parse_args()
    
    date_str = get_date_str(args.date)
    photo_target = max(1, args.photo_target)
    ai_count = max(0, args.ai_count)
    copy_count = int(args.copy_count)
    visual_preference = normalize_visual_preference(args.visual_preference)
    photo_mode = normalize_photo_mode(args.photo_mode)
    
    if args.mode == "full":    run_full(date_str, photo_target=photo_target, ai_count=ai_count, copy_count=copy_count, visual_preference=visual_preference, photo_mode=photo_mode)
    elif args.mode == "intel": run_intel_only(date_str, visual_preference=visual_preference)
    elif args.mode == "photos":run_photos_only(date_str, photo_target=photo_target, visual_preference=visual_preference, photo_mode=photo_mode)
    elif args.mode == "ai_gen":run_ai_only(date_str, ai_count=ai_count, visual_preference=visual_preference)
    elif args.mode == "copy":  run_copy_only(date_str, copy_count=copy_count, photo_target=photo_target, ai_count=ai_count)
    elif args.mode == "pair":  run_pair_only(date_str)
