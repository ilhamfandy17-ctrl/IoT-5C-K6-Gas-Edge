#!/usr/bin/env python3
"""Dasbor Pemantauan & OTA Platform Kelas 5C (Bagian 11.4, butir D1-D6).

Desain mengacu pada prototipe FigCraft v3 (editorial Light Mode):
- Sidebar navigasi + topbar ringkas + strip KPI D5 bersekat hairline
- D3: Grafik konsentrasi gas (CO solid + area, CH4 dashed, C2H4 dotted) + tabel log
- Panel Unggah & Kirim Firmware (OTA) langsung dari browser tanpa terminal
- D1 & D2: Daftar perangkat 3 status + versi FW nyata dari telemetri
- D4: Kemajuan kampanye OTA per perangkat + deteksi mandek (> 300 detik)
- D6: Daftar alarm aktif dan riwayatnya
- Pengaturan MQTT Broker tersimpan ke platform/basisdata/mqtt_settings.json
"""

from __future__ import annotations

import argparse
import base64
import datetime as dt
import json
import os
import re
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

try:
    import psycopg  # type: ignore
    from psycopg.rows import dict_row  # type: ignore
except ImportError:
    psycopg = None
    dict_row = None

ROOT_DIR = Path(__file__).resolve().parents[2]
DEFAULT_MQTT_CFG = ROOT_DIR / "platform" / "basisdata" / "mqtt_settings.json"
OTA_SERVER_DIR = ROOT_DIR / "platform" / "ota_server"
OTA_SCRIPT = OTA_SERVER_DIR / "server_ota.py"
BINER_DIR = OTA_SERVER_DIR / "biner"

if str(OTA_SERVER_DIR) not in sys.path:
    sys.path.insert(0, str(OTA_SERVER_DIR))

try:
    import server_ota  # type: ignore
except Exception:
    server_ota = None


class KoneksiDBError(RuntimeError):
    """Kesalahan sementara saat menghubungi database cloud Neon."""


_DB_LOCK = threading.Lock()
_DB_CONN: Any = None
_DB_CONN_DSN = ""


def _muat_dotenv(path_env: Path = ROOT_DIR / ".env") -> None:
    """Memuat variabel dari berkas .env tanpa menimpa env proses yang sudah aktif."""
    try:
        from dotenv import load_dotenv  # type: ignore

        load_dotenv(path_env, override=False)
        return
    except ImportError:
        pass
    if not path_env.exists():
        return
    for baris in path_env.read_text(encoding="utf-8").splitlines():
        s = baris.strip()
        if not s or s.startswith("#") or "=" not in s:
            continue
        kunci, nilai = s.split("=", 1)
        kunci = kunci.strip()
        nilai = nilai.strip().strip('"').strip("'")
        if kunci and kunci not in os.environ:
            os.environ[kunci] = nilai


def _parse_bool(nilai: str | None, default: bool = False) -> bool:
    if nilai is None or nilai.strip() == "":
        return default
    return nilai.strip().lower() in ("1", "true", "yes", "ya", "on")

HTML_DASBOR = """<!doctype html>
<html lang="id">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta name="color-scheme" content="light">
  <title>IoT5 / 5C — Ringkasan Platform</title>
  <link rel="preconnect" href="https://fonts.googleapis.com">
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
  <link href="https://fonts.googleapis.com/css2?family=Fira+Code:wght@400;500;600&family=Inter:wght@400;500;600;700&display=swap" rel="stylesheet">
  <style>
    :root {
      color-scheme: light;
      --canvas: #fafafa;
      --surface: #ffffff;
      --inset: #f5f5f4;
      --hover: #f9fafb;
      --border: #e5e7eb;
      --border-strong: #d1d5db;
      --ink: #111827;
      --ink-sec: #4b5563;
      --ink-muted: #6b7280;
      --ink-faint: #9ca3af;
      --accent: #2563eb;
      --accent-soft: #eff6ff;
      --ok: #16a34a;
      --ok-text: #15803d;
      --warn: #d97706;
      --warn-text: #b45309;
      --warn-bg: #fffbeb;
      --err: #dc2626;
      --err-text: #b91c1c;
      --co: #111827;
      --ch4: #2563eb;
      --c2h4: #d97706;
      --font-sans: "Inter", "Helvetica Neue", -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
      --font-mono: "Fira Code", Menlo, ui-monospace, SFMono-Regular, Monaco, monospace;
      --r-sm: 6px;
      --r-md: 8px;
      --r-lg: 10px;
    }

    *, *::before, *::after { box-sizing: border-box; }

    html { scroll-behavior: smooth; }

    body {
      margin: 0;
      font-family: var(--font-sans);
      background: var(--canvas);
      color: var(--ink);
      font-size: 13px;
      line-height: 1.5;
      -webkit-font-smoothing: antialiased;
    }

    .mono {
      font-family: var(--font-mono);
      font-variant-numeric: tabular-nums;
    }

    button, select, input, textarea { font: inherit; color: inherit; }

    button:focus-visible, select:focus-visible, input:focus-visible, a:focus-visible, summary:focus-visible {
      outline: 2px solid var(--accent);
      outline-offset: 2px;
    }

    /* App Shell */
    .shell {
      display: grid;
      grid-template-columns: 216px minmax(0, 1fr);
      min-height: 100vh;
    }

    /* Sidebar */
    .sidebar {
      position: sticky;
      top: 0;
      height: 100vh;
      background: var(--surface);
      border-right: 1px solid var(--border);
      padding: 20px 14px;
      display: flex;
      flex-direction: column;
      justify-content: space-between;
      gap: 16px;
    }

    .side-top { display: flex; flex-direction: column; gap: 14px; }

    .brand {
      display: flex;
      align-items: center;
      gap: 9px;
      padding: 2px 6px 14px;
      border-bottom: 1px solid var(--border);
    }

    .brand-mark {
      width: 24px;
      height: 24px;
      border-radius: var(--r-sm);
      background: var(--ink);
      color: #fff;
      display: grid;
      place-items: center;
      flex-shrink: 0;
    }

    .brand-name {
      font-size: 14px;
      font-weight: 700;
      letter-spacing: -0.02em;
      color: var(--ink);
    }

    .nav-group { display: flex; flex-direction: column; gap: 2px; }

    .nav-label {
      font-size: 10px;
      font-weight: 600;
      letter-spacing: 0.06em;
      text-transform: uppercase;
      color: var(--ink-faint);
      padding: 6px 10px 4px;
    }

    .nav-item {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 8px;
      padding: 7px 10px;
      border-radius: var(--r-sm);
      color: var(--ink-sec);
      text-decoration: none;
      font-size: 13px;
      font-weight: 400;
      transition: background 140ms ease, color 140ms ease;
    }

    .nav-item:hover { background: var(--hover); color: var(--ink); }

    .nav-item.active {
      background: #f3f4f6;
      color: var(--ink);
      font-weight: 600;
    }

    .nav-meta {
      font-family: var(--font-mono);
      font-size: 11px;
      color: var(--ink-muted);
    }

    .nav-meta.warn { color: var(--warn-text); font-weight: 500; }
    .nav-meta.err { color: var(--err-text); font-weight: 500; }

    .side-sep { height: 1px; background: var(--border); margin: 2px 6px; }

    .side-foot {
      border-top: 1px solid var(--border);
      padding: 12px 8px 2px;
      display: flex;
      flex-direction: column;
      gap: 3px;
    }

    /* Main Column */
    .main { min-width: 0; display: flex; flex-direction: column; }

    .topbar {
      position: sticky;
      top: 0;
      z-index: 20;
      background: rgba(255, 255, 255, 0.94);
      backdrop-filter: blur(10px);
      -webkit-backdrop-filter: blur(10px);
      border-bottom: 1px solid var(--border);
      padding: 13px 32px;
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 16px;
      flex-wrap: wrap;
    }

    .page-title {
      display: flex;
      align-items: baseline;
      gap: 8px;
      margin: 0;
    }

    .page-title h1 {
      margin: 0;
      font-size: 16px;
      font-weight: 600;
      letter-spacing: -0.015em;
    }

    .page-title span {
      font-size: 13px;
      color: var(--ink-muted);
    }

    .top-actions {
      display: flex;
      align-items: center;
      gap: 10px;
      flex-wrap: wrap;
    }

    .status-dot {
      display: inline-flex;
      align-items: center;
      gap: 6px;
      font-size: 12px;
      color: var(--ink-sec);
      white-space: nowrap;
    }

    .dot {
      width: 6px;
      height: 6px;
      border-radius: 50%;
      flex-shrink: 0;
      background: var(--ink-faint);
    }

    .dot.ok { background: var(--ok); }
    .dot.warn { background: var(--warn); }
    .dot.err { background: var(--err); }
    .dot.accent { background: var(--accent); }

    .dot.pulse { animation: pulse 2s ease-in-out infinite; }
    @keyframes pulse {
      0%, 100% { opacity: 1; }
      50% { opacity: 0.4; }
    }

    .ctrl-select, .btn {
      height: 32px;
      padding: 0 11px;
      border-radius: var(--r-sm);
      border: 1px solid var(--border-strong);
      background: var(--surface);
      color: var(--ink);
      font-size: 12px;
      font-weight: 500;
      cursor: pointer;
      display: inline-flex;
      align-items: center;
      gap: 6px;
      white-space: nowrap;
      transition: background 140ms ease, border-color 140ms ease;
    }

    .ctrl-select:hover, .btn:hover { background: var(--hover); border-color: #9ca3af; }

    .btn-dark {
      background: var(--ink);
      color: #ffffff;
      border-color: var(--ink);
    }

    .btn-dark:hover { background: #1f2937; border-color: #1f2937; }
    .btn-dark:disabled { opacity: 0.55; cursor: not-allowed; }

    /* Content */
    .content {
      max-width: 1260px;
      width: 100%;
      margin: 0 auto;
      padding: 20px 32px 32px;
      display: flex;
      flex-direction: column;
      gap: 16px;
    }

    /* Unified KPI Strip (Stripe style) */
    .kpi-strip {
      display: grid;
      grid-template-columns: repeat(4, minmax(0, 1fr));
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: var(--r-lg);
      overflow: hidden;
    }

    .kpi-cell {
      padding: 18px 22px;
      border-right: 1px solid var(--border);
      display: flex;
      flex-direction: column;
      gap: 6px;
      min-width: 0;
    }

    .kpi-cell:last-child { border-right: none; }

    .kpi-lbl {
      display: flex;
      align-items: center;
      gap: 6px;
      font-size: 11px;
      font-weight: 500;
      color: var(--ink-muted);
    }

    .kpi-val {
      font-family: var(--font-mono);
      font-variant-numeric: tabular-nums;
      font-size: 27px;
      font-weight: 600;
      letter-spacing: -0.025em;
      line-height: 1.1;
      color: var(--ink);
    }

    .kpi-sub {
      font-family: var(--font-mono);
      font-size: 11px;
      color: var(--ink-muted);
    }

    /* Cards */
    .card {
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: var(--r-lg);
      overflow: hidden;
    }

    .card-head {
      padding: 13px 18px;
      border-bottom: 1px solid var(--border);
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 12px;
      flex-wrap: wrap;
    }

    .card-title {
      margin: 0;
      font-size: 13.5px;
      font-weight: 600;
      letter-spacing: -0.01em;
      color: var(--ink);
    }

    .card-sub {
      font-size: 12px;
      color: var(--ink-muted);
    }

    /* Hero 8/4 Asymmetric Row */
    .hero-row {
      display: grid;
      grid-template-columns: minmax(0, 1.85fr) minmax(320px, 1fr);
      gap: 16px;
      align-items: stretch;
    }

    .inline-stats {
      display: grid;
      grid-template-columns: repeat(4, minmax(0, 1fr));
      gap: 12px;
      padding: 11px 18px;
      border-bottom: 1px solid var(--border);
      background: var(--surface);
    }

    .istat-lbl { font-size: 11px; color: var(--ink-muted); }
    .istat-val { font-family: var(--font-mono); font-variant-numeric: tabular-nums; font-size: 14px; font-weight: 600; color: var(--ink); margin-top: 2px; }

    .legend { display: flex; align-items: center; gap: 12px; flex-wrap: wrap; }
    .legend-btn {
      display: inline-flex;
      align-items: center;
      gap: 5px;
      background: none;
      border: none;
      padding: 2px 4px;
      font-size: 11.5px;
      font-weight: 500;
      color: var(--ink-sec);
      cursor: pointer;
      border-radius: 4px;
      transition: opacity 120ms ease;
    }
    .legend-btn:hover { background: var(--inset); }
    .legend-btn.inactive { opacity: 0.35; }
    .sw { width: 12px; height: 0; border-top-width: 2px; display: inline-block; }
    .sw-co { border-top-style: solid; border-top-color: var(--co); }
    .sw-ch4 { border-top-style: dashed; border-top-color: var(--ch4); }
    .sw-c2h4 { border-top-style: dotted; border-top-color: var(--c2h4); }

    .chart-wrap {
      position: relative;
      padding: 12px 18px 14px;
      min-height: 248px;
    }

    .chart-svg { display: block; width: 100%; height: 236px; overflow: visible; }

    .chart-tt {
      position: absolute;
      pointer-events: none;
      background: var(--surface);
      border: 1px solid var(--border-strong);
      border-radius: var(--r-md);
      padding: 8px 10px;
      font-size: 11.5px;
      min-width: 168px;
      box-shadow: 0 4px 12px rgba(17, 24, 39, 0.08);
      opacity: 0;
      transition: opacity 100ms ease;
      z-index: 10;
    }
    .chart-tt.visible { opacity: 1; }
    .tt-head { font-weight: 600; border-bottom: 1px solid var(--border); padding-bottom: 4px; margin-bottom: 4px; font-size: 11px; }
    .tt-row { display: flex; justify-content: space-between; gap: 12px; margin-top: 2px; }

    /* OTA Upload Panel */
    .ota-body {
      padding: 14px 18px 16px;
      display: flex;
      flex-direction: column;
      gap: 11px;
    }

    .dropzone {
      border: 1px dashed var(--border-strong);
      background: var(--inset);
      border-radius: var(--r-md);
      padding: 13px 12px;
      text-align: center;
      cursor: pointer;
      display: flex;
      flex-direction: column;
      align-items: center;
      gap: 4px;
      transition: border-color 140ms ease, background 140ms ease;
    }
    .dropzone:hover, .dropzone.drag { border-color: var(--ink); background: #f3f4f6; }
    .dz-name { font-family: var(--font-mono); font-size: 12px; font-weight: 600; color: var(--ink); word-break: break-all; }
    .dz-hint { font-size: 11px; color: var(--ink-muted); }

    .form-row { display: grid; grid-template-columns: 1fr 1fr; gap: 10px; }
    .form-row.code-row { grid-template-columns: 1fr 96px; }
    .field { display: flex; flex-direction: column; gap: 4px; }
    .field label { font-size: 11px; font-weight: 500; color: var(--ink-sec); }
    .field input, .field select {
      height: 33px;
      padding: 0 9px;
      border: 1px solid var(--border-strong);
      border-radius: var(--r-sm);
      background: var(--surface);
      font-size: 12px;
      width: 100%;
    }
    .field input:hover, .field select:hover { border-color: #9ca3af; }

    .btn-row { display: flex; gap: 8px; }
    .btn-row .btn-dark { flex: 1; justify-content: center; }

    .ota-msg {
      font-family: var(--font-mono);
      font-size: 11px;
      color: var(--ink-muted);
      min-height: 16px;
      word-break: break-word;
    }
    .ota-msg.ok { color: var(--ok-text); }
    .ota-msg.err { color: var(--err-text); }

    .reg-mini {
      border-top: 1px solid var(--border);
      padding-top: 9px;
      display: flex;
      flex-direction: column;
      gap: 4px;
    }
    .reg-item {
      display: flex;
      justify-content: space-between;
      align-items: center;
      font-family: var(--font-mono);
      font-size: 11px;
      color: var(--ink-sec);
      padding: 3px 0;
    }

    /* Split Grid */
    .split-row {
      display: grid;
      grid-template-columns: repeat(2, minmax(0, 1fr));
      gap: 16px;
      align-items: start;
    }

    /* Tables */
    .table-wrap { width: 100%; overflow-x: auto; }
    table { width: 100%; border-collapse: collapse; font-size: 12.5px; }
    thead th {
      background: var(--inset);
      color: var(--ink-muted);
      font-size: 10.5px;
      font-weight: 600;
      text-transform: uppercase;
      letter-spacing: 0.04em;
      padding: 8px 16px;
      text-align: left;
      border-bottom: 1px solid var(--border);
      white-space: nowrap;
    }
    thead th.num { text-align: right; }
    tbody td {
      padding: 10px 16px;
      border-bottom: 1px solid var(--border);
      vertical-align: middle;
      color: var(--ink);
    }
    tbody tr:last-child td { border-bottom: none; }
    tbody tr:hover { background: var(--hover); }
    tbody tr.row-warn { background: var(--warn-bg); }
    tbody tr.row-warn:hover { background: #fef3c7; }
    td.num { text-align: right; font-family: var(--font-mono); font-variant-numeric: tabular-nums; white-space: nowrap; }
    .msg-cell { max-width: 460px; word-break: break-word; color: var(--ink-sec); font-size: 12px; }

    .prog { display: flex; align-items: center; gap: 8px; min-width: 104px; }
    .prog-track { flex: 1; height: 4px; border-radius: 999px; background: var(--border); overflow: hidden; }
    .prog-fill { height: 100%; border-radius: 999px; background: var(--ink); transition: width 250ms ease; }
    .prog-fill.warn { background: var(--warn); }

    .empty { padding: 26px 16px; text-align: center; color: var(--ink-muted); font-size: 12.5px; }

    /* Broker Settings */
    details.settings summary { list-style: none; cursor: pointer; }
    details.settings summary::-webkit-details-marker { display: none; }
    .settings-grid {
      display: grid;
      grid-template-columns: minmax(220px, 1.3fr) minmax(180px, 1fr) 100px auto;
      gap: 12px;
      align-items: end;
      padding: 16px 18px;
    }

    .footer-note {
      font-size: 11px;
      color: var(--ink-faint);
      display: flex;
      justify-content: space-between;
      flex-wrap: wrap;
      gap: 8px;
      padding: 4px 0 12px;
    }

    @media (max-width: 1120px) {
      .hero-row, .split-row { grid-template-columns: 1fr; }
    }
    @media (max-width: 860px) {
      .shell { grid-template-columns: 1fr; }
      .sidebar { position: static; height: auto; border-right: none; border-bottom: 1px solid var(--border); }
      .side-top { flex-direction: row; flex-wrap: wrap; align-items: center; justify-content: space-between; }
      .brand { border-bottom: none; padding-bottom: 2px; }
      .nav-group { flex-direction: row; flex-wrap: wrap; }
      .nav-label, .side-sep, .side-foot { display: none; }
      .kpi-strip { grid-template-columns: repeat(2, minmax(0, 1fr)); }
      .kpi-cell:nth-child(2) { border-right: none; }
      .kpi-cell:nth-child(1), .kpi-cell:nth-child(2) { border-bottom: 1px solid var(--border); }
      .settings-grid { grid-template-columns: 1fr 1fr; }
      .topbar, .content { padding-left: 16px; padding-right: 16px; }
    }
    @media (max-width: 600px) {
      .kpi-strip { grid-template-columns: 1fr; }
      .kpi-cell { border-right: none; border-bottom: 1px solid var(--border); }
      .kpi-cell:last-child { border-bottom: none; }
      .inline-stats { grid-template-columns: repeat(2, minmax(0, 1fr)); }
      .form-row, .form-row.code-row, .settings-grid { grid-template-columns: 1fr; }
    }
    @media (prefers-reduced-motion: reduce) {
      *, *::before, *::after { animation-duration: 0.01ms !important; transition-duration: 0.01ms !important; }
    }
  </style>
</head>
<body>
  <div class="shell">
    <aside class="sidebar" aria-label="Navigasi utama">
      <div class="side-top">
        <div class="brand">
          <div class="brand-mark" aria-hidden="true">
            <svg width="13" height="13" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round">
              <path d="M3 13V9"/><path d="M8 13V3"/><path d="M13 13V6"/>
            </svg>
          </div>
          <span class="brand-name">IoT5 / 5C</span>
        </div>

        <nav class="nav-group">
          <div class="nav-label">Pemantauan</div>
          <a class="nav-item active" href="#sec-kpi">Ringkasan</a>
          <a class="nav-item" href="#sec-devices">Perangkat <span class="nav-meta" id="nav-dev-cnt">0</span></a>
          <a class="nav-item" href="#sec-gas">Telemetri Gas <span class="nav-meta">D3</span></a>
          <a class="nav-item" href="#sec-ota">OTA &amp; Firmware <span class="nav-meta" id="nav-ota-meta">D4</span></a>
          <a class="nav-item" href="#sec-alarm">Alarm <span class="nav-meta" id="nav-alarm-cnt">0</span></a>
        </nav>

        <div class="side-sep"></div>

        <nav class="nav-group">
          <div class="nav-label">Konfigurasi</div>
          <a class="nav-item" href="#sec-broker">Broker MQTT</a>
          <a class="nav-item" href="#sec-ota-upload">Registri Biner</a>
          <a class="nav-item" href="#sec-log">Log Inferensi</a>
        </nav>
      </div>

      <div class="side-foot">
        <div class="status-dot" id="side-broker-status"><span class="dot ok"></span><span>MQTT siap</span></div>
        <div class="mono" style="font-size:11px;color:var(--ink-muted)" id="side-broker-addr">memuat…</div>
        <div class="mono" style="font-size:11px;color:var(--ink-faint)">Neon PostgreSQL</div>
      </div>
    </aside>

    <div class="main">
      <header class="topbar">
        <div class="page-title">
          <h1>Ringkasan Platform</h1>
          <span>· Kelas 5C</span>
        </div>
        <div class="top-actions">
          <span class="status-dot" id="live-pill" role="status" aria-live="polite">
            <span class="dot ok pulse" id="live-dot" aria-hidden="true"></span>
            <span id="live-text">Memuat…</span>
          </span>
          <select id="rentang" class="ctrl-select" aria-label="Rentang waktu telemetri" onchange="muat()">
            <option value="15">15 menit terakhir</option>
            <option value="60" selected>60 menit terakhir</option>
            <option value="1440">24 jam terakhir</option>
            <option value="0">Semua waktu</option>
          </select>
          <button type="button" id="btn-pause" class="btn" onclick="togglePause()" aria-pressed="false">Jeda</button>
          <button type="button" class="btn btn-dark" onclick="fokusUpload()">
            <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 16V4"/><path d="m7 9 5-5 5 5"/><path d="M4 20h16"/></svg>
            Unggah Firmware
          </button>
        </div>
      </header>

      <main class="content">
        <!-- D5 Unified KPI Strip -->
        <section id="sec-kpi" class="kpi-strip" aria-label="Kesehatan penerimaan D5">
          <div class="kpi-cell"><div class="kpi-lbl">Memuat…</div><div class="kpi-val">—</div><div class="kpi-sub">&nbsp;</div></div>
          <div class="kpi-cell"><div class="kpi-lbl">Memuat…</div><div class="kpi-val">—</div><div class="kpi-sub">&nbsp;</div></div>
          <div class="kpi-cell"><div class="kpi-lbl">Memuat…</div><div class="kpi-val">—</div><div class="kpi-sub">&nbsp;</div></div>
          <div class="kpi-cell"><div class="kpi-lbl">Memuat…</div><div class="kpi-val">—</div><div class="kpi-sub">&nbsp;</div></div>
        </section>

        <!-- Hero 8/4: Gas Chart + Real Firmware OTA Upload -->
        <section class="hero-row">
          <div id="sec-gas" class="card">
            <div class="card-head">
              <div>
                <h2 class="card-title">Konsentrasi Gas (D3)</h2>
                <div class="card-sub" id="chart-sub">50 sampel terakhir</div>
              </div>
              <div class="legend" role="group" aria-label="Filter seri gas">
                <button type="button" class="legend-btn" data-series="co" aria-pressed="true" onclick="toggleSeries('co')"><span class="sw sw-co"></span>CO</button>
                <button type="button" class="legend-btn" data-series="ch4" aria-pressed="true" onclick="toggleSeries('ch4')"><span class="sw sw-ch4"></span>CH4</button>
                <button type="button" class="legend-btn" data-series="c2h4" aria-pressed="true" onclick="toggleSeries('c2h4')"><span class="sw sw-c2h4"></span>C2H4</button>
              </div>
            </div>
            <div class="inline-stats" id="inline-stats">
              <div><div class="istat-lbl">CO terakhir</div><div class="istat-val">—</div></div>
              <div><div class="istat-lbl">CH4 terakhir</div><div class="istat-val">—</div></div>
              <div><div class="istat-lbl">C2H4 terakhir</div><div class="istat-val">—</div></div>
              <div><div class="istat-lbl">Latensi inferensi</div><div class="istat-val">—</div></div>
            </div>
            <div class="chart-wrap" id="chart-wrap">
              <div class="empty">Memuat data inferensi…</div>
            </div>
          </div>

          <div id="sec-ota-upload" class="card">
            <div class="card-head">
              <div>
                <h2 class="card-title">Unggah &amp; Kirim Firmware (OTA)</h2>
                <div class="card-sub">Langsung dari dasbor tanpa terminal</div>
              </div>
            </div>
            <div class="ota-body">
              <label class="dropzone" id="ota-dropzone" for="ota-file">
                <input id="ota-file" type="file" accept=".bin" style="display:none" onchange="pilihFile(this.files[0])">
                <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" style="color:var(--ink-sec)" aria-hidden="true"><path d="M12 16V4"/><path d="m7 9 5-5 5 5"/><path d="M4 20h16"/></svg>
                <span class="dz-name" id="ota-file-name">Pilih file .bin atau tarik ke sini</span>
                <span class="dz-hint" id="ota-file-meta">Opsional jika ingin kirim ulang versi terdaftar</span>
              </label>

              <div class="form-row code-row">
                <div class="field">
                  <label for="ota-version">Versi FW</label>
                  <input id="ota-version" type="text" placeholder="0.2.1" class="mono">
                </div>
                <div class="field">
                  <label for="ota-code">Kode Versi</label>
                  <input id="ota-code" type="number" min="1" placeholder="3" class="mono">
                </div>
              </div>

              <div class="form-row">
                <div class="field">
                  <label for="ota-device">Target Device</label>
                  <select id="ota-device" class="mono">
                    <option value="g06-b01">g06-b01</option>
                  </select>
                </div>
                <div class="field">
                  <label for="ota-campaign">Campaign ID</label>
                  <input id="ota-campaign" type="text" value="ota-web-01" class="mono">
                </div>
              </div>

              <div class="btn-row">
                <button type="button" class="btn" id="btn-reg-only" onclick="prosesOta(false)">Daftarkan saja</button>
                <button type="button" class="btn btn-dark" id="btn-push-ota" onclick="prosesOta(true)">Daftarkan &amp; Kirim OTA</button>
              </div>

              <div class="ota-msg" id="ota-status" role="status" aria-live="polite"></div>

              <div class="reg-mini" id="ota-registri">
                <div class="card-sub">Registri terdaftar: memuat…</div>
              </div>
            </div>
          </div>
        </section>

        <!-- Split D1-D2 & D4 -->
        <section class="split-row">
          <div id="sec-devices" class="card">
            <div class="card-head">
              <h2 class="card-title">Perangkat Terdaftar (D1–D2)</h2>
              <span class="card-sub" id="meta-dev">0 unit</span>
            </div>
            <div class="table-wrap">
              <table id="tbl-perangkat">
                <thead>
                  <tr>
                    <th>Device</th>
                    <th>Status</th>
                    <th>FW</th>
                    <th>Slot</th>
                    <th>Terakhir Dilihat</th>
                  </tr>
                </thead>
                <tbody></tbody>
              </table>
            </div>
          </div>

          <div id="sec-ota" class="card">
            <div class="card-head">
              <h2 class="card-title">Kampanye OTA (D4)</h2>
              <span class="card-sub" id="meta-ota">Normal</span>
            </div>
            <div class="table-wrap">
              <table id="tbl-ota">
                <thead>
                  <tr>
                    <th>Device</th>
                    <th>Campaign</th>
                    <th>Progres</th>
                    <th>Durasi</th>
                    <th>Status</th>
                  </tr>
                </thead>
                <tbody></tbody>
              </table>
            </div>
          </div>
        </section>

        <!-- D6 Alarm -->
        <section id="sec-alarm" class="card">
          <div class="card-head">
            <h2 class="card-title">Alarm &amp; Riwayat (D6)</h2>
            <span class="card-sub" id="meta-alarm">0 kejadian</span>
          </div>
          <div class="table-wrap">
            <table id="tbl-alarm">
              <thead>
                <tr>
                  <th>Waktu</th>
                  <th>Device</th>
                  <th>Jenis</th>
                  <th>Tingkat</th>
                  <th class="num">Nilai / Ambang</th>
                  <th>Pesan</th>
                </tr>
              </thead>
              <tbody></tbody>
            </table>
          </div>
        </section>

        <!-- P3/D3 Telemetry Log -->
        <section id="sec-log" class="card">
          <div class="card-head">
            <h2 class="card-title">Log Telemetri Inferensi (P3/D3)</h2>
            <span class="card-sub" id="meta-inf">0 baris</span>
          </div>
          <div class="table-wrap">
            <table id="tbl-inf">
              <thead>
                <tr>
                  <th>Waktu</th>
                  <th>Device</th>
                  <th>Mode</th>
                  <th>Sumber</th>
                  <th class="num">CO (ppm)</th>
                  <th class="num">CH4 (ppm)</th>
                  <th class="num">C2H4 (ppm)</th>
                  <th class="num">Latensi (us)</th>
                </tr>
              </thead>
              <tbody></tbody>
            </table>
          </div>
        </section>

        <!-- MQTT Broker Settings -->
        <details id="sec-broker" class="card settings">
          <summary class="card-head">
            <h2 class="card-title">Pengaturan Broker MQTT</h2>
            <span class="mono" style="font-size:12px;color:var(--ink-muted)" id="active-broker-label">memuat… ▾</span>
          </summary>
          <div class="settings-grid">
            <div class="field">
              <label for="preset-broker">Preset Jaringan</label>
              <select id="preset-broker" onchange="terapkanPreset()">
                <option value="cloud">Broker Cloud (.env) — TLS 8883</option>
                <option value="172.20.10.5">HotspotESP (lokal LAN) — 172.20.10.5:1883</option>
                <option value="127.0.0.1">Broker lokal — 127.0.0.1:1883</option>
                <option value="broker.hivemq.com">Beda jaringan (publik) — broker.hivemq.com:1883</option>
              </select>
            </div>
            <div class="field">
              <label for="mqtt-host">Host</label>
              <input id="mqtt-host" type="text" class="mono" value="">
            </div>
            <div class="field">
              <label for="mqtt-port">Port</label>
              <input id="mqtt-port" type="number" class="mono" min="1" max="65535" value="8883">
            </div>
            <button type="button" class="btn btn-dark" onclick="simpanBroker()" style="height:33px">Simpan</button>
          </div>
          <div id="status-broker" class="ota-msg" style="padding:0 18px 14px" role="status" aria-live="polite"></div>
        </details>

        <div class="footer-note">
          <span>Angka laporan resmi berasal dari kueri PostgreSQL (Neon), bukan dasbor ini.</span>
          <span>Auto-refresh setiap 1,5 detik saat aktif</span>
        </div>
      </main>
    </div>
  </div>

<script>
let isPaused = false;
let isFetching = false;
let timerId = null;
let lastInferensi = [];
let selectedFile = null;
let deviceCache = [];
let envBroker = { host: "127.0.0.1", port: 1883 };
const seriesVisible = { co: true, ch4: true, c2h4: true };

function esc(s) {
  return String(s ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
}
function fmtInt(v) {
  const n = Number(v);
  return Number.isFinite(n) ? n.toLocaleString("id-ID") : "—";
}
function fmtNum(v, d = 2) {
  const n = Number(v);
  return Number.isFinite(n) ? n.toLocaleString("id-ID", { minimumFractionDigits: d, maximumFractionDigits: d }) : "—";
}
function fmtDurasi(detik) {
  const s = Math.max(0, Math.floor(Number(detik) || 0));
  if (s < 60) return s + "d";
  const m = Math.floor(s / 60);
  if (m < 60) return m + "m";
  const j = Math.floor(m / 60);
  if (j < 24) return j + "j " + (m % 60) + "m";
  return Math.floor(j / 24) + "h " + (j % 24) + "j";
}
function fmtShortTs(iso) {
  if (!iso) return "—";
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? String(iso) : d.toLocaleTimeString("id-ID", { hour12: false, hour: "2-digit", minute: "2-digit", second: "2-digit" });
}
function fmtDateTs(iso) {
  if (!iso) return "—";
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? String(iso) : d.toLocaleString("id-ID", { day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false });
}
function statusDotHtml(label, tone, clsText = "") {
  return `<span class="status-dot" style="${clsText}"><span class="dot ${tone}" aria-hidden="true"></span><span>${esc(label)}</span></span>`;
}

function setLive(kind, text) {
  const dot = document.getElementById("live-dot");
  dot.className = "dot " + (kind === "error" ? "err" : kind === "paused" ? "" : "ok pulse");
  document.getElementById("live-text").textContent = text;
}

function togglePause() {
  isPaused = !isPaused;
  const btn = document.getElementById("btn-pause");
  btn.textContent = isPaused ? "Lanjutkan" : "Jeda";
  btn.setAttribute("aria-pressed", String(isPaused));
  if (isPaused) {
    if (timerId) { clearInterval(timerId); timerId = null; }
    setLive("paused", "Dijeda");
  } else {
    muat();
    timerId = setInterval(() => { if (!document.hidden) muat(); }, 1500);
  }
}

function fokusUpload() {
  const el = document.getElementById("sec-ota-upload");
  el.scrollIntoView({ behavior: "smooth", block: "center" });
  document.getElementById("ota-file").click();
}

function terapkanPreset() {
  const val = document.getElementById("preset-broker").value;
  if (val === "cloud") {
    document.getElementById("mqtt-host").value = envBroker.host;
    document.getElementById("mqtt-port").value = envBroker.port;
    return;
  }
  document.getElementById("mqtt-host").value = val;
  document.getElementById("mqtt-port").value = 1883;
}

async function muatBroker() {
  try {
    const res = await fetch("/api/mqtt-settings");
    if (!res.ok) return;
    const d = await res.json();
    if (d.env_host) envBroker = { host: d.env_host, port: Number(d.env_port || 8883) };
    if (d.host) document.getElementById("mqtt-host").value = d.host;
    if (d.port) document.getElementById("mqtt-port").value = d.port;
    const lbl = (d.host || "127.0.0.1") + ":" + (d.port || 1883);
    document.getElementById("active-broker-label").textContent = lbl + " ▾";
    document.getElementById("side-broker-addr").textContent = lbl;
    const p = document.getElementById("preset-broker");
    if ([...p.options].some(o => o.value === d.host)) {
      p.value = d.host;
    } else if (d.host === envBroker.host) {
      p.value = "cloud";
    }
  } catch (_) {}
}

async function simpanBroker() {
  const host = document.getElementById("mqtt-host").value.trim();
  const port = Number(document.getElementById("mqtt-port").value || 1883);
  const el = document.getElementById("status-broker");
  el.className = "ota-msg";
  el.textContent = "Menyimpan…";
  try {
    const res = await fetch("/api/mqtt-settings", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ host, port }),
    });
    if (!res.ok) throw new Error("HTTP " + res.status);
    const d = await res.json();
    const lbl = d.host + ":" + d.port;
    document.getElementById("active-broker-label").textContent = lbl + " ▾";
    document.getElementById("side-broker-addr").textContent = lbl;
    el.className = "ota-msg ok";
    el.textContent = "Tersimpan: " + lbl;
  } catch (e) {
    el.className = "ota-msg err";
    el.textContent = "Gagal: " + e.message;
  }
}

/* File picker & drag-drop */
const dz = document.getElementById("ota-dropzone");
dz.addEventListener("dragover", e => { e.preventDefault(); dz.classList.add("drag"); });
dz.addEventListener("dragleave", () => dz.classList.remove("drag"));
dz.addEventListener("drop", e => {
  e.preventDefault();
  dz.classList.remove("drag");
  if (e.dataTransfer.files && e.dataTransfer.files[0]) pilihFile(e.dataTransfer.files[0]);
});

function pilihFile(file) {
  if (!file) return;
  selectedFile = file;
  document.getElementById("ota-file-name").textContent = file.name;
  const kb = (file.size / 1024).toFixed(1);
  const chunks = Math.ceil(file.size / 2048);
  document.getElementById("ota-file-meta").textContent = `${kb} KB · ${chunks} chunk (2048 B)`;
  const m = file.name.match(/v?(\\d+\\.\\d+\\.\\d+)/i);
  if (m && !document.getElementById("ota-version").value.trim()) {
    document.getElementById("ota-version").value = m[1];
  }
}

function fileToBase64(file) {
  return new Promise((resolve, reject) => {
    const r = new FileReader();
    r.onload = () => {
      const s = String(r.result || "");
      resolve(s.includes(",") ? s.split(",")[1] : s);
    };
    r.onerror = reject;
    r.readAsDataURL(file);
  });
}

async function muatRegistri() {
  try {
    const res = await fetch("/api/ota/registri");
    if (!res.ok) {
      document.getElementById("ota-registri").innerHTML = '<div class="card-sub">Registri belum dapat dimuat (koneksi DB cloud terputus).</div>';
      return;
    }
    const rows = await res.json();
    const box = document.getElementById("ota-registri");
    if (!rows.length) {
      box.innerHTML = '<div class="card-sub">Belum ada firmware terdaftar di ota_registri.</div>';
      return;
    }
    const maxCode = Math.max(...rows.map(r => Number(r.fw_version_code) || 0));
    const codeInput = document.getElementById("ota-code");
    if (!codeInput.value) codeInput.value = String(maxCode + 1);
    box.innerHTML = `<div style="font-size:10.5px;font-weight:600;color:var(--ink-muted);text-transform:uppercase;letter-spacing:0.04em;margin-bottom:2px">Registri Firmware</div>` +
      rows.slice(0, 3).map(r => `
        <div class="reg-item">
          <span>v${esc(r.fw_version)} (#${esc(r.fw_version_code)}) · ${esc(r.chunk_count)} chunk</span>
          <button type="button" class="btn" style="height:24px;padding:0 8px;font-size:11px" onclick="isiKode(${Number(r.fw_version_code)}, '${esc(r.fw_version)}')">Pakai</button>
        </div>
      `).join("");
  } catch (_) {}
}

function isiKode(code, ver) {
  document.getElementById("ota-code").value = String(code);
  document.getElementById("ota-version").value = ver;
  document.getElementById("ota-status").className = "ota-msg";
  document.getElementById("ota-status").textContent = `Siap kirim ulang v${ver} (#${code}) tanpa unggah file.`;
}

async function prosesOta(deployAlso) {
  const st = document.getElementById("ota-status");
  const ver = document.getElementById("ota-version").value.trim();
  const code = Number(document.getElementById("ota-code").value || 0);
  const device = document.getElementById("ota-device").value.trim() || "g06-b01";
  const campaign = document.getElementById("ota-campaign").value.trim() || ("ota-" + Date.now());

  if (!code || code < 1) {
    st.className = "ota-msg err";
    st.textContent = "Isi Kode Versi (>= 1) terlebih dahulu.";
    return;
  }

  document.getElementById("btn-reg-only").disabled = true;
  document.getElementById("btn-push-ota").disabled = true;

  try {
    if (selectedFile) {
      if (!ver) throw new Error("Isi Versi FW (mis. 0.2.1) untuk file baru.");
      st.className = "ota-msg";
      st.textContent = "Mengunggah & mendaftarkan " + selectedFile.name + "…";
      const b64 = await fileToBase64(selectedFile);
      const ur = await fetch("/api/ota/upload", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          filename: selectedFile.name,
          content_base64: b64,
          fw_version: ver,
          fw_version_code: code,
          catatan: "Diunggah dari dasbor",
        }),
      });
      const ud = await ur.json();
      if (!ur.ok) throw new Error(ud.error || "Upload gagal");
      selectedFile = null;
      document.getElementById("ota-file-name").textContent = `Terdaftar: v${ud.fw_version} (#${ud.fw_version_code})`;
      document.getElementById("ota-file-meta").textContent = `${ud.chunk_count} chunk · sha256 ${ud.fw_sha256.slice(0, 12)}…`;
      await muatRegistri();
      if (!deployAlso) {
        st.className = "ota-msg ok";
        st.textContent = `Firmware v${ud.fw_version} (#${ud.fw_version_code}) berhasil didaftarkan.`;
        return;
      }
    } else if (!deployAlso) {
      throw new Error("Pilih file .bin terlebih dahulu.");
    }

    st.className = "ota-msg";
    st.textContent = `Memulai kampanye ${campaign} ke ${device}…`;
    const dr = await fetch("/api/ota/deploy", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ device_id: device, campaign_id: campaign, fw_version_code: code }),
    });
    const dd = await dr.json();
    if (!dr.ok) throw new Error(dd.error || "Gagal memulai kampanye OTA");
    st.className = "ota-msg ok";
    st.textContent = `Mengirim #${code} ke ${device} via ${dd.host}:${dd.port}…`;
    pantauOtaStatus();
  } catch (e) {
    st.className = "ota-msg err";
    st.textContent = "Error: " + e.message;
  } finally {
    document.getElementById("btn-reg-only").disabled = false;
    document.getElementById("btn-push-ota").disabled = false;
  }
}

let otaPollId = null;

async function cekOtaStatusSekali() {
  try {
    const d = await (await fetch("/api/ota/status?_=" + Date.now(), { cache: "no-store" })).json();
    const st = document.getElementById("ota-status");
    if (d.state === "running") {
      const startMs = d.ts ? Date.parse(d.ts) : Date.now();
      const elapsed = Math.max(0, Math.floor((Date.now() - startMs) / 1000));
      st.className = "ota-msg";
      st.textContent = `${d.message || "Mengirim OTA…"} (${elapsed} dtk)`;
      return true;
    }
    if (d.state === "done") {
      st.className = "ota-msg ok";
      st.textContent = d.message || "Kampanye OTA selesai dikirim.";
      muat();
      return false;
    }
    if (d.state === "error") {
      st.className = "ota-msg err";
      st.textContent = d.message || "Kampanye OTA gagal.";
      return false;
    }
    return false;
  } catch (_) {
    return false;
  }
}

function pantauOtaStatus() {
  if (otaPollId) { clearInterval(otaPollId); otaPollId = null; }
  otaPollId = setInterval(async () => {
    const stillRunning = await cekOtaStatusSekali();
    if (!stillRunning && otaPollId) {
      clearInterval(otaPollId);
      otaPollId = null;
    }
  }, 1500);
}

/* Chart */
function toggleSeries(key) {
  seriesVisible[key] = !seriesVisible[key];
  const btn = document.querySelector(`.legend-btn[data-series="${key}"]`);
  if (btn) {
    btn.classList.toggle("inactive", !seriesVisible[key]);
    btn.setAttribute("aria-pressed", String(seriesVisible[key]));
  }
  renderChart(lastInferensi);
}

function renderChart(rows) {
  const wrap = document.getElementById("chart-wrap");
  if (!rows || !rows.length) {
    wrap.innerHTML = '<div class="empty">Belum ada data inferensi di rentang ini. Pilih <strong>24 jam terakhir</strong> atau <strong>Semua waktu</strong>.</div>';
    return;
  }
  const pts = [...rows].reverse();
  const W = 720, H = 236;
  const pad = { top: 18, right: 16, bottom: 26, left: 40 };
  const iw = W - pad.left - pad.right;
  const ih = H - pad.top - pad.bottom;

  const meta = [
    { key: "co", field: "co_ppm", color: "#111827", dash: "", area: true },
    { key: "ch4", field: "methane_ppm", color: "#2563eb", dash: "5 4", area: false },
    { key: "c2h4", field: "ethylene_ppm", color: "#d97706", dash: "2 3", area: false },
  ];
  const active = meta.filter(s => seriesVisible[s.key]);
  let maxY = 1;
  active.forEach(s => pts.forEach(p => { const v = Number(p[s.field]); if (Number.isFinite(v) && v > maxY) maxY = v; }));
  maxY *= 1.14;

  const xp = i => pad.left + (pts.length === 1 ? iw / 2 : (i / (pts.length - 1)) * iw);
  const yp = v => pad.top + ih - (Math.max(0, Number(v) || 0) / maxY) * ih;

  let grid = "";
  for (let i = 0; i <= 3; i++) {
    const val = (maxY / 3) * i;
    const y = yp(val).toFixed(1);
    grid += `<line x1="${pad.left}" y1="${y}" x2="${W - pad.right}" y2="${y}" stroke="${i === 0 ? "#d1d5db" : "#e5e7eb"}" stroke-width="1"/>`;
    grid += `<text x="${pad.left - 8}" y="${(Number(y) + 3.5).toFixed(1)}" text-anchor="end" fill="#6b7280" font-size="10" font-family="Fira Code, monospace">${val.toFixed(maxY >= 20 ? 0 : 1)}</text>`;
  }

  let xLbl = "";
  const nLbl = Math.min(5, pts.length);
  for (let i = 0; i < nLbl; i++) {
    const idx = nLbl === 1 ? 0 : Math.round((i / (nLbl - 1)) * (pts.length - 1));
    xLbl += `<text x="${xp(idx).toFixed(1)}" y="${H - 6}" text-anchor="middle" fill="#6b7280" font-size="10" font-family="Fira Code, monospace">${esc(fmtShortTs(pts[idx].ts_efektif))}</text>`;
  }

  let paths = "";
  active.forEach(s => {
    if (pts.length === 1) {
      paths += `<circle cx="${xp(0).toFixed(1)}" cy="${yp(pts[0][s.field]).toFixed(1)}" r="4" fill="${s.color}"/>`;
      return;
    }
    const d = pts.map((p, i) => `${i === 0 ? "M" : "L"}${xp(i).toFixed(1)},${yp(p[s.field]).toFixed(1)}`).join(" ");
    if (s.area) {
      const by = yp(0).toFixed(1);
      paths += `<path d="${d} L${xp(pts.length - 1).toFixed(1)},${by} L${xp(0).toFixed(1)},${by} Z" fill="#111827" fill-opacity="0.05"/>`;
    }
    paths += `<path d="${d}" fill="none" stroke="${s.color}" stroke-width="1.8" stroke-linejoin="round" stroke-linecap="round"${s.dash ? ` stroke-dasharray="${s.dash}"` : ""}/>`;
    const last = pts[pts.length - 1];
    paths += `<circle cx="${xp(pts.length - 1).toFixed(1)}" cy="${yp(last[s.field]).toFixed(1)}" r="3.5" fill="#fff" stroke="${s.color}" stroke-width="1.8"/>`;
  });

  if (seriesVisible.co && pts.length > 1) {
    let pi = 0;
    pts.forEach((p, i) => { if (Number(p.co_ppm) > Number(pts[pi].co_ppm)) pi = i; });
    const pv = Number(pts[pi].co_ppm) || 0;
    if (pv > 0) {
      const px = xp(pi), py = yp(pv);
      paths += `<circle cx="${px.toFixed(1)}" cy="${py.toFixed(1)}" r="3.2" fill="#111827"/>`;
      const tx = px > W - 120 ? px - 8 : px + 8;
      const anchor = px > W - 120 ? "end" : "start";
      paths += `<text x="${tx.toFixed(1)}" y="${Math.max(12, py + 3).toFixed(1)}" text-anchor="${anchor}" fill="#4b5563" font-size="10" font-family="Fira Code, monospace">puncak ${fmtNum(pv, 1)}</text>`;
    }
  }

  wrap.innerHTML = `
    <svg id="gas-svg" class="chart-svg" viewBox="0 0 ${W} ${H}" role="img" aria-label="Grafik konsentrasi gas CO, CH4, C2H4">
      ${grid}${xLbl}${paths}
      <line id="ch" x1="0" y1="${pad.top}" x2="0" y2="${pad.top + ih}" stroke="#9ca3af" stroke-width="1" stroke-dasharray="3 3" visibility="hidden"/>
      <rect id="hit" x="${pad.left}" y="${pad.top}" width="${iw}" height="${ih}" fill="transparent" style="cursor:crosshair"/>
    </svg>
    <div id="tt" class="chart-tt" aria-hidden="true"></div>
  `;

  const svg = document.getElementById("gas-svg");
  const hit = document.getElementById("hit");
  const ch = document.getElementById("ch");
  const tt = document.getElementById("tt");
  hit.addEventListener("mousemove", evt => {
    const r = svg.getBoundingClientRect();
    const rx = ((evt.clientX - r.left) / r.width) * W;
    const idx = Math.round(Math.max(0, Math.min(1, (rx - pad.left) / iw)) * (pts.length - 1));
    const p = pts[idx];
    ch.setAttribute("x1", xp(idx).toFixed(1));
    ch.setAttribute("x2", xp(idx).toFixed(1));
    ch.setAttribute("visibility", "visible");
    tt.innerHTML = `
      <div class="tt-head">${esc(fmtDateTs(p.ts_efektif))} · <span class="mono">${esc(p.device_id)}</span></div>
      <div class="tt-row"><span>CO</span><span class="mono">${fmtNum(p.co_ppm)} ppm</span></div>
      <div class="tt-row"><span style="color:#2563eb">CH4</span><span class="mono">${fmtNum(p.methane_ppm)} ppm</span></div>
      <div class="tt-row"><span style="color:#d97706">C2H4</span><span class="mono">${fmtNum(p.ethylene_ppm)} ppm</span></div>
      <div class="tt-row" style="color:#6b7280;margin-top:4px"><span>Latensi</span><span class="mono">${fmtInt(p.latensi_inferensi_us)} us</span></div>
    `;
    const wr = wrap.getBoundingClientRect();
    let left = evt.clientX - wr.left + 12;
    if (left + 184 > wr.width) left = evt.clientX - wr.left - 184;
    tt.style.left = Math.max(8, left) + "px";
    tt.style.top = "14px";
    tt.classList.add("visible");
  });
  hit.addEventListener("mouseleave", () => { ch.setAttribute("visibility", "hidden"); tt.classList.remove("visible"); });
}

async function muat() {
  if (isFetching) return;
  isFetching = true;
  const menit = document.getElementById("rentang").value;
  try {
    const res = await fetch("/api/ringkasan?menit=" + encodeURIComponent(menit) + "&_=" + Date.now(), { cache: "no-store" });
    if (!res.ok) {
      let msg = "HTTP " + res.status;
      try {
        const errBody = await res.json();
        if (errBody && errBody.error) msg = errBody.error;
      } catch (_) {}
      throw new Error(msg);
    }
    const d = await res.json();

    // D5 Strip
    const p = d.penerimaan || { diterima: 0, ditolak: 0, duplikat: 0, laju_penolakan_persen: 0 };
    const total = (Number(p.diterima) || 0) + (Number(p.ditolak) || 0) + (Number(p.duplikat) || 0);
    const pOk = total ? fmtNum((p.diterima / total) * 100, 1) : "0,0";
    const pErr = total ? fmtNum((p.ditolak / total) * 100, 1) : "0,0";
    const pDup = total ? fmtNum((p.duplikat / total) * 100, 1) : "0,0";
    document.getElementById("sec-kpi").innerHTML = `
      <div class="kpi-cell"><div class="kpi-lbl"><span class="dot ok"></span>Pesan diterima (D5)</div><div class="kpi-val">${esc(fmtInt(p.diterima))}</div><div class="kpi-sub">${pOk}% dari ${esc(fmtInt(total))} msg</div></div>
      <div class="kpi-cell"><div class="kpi-lbl"><span class="dot err"></span>Ditolak / surat mati</div><div class="kpi-val">${esc(fmtInt(p.ditolak))}</div><div class="kpi-sub">${pErr}% · validasi skema</div></div>
      <div class="kpi-cell"><div class="kpi-lbl"><span class="dot warn"></span>Duplikat dibuang</div><div class="kpi-val">${esc(fmtInt(p.duplikat))}</div><div class="kpi-sub">${pDup}% · idempotensi</div></div>
      <div class="kpi-cell"><div class="kpi-lbl">Laju penolakan</div><div class="kpi-val">${esc(fmtNum(p.laju_penolakan_persen, 2))}%</div><div class="kpi-sub">target &lt; 5% (uji beban aktif)</div></div>
    `;

    // D3 Chart + Inline stats
    lastInferensi = d.inferensi || [];
    document.getElementById("chart-sub").textContent = lastInferensi.length ? `${lastInferensi.length} sampel terakhir · ${lastInferensi[0].device_id}` : "Tidak ada sampel di rentang ini";
    if (lastInferensi.length) {
      const l = lastInferensi[0];
      document.getElementById("inline-stats").innerHTML = `
        <div><div class="istat-lbl">CO terakhir</div><div class="istat-val">${esc(fmtNum(l.co_ppm))} ppm</div></div>
        <div><div class="istat-lbl">CH4 terakhir</div><div class="istat-val">${esc(fmtNum(l.methane_ppm))} ppm</div></div>
        <div><div class="istat-lbl">C2H4 terakhir</div><div class="istat-val">${esc(fmtNum(l.ethylene_ppm))} ppm</div></div>
        <div><div class="istat-lbl">Latensi inferensi</div><div class="istat-val">${esc(fmtInt(l.latensi_inferensi_us))} us</div></div>
      `;
    }
    renderChart(lastInferensi);

    // D1-D2
    const perangkat = d.perangkat || [];
    deviceCache = perangkat;
    document.getElementById("nav-dev-cnt").textContent = String(perangkat.length);
    document.getElementById("meta-dev").textContent = `${perangkat.length} unit`;
    const devSel = document.getElementById("ota-device");
    const curDev = devSel.value;
    if (perangkat.length) {
      devSel.innerHTML = perangkat.map(r => `<option value="${esc(r.device_id)}">${esc(r.device_id)}</option>`).join("");
      if (perangkat.some(r => r.device_id === curDev)) devSel.value = curDev;
    }
    document.querySelector("#tbl-perangkat tbody").innerHTML = perangkat.length ? perangkat.map(r => {
      const st = r.status_online === "online"
        ? statusDotHtml("Daring", "ok")
        : (r.alasan_online === "will" ? statusDotHtml("Hilang kontak", "err", "color:var(--err-text)") : statusDotHtml("Shutdown", "", "color:var(--ink-sec)"));
      return `<tr>
        <td class="mono" style="font-weight:600">${esc(r.device_id)}</td>
        <td>${st}</td>
        <td class="mono" style="color:var(--ink-sec)">${esc(r.fw_version_telemetri || "—")}</td>
        <td class="mono" style="color:var(--ink-sec)">${esc(r.slot_aktif || "—")}</td>
        <td class="mono" style="color:var(--ink-muted)" title="${esc(r.terakhir_dilihat)}">${esc(fmtDateTs(r.terakhir_dilihat))}</td>
      </tr>`;
    }).join("") : '<tr><td colspan="5" class="empty">Belum ada perangkat terdaftar.</td></tr>';

    // D4 OTA
    const ota = d.ota || [];
    const nMandek = ota.filter(r => r.mandek).length;
    const navOta = document.getElementById("nav-ota-meta");
    navOta.textContent = nMandek ? `${nMandek} mandek` : "D4";
    navOta.className = "nav-meta" + (nMandek ? " warn" : "");
    document.getElementById("meta-ota").innerHTML = nMandek ? statusDotHtml(`${nMandek} mandek`, "warn", "color:var(--warn-text);font-weight:500") : "Normal";
    document.querySelector("#tbl-ota tbody").innerHTML = ota.length ? ota.map(r => {
      const done = Number(r.chunk_diterima) || 0;
      const totRaw = Number(r.chunk_total) || 0;
      const tot = totRaw || 1;
      const pct = totRaw ? Math.min(100, Math.round((done / tot) * 100)) : 0;
      return `<tr class="${r.mandek ? "row-warn" : ""}">
        <td class="mono" style="font-weight:600">${esc(r.device_id)}</td>
        <td><div class="mono" style="font-size:11.5px;font-weight:500">${esc(r.campaign_id || "—")}</div><div class="mono" style="font-size:10px;color:var(--ink-muted)">${esc(r.state)}</div></td>
        <td><div class="prog"><div class="prog-track"><div class="prog-fill ${r.mandek ? "warn" : ""}" style="width:${pct}%"></div></div><span class="mono" style="font-size:11px;color:var(--ink-muted)">${totRaw ? `${done}/${totRaw}` : "—"}</span></div></td>
        <td class="mono" style="color:var(--ink-muted)" title="${esc(r.lama_detik)} detik">${esc(fmtDurasi(r.lama_detik))}</td>
        <td>${r.mandek ? statusDotHtml("Mandek", "warn", "color:var(--warn-text);font-weight:600") : statusDotHtml("Normal", "ok", "color:var(--ink-sec)")}</td>
      </tr>`;
    }).join("") : '<tr><td colspan="5" class="empty">Belum ada kampanye OTA tercatat.</td></tr>';

    // D6 Alarm
    const alarm = d.alarm || [];
    const navAl = document.getElementById("nav-alarm-cnt");
    navAl.textContent = String(alarm.length);
    navAl.className = "nav-meta" + (alarm.length ? " err" : "");
    document.getElementById("meta-alarm").textContent = `${alarm.length} kejadian`;
    document.querySelector("#tbl-alarm tbody").innerHTML = alarm.length ? alarm.map(r => {
      const low = String(r.tingkat || "").toLowerCase();
      const tone = (low.includes("kritis") || low.includes("bahaya")) ? "err" : "warn";
      const clr = tone === "err" ? "color:var(--err-text)" : "color:var(--warn-text)";
      return `<tr>
        <td class="mono" style="color:var(--ink-muted);white-space:nowrap">${esc(fmtDateTs(r.ts_efektif))}</td>
        <td class="mono" style="font-weight:600">${esc(r.device_id)}</td>
        <td class="mono">${esc(r.jenis)}</td>
        <td>${statusDotHtml(r.tingkat, tone, clr)}</td>
        <td class="num">${esc(fmtNum(r.nilai_pemicu, 1))} / ${esc(fmtNum(r.ambang, 1))}</td>
        <td class="msg-cell">${esc(r.pesan_bersih)}</td>
      </tr>`;
    }).join("") : '<tr><td colspan="6" class="empty">Tidak ada alarm tercatat.</td></tr>';

    // P3/D3 Log
    document.getElementById("meta-inf").textContent = `${lastInferensi.length} baris`;
    document.querySelector("#tbl-inf tbody").innerHTML = lastInferensi.length ? lastInferensi.map(r => `
      <tr>
        <td class="mono" style="color:var(--ink-muted);white-space:nowrap" title="${esc(r.ts_efektif)}">${esc(fmtDateTs(r.ts_efektif))}</td>
        <td class="mono" style="font-weight:600">${esc(r.device_id)}</td>
        <td style="color:var(--ink-sec)">${esc(r.mode)}</td>
        <td>${r.synthetic ? statusDotHtml("synthetic", "warn", "color:var(--warn-text)") : statusDotHtml("real", "ok", "color:var(--ink-sec)")}</td>
        <td class="num" title="${esc(r.co_ppm)}">${esc(fmtNum(r.co_ppm, 2))}</td>
        <td class="num" title="${esc(r.methane_ppm)}">${esc(fmtNum(r.methane_ppm, 2))}</td>
        <td class="num" title="${esc(r.ethylene_ppm)}">${esc(fmtNum(r.ethylene_ppm, 2))}</td>
        <td class="num" style="color:var(--ink-sec)">${esc(fmtInt(r.latensi_inferensi_us))}</td>
      </tr>
    `).join("") : '<tr><td colspan="8" class="empty">Tidak ada baris inferensi di rentang ini.</td></tr>';

    if (!isPaused) setLive("live", "Live · " + new Date().toLocaleTimeString("id-ID", { hour12: false }));
  } catch (err) {
    const msg = (err && err.message && err.message.toLowerCase().includes("neon"))
      ? "DB cloud terputus · coba ulang…"
      : "Gagal memuat · coba ulang…";
    setLive("error", msg);
  } finally {
    isFetching = false;
  }
}

muatBroker();
muatRegistri();
muat();
cekOtaStatusSekali().then(running => { if (running) pantauOtaStatus(); });
timerId = setInterval(() => { if (!isPaused && !document.hidden) muat(); }, 1500);
document.addEventListener("visibilitychange", () => { if (!document.hidden && !isPaused) muat(); });
</script>
</body>
</html>
"""

_OTA_JOB_LOCK = threading.Lock()
_OTA_JOB: dict[str, Any] = {"state": "idle", "message": "", "ts": ""}


def _set_ota_job(state: str, message: str) -> None:
    with _OTA_JOB_LOCK:
        _OTA_JOB["state"] = state
        _OTA_JOB["message"] = message
        _OTA_JOB["ts"] = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _cari_python_mqtt() -> str:
    try:
        import paho.mqtt.client  # noqa: F401
        return sys.executable
    except Exception:
        pass
    kandidat = [
        "/Users/moreno/miniconda3/envs/datamining/bin/python3",
        "/Users/moreno/miniconda3/bin/python3",
    ]
    for p in kandidat:
        if Path(p).exists():
            return p
    return sys.executable


def _dapatkan_dsn(dsn: str | Path | None = None) -> str:
    if isinstance(dsn, Path):
        target = (os.getenv("DATABASE_URL") or "").strip()
    else:
        target = (dsn or os.getenv("DATABASE_URL") or "").strip()
    if not target:
        raise KoneksiDBError("DATABASE_URL belum diatur di berkas .env.")
    if "USER:PASSWORD@" in target or "ep-your-project" in target:
        raise KoneksiDBError(
            "DATABASE_URL di .env masih placeholder. Ganti dengan Connection String asli dari dashboard Neon Anda."
        )
    return target


def _jalankan_dengan_neon(dsn: str | Path | None, operasi):
    """Menjalankan query read-only terhadap Neon dengan 1x retry otomatis bila koneksi terputus."""
    global _DB_CONN, _DB_CONN_DSN
    if psycopg is None or dict_row is None:
        raise KoneksiDBError("Pustaka psycopg belum terpasang (`pip install psycopg[binary]`).")
    target_dsn = _dapatkan_dsn(dsn)
    with _DB_LOCK:
        for percobaan in range(2):
            try:
                if _DB_CONN is None or getattr(_DB_CONN, "closed", False) or _DB_CONN_DSN != target_dsn:
                    if _DB_CONN is not None:
                        try:
                            _DB_CONN.close()
                        except Exception:
                            pass
                    _DB_CONN = psycopg.connect(
                        target_dsn,
                        autocommit=True,
                        row_factory=dict_row,
                        connect_timeout=8,
                        keepalives=1,
                        keepalives_idle=30,
                        keepalives_interval=10,
                        keepalives_count=5,
                    )
                    _DB_CONN_DSN = target_dsn
                return operasi(_DB_CONN)
            except (psycopg.OperationalError, psycopg.InterfaceError, OSError) as exc:
                if _DB_CONN is not None:
                    try:
                        _DB_CONN.close()
                    except Exception:
                        pass
                _DB_CONN = None
                if percobaan == 1:
                    raise KoneksiDBError(f"Koneksi ke database cloud Neon terputus: {exc}") from exc


def ambil_registri_ota(dsn: str | Path | None = None) -> list[dict[str, Any]]:
    def _query(conn: Any) -> list[dict[str, Any]]:
        try:
            rows = conn.execute(
                """
                SELECT fw_version, fw_version_code, fw_sha256, fw_size_byte, chunk_count, path_biner, dibuat_pada
                FROM ota_registri
                ORDER BY fw_version_code DESC
                """
            ).fetchall()
            return [dict(r) for r in rows]
        except psycopg.errors.UndefinedTable:
            return []

    return _jalankan_dengan_neon(dsn, _query)


def _ringkasan_kosong() -> dict[str, Any]:
    return {
        "penerimaan": {"diterima": 0, "ditolak": 0, "duplikat": 0, "laju_penolakan_persen": 0.0},
        "perangkat": [],
        "ota": [],
        "inferensi": [],
        "alarm": [],
    }


def ambil_ringkasan(dsn: str | Path | None = None, menit: int = 60, batas_mandek_s: int = 300) -> dict[str, Any]:
    def _query(conn: Any) -> dict[str, Any]:
        cnt = {"diterima": 0, "ditolak": 0, "duplikat": 0}
        try:
            for row in conn.execute("SELECT hasil, COUNT(*) AS jml FROM penghitung_penerimaan GROUP BY hasil").fetchall():
                cnt[row["hasil"]] = int(row["jml"])
        except psycopg.errors.UndefinedTable:
            return _ringkasan_kosong()

        total = cnt["diterima"] + cnt["ditolak"] + cnt["duplikat"]
        laju = round((cnt["ditolak"] / total) * 100.0, 2) if total > 0 else 0.0

        perangkat = [dict(r) for r in conn.execute("SELECT * FROM perangkat ORDER BY device_id ASC").fetchall()]

        if menit > 0:
            batas_iso = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(minutes=menit)).strftime("%Y-%m-%dT%H:%M:%SZ")
            inf_rows = conn.execute(
                """
                SELECT ts_efektif, device_id, mode, synthetic, co_ppm, methane_ppm, ethylene_ppm, latensi_inferensi_us
                FROM telemetri_inferensi
                WHERE ts_efektif >= %s
                ORDER BY ts_efektif DESC LIMIT 50
                """,
                (batas_iso,),
            ).fetchall()
        else:
            inf_rows = conn.execute(
                """
                SELECT ts_efektif, device_id, mode, synthetic, co_ppm, methane_ppm, ethylene_ppm, latensi_inferensi_us
                FROM telemetri_inferensi
                ORDER BY ts_efektif DESC LIMIT 50
                """
            ).fetchall()

        ota_by_device: dict[str, dict[str, Any]] = {}
        # Prefer latest meaningful (non-IDLE) status per device so post-reboot IDLE
        # does not immediately hide CONFIRMED/FAILED/ROLLED_BACK in D4.
        ota_rows = conn.execute(
            """
            SELECT o1.device_id, o1.campaign_id, o1.state, o1.chunk_diterima, o1.chunk_total, o1.ts_terima
            FROM ota_status_riwayat o1
            INNER JOIN (
                SELECT device_id, MAX(id) AS max_id
                FROM ota_status_riwayat
                WHERE state != 'IDLE'
                GROUP BY device_id
            ) o2 ON o1.id = o2.max_id
            ORDER BY o1.device_id ASC
            """
        ).fetchall()
        for r in ota_rows:
            ota_by_device[r["device_id"]] = dict(r)

        # Include devices that only ever reported IDLE
        idle_rows = conn.execute(
            """
            SELECT o1.device_id, o1.campaign_id, o1.state, o1.chunk_diterima, o1.chunk_total, o1.ts_terima
            FROM ota_status_riwayat o1
            INNER JOIN (
                SELECT device_id, MAX(id) AS max_id FROM ota_status_riwayat GROUP BY device_id
            ) o2 ON o1.id = o2.max_id
            """
        ).fetchall()
        for r in idle_rows:
            if r["device_id"] not in ota_by_device:
                ota_by_device[r["device_id"]] = dict(r)

        try:
            kamp_rows = conn.execute(
                """
                SELECT k.device_id, k.campaign_id, k.status_akhir AS state,
                       0 AS chunk_diterima, COALESCE(reg.chunk_count, 0) AS chunk_total,
                       k.mulai_pada AS ts_terima
                FROM ota_kampanye k
                INNER JOIN (
                    SELECT device_id, MAX(mulai_pada) AS max_ts FROM ota_kampanye GROUP BY device_id
                ) k2 ON k.device_id = k2.device_id AND k.mulai_pada = k2.max_ts
                LEFT JOIN ota_registri reg ON reg.fw_version_code = k.fw_version_code
                """
            ).fetchall()
            for r in kamp_rows:
                d = dict(r)
                existing = ota_by_device.get(d["device_id"])
                if existing is None or str(d["ts_terima"] or "") > str(existing.get("ts_terima") or ""):
                    ota_by_device[d["device_id"]] = d
                elif existing and not existing.get("campaign_id") and existing.get("state") in ("CONFIRMED", "ROLLED_BACK", "FAILED"):
                    existing["campaign_id"] = d["campaign_id"]
                    if not existing.get("chunk_total") and d.get("chunk_total"):
                        existing["chunk_total"] = d["chunk_total"]
                        if existing["state"] == "CONFIRMED":
                            existing["chunk_diterima"] = d["chunk_total"]
        except psycopg.errors.UndefinedTable:
            pass

        sekarang = dt.datetime.now(dt.timezone.utc)
        ota_list = []
        for dev_id in sorted(ota_by_device.keys()):
            d = ota_by_device[dev_id]
            try:
                ts_raw = str(d["ts_terima"]).strip()
                if ts_raw.endswith("Z"):
                    ts_raw = ts_raw[:-1] + "+00:00"
                t_st = dt.datetime.fromisoformat(ts_raw).astimezone(dt.timezone.utc)
                lama = int((sekarang - t_st).total_seconds())
            except (ValueError, TypeError):
                lama = 0
            d["lama_detik"] = max(lama, 0)
            d["mandek"] = d["state"] in ("DOWNLOADING", "VERIFYING", "SELF_TEST") and lama > batas_mandek_s
            ota_list.append(d)

        alarm_rows = conn.execute(
            """
            SELECT ts_efektif, device_id, jenis, tingkat, nilai_pemicu, ambang, pesan_bersih
            FROM kejadian_alarm ORDER BY id DESC LIMIT 50
            """
        ).fetchall()

        return {
            "penerimaan": {**cnt, "laju_penolakan_persen": laju},
            "perangkat": perangkat,
            "ota": ota_list,
            "inferensi": [dict(r) for r in inf_rows],
            "alarm": [dict(r) for r in alarm_rows],
        }

    return _jalankan_dengan_neon(dsn, _query)


def _baca_broker(cfg_broker: Path) -> dict[str, Any]:
    env_host = (os.getenv("IOT5_MQTT_HOST") or "127.0.0.1").strip()
    env_port = int(os.getenv("IOT5_MQTT_PORT") or "1883")
    env_tls = _parse_bool(os.getenv("IOT5_MQTT_TLS"), default=(env_port == 8883))
    if cfg_broker.exists():
        try:
            d = json.loads(cfg_broker.read_text(encoding="utf-8"))
            host = str(d.get("host", env_host)).strip() or env_host
            port = int(d.get("port", env_port))
            return {
                "host": host,
                "port": port,
                "tls": bool(d.get("tls", port == 8883 or (host == env_host and env_tls))),
                "env_host": env_host,
                "env_port": env_port,
            }
        except Exception:
            pass
    return {
        "host": env_host,
        "port": env_port,
        "tls": env_tls,
        "env_host": env_host,
        "env_port": env_port,
    }


def buat_handler(dsn: str | None = None):
    cfg_broker = DEFAULT_MQTT_CFG

    class Handler(BaseHTTPRequestHandler):
        def _send_json(self, code: int, payload: Any) -> None:
            out = json.dumps(payload).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store, no-cache, must-revalidate, max-age=0")
            self.send_header("Pragma", "no-cache")
            self.send_header("Content-Length", str(len(out)))
            self.end_headers()
            self.wfile.write(out)

        def _read_json(self) -> dict[str, Any]:
            ln = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(ln)
            return json.loads(raw.decode("utf-8")) if raw else {}

        def do_POST(self):
            parsed = urlparse(self.path)
            if parsed.path == "/api/mqtt-settings":
                try:
                    data = self._read_json()
                except Exception:
                    data = {}
                broker_def = _baca_broker(cfg_broker)
                host = str(data.get("host", broker_def["env_host"])).strip() or broker_def["env_host"]
                port = int(data.get("port", broker_def["env_port"]))
                use_tls = bool(data.get("tls", port == 8883 or (host == broker_def["env_host"] and broker_def["tls"])))
                cfg = {"host": host, "port": port, "tls": use_tls}
                cfg_broker.parent.mkdir(parents=True, exist_ok=True)
                cfg_broker.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
                self._send_json(200, cfg)
                return

            if parsed.path == "/api/ota/upload":
                try:
                    data = self._read_json()
                    raw_name = Path(str(data.get("filename", "firmware.bin"))).name
                    safe_name = re.sub(r"[^A-Za-z0-9._-]", "_", raw_name)
                    if not safe_name.lower().endswith(".bin"):
                        raise ValueError("Hanya file biner .bin yang didukung.")
                    fw_version = str(data.get("fw_version", "")).strip()
                    fw_code = int(data.get("fw_version_code", 0))
                    if not fw_version or fw_code < 1:
                        raise ValueError("fw_version dan fw_version_code (>= 1) wajib diisi.")
                    b64 = str(data.get("content_base64", "")).strip()
                    if not b64:
                        raise ValueError("Konten file .bin kosong.")
                    blob = base64.b64decode(b64)
                    if len(blob) == 0:
                        raise ValueError("File .bin kosong.")
                    BINER_DIR.mkdir(parents=True, exist_ok=True)
                    dest = BINER_DIR / safe_name
                    dest.write_bytes(blob)

                    if server_ota is None:
                        raise RuntimeError("Modul server_ota.py tidak tersedia.")
                    conn = server_ota.buka_db(_dapatkan_dsn(dsn))
                    try:
                        info = server_ota.daftar_firmware(
                            conn,
                            dest,
                            fw_version,
                            fw_code,
                            catatan=str(data.get("catatan", "Diunggah dari dasbor")),
                        )
                    finally:
                        conn.close()
                    self._send_json(200, info)
                except KoneksiDBError as exc:
                    self._send_json(503, {"error": str(exc)})
                except Exception as exc:
                    self._send_json(400, {"error": str(exc)})
                return

            if parsed.path == "/api/ota/deploy":
                try:
                    data = self._read_json()
                    device_id = str(data.get("device_id", "g06-b01")).strip() or "g06-b01"
                    campaign_id = str(data.get("campaign_id", "")).strip()
                    fw_code = int(data.get("fw_version_code", 0))
                    tenant = str(data.get("tenant", os.getenv("IOT5_TENANT", "g06"))).strip() or "g06"
                    laju = float(data.get("laju", 5.0))
                    if not campaign_id or fw_code < 1:
                        raise ValueError("campaign_id dan fw_version_code wajib diisi.")
                    broker = _baca_broker(cfg_broker)
                    host = str(data.get("host", broker["host"])).strip() or broker["host"]
                    port = int(data.get("port", broker["port"]))
                    use_tls = bool(data.get("tls", broker.get("tls", port == 8883)))

                    py_bin = _cari_python_mqtt()
                    cmd = [
                        py_bin,
                        str(OTA_SCRIPT),
                        "--dsn", _dapatkan_dsn(dsn),
                        "kampanye",
                        "--host", host,
                        "--port", str(port),
                        "--tls" if use_tls else "--no-tls",
                        "--tenant", tenant,
                        "--device", device_id,
                        "--campaign", campaign_id,
                        "--kode", str(fw_code),
                        "--laju", str(laju),
                    ]
                    _set_ota_job("running", f"Mengirim kampanye {campaign_id} (#{fw_code}) ke {device_id}…")

                    def _worker() -> None:
                        try:
                            res = subprocess.run(cmd, cwd=str(ROOT_DIR), capture_output=True, text=True, timeout=600)
                            if res.returncode == 0:
                                _set_ota_job("done", f"Selesai kirim {campaign_id} (#{fw_code}) ke {device_id} lewat {host}:{port}.")
                            else:
                                err = (res.stderr or res.stdout or f"exit {res.returncode}").strip().splitlines()[-1]
                                _set_ota_job("error", f"Gagal: {err}")
                        except Exception as e:
                            _set_ota_job("error", f"Gagal: {e}")

                    threading.Thread(target=_worker, daemon=True).start()
                    self._send_json(200, {
                        "status": "started",
                        "campaign_id": campaign_id,
                        "device_id": device_id,
                        "fw_version_code": fw_code,
                        "host": host,
                        "port": port,
                    })
                except KoneksiDBError as exc:
                    self._send_json(503, {"error": str(exc)})
                except Exception as exc:
                    self._send_json(400, {"error": str(exc)})
                return

            self._send_json(404, {"error": "Endpoint tidak ditemukan"})

        def do_GET(self):
            parsed = urlparse(self.path)
            if parsed.path == "/api/mqtt-settings":
                self._send_json(200, _baca_broker(cfg_broker))
                return
            if parsed.path == "/api/ota/registri":
                try:
                    self._send_json(200, ambil_registri_ota(dsn))
                except KoneksiDBError as exc:
                    self._send_json(503, {"error": str(exc)})
                return
            if parsed.path == "/api/ota/status":
                with _OTA_JOB_LOCK:
                    self._send_json(200, dict(_OTA_JOB))
                return
            if parsed.path == "/api/ringkasan":
                qs = parse_qs(parsed.query)
                try:
                    menit = int(qs.get("menit", ["60"])[0])
                except ValueError:
                    menit = 60
                try:
                    self._send_json(200, ambil_ringkasan(dsn, menit=menit))
                except KoneksiDBError as exc:
                    self._send_json(503, {"error": str(exc), "db_error": True})
                return

            body = HTML_DASBOR.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format, *args):
            return

    return Handler


def main() -> int:
    _muat_dotenv()

    parser = argparse.ArgumentParser(description="Dasbor Pemantauan & OTA Kelas 5C (Neon PostgreSQL)")
    parser.add_argument("--host", default=os.getenv("IOT5_DASBOR_HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=int(os.getenv("IOT5_DASBOR_PORT", "8080")))
    parser.add_argument("--dsn", "--db", dest="dsn", default=os.getenv("DATABASE_URL", ""))
    args = parser.parse_args()

    try:
        _jalankan_dengan_neon(args.dsn, lambda c: c.execute("SELECT 1").fetchone())
        print("[DASBOR] Terhubung ke database cloud Neon PostgreSQL.", flush=True)
    except Exception as exc:
        print(
            f"[DASBOR] Peringatan: belum bisa terhubung ke Neon ({exc}). "
            "Server lokal tetap berjalan dan akan mencoba ulang otomatis.",
            file=sys.stderr,
            flush=True,
        )

    srv = ThreadingHTTPServer((args.host, args.port), buat_handler(args.dsn))
    print(f"[DASBOR] Berjalan di http://{args.host}:{args.port} (Sumber data: Neon PostgreSQL)", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\n[DASBOR] Dihentikan.")
    finally:
        global _DB_CONN
        if _DB_CONN is not None:
            try:
                _DB_CONN.close()
            except Exception:
                pass
            _DB_CONN = None
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
