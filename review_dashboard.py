"""
review_dashboard.py — 人工审核 Web Dashboard
启动后在浏览器打开 http://localhost:5000
左右键/点击快速审核，通过的图存入最终输出目录
"""

import json
import shutil
from pathlib import Path

from bootstrap_vendor import ensure_vendor_path

ensure_vendor_path()

from flask import Flask, render_template_string, request, jsonify, send_file
from config import get_date_str, get_output_base, load_local_env, workspace_path

app = Flask(__name__)

load_local_env()
OUTPUT_BASE = get_output_base()

APPROVE = "approve"
REJECT = "reject"


def is_ai_placeholder(item: dict) -> bool:
    license_text = str(item.get("license", ""))
    local_path = str(item.get("local_path", "")).lower()
    return (
        item.get("source") == "prompt_queue"
        or license_text.startswith("Placeholder only")
        or local_path.endswith(".svg")
    )

# ============================================================
# 加载待审核图片
# ============================================================
def load_decisions(date_str: str) -> dict[str, str]:
    decisions_path = workspace_path(OUTPUT_BASE / date_str, "review_decisions.json")
    if decisions_path.exists():
        with open(decisions_path, encoding="utf-8") as f:
            raw = json.load(f)
        return {str(k): v for k, v in raw.items()}
    return {}

def save_decisions(date_str: str, decisions: dict[str, str]) -> None:
    decisions_path = workspace_path(OUTPUT_BASE / date_str, "review_decisions.json")
    decisions_path.parent.mkdir(parents=True, exist_ok=True)
    with open(decisions_path, "w", encoding="utf-8") as f:
        json.dump(decisions, f, ensure_ascii=False, indent=2)

def load_pending_images(date_str: str) -> list[dict]:
    base = Path(OUTPUT_BASE) / date_str
    all_images = []
    
    # 加载合规图片
    for meta_file in [workspace_path(base, "photos_meta.json"), base / "photos_meta.json", base / "photos" / "photos_meta.json"]:
        if meta_file.exists():
            with open(meta_file, encoding="utf-8") as f:
                photos = json.load(f)
            for p in photos:
                p["type"] = "stock"
                p["display_score"] = p.get("vision_total", 0)
                p["review_key"] = str(p.get("id", p.get("final_id", "")))
            all_images.extend(photos)
            break
    
    # 加载AI生成图片
    for meta_file in [workspace_path(base, "ai_images_meta.json"), base / "ai_images_meta.json", base / "ai_generated" / "ai_images_meta.json"]:
        if meta_file.exists():
            with open(meta_file, encoding="utf-8") as f:
                ai_imgs = json.load(f)
            filtered_ai_imgs = []
            for p in ai_imgs:
                if is_ai_placeholder(p):
                    continue
                p["type"] = "ai_generated"
                p["display_score"] = 95  # AI生图默认高分
                p["review_key"] = str(p.get("id", ""))
                filtered_ai_imgs.append(p)
            all_images.extend(filtered_ai_imgs)
            break
    
    all_images.sort(key=lambda item: item.get("display_score", 0), reverse=True)
    return all_images

# ============================================================
# HTML Dashboard
# ============================================================
DASHBOARD_HTML = """
<!DOCTYPE html>
<html lang="zh">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>X9 图片审核台</title>
<link href="https://fonts.googleapis.com/css2?family=DM+Mono:wght@400;500&family=Bebas+Neue&family=DM+Sans:wght@300;400;600&display=swap" rel="stylesheet">
<style>
  :root {
    --bg: #0a0a0f;
    --surface: #13131a;
    --border: #1e1e2e;
    --accent: #00ff88;
    --accent2: #ff4566;
    --text: #e8e8f0;
    --muted: #5a5a7a;
    --card: #16161f;
  }
  * { box-sizing: border-box; margin: 0; padding: 0; }
  body {
    background: var(--bg);
    color: var(--text);
    font-family: 'DM Sans', sans-serif;
    min-height: 100vh;
    overflow-x: hidden;
  }
  
  /* Top bar */
  .topbar {
    position: fixed; top: 0; left: 0; right: 0; z-index: 100;
    background: rgba(10,10,15,0.95);
    backdrop-filter: blur(20px);
    border-bottom: 1px solid var(--border);
    padding: 12px 24px;
    display: flex; align-items: center; gap: 20px;
  }
  .logo { font-family: 'Bebas Neue'; font-size: 24px; color: var(--accent); letter-spacing: 2px; }
  .date-badge {
    font-family: 'DM Mono'; font-size: 12px; color: var(--muted);
    background: var(--surface); padding: 4px 10px; border-radius: 4px;
  }
  .stats { display: flex; gap: 16px; margin-left: auto; }
  .stat { text-align: center; }
  .stat-num { font-family: 'Bebas Neue'; font-size: 22px; }
  .stat-lbl { font-size: 10px; color: var(--muted); text-transform: uppercase; letter-spacing: 1px; }
  .stat.approved .stat-num { color: var(--accent); }
  .stat.rejected .stat-num { color: var(--accent2); }
  .stat.pending .stat-num { color: #ffaa00; }
  
  /* Progress bar */
  .progress-bar {
    position: fixed; top: 61px; left: 0; right: 0; z-index: 99;
    height: 3px; background: var(--border);
  }
  .progress-fill {
    height: 100%; background: linear-gradient(90deg, var(--accent), #00ccff);
    transition: width 0.3s ease;
  }
  
  /* Main layout */
  .layout {
    display: grid;
    grid-template-columns: 1fr 360px;
    gap: 0;
    height: 100vh;
    padding-top: 64px;
  }
  
  /* Image panel */
  .image-panel {
    position: relative;
    display: flex; align-items: center; justify-content: center;
    background: #080810;
    overflow: hidden;
  }
  .current-image {
    max-height: calc(100vh - 64px);
    max-width: 100%;
    object-fit: contain;
    transition: opacity 0.15s ease;
  }
  .image-overlay {
    position: absolute; bottom: 0; left: 0; right: 0;
    background: linear-gradient(transparent, rgba(0,0,0,0.85));
    padding: 24px;
  }
  .image-id {
    font-family: 'DM Mono'; font-size: 13px; color: var(--accent);
    margin-bottom: 4px;
  }
  .image-source {
    font-size: 12px; color: var(--muted);
  }
  .type-badge {
    display: inline-block; padding: 2px 8px; border-radius: 3px;
    font-size: 10px; font-family: 'DM Mono'; text-transform: uppercase;
    margin-left: 8px;
  }
  .type-stock { background: #1a2a4a; color: #4488ff; }
  .type-ai { background: #2a1a3a; color: #aa44ff; }
  
  /* Keyboard shortcuts hint */
  .shortcuts {
    position: absolute; top: 16px; left: 50%; transform: translateX(-50%);
    display: flex; gap: 12px; opacity: 0.6;
    transition: opacity 0.2s;
  }
  .shortcuts:hover { opacity: 1; }
  .key {
    background: var(--surface); border: 1px solid var(--border);
    border-radius: 4px; padding: 4px 10px;
    font-family: 'DM Mono'; font-size: 11px; color: var(--muted);
  }
  .key span { color: var(--text); margin-left: 4px; }
  
  /* Action buttons */
  .action-btns {
    position: absolute; bottom: 80px; left: 50%; transform: translateX(-50%);
    display: flex; gap: 16px;
  }
  .btn {
    width: 64px; height: 64px; border-radius: 50%; border: none;
    cursor: pointer; font-size: 24px;
    transition: all 0.15s ease;
    display: flex; align-items: center; justify-content: center;
  }
  .btn-reject { background: rgba(255,69,102,0.2); color: var(--accent2); border: 2px solid var(--accent2); }
  .btn-approve { background: rgba(0,255,136,0.2); color: var(--accent); border: 2px solid var(--accent); }
  .btn-skip { background: rgba(255,170,0,0.1); color: #ffaa00; border: 2px solid #ffaa00; width: 48px; height: 48px; font-size: 18px; align-self: center; }
  .btn:hover { transform: scale(1.15); }
  .btn:active { transform: scale(0.95); }
  
  /* Side panel */
  .side-panel {
    background: var(--surface);
    border-left: 1px solid var(--border);
    display: flex; flex-direction: column;
    overflow: hidden;
  }
  .panel-header {
    padding: 16px 20px;
    border-bottom: 1px solid var(--border);
    font-size: 11px; text-transform: uppercase; letter-spacing: 2px; color: var(--muted);
  }
  
  /* Score display */
  .scores {
    padding: 20px;
    border-bottom: 1px solid var(--border);
  }
  .score-row {
    display: flex; align-items: center; gap: 10px; margin-bottom: 12px;
  }
  .score-label { font-size: 11px; color: var(--muted); width: 70px; flex-shrink: 0; }
  .score-bar-bg { flex: 1; height: 4px; background: var(--border); border-radius: 2px; }
  .score-bar-fill { height: 100%; border-radius: 2px; transition: width 0.3s; }
  .score-value { font-family: 'DM Mono'; font-size: 12px; width: 30px; text-align: right; }
  
  /* Image info */
  .image-info {
    padding: 20px;
    border-bottom: 1px solid var(--border);
    flex: 1; overflow-y: auto;
  }
  .info-row { margin-bottom: 12px; }
  .info-key { font-size: 10px; color: var(--muted); text-transform: uppercase; letter-spacing: 1px; margin-bottom: 3px; }
  .info-val { font-size: 13px; color: var(--text); line-height: 1.4; }
  
  /* Thumbnail strip */
  .thumb-strip {
    padding: 12px;
    border-top: 1px solid var(--border);
    display: flex; gap: 6px; overflow-x: auto;
    scrollbar-width: none;
  }
  .thumb {
    width: 44px; height: 60px; border-radius: 4px; cursor: pointer;
    object-fit: cover; flex-shrink: 0;
    border: 2px solid transparent;
    transition: border-color 0.2s;
    filter: brightness(0.7);
  }
  .thumb.current { border-color: var(--accent); filter: brightness(1); }
  .thumb.approved, .thumb.approve { border-color: rgba(0,255,136,0.5); }
  .thumb.rejected, .thumb.reject { border-color: rgba(255,69,102,0.3); filter: brightness(0.4); }
  
  /* Export button */
  .export-btn {
    margin: 16px; padding: 12px;
    background: var(--accent); color: #000;
    border: none; border-radius: 8px; cursor: pointer;
    font-family: 'DM Mono'; font-size: 13px; font-weight: 500;
    text-transform: uppercase; letter-spacing: 1px;
    transition: all 0.2s;
  }
  .export-btn:hover { background: #00cc70; transform: translateY(-1px); }
  
  /* Flash feedback */
  .flash {
    position: fixed; inset: 0; pointer-events: none;
    opacity: 0; transition: opacity 0.1s;
    z-index: 200;
  }
  .flash.approve { background: rgba(0,255,136,0.15); }
  .flash.reject { background: rgba(255,69,102,0.15); }
  .flash.show { opacity: 1; }
  
  /* Empty state */
  .empty { text-align: center; padding: 60px 20px; color: var(--muted); }
  .empty h2 { font-family: 'Bebas Neue'; font-size: 32px; color: var(--accent); margin-bottom: 8px; }
</style>
</head>
<body>

<div class="topbar">
  <div class="logo">X9 审核台</div>
  <div class="date-badge" id="dateBadge">--</div>
  <div class="stats">
    <div class="stat approved"><div class="stat-num" id="approvedCount">0</div><div class="stat-lbl">通过</div></div>
    <div class="stat rejected"><div class="stat-num" id="rejectedCount">0</div><div class="stat-lbl">拒绝</div></div>
    <div class="stat pending"><div class="stat-num" id="pendingCount">0</div><div class="stat-lbl">待审</div></div>
  </div>
</div>

<div class="progress-bar"><div class="progress-fill" id="progressFill" style="width:0%"></div></div>
<div class="flash" id="flash"></div>

<div class="layout">
  <!-- 图片区 -->
  <div class="image-panel" id="imagePanel">
    <div class="shortcuts">
      <div class="key">← <span>拒绝</span></div>
      <div class="key">→ <span>通过</span></div>
      <div class="key">↓ <span>跳过</span></div>
    </div>
    <img class="current-image" id="currentImg" src="" alt="">
    <div class="image-overlay">
      <div class="image-id" id="imageId">--</div>
      <div class="image-source" id="imageSource">--</div>
    </div>
    <div class="action-btns">
      <button class="btn btn-reject" onclick="reviewAction('reject')" title="拒绝 (←)">✕</button>
      <button class="btn btn-skip" onclick="reviewAction('skip')" title="跳过 (↓)">→</button>
      <button class="btn btn-approve" onclick="reviewAction('approve')" title="通过 (→)">✓</button>
    </div>
  </div>
  
  <!-- 侧边栏 -->
  <div class="side-panel">
    <div class="panel-header">AI 评分详情</div>
    <div class="scores">
      <div class="score-row">
        <div class="score-label">情绪共鸣</div>
        <div class="score-bar-bg"><div class="score-bar-fill" id="emotionBar" style="width:0%;background:#ff8866"></div></div>
        <div class="score-value" id="emotionVal">-</div>
      </div>
      <div class="score-row">
        <div class="score-label">场景相关</div>
        <div class="score-bar-bg"><div class="score-bar-fill" id="sceneBar" style="width:0%;background:#44aaff"></div></div>
        <div class="score-value" id="sceneVal">-</div>
      </div>
      <div class="score-row">
        <div class="score-label">爆款潜力</div>
        <div class="score-bar-bg"><div class="score-bar-fill" id="viralBar" style="width:0%;background:#00ff88"></div></div>
        <div class="score-value" id="viralVal">-</div>
      </div>
    </div>
    
    <div class="image-info">
      <div class="info-row">
        <div class="info-key">搜索词 / 方向</div>
        <div class="info-val" id="infoQuery">--</div>
      </div>
      <div class="info-row">
        <div class="info-key">适配产品</div>
        <div class="info-val" id="infoProduct">--</div>
      </div>
      <div class="info-row">
        <div class="info-key">AI评分理由</div>
        <div class="info-val" id="infoReason">--</div>
      </div>
      <div class="info-row">
        <div class="info-key">版权信息</div>
        <div class="info-val" id="infoLicense" style="font-size:11px;color:#5a5a7a">--</div>
      </div>
    </div>
    
    <div class="thumb-strip" id="thumbStrip"></div>
    
    <button class="export-btn" onclick="exportApproved()">
      导出已通过图片 →
    </button>
  </div>
</div>

<script>
let images = [];
let decisions = {}; // id -> 'approve' | 'reject'
let currentIndex = 0;
let dateStr = '';

// 初始化
async function init() {
  const urlParams = new URLSearchParams(window.location.search);
  dateStr = urlParams.get('date') || new Date().toISOString().slice(0,10);
  document.getElementById('dateBadge').textContent = dateStr;
  
  const resp = await fetch(`/api/images?date=${dateStr}`);
  const data = await resp.json();
  images = data.images || [];
  decisions = data.decisions || {};
  
  if (images.length === 0) {
    document.getElementById('imagePanel').innerHTML = 
      '<div class="empty"><h2>暂无待审图片</h2><p>请先运行 run_daily.bat 生成图片</p></div>';
    return;
  }
  
  buildThumbs();
  const firstPending = images.findIndex(img => !decisions[String(img.review_key || img.id || '')]);
  showImage(firstPending === -1 ? images.length : firstPending);
  updateStats();
}

function showImage(index) {
  if (index >= images.length) { showComplete(); return; }
  currentIndex = index;
  const img = images[index];
  
  const imgEl = document.getElementById('currentImg');
  imgEl.style.opacity = 0;
  imgEl.src = `/api/image_file?path=${encodeURIComponent(img.local_path || '')}`;
  imgEl.onload = () => { imgEl.style.opacity = 1; };
  
  document.getElementById('imageId').textContent = img.final_id || img.id || `#${index+1}`;
  document.getElementById('imageSource').innerHTML = 
    `${img.source || '未知来源'} <span class="type-badge ${img.type === 'ai_generated' ? 'type-ai' : 'type-stock'}">${img.type === 'ai_generated' ? 'AI生成' : '合规图库'}</span>`;
  
  // 评分
  const emotion = img.emotion_score || img.display_score || 0;
  const scene = img.scene_score || img.display_score || 0;
  const viral = img.viral_potential || img.display_score || 0;
  
  document.getElementById('emotionBar').style.width = emotion + '%';
  document.getElementById('sceneBar').style.width = scene + '%';
  document.getElementById('viralBar').style.width = viral + '%';
  document.getElementById('emotionVal').textContent = emotion;
  document.getElementById('sceneVal').textContent = scene;
  document.getElementById('viralVal').textContent = viral;
  
  document.getElementById('infoQuery').textContent = img.query || img.direction?.slice(0,80) || '--';
  document.getElementById('infoProduct').textContent = img.product_match || '--';
  document.getElementById('infoReason').textContent = img.vision_reason || img.revised_prompt?.slice(0,100) || '--';
  document.getElementById('infoLicense').textContent = img.license || '--';
  
  // 高亮缩略图
  document.querySelectorAll('.thumb').forEach((t,i) => {
    t.classList.toggle('current', i === index);
  });
  document.getElementById('thumbStrip').children[index]?.scrollIntoView({behavior:'smooth', block:'nearest', inline:'center'});
  
  updateProgress();
}

function reviewAction(action) {
  if (action === 'skip') {
    showImage(currentIndex + 1);
    return;
  }

  const img = images[currentIndex];
  const key = String(img.review_key || img.id || currentIndex);
  decisions[key] = action;
  
  // 更新缩略图状态
  const thumb = document.getElementById('thumbStrip').children[currentIndex];
  if (thumb) { thumb.className = `thumb ${action}`; }
  
  // 闪光反馈
  if (action !== 'skip') {
    const flash = document.getElementById('flash');
    flash.className = `flash ${action} show`;
    setTimeout(() => flash.className = 'flash', 150);
  }
  
  // 保存到服务器
  fetch('/api/decide', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({id: key, action, date: dateStr})
  });
  
  updateStats();
  
  // 移到下一张
  let next = currentIndex + 1;
  while (
    next < images.length &&
    ['approve', 'reject'].includes(decisions[String(images[next]?.review_key || images[next]?.id || next)])
  ) next++;
  showImage(next);
}

function buildThumbs() {
  const strip = document.getElementById('thumbStrip');
  strip.innerHTML = '';
  images.forEach((img, i) => {
    const t = document.createElement('img');
    const savedDecision = decisions[String(img.review_key || img.id || '')];
    t.className = `thumb ${savedDecision || ''}`.trim();
    t.src = `/api/image_file?path=${encodeURIComponent(img.local_path || '')}`;
    t.onclick = () => showImage(i);
    strip.appendChild(t);
  });
}

function updateStats() {
  const vals = Object.values(decisions);
  const approved = vals.filter(v=>v==='approve').length;
  const rejected = vals.filter(v=>v==='reject').length;
  document.getElementById('approvedCount').textContent = approved;
  document.getElementById('rejectedCount').textContent = rejected;
  document.getElementById('pendingCount').textContent = images.length - approved - rejected;
}

function updateProgress() {
  const pct = (Object.keys(decisions).length / images.length * 100).toFixed(1);
  document.getElementById('progressFill').style.width = pct + '%';
}

async function exportApproved() {
  const approvedIds = Object.entries(decisions).filter(([,v])=>v==='approve').map(([k])=>k);
  const resp = await fetch('/api/export', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({approved_ids: approvedIds, date: dateStr})
  });
  const result = await resp.json();
  alert(`导出完成\\n${result.message}`);
}

function showComplete() {
  document.getElementById('imagePanel').innerHTML = `
    <div class="empty">
      <h2>审核完成 🎉</h2>
      <p>点击右侧"导出已通过图片"按钮<br>将图片存入共享盘</p>
    </div>`;
}

// 键盘快捷键
document.addEventListener('keydown', e => {
  if (e.key === 'ArrowRight') reviewAction('approve');
  if (e.key === 'ArrowLeft') reviewAction('reject');
  if (e.key === 'ArrowDown') reviewAction('skip');
});

init();
</script>
</body>
</html>
"""

# ============================================================
# Flask 路由
# ============================================================
@app.route("/")
def index():
    return render_template_string(DASHBOARD_HTML)

@app.route("/api/images")
def api_images():
    date_str = request.args.get("date", "")
    images = load_pending_images(date_str)
    return jsonify({"images": images, "total": len(images), "decisions": load_decisions(date_str)})

@app.route("/api/image_file")
def api_image_file():
    path = request.args.get("path", "")
    if path and Path(path).exists():
        return send_file(path)
    # 返回占位图
    return "", 404

@app.route("/api/decide", methods=["POST"])
def api_decide():
    data = request.json
    date_str = data.get("date", "")
    decisions = load_decisions(date_str)
    decisions[str(data["id"])] = data["action"]
    save_decisions(date_str, decisions)
    return jsonify({"ok": True})

@app.route("/api/export", methods=["POST"])
def api_export():
    data = request.json
    date_str = data.get("date", "")
    approved_ids = set(data.get("approved_ids", []))
    
    base = Path(OUTPUT_BASE) / date_str
    final_dir = workspace_path(base, "approved")
    final_dir.mkdir(parents=True, exist_ok=True)
    
    # 加载所有图片元数据
    all_images = load_pending_images(date_str)
    
    copied = 0
    approved_manifest = []
    for img in all_images:
        img_id = str(img.get("review_key", img.get("id", "")))
        if img_id in approved_ids:
            src = Path(img.get("local_path", ""))
            if src.exists():
                dst = final_dir / src.name
                shutil.copy2(src, dst)
                copied += 1
                approved_manifest.append(
                    {
                        "id": img.get("id", ""),
                        "source": img.get("source", ""),
                        "type": img.get("type", ""),
                        "local_path": str(dst),
                        "product_match": img.get("product_match", ""),
                        "display_score": img.get("display_score", 0),
                    }
                )

    manifest_path = final_dir / "approved_manifest.json"
    with open(manifest_path, "w", encoding="utf-8") as f:
        json.dump(approved_manifest, f, ensure_ascii=False, indent=2)

    pairing_message = ""
    try:
        from module_pairing import run_pairing

        pairs = run_pairing(base, date_str=date_str)
        pairing_message = f" 已同步刷新 {len(pairs)} 组图文成品。"
    except Exception as exc:
        pairing_message = f" 图文配对未自动刷新：{exc}"
    
    return jsonify({
        "ok": True,
        "message": f"已导出 {copied} 张图片至：{final_dir}。{pairing_message}"
    })

# ============================================================
# 启动
# ============================================================
if __name__ == "__main__":
    import webbrowser, threading
    
    print("\n" + "="*50)
    print("  X9 图片人工审核台")
    print("="*50)
    print("  ← 键：拒绝   → 键：通过   ↓ 键：跳过")
    print("="*50)
    print("\n  正在启动服务器...")
    
    # 获取今天的日期参数
    import datetime
    today = get_date_str()
    url = f"http://localhost:5000/?date={today}"
    
    threading.Timer(1.5, lambda: webbrowser.open(url)).start()
    print(f"  浏览器将自动打开：{url}")
    print("  按 Ctrl+C 退出\n")
    
    app.run(host="0.0.0.0", port=5000, debug=False)
