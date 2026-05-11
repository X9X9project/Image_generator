"""
control_center.py - Visual web control center for the X9 workflow.
"""

from __future__ import annotations

import datetime as dt
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import uuid
import webbrowser
from pathlib import Path

from bootstrap_vendor import ensure_vendor_path

ensure_vendor_path()

from flask import Flask, jsonify, render_template_string, request, send_file

from config import env_value, ensure_output_dir, get_date_str, get_output_base, load_local_env, mask_secret, workspace_path
from openai_compat import sdk_available
from photo_modes import DEFAULT_PHOTO_MODE, PHOTO_MODE_OPTIONS, normalize_photo_mode, photo_mode_label
from visual_preferences import (
    DEFAULT_VISUAL_PREFERENCE,
    VISUAL_PREFERENCE_OPTIONS,
    normalize_visual_preference,
    visual_preference_label,
)
import review_dashboard

load_local_env()

APP = Flask(__name__)
ROOT = Path(__file__).resolve().parent
RUNTIME_DIR = ROOT / "runtime"
TMP_DIR = ROOT / ".tmp"
RUNTIME_DIR.mkdir(parents=True, exist_ok=True)
TMP_DIR.mkdir(parents=True, exist_ok=True)

JOBS: dict[str, dict] = {}
JOBS_LOCK = threading.Lock()

ACTION_MAP = {
    "prepare": {"label": "Prepare Date Folder", "command": ["setup_env.py", "--prepare-date-dir"]},
    "full": {"label": "Run Full Pipeline", "command": ["pipeline.py", "--mode", "full"]},
    "intel": {"label": "Run Intel Only", "command": ["pipeline.py", "--mode", "intel"]},
    "photos": {"label": "Run Photo Fetch", "command": ["pipeline.py", "--mode", "photos"]},
    "ai_gen": {"label": "Run AI Image Generation", "command": ["pipeline.py", "--mode", "ai_gen"]},
    "copy": {"label": "Run Copy Generation", "command": ["pipeline.py", "--mode", "copy"]},
    "pair": {"label": "Run Final Pairing", "command": ["pipeline.py", "--mode", "pair"]},
}

DEFAULT_TARGETS = {
    "photo_target": 420,
    "ai_count": 0,
    "copy_count": 420,
}
DEFAULT_SYNC_COPY = True
DEFAULT_VISUAL_STYLE = DEFAULT_VISUAL_PREFERENCE
DEFAULT_PHOTO_FETCH_MODE = DEFAULT_PHOTO_MODE

DATE_DIR_PATTERN = re.compile(r"^\d{4}-\d{2}-\d{2}$")

CONTROL_HTML = """
<!DOCTYPE html>
<html lang="zh">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>X9 Control Center</title>
<link href="https://fonts.googleapis.com/css2?family=Space+Grotesk:wght@400;500;700&family=IBM+Plex+Mono:wght@400;500&display=swap" rel="stylesheet">
<style>
  :root {
    --bg: #f4efe7;
    --ink: #182028;
    --muted: #65707c;
    --surface: rgba(255,255,255,0.72);
    --surface-strong: rgba(255,255,255,0.9);
    --line: rgba(24,32,40,0.1);
    --accent: #0f9d7a;
    --accent-dark: #0a7b5e;
    --danger: #d94f3d;
    --warn: #d18a22;
    --shadow: 0 24px 60px rgba(25,34,42,0.12);
  }
  * { box-sizing: border-box; }
  body {
    margin: 0;
    font-family: "Space Grotesk", sans-serif;
    background:
      radial-gradient(circle at top left, rgba(15,157,122,0.22), transparent 30%),
      radial-gradient(circle at top right, rgba(209,138,34,0.18), transparent 28%),
      linear-gradient(180deg, #fbf8f3, #f1ebe1 48%, #ece5da 100%);
    color: var(--ink);
    min-height: 100vh;
  }
  .shell {
    width: min(1320px, calc(100vw - 32px));
    margin: 20px auto 40px;
  }
  .hero {
    background: linear-gradient(135deg, rgba(14,35,39,0.96), rgba(28,61,54,0.93));
    color: #f7f5ef;
    border-radius: 28px;
    padding: 28px 32px 30px;
    box-shadow: var(--shadow);
    position: relative;
    overflow: hidden;
  }
  .hero::after {
    content: "";
    position: absolute;
    width: 320px;
    height: 320px;
    right: -90px;
    top: -110px;
    border-radius: 50%;
    background: radial-gradient(circle, rgba(255,244,214,0.22), transparent 66%);
  }
  .hero-top {
    display: flex;
    justify-content: space-between;
    gap: 18px;
    align-items: flex-start;
    flex-wrap: wrap;
  }
  .eyebrow {
    font-size: 12px;
    letter-spacing: 0.22em;
    text-transform: uppercase;
    color: rgba(247,245,239,0.7);
    margin-bottom: 10px;
  }
  h1 {
    margin: 0;
    font-size: clamp(32px, 5vw, 56px);
    line-height: 0.96;
    letter-spacing: -0.04em;
    max-width: 700px;
  }
  .hero p {
    max-width: 760px;
    line-height: 1.7;
    color: rgba(247,245,239,0.82);
    margin: 14px 0 0;
  }
  .date-card {
    min-width: 250px;
    background: rgba(255,255,255,0.08);
    border: 1px solid rgba(255,255,255,0.14);
    border-radius: 22px;
    padding: 18px;
    backdrop-filter: blur(10px);
  }
  .date-card label {
    display: block;
    font-size: 12px;
    text-transform: uppercase;
    letter-spacing: 0.16em;
    color: rgba(247,245,239,0.72);
    margin-bottom: 10px;
  }
  .date-card input,
  .date-card select {
    width: 100%;
    padding: 13px 14px;
    border-radius: 14px;
    border: 1px solid rgba(255,255,255,0.18);
    background: rgba(255,255,255,0.95);
    color: var(--ink);
    font: inherit;
  }
  .date-actions {
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 10px;
    margin-top: 12px;
  }
  .target-grid {
    display: grid;
    grid-template-columns: repeat(3, minmax(0, 1fr));
    gap: 10px;
    margin-top: 14px;
  }
  .target-field {
    display: grid;
    gap: 6px;
  }
  .target-field span {
    font-size: 11px;
    text-transform: uppercase;
    letter-spacing: 0.12em;
    color: rgba(247,245,239,0.72);
  }
  .target-field input,
  .target-field select {
    width: 100%;
    padding: 11px 12px;
    border-radius: 12px;
    border: 1px solid rgba(255,255,255,0.18);
    background: rgba(255,255,255,0.95);
    color: var(--ink);
    font: inherit;
  }
  .target-tip {
    margin-top: 10px;
    font-size: 12px;
    line-height: 1.5;
    color: rgba(247,245,239,0.72);
  }
  .sync-row {
    display: flex;
    align-items: center;
    gap: 10px;
    margin-top: 10px;
    font-size: 13px;
    color: rgba(247,245,239,0.84);
  }
  .sync-row input[type="checkbox"] {
    width: 16px;
    height: 16px;
    accent-color: var(--accent);
  }
  .section-grid {
    display: grid;
    grid-template-columns: 1.35fr 1fr;
    gap: 18px;
    margin-top: 18px;
  }
  .panel {
    background: var(--surface);
    border: 1px solid rgba(255,255,255,0.5);
    border-radius: 24px;
    box-shadow: var(--shadow);
    backdrop-filter: blur(16px);
  }
  .panel-head {
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 12px;
    padding: 22px 24px 0;
  }
  .panel h2 {
    margin: 0;
    font-size: 22px;
    letter-spacing: -0.03em;
  }
  .panel-note {
    font-size: 13px;
    color: var(--muted);
  }
  .stats-grid {
    display: grid;
    grid-template-columns: repeat(4, 1fr);
    gap: 14px;
    padding: 18px 24px 24px;
  }
  .stat-card {
    padding: 18px;
    border-radius: 20px;
    background: rgba(255,255,255,0.62);
    border: 1px solid rgba(24,32,40,0.08);
  }
  .stat-label {
    font-size: 12px;
    letter-spacing: 0.14em;
    text-transform: uppercase;
    color: var(--muted);
    margin-bottom: 10px;
  }
  .stat-value {
    font-size: 34px;
    line-height: 1;
    letter-spacing: -0.05em;
  }
  .stat-sub {
    margin-top: 8px;
    font-size: 13px;
    color: var(--muted);
  }
  .action-grid {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 14px;
    padding: 18px 24px 24px;
  }
  .action-card {
    padding: 18px;
    border-radius: 22px;
    background: rgba(255,255,255,0.82);
    border: 1px solid rgba(24,32,40,0.08);
    display: flex;
    flex-direction: column;
    gap: 12px;
    min-height: 180px;
  }
  .action-card h3 {
    margin: 0;
    font-size: 19px;
  }
  .action-card p {
    margin: 0;
    color: var(--muted);
    line-height: 1.6;
    font-size: 14px;
  }
  .button-row {
    display: flex;
    gap: 10px;
    flex-wrap: wrap;
    margin-top: auto;
  }
  .btn {
    border: none;
    border-radius: 14px;
    padding: 12px 16px;
    font: inherit;
    cursor: pointer;
    transition: transform 0.14s ease, box-shadow 0.14s ease, background 0.14s ease;
  }
  .btn:hover { transform: translateY(-1px); }
  .btn-primary {
    background: linear-gradient(135deg, var(--accent), var(--accent-dark));
    color: white;
    box-shadow: 0 10px 28px rgba(15,157,122,0.22);
  }
  .btn-secondary {
    background: rgba(24,32,40,0.06);
    color: var(--ink);
  }
  .btn-ghost {
    background: rgba(255,255,255,0.85);
    color: var(--ink);
  }
  .mini-grid {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 14px;
    padding: 18px 24px 24px;
  }
  .mini-card {
    padding: 16px;
    border-radius: 18px;
    background: rgba(255,255,255,0.78);
    border: 1px solid rgba(24,32,40,0.08);
  }
  .mini-card strong {
    display: block;
    margin-bottom: 8px;
  }
  .source-wrap {
    padding: 0 24px 24px;
  }
  .source-grid {
    display: grid;
    grid-template-columns: 1fr;
    gap: 12px;
    margin-top: 12px;
  }
  .source-card {
    padding: 16px;
    border-radius: 18px;
    background: rgba(255,255,255,0.78);
    border: 1px solid rgba(24,32,40,0.08);
  }
  .source-head {
    display: flex;
    justify-content: space-between;
    gap: 12px;
    align-items: center;
    margin-bottom: 10px;
  }
  .source-title {
    font-size: 16px;
    font-weight: 700;
  }
  .source-metrics {
    display: grid;
    grid-template-columns: repeat(4, minmax(0, 1fr));
    gap: 10px;
  }
  .source-metric {
    border-radius: 14px;
    background: rgba(24,32,40,0.04);
    padding: 10px 12px;
  }
  .source-metric span {
    display: block;
    font-size: 11px;
    letter-spacing: 0.1em;
    text-transform: uppercase;
    color: var(--muted);
    margin-bottom: 6px;
  }
  .source-metric strong {
    display: block;
    font-size: 18px;
    line-height: 1;
  }
  .mono {
    font-family: "IBM Plex Mono", monospace;
    word-break: break-all;
  }
  .env-list {
    display: grid;
    gap: 10px;
  }
  .env-row {
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 12px;
    padding: 12px 14px;
    border-radius: 14px;
    background: rgba(255,255,255,0.78);
    border: 1px solid rgba(24,32,40,0.08);
    font-size: 14px;
  }
  .badge {
    padding: 6px 10px;
    border-radius: 999px;
    font-size: 12px;
    letter-spacing: 0.08em;
    text-transform: uppercase;
  }
  .badge.ok { background: rgba(15,157,122,0.14); color: var(--accent-dark); }
  .badge.missing { background: rgba(217,79,61,0.12); color: var(--danger); }
  .badge.running { background: rgba(209,138,34,0.14); color: var(--warn); }
  .badge.done { background: rgba(15,157,122,0.14); color: var(--accent-dark); }
  .badge.error { background: rgba(217,79,61,0.12); color: var(--danger); }
  .jobs-wrap {
    padding: 18px 24px 24px;
    display: grid;
    grid-template-columns: 320px 1fr;
    gap: 14px;
  }
  .job-list {
    display: grid;
    gap: 10px;
    max-height: 560px;
    overflow: auto;
  }
  .job-item {
    padding: 14px;
    border-radius: 18px;
    background: rgba(255,255,255,0.78);
    border: 1px solid rgba(24,32,40,0.08);
    cursor: pointer;
  }
  .job-item.active {
    border-color: rgba(15,157,122,0.45);
    background: rgba(224,247,241,0.9);
  }
  .job-title {
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 10px;
    margin-bottom: 6px;
  }
  .job-meta {
    font-size: 13px;
    color: var(--muted);
  }
  .log-box {
    background: #14181d;
    color: #edf2f6;
    border-radius: 22px;
    padding: 18px;
    min-height: 560px;
    font-family: "IBM Plex Mono", monospace;
    font-size: 13px;
    line-height: 1.6;
    overflow: auto;
    white-space: pre-wrap;
  }
  .footer-note {
    padding: 0 24px 24px;
    color: var(--muted);
    font-size: 13px;
  }
  .pill-link {
    display: inline-flex;
    align-items: center;
    gap: 8px;
    padding: 10px 14px;
    border-radius: 999px;
    background: rgba(255,255,255,0.14);
    color: white;
    text-decoration: none;
    border: 1px solid rgba(255,255,255,0.14);
    margin-top: 18px;
  }
  @media (max-width: 1100px) {
    .section-grid,
    .jobs-wrap,
    .stats-grid,
    .action-grid,
    .mini-grid {
      grid-template-columns: 1fr;
    }
    .source-metrics {
      grid-template-columns: repeat(2, minmax(0, 1fr));
    }
  }
</style>
</head>
<body>
  <div class="shell">
    <section class="hero">
      <div class="hero-top">
        <div>
          <div class="eyebrow">X9 Content Engine</div>
          <h1>One visual workspace for the whole daily content flow.</h1>
          <p>在这里启动日期目录、跑情报分析、批量抓图、生成图文文案，并进入人工审核台。批处理只做启动，真正的操作都放进网页里，避免编码问题反复出现。</p>
          <a class="pill-link" id="reviewQuickLink" href="/review" target="_blank">Open Review Board</a>
        </div>
        <div class="date-card">
          <label for="dateInput">Production Date</label>
          <input id="dateInput" type="date">
          <div class="date-actions">
            <button class="btn btn-ghost" onclick="refreshAll()">Refresh</button>
            <button class="btn btn-primary" onclick="goReview()">Review</button>
          </div>
          <div class="target-grid">
            <label class="target-field">
              <span>Photo Target</span>
              <input id="photoTargetInput" type="number" min="1" step="1">
            </label>
            <label class="target-field">
              <span>AI Count</span>
              <input id="aiCountInput" type="number" min="0" step="1">
            </label>
            <label class="target-field">
              <span>Copy Count</span>
              <input id="copyCountInput" type="number" min="1" step="1">
            </label>
          </div>
          <label class="sync-row">
            <input id="syncCopyToggle" type="checkbox">
            <span>文案数量默认跟随总图数（Photo Target + AI Count）</span>
          </label>
          <label class="target-field" style="margin-top: 12px;">
            <span>Photo Mode</span>
            <select id="photoModeSelect">
              {% for option in photo_mode_options %}
              <option value="{{ option.key }}">{{ option.label }} · {{ option.summary }}</option>
              {% endfor %}
            </select>
          </label>
          <label class="target-field" style="margin-top: 12px;">
            <span>Visual Preference</span>
            <select id="visualPreferenceSelect">
              {% for option in visual_options %}
              <option value="{{ option.key }}">{{ option.label }} · {{ option.summary }}</option>
              {% endfor %}
            </select>
          </label>
          <div class="target-tip">默认联动时，抓多少图就生成多少文案。只有你主动关掉联动，才会单独使用 Copy Count。</div>
        </div>
      </div>
    </section>

    <div class="section-grid">
      <section class="panel">
        <div class="panel-head">
          <div>
            <h2>Daily Snapshot</h2>
            <div class="panel-note">按当前日期汇总素材、文案和审核状态。</div>
          </div>
        </div>
        <div class="stats-grid" id="statsGrid"></div>
      </section>

      <section class="panel">
        <div class="panel-head">
          <div>
            <h2>Environment</h2>
            <div class="panel-note">Key、共享路径和输出目录状态。</div>
          </div>
        </div>
        <div class="mini-grid">
          <div class="mini-card">
            <strong>Output Root</strong>
            <div class="mono" id="outputRoot">--</div>
          </div>
          <div class="mini-card">
            <strong>Date Folder</strong>
            <div class="mono" id="outputDir">--</div>
          </div>
        </div>
        <div class="footer-note">
          <div class="env-list" id="envList"></div>
        </div>
      </section>
    </div>

    <div class="section-grid">
      <section class="panel">
        <div class="panel-head">
          <div>
            <h2>Run Pipeline</h2>
            <div class="panel-note">每张卡片都能单独启动一个后台任务，日志会出现在右侧。</div>
          </div>
        </div>
        <div class="action-grid" id="actionGrid"></div>
      </section>

      <section class="panel">
        <div class="panel-head">
          <div>
            <h2>Files Ready</h2>
            <div class="panel-note">快速确认今天的关键产物是否已经落盘，并查看最近一次抓图来源分布。</div>
          </div>
        </div>
        <div class="mini-grid" id="filesGrid"></div>
        <div class="source-wrap">
          <div class="panel-note" id="sourceMeta">最近一次抓图的站点来源统计会显示在这里。</div>
          <div class="source-grid" id="sourceGrid"></div>
        </div>
      </section>
    </div>

    <section class="panel" style="margin-top: 18px;">
      <div class="panel-head">
        <div>
          <h2>Job Monitor</h2>
          <div class="panel-note">实时查看最近任务状态和日志尾部。</div>
        </div>
      </div>
      <div class="jobs-wrap">
        <div class="job-list" id="jobList"></div>
        <pre class="log-box" id="logBox">No job selected.</pre>
      </div>
    </section>
  </div>

<script>
const DEFAULT_DATE = {{ default_date|tojson }};
const DEFAULT_TARGETS = {{ default_targets|tojson }};
const DEFAULT_SYNC_COPY = {{ default_sync_copy|tojson }};
const DEFAULT_PHOTO_MODE = {{ default_photo_mode|tojson }};
const DEFAULT_VISUAL_PREFERENCE = {{ default_visual_preference|tojson }};
const TARGETS_STORAGE_VERSION = "2026-04-29-v1";
const actionMeta = [
  { key: "prepare", title: "Prepare Date Folder", desc: "按日期创建输出目录和子目录，先把当天结构搭好。", primary: "Prepare" },
        { key: "intel", title: "Trend Intel", desc: "抓取美国本土 Reddit / TikTok 高热元数据，不限产品类目，并产出 viral_rules.json。", primary: "Run Intel" },
  { key: "photos", title: "Photo Search", desc: "根据关键词抓取图库候选并进行视觉筛选。", primary: "Fetch Photos" },
  { key: "ai_gen", title: "AI Image Batch", desc: "按既定视觉方向生成原创图片，占用 OpenAI 图像额度。", primary: "Generate AI" },
  { key: "copy", title: "Copywriting Batch", desc: "默认按总图数生成 TW 编号图文文案，也可以手动解锁改数量。", primary: "Generate Copy" },
  { key: "pair", title: "Pair Final Assets", desc: "把图片和文案自动一一配对，并导出成品目录、JSON、CSV。", primary: "Pair Content" },
  { key: "full", title: "Full Pipeline", desc: "一键跑完整流程，适合当天正式生产。", primary: "Run Full" }
];

let activeJobId = null;

function currentDate() {
  return document.getElementById("dateInput").value;
}

function resolveInitialDate() {
  const urlParams = new URLSearchParams(window.location.search);
  const queryDate = urlParams.get("date");
  const savedDate = localStorage.getItem("x9_last_date");
  return queryDate || savedDate || DEFAULT_DATE;
}

function applyInitialDate() {
  document.getElementById("dateInput").value = resolveInitialDate();
  localStorage.setItem("x9_last_date", currentDate());
}

function clampTarget(value, fallback, minValue = 1) {
  const parsed = parseInt(value, 10);
  if (!Number.isFinite(parsed) || parsed < minValue) return fallback;
  return parsed;
}

function applyInitialTargets() {
  const storedVersion = localStorage.getItem("x9_targets_version");
  const saved = {
    photo_target: storedVersion === TARGETS_STORAGE_VERSION ? localStorage.getItem("x9_photo_target") : null,
    ai_count: storedVersion === TARGETS_STORAGE_VERSION ? localStorage.getItem("x9_ai_count") : null,
    copy_count: storedVersion === TARGETS_STORAGE_VERSION ? localStorage.getItem("x9_copy_count") : null,
    photo_mode: storedVersion === TARGETS_STORAGE_VERSION ? localStorage.getItem("x9_photo_mode") : null,
    visual_preference: storedVersion === TARGETS_STORAGE_VERSION ? localStorage.getItem("x9_visual_preference") : null
  };
  document.getElementById("photoTargetInput").value = clampTarget(saved.photo_target, DEFAULT_TARGETS.photo_target);
  document.getElementById("aiCountInput").value = clampTarget(saved.ai_count, DEFAULT_TARGETS.ai_count, 0);
  document.getElementById("copyCountInput").value = clampTarget(saved.copy_count, DEFAULT_TARGETS.copy_count);
  document.getElementById("photoModeSelect").value = saved.photo_mode || DEFAULT_PHOTO_MODE;
  document.getElementById("visualPreferenceSelect").value = saved.visual_preference || DEFAULT_VISUAL_PREFERENCE;
  const savedSync = storedVersion === TARGETS_STORAGE_VERSION ? localStorage.getItem("x9_sync_copy") : null;
  document.getElementById("syncCopyToggle").checked = savedSync === null ? DEFAULT_SYNC_COPY : savedSync === "true";
  localStorage.setItem("x9_targets_version", TARGETS_STORAGE_VERSION);
  refreshCopyCountUI();
}

function desiredLinkedCopyCount() {
  return clampTarget(document.getElementById("photoTargetInput").value, DEFAULT_TARGETS.photo_target)
    + clampTarget(document.getElementById("aiCountInput").value, DEFAULT_TARGETS.ai_count, 0);
}

function isCopySyncEnabled() {
  return document.getElementById("syncCopyToggle").checked;
}

function currentVisualPreference() {
  return document.getElementById("visualPreferenceSelect").value || DEFAULT_VISUAL_PREFERENCE;
}

function currentPhotoMode() {
  return document.getElementById("photoModeSelect").value || DEFAULT_PHOTO_MODE;
}

function refreshCopyCountUI() {
  const copyInput = document.getElementById("copyCountInput");
  if (isCopySyncEnabled()) {
    copyInput.value = desiredLinkedCopyCount();
    copyInput.disabled = true;
    copyInput.title = "当前已联动到总图数";
  } else {
    copyInput.disabled = false;
    copyInput.title = "";
  }
}

function currentTargets() {
  const linkedCopyCount = desiredLinkedCopyCount();
  const manualCopyCount = clampTarget(document.getElementById("copyCountInput").value, DEFAULT_TARGETS.copy_count);
  return {
    photo_target: clampTarget(document.getElementById("photoTargetInput").value, DEFAULT_TARGETS.photo_target),
    ai_count: clampTarget(document.getElementById("aiCountInput").value, DEFAULT_TARGETS.ai_count, 0),
    copy_count: isCopySyncEnabled() ? linkedCopyCount : manualCopyCount
  };
}

function persistTargets() {
  refreshCopyCountUI();
  const targets = currentTargets();
  localStorage.setItem("x9_photo_target", String(targets.photo_target));
  localStorage.setItem("x9_ai_count", String(targets.ai_count));
  localStorage.setItem("x9_copy_count", String(targets.copy_count));
  localStorage.setItem("x9_sync_copy", String(isCopySyncEnabled()));
  localStorage.setItem("x9_photo_mode", currentPhotoMode());
  localStorage.setItem("x9_visual_preference", currentVisualPreference());
}

function renderActions() {
  const host = document.getElementById("actionGrid");
  host.innerHTML = actionMeta.map(item => `
    <div class="action-card">
      <h3>${item.title}</h3>
      <p>${item.desc}</p>
      <div class="button-row">
        <button class="btn btn-primary" onclick="startJob('${item.key}')">${item.primary}</button>
        <button class="btn btn-secondary" onclick="refreshAll()">Refresh</button>
      </div>
    </div>
  `).join("");
}

function renderStats(summary) {
  const stats = [
    { label: "Review Pool", value: summary.counts.total_review, sub: `${summary.counts.pending_review} pending` },
    { label: "Approved", value: summary.counts.approved, sub: `${summary.counts.rejected} rejected` },
    { label: "Stock Images", value: summary.counts.stock_images, sub: `${summary.counts.ai_images} AI images` },
    { label: "Copy Items", value: summary.counts.copy_items, sub: `${summary.counts.final_pairs} matched` }
  ];
  document.getElementById("statsGrid").innerHTML = stats.map(stat => `
    <div class="stat-card">
      <div class="stat-label">${stat.label}</div>
      <div class="stat-value">${stat.value}</div>
      <div class="stat-sub">${stat.sub}</div>
    </div>
  `).join("");
}

function renderEnv(summary) {
  document.getElementById("outputRoot").textContent = summary.output_root;
  document.getElementById("outputDir").textContent = summary.output_dir;
  document.getElementById("reviewQuickLink").href = `/review?date=${summary.date}`;
  document.getElementById("envList").innerHTML = summary.env.map(item => `
    <div class="env-row">
      <div>${item.label}<div class="mono" style="font-size:12px;color:#65707c;margin-top:4px;">${item.value}</div></div>
      <span class="badge ${item.ok ? "ok" : "missing"}">${item.ok ? "ready" : "missing"}</span>
    </div>
  `).join("");
}

function renderFiles(summary) {
  document.getElementById("filesGrid").innerHTML = summary.files.map(file => `
    <div class="mini-card">
      <strong>${file.label}</strong>
      <div style="display:flex;justify-content:space-between;gap:12px;align-items:center;">
        <span class="mono">${file.path}</span>
        <span class="badge ${file.exists ? "ok" : "missing"}">${file.exists ? "ready" : "empty"}</span>
      </div>
    </div>
  `).join("");
}

function renderSourceBreakdown(summary) {
  const meta = summary.photo_fetch_report || {};
  const rows = meta.sources || [];
  const sourceMeta = document.getElementById("sourceMeta");
  const sourceGrid = document.getElementById("sourceGrid");
  if (!rows.length) {
    sourceMeta.textContent = "当前还没有最近一次抓图来源统计。先跑一次 Photo Search 或 Full Pipeline。";
    sourceGrid.innerHTML = "";
    return;
  }
  sourceMeta.textContent = `最近一次图像产出：${meta.generated_at || "--"} · 模式 ${meta.photo_mode_label || meta.photo_mode || "--"} · 偏好 ${meta.visual_preference_label || meta.visual_preference || "--"} · 历史重复跳过 ${meta.history_skips || 0} · 近似重复跳过 ${meta.near_duplicate_skips || 0}`;
  sourceGrid.innerHTML = rows.map(row => `
    <div class="source-card">
      <div class="source-head">
        <div class="source-title">${row.label}</div>
        <span class="badge ok">latest fetch</span>
      </div>
      <div class="source-metrics">
        <div class="source-metric">
          <span>Raw</span>
          <strong>${row.raw_candidates}</strong>
        </div>
        <div class="source-metric">
          <span>Dedup Kept</span>
          <strong>${row.kept_after_dedup}</strong>
        </div>
        <div class="source-metric">
          <span>Passed</span>
          <strong>${row.passed_quality}</strong>
        </div>
        <div class="source-metric">
          <span>Added</span>
          <strong>${row.downloaded_this_run}</strong>
        </div>
      </div>
    </div>
  `).join("");
}

async function fetchSummary() {
  const resp = await fetch(`/api/summary?date=${currentDate()}`);
  const data = await resp.json();
  renderStats(data);
  renderEnv(data);
  renderFiles(data);
  renderSourceBreakdown(data);
}

function formatJob(job) {
  const dateLine = `${job.date} · ${job.created_at}`;
  const targetLine = job.targets ? `P${job.targets.photo_target} · AI${job.targets.ai_count} · C${job.targets.copy_count}` : "";
  const modeLine = job.photo_mode_label || job.photo_mode || DEFAULT_PHOTO_MODE;
  const preferenceLine = job.visual_preference_label || job.visual_preference || DEFAULT_VISUAL_PREFERENCE;
  return `
    <div class="job-item ${job.id === activeJobId ? "active" : ""}" onclick="selectJob('${job.id}')">
      <div class="job-title">
        <strong>${job.label}</strong>
        <span class="badge ${job.status === "running" ? "running" : job.status === "done" ? "done" : job.status === "error" ? "error" : "missing"}">${job.status}</span>
      </div>
      <div class="job-meta">${dateLine}</div>
      <div class="job-meta">${targetLine}</div>
      <div class="job-meta">${modeLine}</div>
      <div class="job-meta">${preferenceLine}</div>
      <div class="job-meta">${job.id}</div>
    </div>
  `;
}

async function fetchJobs() {
  const resp = await fetch("/api/jobs");
  const data = await resp.json();
  const jobs = data.jobs || [];
  if (!activeJobId && jobs.length) {
    activeJobId = jobs[0].id;
  }
  document.getElementById("jobList").innerHTML = jobs.length ? jobs.map(formatJob).join("") : '<div class="job-item"><strong>No jobs yet</strong><div class="job-meta">Start a pipeline action to see logs here.</div></div>';
  if (activeJobId) {
    await fetchJobLog(activeJobId);
  } else {
    document.getElementById("logBox").textContent = "No job selected.";
  }
}

async function fetchJobLog(jobId) {
  const resp = await fetch(`/api/jobs/${jobId}`);
  if (!resp.ok) return;
  const data = await resp.json();
  document.getElementById("logBox").textContent = data.log || "Log is empty.";
}

function selectJob(jobId) {
  activeJobId = jobId;
  fetchJobs();
}

async function startJob(action) {
  persistTargets();
  const resp = await fetch("/api/jobs", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ action, date: currentDate(), targets: currentTargets(), photo_mode: currentPhotoMode(), visual_preference: currentVisualPreference() })
  });
  const data = await resp.json();
  if (!resp.ok) {
    alert(data.error || "Job failed to start.");
    return;
  }
  activeJobId = data.job.id;
  await refreshAll();
}

function goReview() {
  window.open(`/review?date=${currentDate()}`, "_blank");
}

async function refreshAll() {
  localStorage.setItem("x9_last_date", currentDate());
  persistTargets();
  await fetchSummary();
  await fetchJobs();
}

document.getElementById("dateInput").addEventListener("change", refreshAll);
document.getElementById("photoTargetInput").addEventListener("change", persistTargets);
document.getElementById("aiCountInput").addEventListener("change", persistTargets);
document.getElementById("copyCountInput").addEventListener("change", persistTargets);
document.getElementById("syncCopyToggle").addEventListener("change", persistTargets);
document.getElementById("photoModeSelect").addEventListener("change", persistTargets);
document.getElementById("visualPreferenceSelect").addEventListener("change", persistTargets);
applyInitialDate();
applyInitialTargets();
renderActions();
refreshAll();
setInterval(fetchSummary, 5000);
setInterval(fetchJobs, 3000);
</script>
</body>
</html>
"""


def action_label(action: str) -> str:
    return ACTION_MAP.get(action, {}).get("label", action)


def list_output_dates() -> list[str]:
    output_root = get_output_base()
    if not output_root.exists():
        return []
    dates = [
        child.name
        for child in output_root.iterdir()
        if child.is_dir() and DATE_DIR_PATTERN.match(child.name)
    ]
    return sorted(dates)


def default_output_date(preferred: str | None = None) -> str:
    available_dates = list_output_dates()
    if preferred:
        return preferred
    if available_dates:
        return available_dates[-1]
    return get_date_str()


def build_command(action: str, date_str: str) -> list[str]:
    action_config = ACTION_MAP[action]["command"]
    script_name = action_config[0]
    extra_args = action_config[1:]
    command = [sys.executable, str(ROOT / script_name), *extra_args]
    if action != "prepare":
        command.extend(["--date", date_str])
    else:
        command.extend(["--date", date_str])
    return command


def normalize_targets(raw_targets: dict | None) -> dict[str, int]:
    payload = raw_targets if isinstance(raw_targets, dict) else {}
    normalized: dict[str, int] = {}
    for key, default in DEFAULT_TARGETS.items():
        try:
            value = int(payload.get(key, default))
        except Exception:
            value = default
        min_value = 0 if key == "ai_count" else 1
        normalized[key] = max(min_value, value)
    return normalized


def extend_command_with_targets(
    command: list[str],
    action: str,
    targets: dict[str, int],
    photo_mode: str,
    visual_preference: str,
) -> list[str]:
    if action in {"full", "photos"}:
        command.extend(["--photo-target", str(targets["photo_target"])])
    if action in {"full", "ai_gen"}:
        command.extend(["--ai-count", str(targets["ai_count"])])
    if action in {"full", "copy"}:
        command.extend(["--copy-count", str(targets["copy_count"])])
    if action in {"full", "photos"}:
        command.extend(["--photo-mode", normalize_photo_mode(photo_mode)])
    if action in {"full", "intel", "photos", "ai_gen"}:
        command.extend(["--visual-preference", normalize_visual_preference(visual_preference)])
    return command


def update_job(job_id: str, **fields: object) -> None:
    with JOBS_LOCK:
        job = JOBS.get(job_id, {})
        job.update(fields)
        JOBS[job_id] = job


def tail_text(path: Path, max_lines: int = 120) -> str:
    if not path.exists():
        return ""
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    return "\n".join(lines[-max_lines:])


def run_job(
    job_id: str,
    action: str,
    date_str: str,
    log_path: Path,
    targets: dict[str, int],
    photo_mode: str,
    visual_preference: str,
) -> None:
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    env["TEMP"] = str(TMP_DIR)
    env["TMP"] = str(TMP_DIR)
    existing_pythonpath = env.get("PYTHONPATH", "")
    extra_paths = [str(ROOT / ".vendor"), str(ROOT)]
    env["PYTHONPATH"] = os.pathsep.join(extra_paths + ([existing_pythonpath] if existing_pythonpath else []))

    command = extend_command_with_targets(build_command(action, date_str), action, targets, photo_mode, visual_preference)
    creation_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)

    with open(log_path, "w", encoding="utf-8") as log_file:
        log_file.write(f"[INFO] Starting {action_label(action)} for {date_str}\n")
        log_file.write(f"[INFO] Targets: photo={targets['photo_target']} ai={targets['ai_count']} copy={targets['copy_count']}\n")
        log_file.write(f"[INFO] Photo mode: {photo_mode_label(photo_mode)} ({normalize_photo_mode(photo_mode)})\n")
        log_file.write(f"[INFO] Visual preference: {visual_preference_label(visual_preference)} ({normalize_visual_preference(visual_preference)})\n")
        log_file.write(f"[INFO] Command: {' '.join(command)}\n\n")
        log_file.flush()

        process = subprocess.Popen(
            command,
            cwd=ROOT,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
            creationflags=creation_flags,
        )

        update_job(job_id, pid=process.pid, status="running")

        assert process.stdout is not None
        for line in process.stdout:
            log_file.write(line)
            log_file.flush()

        return_code = process.wait()
        finished_at = dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        final_status = "done" if return_code == 0 else "error"
        log_file.write(f"\n[INFO] Finished with exit code {return_code}\n")
        update_job(job_id, status=final_status, return_code=return_code, finished_at=finished_at)


def spawn_job(
    action: str,
    date_str: str,
    raw_targets: dict | None = None,
    raw_photo_mode: str | None = None,
    raw_visual_preference: str | None = None,
) -> dict:
    ensure_output_dir(date_str)
    targets = normalize_targets(raw_targets)
    photo_mode = normalize_photo_mode(raw_photo_mode)
    visual_preference = normalize_visual_preference(raw_visual_preference)
    job_id = uuid.uuid4().hex[:10]
    log_path = RUNTIME_DIR / f"{job_id}.log"
    created_at = dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    job = {
        "id": job_id,
        "action": action,
        "label": action_label(action),
        "date": date_str,
        "status": "queued",
        "targets": targets,
        "photo_mode": photo_mode,
        "photo_mode_label": photo_mode_label(photo_mode),
        "visual_preference": visual_preference,
        "visual_preference_label": visual_preference_label(visual_preference),
        "created_at": created_at,
        "finished_at": "",
        "log_path": str(log_path),
        "return_code": None,
    }
    update_job(job_id, **job)
    thread = threading.Thread(
        target=run_job,
        args=(job_id, action, date_str, log_path, targets, photo_mode, visual_preference),
        daemon=True,
    )
    thread.start()
    return job


def summary_for_date(date_str: str) -> dict:
    output_root = get_output_base()
    output_dir = output_root / date_str
    sdk_ok = sdk_available()

    photos_meta = workspace_path(output_dir, "photos_meta.json")
    ai_meta = workspace_path(output_dir, "ai_images_meta.json")
    copy_json = workspace_path(output_dir, "copywriting", "copy_items.json")
    viral_rules = workspace_path(output_dir, "viral_rules.json")
    final_pairs = workspace_path(output_dir, "final_pairs.json")
    photo_fetch_report_path = workspace_path(output_dir, "photos", "fetch_report.json")
    decisions = review_dashboard.load_decisions(date_str)
    images = review_dashboard.load_pending_images(date_str)

    stock_images = 0
    ai_images = 0
    if photos_meta.exists():
        stock_images = len(json.loads(photos_meta.read_text(encoding="utf-8")))
    if ai_meta.exists():
        ai_payload = json.loads(ai_meta.read_text(encoding="utf-8"))
        ai_images = len(
            [
                item
                for item in ai_payload
                if item.get("source") != "prompt_queue"
                and not str(item.get("local_path", "")).lower().endswith(".svg")
                and not str(item.get("license", "")).startswith("Placeholder only")
            ]
        )

    copy_items = 0
    if copy_json.exists():
        copy_items = len(json.loads(copy_json.read_text(encoding="utf-8")))

    final_pair_count = 0
    if final_pairs.exists():
        final_pair_count = len(json.loads(final_pairs.read_text(encoding="utf-8")))

    photo_fetch_report = {}
    if photo_fetch_report_path.exists():
        try:
            photo_fetch_report = json.loads(photo_fetch_report_path.read_text(encoding="utf-8"))
        except Exception:
            photo_fetch_report = {}
    if isinstance(photo_fetch_report, dict) and photo_fetch_report:
        photo_fetch_report["photo_mode_label"] = photo_mode_label(photo_fetch_report.get("photo_mode"))
        photo_fetch_report["visual_preference_label"] = visual_preference_label(photo_fetch_report.get("visual_preference"))

    approved = len([v for v in decisions.values() if v == "approve"])
    rejected = len([v for v in decisions.values() if v == "reject"])
    total_review = len(images)
    pending_review = max(total_review - approved - rejected, 0)

    return {
        "date": date_str,
        "output_root": str(output_root),
        "output_dir": str(output_dir),
        "counts": {
            "stock_images": stock_images,
            "ai_images": ai_images,
            "copy_items": copy_items,
            "approved": approved,
            "rejected": rejected,
            "total_review": total_review,
            "pending_review": pending_review,
            "final_pairs": final_pair_count,
        },
        "env": [
            {"label": "OpenAI API Key", "ok": bool(env_value("OPENAI_API_KEY")), "value": mask_secret(env_value("OPENAI_API_KEY"))},
            {"label": "OpenAI SDK", "ok": sdk_ok, "value": "available" if sdk_ok else "fallback mode"},
            {"label": "Pexels API Key", "ok": bool(env_value("PEXELS_API_KEY")), "value": mask_secret(env_value("PEXELS_API_KEY"))},
            {"label": "Unsplash Access Key", "ok": bool(env_value("UNSPLASH_ACCESS_KEY")), "value": mask_secret(env_value("UNSPLASH_ACCESS_KEY"))},
            {"label": "Pixabay API Key", "ok": bool(env_value("PIXABAY_API_KEY")), "value": mask_secret(env_value("PIXABAY_API_KEY"))},
            {"label": "Output Base Path", "ok": bool(env_value("X9_OUTPUT")), "value": env_value("X9_OUTPUT")},
        ],
        "files": [
            {"label": "Date Folder", "exists": output_dir.exists(), "path": str(output_dir)},
            {"label": "TW Output", "exists": any(child.is_dir() and child.name.startswith("TW-") for child in output_dir.iterdir()) if output_dir.exists() else False, "path": str(output_dir)},
            {"label": "Workspace Meta", "exists": final_pairs.exists(), "path": str(final_pairs.parent)},
        ],
        "photo_fetch_report": photo_fetch_report,
    }


@APP.route("/")
def home():
    preferred_date = request.args.get("date")
    return render_template_string(
        CONTROL_HTML,
        default_date=default_output_date(preferred_date),
        default_targets=DEFAULT_TARGETS,
        default_sync_copy=DEFAULT_SYNC_COPY,
        default_photo_mode=DEFAULT_PHOTO_FETCH_MODE,
        default_visual_preference=DEFAULT_VISUAL_STYLE,
        photo_mode_options=PHOTO_MODE_OPTIONS,
        visual_options=VISUAL_PREFERENCE_OPTIONS,
    )


@APP.route("/review")
def review():
    return render_template_string(review_dashboard.DASHBOARD_HTML)


@APP.route("/api/summary")
def api_summary():
    date_str = default_output_date(request.args.get("date"))
    return jsonify(summary_for_date(date_str))


@APP.route("/api/jobs", methods=["GET", "POST"])
def api_jobs():
    if request.method == "POST":
        payload = request.get_json(silent=True) or {}
        action = payload.get("action", "")
        date_str = payload.get("date") or get_date_str()
        if action not in ACTION_MAP:
            return jsonify({"error": f"Unknown action: {action}"}), 400
        try:
            job = spawn_job(
                action,
                date_str,
                raw_targets=payload.get("targets"),
                raw_photo_mode=payload.get("photo_mode"),
                raw_visual_preference=payload.get("visual_preference"),
            )
        except Exception as exc:
            return jsonify({"error": f"Unable to start job: {exc}"}), 500
        return jsonify({"ok": True, "job": job})

    with JOBS_LOCK:
        jobs = list(JOBS.values())
    jobs.sort(key=lambda item: item["created_at"], reverse=True)
    return jsonify({"jobs": jobs[:12]})


@APP.route("/api/jobs/<job_id>")
def api_job_detail(job_id: str):
    with JOBS_LOCK:
        job = JOBS.get(job_id)
    if not job:
        return jsonify({"error": "Job not found"}), 404
    log_path = Path(job["log_path"])
    return jsonify({"job": job, "log": tail_text(log_path)})


@APP.route("/api/images")
def api_images():
    date_str = request.args.get("date", "")
    images = review_dashboard.load_pending_images(date_str)
    return jsonify({"images": images, "total": len(images), "decisions": review_dashboard.load_decisions(date_str)})


@APP.route("/api/image_file")
def api_image_file():
    path = request.args.get("path", "")
    if path and Path(path).exists():
        return send_file(path)
    return "", 404


@APP.route("/api/decide", methods=["POST"])
def api_decide():
    data = request.get_json(silent=True) or {}
    date_str = data.get("date", "")
    decisions = review_dashboard.load_decisions(date_str)
    decisions[str(data["id"])] = data["action"]
    review_dashboard.save_decisions(date_str, decisions)
    return jsonify({"ok": True})


@APP.route("/api/export", methods=["POST"])
def api_export():
    data = request.get_json(silent=True) or {}
    date_str = data.get("date", "")
    approved_ids = set(data.get("approved_ids", []))

    base = Path(review_dashboard.OUTPUT_BASE) / date_str
    final_dir = workspace_path(base, "approved")

    try:
        final_dir.mkdir(parents=True, exist_ok=True)
    except Exception as exc:
        return jsonify({"ok": False, "message": f"创建 approved 目录失败: {exc}"}), 500

    all_images = review_dashboard.load_pending_images(date_str)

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

    try:
        manifest_path = final_dir / "approved_manifest.json"
        with open(manifest_path, "w", encoding="utf-8") as f:
            json.dump(approved_manifest, f, ensure_ascii=False, indent=2)
    except Exception as exc:
        return jsonify({"ok": False, "message": f"导出清单失败: {exc}"}), 500

    pairing_message = ""
    try:
        from module_pairing import run_pairing

        pairs = run_pairing(base, date_str=date_str)
        pairing_message = f" 已同步刷新 {len(pairs)} 组图文成品。"
    except Exception as exc:
        pairing_message = f" 图文配对未自动刷新：{exc}"

    return jsonify({"ok": True, "message": f"已导出 {copied} 张图片至：{final_dir}。{pairing_message}"})


def main() -> None:
    today = get_date_str()
    url = f"http://localhost:5000/?date={today}"
    threading.Timer(1.2, lambda: webbrowser.open(url)).start()
    print("[INFO] X9 web control center is starting...")
    print(f"[INFO] Open {url} if the browser does not launch automatically.")
    APP.run(host="0.0.0.0", port=5000, debug=False, threaded=True)


if __name__ == "__main__":
    main()
