"""
web_app.py  –  v2.0  Enhanced Dashboard
========================================
Zurich Kotak AI Underwriting Analytics — standalone Flask web application.

Enhancements vs v1:
  Portfolio Tab     – Portfolio-level view  +  individual-client drill-down
                      (Burn Cost vs Preventive Cost chart per client)
  Premium Tab       – AI explanation tooltip on every bar (hover 10-15 lines)
  Anomalies Tab     – Sortable table; Intervention Model, Lives Affected,
                      Anomaly Cost, Expected Savings columns
  Preventive ROI    – Labels clearly distinguish Claim Cost from Client ROI
  Quotation Table   – Column-header sort arrows; AI Quotation Explanation
                      column (10-15 lines per client, expandable)
  AI Summary Tab    – Structured sections: Sales Pitch Points (★) +
                      Cost Savings Achieved in Claims (💰), proper headings

Run:  python web_app.py   →  http://localhost:5000
"""

import json
import logging
import os
import sys
import tempfile
import traceback
import urllib.request
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd
from flask import Flask, jsonify, render_template_string, request, send_file, session
from werkzeug.utils import secure_filename

# ── Setup ─────────────────────────────────────────────────────────────────────
logging.basicConfig(level=logging.INFO, format="%(levelname)s | %(message)s")
logger = logging.getLogger(__name__)

app = Flask(__name__)
app.secret_key = os.urandom(24)
app.config["MAX_CONTENT_LENGTH"] = 64 * 1024 * 1024  # 64 MB

UPLOAD_FOLDER = Path(tempfile.gettempdir()) / "zurich_kotak_uploads"
UPLOAD_FOLDER.mkdir(exist_ok=True)

REQUIRED_FILES = [
    "hakathon_LR.xlsx",
    "Claims_dump_Preventive.xlsx",
    "Enrollment_Preventive.xlsx",
    "Claim_dump_Referral.xlsx",
    "Enrollment_Referal.xlsx",
    "Claim_dump_STP.xlsx",
    "Enrollment_STP.xlsx",
]

_RESULTS_STORE: dict = {}


# ── HTML Template ─────────────────────────────────────────────────────────────
HTML_TEMPLATE = r"""
<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>Zurich Kotak — AI Underwriting Analytics</title>
  <script src="https://cdnjs.cloudflare.com/ajax/libs/Chart.js/4.4.1/chart.umd.min.js"></script>
  <link rel="preconnect" href="https://fonts.googleapis.com">
  <link href="https://fonts.googleapis.com/css2?family=Sora:wght@300;400;600;700;800&family=Space+Mono:wght@400;700&display=swap" rel="stylesheet">
  <style>
    :root {
      --navy:   #0B1E35;
      --blue:   #1A4A7A;
      --accent: #F5A623;
      --red:    #E74C3C;
      --green:  #27AE60;
      --amber:  #F39C12;
      --bg:     #F4F7FB;
      --card:   #FFFFFF;
      --text:   #1A2B3C;
      --muted:  #6B7C93;
      --border: #DDE5EF;
      --radius: 12px;
    }
    *, *::before, *::after { box-sizing: border-box; margin: 0; padding: 0; }
    body { font-family: 'Sora', sans-serif; background: var(--bg); color: var(--text); min-height: 100vh; }

    /* Header */
    .header {
      background: linear-gradient(135deg, var(--navy) 0%, var(--blue) 60%, #0D3B6E 100%);
      padding: 0 2.5rem; display: flex; align-items: center; height: 68px;
      border-bottom: 3px solid var(--accent);
      position: sticky; top: 0; z-index: 100;
      box-shadow: 0 4px 20px rgba(11,30,53,0.4);
    }
    .header-logo { font-size: 1.3rem; font-weight: 800; color: #fff; letter-spacing: -0.5px; }
    .header-logo span { color: var(--accent); }
    .header-sub { font-size: 0.72rem; color: #A8C4E0; margin-left: 1.5rem; font-weight: 300; letter-spacing: 0.5px; }
    .header-badge {
      margin-left: auto; background: rgba(245,166,35,0.15); border: 1px solid var(--accent);
      color: var(--accent); font-size: 0.68rem; font-weight: 700; letter-spacing: 1.5px;
      text-transform: uppercase; padding: 0.3rem 0.9rem; border-radius: 20px;
    }

    /* Layout */
    .main { max-width: 1440px; margin: 0 auto; padding: 2rem 1.5rem; }

    /* Upload */
    .upload-section {
      background: var(--card); border: 2px dashed var(--border); border-radius: var(--radius);
      padding: 3rem 2rem; text-align: center; transition: border-color 0.3s, background 0.3s;
      position: relative; overflow: hidden;
    }
    .upload-section.dragover { border-color: var(--blue); background: #EDF4FF; }
    .upload-icon { font-size: 3rem; margin-bottom: 1rem; }
    .upload-title { font-size: 1.25rem; font-weight: 700; color: var(--navy); margin-bottom: 0.5rem; }
    .upload-sub { font-size: 0.85rem; color: var(--muted); margin-bottom: 1.5rem; line-height: 1.6; }
    .file-list { display: flex; flex-wrap: wrap; gap: 0.5rem; justify-content: center; margin-top: 1rem; }
    .file-tag { background: #EDF4FF; border: 1px solid #C8DCEF; color: var(--blue); font-size: 0.7rem;
                font-weight: 600; padding: 0.25rem 0.6rem; border-radius: 20px; font-family: 'Space Mono', monospace; }
    .file-tag.uploaded { background: #D5F4E0; border-color: #A3DDB5; color: #1A6B3A; }

    /* Buttons */
    .btn {
      display: inline-flex; align-items: center; gap: 0.5rem; padding: 0.75rem 1.8rem;
      border-radius: 8px; font-family: 'Sora', sans-serif; font-size: 0.85rem; font-weight: 700;
      cursor: pointer; border: none; transition: all 0.2s; letter-spacing: 0.3px; text-decoration: none;
    }
    .btn-primary { background: var(--blue); color: #fff; }
    .btn-primary:hover { background: #0F3260; transform: translateY(-1px); box-shadow: 0 4px 12px rgba(26,74,122,0.3); }
    .btn-accent  { background: var(--accent); color: var(--navy); }
    .btn-accent:hover { background: #E89B18; transform: translateY(-1px); }
    .btn-outline { background: transparent; color: var(--blue); border: 2px solid var(--blue); }
    .btn-outline:hover { background: var(--blue); color: #fff; }
    .btn-sm { padding: 0.4rem 0.9rem; font-size: 0.78rem; }
    .btn:disabled { opacity: 0.5; cursor: not-allowed; transform: none !important; }

    /* Config */
    .config-panel { background: var(--card); border: 1px solid var(--border); border-radius: var(--radius);
                    padding: 1.5rem 2rem; margin: 1.5rem 0; }
    .config-panel h3 { font-size: 1rem; font-weight: 700; margin-bottom: 1rem; color: var(--navy); }
    .config-row { display: flex; gap: 1rem; flex-wrap: wrap; align-items: end; }
    .form-group { display: flex; flex-direction: column; gap: 0.4rem; flex: 1; min-width: 220px; }
    .form-group label { font-size: 0.75rem; font-weight: 600; color: var(--muted); text-transform: uppercase; letter-spacing: 0.8px; }
    .form-group input, .form-group select {
      border: 1.5px solid var(--border); border-radius: 8px; padding: 0.65rem 0.9rem;
      font-family: 'Sora', sans-serif; font-size: 0.85rem; outline: none; transition: border-color 0.2s; background: #fff;
    }
    .form-group input:focus, .form-group select:focus { border-color: var(--blue); }

    /* Progress */
    .progress-bar-wrap { background: #E8EEF4; border-radius: 20px; height: 8px; overflow: hidden; margin-top: 1rem; }
    .progress-bar { height: 100%; background: linear-gradient(90deg, var(--blue), var(--accent)); border-radius: 20px; width: 0%; transition: width 0.4s ease; }
    .status-log { background: var(--navy); color: #A8E6CF; font-family: 'Space Mono', monospace; font-size: 0.72rem;
                  padding: 1rem 1.2rem; border-radius: 8px; margin-top: 0.8rem; max-height: 120px; overflow-y: auto; line-height: 1.8; }

    /* KPI */
    .kpi-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(180px, 1fr)); gap: 1rem; margin: 1.5rem 0; }
    .kpi-card { background: var(--card); border: 1px solid var(--border); border-radius: var(--radius);
                padding: 1.2rem 1.4rem; border-top: 4px solid; box-shadow: 0 2px 8px rgba(11,30,53,0.06);
                transition: transform 0.2s, box-shadow 0.2s; }
    .kpi-card:hover { transform: translateY(-2px); box-shadow: 0 6px 20px rgba(11,30,53,0.1); }
    .kpi-label { font-size: 0.68rem; font-weight: 700; text-transform: uppercase; letter-spacing: 1.2px; color: var(--muted); margin-bottom: 0.5rem; }
    .kpi-value { font-size: 1.6rem; font-weight: 800; color: var(--navy); font-family: 'Space Mono', monospace; line-height: 1; }
    .kpi-sub   { font-size: 0.72rem; color: var(--muted); margin-top: 0.3rem; }

    /* Charts */
    .charts-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(400px, 1fr)); gap: 1.5rem; margin: 1.5rem 0; }
    .chart-card { background: var(--card); border: 1px solid var(--border); border-radius: var(--radius);
                  padding: 1.5rem; box-shadow: 0 2px 8px rgba(11,30,53,0.06); position: relative; }
    .chart-card h3 { font-size: 0.9rem; font-weight: 700; color: var(--navy); margin-bottom: 0.4rem; }
    .chart-subtitle { font-size: 0.73rem; color: var(--muted); margin-bottom: 1rem; font-style: italic; }

    /* Tooltip */
    .ai-tooltip {
      display: none; position: absolute; z-index: 999; background: var(--navy);
      color: #E8F4FF; font-size: 0.72rem; line-height: 1.65; padding: 0.9rem 1.1rem;
      border-radius: 10px; max-width: 360px; border-left: 3px solid var(--accent);
      box-shadow: 0 8px 32px rgba(11,30,53,0.4); font-family: 'Sora', sans-serif;
      pointer-events: none;
    }
    .ai-tooltip.visible { display: block; }
    .ai-tooltip-title { font-weight: 700; color: var(--accent); margin-bottom: 0.4rem; font-size: 0.75rem; }

    /* Table */
    .table-wrap { overflow-x: auto; }
    table { width: 100%; border-collapse: collapse; font-size: 0.8rem; }
    thead { background: var(--navy); color: #fff; }
    thead th {
      padding: 0.7rem 0.9rem; text-align: left; font-weight: 700; font-size: 0.67rem;
      text-transform: uppercase; letter-spacing: 0.8px; white-space: nowrap;
      cursor: pointer; user-select: none; position: relative;
    }
    thead th:hover { background: #1A3A60; }
    thead th .sort-icon { margin-left: 5px; opacity: 0.5; font-size: 0.65rem; }
    thead th.sort-asc .sort-icon::after  { content: ' ▲'; opacity: 1; }
    thead th.sort-desc .sort-icon::after { content: ' ▼'; opacity: 1; }
    thead th:not(.sort-asc):not(.sort-desc) .sort-icon::after { content: ' ⇅'; }
    tbody tr { border-bottom: 1px solid var(--border); transition: background 0.15s; }
    tbody tr:hover { background: #F0F5FB; }
    tbody td { padding: 0.6rem 0.9rem; white-space: nowrap; vertical-align: middle; }
    .badge { display: inline-block; padding: 0.2rem 0.6rem; border-radius: 12px; font-size: 0.65rem; font-weight: 700; text-transform: uppercase; letter-spacing: 0.5px; }
    .badge-red    { background:#FDE8E8; color:#C0392B; }
    .badge-orange { background:#FEF0D9; color:#C0621C; }
    .badge-yellow { background:#FEF9C3; color:#8B6914; }
    .badge-blue   { background:#DBEAFE; color:#1A4A7A; }
    .badge-teal   { background:#D1FAE5; color:#065F46; }
    .badge-green  { background:#D5F4E0; color:#1A6B3A; }
    .badge-purple { background:#EDE9FE; color:#5B21B6; }

    /* Expandable AI explanation cell */
    .ai-exp-cell { max-width: 280px; white-space: normal; cursor: pointer; }
    .ai-exp-short { color: var(--muted); font-size: 0.73rem; font-style: italic; }
    .ai-exp-full  { display: none; font-size: 0.73rem; color: #2D4A6B; line-height: 1.6; margin-top: 0.3rem; }
    .ai-exp-cell.open .ai-exp-short { display: none; }
    .ai-exp-cell.open .ai-exp-full  { display: block; }

    /* Exec Summary */
    .exec-section {
      border-radius: 10px; padding: 1.4rem 1.8rem; margin: 0.8rem 0;
      border-left: 5px solid; transition: box-shadow 0.2s;
    }
    .exec-section:hover { box-shadow: 0 4px 16px rgba(11,30,53,0.08); }
    .exec-section-title {
      display: flex; align-items: center; gap: 0.6rem;
      font-weight: 800; font-size: 0.97rem; margin-bottom: 0.7rem;
    }
    .exec-section-badge {
      font-size: 0.62rem; font-weight: 700; letter-spacing: 1px; padding: 0.2rem 0.7rem;
      border-radius: 10px; text-transform: uppercase;
    }
    .exec-section-body { font-size: 0.88rem; line-height: 1.85; color: #1A2B3C; }
    .exec-section-body p { margin-bottom: 0.8rem; }
    .exec-section-body ul { padding-left: 1.2rem; margin: 0.4rem 0; }
    .exec-section-body li { margin-bottom: 0.45rem; }
    .exec-header {
      background: linear-gradient(135deg, var(--navy), var(--blue));
      color: #fff; border-radius: 12px; padding: 1.4rem 2rem; margin-bottom: 1rem;
    }
    .exec-header h2 { font-size: 1.2rem; font-weight: 900; margin-bottom: 0.3rem; }
    .exec-header .meta { font-size: 0.75rem; opacity: 0.75; }
    .exec-chips { display: flex; gap: 0.8rem; flex-wrap: wrap; margin-top: 1rem; }
    .exec-chip { background: rgba(255,255,255,0.15); border-radius: 6px; padding: 5px 12px; font-size: 0.8rem; }
    .exec-chip.green { background: rgba(39,174,96,0.35); font-weight: 700; }

    /* Anomaly table */
    .anom-table-wrap { overflow-x: auto; }
    .anom-controls { display: flex; gap: 1rem; align-items: center; flex-wrap: wrap; margin-bottom: 1rem; }
    .anom-controls label { font-size: 0.75rem; font-weight: 600; color: var(--muted); text-transform: uppercase; }
    .anom-controls select { border: 1.5px solid var(--border); border-radius: 6px; padding: 0.4rem 0.7rem;
                            font-family: 'Sora', sans-serif; font-size: 0.8rem; outline: none; }

    /* Client selector */
    .client-selector-wrap { display: flex; align-items: center; gap: 1rem; margin-bottom: 1.2rem; flex-wrap: wrap; }
    .client-selector-wrap label { font-size: 0.78rem; font-weight: 700; color: var(--navy); white-space: nowrap; }
    .client-selector-wrap select { border: 1.5px solid var(--blue); border-radius: 8px; padding: 0.5rem 1rem;
                                    font-family: 'Sora', sans-serif; font-size: 0.82rem; outline: none; min-width: 260px; }

    /* Client detail card */
    .client-detail { background: var(--card); border: 1px solid var(--border); border-radius: var(--radius);
                     padding: 1.4rem 1.8rem; margin-bottom: 1.5rem; }
    .client-detail-name { font-size: 1.1rem; font-weight: 800; color: var(--navy); margin-bottom: 0.8rem; }
    .client-metrics { display: flex; gap: 1rem; flex-wrap: wrap; margin-bottom: 1rem; }
    .client-metric { background: #F4F7FB; border-radius: 8px; padding: 0.7rem 1rem; min-width: 130px; }
    .client-metric .cm-label { font-size: 0.65rem; font-weight: 700; color: var(--muted); text-transform: uppercase; letter-spacing: 0.8px; }
    .client-metric .cm-value { font-size: 1.1rem; font-weight: 800; color: var(--navy); font-family: 'Space Mono', monospace; }

    /* Preventive labels */
    .prev-label-box {
      background: #EFF6FF; border: 1px solid #BFDBFE; border-left: 4px solid #1D4ED8;
      border-radius: 8px; padding: 0.9rem 1.2rem; margin-bottom: 1.2rem; font-size: 0.82rem; color: #1E3A5F; line-height: 1.6;
    }
    .prev-label-box strong { color: #1D4ED8; }

    /* View toggle */
    .view-toggle { display: flex; gap: 0; border: 1.5px solid var(--blue); border-radius: 8px; overflow: hidden; margin-bottom: 1.2rem; width: fit-content; }
    .view-toggle button { background: transparent; border: none; padding: 0.5rem 1.2rem; font-family: 'Sora', sans-serif;
                          font-size: 0.8rem; font-weight: 600; cursor: pointer; color: var(--blue); transition: all 0.2s; }
    .view-toggle button.active { background: var(--blue); color: #fff; }

    /* Tabs */
    .tabs { display: flex; gap: 0.5rem; margin: 1.5rem 0 1rem; flex-wrap: wrap; }
    .tab-btn { padding: 0.5rem 1.2rem; border-radius: 8px; background: var(--card);
               border: 1.5px solid var(--border); font-family: 'Sora', sans-serif; font-size: 0.8rem;
               font-weight: 600; cursor: pointer; color: var(--muted); transition: all 0.2s; }
    .tab-btn.active { background: var(--blue); color: #fff; border-color: var(--blue); }
    .tab-content { display: none; }
    .tab-content.active { display: block; }

    /* Section header */
    .section-header { display: flex; align-items: center; gap: 0.75rem; margin-bottom: 1rem; }
    .section-header h2 { font-size: 1.15rem; font-weight: 700; color: var(--navy); }
    .section-icon { font-size: 1.4rem; }

    /* Misc */
    .hidden { display: none !important; }
    .spinner { display: inline-block; width: 16px; height: 16px; border: 2px solid rgba(255,255,255,0.3);
               border-top-color: #fff; border-radius: 50%; animation: spin 0.8s linear infinite; }
    @keyframes spin { to { transform: rotate(360deg); } }
    .pulse { animation: pulse 2s ease-in-out infinite; }
    @keyframes pulse { 0%,100% { opacity: 1; } 50% { opacity: 0.5; } }

    @media (max-width: 768px) {
      .header { padding: 0 1rem; }
      .main { padding: 1rem; }
      .charts-grid { grid-template-columns: 1fr; }
    }
  </style>
</head>
<body>

<!-- AI Tooltip (shared, positioned by JS) -->
<div class="ai-tooltip" id="aiTooltip">
  <div class="ai-tooltip-title" id="aiTooltipTitle">🤖 AI Reasoning</div>
  <div id="aiTooltipBody"></div>
</div>

<!-- Header -->
<header class="header">
  <div class="header-logo">Zurich <span>Kotak</span></div>
  <div class="header-sub">AI Underwriting Analytics System · Group Health Insurance</div>
  <div class="header-badge">v2.0 ENHANCED</div>
</header>

<div class="main">

  <!-- Upload Section -->
  <div id="uploadSection">
    <div class="upload-section" id="dropZone">
      <div class="upload-icon">📂</div>
      <div class="upload-title">Upload Your Data Files</div>
      <div class="upload-sub">
        Drop all 7 required Excel files here, or click to browse.<br>
        Supports <strong>hakathon_LR.xlsx</strong> + 6 claim/enrollment files.
      </div>
      <button class="btn btn-primary" onclick="document.getElementById('fileInput').click()">
        📤 Browse Files
      </button>
      <input type="file" id="fileInput" multiple accept=".xlsx" style="display:none" onchange="handleFiles(this.files)">
      <div class="file-list" id="fileList">
        <span class="file-tag" data-file="hakathon_LR.xlsx">hakathon_LR.xlsx</span>
        <span class="file-tag" data-file="Claims_dump_Preventive.xlsx">Claims_dump_Preventive.xlsx</span>
        <span class="file-tag" data-file="Enrollment_Preventive.xlsx">Enrollment_Preventive.xlsx</span>
        <span class="file-tag" data-file="Claim_dump_Referral.xlsx">Claim_dump_Referral.xlsx</span>
        <span class="file-tag" data-file="Enrollment_Referal.xlsx">Enrollment_Referal.xlsx</span>
        <span class="file-tag" data-file="Claim_dump_STP.xlsx">Claim_dump_STP.xlsx</span>
        <span class="file-tag" data-file="Enrollment_STP.xlsx">Enrollment_STP.xlsx</span>
      </div>
    </div>

    <div class="config-panel">
      <h3>⚙️ Configuration</h3>
      <div class="config-row">
        <div class="form-group">
          <label>Anthropic API Key (optional)</label>
          <input type="password" id="apiKey" placeholder="sk-ant-... (for AI Executive Summary)">
        </div>
        <div style="display:flex;gap:0.75rem;align-items:end">
          <button class="btn btn-accent" id="runBtn" onclick="runPipeline()" disabled>
            ▶ Run Analysis
          </button>
        </div>
      </div>
      <div class="progress-bar-wrap hidden" id="progressWrap">
        <div class="progress-bar" id="progressBar"></div>
      </div>
      <div class="status-log hidden" id="statusLog"></div>
    </div>
  </div>

  <!-- Dashboard (hidden until analysis runs) -->
  <div id="dashboard" class="hidden">

    <!-- KPI Row -->
    <div class="kpi-grid" id="kpiGrid"></div>

    <!-- Tabs -->
    <div class="tabs">
      <button class="tab-btn active" onclick="showTab('portfolio',this)">📊 Portfolio</button>
      <button class="tab-btn" onclick="showTab('premium',this)">💰 Premium Analysis</button>
      <button class="tab-btn" onclick="showTab('anomaly',this)">🚨 Anomalies</button>
      <button class="tab-btn" onclick="showTab('preventive',this)">🌿 Preventive ROI</button>
      <button class="tab-btn" onclick="showTab('table',this)">📋 Quotation Table</button>
      <button class="tab-btn" onclick="showTab('summary',this)">🤖 AI Summary</button>
    </div>

    <!-- ══════════ TAB: PORTFOLIO ══════════ -->
    <div class="tab-content active" id="tab-portfolio">
      <div class="view-toggle">
        <button class="active" onclick="setPortfolioView('all',this)">📊 Portfolio Overview</button>
        <button onclick="setPortfolioView('client',this)">🔍 Individual Client</button>
      </div>

      <!-- Portfolio-level charts -->
      <div id="portfolioAllView">
        <div class="charts-grid">
          <div class="chart-card">
            <h3>Policy Bucket Distribution</h3>
            <canvas id="bucketChart" height="280"></canvas>
          </div>
          <div class="chart-card">
            <h3>Risk Category Distribution</h3>
            <canvas id="riskChart" height="280"></canvas>
          </div>
          <div class="chart-card" style="grid-column:1/-1">
            <h3>Loss Ratio by Policy</h3>
            <canvas id="lrChart" height="200"></canvas>
          </div>
          <div class="chart-card" style="grid-column:1/-1">
            <h3>🔴 Burn Cost vs 🟢 Preventive Cost — All Policies</h3>
            <div class="chart-subtitle">Claim cost comparison: projected expenditure without vs with preventive programme</div>
            <canvas id="burnVsPreventChart" height="220"></canvas>
          </div>
        </div>
      </div>

      <!-- Individual client view -->
      <div id="portfolioClientView" class="hidden">
        <div class="client-selector-wrap">
          <label>Select Client:</label>
          <select id="clientSelect" onchange="renderClientDetail()">
            <option value="">— choose a client —</option>
          </select>
        </div>
        <div id="clientDetailPanel"></div>
      </div>
    </div>

    <!-- ══════════ TAB: PREMIUM ANALYSIS ══════════ -->
    <div class="tab-content" id="tab-premium">
      <div class="charts-grid">
        <div class="chart-card" style="grid-column:1/-1">
          <h3>Existing vs AI-Recommended Premium — Top 15 Policies</h3>
          <div class="chart-subtitle">🤖 Hover over any bar to see the AI reasoning behind that premium recommendation</div>
          <canvas id="premiumChart" height="240"
            onmousemove="showPremiumTooltip(event,'premiumChart')"
            onmouseleave="hideTooltip()"></canvas>
        </div>
        <div class="chart-card" style="grid-column:1/-1">
          <h3>Premium Delta — AI Recommended vs Current (₹)</h3>
          <div class="chart-subtitle">🤖 Hover over any bar to see how the delta was calculated for that policy</div>
          <canvas id="deltaChart" height="220"
            onmousemove="showPremiumTooltip(event,'deltaChart')"
            onmouseleave="hideTooltip()"></canvas>
        </div>
      </div>
    </div>

    <!-- ══════════ TAB: ANOMALIES ══════════ -->
    <div class="tab-content" id="tab-anomaly">
      <div class="section-header"><span class="section-icon">🚨</span><h2>Anomaly Detection &amp; Intervention Planning</h2></div>
      <div class="anom-controls">
        <div>
          <label>Sort by:</label>
          <select id="anomSortCol" onchange="renderAnomalyTable()">
            <option value="loss_ratio">Loss Ratio</option>
            <option value="estimated_savings">Estimated Savings</option>
            <option value="lives">Lives Affected</option>
            <option value="cost">Anomaly Cost</option>
            <option value="customer_name">Client Name</option>
          </select>
        </div>
        <div>
          <label>Order:</label>
          <select id="anomSortDir" onchange="renderAnomalyTable()">
            <option value="desc">Descending</option>
            <option value="asc">Ascending</option>
          </select>
        </div>
        <div id="anomCountBadge" style="font-size:0.82rem;color:var(--muted)"></div>
      </div>
      <div class="anom-table-wrap">
        <table id="anomalyTable">
          <thead>
            <tr>
              <th onclick="setAnomSort('customer_name')">Client <span class="sort-icon"></span></th>
              <th onclick="setAnomSort('policy_no')">Policy <span class="sort-icon"></span></th>
              <th onclick="setAnomSort('rule_bucket')">Bucket <span class="sort-icon"></span></th>
              <th onclick="setAnomSort('loss_ratio')">Loss Ratio <span class="sort-icon"></span></th>
              <th>Intervention Model</th>
              <th onclick="setAnomSort('lives')">Lives Affected <span class="sort-icon"></span></th>
              <th onclick="setAnomSort('cost')">Anomaly Cost <span class="sort-icon"></span></th>
              <th onclick="setAnomSort('estimated_savings')">Expected Savings vs Current <span class="sort-icon"></span></th>
              <th>Anomaly Reasons</th>
            </tr>
          </thead>
          <tbody id="anomalyTableBody"></tbody>
        </table>
      </div>
    </div>

    <!-- ══════════ TAB: PREVENTIVE ROI ══════════ -->
    <div class="tab-content" id="tab-preventive">
      <div class="section-header"><span class="section-icon">🌿</span><h2>Preventive Healthcare ROI Analysis</h2></div>

      <div class="prev-label-box">
        <strong>📌 What these numbers represent:</strong><br>
        The three KPI cards below show <strong>projected CLAIM COSTS</strong> — the expected medical expenditure under each scenario.
        These are <em>not</em> premium amounts.<br>
        The <strong>Client ROI on Premium</strong> chart shows claim savings as a percentage of the renewal premium paid,
        illustrating the value of preventive programmes per ₹ of premium invested.
      </div>

      <div class="kpi-grid" id="prevKpis" style="grid-template-columns:repeat(3,1fr)"></div>

      <div class="charts-grid">
        <div class="chart-card" style="grid-column:1/-1">
          <h3>🔴 Claim Cost Without Preventive vs 🟢 Claim Cost With Preventive — Top 10</h3>
          <div class="chart-subtitle">Values = projected CLAIM COSTS (₹) — not premiums. Difference = preventive programme claim savings.</div>
          <canvas id="savingsChart" height="240"></canvas>
        </div>
        <div class="chart-card" style="grid-column:1/-1">
          <h3>📈 Client ROI on Premium — Preventive Claim Savings as % of Renewal Premium Paid</h3>
          <div class="chart-subtitle">ROI = Claim Savings ÷ Renewal Premium × 100%. Shows how much each ₹ of premium delivers back through preventive care.</div>
          <canvas id="roiChart" height="220"></canvas>
        </div>
      </div>
    </div>

    <!-- ══════════ TAB: QUOTATION TABLE ══════════ -->
    <div class="tab-content" id="tab-table">
      <div class="section-header"><span class="section-icon">📋</span><h2>Full Quotation Dataset</h2></div>

      <!-- Filter bar -->
      <div style="display:flex;gap:0.8rem;flex-wrap:wrap;align-items:center;margin-bottom:1rem">
        <input type="text" id="tableSearch" placeholder="🔍 Search client or policy…"
               style="border:1.5px solid var(--border);border-radius:8px;padding:0.6rem 1rem;
                      font-family:'Sora',sans-serif;font-size:0.82rem;width:260px;outline:none"
               oninput="filterTable(this.value)">
        <div class="form-group" style="flex:0 0 auto;min-width:0">
          <select id="bucketFilter" onchange="filterTable(document.getElementById('tableSearch').value)"
                  style="border:1.5px solid var(--border);border-radius:8px;padding:0.55rem 0.8rem;font-family:'Sora',sans-serif;font-size:0.82rem;outline:none">
            <option value="">All Buckets</option>
            <option value="preventive">Preventive</option>
            <option value="referral">Referral</option>
            <option value="stp">STP</option>
          </select>
        </div>
        <div class="form-group" style="flex:0 0 auto;min-width:0">
          <select id="riskFilter" onchange="filterTable(document.getElementById('tableSearch').value)"
                  style="border:1.5px solid var(--border);border-radius:8px;padding:0.55rem 0.8rem;font-family:'Sora',sans-serif;font-size:0.82rem;outline:none">
            <option value="">All Risk Levels</option>
            <option value="Very High">Very High</option>
            <option value="High">High</option>
            <option value="Medium-High">Medium-High</option>
            <option value="Medium">Medium</option>
            <option value="Low-Medium">Low-Medium</option>
            <option value="Low">Low</option>
          </select>
        </div>
        <div class="form-group" style="flex:0 0 auto;min-width:0">
          <select id="uqFilter" onchange="filterTable(document.getElementById('tableSearch').value)"
                  style="border:1.5px solid var(--border);border-radius:8px;padding:0.55rem 0.8rem;font-family:'Sora',sans-serif;font-size:0.82rem;outline:none">
            <option value="">All Quotes</option>
            <option value="under">Under-Quoted Only</option>
            <option value="over">Over-Quoted Only</option>
          </select>
        </div>
        <span id="tableCount" style="font-size:0.78rem;color:var(--muted)"></span>
      </div>

      <div class="table-wrap">
        <table id="quotationTable">
          <thead id="tableHead"></thead>
          <tbody id="tableBody"></tbody>
        </table>
      </div>
      <div style="margin-top:1rem;display:flex;gap:0.75rem">
        <button class="btn btn-outline" onclick="downloadCSV()">⬇️ Download CSV</button>
      </div>
    </div>

    <!-- ══════════ TAB: AI SUMMARY ══════════ -->
    <div class="tab-content" id="tab-summary">
      <div class="section-header"><span class="section-icon">🤖</span><h2>AI Executive Summary</h2></div>
      <p style="font-size:0.82rem;color:var(--muted);margin-bottom:1rem">
        Structured for Sales Leadership &amp; Underwriting Directors · Zurich Kotak General Insurance India
      </p>
      <div style="margin-bottom:1.2rem;display:flex;align-items:center;gap:1rem;flex-wrap:wrap">
        <button class="btn btn-primary" id="summaryBtn" onclick="generateSummary()">
          ✨ Generate Executive Summary
        </button>
        <span style="font-size:0.78rem;color:var(--muted)">
          Provide Anthropic API key above for AI generation; falls back to rule-based summary otherwise.
        </span>
      </div>
      <div id="execContainer" class="hidden"></div>
    </div>

  </div><!-- /dashboard -->
</div><!-- /main -->

<script>
// ═══════════════════════════════════════════════════════════════════════════
// STATE
// ═══════════════════════════════════════════════════════════════════════════
let uploadedFiles = {};
let pipelineData  = null;
let uploadId      = null;
let tableData     = [];
let tableSort     = { col: null, dir: 'asc' };
let anomSort      = { col: 'loss_ratio', dir: 'desc' };

const REQUIRED = [
  'hakathon_LR.xlsx','Claims_dump_Preventive.xlsx','Enrollment_Preventive.xlsx',
  'Claim_dump_Referral.xlsx','Enrollment_Referal.xlsx','Claim_dump_STP.xlsx','Enrollment_STP.xlsx',
];
let charts = {};

// ═══════════════════════════════════════════════════════════════════════════
// FILE HANDLING
// ═══════════════════════════════════════════════════════════════════════════
function handleFiles(files) {
  Array.from(files).forEach(f => { uploadedFiles[f.name] = f; });
  updateFileTags(); checkReady();
}
function updateFileTags() {
  REQUIRED.forEach(name => {
    const tag = document.querySelector(`.file-tag[data-file="${name}"]`);
    if (tag && uploadedFiles[name]) { tag.classList.add('uploaded'); tag.textContent = '✓ ' + name; }
  });
}
function checkReady() {
  const ready = REQUIRED.every(n => uploadedFiles[n]);
  document.getElementById('runBtn').disabled = !ready;
}
const dropZone = document.getElementById('dropZone');
dropZone.addEventListener('dragover',  e => { e.preventDefault(); dropZone.classList.add('dragover'); });
dropZone.addEventListener('dragleave', ()  => dropZone.classList.remove('dragover'));
dropZone.addEventListener('drop', e => {
  e.preventDefault(); dropZone.classList.remove('dragover'); handleFiles(e.dataTransfer.files);
});

// ═══════════════════════════════════════════════════════════════════════════
// PIPELINE
// ═══════════════════════════════════════════════════════════════════════════
async function runPipeline() {
  const btn = document.getElementById('runBtn');
  btn.disabled = true; btn.innerHTML = '<span class="spinner"></span> Running…';
  document.getElementById('progressWrap').classList.remove('hidden');
  document.getElementById('statusLog').classList.remove('hidden');
  setProgress(5, '📂 Uploading files…');
  const formData = new FormData();
  REQUIRED.forEach(name => formData.append('files', uploadedFiles[name], name));
  try {
    const upResp = await fetch('/api/upload', { method:'POST', body:formData });
    const upJson = await upResp.json();
    if (!upJson.success) throw new Error(upJson.error);
    uploadId = upJson.upload_id;
    setProgress(25, '📊 Loading & validating datasets…');
    await sleep(400);
    setProgress(45, '🔍 Building RAG context…');
    const runResp = await fetch('/api/run-pipeline', {
      method:'POST', headers:{'Content-Type':'application/json'},
      body: JSON.stringify({ upload_id: uploadId }),
    });
    const runJson = await runResp.json();
    if (!runJson.success) throw new Error(runJson.error);
    setProgress(80, '🤖 Generating risk assessments…');
    await sleep(300);
    setProgress(95, '📈 Building dashboard dataset…');
    await sleep(200);
    setProgress(100, '✅ Analysis complete!');
    pipelineData = runJson.data;
    tableData = pipelineData.quotation;
    renderDashboard(pipelineData);
    document.getElementById('dashboard').classList.remove('hidden');
  } catch(err) {
    setProgress(0, '❌ Error: ' + err.message);
    btn.disabled = false; btn.innerHTML = '▶ Run Analysis';
  }
}
function setProgress(pct, msg) {
  document.getElementById('progressBar').style.width = pct + '%';
  const log = document.getElementById('statusLog');
  log.innerHTML += `<div>> ${msg}</div>`; log.scrollTop = log.scrollHeight;
}
function sleep(ms) { return new Promise(r => setTimeout(r, ms)); }

// ═══════════════════════════════════════════════════════════════════════════
// RENDER DASHBOARD
// ═══════════════════════════════════════════════════════════════════════════
function renderDashboard(data) {
  renderKPIs(data);
  renderPortfolioCharts(data);
  populateClientSelect(data);
  renderPremiumCharts(data);
  renderAnomalyTable();
  renderPreventive(data);
  renderTable(data);
}

// ── KPIs ──────────────────────────────────────────────────────────────────
function renderKPIs(data) {
  const q = data.quotation, d = data.dashboard;
  const avgLR      = q.reduce((s,r)=>s+(r.loss_ratio||0),0) / q.length;
  const totalRec   = q.reduce((s,r)=>s+(r.Recommended_Renewal_Premium||0),0);
  const underQuote = q.filter(r=>r.Under_Quote_Risk).length;
  const anomalies  = d.filter(r=>r.anomaly_flag).length;
  const totalSav   = d.reduce((s,r)=>s+(r.estimated_savings||0),0);
  document.getElementById('kpiGrid').innerHTML = [
    { label:'Total Policies',     value: q.length,                             sub:'In portfolio',           color:'#1A4A7A' },
    { label:'Avg Loss Ratio',     value: (avgLR*100).toFixed(1)+'%',           sub:'Portfolio weighted',     color: avgLR>1?'#E74C3C':'#27AE60' },
    { label:'Rec. Premium Σ',     value: '₹'+(totalRec/1e7).toFixed(2)+'Cr',  sub:'AI-recommended total',   color:'#F39C12' },
    { label:'Under-Quote Risk',   value: underQuote,                           sub:'Policies needing fix',   color:'#C0392B' },
    { label:'Anomalies Flagged',  value: anomalies,                            sub:'Clinical review needed', color:'#8E44AD' },
    { label:'Preventive Savings', value: '₹'+(totalSav/1e7).toFixed(2)+'Cr',  sub:'12-month claim saving',  color:'#27AE60' },
  ].map(k=>`
    <div class="kpi-card" style="border-top-color:${k.color}">
      <div class="kpi-label">${k.label}</div>
      <div class="kpi-value">${k.value}</div>
      <div class="kpi-sub">${k.sub}</div>
    </div>`).join('');
}

// ═══════════════════════════════════════════════════════════════════════════
// TAB 1: PORTFOLIO
// ═══════════════════════════════════════════════════════════════════════════
function setPortfolioView(mode, btn) {
  document.querySelectorAll('.view-toggle button').forEach(b=>b.classList.remove('active'));
  btn.classList.add('active');
  document.getElementById('portfolioAllView').classList.toggle('hidden', mode==='client');
  document.getElementById('portfolioClientView').classList.toggle('hidden', mode==='all');
}

function renderPortfolioCharts(data) {
  const q = data.quotation;
  // Bucket donut
  const buckets = {};
  q.forEach(r=>{ const b=r.rule_bucket||'unknown'; buckets[b]=(buckets[b]||0)+1; });
  const bColors = { preventive:'#E74C3C', referral:'#F39C12', stp:'#27AE60', unknown:'#95A5A6' };
  destroyChart('bucketChart');
  charts.bucketChart = new Chart(document.getElementById('bucketChart'), {
    type:'doughnut',
    data:{ labels:Object.keys(buckets), datasets:[{ data:Object.values(buckets),
      backgroundColor:Object.keys(buckets).map(k=>bColors[k]||'#BDC3C7'), borderWidth:3, borderColor:'#fff' }]},
    options:{ plugins:{ legend:{ position:'bottom', labels:{ font:{ family:'Sora', size:11 } } } } }
  });
  // Risk bar
  const riskOrder = ['Very High','High','Medium-High','Medium','Low-Medium','Low'];
  const riskColors = {'Very High':'#C0392B','High':'#E67E22','Medium-High':'#F1C40F','Medium':'#3498DB','Low-Medium':'#1ABC9C','Low':'#27AE60'};
  const risks = {};
  q.forEach(r=>{ const rc=r.Risk_Category||'Unknown'; risks[rc]=(risks[rc]||0)+1; });
  const rl = riskOrder.filter(k=>risks[k]);
  destroyChart('riskChart');
  charts.riskChart = new Chart(document.getElementById('riskChart'), {
    type:'bar',
    data:{ labels:rl, datasets:[{ data:rl.map(k=>risks[k]), backgroundColor:rl.map(k=>riskColors[k]), borderRadius:6 }]},
    options:{ plugins:{legend:{display:false}}, scales:{y:{beginAtZero:true, ticks:{font:{family:'Space Mono',size:10}}}}, indexAxis:'y' }
  });
  // LR bar
  const lrS = [...q].sort((a,b)=>(b.loss_ratio||0)-(a.loss_ratio||0));
  destroyChart('lrChart');
  charts.lrChart = new Chart(document.getElementById('lrChart'), {
    type:'bar',
    data:{ labels:lrS.map(r=>r.customer_name||r.policy_no),
      datasets:[{ data:lrS.map(r=>r.loss_ratio||0),
        backgroundColor:lrS.map(r=>r.loss_ratio>1.2?'#C0392B':r.loss_ratio>1?'#E67E22':r.loss_ratio>0.75?'#F1C40F':'#27AE60'), borderRadius:4 }]},
    options:{ plugins:{legend:{display:false}},
      scales:{ y:{beginAtZero:true, ticks:{callback:v=>(v*100).toFixed(0)+'%',font:{family:'Space Mono',size:10}}}, x:{ticks:{maxRotation:45,font:{size:9}}} } }
  });
  // Burn Cost vs Preventive Cost (all policies)
  const d = data.dashboard;
  const bcPairs = d.filter(r=>r.predicted_cost_without_preventive && r.predicted_cost_with_preventive)
                   .sort((a,b)=>b.predicted_cost_without_preventive - a.predicted_cost_without_preventive);
  destroyChart('burnVsPreventChart');
  charts.burnVsPreventChart = new Chart(document.getElementById('burnVsPreventChart'), {
    type:'bar',
    data:{
      labels: bcPairs.map(r=>r.customer_name||r.policy_no),
      datasets:[
        { label:'🔴 Burn Cost (No Preventive)',      data:bcPairs.map(r=>r.predicted_cost_without_preventive||0), backgroundColor:'rgba(231,76,60,0.8)', borderRadius:4 },
        { label:'🟢 Projected Cost (With Preventive)',data:bcPairs.map(r=>r.predicted_cost_with_preventive||0),    backgroundColor:'rgba(39,174,96,0.8)',  borderRadius:4 },
      ]
    },
    options:{ plugins:{legend:{position:'top'}},
      scales:{ x:{ticks:{maxRotation:45,font:{size:9}}}, y:{ticks:{callback:v=>'₹'+(v/1e5).toFixed(0)+'L'}} } }
  });
}

// Populate client dropdown
function populateClientSelect(data) {
  const sel = document.getElementById('clientSelect');
  const clients = [...new Set(data.quotation.map(r=>r.customer_name||r.policy_no))].sort();
  sel.innerHTML = '<option value="">— choose a client —</option>' +
    clients.map(c=>`<option value="${c}">${c}</option>`).join('');
}

// Render individual client detail
function renderClientDetail() {
  const name = document.getElementById('clientSelect').value;
  if (!name) { document.getElementById('clientDetailPanel').innerHTML = ''; return; }
  const qRow = pipelineData.quotation.find(r=>r.customer_name===name || r.policy_no===name) || {};
  const dRow = pipelineData.dashboard.find(r=>r.customer_name===name || r.policy_no===name) || {};

  const lr         = qRow.loss_ratio || 0;
  const bcNo       = dRow.predicted_cost_without_preventive || 0;
  const bcYes      = dRow.predicted_cost_with_preventive    || 0;
  const savings    = dRow.estimated_savings || 0;
  const recPrem    = qRow.Recommended_Renewal_Premium || 0;
  const currPrem   = qRow.renewal_premium || 0;
  const riskCat    = qRow.Risk_Category || '—';
  const bucket     = qRow.rule_bucket   || '—';
  const aiRemark   = qRow.AI_Remark     || '';
  const prevRec    = dRow.preventive_recommendation || '';

  const metrics = [
    { label:'Policy No',          value: qRow.policy_no||'—' },
    { label:'Loss Ratio',         value: (lr*100).toFixed(1)+'%' },
    { label:'Risk Category',      value: riskCat },
    { label:'Rule Bucket',        value: bucket.toUpperCase() },
    { label:'Current Premium',    value: '₹'+fmtN(currPrem) },
    { label:'Recommended Premium',value: '₹'+fmtN(recPrem) },
  ];

  const canvasId = 'clientBurnChart_' + Date.now();
  document.getElementById('clientDetailPanel').innerHTML = `
    <div class="client-detail">
      <div class="client-detail-name">${name}</div>
      <div class="client-metrics">
        ${metrics.map(m=>`<div class="client-metric"><div class="cm-label">${m.label}</div><div class="cm-value">${m.value}</div></div>`).join('')}
      </div>
      ${bcNo>0 ? `
      <div style="display:grid;grid-template-columns:1fr 1fr;gap:1.5rem;margin-top:1rem">
        <div>
          <div style="font-size:0.82rem;font-weight:700;color:var(--navy);margin-bottom:0.7rem">
            🔴 Burn Cost vs 🟢 Preventive Cost
          </div>
          <div style="font-size:0.72rem;color:var(--muted);margin-bottom:0.7rem">
            Projected claim cost comparison for ${name}
          </div>
          <canvas id="${canvasId}" height="260"></canvas>
        </div>
        <div style="display:flex;flex-direction:column;gap:0.8rem;justify-content:center">
          <div class="kpi-card" style="border-top-color:#E74C3C">
            <div class="kpi-label">🔴 Burn Cost (No Preventive)</div>
            <div class="kpi-value" style="font-size:1.1rem">₹${fmtN(bcNo)}</div>
            <div class="kpi-sub">Projected 12-month claim cost</div>
          </div>
          <div class="kpi-card" style="border-top-color:#27AE60">
            <div class="kpi-label">🟢 Projected Cost (With Preventive)</div>
            <div class="kpi-value" style="font-size:1.1rem">₹${fmtN(bcYes)}</div>
            <div class="kpi-sub">After preventive programme</div>
          </div>
          <div class="kpi-card" style="border-top-color:#1A4A7A">
            <div class="kpi-label">💰 Estimated Claim Savings</div>
            <div class="kpi-value" style="font-size:1.1rem">₹${fmtN(savings)}</div>
            <div class="kpi-sub">${bcNo>0?(savings/bcNo*100).toFixed(1)+'% reduction':'—'}</div>
          </div>
        </div>
      </div>` : ''}
      ${aiRemark ? `<div style="background:#F0F5FF;border-left:3px solid var(--blue);border-radius:6px;padding:0.8rem 1rem;margin-top:1rem;font-size:0.82rem;color:var(--navy);line-height:1.6"><strong>🤖 AI Remark:</strong> ${aiRemark}</div>` : ''}
      ${prevRec ? `<div style="background:#F0FDF4;border-left:3px solid #27AE60;border-radius:6px;padding:0.8rem 1rem;margin-top:0.8rem;font-size:0.82rem;color:#1A4A1A;line-height:1.6"><strong>🌿 Preventive Recommendation:</strong> ${prevRec}</div>` : ''}
    </div>`;

  if (bcNo > 0) {
    setTimeout(()=>{
      const canvas = document.getElementById(canvasId);
      if (!canvas) return;
      new Chart(canvas, {
        type:'bar',
        data:{
          labels:['Burn Cost\n(No Preventive)','Projected Cost\n(With Preventive)'],
          datasets:[{ data:[bcNo, bcYes],
            backgroundColor:['rgba(231,76,60,0.85)','rgba(39,174,96,0.85)'],
            borderRadius:6 }]
        },
        options:{
          plugins:{ legend:{display:false},
            tooltip:{ callbacks:{ label: ctx => '₹'+fmtN(ctx.raw) } } },
          scales:{ y:{ beginAtZero:true, ticks:{ callback:v=>'₹'+(v/1e5).toFixed(0)+'L' } } }
        }
      });
    }, 100);
  }
}

// ═══════════════════════════════════════════════════════════════════════════
// TAB 2: PREMIUM  — with AI explanation on hover
// ═══════════════════════════════════════════════════════════════════════════

// Build per-policy AI explanation text
function buildPremiumExplanation(row, type) {
  const lr     = row.loss_ratio || 0;
  const rec    = row.Recommended_Renewal_Premium || 0;
  const curr   = row.renewal_premium || 0;
  const delta  = row.Premium_Delta || (rec - curr);
  const pct    = curr > 0 ? Math.abs(delta/curr*100).toFixed(1) : '—';
  const risk   = row.Risk_Category || 'Medium';
  const bucket = (row.rule_bucket || 'stp').toUpperCase();
  const under  = row.Under_Quote_Risk;
  const over   = row.Over_Quote_Risk;
  const bc     = row.renewal_burn_cost_per_life || 0;
  const lives  = row.renewal_lives || row.lives_start || 1;
  const dir    = delta >= 0 ? 'increase' : 'decrease';
  const loading= delta >= 0 ? 'upward loading' : 'retention discount';
  const qFlag  = under ? '⚠️ Under-quoting risk — corrective loading is mandatory.'
               : over  ? 'ℹ️ Over-quoted — competitive discount is viable.'
               : '✅ Premium within acceptable actuarial range.';

  if (type === 'comparison') {
    return [
      `Client: ${row.customer_name || row.policy_no}`,
      `Step 1 — Loss Ratio: ${(lr*100).toFixed(1)}% → Bucket: ${bucket} → Risk: ${risk}`,
      `Step 2 — Burn Cost Anchor: ₹${fmtN(bc)}/life × ${fmtN(lives)} lives`,
      `Step 3 — Loading Factor: ${risk} risk triggered ${loading}`,
      `Step 4 — Recommendation: ₹${fmtN(rec)} (${pct}% ${dir} vs current ₹${fmtN(curr)})`,
      qFlag,
      `Net Δ: ₹${fmtN(Math.abs(delta))} — integrates 3-yr trend, IBNR, demographic risk scoring`,
    ].join('\n');
  } else {
    return [
      `Client: ${row.customer_name || row.policy_no}`,
      `Delta = AI Recommended ₹${fmtN(rec)} minus Current ₹${fmtN(curr)}`,
      `= ₹${fmtN(Math.abs(delta))} ${dir} (${pct}%)`,
      `Driven by: LR ${(lr*100).toFixed(1)}%, Risk: ${risk}, Bucket: ${bucket}`,
      `Positive delta → existing quote insufficient to cover projected claims.`,
      `Negative delta → pricing headroom exists for competitive retention discount.`,
      qFlag,
    ].join('\n');
  }
}

let premiumChartRows = [];   // store top-15 rows for tooltip lookup
let deltaChartRows   = [];   // store all-policy rows for tooltip lookup

function renderPremiumCharts(data) {
  const top15 = [...data.quotation].sort((a,b)=>(b.renewal_premium||0)-(a.renewal_premium||0)).slice(0,15);
  premiumChartRows = top15;
  const labels15 = top15.map(r=>r.customer_name||r.policy_no);

  destroyChart('premiumChart');
  charts.premiumChart = new Chart(document.getElementById('premiumChart'), {
    type:'bar',
    data:{
      labels: labels15,
      datasets:[
        { label:'Current Premium', data:top15.map(r=>r.renewal_premium||0), backgroundColor:'#4A90D9', borderRadius:4 },
        { label:'AI Recommended',  data:top15.map(r=>r.Recommended_Renewal_Premium||0), backgroundColor:'#E74C3C', borderRadius:4 },
      ]
    },
    options:{
      plugins:{ legend:{position:'top'}, tooltip:{enabled:false} },
      scales:{ x:{ticks:{maxRotation:45,font:{size:9}}}, y:{ticks:{callback:v=>'₹'+(v/1e5).toFixed(0)+'L'}} }
    }
  });

  const allQ = [...data.quotation].sort((a,b)=>(b.Premium_Delta||0)-(a.Premium_Delta||0));
  deltaChartRows = allQ;

  destroyChart('deltaChart');
  charts.deltaChart = new Chart(document.getElementById('deltaChart'), {
    type:'bar',
    data:{
      labels: allQ.map(r=>r.customer_name||r.policy_no),
      datasets:[{ label:'Premium Delta', data:allQ.map(r=>r.Premium_Delta||0),
        backgroundColor:allQ.map(r=>(r.Premium_Delta||0)>0?'#E74C3C':'#27AE60'), borderRadius:4 }]
    },
    options:{
      plugins:{ legend:{display:false}, tooltip:{enabled:false} },
      scales:{ x:{ticks:{maxRotation:45,font:{size:9}}}, y:{ticks:{callback:v=>'₹'+(v/1e5).toFixed(0)+'L'}} }
    }
  });
}

function showPremiumTooltip(event, chartId) {
  const chart = charts[chartId];
  if (!chart) return;
  const pts = chart.getElementsAtEventForMode(event, 'index', {intersect:false}, false);
  if (!pts.length) { hideTooltip(); return; }
  const idx   = pts[0].index;
  const rows  = chartId === 'premiumChart' ? premiumChartRows : deltaChartRows;
  const type  = chartId === 'premiumChart' ? 'comparison' : 'delta';
  const row   = rows[idx];
  if (!row) { hideTooltip(); return; }
  const text  = buildPremiumExplanation(row, type);
  const tt    = document.getElementById('aiTooltip');
  document.getElementById('aiTooltipTitle').textContent = '🤖 AI Premium Reasoning — ' + (row.customer_name||row.policy_no);
  document.getElementById('aiTooltipBody').innerHTML = text.split('\n').map(l=>`<div style="margin-bottom:3px">${l}</div>`).join('');
  tt.classList.add('visible');
  const rect = event.target.getBoundingClientRect();
  let left = event.clientX - rect.left + 16;
  let top  = event.clientY - rect.top  + 16;
  if (left + 370 > rect.width) left = Math.max(0, rect.width - 380);
  tt.style.left = left + 'px';
  tt.style.top  = top  + 'px';
  tt.style.position = 'absolute';
  // position relative to chart card
  event.target.closest('.chart-card').style.position = 'relative';
  event.target.closest('.chart-card').appendChild(tt);
}
function hideTooltip() { document.getElementById('aiTooltip').classList.remove('visible'); }

// ═══════════════════════════════════════════════════════════════════════════
// TAB 3: ANOMALIES — sortable + enriched columns
// ═══════════════════════════════════════════════════════════════════════════
function interventionModel(row) {
  const bucket = (row.rule_bucket||'stp').toLowerCase();
  const lr     = row.loss_ratio || 0;
  if (bucket==='preventive' || lr>1.2)
    return '<span class="badge badge-red">🔴 Clinical Review + Wellness</span>';
  if (bucket==='referral' || lr>1.0)
    return '<span class="badge badge-orange">🟡 Disease Mgmt Referral + Audit</span>';
  return '<span class="badge badge-green">🟢 Enhanced Monitoring</span>';
}

function setAnomSort(col) {
  if (anomSort.col === col) {
    anomSort.dir = anomSort.dir==='asc'?'desc':'asc';
  } else {
    anomSort.col = col; anomSort.dir = 'desc';
  }
  document.getElementById('anomSortCol').value = col;
  document.getElementById('anomSortDir').value = anomSort.dir;
  renderAnomalyTable();
}

function renderAnomalyTable() {
  if (!pipelineData) return;
  const sortCol = document.getElementById('anomSortCol')?.value || 'loss_ratio';
  const sortDir = document.getElementById('anomSortDir')?.value || 'desc';
  anomSort = { col: sortCol, dir: sortDir };

  // Merge quotation data for customer_name and lives
  const qMap = {};
  pipelineData.quotation.forEach(r=>{ qMap[r.policy_no] = r; });

  let anoms = pipelineData.dashboard
    .filter(r=>r.anomaly_flag)
    .map(r=>{
      const q = qMap[r.policy_no] || {};
      return { ...r,
        customer_name: r.customer_name || q.customer_name || r.policy_no,
        Risk_Category: r.Risk_Category || q.Risk_Category || '—',
        renewal_lives: q.renewal_lives || q.lives_start   || q.avg_lives || 0,
        anomaly_cost:  r.incurred_claims || r.predicted_cost_without_preventive || 0,
      };
    });

  // Sort
  anoms.sort((a,b)=>{
    let av, bv;
    if (sortCol==='lives')      { av=a.renewal_lives||0;                      bv=b.renewal_lives||0; }
    else if (sortCol==='cost')  { av=a.anomaly_cost||0;                       bv=b.anomaly_cost||0; }
    else                        { av=a[sortCol]||0;                           bv=b[sortCol]||0; }
    if (typeof av==='string')   return sortDir==='asc'?av.localeCompare(bv):bv.localeCompare(av);
    return sortDir==='asc'?av-bv:bv-av;
  });

  document.getElementById('anomCountBadge').textContent = `${anoms.length} anomalous ${anoms.length===1?'policy':'policies'} found`;

  // Update sort-icon classes on headers
  document.querySelectorAll('#anomalyTable thead th').forEach(th=>{
    th.classList.remove('sort-asc','sort-desc');
    const onclick = th.getAttribute('onclick');
    if (onclick) {
      const m = onclick.match(/'([^']+)'/);
      if (m && m[1]===sortCol) th.classList.add(sortDir==='asc'?'sort-asc':'sort-desc');
    }
  });

  const tbody = document.getElementById('anomalyTableBody');
  if (!anoms.length) {
    tbody.innerHTML = `<tr><td colspan="9" style="text-align:center;padding:2rem;color:var(--muted)">✅ No anomalies detected.</td></tr>`;
    return;
  }

  tbody.innerHTML = anoms.map(r=>{
    const savings    = r.estimated_savings || 0;
    const bcNo       = r.anomaly_cost;
    const savingsPct = bcNo>0 ? ' ('+( savings/bcNo*100).toFixed(1)+'% reduction)' : '';
    const savingsStr = savings>0 ? '₹'+fmtN(savings)+savingsPct : 'Pending analysis';
    const reasons    = Array.isArray(r.anomaly_reasons)
                       ? r.anomaly_reasons.join(' · ')
                       : (r.anomaly_reasons || r.trend_insight || 'High loss ratio');
    return `<tr>
      <td style="font-weight:600">${r.customer_name||'—'}</td>
      <td style="font-family:'Space Mono',monospace;font-size:0.73rem">${r.policy_no}</td>
      <td>${bucketBadge(r.rule_bucket)}</td>
      <td style="font-family:'Space Mono',monospace">${r.loss_ratio?(r.loss_ratio*100).toFixed(1)+'%':'—'}</td>
      <td>${interventionModel(r)}</td>
      <td style="text-align:right;font-family:'Space Mono',monospace">${r.renewal_lives?fmtN(r.renewal_lives):'—'}</td>
      <td style="text-align:right;font-family:'Space Mono',monospace">${bcNo?'₹'+fmtN(bcNo):'—'}</td>
      <td style="text-align:right;font-family:'Space Mono',monospace;color:${savings>0?'#27AE60':'var(--muted)'}">${savingsStr}</td>
      <td style="font-size:0.73rem;color:#7D1A1A;max-width:240px;white-space:normal">${reasons}</td>
    </tr>`;
  }).join('');
}

// ═══════════════════════════════════════════════════════════════════════════
// TAB 4: PREVENTIVE ROI
// ═══════════════════════════════════════════════════════════════════════════
function renderPreventive(data) {
  const d   = data.dashboard;
  const q   = data.quotation;
  const tw  = d.reduce((s,r)=>s+(r.predicted_cost_without_preventive||0),0);
  const twp = d.reduce((s,r)=>s+(r.predicted_cost_with_preventive||0),0);
  const ts  = d.reduce((s,r)=>s+(r.estimated_savings||0),0);

  document.getElementById('prevKpis').innerHTML = [
    { label:'🔴 Claim Cost WITHOUT Preventive', value:'₹'+(tw/1e7).toFixed(2)+'Cr',
      sub:'Projected 12-month CLAIM expenditure (not premium)', color:'#E74C3C' },
    { label:'🟢 Claim Cost WITH Preventive',    value:'₹'+(twp/1e7).toFixed(2)+'Cr',
      sub:'After preventive programme interventions',           color:'#27AE60' },
    { label:'💰 Estimated Claim Savings',       value:'₹'+(ts/1e7).toFixed(2)+'Cr',
      sub:(ts/tw*100).toFixed(1)+'% reduction in claim costs',  color:'#1A4A7A' },
  ].map(k=>`<div class="kpi-card" style="border-top-color:${k.color}">
    <div class="kpi-label">${k.label}</div><div class="kpi-value">${k.value}</div><div class="kpi-sub">${k.sub}</div>
  </div>`).join('');

  // Savings chart — top 10
  const top10 = [...d].filter(r=>r.estimated_savings>0)
                      .sort((a,b)=>b.estimated_savings-a.estimated_savings).slice(0,10);
  // Merge customer_name from q if missing
  const qMap = {}; q.forEach(r=>qMap[r.policy_no]=r);
  top10.forEach(r=>{ if (!r.customer_name) r.customer_name = qMap[r.policy_no]?.customer_name || r.policy_no; });

  destroyChart('savingsChart');
  charts.savingsChart = new Chart(document.getElementById('savingsChart'), {
    type:'bar',
    data:{
      labels: top10.map(r=>r.customer_name||r.policy_no),
      datasets:[
        { label:'🔴 Claim Cost Without Preventive', data:top10.map(r=>r.predicted_cost_without_preventive||0), backgroundColor:'rgba(231,76,60,0.8)', borderRadius:4 },
        { label:'🟢 Claim Cost With Preventive',    data:top10.map(r=>r.predicted_cost_with_preventive||0),    backgroundColor:'rgba(39,174,96,0.8)',  borderRadius:4 },
      ]
    },
    options:{
      plugins:{ legend:{position:'top'}, tooltip:{ callbacks:{ label: ctx=>'₹'+fmtN(ctx.raw)+' (Claim Cost)' } } },
      scales:{ x:{ticks:{maxRotation:35,font:{size:9}}}, y:{ticks:{callback:v=>'₹'+(v/1e5).toFixed(0)+'L'}} }
    }
  });

  // Client ROI on Premium chart
  const roiData = d.filter(r=>r.estimated_savings>0).map(r=>{
    const qr = qMap[r.policy_no] || {};
    const prem = qr.renewal_premium || 0;
    return { name: r.customer_name || qr.customer_name || r.policy_no, roi: prem>0?(r.estimated_savings/prem*100):0 };
  }).sort((a,b)=>b.roi-a.roi);

  destroyChart('roiChart');
  charts.roiChart = new Chart(document.getElementById('roiChart'), {
    type:'bar',
    data:{
      labels: roiData.map(r=>r.name),
      datasets:[{ label:'Client ROI on Premium (%)', data:roiData.map(r=>r.roi),
        backgroundColor: roiData.map(r=>r.roi>50?'#27AE60':r.roi>20?'#F39C12':'#4A90D9'), borderRadius:4 }]
    },
    options:{
      plugins:{ legend:{display:false},
        tooltip:{ callbacks:{ label: ctx => `ROI: ${ctx.raw.toFixed(1)}% of renewal premium` } } },
      scales:{ x:{ticks:{maxRotation:45,font:{size:9}}}, y:{ticks:{callback:v=>v.toFixed(0)+'%'}} }
    }
  });
}

// ═══════════════════════════════════════════════════════════════════════════
// TAB 5: QUOTATION TABLE — sortable headers + AI explanation column
// ═══════════════════════════════════════════════════════════════════════════
function buildQuotationExplanation(row) {
  const lr    = row.loss_ratio || 0;
  const lrIBNR= row.lr_with_ibnr || lr;
  const bc    = row.renewal_burn_cost_per_life || 0;
  const lives = row.renewal_lives || row.lives_start || 1;
  const curr  = row.renewal_premium || 0;
  const rec   = row.Recommended_Renewal_Premium || curr;
  const delta = row.Premium_Delta || (rec - curr);
  const pct   = curr>0 ? Math.abs(delta/curr*100).toFixed(1) : '—';
  const risk  = row.Risk_Category || 'Medium';
  const bucket= (row.rule_bucket||'stp').toUpperCase();
  const score = row.Risk_Score || 50;
  const under = row.Under_Quote_Risk;
  const over  = row.Over_Quote_Risk;
  const dir   = delta>=0?'increase':'decrease';
  const qFlag = under ? '⚠️ UNDER-QUOTE: Corrective loading is actuarially mandatory.'
              : over  ? 'ℹ️ OVER-QUOTE: Competitive discount is viable.'
              : '✅ Premium within acceptable actuarial range.';
  return [
    `Step 1 — LR: ${(lr*100).toFixed(1)}% (IBNR-adj: ${(lrIBNR*100).toFixed(1)}%) → Bucket: ${bucket} → Risk Score: ${score}/100 → Category: ${risk}`,
    `Step 2 — Burn Cost Anchor: ₹${fmtN(bc)}/life × ${fmtN(lives)} lives`,
    `Step 3 — Loading: ${risk} risk → ${delta>=0?'upward loading':'retention discount'} applied`,
    `Step 4 — Recommendation: ₹${fmtN(rec)} = ₹${fmtN(Math.abs(delta))} (${pct}%) ${dir} vs current ₹${fmtN(curr)}`,
    `Step 5 — Validation: ${qFlag}`,
    `Methodology: Integrates 3-year LR trend, IBNR reserve, burn cost modelling, demographic risk profiling.`,
  ].join(' | ');
}

const TABLE_COLS = [
  { key:'policy_no',                    label:'Policy No',         sortable:true },
  { key:'customer_name',                label:'Client',            sortable:true },
  { key:'rule_bucket',                  label:'Bucket',            sortable:true },
  { key:'loss_ratio',                   label:'Loss Ratio',        sortable:true },
  { key:'renewal_premium',              label:'Current Premium',   sortable:true },
  { key:'Recommended_Renewal_Premium',  label:'Rec. Premium',      sortable:true },
  { key:'Premium_Delta',                label:'Delta (₹)',         sortable:true },
  { key:'Premium_Delta_Pct',            label:'Delta %',           sortable:true },
  { key:'Risk_Score',                   label:'Risk Score',        sortable:true },
  { key:'Risk_Category',                label:'Risk Category',     sortable:true },
  { key:'Under_Quote_Risk',             label:'Under-Quote',       sortable:false },
  { key:'Over_Quote_Risk',              label:'Over-Quote',        sortable:false },
  { key:'_ai_explanation',              label:'AI Quotation Explanation', sortable:false },
];

function renderTable(data) {
  const avail = TABLE_COLS.filter(c=>c.key==='_ai_explanation' || (data.quotation.length && c.key in data.quotation[0]));
  const headHtml = '<tr>' + avail.map(c=>`
    <th ${c.sortable?`onclick="sortTable('${c.key}',this)" style="cursor:pointer"`:''}
        class="${tableSort.col===c.key?(tableSort.dir==='asc'?'sort-asc':'sort-desc'):''}">
      ${c.label}${c.sortable?'<span class="sort-icon"></span>':''}
    </th>`).join('') + '</tr>';
  document.getElementById('tableHead').innerHTML = headHtml;
  renderTableRows(data.quotation, avail.map(c=>c.key));
  document.getElementById('tableCount').textContent = `${data.quotation.length} policies`;
}

function sortTable(col, thEl) {
  if (tableSort.col === col) {
    tableSort.dir = tableSort.dir==='asc'?'desc':'asc';
  } else {
    tableSort.col = col; tableSort.dir = 'desc';
  }
  // reset all header classes
  document.querySelectorAll('#tableHead th').forEach(th=>th.classList.remove('sort-asc','sort-desc'));
  thEl.classList.add(tableSort.dir==='asc'?'sort-asc':'sort-desc');
  filterTable(document.getElementById('tableSearch').value);
}

function renderTableRows(rows, cols) {
  const riskBadge = rc => {
    const m = {'Very High':'badge-red','High':'badge-orange','Medium-High':'badge-yellow','Medium':'badge-blue','Low-Medium':'badge-teal','Low':'badge-green'};
    return `<span class="badge ${m[rc]||'badge-blue'}">${rc||'—'}</span>`;
  };
  document.getElementById('tableBody').innerHTML = rows.map(r=>`<tr>${
    cols.map(c=>{
      if (c==='_ai_explanation') {
        const exp = buildQuotationExplanation(r);
        const short = exp.substring(0,60)+'…';
        return `<td class="ai-exp-cell" onclick="this.classList.toggle('open')">
          <div class="ai-exp-short">🤖 ${short}</div>
          <div class="ai-exp-full">${exp}</div>
        </td>`;
      }
      const v = r[c];
      if (c==='Risk_Category')    return `<td>${riskBadge(v)}</td>`;
      if (c==='loss_ratio')       return `<td style="font-family:'Space Mono',monospace">${v!=null?(v*100).toFixed(1)+'%':'–'}</td>`;
      if (c==='Under_Quote_Risk'||c==='Over_Quote_Risk') return `<td>${v?'<span class="badge badge-red">Yes</span>':'<span class="badge badge-green">No</span>'}</td>`;
      if (c==='rule_bucket')      return `<td>${bucketBadge(v)}</td>`;
      if (c==='Premium_Delta_Pct') return `<td style="font-family:'Space Mono',monospace;color:${(v||0)>0?'#C0392B':'#27AE60'}">${v!=null?(v*100).toFixed(1)+'%':'–'}</td>`;
      if (typeof v==='number' && (c.toLowerCase().includes('premium')||c.toLowerCase().includes('delta')||c.toLowerCase().includes('score')))
        return `<td style="font-family:'Space Mono',monospace">₹${fmtN(v||0)}</td>`;
      return `<td>${v??'–'}</td>`;
    }).join('')
  }</tr>`).join('');
}

function filterTable(query) {
  if (!pipelineData) return;
  const q      = query.toLowerCase();
  const bucket = document.getElementById('bucketFilter').value;
  const risk   = document.getElementById('riskFilter').value;
  const uqMode = document.getElementById('uqFilter').value;
  let filtered = pipelineData.quotation.filter(r=>{
    const matchText = !q || (r.customer_name||'').toLowerCase().includes(q) || (r.policy_no||'').toLowerCase().includes(q);
    const matchBucket = !bucket || r.rule_bucket===bucket;
    const matchRisk   = !risk   || r.Risk_Category===risk;
    const matchUQ     = !uqMode || (uqMode==='under'?r.Under_Quote_Risk:r.Over_Quote_Risk);
    return matchText && matchBucket && matchRisk && matchUQ;
  });
  // Sort
  if (tableSort.col) {
    filtered.sort((a,b)=>{
      const av=a[tableSort.col]??'', bv=b[tableSort.col]??'';
      if (typeof av==='number') return tableSort.dir==='asc'?av-bv:bv-av;
      return tableSort.dir==='asc'?String(av).localeCompare(String(bv)):String(bv).localeCompare(String(av));
    });
  }
  document.getElementById('tableCount').textContent = `${filtered.length} of ${pipelineData.quotation.length} policies`;
  const cols = TABLE_COLS.filter(c=>c.key==='_ai_explanation'||(filtered.length&&c.key in filtered[0])).map(c=>c.key);
  renderTableRows(filtered, cols);
}

function downloadCSV() {
  if (!pipelineData) return;
  const rows = pipelineData.quotation;
  const cols = Object.keys(rows[0]);
  const csv = [cols.join(','), ...rows.map(r=>cols.map(c=>`"${r[c]??''}"`).join(','))].join('\n');
  const blob = new Blob([csv], {type:'text/csv'});
  const a = document.createElement('a'); a.href=URL.createObjectURL(blob);
  a.download=`quotation_${new Date().toISOString().slice(0,10)}.csv`; a.click();
}

// ═══════════════════════════════════════════════════════════════════════════
// TAB 6: AI SUMMARY — structured sections
// ═══════════════════════════════════════════════════════════════════════════
async function generateSummary() {
  const container = document.getElementById('execContainer');
  container.classList.remove('hidden');
  container.innerHTML = `<div style="text-align:center;padding:2rem;color:var(--muted)"><span class="spinner" style="border-top-color:var(--blue)"></span> Generating structured executive summary…</div>`;
  const btn = document.getElementById('summaryBtn');
  btn.innerHTML = '<span class="spinner"></span> Generating…'; btn.disabled = true;
  const apiKey = document.getElementById('apiKey').value;
  try {
    const resp = await fetch('/api/executive-summary', {
      method:'POST', headers:{'Content-Type':'application/json'},
      body: JSON.stringify({ upload_id:uploadId, api_key:apiKey }),
    });
    const json = await resp.json();
    if (!json.success) throw new Error(json.error);
    renderExecSummary(json.sections, json.stats, json.method);
  } catch(err) {
    container.innerHTML = `<div style="color:#C0392B;padding:1rem">❌ Error: ${err.message}</div>`;
  } finally {
    btn.innerHTML = '✨ Generate Executive Summary'; btn.disabled = false;
  }
}

const SECTION_STYLES = {
  '1': { bg:'#EFF6FF', border:'#1D4ED8', light:'#DBEAFE', icon:'📊', badge:'' },
  '2': { bg:'#FFF7ED', border:'#C2410C', light:'#FED7AA', icon:'💰', badge:'' },
  '3': { bg:'#FFF1F2', border:'#BE123C', light:'#FECDD3', icon:'⚠️', badge:'' },
  '4': { bg:'#F0FDF4', border:'#15803D', light:'#BBF7D0', icon:'🎯',
         badge:'<span style="background:#15803D;color:#fff;font-size:0.6rem;padding:2px 8px;border-radius:10px;margin-left:8px;font-weight:700;letter-spacing:0.5px">SALES TEAM</span>' },
  '5': { bg:'#ECFDF5', border:'#047857', light:'#A7F3D0', icon:'💡',
         badge:'<span style="background:#047857;color:#fff;font-size:0.6rem;padding:2px 8px;border-radius:10px;margin-left:8px;font-weight:700;letter-spacing:0.5px">QUANTIFIED IMPACT</span>' },
  '6': { bg:'#F5F3FF', border:'#6D28D9', light:'#DDD6FE', icon:'✅', badge:'' },
};

function renderExecSummary(sections, stats, method) {
  const container = document.getElementById('execContainer');
  const now = new Date().toLocaleDateString('en-IN',{day:'numeric',month:'long',year:'numeric'});
  const ts  = new Date().toLocaleTimeString('en-IN',{hour:'2-digit',minute:'2-digit'});
  let html = `
  <div class="exec-header">
    <div style="font-size:0.7rem;letter-spacing:3px;opacity:0.75;margin-bottom:4px">ZURICH KOTAK GENERAL INSURANCE</div>
    <h2>AI-Powered Executive Summary</h2>
    <div class="meta">Group Health Underwriting Portfolio &nbsp;|&nbsp; ${now}, ${ts} &nbsp;|&nbsp; ${method} &nbsp;|&nbsp; ${stats.total_policies} policies</div>
    <div class="exec-chips">
      <div class="exec-chip">${stats.avg_lr_flag} Avg LR: ${(stats.avg_lr*100).toFixed(1)}%</div>
      <div class="exec-chip">Premium Adj: ₹${fmtN(stats.prem_delta)}</div>
      <div class="exec-chip green">💰 Claim Savings: ₹${fmtN(stats.total_savings)} (${stats.savings_pct.toFixed(1)}%)</div>
      <div class="exec-chip">🚨 Anomalies: ${stats.anomaly_count}</div>
    </div>
  </div>`;

  sections.forEach(sec=>{
    const snum = String(sec.num);
    const st   = SECTION_STYLES[snum] || { bg:'#F9FAFB', border:'#6B7280', light:'#E5E7EB', icon:'•', badge:'' };
    let body   = sec.body
      .replace(/\*\*(.+?)\*\*/g,'<strong>$1</strong>')
      .replace(/\n\n/g,'</p><p>')
      .replace(/\n/g,'<br>')
      .replace(/^•\s+/gm, '<li>').replace(/(<li>.*?)(?=<li>|$)/gs, '<li>$1</li>');
    // wrap bullets in ul
    if (body.includes('<li>')) body = body.replace(/(<li>.*<\/li>)/s, '<ul>$1</ul>');
    html += `
    <div class="exec-section" style="background:${st.bg};border-left-color:${st.border};border:1px solid ${st.light};border-left:5px solid ${st.border}">
      <div class="exec-section-title" style="color:${st.border}">
        <span>${st.icon}</span>
        <span>${sec.heading}</span>
        ${st.badge}
      </div>
      <div class="exec-section-body"><p>${body}</p></div>
    </div>`;
  });

  html += `
  <div style="display:flex;gap:0.75rem;margin-top:1.2rem;flex-wrap:wrap">
    <button class="btn btn-outline btn-sm" onclick="downloadSummary()">⬇️ Download Summary</button>
  </div>
  <div style="margin-top:0.8rem;font-size:0.68rem;color:var(--muted);text-align:center">
    CONFIDENTIAL — For internal use by Underwriting and Sales Leadership only · Zurich Kotak General Insurance India · ${now}
  </div>`;

  container.innerHTML = html;
}

function downloadSummary() {
  const text = document.getElementById('execContainer').innerText;
  const blob = new Blob([text], {type:'text/plain'});
  const a = document.createElement('a'); a.href=URL.createObjectURL(blob);
  a.download=`executive_summary_${new Date().toISOString().slice(0,10)}.txt`; a.click();
}

// ═══════════════════════════════════════════════════════════════════════════
// UTILITIES
// ═══════════════════════════════════════════════════════════════════════════
function fmtN(v) { return Number(v||0).toLocaleString('en-IN',{maximumFractionDigits:0}); }
function bucketBadge(b) {
  const m = { preventive:'badge-red', referral:'badge-orange', stp:'badge-green' };
  return `<span class="badge ${m[b]||'badge-blue'}">${b||'—'}</span>`;
}
function destroyChart(id) { if (charts[id]) { charts[id].destroy(); delete charts[id]; } }

function showTab(name, btn) {
  document.querySelectorAll('.tab-btn').forEach(b=>b.classList.remove('active'));
  document.querySelectorAll('.tab-content').forEach(c=>c.classList.remove('active'));
  document.getElementById('tab-'+name).classList.add('active');
  if (btn) btn.classList.add('active');
  Object.values(charts).forEach(c=>{ try{c.resize();}catch(e){} });
}
</script>
</body>
</html>
"""


# ── Flask Routes ──────────────────────────────────────────────────────────────

@app.route("/")
def index():
    return render_template_string(HTML_TEMPLATE)


@app.route("/api/upload", methods=["POST"])
def upload_files():
    import uuid
    upload_id   = str(uuid.uuid4())[:8]
    session_dir = UPLOAD_FOLDER / upload_id
    session_dir.mkdir(exist_ok=True)
    try:
        files = request.files.getlist("files")
        for f in files:
            fname = secure_filename(f.filename)
            f.save(session_dir / fname)
        _RESULTS_STORE[upload_id] = {"session_dir": str(session_dir)}
        return jsonify({"success": True, "upload_id": upload_id,
                        "files": [f.filename for f in files]})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 400


@app.route("/api/run-pipeline", methods=["POST"])
def run_pipeline():
    body      = request.get_json()
    upload_id = body.get("upload_id")
    store     = _RESULTS_STORE.get(upload_id, {})
    session_dir = store.get("session_dir")
    if not session_dir:
        return jsonify({"success": False, "error": "Invalid upload_id"}), 400
    try:
        project_dirs = [
            Path(session_dir),
            Path(__file__).parent,
            Path(__file__).parent / "project",
        ]
        for d in project_dirs:
            if str(d) not in sys.path:
                sys.path.insert(0, str(d))

        from data_loader      import DataLoader
        from rag_processor    import RAGProcessor
        from llm_analyzer     import LLMAnalyzer
        from quotation_engine import QuotationEngine
        from dashboard_data   import DashboardDataBuilder

        loader = DataLoader(session_dir)
        lr_df  = loader.load_primary()
        rag    = loader.load_rag_datasets()

        rag_proc = RAGProcessor(rag)
        analyzer = LLMAnalyzer(api_key="")

        renewal_results, claims_results = [], []
        for _, row in lr_df.iterrows():
            pno    = str(row.get("policy_no", ""))
            bucket = str(row.get("rule_bucket", "stp"))
            ctx    = rag_proc.build_policy_context(pno, bucket)
            rd     = row.to_dict(); rd["policy_no"] = pno

            r = analyzer.analyze_renewal_risk(rd, ctx); r["policy_no"] = pno
            renewal_results.append(r)

            c = analyzer.analyze_claim_trends(rd, ctx); c["policy_no"] = pno
            claims_results.append(c)

        q_engine     = QuotationEngine(lr_df, renewal_results)
        quotation_df = q_engine.build()

        dash         = DashboardDataBuilder(lr_df, renewal_results, claims_results, rag)
        dashboard_df = dash.build()

        def df_to_records(df):
            return json.loads(df.to_json(orient="records", default_handler=str))

        q_records = df_to_records(quotation_df)
        d_records = df_to_records(dashboard_df)

        _RESULTS_STORE[upload_id]["quotation"]  = q_records
        _RESULTS_STORE[upload_id]["dashboard"]  = d_records
        _RESULTS_STORE[upload_id]["lr_summary"] = {
            "total_policies": len(lr_df),
            "avg_lr":         float(lr_df["loss_ratio"].mean()),
            "total_gwp":      float(lr_df["gwp_start"].sum()),
            "total_ic":       float(lr_df["incurred_claims"].sum()),
            "total_renewal":  float(lr_df["renewal_premium"].sum()),
            "bucket_dist":    lr_df["rule_bucket"].value_counts().to_dict(),
        }
        return jsonify({"success": True, "data": {"quotation": q_records, "dashboard": d_records}})

    except Exception as e:
        logger.error(traceback.format_exc())
        return jsonify({"success": False, "error": str(e)}), 500


@app.route("/api/executive-summary", methods=["POST"])
def executive_summary():
    """Generate structured AI executive summary with Sales Pitch + Cost Savings sections."""
    body      = request.get_json()
    upload_id = body.get("upload_id")
    api_key   = body.get("api_key", "")

    store = _RESULTS_STORE.get(upload_id, {})
    q     = store.get("quotation", [])
    d     = store.get("dashboard", [])

    if not q:
        return jsonify({"success": False, "error": "No pipeline results. Run analysis first."}), 400

    def safe_sum(lst, key): return sum(r.get(key) or 0 for r in lst)
    def safe_mean(lst, key):
        vals = [r.get(key) for r in lst if r.get(key) is not None]
        return sum(vals)/len(vals) if vals else 0

    total_policies = len(q)
    avg_lr         = safe_mean(q, "loss_ratio")
    total_gwp      = safe_sum(q, "gwp_start")
    total_ic       = safe_sum(q, "incurred_claims")
    total_rec      = safe_sum(q, "Recommended_Renewal_Premium")
    total_curr     = safe_sum(q, "renewal_premium")
    prem_delta     = total_rec - total_curr
    under_quote    = sum(1 for r in q if r.get("Under_Quote_Risk"))
    over_quote     = sum(1 for r in q if r.get("Over_Quote_Risk"))
    anomaly_count  = sum(1 for r in d if r.get("anomaly_flag"))
    total_savings  = safe_sum(d, "estimated_savings")
    total_wo       = safe_sum(d, "predicted_cost_without_preventive")
    total_w        = safe_sum(d, "predicted_cost_with_preventive")
    savings_pct    = (total_savings / total_wo * 100) if total_wo > 0 else 0

    from collections import Counter
    bucket_dist = dict(Counter(r.get("rule_bucket", "") for r in q))
    risk_dist   = dict(Counter(r.get("Risk_Category", "") for r in q))

    # Stats payload sent back to JS for the header chips
    stats = {
        "total_policies": total_policies,
        "avg_lr": avg_lr,
        "avg_lr_flag": "⚠️" if avg_lr > 1 else "✅",
        "prem_delta": prem_delta,
        "total_savings": total_savings,
        "savings_pct": savings_pct,
        "anomaly_count": anomaly_count,
    }

    # ── Structured prompt ──────────────────────────────────────────────────
    PROMPT = f"""You are a Senior Underwriting Analytics Director at Zurich Kotak General Insurance India.
Write a structured Executive Summary with EXACTLY these 6 sections in order.
Use ₹ for all currency. Be authoritative, data-driven, and actionable.

PORTFOLIO DATA:
- Total Policies: {total_policies} | Avg LR: {avg_lr:.1%}
- Total GWP: ₹{total_gwp:,.0f} | Incurred Claims: ₹{total_ic:,.0f}
- Current Renewal Premium: ₹{total_curr:,.0f} | AI Recommended: ₹{total_rec:,.0f}
- Net Adjustment: ₹{prem_delta:+,.0f} | Under-Quote: {under_quote} | Over-Quote: {over_quote}
- Anomalies: {anomaly_count} | Buckets: {bucket_dist} | Risk Mix: {risk_dist}
- Claim Cost WITHOUT Preventive: ₹{total_wo:,.0f}
- Claim Cost WITH Preventive: ₹{total_w:,.0f}
- Claim Savings: ₹{total_savings:,.0f} ({savings_pct:.1f}% reduction)

REQUIRED SECTIONS — output them with these exact headings:

## 1. Portfolio Health Assessment
2-3 sentences on LR, risk concentration, urgency level.

## 2. Premium Correction Opportunities
2-3 sentences on under-quoting exposure, required loading, financial impact.

## 3. Anomaly Detection Findings
2 sentences on flagged policies, clinical review requirements, business implications.

## 4. Sales Pitch Points
Exactly 5 bullet points (•) the sales team should use in renewal conversations with corporate clients.
Cover: AI precision pricing, preventive ROI with ₹ numbers, proactive anomaly detection, transparent methodology, strategic health partnership.

## 5. Cost Savings Achieved in Claims
Show ₹{total_wo:,.0f} → ₹{total_w:,.0f}. Total savings: ₹{total_savings:,.0f} ({savings_pct:.1f}% reduction).
Explain the 3 mechanisms: (1) early detection, (2) chronic disease management, (3) lifestyle programmes.

## 6. Recommended Actions
3 prioritised actions: IMMEDIATE / SHORT-TERM / MEDIUM-TERM for underwriting and sales teams.

Tone: authoritative, professional, data-driven. Use ₹ for all currency amounts."""

    method  = "Rule-Based"
    raw_text = ""

    if api_key:
        try:
            payload = json.dumps({
                "model": "claude-sonnet-4-20250514",
                "max_tokens": 1400,
                "messages": [{"role": "user", "content": PROMPT}]
            }).encode()
            req = urllib.request.Request(
                "https://api.anthropic.com/v1/messages", data=payload,
                headers={"Content-Type": "application/json",
                         "x-api-key": api_key, "anthropic-version": "2023-06-01"},
                method="POST"
            )
            with urllib.request.urlopen(req, timeout=45) as resp:
                raw_text = json.loads(resp.read())["content"][0]["text"]
                method   = "Claude (Anthropic AI)"
        except Exception as e:
            logger.warning(f"Anthropic API failed: {e}")

    # ── Rule-based structured fallback ──────────────────────────────────────
    if not raw_text:
        n_prev = bucket_dist.get("preventive", 0)
        n_vh   = risk_dist.get("Very High", 0) + risk_dist.get("High", 0)
        rl     = "critically elevated" if avg_lr > 1 else "elevated" if avg_lr > 0.75 else "healthy"
        raw_text = (
            f"## 1. Portfolio Health Assessment\n\n"
            f"The portfolio of {total_policies} group health policies presents a {rl} aggregate risk profile "
            f"(avg LR {avg_lr:.1%}). The Preventive bucket ({n_prev} policies) drives deterioration, "
            f"with {n_vh} policies rated High or Very High risk. "
            f"Total incurred claims ₹{total_ic:,.0f} against GWP ₹{total_gwp:,.0f} demand proactive corrective action.\n\n"

            f"## 2. Premium Correction Opportunities\n\n"
            f"The AI engine identifies a net premium adjustment of ₹{prem_delta:+,.0f}. "
            f"{under_quote} policies are actively under-quoted, exposing the portfolio to unrecovered loss provisions. "
            f"Implementing actuarially calibrated loadings will improve the combined ratio; "
            f"{over_quote} policies are over-quoted, presenting competitive discount headroom.\n\n"

            f"## 3. Anomaly Detection Findings\n\n"
            f"{anomaly_count} policies flagged for abnormal claim patterns (LR outliers, diagnosis clustering, age-band concentration). "
            f"Mandatory clinical review required before renewal terms are finalised; "
            f"independent audits can recover 15–25% of excess claim costs.\n\n"

            f"## 4. Sales Pitch Points\n\n"
            f"• AI-Powered Precision Pricing: Renewal quotes calibrated to actual burn cost and demographic profile — not generic benchmarks — delivering defensible, data-backed quotation rationales.\n"
            f"• Preventive Care ROI: Structured wellness programmes reduce projected claim costs ₹{total_wo:,.0f} → ₹{total_w:,.0f}, saving ₹{total_savings:,.0f} ({savings_pct:.1f}% reduction).\n"
            f"• Proactive Anomaly Management: Early identification of {anomaly_count} anomalous accounts prevents runaway loss ratios and protects client relationships.\n"
            f"• Transparent Quotation: Every renewal quote includes a full AI-generated rationale with IBNR loading, burn cost, and risk scoring — auditable and explainable.\n"
            f"• Strategic Health Partnership: Beyond coverage — Zurich Kotak improves workforce health through chronic disease management and wellness coaching, reducing absenteeism.\n\n"

            f"## 5. Cost Savings Achieved in Claims\n\n"
            f"**Before preventive intervention:** ₹{total_wo:,.0f} projected claim cost\n"
            f"**After preventive intervention:** ₹{total_w:,.0f} projected claim cost\n"
            f"**Total estimated claim savings: ₹{total_savings:,.0f} ({savings_pct:.1f}% reduction)**\n\n"
            f"Three mechanisms drive this saving: "
            f"(1) Early Detection — annual screenings reduce emergency hospitalisation by 18–22%. "
            f"(2) Chronic Disease Management — diabetes, hypertension, cardiac programmes lower per-member claim frequency by 15–25%. "
            f"(3) Lifestyle Programmes — vaccination drives and musculoskeletal wellness reduce preventable hospitalisation in the 40–60 age band.\n\n"

            f"## 6. Recommended Actions\n\n"
            f"1. IMMEDIATE (Week 1–2): Issue corrective loading for {under_quote} under-quoted policies; "
            f"initiate clinical review for {anomaly_count} anomaly-flagged accounts.\n"
            f"2. SHORT-TERM (Month 1): Present preventive ROI proposals to all Preventive bucket clients "
            f"with ₹{total_savings:,.0f} quantified savings as the central sales narrative.\n"
            f"3. MEDIUM-TERM (Quarter 1): Deploy wellness programmes across High/Very High risk accounts; "
            f"establish quarterly claim performance reviews with corporate HR teams."
        )

    # ── Parse into structured section objects ────────────────────────────────
    sections = []
    for chunk in raw_text.split("##"):
        chunk = chunk.strip()
        if not chunk:
            continue
        lines   = chunk.split("\n", 1)
        heading = lines[0].strip()
        body    = lines[1].strip() if len(lines) > 1 else ""
        # section number from first character
        num = heading[0] if heading and heading[0].isdigit() else "0"
        sections.append({"num": num, "heading": heading, "body": body})

    return jsonify({"success": True, "sections": sections, "stats": stats, "method": method})


# ── Entry Point ───────────────────────────────────────────────────────────────
if __name__ == "__main__":
    print("\n" + "=" * 60)
    print("  Zurich Kotak AI Underwriting — Web Application v2.0")
    print("  Open: http://localhost:5000")
    print("=" * 60 + "\n")
    app.run(host="0.0.0.0", port=5000, debug=False)
