#!/usr/bin/env python3
"""Generates the standalone interactive Bühlmann ZH-L16C + GF Dive Planner Dashboard.

Features:
- Light Mode default (#FAFAF9 / #FFFFFF / #1C1917) with Dark Mode (#0D0E11 / #16171D / #ECE8E2)
  and a segmented theme mode switcher (#theme-btn-light, #theme-btn-dark, #theme-btn-system)
  persisted in localStorage.
- Typography: DM Sans (UI), Instrument Serif (display headers), and IBM Plex Mono
  with tabular-nums for all telemetry, decompression tables, and 16-compartment matrices.
- Semantic palette: #0D9488 (Teal), #D97706 (Amber), #4F46E5 (Indigo), #059669 (Emerald),
  #E11D48 (Rose).
- Embeds precomputed benchmark profiles from zhl16c_planner.py alongside a client-side
  ZH-L16C + Gradient Factors and Diver Utility mathematical engine.
"""

from __future__ import annotations

import json
from pathlib import Path
import sys
from typing import Any, Dict, List

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from scripts import zhl16c_planner as planner


def _encode_script_json(payload: Any) -> str:
    """Serializes JSON safely for embedding inside an inline HTML <script> block."""
    return (
        json.dumps(payload, separators=(",", ":"))
        .replace("&", "\\u0026")
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("\u2028", "\\u2028")
        .replace("\u2029", "\\u2029")
    )


def _build_embedded_constants() -> Dict[str, Any]:
    return {
        "P0_BAR": planner.P0_BAR,
        "P0_PSI": planner.P0_PSI,
        "P_H2O_BAR": planner.P_H2O_BAR,
        "AIR_F_O2": planner.AIR_F_O2,
        "AIR_F_N2": planner.AIR_F_N2,
        "K_MSW_BAR": planner.K_MSW_BAR,
        "K_FSW_BAR": planner.K_FSW_BAR,
        "K_MFW_BAR": planner.K_MFW_BAR,
        "K_FFW_BAR": planner.K_FFW_BAR,
        "RHO_O2_STP": planner.RHO_O2_STP,
        "RHO_N2_STP": planner.RHO_N2_STP,
        "RHO_HE_STP": planner.RHO_HE_STP,
        "CUFT_TO_LITERS": planner.CUFT_TO_LITERS,
        "ZHL16C_1B": list(planner.ZHL16C_COMP_1B),
        "ZHL16C_1A": list(planner.ZHL16C_COMP_1A),
        "ZHL16C_REST": [list(row) for row in planner.ZHL16C_COMPARTMENTS_2_TO_16],
        "NOAA_SEGMENTS": [list(seg) for seg in planner.NOAA_CNS_SEGMENTS],
        "CYLINDER_ID_PATTERN": planner.CYLINDER_ID_PATTERN.pattern,
        "UNSAFE_OBJECT_KEYS": sorted(planner.UNSAFE_OBJECT_KEYS),
        "SAFETY_VERIFICATION_NOTICE": planner.SAFETY_VERIFICATION_NOTICE,
        "UNIT_DEFAULTS": {
            "imperial": planner._unit_defaults("feet", "cuft"),
            "metric": planner._unit_defaults("meters", "liters"),
        },
    }


def load_precomputed_benchmarks() -> Dict[str, Any]:
    """Loads synthetic_dive_profiles.json and computes full plans and utility benchmarks."""
    profiles_path = planner.DEFAULT_PROFILES_PATH
    raw = planner._read_json_file(profiles_path)
    custom_cylinders = planner._parse_custom_cylinders_from_raw(raw, profiles_path)
    catalog = {k: v.copy() for k, v in planner.STANDARD_CYLINDERS.items()}
    catalog.update(custom_cylinders)
    computed_profiles: List[Dict[str, Any]] = []

    for idx, item in enumerate(planner._extract_profiles_list(raw, profiles_path)):
        raw_cfg = item.get("config")
        if not isinstance(raw_cfg, dict):
            raise planner.DivePlannerValidationError(
                "ERR_MALFORMED_JSON",
                f"profiles[{idx}].config in {planner._to_relative_path_str(profiles_path)} must be a JSON object.",
            )
        cfg = planner.config_from_dict(raw_cfg)
        plan_res = planner._plan_dive_with_catalog(cfg, catalog=catalog)
        plan_res.pop("_final_n2_raw", None)
        plan_res.pop("_final_he_raw", None)
        what_if = planner._solve_what_if_with_catalog(cfg, catalog=catalog)
        computed_profiles.append({
            "profile_id": item["profile_id"],
            "title": item["title"],
            "description": item.get("description", item.get("scenario_type", "")),
            "plan": plan_res,
            "what_if": what_if["scenarios"],
        })

    return {
        "profiles": computed_profiles,
        "standard_cylinders": planner.STANDARD_CYLINDERS,
        "custom_cylinders": custom_cylinders,
        "standard_agency_mixes": planner.STANDARD_AGENCY_MIXES,
    }


def generate_dashboard_html(benchmarks: Dict[str, Any]) -> str:
    """Returns the complete self-contained HTML string for dashboard.html."""
    embedded_json = _encode_script_json(benchmarks)
    embedded_constants_json = _encode_script_json(_build_embedded_constants())

    html_template = """<!DOCTYPE html>
<html lang="en" data-theme="light">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; font-src 'self' data:; img-src 'none'; connect-src 'none'; frame-src 'none'; object-src 'none'; base-uri 'none'; form-action 'none';" />
  <meta name="referrer" content="no-referrer" />
  <title>Bühlmann ZH-L16C + GF Technical Dive Planner &amp; Gas Utility Suite</title>
  <style>
    :root, [data-theme="light"] {
      --bg-surface: #FAFAF9;
      --bg-card: #FFFFFF;
      --bg-subtle: #F5F5F4;
      --bg-glass: rgba(255, 255, 255, 0.92);
      --text-primary: #1C1917;
      --text-secondary: #57534E;
      --border-color: #E7E5E4;
      --border-control: #787774;
      --accent-primary-text: #0F766E;
      --btn-primary-bg: #0F766E;
      --btn-primary-text: #FFFFFF;
      --accent-secondary-text: #B45309;
      --btn-amber-bg: #B45309;
      --btn-amber-text: #FFFFFF;
      --accent-tertiary-text: #4338CA;
      --status-positive: #059669;
      --status-positive-text: #047857;
      --status-warning-text: #BE123C;
      --focus-ring: #0F766E;
      --shadow-card: 0 1px 2px rgba(28, 25, 23, 0.04);
      --font-sans: 'DM Sans', system-ui, sans-serif;
      --font-serif: 'Instrument Serif', Georgia, serif;
      --font-mono: 'IBM Plex Mono', monospace;
    }

    [data-theme="dark"] {
      --bg-surface: #0D0E11;
      --bg-card: #16171D;
      --bg-subtle: #1E2028;
      --bg-glass: rgba(22, 23, 29, 0.92);
      --text-primary: #ECE8E2;
      --text-secondary: #9A9895;
      --border-color: #292A30;
      --border-control: #6E707A;
      --accent-primary-text: #2DD4BF;
      --btn-primary-bg: #14B8A6;
      --btn-primary-text: #0D0E11;
      --accent-secondary-text: #F59E0B;
      --btn-amber-bg: #F59E0B;
      --btn-amber-text: #0D0E11;
      --accent-tertiary-text: #818CF8;
      --status-positive: #059669;
      --status-positive-text: #34D399;
      --status-warning-text: #FB7185;
      --focus-ring: #2DD4BF;
      --shadow-card: 0 1px 3px rgba(0, 0, 0, 0.35);
    }

    * {
      box-sizing: border-box;
      margin: 0;
      padding: 0;
    }

    .skip-link {
      position: absolute;
      left: -9999px;
      top: 8px;
      z-index: 200;
      padding: 8px 14px;
      background: var(--btn-primary-bg);
      color: var(--btn-primary-text);
      border-radius: 6px;
      font-weight: 600;
      text-decoration: none;
    }

    .skip-link:focus {
      left: 12px;
    }

    :focus-visible {
      outline: 2px solid var(--focus-ring);
      outline-offset: 2px;
    }

    body {
      background-color: var(--bg-surface);
      color: var(--text-primary);
      font-family: var(--font-sans);
      font-size: 0.9375rem;
      line-height: 1.5;
      -webkit-font-smoothing: antialiased;
      transition: background-color 0.18s ease, color 0.18s ease;
    }

    table td, input[type="number"], select.mono-select {
      font-family: var(--font-mono);
      font-variant-numeric: tabular-nums;
    }

    /* Sticky Top Navigation Header */
    .top-navbar {
      position: sticky;
      top: 0;
      z-index: 100;
      background: var(--bg-glass);
      backdrop-filter: blur(12px);
      -webkit-backdrop-filter: blur(12px);
      border-bottom: 1px solid var(--border-color);
      padding: 10px 24px;
    }

    .navbar-inner {
      max-width: 1440px;
      margin: 0 auto;
      display: flex;
      flex-direction: column;
      align-items: stretch;
      gap: 10px;
    }

    .brand-group {
      display: flex;
      align-items: baseline;
      gap: 14px;
      flex-wrap: wrap;
    }

    .brand-title {
      font-family: var(--font-serif);
      font-size: clamp(1.5rem, 2.2vw, 1.95rem);
      font-weight: 400;
      letter-spacing: -0.02em;
      line-height: 1.15;
      color: var(--text-primary);
    }

    .brand-badge {
      font-family: var(--font-mono);
      font-size: 0.75rem;
      font-weight: 600;
      text-transform: uppercase;
      letter-spacing: 0.06em;
      padding: 3px 8px;
      border-radius: 4px;
      border: 1px solid var(--border-control);
      background: var(--bg-card);
      color: var(--accent-primary-text);
    }

    .navbar-controls {
      display: flex;
      flex-direction: column;
      align-items: flex-start;
      gap: 8px;
      width: 100%;
    }

    .navbar-profile-row {
      display: flex;
      align-items: center;
      gap: 6px;
      flex-wrap: wrap;
      width: 100%;
    }

    .navbar-settings-row {
      display: flex;
      align-items: center;
      gap: 12px;
      flex-wrap: wrap;
    }

    .segmented-pill {
      display: inline-flex;
      align-items: center;
      background: var(--bg-subtle);
      border: 1px solid var(--border-control);
      border-radius: 9999px;
      padding: 3px;
      gap: 2px;
    }

    .segmented-pill button {
      display: inline-flex;
      align-items: center;
      justify-content: center;
      min-height: 30px;
      border: none;
      background: transparent;
      color: var(--text-secondary);
      font-family: var(--font-sans);
      font-size: 0.78rem;
      font-weight: 600;
      line-height: 1.1;
      padding: 4px 11px;
      border-radius: 9999px;
      cursor: pointer;
      transition: all 0.15s ease;
    }

    .segmented-pill button:hover {
      color: var(--text-primary);
    }

    .segmented-pill button.active {
      background: var(--bg-card);
      color: var(--text-primary);
      box-shadow: var(--shadow-card);
    }

    /* Theme Mode Switcher */
    .theme-switcher {
      display: inline-flex;
      align-items: center;
      background: var(--bg-subtle);
      border: 1px solid var(--border-control);
      border-radius: 9999px;
      padding: 3px;
      gap: 2px;
    }

    .theme-btn {
      display: inline-flex;
      align-items: center;
      justify-content: center;
      width: 30px;
      height: 30px;
      padding: 0;
      border: none;
      border-radius: 9999px;
      background: transparent;
      color: var(--text-secondary);
      cursor: pointer;
      transition: all 0.15s ease;
    }

    .theme-btn:hover {
      color: var(--text-primary);
    }

    .theme-btn.active {
      background: var(--bg-card);
      color: var(--text-primary);
      box-shadow: var(--shadow-card);
    }

    /* Main Container & Bento Grid */
    .workspace-container {
      max-width: 1440px;
      margin: 0 auto;
      padding: 24px;
      display: flex;
      flex-direction: column;
      gap: 24px;
    }

    /* Top KPI Summary Strip */
    .kpi-grid {
      display: grid;
      grid-template-columns: repeat(4, minmax(0, 1fr));
      gap: 16px;
    }

    @media (max-width: 1024px) {
      .kpi-grid {
        grid-template-columns: repeat(2, minmax(0, 1fr));
      }
    }

    @media (max-width: 600px) {
      .kpi-grid {
        grid-template-columns: 1fr;
      }
    }

    .card {
      background: var(--bg-card);
      border: 1px solid var(--border-color);
      border-radius: 8px;
      padding: 20px;
      box-shadow: var(--shadow-card);
    }

    .kpi-card {
      display: flex;
      flex-direction: column;
      justify-content: space-between;
      gap: 8px;
      padding: 18px 20px;
    }

    .kpi-header {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 8px;
    }

    .kpi-label {
      font-size: 0.75rem;
      font-weight: 600;
      text-transform: uppercase;
      letter-spacing: 0.08em;
      color: var(--text-secondary);
    }

    .status-badge {
      font-family: var(--font-mono);
      font-size: 0.7rem;
      font-weight: 600;
      text-transform: uppercase;
      letter-spacing: 0.05em;
      padding: 2px 7px;
      border-radius: 4px;
      border: 1px solid var(--border-control);
    }

    .status-nominal {
      color: var(--status-positive-text);
      border-color: var(--status-positive-text);
    }

    .status-caution {
      color: var(--accent-secondary-text);
      border-color: var(--accent-secondary-text);
    }

    .status-critical {
      color: var(--status-warning-text);
      border-color: var(--status-warning-text);
    }

    .kpi-value {
      font-family: var(--font-mono);
      font-size: 1.65rem;
      font-weight: 600;
      letter-spacing: -0.02em;
      color: var(--text-primary);
      font-variant-numeric: tabular-nums;
    }

    .kpi-sub {
      font-size: 0.8rem;
      color: var(--text-secondary);
      font-family: var(--font-mono);
    }

    /* Dive Planner Top Input Grid & Bottom Output Stack */
    .planner-inputs-grid {
      display: grid;
      grid-template-columns: repeat(2, minmax(0, 1fr));
      gap: 20px;
      margin-bottom: 24px;
      align-items: stretch;
    }

    @media (max-width: 1024px) {
      .planner-inputs-grid {
        grid-template-columns: 1fr;
      }
    }

    .planner-outputs-stack {
      display: flex;
      flex-direction: column;
      gap: 20px;
    }

    .section-header {
      display: flex;
      align-items: center;
      justify-content: space-between;
      margin-bottom: 14px;
      padding-bottom: 10px;
      border-bottom: 1px solid var(--border-color);
      gap: 10px;
      flex-wrap: wrap;
    }

    .section-title {
      font-size: 1.05rem;
      font-weight: 600;
      letter-spacing: -0.01em;
      color: var(--text-primary);
    }

    /* Form Controls */
    .form-grid-2 {
      display: grid;
      grid-template-columns: 1fr 1fr;
      gap: 12px;
      margin-bottom: 12px;
    }

    .form-grid-3 {
      display: grid;
      grid-template-columns: repeat(3, 1fr);
      gap: 10px;
      margin-bottom: 12px;
    }

    .form-grid-4 {
      display: grid;
      grid-template-columns: repeat(4, minmax(0, 1fr));
      gap: 12px;
      margin-bottom: 12px;
    }

    @media (max-width: 960px) {
      .form-grid-4 {
        grid-template-columns: repeat(2, minmax(0, 1fr));
      }
    }

    @media (max-width: 560px) {
      .form-grid-4 {
        grid-template-columns: 1fr;
      }
    }

    .tool-header-row {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 12px;
      flex-wrap: wrap;
      margin-bottom: 12px;
    }

    .tool-helper-text {
      font-size: 0.8rem;
      color: var(--text-secondary);
      margin: 0;
    }

    .blender-mix-row {
      display: flex;
      flex-wrap: wrap;
      align-items: flex-end;
      gap: 16px 48px;
      margin-bottom: 14px;
    }

    .blender-mix-pair {
      display: flex;
      align-items: center;
      gap: 12px;
    }

    .blender-pct-field {
      display: inline-flex;
      align-items: center;
      gap: 6px;
    }

    .blender-pct-label {
      font-size: 0.72rem;
      font-weight: 600;
      color: var(--text-secondary);
      text-transform: uppercase;
      letter-spacing: 0.04em;
      white-space: nowrap;
    }

    .blender-mix-pair input[type="number"] {
      width: 96px;
    }

    .field-group {
      display: flex;
      flex-direction: column;
      gap: 4px;
    }

    .field-group label {
      font-size: 0.74rem;
      font-weight: 600;
      color: var(--text-secondary);
      text-transform: uppercase;
      letter-spacing: 0.05em;
    }

    input[type="number"], input[type="text"], select {
      width: 100%;
      padding: 7px 10px;
      border-radius: 6px;
      border: 1px solid var(--border-control);
      background: var(--bg-surface);
      color: var(--text-primary);
      font-size: 0.875rem;
      transition: border-color 0.15s ease;
    }

    input[type="number"]:focus, input[type="text"]:focus, select:focus {
      border-color: var(--focus-ring);
    }

    .btn {
      display: inline-flex;
      align-items: center;
      justify-content: center;
      gap: 6px;
      padding: 8px 14px;
      border-radius: 6px;
      border: 1px solid var(--border-control);
      background: var(--bg-subtle);
      color: var(--text-primary);
      font-family: var(--font-sans);
      font-size: 0.82rem;
      font-weight: 600;
      cursor: pointer;
      transition: all 0.15s ease;
    }

    .btn:hover {
      border-color: var(--accent-primary-text);
    }

    .btn-primary {
      background: var(--btn-primary-bg);
      border-color: var(--btn-primary-bg);
      color: var(--btn-primary-text);
    }

    .btn-primary:hover {
      opacity: 0.92;
    }

    .btn-amber {
      background: var(--btn-amber-bg);
      border-color: var(--btn-amber-bg);
      color: var(--btn-amber-text);
    }

    .btn-amber:hover {
      opacity: 0.92;
    }

    .btn-sm {
      padding: 4px 9px;
      font-size: 0.74rem;
    }

    .preset-pills {
      display: flex;
      gap: 6px;
      flex-wrap: wrap;
      margin-bottom: 12px;
    }

    /* Tables */
    .table-wrap {
      width: 100%;
      overflow-x: auto;
    }

    table {
      width: 100%;
      border-collapse: collapse;
      text-align: left;
      font-size: 0.83rem;
    }

    th {
      font-family: var(--font-sans);
      font-size: 0.72rem;
      font-weight: 600;
      text-transform: uppercase;
      letter-spacing: 0.06em;
      color: var(--text-secondary);
      padding: 9px 10px;
      border-bottom: 1px solid var(--border-color);
      white-space: nowrap;
    }

    td {
      padding: 8px 10px;
      border-bottom: 1px solid var(--border-color);
      white-space: nowrap;
    }

    tr:last-child td {
      border-bottom: none;
    }

    tr.row-deco {
      background: rgba(217, 119, 6, 0.06);
    }

    /* SVG Chart Container */
    .chart-box {
      width: 100%;
      height: 320px;
      position: relative;
      background: var(--bg-surface);
      border: 1px solid var(--border-control);
      border-radius: 6px;
      padding: 12px;
    }

    .chart-tooltip {
      position: absolute;
      pointer-events: none;
      z-index: 25;
      background: var(--bg-card);
      border: 1px solid var(--border-control);
      border-radius: 6px;
      padding: 10px 12px;
      box-shadow: var(--shadow-card);
      font-family: var(--font-mono);
      font-size: 0.75rem;
      line-height: 1.45;
      color: var(--text-primary);
      display: none;
      min-width: 225px;
    }

    .chart-legend {
      display: flex;
      gap: 18px;
      flex-wrap: wrap;
      font-size: 0.78rem;
      color: var(--text-secondary);
      margin-top: 10px;
    }

    .legend-item {
      display: inline-flex;
      align-items: center;
      gap: 6px;
    }

    .legend-swatch {
      width: 12px;
      height: 3px;
      border-radius: 2px;
    }

    /* Alert Banner */
    .alert-list {
      display: flex;
      flex-direction: column;
      gap: 6px;
      margin-bottom: 12px;
    }

    .alert-item {
      font-family: var(--font-mono);
      font-size: 0.78rem;
      padding: 8px 12px;
      border-radius: 6px;
      border-left: 3px solid var(--status-warning-text);
      background: var(--bg-subtle);
      color: var(--text-primary);
    }

    /* Primary Workspace Mode Tabs (Dive Planner vs Diver Utility Tools) */
    .workspace-tabs {
      display: flex;
      gap: 10px;
      border-bottom: 1px solid var(--border-color);
      padding-bottom: 12px;
      margin-bottom: 18px;
      flex-wrap: wrap;
      align-items: center;
      justify-content: space-between;
    }

    .workspace-tab-btn {
      padding: 9px 18px;
      border-radius: 6px;
      border: 1px solid var(--border-control);
      background: var(--bg-surface);
      color: var(--text-secondary);
      font-family: var(--font-sans);
      font-size: 0.86rem;
      font-weight: 600;
      cursor: pointer;
      transition: all 0.15s ease;
    }

    .workspace-tab-btn:hover {
      border-color: var(--accent-primary-text);
      color: var(--text-primary);
    }

    .workspace-tab-btn.active {
      background: var(--btn-primary-bg);
      border-color: var(--btn-primary-bg);
      color: var(--btn-primary-text);
    }

    .workspace-view {
      display: none;
    }

    .workspace-view.active {
      display: block;
    }

    /* Tabs for Diver Utilities and Compartments */
    .tab-bar {
      display: flex;
      gap: 6px;
      border-bottom: 1px solid var(--border-color);
      padding-bottom: 10px;
      margin-bottom: 16px;
      flex-wrap: wrap;
    }

    .tab-btn {
      padding: 6px 13px;
      border-radius: 6px;
      border: 1px solid var(--border-control);
      background: var(--bg-surface);
      color: var(--text-secondary);
      font-size: 0.8rem;
      font-weight: 600;
      cursor: pointer;
    }

    .tab-btn:hover {
      color: var(--text-primary);
      border-color: var(--accent-primary-text);
    }

    .tab-btn.active {
      background: var(--btn-primary-bg);
      border-color: var(--btn-primary-bg);
      color: var(--btn-primary-text);
    }

    .tab-panel {
      display: none;
    }

    .tab-panel.active {
      display: block;
    }

    .progress-bar-row {
      display: flex;
      align-items: center;
      gap: 8px;
      min-width: 190px;
    }

    .progress-bar-track {
      flex: 1;
      height: 8px;
      background: var(--bg-subtle);
      border-radius: 4px;
      overflow: hidden;
      border: 1px solid var(--border-control);
    }

    .progress-bar-fill {
      height: 100%;
      transition: width 0.2s ease;
    }

    .site-footer {
      max-width: 1440px;
      margin: 0 auto;
      padding: 16px 24px 28px;
      border-top: 1px solid var(--border-color);
      color: var(--text-secondary);
      font-size: 0.78rem;
      display: flex;
      justify-content: space-between;
      flex-wrap: wrap;
      gap: 10px;
    }

    .section-header-actions {
      display: inline-flex;
      align-items: center;
      gap: 6px;
      flex-wrap: wrap;
    }

    .tools-tabbar-row {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 10px;
      border-bottom: 1px solid var(--border-color);
      padding-bottom: 10px;
      margin-bottom: 16px;
      flex-wrap: wrap;
    }

    .tools-tabbar-row .tab-bar {
      border-bottom: none;
      padding-bottom: 0;
      margin-bottom: 0;
    }

    .modal-backdrop {
      position: fixed;
      inset: 0;
      z-index: 300;
      background: rgba(13, 14, 17, 0.62);
      display: flex;
      align-items: center;
      justify-content: center;
      padding: 16px;
    }

    .modal-backdrop[hidden] {
      display: none !important;
    }

    .modal-dialog {
      width: 100%;
      max-width: 720px;
      max-height: 90vh;
      overflow-y: auto;
      background: var(--bg-card);
      color: var(--text-primary);
      border: 1px solid var(--border-control);
      border-radius: 8px;
      padding: 18px 20px;
      display: flex;
      flex-direction: column;
      gap: 14px;
    }

    .modal-header {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 12px;
      border-bottom: 1px solid var(--border-color);
      padding-bottom: 10px;
    }

    .modal-preview-box {
      padding: 8px 12px;
      border-radius: 6px;
      border: 1px solid var(--border-color);
      background: var(--bg-subtle);
      font-family: var(--font-mono);
      font-size: 0.78rem;
      color: var(--text-secondary);
    }

    .modal-cli-hint {
      padding: 8px 10px;
      border-radius: 6px;
      border: 1px solid var(--border-color);
      background: var(--bg-subtle);
      font-family: var(--font-mono);
      font-size: 0.74rem;
      color: var(--text-secondary);
      word-break: break-word;
    }

    .print-safety-block {
      display: none;
    }

    @media print {
      * {
        box-shadow: none !important;
        text-shadow: none !important;
      }

      html,
      body {
        background: #FFFFFF !important;
        color: #000000 !important;
        font-size: 10pt;
      }

      .skip-link,
      .navbar-controls,
      .workspace-tabs,
      .tab-bar,
      .tools-tabbar-row,
      .modal-backdrop,
      #chart-hover-tooltip,
      .chart-tooltip,
      button,
      input[type="file"] {
        display: none !important;
      }

      .top-navbar {
        position: static !important;
        background: #FFFFFF !important;
        border-bottom: 1.5pt solid #000000 !important;
      }

      .brand-title,
      .brand-badge,
      .card,
      .kpi-card,
      .site-footer {
        background: #FFFFFF !important;
        color: #000000 !important;
        border-color: #333333 !important;
      }

      .print-safety-block {
        display: block !important;
        margin-top: 16pt;
        padding: 12pt 14pt;
        border: 1.5pt solid #000000;
        border-radius: 4pt;
        background: #FFFFFF !important;
        color: #000000 !important;
        break-inside: avoid;
        page-break-inside: avoid;
      }

      .print-safety-block h2 {
        margin: 0 0 8pt 0;
        font-size: 10.5pt;
        font-weight: 700;
        letter-spacing: 0.02em;
        text-transform: uppercase;
        border-bottom: 1pt solid #000000;
        padding-bottom: 4pt;
      }

      .print-safety-block ol {
        margin: 0 0 10pt 0;
        padding-left: 16pt;
        font-size: 8.5pt;
        line-height: 1.4;
      }

      .print-safety-block li {
        margin-bottom: 4pt;
      }

      .print-checklist-title {
        margin: 8pt 0 4pt 0;
        font-size: 9pt;
        font-weight: 700;
        text-transform: uppercase;
      }

      .print-checklist {
        list-style: none;
        margin: 0;
        padding: 0;
        font-family: var(--font-mono);
        font-size: 8.5pt;
        line-height: 1.55;
      }
    }
  </style>
</head>
<body>
  <a class="skip-link" href="#main-content">Skip to main content</a>

  <!-- Sticky Top Navigation Bar -->
  <header class="top-navbar">
    <div class="navbar-inner">
      <div class="brand-group">
        <h1 class="brand-title">Bühlmann ZH-L16C + GF Dive Planner</h1>
        <span class="brand-badge" id="active-model-badge">ZH-L16C (1b) | GF 30/85</span>
      </div>

      <div class="navbar-controls">
        <!-- Benchmark & Custom Saved Profile Selector + In-Browser Profile Manager -->
        <div class="navbar-profile-row">
          <label for="preset-select" style="font-size:0.74rem;font-weight:600;color:var(--text-secondary);text-transform:uppercase;">Profile:</label>
          <select id="preset-select" style="width:auto;min-width:220px;padding:5px 9px;font-size:0.8rem;"></select>
          <button type="button" id="btn-new-profile" class="btn btn-sm" title="Create new profile" onclick="createNewBlankProfile()">New</button>
          <button type="button" id="btn-save-profile" class="btn btn-primary btn-sm" title="Save profile" onclick="saveCurrentProfileToBrowser()">Save</button>
          <button type="button" id="btn-delete-profile" class="btn btn-sm" title="Delete selected profile" onclick="deleteSelectedProfileFromBrowser()">Delete</button>
          <button type="button" id="btn-export-profiles" class="btn btn-sm" title="Export profiles" onclick="exportProfilesJson()">Export</button>
          <button type="button" id="btn-import-profiles" class="btn btn-sm" title="Import profiles" onclick="document.getElementById('input-import-file').click()">Import</button>
          <button type="button" id="btn-print-plan" class="btn btn-sm" title="Print dive plan with mandatory safety and verification notice" onclick="window.print()">Print Plan</button>
          <button type="button" id="btn-clear-local-data" class="btn btn-sm" title="Clear all locally saved profiles and preferences" onclick="clearAllLocalData()">Clear Local Data</button>
          <input type="file" id="input-import-file" aria-label="Import dive profiles JSON file" accept=".json" style="display:none;" onchange="importProfilesJson(event)" />
        </div>

        <!-- Global Mode, Units, and Theme Settings Row -->
        <div class="navbar-settings-row">
          <!-- OC / CCR Mode Toggle -->
          <div class="segmented-pill" role="group" aria-label="Circuit Mode">
            <button type="button" id="mode-btn-oc" class="active" aria-pressed="true" onclick="setDiveMode('OC')">OC</button>
            <button type="button" id="mode-btn-ccr" aria-pressed="false" onclick="setDiveMode('CCR')">CCR</button>
          </div>

          <!-- Depth Units Toggle -->
          <div class="segmented-pill" role="group" aria-label="Depth Units">
            <button type="button" id="unit-btn-feet" class="active" aria-pressed="true" onclick="setDepthUnits('feet')">FT / CUFT</button>
            <button type="button" id="unit-btn-meters" aria-pressed="false" onclick="setDepthUnits('meters')">M / LITERS</button>
          </div>

          <!-- Theme Mode Switcher (Light, Dark, System) -->
          <div class="theme-switcher" role="group" aria-label="Theme Switcher">
            <button type="button" id="theme-btn-light" class="theme-btn active" title="Light Theme" aria-label="Light Theme" data-theme-mode="light" aria-pressed="true" onclick="setThemeMode('light')">
              <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><circle cx="12" cy="12" r="5"></circle><line x1="12" y1="1" x2="12" y2="3"></line><line x1="12" y1="21" x2="12" y2="23"></line><line x1="4.22" y1="4.22" x2="5.64" y2="5.64"></line><line x1="18.36" y1="18.36" x2="19.78" y2="19.78"></line><line x1="1" y1="12" x2="3" y2="12"></line><line x1="21" y1="12" x2="23" y2="12"></line><line x1="4.22" y1="19.78" x2="5.64" y2="18.36"></line><line x1="18.36" y1="5.64" x2="19.78" y2="4.22"></line></svg>
            </button>
            <button type="button" id="theme-btn-dark" class="theme-btn" title="Dark Theme" aria-label="Dark Theme" data-theme-mode="dark" aria-pressed="false" onclick="setThemeMode('dark')">
              <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z"></path></svg>
            </button>
            <button type="button" id="theme-btn-system" class="theme-btn" title="System Theme" aria-label="System Theme" data-theme-mode="system" aria-pressed="false" onclick="setThemeMode('system')">
              <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><rect x="2" y="3" width="20" height="14" rx="2" ry="2"></rect><line x1="8" y1="21" x2="16" y2="21"></line><line x1="12" y1="17" x2="12" y2="21"></line></svg>
            </button>
          </div>
        </div>
      </div>
    </div>
  </header>

  <!-- Main Workspace Container -->
  <main id="main-content" class="workspace-container" tabindex="-1">

    <!-- Primary Two-Tab Workspace Selector -->
    <nav class="workspace-tabs" aria-label="Main Dashboard Navigation">
      <div style="display:flex;gap:8px;flex-wrap:wrap;" role="tablist" aria-label="Main Dashboard Mode" onkeydown="handleTablistKeydown(event)">
        <button type="button" id="main-tab-btn-planner" class="workspace-tab-btn active" role="tab" aria-selected="true" aria-controls="main-view-planner" tabindex="0" onclick="switchMainWorkspaceTab('main-view-planner')">Dive Planner</button>
        <button type="button" id="main-tab-btn-tools" class="workspace-tab-btn" role="tab" aria-selected="false" aria-controls="main-view-tools" tabindex="-1" onclick="switchMainWorkspaceTab('main-view-tools')">Diver Tools</button>
      </div>
    </nav>

    <!-- ================================================================== -->
    <!-- MAIN TAB 1: DIVE PLANNER MODE (Profiles, Gases & Deco Schedule)    -->
    <!-- ================================================================== -->
    <div id="main-view-planner" class="workspace-view active" role="tabpanel" aria-labelledby="main-tab-btn-planner">

      <!-- Top Configuration Panes: Dive Profile, Gas Mixes, Gradient Factors & Algorithm, Stops, Rates & RMV -->
      <section class="planner-inputs-grid" aria-label="Dive Plan Configuration">

        <!-- Pane 1: Dive Profile -->
        <div class="card">
          <div class="section-header">
            <h2 class="section-title">Dive Profile</h2>
            <button type="button" class="btn btn-amber btn-sm" onclick="autoSelectBestGasAndPlan()">Auto Best Gas</button>
          </div>

          <div class="field-group" style="margin-bottom:12px;">
            <div style="display:flex;align-items:center;justify-content:space-between;gap:8px;">
              <label for="input-profile-name">Profile Name</label>
              <span id="profile-save-status" class="status-badge status-nominal" role="status" aria-live="polite" style="display:none;">[SAVED]</span>
            </div>
            <div style="display:flex;gap:6px;">
              <input type="text" id="input-profile-name" placeholder="e.g., Wreck 165ft Trimix" value="OC Trimix 18/45 - 180 ft for 25 min" />
              <button type="button" class="btn btn-sm" onclick="createNewBlankProfile()">New</button>
              <button type="button" class="btn btn-sm" onclick="saveCurrentProfileToBrowser()">Save</button>
            </div>
          </div>

          <div class="form-grid-2">
            <div class="field-group">
              <label for="input-depth">Target Depth (<span class="unit-depth-lbl">ft</span>)</label>
              <input type="number" id="input-depth" value="150" min="10" max="600" step="5" onchange="recomputeDashboard()" />
            </div>
            <div class="field-group">
              <label for="input-time">Bottom Time (min)</label>
              <input type="number" id="input-time" value="25" min="1" max="300" step="1" onchange="recomputeDashboard()" />
            </div>
          </div>

          <div style="display:flex;gap:8px;flex-wrap:wrap;">
            <button type="button" class="btn btn-primary" style="flex:1;" onclick="recomputeDashboard()">Calculate Plan</button>
          </div>
        </div>

        <!-- Pane 2: Gas Mixes -->
        <div class="card">
          <div class="section-header">
            <h2 class="section-title">Gas Mixes</h2>
            <div class="section-header-actions">
              <button type="button" id="btn-manage-cylinders-planner" class="btn btn-sm" title="Add or manage custom cylinder types" onclick="openCylinderManagerModal(this)">+ Cylinder</button>
              <button type="button" class="btn btn-sm" onclick="addDefaultGasRow()">+ Add Mix</button>
            </div>
          </div>

          <div class="table-wrap">
            <table id="gas-inventory-table">
              <thead>
                <tr>
                  <th scope="col">Mix</th>
                  <th scope="col">O2%</th>
                  <th scope="col">He%</th>
                  <th scope="col">Switch</th>
                  <th scope="col">Tank</th>
                  <th scope="col">Use</th>
                  <th scope="col">Action</th>
                </tr>
              </thead>
              <tbody id="gas-inventory-tbody"></tbody>
            </table>
          </div>
        </div>

        <!-- Pane 3: Gradient Factors & Algorithm -->
        <div class="card">
          <div class="section-header">
            <h2 class="section-title">Gradient Factors &amp; Algorithm</h2>
          </div>

          <div class="preset-pills" role="group" aria-label="Gradient Factor Presets">
            <button type="button" class="btn btn-sm" onclick="applyGfPreset(20, 80)">GF 20/80</button>
            <button type="button" class="btn btn-sm" onclick="applyGfPreset(30, 70)">GF 30/70</button>
            <button type="button" class="btn btn-sm" onclick="applyGfPreset(30, 85)">GF 30/85</button>
            <button type="button" class="btn btn-sm" onclick="applyGfPreset(40, 85)">GF 40/85</button>
          </div>

          <div class="form-grid-2">
            <div class="field-group">
              <label for="input-gf-low">GF Low (%)</label>
              <input type="number" id="input-gf-low" value="30" min="5" max="100" step="1" onchange="recomputeDashboard()" />
            </div>
            <div class="field-group">
              <label for="input-gf-high">GF High (%)</label>
              <input type="number" id="input-gf-high" value="85" min="10" max="100" step="1" onchange="recomputeDashboard()" />
            </div>
          </div>

          <div class="form-grid-2">
            <div class="field-group">
              <label for="input-comp1">Compartment 1</label>
              <select id="input-comp1" class="mono-select" onchange="recomputeDashboard()">
                <option value="1b" selected>1b (5.0m N2 / 1.88m He)</option>
                <option value="1">1 (4.0m N2 / 1.51m He)</option>
              </select>
            </div>
            <div class="field-group">
              <label for="input-o2-narc">O2 Narcosis</label>
              <select id="input-o2-narc" onchange="recomputeDashboard()">
                <option value="true" selected>Narcotic (O2 + N2)</option>
                <option value="false">Non-Narcotic (N2 Only)</option>
              </select>
            </div>
          </div>

          <!-- CCR Setpoint Controls (shown when CCR active or for reference) -->
          <div id="ccr-controls-box" style="margin-top:10px;padding-top:10px;border-top:1px solid var(--border-color);">
            <div class="form-grid-3">
              <div class="field-group">
                <label for="input-sp-bottom">CCR Bottom SP</label>
                <input type="number" id="input-sp-bottom" value="1.20" min="0.40" max="1.60" step="0.05" onchange="recomputeDashboard()" />
              </div>
              <div class="field-group">
                <label for="input-sp-deco">CCR Deco SP</label>
                <input type="number" id="input-sp-deco" value="1.30" min="0.40" max="1.60" step="0.05" onchange="recomputeDashboard()" />
              </div>
              <div class="field-group">
                <label for="input-sp-units">SP Units</label>
                <select id="input-sp-units" class="mono-select" onchange="recomputeDashboard()">
                  <option value="ATA" selected>ATA</option>
                  <option value="BAR">BAR</option>
                </select>
              </div>
            </div>
          </div>
        </div>

        <!-- Pane 4: Stops, Rates & RMV -->
        <div class="card">
          <div class="section-header">
            <h2 class="section-title">Stops, Rates &amp; RMV</h2>
          </div>

          <div class="form-grid-3">
            <div class="field-group">
              <label for="input-stop-size">Stop Step (<span class="unit-depth-lbl">ft</span>)</label>
              <input type="number" id="input-stop-size" value="10" min="1" max="30" step="1" onchange="recomputeDashboard()" />
            </div>
            <div class="field-group">
              <label for="input-last-oc-stop">Last OC Stop</label>
              <input type="number" id="input-last-oc-stop" value="10" min="3" max="30" step="1" onchange="recomputeDashboard()" />
            </div>
            <div class="field-group">
              <label for="input-last-ccr-stop">Last CCR Stop</label>
              <input type="number" id="input-last-ccr-stop" value="10" min="3" max="30" step="1" onchange="recomputeDashboard()" />
            </div>
          </div>

          <div class="form-grid-3">
            <div class="field-group">
              <label for="input-min-stop-sec">Stop Quantum (s)</label>
              <input type="number" id="input-min-stop-sec" value="60" min="1" max="60" step="1" onchange="recomputeDashboard()" />
            </div>
            <div class="field-group">
              <label for="input-rmv-bottom">Bottom RMV</label>
              <input type="number" id="input-rmv-bottom" value="0.75" min="0.1" max="50" step="0.05" onchange="recomputeDashboard()" />
            </div>
            <div class="field-group">
              <label for="input-rmv-deco">Deco RMV</label>
              <input type="number" id="input-rmv-deco" value="0.60" min="0.1" max="50" step="0.05" onchange="recomputeDashboard()" />
            </div>
          </div>

          <div class="form-grid-3">
            <div class="field-group">
              <label for="input-rate-desc">Descent Rate</label>
              <input type="number" id="input-rate-desc" value="60" min="1" max="150" step="1" onchange="recomputeDashboard()" />
            </div>
            <div class="field-group">
              <label for="input-rate-asc">Ascent Rate</label>
              <input type="number" id="input-rate-asc" value="30" min="1" max="100" step="1" onchange="recomputeDashboard()" />
            </div>
            <div class="field-group">
              <label for="input-rate-deco">Deco Ascent</label>
              <input type="number" id="input-rate-deco" value="30" min="1" max="100" step="1" onchange="recomputeDashboard()" />
            </div>
          </div>

          <div class="form-grid-2">
            <div class="field-group">
              <label for="input-rate-surf">Surface Ascent Rate</label>
              <input type="number" id="input-rate-surf" value="10" min="1" max="60" step="1" onchange="recomputeDashboard()" />
            </div>
            <div class="field-group">
              <label for="input-elevation">Site Elevation (ft)</label>
              <input type="number" id="input-elevation" value="0" min="0" max="15000" step="100" onchange="recomputeDashboard()" />
            </div>
          </div>
        </div>

      </section>

      <!-- Bottom Output Panes: KPI Summary, Depth & Decompression Ceiling, and 3 Schedule Displays -->
      <section class="planner-outputs-stack" aria-label="Computed Dive Plan Results">

        <!-- 4-Card KPI Summary Strip -->
        <div class="kpi-grid" aria-label="Key Telemetry Summary">
          <div class="card kpi-card">
            <div class="kpi-header">
              <span class="kpi-label">Total Runtime (TTS)</span>
              <span class="status-badge status-nominal" id="kpi-deco-badge">[DECO SCHEDULE]</span>
            </div>
            <div class="kpi-value" id="kpi-tts-val">00:00</div>
            <div class="kpi-sub" id="kpi-deco-sub">Total Deco: 00:00 | First Stop: 0 ft</div>
          </div>

          <div class="card kpi-card">
            <div class="kpi-header">
              <span class="kpi-label">Max Depth &amp; Leading Tissue</span>
              <span class="status-badge status-nominal" id="kpi-gf-badge">[GF 30/85]</span>
            </div>
            <div class="kpi-value" id="kpi-depth-val">150.0 ft</div>
            <div class="kpi-sub" id="kpi-tissue-sub">Leading Comp: #1b | Surf GF: 0.0%</div>
          </div>

          <div class="card kpi-card">
            <div class="kpi-header">
              <span class="kpi-label">Oxygen Toxicity (CNS / OTU)</span>
              <span class="status-badge status-nominal" id="kpi-oxtox-badge">[NOMINAL]</span>
            </div>
            <div class="kpi-value" id="kpi-oxtox-val">0.0% / 0</div>
            <div class="kpi-sub" id="kpi-po2-sub">Peak PO2: 1.40 ATA (NOAA Limit: 80% Rec)</div>
          </div>

          <div class="card kpi-card">
            <div class="kpi-header">
              <span class="kpi-label">Peak Gas Density &amp; END</span>
              <span class="status-badge status-nominal" id="kpi-density-badge">[NOMINAL]</span>
            </div>
            <div class="kpi-value" id="kpi-density-val">0.00 g/L</div>
            <div class="kpi-sub" id="kpi-end-sub">Max END: 0.0 ft (UHMS Limit: 5.2 g/L)</div>
          </div>
        </div>

        <!-- Card R1: Depth, GF Ceiling & PO2 Profile Chart -->
        <div class="card">
          <div class="section-header">
            <h2 class="section-title">Depth &amp; Decompression Ceiling</h2>
            <div class="segmented-pill" id="bailout-view-toggle" role="group" aria-label="CCR Schedule View" style="display:none;">
              <button type="button" id="view-btn-ccr" class="active" aria-pressed="true" onclick="setScheduleView('primary')">CCR Loop</button>
              <button type="button" id="view-btn-bailout" aria-pressed="false" onclick="setScheduleView('bailout')">OC Bailout</button>
            </div>
          </div>

          <div id="active-warnings-box" class="alert-list" role="status" aria-live="polite"></div>

          <div class="chart-box" id="profile-chart-container"></div>

          <div class="chart-legend">
            <span class="legend-item"><span class="legend-swatch" style="background:#0D9488;"></span>Actual Dive Depth Profile</span>
            <span class="legend-item"><span class="legend-swatch" style="background:#E11D48;"></span>GF Decompression Ceiling</span>
            <span class="legend-item"><span class="legend-swatch" style="background:#D97706;"></span>Decompression Stop / Gas Switch</span>
            <span class="legend-item"><span class="legend-swatch" style="background:#4F46E5;"></span>Inspired PO2 (ATA)</span>
          </div>
        </div>

        <!-- Card R2: Decompression Schedule, Cylinder Gas & Tissue Compartments Tabs -->
        <div class="card">
          <div class="tab-bar" role="tablist" aria-label="Dive Schedule Details" onkeydown="handleTablistKeydown(event)">
            <button type="button" id="sched-tab-btn-steps" class="tab-btn active" role="tab" aria-selected="true" aria-controls="tab-deco-steps" tabindex="0" onclick="switchScheduleTab('tab-deco-steps', this)">Decompression Schedule</button>
            <button type="button" id="sched-tab-btn-cylinders" class="tab-btn" role="tab" aria-selected="false" aria-controls="tab-cylinders" tabindex="-1" onclick="switchScheduleTab('tab-cylinders', this)">Cylinder Gas</button>
            <button type="button" id="sched-tab-btn-compartments" class="tab-btn" role="tab" aria-selected="false" aria-controls="tab-compartments" tabindex="-1" onclick="switchScheduleTab('tab-compartments', this)">Tissue Compartments</button>
          </div>

          <!-- Tab 1: Ascent & Deco Steps -->
          <div id="tab-deco-steps" class="tab-panel active" role="tabpanel" aria-labelledby="sched-tab-btn-steps">
            <div class="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th scope="col">Phase</th>
                    <th scope="col">Depth</th>
                    <th scope="col">Duration</th>
                    <th scope="col">Runtime</th>
                    <th scope="col">Breathing Gas</th>
                    <th scope="col">PO2 (ATA)</th>
                    <th scope="col">END</th>
                    <th scope="col">Density</th>
                    <th scope="col">GF / Lead</th>
                    <th scope="col">CNS %</th>
                    <th scope="col">OTU</th>
                    <th scope="col">Gas Used</th>
                  </tr>
                </thead>
                <tbody id="deco-steps-tbody"></tbody>
              </table>
            </div>
          </div>

          <!-- Tab 2: Cylinder Logistics -->
          <div id="tab-cylinders" class="tab-panel" role="tabpanel" aria-labelledby="sched-tab-btn-cylinders">
            <div class="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th scope="col">Gas Mix</th>
                    <th scope="col">Role</th>
                    <th scope="col">Cylinder</th>
                    <th scope="col">Start PSI</th>
                    <th scope="col">End PSI</th>
                    <th scope="col">Rule of 1/3 Turn PSI</th>
                    <th scope="col">Used / Available</th>
                    <th scope="col">% Used</th>
                    <th scope="col">Status</th>
                  </tr>
                </thead>
                <tbody id="cylinder-logistics-tbody"></tbody>
              </table>
            </div>
          </div>

          <!-- Tab 3: 16-Compartment Matrix -->
          <div id="tab-compartments" class="tab-panel" role="tabpanel" aria-labelledby="sched-tab-btn-compartments">
            <div class="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th scope="col">Comp</th>
                    <th scope="col">N2 t1/2 (m)</th>
                    <th scope="col">He t1/2 (m)</th>
                    <th scope="col">P_N2 (bar)</th>
                    <th scope="col">P_He (bar)</th>
                    <th scope="col">P_Total (bar)</th>
                    <th scope="col">Raw M0 (bar)</th>
                    <th scope="col">GF High M0</th>
                    <th scope="col">Surf GF %</th>
                    <th scope="col">Loading vs M0</th>
                  </tr>
                </thead>
                <tbody id="compartments-tbody"></tbody>
              </table>
            </div>
          </div>
        </div>

      </section>
    </div>

    <!-- ================================================================== -->
    <!-- MAIN TAB 2: DIVER UTILITY TOOLS SUITE (Full-Width Sub-Tabs Screen) -->
    <!-- ================================================================== -->
    <div id="main-view-tools" class="workspace-view" role="tabpanel" aria-labelledby="main-tab-btn-tools">

        <!-- Card R3: Diver Tools -->
        <div class="card">
          <div class="tools-tabbar-row">
            <div class="tab-bar" role="tablist" aria-label="Diver Utility Calculators" onkeydown="handleTablistKeydown(event)">
              <button type="button" id="util-tab-btn-mod" class="tab-btn active" role="tab" aria-selected="true" aria-controls="util-tab-mod" tabindex="0" onclick="switchUtilityTab('util-tab-mod', this)">EAD / END / MOD &amp; Gas Density</button>
              <button type="button" id="util-tab-btn-bestmix" class="tab-btn" role="tab" aria-selected="false" aria-controls="util-tab-bestmix" tabindex="-1" onclick="switchUtilityTab('util-tab-bestmix', this)">Best Mix</button>
              <button type="button" id="util-tab-btn-blender" class="tab-btn" role="tab" aria-selected="false" aria-controls="util-tab-blender" tabindex="-1" onclick="switchUtilityTab('util-tab-blender', this)">Gas Blender</button>
              <button type="button" id="util-tab-btn-density" class="tab-btn" role="tab" aria-selected="false" aria-controls="util-tab-density" tabindex="-1" onclick="switchUtilityTab('util-tab-density', this)">Rock Bottom &amp; Reserves</button>
              <button type="button" id="util-tab-btn-si" class="tab-btn" role="tab" aria-selected="false" aria-controls="util-tab-surface-interval" tabindex="-1" onclick="switchUtilityTab('util-tab-surface-interval', this)">Repetitive / Surface Interval</button>
            </div>
            <button type="button" id="btn-manage-cylinders-tools" class="btn btn-sm" title="Add or manage custom cylinder types across Dive Planner and Diver Tools" onclick="openCylinderManagerModal(this)">Manage Cylinders</button>
          </div>

          <!-- Utility Tab 1: EAD / END / MOD & Max Depth -->
          <div id="util-tab-mod" class="tab-panel active" role="tabpanel" aria-labelledby="util-tab-btn-mod">
            <div class="form-grid-3">
              <div class="field-group">
                <label for="u1-depth">Analysis Depth (<span class="unit-depth-lbl">ft</span>)</label>
                <input type="number" id="u1-depth" value="130" min="10" max="600" step="5" oninput="runUtilityModAndMaxDepth()" onchange="runUtilityModAndMaxDepth()" />
              </div>
              <div class="field-group">
                <label for="u1-fo2">Mix O2 %</label>
                <input type="number" id="u1-fo2" value="32" min="5" max="100" step="1" oninput="runUtilityModAndMaxDepth()" onchange="runUtilityModAndMaxDepth()" />
              </div>
              <div class="field-group">
                <label for="u1-fhe">Mix He %</label>
                <input type="number" id="u1-fhe" value="0" min="0" max="95" step="1" oninput="runUtilityModAndMaxDepth()" onchange="runUtilityModAndMaxDepth()" />
              </div>
            </div>
            <div class="form-grid-3">
              <div class="field-group">
                <label for="u1-cylinder">Cylinder</label>
                <select id="u1-cylinder" class="mono-select" data-default-cylinder="AL80" onchange="runUtilityModAndMaxDepth()"></select>
              </div>
              <div class="field-group">
                <label for="u1-max-po2">Working Max PO2 (ATA)</label>
                <input type="number" id="u1-max-po2" value="1.40" min="1.0" max="1.6" step="0.05" oninput="runUtilityModAndMaxDepth()" onchange="runUtilityModAndMaxDepth()" />
              </div>
              <div class="field-group">
                <label for="u1-max-end">Max END Limit (<span class="unit-depth-lbl">ft</span>)</label>
                <input type="number" id="u1-max-end" value="100" min="30" max="160" step="5" oninput="runUtilityModAndMaxDepth()" onchange="runUtilityModAndMaxDepth()" />
              </div>
            </div>
            <div id="u1-results-box" aria-live="polite" style="margin-top:12px;"></div>
          </div>

          <!-- Utility Tab 2: Best Mix for Depth -->
          <div id="util-tab-bestmix" class="tab-panel" role="tabpanel" aria-labelledby="util-tab-btn-bestmix">
            <div style="display:flex;align-items:center;gap:12px;flex-wrap:wrap;margin-bottom:12px;">
              <span class="blender-pct-label">Gas Mode:</span>
              <div class="segmented-pill" role="group" aria-label="Best Mix Gas Mode">
                <button type="button" id="u2-mode-trimix" class="active" aria-pressed="true" onclick="setBestMixGasMode(true)">Trimix (Allow He)</button>
                <button type="button" id="u2-mode-nitrox" aria-pressed="false" onclick="setBestMixGasMode(false)">Nitrox / Air Only (No He)</button>
              </div>
            </div>
            <div class="form-grid-3">
              <div class="field-group">
                <label for="u2-depth">Target Depth (<span class="unit-depth-lbl">ft</span>)</label>
                <input type="number" id="u2-depth" value="200" min="10" max="600" step="5" oninput="runUtilityBestMix()" onchange="runUtilityBestMix()" />
              </div>
              <div class="field-group">
                <label for="u2-po2">Max Bottom PO2 (ATA)</label>
                <input type="number" id="u2-po2" value="1.40" min="1.0" max="1.6" step="0.05" oninput="runUtilityBestMix()" onchange="runUtilityBestMix()" />
              </div>
              <div class="field-group">
                <label for="u2-end"><span id="u2-end-label-text">Target Max END</span> (<span class="unit-depth-lbl">ft</span>)</label>
                <input type="number" id="u2-end" value="100" min="30" max="150" step="5" oninput="runUtilityBestMix()" onchange="runUtilityBestMix()" />
              </div>
            </div>
            <div id="u2-results-box" aria-live="polite" style="margin-top:12px;"></div>
          </div>

          <!-- Utility Tab 3: Gas Blender, Top-Up & Fill Capacity -->
          <div id="util-tab-blender" class="tab-panel" role="tabpanel" aria-labelledby="util-tab-btn-blender">
            <div class="form-grid-3">
              <div class="field-group">
                <label for="u3-cylinder">Cylinder Type</label>
                <select id="u3-cylinder" class="mono-select" data-default-cylinder="2xLP85" onchange="runUtilityBlender()"></select>
              </div>
              <div class="field-group">
                <label for="u3-start-psi">Residual Pressure (<span class="unit-pressure-lbl">psi</span>)</label>
                <input type="number" id="u3-start-psi" value="500" min="0" max="3500" step="50" oninput="runUtilityBlender()" onchange="runUtilityBlender()" />
              </div>
              <div class="field-group">
                <label for="u3-target-psi">Target Fill Pressure (<span class="unit-pressure-lbl">psi</span>)</label>
                <input type="number" id="u3-target-psi" value="2640" min="500" max="4500" step="50" oninput="runUtilityBlender()" onchange="runUtilityBlender()" />
              </div>
            </div>
            <div class="blender-mix-row">
              <div class="field-group">
                <label for="u3-start-fo2">Residual Gas O2 % / He %</label>
                <div class="blender-mix-pair">
                  <span class="blender-pct-field">
                    <span class="blender-pct-label" aria-hidden="true">O2%</span>
                    <input type="number" id="u3-start-fo2" aria-label="Residual Gas Oxygen Percent" value="18" min="5" max="100" step="1" oninput="runUtilityBlender()" onchange="runUtilityBlender()" />
                  </span>
                  <span class="blender-pct-field">
                    <span class="blender-pct-label" aria-hidden="true">He%</span>
                    <input type="number" id="u3-start-fhe" aria-label="Residual Gas Helium Percent" value="45" min="0" max="95" step="1" oninput="runUtilityBlender()" onchange="runUtilityBlender()" />
                  </span>
                </div>
              </div>
              <div class="field-group">
                <label for="u3-target-fo2">Desired Target O2 % / He %</label>
                <div class="blender-mix-pair">
                  <span class="blender-pct-field">
                    <span class="blender-pct-label" aria-hidden="true">O2%</span>
                    <input type="number" id="u3-target-fo2" aria-label="Target Gas Oxygen Percent" value="21" min="5" max="100" step="1" oninput="runUtilityBlender()" onchange="runUtilityBlender()" />
                  </span>
                  <span class="blender-pct-field">
                    <span class="blender-pct-label" aria-hidden="true">He%</span>
                    <input type="number" id="u3-target-fhe" aria-label="Target Gas Helium Percent" value="35" min="0" max="95" step="1" oninput="runUtilityBlender()" onchange="runUtilityBlender()" />
                  </span>
                </div>
              </div>
            </div>
            <div id="u3-results-box" aria-live="polite" style="margin-top:12px;"></div>
          </div>

          <!-- Utility Tab 4: Rock Bottom & Gas Reserves -->
          <div id="util-tab-density" class="tab-panel" role="tabpanel" aria-labelledby="util-tab-btn-density">
            <div class="tool-header-row">
              <p class="tool-helper-text">Calculates emergency gas-sharing reserve ("Rock Bottom"), Rule of Thirds turn pressure, and Effective Turn Pressure to reach your 1st deco switch or surface.</p>
              <button type="button" id="btn-u4-sync-plan" class="btn btn-sm" onclick="syncRockBottomFromPlan()">Sync from Dive Plan</button>
            </div>
            <div class="form-grid-4">
              <div class="field-group">
                <label for="u4-depth">Max Depth (<span class="unit-depth-lbl">ft</span>)</label>
                <input type="number" id="u4-depth" value="180" min="10" max="600" step="5" oninput="runUtilityDensityAndRockBottom()" onchange="runUtilityDensityAndRockBottom()" />
              </div>
              <div class="field-group">
                <label for="u4-cylinder">Cylinder</label>
                <select id="u4-cylinder" class="mono-select" data-default-cylinder="2xLP85" onchange="onRockBottomCylinderChange()"></select>
              </div>
              <div class="field-group">
                <label for="u4-fill-pressure">Starting Fill (<span class="unit-pressure-lbl">psi</span>)</label>
                <input type="number" id="u4-fill-pressure" value="2640" min="100" max="4500" step="50" oninput="runUtilityDensityAndRockBottom()" onchange="runUtilityDensityAndRockBottom()" />
              </div>
              <div class="field-group">
                <label for="u4-switch-depth">1st Deco Switch (<span class="unit-depth-lbl">ft</span>, 0=Surf)</label>
                <input type="number" id="u4-switch-depth" value="70" min="0" max="400" step="10" oninput="runUtilityDensityAndRockBottom()" onchange="runUtilityDensityAndRockBottom()" />
              </div>
            </div>
            <div class="form-grid-4">
              <div class="field-group">
                <label for="u4-stressed-rmv">Stressed RMV / Diver (<span class="unit-rmv-lbl">cuft/min</span>)</label>
                <input type="number" id="u4-stressed-rmv" value="1.00" min="0.2" max="60" step="0.1" oninput="runUtilityDensityAndRockBottom()" onchange="runUtilityDensityAndRockBottom()" />
              </div>
              <div class="field-group">
                <label for="u4-divers">Divers Sharing Gas</label>
                <input type="number" id="u4-divers" value="2" min="1" max="4" step="1" oninput="runUtilityDensityAndRockBottom()" onchange="runUtilityDensityAndRockBottom()" />
              </div>
              <div class="field-group">
                <label for="u4-problem-min">Bottom Problem Time (min)</label>
                <input type="number" id="u4-problem-min" value="1.0" min="0" max="10" step="0.5" oninput="runUtilityDensityAndRockBottom()" onchange="runUtilityDensityAndRockBottom()" />
              </div>
              <div class="field-group">
                <label for="u4-ascent-rate">Emergency Ascent Rate (<span class="unit-rate-lbl">fpm</span>)</label>
                <input type="number" id="u4-ascent-rate" value="30" min="3" max="60" step="5" oninput="runUtilityDensityAndRockBottom()" onchange="runUtilityDensityAndRockBottom()" />
              </div>
            </div>
            <div id="u4-results-box" aria-live="polite" style="margin-top:12px;"></div>
          </div>

          <!-- Utility Tab 5: Repetitive / Surface Interval CNS % Decay -->
          <div id="util-tab-surface-interval" class="tab-panel" role="tabpanel" aria-labelledby="util-tab-btn-si">
            <div class="tool-header-row">
              <p class="tool-helper-text">Calculates NOAA 90-minute half-time Central Nervous System (CNS %) oxygen toxicity decay during a surface interval between repetitive dives.</p>
              <button type="button" id="btn-u5-sync-plan" class="btn btn-sm" onclick="syncSurfaceIntervalFromPlan()">Sync from Dive Plan</button>
            </div>
            <div class="form-grid-2" style="max-width:520px;">
              <div class="field-group">
                <label for="u5-start-cns">Ending CNS % (Dive 1)</label>
                <input type="number" id="u5-start-cns" value="45.0" min="0" max="200" step="1" oninput="runUtilitySurfaceInterval()" onchange="runUtilitySurfaceInterval()" />
              </div>
              <div class="field-group">
                <label for="u4-si-min">Surface Interval (min)</label>
                <input type="number" id="u4-si-min" value="90" min="0" max="720" step="10" oninput="runUtilitySurfaceInterval()" onchange="runUtilitySurfaceInterval()" />
              </div>
            </div>
            <div id="u5-results-box" aria-live="polite" style="margin-top:12px;"></div>
          </div>

        </div>

    </div>

    <section class="print-safety-block" aria-label="Printable Dive Safety and Verification Notice">
      <h2>Mandatory Verification, Professional Confirmation, and Assumption of Risk Notice</h2>
      <ol>
        <li><strong>Mandatory Verification &amp; Professional Confirmation:</strong> Theoretical mathematical estimate only (not a certified dive computer, medical device, or life-support system). You MUST independently verify all inputs and outputs against a certified dive computer, redundant planner, or recognized agency tables, and review and confirm any dive plan, bailout plan, or gas blend with a certified dive professional, technical diving instructor, or certified gas blender prior to diving.</li>
        <li><strong>Inherent Risks:</strong> Open-circuit (OC), closed-circuit rebreather (CCR), decompression, altitude diving, and high-pressure gas blending carry inherent risks of decompression sickness (DCS), arterial gas embolism (AGE), barotrauma, CNS or pulmonary oxygen toxicity, hypoxia, hypercapnia, inert gas narcosis, CCR loop/sensor/scrubber failure, high-pressure oxygen fire or explosion, serious injury, permanent disability, or death.</li>
        <li><strong>Theoretical Model Limitations:</strong> Calculations implement published approximations (Bühlmann ZH-L16C 1b/1, Haldane, Schreiner, Erik C. Baker Gradient Factors, NOAA CNS %, Lambertsen/Baker OTU, Real-Gas Virial Z-factor). DCS, oxygen toxicity, or other diving injuries can occur even when strictly following a computed schedule.</li>
        <li><strong>Certification, Medical Fitness &amp; Physical Gas Analysis:</strong> Only appropriately certified and medically fit divers (e.g., RSTC Diver Medical clearance) and certified gas blenders using redundant instrumentation and conservative gas reserves may execute technical dives or blend breathing gas. Every breathing gas cylinder MUST be personally and physically analyzed with a calibrated O2/He analyzer and labeled with its MOD prior to diving.</li>
        <li><strong>AI / Automated Output Verification:</strong> If parameters or summaries were generated through an AI agent or automated workflow, verify exact numerical inputs and outputs directly against scripts/zhl16c_planner.py.</li>
        <li><strong>Voluntary Assumption of Risk &amp; License:</strong> By using or printing this plan, you voluntarily assume all risk. Provided &quot;AS IS&quot; without warranty or liability under Apache License 2.0 Sections 7-8 (see LICENSE, NOTICE, and legal/terms.md) to the maximum extent permitted by applicable law.</li>
      </ol>
      <div class="print-checklist-title">Pre-Dive Verification Checklist</div>
      <ul class="print-checklist">
        <li>[ ] Plan independently verified against a certified dive computer, redundant planner, or agency tables</li>
        <li>[ ] Plan / gas blend reviewed and confirmed with a certified dive professional, instructor, or gas blender</li>
        <li>[ ] Every breathing gas cylinder physically analyzed (calibrated O2/He analyzer) and labeled with MOD</li>
        <li>[ ] Diver holds appropriate certification, medical clearance, redundant equipment, and conservative gas reserves</li>
      </ul>
    </section>

  </main>

  <footer class="site-footer">
    <span>Model: Bühlmann ZH-L16C (1b / 1) with Erik C. Baker Gradient Factors, NOAA CNS %, and Lambertsen OTU.</span>
    <span>Verify all outputs independently and confirm plans with a certified dive professional or instructor prior to diving.</span>
  </footer>

  <!-- Accessible Custom Cylinder Type Manager Modal -->
  <div id="cylinder-manager-modal" class="modal-backdrop" role="dialog" aria-modal="true" aria-labelledby="cyl-modal-title" hidden onclick="if (event.target === this) closeCylinderManagerModal()">
    <div class="modal-dialog">
      <div class="modal-header">
        <h2 id="cyl-modal-title" class="section-title">Manage Custom Cylinder Types</h2>
        <button type="button" id="btn-close-cylinder-modal" class="btn btn-sm" aria-label="Close cylinder manager" onclick="closeCylinderManagerModal()">Close</button>
      </div>

      <p class="tool-helper-text">Custom cylinders saved here appear immediately in <strong>Dive Planner (Gas Mixes)</strong> and all <strong>Diver Tools</strong> cylinder selectors, persist in browser <code>localStorage</code>, and are included in <code>Export</code> / <code>Import</code> JSON backups.</p>

      <div id="cyl-modal-alert" role="alert" style="display:none;"></div>

      <div class="form-grid-2">
        <div class="field-group">
          <label for="cyl-input-id">Cylinder ID (1-32 chars)</label>
          <input type="text" id="cyl-input-id" maxlength="32" placeholder="e.g. HP130 or D15_232" oninput="updateCylinderConversionPreview()" />
        </div>
        <div class="field-group">
          <label for="cyl-input-name">Display Name</label>
          <input type="text" id="cyl-input-name" maxlength="64" placeholder="e.g. High Pressure Steel 130" oninput="updateCylinderConversionPreview()" />
        </div>
      </div>

      <div style="display:flex;align-items:center;gap:12px;flex-wrap:wrap;">
        <span class="blender-pct-label">Input Spec Units:</span>
        <div class="segmented-pill" role="group" aria-label="Custom Cylinder Spec Units">
          <button type="button" id="cyl-unit-imperial" class="active" aria-pressed="true" onclick="setCylinderModalUnitMode('imperial')">Imperial (cuft / psi)</button>
          <button type="button" id="cyl-unit-metric" aria-pressed="false" onclick="setCylinderModalUnitMode('metric')">Metric (L / bar)</button>
        </div>
      </div>

      <div id="cyl-inputs-imperial" class="form-grid-2">
        <div class="field-group">
          <label for="cyl-input-cuft">Rated Capacity (cuft)</label>
          <input type="number" id="cyl-input-cuft" value="130" min="1" max="1000" step="0.1" oninput="updateCylinderConversionPreview()" onchange="updateCylinderConversionPreview()" />
        </div>
        <div class="field-group">
          <label for="cyl-input-psi">Working Pressure (psi)</label>
          <input type="number" id="cyl-input-psi" value="3442" min="100" max="6000" step="10" oninput="updateCylinderConversionPreview()" onchange="updateCylinderConversionPreview()" />
        </div>
      </div>

      <div id="cyl-inputs-metric" class="form-grid-2" style="display:none;">
        <div class="field-group">
          <label for="cyl-input-liters">Water Volume (L)</label>
          <input type="number" id="cyl-input-liters" value="15.0" min="0.5" max="200" step="0.1" oninput="updateCylinderConversionPreview()" onchange="updateCylinderConversionPreview()" />
        </div>
        <div class="field-group">
          <label for="cyl-input-bar">Working Pressure (bar)</label>
          <input type="number" id="cyl-input-bar" value="232" min="10" max="420" step="1" oninput="updateCylinderConversionPreview()" onchange="updateCylinderConversionPreview()" />
        </div>
      </div>

      <div id="cyl-conversion-preview" class="modal-preview-box" aria-live="polite"></div>

      <div style="display:flex;align-items:center;justify-content:flex-end;gap:8px;flex-wrap:wrap;">
        <button type="button" id="btn-save-custom-cylinder" class="btn btn-primary" onclick="saveCustomCylinderFromModal()">Save Cylinder</button>
      </div>

      <div>
        <h3 class="section-title" style="font-size:0.9rem;margin-bottom:8px;">Custom Cylinders</h3>
        <div class="table-wrap">
          <table>
            <thead>
              <tr>
                <th scope="col">ID</th>
                <th scope="col">Name</th>
                <th scope="col">Imperial</th>
                <th scope="col">Metric</th>
                <th scope="col">Source</th>
                <th scope="col">Action</th>
              </tr>
            </thead>
            <tbody id="custom-cylinders-tbody"></tbody>
          </table>
        </div>
      </div>

      <div class="modal-cli-hint">
        CLI permanent sync: <code>python3 scripts/zhl16c_planner.py cylinders --action save --cylinder-id HP130 --name &quot;High Pressure Steel 130&quot; --rated-cuft 130 --rated-psi 3442</code>
      </div>
    </div>
  </div>

  <!-- Embedded Empirical Benchmark Data & Complete Client-Side ZH-L16C + GF Engine -->
  <script>
    const BENCHMARK_DATA = __EMBEDDED_BENCHMARK_JSON__;
    const PLANNER_CONSTANTS = __EMBEDDED_CONSTANTS_JSON__;
    const hasOwn = (obj, key) => Object.prototype.hasOwnProperty.call(obj, key);

    // Physical Constants & Tables (sourced from scripts/zhl16c_planner.py)
    const {
      P0_BAR,
      P0_PSI,
      P_H2O_BAR,
      AIR_F_O2,
      AIR_F_N2,
      K_MSW_BAR,
      K_FSW_BAR,
      K_MFW_BAR,
      K_FFW_BAR,
      RHO_O2_STP,
      RHO_N2_STP,
      RHO_HE_STP,
      CUFT_TO_LITERS,
      ZHL16C_1B,
      ZHL16C_1A,
      ZHL16C_REST,
      NOAA_SEGMENTS,
      UNIT_DEFAULTS,
      SAFETY_VERIFICATION_NOTICE
    } = PLANNER_CONSTANTS;
    const LN2 = Math.log(2.0);
    const NOAA_BOUNDARIES = [NOAA_SEGMENTS[0][0], ...NOAA_SEGMENTS.map(s => s[1])];
    function unitDefaults(depthUnits) {
      return UNIT_DEFAULTS[depthUnits === "meters" ? "metric" : "imperial"];
    }

    // Live Application State
    let appState = {
      diveMode: "OC",
      scheduleView: "primary",
      depthUnits: "feet",
      volumeUnits: "cuft",
      waterType: "salt",
      bestMixAllowHe: true,
      gases: [
        { name: "Tx 18/45", f_o2: 0.18, f_he: 0.45, role: "bottom", max_po2: 1.40, switch_depth: 180, cylinder_preset: "2xLP85", start_pressure_psi: 2640, enabled: true },
        { name: "EAN50", f_o2: 0.50, f_he: 0.00, role: "deco", max_po2: 1.60, switch_depth: 70, cylinder_preset: "AL80", start_pressure_psi: 3000, enabled: true },
        { name: "O2 100%", f_o2: 1.00, f_he: 0.00, role: "deco", max_po2: 1.60, switch_depth: 20, cylinder_preset: "AL40", start_pressure_psi: 3000, enabled: true }
      ],
      lastPlanResult: null
    };

    function safeStorageGet(key, fallback = null) {
      try {
        const val = localStorage.getItem(key);
        return val !== null && val !== undefined ? val : fallback;
      } catch (e) {
        return fallback;
      }
    }

    function safeStorageSet(key, val) {
      try {
        localStorage.setItem(key, val);
        return true;
      } catch (e) {
        return false;
      }
    }

    function asStrictFiniteNumber(v) {
      if (typeof v === "boolean" || v === null || v === undefined) return NaN;
      if (typeof v === "string" && v.trim() === "") return NaN;
      const n = Number(v);
      return Number.isFinite(n) ? n : NaN;
    }

    // -----------------------------------------------------------------------
    // Theme Management (Light, Dark, System)
    // -----------------------------------------------------------------------
    const mediaDark = window.matchMedia("(prefers-color-scheme: dark)");
    function normalizeThemeMode(mode) {
      return (mode === "dark" || mode === "system") ? mode : "light";
    }
    let currentThemeMode = normalizeThemeMode(safeStorageGet("theme-preference", "light"));

    function applyEffectiveTheme(mode) {
      const validMode = normalizeThemeMode(mode);
      let effective = validMode;
      if (validMode === "system") {
        effective = mediaDark.matches ? "dark" : "light";
      }
      document.documentElement.setAttribute("data-theme", effective);
      ["light", "dark", "system"].forEach(m => {
        const btn = document.getElementById("theme-btn-" + m);
        if (btn) {
          const isActive = (m === validMode);
          btn.classList.toggle("active", isActive);
          btn.setAttribute("aria-pressed", isActive ? "true" : "false");
        }
      });
    }

    function setThemeMode(mode) {
      const validMode = normalizeThemeMode(mode);
      currentThemeMode = validMode;
      safeStorageSet("theme-preference", validMode);
      applyEffectiveTheme(validMode);
    }

    mediaDark.addEventListener("change", () => {
      if (currentThemeMode === "system") {
        applyEffectiveTheme("system");
      }
    });

    // -----------------------------------------------------------------------
    // Core ZH-L16C + Gradient Factors Client-Side Mathematical Engine
    // -----------------------------------------------------------------------
    function getZhlTable(comp1Variant) {
      return [comp1Variant === "1" ? ZHL16C_1A : ZHL16C_1B, ...ZHL16C_REST];
    }

    function getHydroGradientBar(depthUnits, waterType = "salt") {
      if (depthUnits === "feet") {
        return waterType === "fresh" ? K_FFW_BAR : K_FSW_BAR;
      }
      return waterType === "fresh" ? K_MFW_BAR : K_MSW_BAR;
    }

    function getSurfacePressureBar(elevFt) {
      const hm = Math.min(15000, Math.max(0, elevFt)) * 0.3048;
      return P0_BAR * Math.pow(1.0 - 2.25577e-5 * hm, 5.25588);
    }

    function formatGasName(fO2, fHe) {
      const o2 = Math.round(fO2 * 100);
      const he = Math.round(fHe * 100);
      if (he > 0) return `Tx ${o2}/${he}`;
      if (o2 === 21) return "Air (21%)";
      if (o2 === 100) return "O2 100%";
      return `EAN${o2}`;
    }

    function alveolarInertPressures(pAmbBar, fO2, fHe, diveMode, setpointBar) {
      const fN2 = Math.max(0, 1.0 - fO2 - fHe);
      const pDry = Math.max(0, pAmbBar - P_H2O_BAR);
      if (diveMode === "OC") {
        return { piN2: pDry * fN2, piHe: pDry * fHe, fO2Eff: fO2, fN2Eff: fN2, fHeEff: fHe };
      }
      const pO2Loop = Math.min(setpointBar, pAmbBar);
      const fInert = fN2 + fHe;
      if (fInert <= 1e-9 || pAmbBar <= 1e-9) {
        return { piN2: 0, piHe: 0, fO2Eff: 1.0, fN2Eff: 0, fHeEff: 0 };
      }
      const n2Share = fN2 / fInert;
      const heShare = fHe / fInert;
      const pInertAlv = Math.max(0, pAmbBar - P_H2O_BAR - pO2Loop);
      const pInertLoop = Math.max(0, pAmbBar - pO2Loop);
      return {
        piN2: pInertAlv * n2Share,
        piHe: pInertAlv * heShare,
        fO2Eff: pO2Loop / pAmbBar,
        fN2Eff: (pInertLoop / pAmbBar) * n2Share,
        fHeEff: (pInertLoop / pAmbBar) * heShare
      };
    }

    function haldaneStep(p0, pi0, halfTime, dt) {
      if (dt <= 0) return p0;
      const k = LN2 / halfTime;
      return pi0 + (p0 - pi0) * Math.exp(-k * dt);
    }

    function schreinerStep(p0, pi0, piEnd, halfTime, dt) {
      if (dt <= 0) return p0;
      const r = (piEnd - pi0) / dt;
      if (Math.abs(r) < 1e-12) return haldaneStep(p0, pi0, halfTime, dt);
      const k = LN2 / halfTime;
      return pi0 + r * (dt - 1.0 / k) - (pi0 - p0 - r / k) * Math.exp(-k * dt);
    }

    function compCeilingBar(pN2, pHe, aN2, bN2, aHe, bHe, gf) {
      const pTot = pN2 + pHe;
      if (pTot <= 1e-12) return { pTol: 0, aW: aN2, bW: bN2 };
      const aW = (aN2 * pN2 + aHe * pHe) / pTot;
      const bW = (bN2 * pN2 + bHe * pHe) / pTot;
      const denom = (gf / bW) - gf + 1.0;
      return { pTol: Math.max(0, (pTot - aW * gf) / denom), aW, bW };
    }

    function noaaTLim(po2Ata) {
      if (po2Ata <= 0.50) return null;
      for (const [low, high, m, b] of NOAA_SEGMENTS) {
        if (po2Ata <= high + 1e-9) return Math.max(1.0, m * po2Ata + b);
      }
      return Math.max(1.0, 45.0 * Math.exp(-5.0 * (po2Ata - 1.60)));
    }

    function calcCnsSegment(po2Start, po2End, dt) {
      if (dt <= 0 || Math.max(po2Start, po2End) <= 0.50) return 0;
      if (Math.abs(po2End - po2Start) < 1e-7) {
        const tLim = noaaTLim(po2Start);
        return tLim ? (dt / tLim) * 100.0 : 0;
      }
      const pMin = Math.min(po2Start, po2End);
      const pMax = Math.max(po2Start, po2End);
      const totalDp = pMax - pMin;
      const cuts = [pMin];
      for (const bPt of NOAA_BOUNDARIES) {
        if (pMin + 1e-9 < bPt && bPt < pMax - 1e-9) cuts.push(bPt);
      }
      cuts.push(pMax);
      let cnsTotal = 0.0;
      for (let i = 0; i < cuts.length - 1; i++) {
        const pa = cuts[i];
        const pb = cuts[i + 1];
        const subDt = dt * ((pb - pa) / totalDp);
        const pMid = 0.5 * (pa + pb);
        if (pMid <= 0.50) continue;
        const seg = NOAA_SEGMENTS.find(([low, high]) => pMid >= low - 1e-9 && pMid <= high + 1e-9);
        if (seg) {
          const [, , segM, segB] = seg;
          const rO2 = (pb - pa) / subDt;
          const tA = Math.max(1.0, segM * pa + segB);
          const tB = Math.max(1.0, segM * pb + segB);
          cnsTotal += (1.0 / (segM * rO2)) * Math.log(tB / tA) * 100.0;
          continue;
        }
        const tMid = noaaTLim(pMid);
        if (tMid) cnsTotal += (subDt / tMid) * 100.0;
      }
      return Math.max(0.0, cnsTotal);
    }

    function calcOtuSegment(po2Start, po2End, dt) {
      if (dt <= 0 || Math.max(po2Start, po2End) <= 0.50) return 0;
      if (Math.abs(po2End - po2Start) < 1e-6) {
        return po2Start <= 0.50 ? 0 : dt * Math.pow((po2Start - 0.50) / 0.50, 5.0 / 6.0);
      }
      let pLow = Math.min(po2Start, po2End);
      const pHigh = Math.max(po2Start, po2End);
      let activeDt = dt;
      if (pLow < 0.50) {
        activeDt = dt * ((pHigh - 0.50) / (pHigh - pLow));
        pLow = 0.50;
      }
      if (pHigh - pLow < 1e-6) return activeDt * Math.pow((pHigh - 0.50) / 0.50, 5.0 / 6.0);
      const tHigh = Math.pow((pHigh - 0.50) / 0.50, 11.0 / 6.0);
      const tLow = Math.pow((pLow - 0.50) / 0.50, 11.0 / 6.0);
      return ((3.0 * activeDt) / (11.0 * (pHigh - pLow))) * (tHigh - tLow);
    }

    function calcGasProps(depth, fO2, fHe, o2Narcotic, elevFt, depthUnits, diveMode, spAta, maxPo2 = 1.40, maxEnd = 100.0, waterType = "salt") {
      const fN2 = Math.max(0, 1.0 - fO2 - fHe);
      const pSurf = getSurfacePressureBar(elevFt);
      const k = getHydroGradientBar(depthUnits, waterType);
      const dSurf = pSurf / k;
      const pAmb = pSurf + Math.max(0, depth) * k;
      const alv = alveolarInertPressures(pAmb, fO2, fHe, diveMode, spAta * P0_BAR);

      const modWork = Math.max(0, ((maxPo2 * P0_BAR / fO2) - pSurf) / k);
      const modDeco = Math.max(0, ((1.60 * P0_BAR / fO2) - pSurf) / k);
      const minOd = fO2 < 0.18 ? Math.max(0, ((0.16 * P0_BAR / fO2) - pSurf) / k) : 0.0;
      const ead = Math.max(0, (depth + dSurf) * (alv.fN2Eff / AIR_F_N2) - dSurf);

      let endVal, mndVal;
      if (o2Narcotic) {
        endVal = Math.max(0, (depth + dSurf) * Math.max(1e-6, 1.0 - alv.fHeEff) - dSurf);
        mndVal = Math.max(0, ((maxEnd + dSurf) / Math.max(1e-6, 1.0 - fHe)) - dSurf);
      } else {
        endVal = ead;
        mndVal = fN2 > 1e-6 ? Math.max(0, ((maxEnd + dSurf) * AIR_F_N2 / fN2) - dSurf) : 1000.0;
      }

      const rhoSurf = alv.fO2Eff * RHO_O2_STP + alv.fN2Eff * RHO_N2_STP + alv.fHeEff * RHO_HE_STP;
      const rhoDepth = rhoSurf * (pAmb / P0_BAR);
      const rhoOcSurf = fO2 * RHO_O2_STP + fN2 * RHO_N2_STP + fHe * RHO_HE_STP;
      const mdd52 = Math.max(0, (((5.2 / rhoOcSurf) * P0_BAR) - pSurf) / k);
      const mdd62 = Math.max(0, (((6.2 / rhoOcSurf) * P0_BAR) - pSurf) / k);
      const po2Ata = (pAmb * alv.fO2Eff) / P0_BAR;

      return {
        po2Ata, modWork, modDeco, minOd, ead, end: endVal, mnd: mndVal,
        rhoSurf, rhoDepth, mdd52, mdd62, fO2Eff: alv.fO2Eff, fHeEff: alv.fHeEff, fN2Eff: alv.fN2Eff
      };
    }

    function formatMMSS(minVal) {
      const totalSec = Math.round(minVal * 60);
      const mm = Math.floor(totalSec / 60);
      const ss = totalSec % 60;
      return String(mm).padStart(2, "0") + ":" + String(ss).padStart(2, "0");
    }

    function selectBestDecoGas(depth, gases, currentGas, pSurf, kBar, stopSize) {
      const pAmb = pSurf + depth * kBar;
      const cands = gases.filter(g => {
        if (!g.enabled) return false;
        const swNum = asStrictFiniteNumber(g.switch_depth);
        let sw;
        if (Number.isFinite(swNum) && swNum > 0) {
          sw = swNum;
        } else {
          const pMaxBar = (g.max_po2 || 1.6) * P0_BAR / g.f_o2;
          const modRaw = Math.max(0, (pMaxBar - pSurf) / kBar);
          sw = g.role === "deco"
            ? Math.max(stopSize, Math.floor((modRaw + 1e-6) / stopSize) * stopSize)
            : Math.round(modRaw * 10) / 10;
        }
        const po2Ata = (pAmb * g.f_o2) / P0_BAR;
        return depth <= sw + 1e-6 && po2Ata >= 0.16 && po2Ata <= (g.max_po2 || 1.6) + 0.05;
      });
      if (!cands.length) return currentGas;
      cands.sort((a, b) => (b.f_o2 - a.f_o2) || ((1 - a.f_o2 - a.f_he) - (1 - b.f_o2 - b.f_he)));
      return cands[0];
    }

    function solveStopWaitMin(tissuesN2, tissuesHe, table, pStop, pNext, dtAsc, quantumMin, decayQN2, decayQHe, gas, ascentMode, spDecoBar, gfNext) {
      const a0 = alveolarInertPressures(pStop, gas.f_o2, gas.f_he, ascentMode, spDecoBar);
      const isFlat = Math.abs(pNext - pStop) < 1e-9 || dtAsc <= 0;
      let rN2 = 0.0;
      let rHe = 0.0;
      let useSchN2 = false;
      let useSchHe = false;
      if (!isFlat) {
        const a1 = alveolarInertPressures(pNext, gas.f_o2, gas.f_he, ascentMode, spDecoBar);
        rN2 = (a1.piN2 - a0.piN2) / dtAsc;
        rHe = (a1.piHe - a0.piHe) / dtAsc;
        useSchN2 = Math.abs(rN2) >= 1e-12;
        useSchHe = Math.abs(rHe) >= 1e-12;
      }
      const pi0N2 = a0.piN2;
      const pi0He = a0.piHe;
      const expN2 = new Array(16);
      const baseN2 = new Array(16);
      const rokN2 = new Array(16);
      const expHe = new Array(16);
      const baseHe = new Array(16);
      const rokHe = new Array(16);
      if (dtAsc > 0) {
        for (let i = 0; i < 16; i++) {
          const kN2 = LN2 / table[i][1];
          const kHe = LN2 / table[i][4];
          expN2[i] = Math.exp(-kN2 * dtAsc);
          expHe[i] = Math.exp(-kHe * dtAsc);
          if (useSchN2) {
            rokN2[i] = rN2 / kN2;
            baseN2[i] = pi0N2 + rN2 * (dtAsc - 1.0 / kN2);
          }
          if (useSchHe) {
            rokHe[i] = rHe / kHe;
            baseHe[i] = pi0He + rHe * (dtAsc - 1.0 / kHe);
          }
        }
      }
      const simN2 = tissuesN2.slice();
      const simHe = tissuesHe.slice();
      const pLimit = pNext + 1e-5;
      let waitMin = 0.0;
      let blocker = 0;
      while (true) {
        let blocked = false;
        for (let offset = 0; offset < 16; offset++) {
          const i = (blocker + offset) & 15;
          const row = table[i];
          const p0N2 = simN2[i];
          const p0He = simHe[i];
          let pN2 = p0N2;
          let pHe = p0He;
          if (dtAsc > 0) {
            pN2 = useSchN2 ? baseN2[i] - (pi0N2 - p0N2 - rokN2[i]) * expN2[i] : pi0N2 + (p0N2 - pi0N2) * expN2[i];
            pHe = useSchHe ? baseHe[i] - (pi0He - p0He - rokHe[i]) * expHe[i] : pi0He + (p0He - pi0He) * expHe[i];
          }
          const pTot = pN2 + pHe;
          if (pTot > 1e-12) {
            const aW = (row[2] * pN2 + row[5] * pHe) / pTot;
            const bW = (row[3] * pN2 + row[6] * pHe) / pTot;
            const pTol = (pTot - aW * gfNext) / ((gfNext / bW) - gfNext + 1.0);
            if (pTol > pLimit) {
              blocker = i;
              blocked = true;
              break;
            }
          }
        }
        if (!blocked) return { waitMin, timedOut: false };
        waitMin += quantumMin;
        for (let i = 0; i < 16; i++) {
          simN2[i] = pi0N2 + (simN2[i] - pi0N2) * decayQN2[i];
          simHe[i] = pi0He + (simHe[i] - pi0He) * decayQHe[i];
        }
        if (waitMin > 2400) return { waitMin, timedOut: true };
      }
    }

    function executeSingleSchedule(cfg, scheduleMode) {
      const table = getZhlTable(cfg.comp1);
      const waterType = cfg.waterType === "fresh" ? "fresh" : "salt";
      const pSurf = getSurfacePressureBar(cfg.elevationFt);
      const kBar = getHydroGradientBar(cfg.depthUnits, waterType);
      const dSurf = pSurf / kBar;
      const gfLow = cfg.gfLow / 100.0;
      const gfHigh = cfg.gfHigh / 100.0;

      const initN2 = (pSurf - P_H2O_BAR) * AIR_F_N2;
      let tissuesN2 = Array(16).fill(initN2);
      let tissuesHe = Array(16).fill(0.0);

      const enabledGases = cfg.gases.filter(g => g.enabled);
      const defaultOcGas = {
        name: "EAN32", f_o2: 0.32, f_he: 0.0, role: "bottom", max_po2: 1.4, cylinder_preset: "AL80", start_pressure_psi: 3000, enabled: true
      };
      const defaultDiluent = {
        name: "Diluent Tx 13/54", f_o2: 0.13, f_he: 0.54, role: "diluent", max_po2: 1.4, cylinder_preset: "3L_200", start_pressure_psi: 2900, enabled: true
      };
      let bottomGas, decoGases, relevantGases;
      if (scheduleMode === "CCR" || scheduleMode === "BAILOUT") {
        const diluent = enabledGases.find(g => g.role === "diluent") || enabledGases[0] || defaultDiluent;
        const bailoutOnly = enabledGases.filter(g => g.role !== "diluent");
        decoGases = scheduleMode === "BAILOUT"
          ? (bailoutOnly.length ? bailoutOnly : (enabledGases.length ? enabledGases : [diluent]))
          : [diluent];
        bottomGas = diluent;
        relevantGases = scheduleMode === "CCR" ? [diluent] : decoGases;
      } else {
        bottomGas = enabledGases.find(g => g.role === "bottom") || enabledGases[0] || defaultOcGas;
        decoGases = enabledGases.length ? enabledGases : [bottomGas];
        relevantGases = decoGases;
      }
      const bottomMode = (scheduleMode === "CCR" || scheduleMode === "BAILOUT") ? "CCR" : "OC";
      const spBottomBar = cfg.spUnits === "ATA" ? cfg.spBottom * P0_BAR : cfg.spBottom;
      const spDecoBar = cfg.spUnits === "ATA" ? cfg.spDeco * P0_BAR : cfg.spDeco;

      let runtimeMin = 0.0;
      let currentDepth = 0.0;
      let cnsTotal = 0.0;
      let otuTotal = 0.0;
      const steps = [];
      const profilePoints = [];
      const gasConsumption = {};
      const warnings = [];

      function controllingCeiling(n2Arr, heArr, gfVal) {
        let maxP = 0.0;
        let leadLbl = table[0][0];
        for (let i = 0; i < 16; i++) {
          const [lbl, , aN2, bN2, , aHe, bHe] = table[i];
          const { pTol } = compCeilingBar(n2Arr[i], heArr[i], aN2, bN2, aHe, bHe, gfVal);
          if (pTol > maxP) {
            maxP = pTol;
            leadLbl = lbl;
          }
        }
        return { maxP, leadLbl };
      }

      function evolveFromAlv(n2Arr, heArr, a0, a1, isFlat, dt) {
        const nextN2 = new Array(16);
        const nextHe = new Array(16);
        for (let i = 0; i < 16; i++) {
          const [, thN2, , , thHe] = table[i];
          nextN2[i] = isFlat ? haldaneStep(n2Arr[i], a0.piN2, thN2, dt) : schreinerStep(n2Arr[i], a0.piN2, a1.piN2, thN2, dt);
          nextHe[i] = isFlat ? haldaneStep(heArr[i], a0.piHe, thHe, dt) : schreinerStep(heArr[i], a0.piHe, a1.piHe, thHe, dt);
        }
        return { nextN2, nextHe };
      }

      function segMetricsFromAlv(dVal, pAmb, alv) {
        const po2Ata = (pAmb * alv.fO2Eff) / P0_BAR;
        const ead = Math.max(0, (dVal + dSurf) * (alv.fN2Eff / AIR_F_N2) - dSurf);
        const end = cfg.o2Narcotic
          ? Math.max(0, (dVal + dSurf) * Math.max(1e-6, 1.0 - alv.fHeEff) - dSurf)
          : ead;
        const rhoSurf = alv.fO2Eff * RHO_O2_STP + alv.fN2Eff * RHO_N2_STP + alv.fHeEff * RHO_HE_STP;
        return { po2Ata, end, rhoDepth: rhoSurf * (pAmb / P0_BAR) };
      }

      function pushProfilePoint(dVal, tVal, ceilD, po2Ata, gasLabel) {
        profilePoints.push({
          time_min: tVal,
          depth: dVal,
          ceiling_depth: ceilD,
          po2_ata: po2Ata,
          gas_name: gasLabel
        });
      }

      function appendSegment(phase, dStart, dEnd, dt, gas, modeStr, spBar, rmvRate, gfEval) {
        if (dt <= 1e-9) return;
        const tStart = runtimeMin;
        const cnsStart = cnsTotal;
        const otuStart = otuTotal;
        const { maxP: maxPStart } = controllingCeiling(tissuesN2, tissuesHe, gfEval);
        const ceilStart = Math.max(0, (maxPStart - pSurf) / kBar);
        const pStart = pSurf + dStart * kBar;
        const pEnd = pSurf + dEnd * kBar;
        const a0 = alveolarInertPressures(pStart, gas.f_o2, gas.f_he, modeStr, spBar);
        const isFlat = Math.abs(pEnd - pStart) < 1e-9;
        const a1 = isFlat ? a0 : alveolarInertPressures(pEnd, gas.f_o2, gas.f_he, modeStr, spBar);
        const propsStart = segMetricsFromAlv(dStart, pStart, a0);
        const propsEnd = isFlat ? propsStart : segMetricsFromAlv(dEnd, pEnd, a1);
        const gasLabel = modeStr === "OC" ? gas.name : `${gas.name} (SP ${(spBar / P0_BAR).toFixed(2)})`;
        if (profilePoints.length > 0 && profilePoints[profilePoints.length - 1].gas_name !== gasLabel) {
          pushProfilePoint(dStart, tStart, ceilStart, propsStart.po2Ata, gasLabel);
        }

        const evolved = evolveFromAlv(tissuesN2, tissuesHe, a0, a1, isFlat, dt);
        tissuesN2 = evolved.nextN2;
        tissuesHe = evolved.nextHe;

        cnsTotal += calcCnsSegment(propsStart.po2Ata, propsEnd.po2Ata, dt);
        otuTotal += calcOtuSegment(propsStart.po2Ata, propsEnd.po2Ata, dt);

        const pAvg = 0.5 * (pStart + pEnd);
        const volUsed = modeStr === "OC" ? rmvRate * (pAvg / P0_BAR) * dt : 0.0;
        if (modeStr === "OC") {
          gasConsumption[gas.name] = (gasConsumption[gas.name] || 0.0) + volUsed;
        }

        runtimeMin += dt;
        currentDepth = dEnd;

        const { maxP, leadLbl } = controllingCeiling(tissuesN2, tissuesHe, gfEval);
        const ceilDepth = Math.max(0, (maxP - pSurf) / kBar);

        if (propsEnd.po2Ata < 0.16 && dEnd > 0) {
          warnings.push(`HYPOXIC_WARNING: PO2 (${propsEnd.po2Ata.toFixed(2)} ATA) below 0.16 ATA on ${gas.name} at ${dEnd.toFixed(0)} ${cfg.depthUnits}.`);
        }
        if (propsEnd.po2Ata > 1.65) {
          warnings.push(`HYPEROXIC_WARNING: PO2 (${propsEnd.po2Ata.toFixed(2)} ATA) exceeds 1.60 ATA on ${gas.name} at ${dEnd.toFixed(0)} ${cfg.depthUnits}.`);
        }
        if (propsEnd.rhoDepth > 5.2) {
          warnings.push(`GAS_DENSITY_ALERT: ${propsEnd.rhoDepth.toFixed(2)} g/L exceeds 5.2 g/L threshold at ${dEnd.toFixed(0)} ${cfg.depthUnits} on ${gas.name}.`);
        }

        steps.push({
          phase,
          start_time_min: tStart,
          start_depth: dStart,
          start_ceiling_depth: ceilStart,
          start_po2_ata: propsStart.po2Ata,
          start_end: propsStart.end,
          start_density_g_l: propsStart.rhoDepth,
          start_cns_pct: cnsStart,
          start_otu: otuStart,
          depth: dEnd,
          duration_min: dt,
          duration_mmss: formatMMSS(dt),
          runtime_min: runtimeMin,
          runtime_mmss: formatMMSS(runtimeMin),
          gas_name: gasLabel,
          po2_ata: propsEnd.po2Ata,
          end: propsEnd.end,
          density_g_l: propsEnd.rhoDepth,
          ceiling_depth: ceilDepth,
          gf_target: gfEval * 100.0,
          leading_compartment: leadLbl,
          cns_pct: cnsTotal,
          otu: otuTotal,
          gas_volume_used: volUsed
        });
        pushProfilePoint(dEnd, runtimeMin, ceilDepth, propsEnd.po2Ata, gasLabel);
      }

      const initCeil = Math.max(0, (controllingCeiling(tissuesN2, tissuesHe, gfLow).maxP - pSurf) / kBar);
      const initAlv = alveolarInertPressures(pSurf, bottomGas.f_o2, bottomGas.f_he, bottomMode, spBottomBar);
      const initGasLabel = bottomMode === "OC" ? bottomGas.name : `${bottomGas.name} (SP ${(spBottomBar / P0_BAR).toFixed(2)})`;
      pushProfilePoint(0.0, 0.0, initCeil, (pSurf * initAlv.fO2Eff) / P0_BAR, initGasLabel);

      // 1. Descent & Bottom
      const targetD = cfg.depth;
      const travelDt = targetD / cfg.descentRate;
      appendSegment("DESCENT", 0.0, targetD, travelDt, bottomGas, bottomMode, spBottomBar, cfg.bottomRmv, gfLow);
      const bottomRem = Math.max(0.5, cfg.bottomTime - travelDt);
      appendSegment("BOTTOM", targetD, targetD, bottomRem, bottomGas, bottomMode, spBottomBar, cfg.bottomRmv, gfLow);

      // 2. Ascent & Decompression
      const ascentMode = scheduleMode === "CCR" ? "CCR" : "OC";
      const lastStop = ascentMode === "CCR" ? cfg.lastCcrStop : cfg.lastOcStop;
      const effectiveLastStop = Math.min(lastStop, currentDepth);
      let activeAscGas = ascentMode === "CCR"
        ? bottomGas
        : selectBestDecoGas(currentDepth, decoGases, bottomGas, pSurf, kBar, cfg.stopSize);

      const maxStop = Math.floor(currentDepth / cfg.stopSize) * cfg.stopSize;
      const candStops = [];
      for (let d = maxStop; d >= effectiveLastStop - 1e-6; d -= cfg.stopSize) {
        if (d > 0) candStops.push(Number(d.toFixed(4)));
      }
      if (effectiveLastStop > 0 && (!candStops.length || Math.abs(candStops[candStops.length - 1] - effectiveLastStop) > 1e-4)) {
        candStops.push(Number(effectiveLastStop.toFixed(4)));
      }
      candStops.sort((a, b) => b - a);

      function canAscendTo(dFrom, dTo, n2State, heState, gasUse, gfAllow, rateUse) {
        const dt = Math.abs(dFrom - dTo) / rateUse;
        const pFrom = pSurf + dFrom * kBar;
        const pTo = pSurf + dTo * kBar;
        const a0 = alveolarInertPressures(pFrom, gasUse.f_o2, gasUse.f_he, ascentMode, spDecoBar);
        const isFlat = Math.abs(pTo - pFrom) < 1e-9;
        const a1 = isFlat ? a0 : alveolarInertPressures(pTo, gasUse.f_o2, gasUse.f_he, ascentMode, spDecoBar);
        const pLimit = pTo + 1e-5;
        for (let i = 0; i < 16; i++) {
          const [, thN2, aN2, bN2, thHe, aHe, bHe] = table[i];
          const pN2 = isFlat ? haldaneStep(n2State[i], a0.piN2, thN2, dt) : schreinerStep(n2State[i], a0.piN2, a1.piN2, thN2, dt);
          const pHe = isFlat ? haldaneStep(heState[i], a0.piHe, thHe, dt) : schreinerStep(heState[i], a0.piHe, a1.piHe, thHe, dt);
          if (compCeilingBar(pN2, pHe, aN2, bN2, aHe, bHe, gfAllow).pTol > pLimit) return false;
        }
        return true;
      }

      let firstStopDepth = 0.0;
      if (!canAscendTo(currentDepth, 0.0, tissuesN2, tissuesHe, activeAscGas, gfHigh, cfg.ascentRate)) {
        firstStopDepth = effectiveLastStop;
        for (let i = 0; i < candStops.length; i++) {
          const candD = candStops[i];
          const nextSh = (i + 1 < candStops.length) ? candStops[i + 1] : 0.0;
          const gfCheck = nextSh > 0 ? gfLow : gfHigh;
          if (!canAscendTo(currentDepth, nextSh, tissuesN2, tissuesHe, activeAscGas, gfCheck, cfg.ascentRate)) {
            firstStopDepth = candD;
            break;
          }
        }
      }

      let totalDecoMin = 0.0;
      if (firstStopDepth <= 0.0) {
        const ascDt = currentDepth / cfg.ascentRate;
        appendSegment("ASCENT_NO_DECO", currentDepth, 0.0, ascDt, activeAscGas, ascentMode, spDecoBar, cfg.bottomRmv, gfHigh);
      } else {
        const activeStops = candStops.filter(s => s <= firstStopDepth + 1e-6);
        const ascDt = (currentDepth - firstStopDepth) / cfg.ascentRate;
        appendSegment("ASCENT_TO_DECO", currentDepth, firstStopDepth, ascDt, activeAscGas, ascentMode, spDecoBar, cfg.bottomRmv, gfLow);

        const quantumMin = cfg.minStopSec / 60.0;
        const decayQN2 = table.map(row => Math.exp(-(LN2 / row[1]) * quantumMin));
        const decayQHe = table.map(row => Math.exp(-(LN2 / row[4]) * quantumMin));
        for (let i = 0; i < activeStops.length; i++) {
          const stopD = activeStops[i];
          const nextD = (i + 1 < activeStops.length) ? activeStops[i + 1] : 0.0;
          const rateNext = nextD > 0 ? cfg.decoAscentRate : cfg.surfaceAscentRate;
          const gfNext = gfLow + (gfHigh - gfLow) * ((firstStopDepth - nextD) / firstStopDepth);
          const gfCurr = gfLow + (gfHigh - gfLow) * ((firstStopDepth - stopD) / firstStopDepth);

          if (ascentMode === "OC") {
            const bestG = selectBestDecoGas(stopD, decoGases, activeAscGas, pSurf, kBar, cfg.stopSize);
            if (bestG.name !== activeAscGas.name) activeAscGas = bestG;
          }

          const interDt = Math.abs(stopD - nextD) / rateNext;
          const waitRes = solveStopWaitMin(
            tissuesN2, tissuesHe, table,
            pSurf + stopD * kBar, pSurf + nextD * kBar,
            interDt, quantumMin, decayQN2, decayQHe,
            activeAscGas, ascentMode, spDecoBar, gfNext
          );
          let waitMin = waitRes.waitMin;
          if (waitRes.timedOut) {
            warnings.push(`DECO_TIMEOUT_WARNING: Stop at ${stopD.toFixed(1)} ${cfg.depthUnits} exceeded 2400 min cap; ceiling may not be cleared.`);
          }

          if (waitMin > 0 || i === 0) {
            if (waitMin === 0) waitMin = quantumMin;
            appendSegment("DECO_STOP", stopD, stopD, waitMin, activeAscGas, ascentMode, spDecoBar, cfg.decoRmv, gfCurr);
            totalDecoMin += waitMin;
          }

          appendSegment(nextD > 0 ? "DECO_ASCENT" : "SURFACE_ASCENT", stopD, nextD, interDt, activeAscGas, ascentMode, spDecoBar, cfg.decoRmv, gfNext);
          totalDecoMin += interDt;
        }
      }

      // 3. Final 16-Compartment Matrix
      const finalCompartments = table.map((row, idx) => {
        const [lbl, thN2, aN2, bN2, thHe, aHe, bHe] = row;
        const pN2 = tissuesN2[idx];
        const pHe = tissuesHe[idx];
        const pTot = pN2 + pHe;
        const { aW, bW } = compCeilingBar(pN2, pHe, aN2, bN2, aHe, bHe, gfHigh);
        const m0Raw = aW + pSurf / bW;
        const m0Gf = pSurf + gfHigh * (m0Raw - pSurf);
        const surfGf = Math.max(0, ((pTot - pSurf) / (m0Raw - pSurf)) * 100.0);
        return {
          compartment: lbl,
          t_half_n2_min: thN2,
          t_half_he_min: thHe,
          p_n2_bar: pN2,
          p_he_bar: pHe,
          p_total_bar: pTot,
          m0_raw_bar: m0Raw,
          m0_gf_high_bar: m0Gf,
          surface_gf_pct: surfGf,
          pct_of_m0_raw: (pTot / m0Raw) * 100.0
        };
      });

      // 4. Cylinder Logistics
      const cylinderLogistics = relevantGases.map(g => {
        const usedVol = gasConsumption[g.name] || 0.0;
        const spec = getCylinderSpec(g.cylinder_preset, "AL80");
        const startPsi = g.start_pressure_psi || spec.rated_psi;
        const totalAvail = cfg.volumeUnits === "cuft"
          ? spec.rated_cuft * (startPsi / spec.rated_psi)
          : spec.water_liters * (startPsi / P0_PSI);
        const pctUsed = totalAvail > 0 ? (usedVol / totalAvail) * 100.0 : 0.0;
        const endPsi = Math.max(0, startPsi * (1.0 - usedVol / Math.max(1e-6, totalAvail)));
        const turnPsi = Math.round(startPsi * (2.0 / 3.0));
        let status = "OK";
        if (g.role === "bottom" && pctUsed > 66.7) {
          status = "EXCEEDS_1/3_RULE";
          warnings.push(`GAS_RESERVE_WARNING: ${g.name} uses ${pctUsed.toFixed(1)}% of ${g.cylinder_preset} (exceeds 66.7% Rule of Thirds).`);
        } else if (pctUsed > 85.0) {
          status = "CRITICAL_LOW";
          warnings.push(`GAS_CRITICAL: ${g.name} uses ${pctUsed.toFixed(1)}% of ${g.cylinder_preset}.`);
        }
        return {
          gas_name: g.name,
          role: g.role,
          cylinder_preset: g.cylinder_preset,
          start_pressure_psi: Math.round(startPsi),
          end_pressure_psi: Math.round(endPsi),
          turn_pressure_thirds_psi: turnPsi,
          volume_available: totalAvail,
          volume_consumed: usedVol,
          volume_units: cfg.volumeUnits,
          percent_consumed: pctUsed,
          status
        };
      });

      const maxD = Math.max(...steps.map(s => s.depth), 0);
      const maxPo2 = Math.max(...steps.map(s => s.po2_ata), 0);
      const maxEnd = Math.max(...steps.map(s => s.end), 0);
      const maxDens = Math.max(...steps.map(s => s.density_g_l), 0);
      const surfLead = finalCompartments.reduce((best, cur) => cur.surface_gf_pct > best.surface_gf_pct ? cur : best, finalCompartments[0]);

      return {
        schedule_mode: scheduleMode,
        summary: {
          max_depth: maxD,
          total_runtime_min: runtimeMin,
          total_runtime_mmss: formatMMSS(runtimeMin),
          total_deco_min: totalDecoMin,
          total_deco_mmss: formatMMSS(totalDecoMin),
          first_stop_depth: firstStopDepth,
          is_deco_dive: firstStopDepth > 0,
          max_po2_ata: maxPo2,
          max_end: maxEnd,
          max_density_g_l: maxDens,
          final_cns_pct: cnsTotal,
          final_otu: otuTotal,
          surfacing_leading_compartment: surfLead.compartment,
          surfacing_gf_pct: surfLead.surface_gf_pct
        },
        steps,
        profile_points: profilePoints,
        final_compartments: finalCompartments,
        cylinder_logistics: cylinderLogistics,
        warnings: [...new Set(warnings)]
      };
    }

    // -----------------------------------------------------------------------
    // UI State Readers & Updaters
    // -----------------------------------------------------------------------
    function readCurrentConfig() {
      const isMeters = appState.depthUnits === "meters";
      const defs = unitDefaults(appState.depthUnits);
      const maxD = isMeters ? 305 : 1000;
      const rawGfLow = Math.min(100, Math.max(1, readNumericInput("input-gf-low", 30)));
      const gfHigh = Math.min(100, Math.max(1, readNumericInput("input-gf-high", 85)));
      const gfLow = Math.min(rawGfLow, gfHigh);
      return {
        diveMode: appState.diveMode,
        depthUnits: appState.depthUnits,
        volumeUnits: appState.volumeUnits,
        waterType: appState.waterType === "fresh" ? "fresh" : "salt",
        depth: Math.min(maxD, Math.max(1, readNumericInput("input-depth", isMeters ? 45 : 150))),
        bottomTime: Math.max(1, readNumericInput("input-time", 25)),
        gfLow,
        gfHigh,
        comp1: document.getElementById("input-comp1").value,
        o2Narcotic: document.getElementById("input-o2-narc").value === "true",
        spBottom: Math.min(1.60, Math.max(0.40, readNumericInput("input-sp-bottom", 1.20))),
        spDeco: Math.min(1.60, Math.max(0.40, readNumericInput("input-sp-deco", 1.30))),
        spUnits: document.getElementById("input-sp-units").value,
        stopSize: Math.max(1, readNumericInput("input-stop-size", defs.stop_size)),
        lastOcStop: Math.max(1, readNumericInput("input-last-oc-stop", defs.last_oc_stop)),
        lastCcrStop: Math.max(1, readNumericInput("input-last-ccr-stop", defs.last_ccr_stop)),
        minStopSec: Math.min(60, Math.max(1, Math.round(readNumericInput("input-min-stop-sec", 60)))),
        bottomRmv: Math.max(0.1, readNumericInput("input-rmv-bottom", defs.bottom_rmv)),
        decoRmv: Math.max(0.1, readNumericInput("input-rmv-deco", defs.deco_rmv)),
        descentRate: Math.max(1, readNumericInput("input-rate-desc", defs.descent_rate)),
        ascentRate: Math.max(1, readNumericInput("input-rate-asc", defs.ascent_rate)),
        decoAscentRate: Math.max(1, readNumericInput("input-rate-deco", defs.deco_ascent_rate)),
        surfaceAscentRate: Math.max(1, readNumericInput("input-rate-surf", defs.surface_ascent_rate)),
        elevationFt: Math.min(15000, Math.max(0, readNumericInput("input-elevation", 0))),
        gases: appState.gases
      };
    }

    function escapeHtml(val) {
      return String(val === null || val === undefined ? "" : val)
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;")
        .replace(/"/g, "&quot;")
        .replace(/'/g, "&#39;");
    }

    function renderGasInventoryTable(allCyls) {
      const tbody = document.getElementById("gas-inventory-tbody");
      if (!tbody) return;
      const cyls = allCyls || getAllCylinders();
      const keyGroups = partitionCylinderKeys(cyls);
      tbody.innerHTML = "";
      appState.gases.forEach((g, idx) => {
        const rowNum = idx + 1;
        const safeName = escapeHtml(g.name);
        const switchDepthVal = (g.switch_depth !== null && g.switch_depth !== undefined && g.switch_depth !== "")
          ? Number(g.switch_depth)
          : "";
        const tr = document.createElement("tr");
        tr.innerHTML = `
          <td><input type="text" aria-label="Gas mix ${rowNum} name" value="${safeName}" style="width:92px;padding:4px 6px;font-size:0.78rem;" onchange="updateGasField(${idx}, 'name', this.value)" /></td>
          <td><input type="number" aria-label="Gas mix ${rowNum} oxygen percent" value="${Math.round(g.f_o2 * 100)}" min="5" max="100" style="width:54px;padding:4px;" onchange="updateGasFraction(${idx}, 'f_o2', this.value)" /></td>
          <td><input type="number" aria-label="Gas mix ${rowNum} helium percent" value="${Math.round(g.f_he * 100)}" min="0" max="95" style="width:54px;padding:4px;" onchange="updateGasFraction(${idx}, 'f_he', this.value)" /></td>
          <td><input type="number" aria-label="Gas mix ${rowNum} switch depth" value="${switchDepthVal}" placeholder="Auto" min="0" max="400" style="width:58px;padding:4px;" onchange="updateGasField(${idx}, 'switch_depth', this.value.trim() === '' ? null : Number(this.value))" /></td>
          <td>
            <select aria-label="Gas mix ${rowNum} cylinder preset" style="width:88px;padding:4px;font-size:0.75rem;" onchange="updateGasField(${idx}, 'cylinder_preset', this.value)">
              ${buildGasTableCylinderOptionsHtml(g.cylinder_preset, cyls, keyGroups)}
            </select>
          </td>
          <td><input type="checkbox" aria-label="Enable gas mix ${rowNum}" ${g.enabled ? "checked" : ""} onchange="updateGasField(${idx}, 'enabled', this.checked)" /></td>
          <td><button type="button" class="btn btn-sm" aria-label="Remove gas mix ${rowNum}" onclick="removeGasRow(${idx})">Remove</button></td>
        `;
        tbody.appendChild(tr);
      });
    }

    function updateGasField(idx, field, val) {
      if (field === "name") {
        appState.gases[idx][field] = String(val || "").slice(0, 64);
      } else if (field === "cylinder_preset") {
        appState.gases[idx][field] = val;
        const spec = getCylinderSpec(val, "AL80");
        if (spec && Number.isFinite(spec.rated_psi)) {
          appState.gases[idx].start_pressure_psi = spec.rated_psi;
        }
      } else if (field === "switch_depth") {
        const swNum = asStrictFiniteNumber(val);
        appState.gases[idx][field] = Number.isFinite(swNum) ? Math.max(0, swNum) : null;
        if (val !== null && (!Number.isFinite(swNum) || swNum < 0)) {
          renderGasInventoryTable();
        }
      } else {
        appState.gases[idx][field] = val;
      }
      recomputeDashboard();
    }

    function updateGasFraction(idx, field, pctVal) {
      const rawPct = asStrictFiniteNumber(pctVal);
      if (field === "f_o2") {
        const o2 = Math.min(100, Math.max(1, Number.isFinite(rawPct) ? rawPct : 21)) / 100.0;
        appState.gases[idx].f_o2 = o2;
        if (o2 + appState.gases[idx].f_he > 1.0) {
          appState.gases[idx].f_he = Math.max(0, Number((1.0 - o2).toFixed(4)));
        }
      } else {
        const he = Math.min(99, Math.max(0, Number.isFinite(rawPct) ? rawPct : 0)) / 100.0;
        appState.gases[idx].f_he = he;
        if (appState.gases[idx].f_o2 + he > 1.0) {
          appState.gases[idx].f_o2 = Math.max(0.01, Number((1.0 - he).toFixed(4)));
        }
      }
      appState.gases[idx].name = formatGasName(appState.gases[idx].f_o2, appState.gases[idx].f_he);
      renderGasInventoryTable();
      recomputeDashboard();
    }

    function addDefaultGasRow() {
      appState.gases.push({
        name: "EAN32", f_o2: 0.32, f_he: 0.0, role: "deco", max_po2: 1.40,
        switch_depth: appState.depthUnits === "feet" ? 110 : 33, cylinder_preset: "AL80", start_pressure_psi: 3000, enabled: true
      });
      renderGasInventoryTable();
      recomputeDashboard();
    }

    function removeGasRow(idx) {
      if (appState.gases.length <= 1) return;
      appState.gases.splice(idx, 1);
      renderGasInventoryTable();
      recomputeDashboard();
    }

    function syncScheduleViewState(view) {
      const resolved = view === "bailout" ? "bailout" : "primary";
      appState.scheduleView = resolved;
      const btnCcr = document.getElementById("view-btn-ccr");
      const btnBo = document.getElementById("view-btn-bailout");
      if (btnCcr) {
        btnCcr.classList.toggle("active", resolved === "primary");
        btnCcr.setAttribute("aria-pressed", resolved === "primary" ? "true" : "false");
      }
      if (btnBo) {
        btnBo.classList.toggle("active", resolved === "bailout");
        btnBo.setAttribute("aria-pressed", resolved === "bailout" ? "true" : "false");
      }
    }

    function setDiveMode(mode) {
      appState.diveMode = mode;
      const btnOc = document.getElementById("mode-btn-oc");
      const btnCcr = document.getElementById("mode-btn-ccr");
      btnOc.classList.toggle("active", mode === "OC");
      btnOc.setAttribute("aria-pressed", mode === "OC" ? "true" : "false");
      btnCcr.classList.toggle("active", mode === "CCR");
      btnCcr.setAttribute("aria-pressed", mode === "CCR" ? "true" : "false");
      document.getElementById("bailout-view-toggle").style.display = mode === "CCR" ? "inline-flex" : "none";
      if (mode === "OC") syncScheduleViewState("primary");
      recomputeDashboard();
    }

    function setScheduleView(view) {
      syncScheduleViewState(view);
      recomputeDashboard();
    }

    function applyUnitLabelsAndConvertTools(prevDepthUnits, nextDepthUnits) {
      const toMeters = (nextDepthUnits === "meters");
      const btnFeet = document.getElementById("unit-btn-feet");
      const btnMeters = document.getElementById("unit-btn-meters");
      if (btnFeet) {
        btnFeet.classList.toggle("active", !toMeters);
        btnFeet.setAttribute("aria-pressed", !toMeters ? "true" : "false");
      }
      if (btnMeters) {
        btnMeters.classList.toggle("active", toMeters);
        btnMeters.setAttribute("aria-pressed", toMeters ? "true" : "false");
      }
      document.querySelectorAll(".unit-depth-lbl").forEach(el => { el.textContent = toMeters ? "m" : "ft"; });
      document.querySelectorAll(".unit-rmv-lbl").forEach(el => { el.textContent = toMeters ? "L/min" : "cuft/min"; });
      document.querySelectorAll(".unit-rate-lbl").forEach(el => { el.textContent = toMeters ? "m/min" : "fpm"; });
      document.querySelectorAll(".unit-pressure-lbl").forEach(el => { el.textContent = toMeters ? "bar" : "psi"; });

      if (prevDepthUnits === nextDepthUnits) return;
      const factor = toMeters ? 0.3048 : (1.0 / 0.3048);
      const pFactor = toMeters ? (P0_BAR / P0_PSI) : (P0_PSI / P0_BAR);

      const scaleDepthInput = (id, fallbackImp, minVal = 1) => {
        const el = document.getElementById(id);
        if (!el) return;
        const cur = readNumericInput(id, toMeters ? fallbackImp : Math.round(fallbackImp * 0.3048));
        el.value = Math.max(minVal, Math.round(cur * factor));
      };
      const scalePressureInput = (id, fallbackImp, minVal = 0) => {
        const el = document.getElementById(id);
        if (!el) return;
        const cur = readNumericInput(id, toMeters ? fallbackImp : Math.round(fallbackImp * (P0_BAR / P0_PSI)));
        el.value = Math.max(minVal, Math.round(cur * pFactor));
      };

      scaleDepthInput("u1-depth", 130, 1);
      scaleDepthInput("u1-max-end", 100, 10);
      scaleDepthInput("u2-depth", 200, 1);
      scaleDepthInput("u2-end", 100, 10);
      scalePressureInput("u3-start-psi", 500, 0);
      scalePressureInput("u3-target-psi", 2640, 10);
      scaleDepthInput("u4-depth", 180, 1);
      scaleDepthInput("u4-switch-depth", 70, 0);
      scalePressureInput("u4-fill-pressure", 2640, 10);

      const u4Defs = unitDefaults(nextDepthUnits);
      const u4RmvEl = document.getElementById("u4-stressed-rmv");
      const u4AscEl = document.getElementById("u4-ascent-rate");
      if (u4RmvEl) u4RmvEl.value = u4Defs.stressed_rmv;
      if (u4AscEl) u4AscEl.value = u4Defs.ascent_rate;
    }

    function setDepthUnits(units) {
      if (appState.depthUnits === units) return;
      const prevUnits = appState.depthUnits;
      const toMeters = (units === "meters");
      const defs = unitDefaults(units);
      const factor = toMeters ? 0.3048 : (1.0 / 0.3048);
      appState.depthUnits = units;
      appState.volumeUnits = toMeters ? "liters" : "cuft";

      applyUnitLabelsAndConvertTools(prevUnits, units);

      document.getElementById("input-depth").value = Math.max(1, Math.round(readNumericInput("input-depth", toMeters ? 150 : 45) * factor));
      document.getElementById("input-stop-size").value = defs.stop_size;
      document.getElementById("input-last-oc-stop").value = defs.last_oc_stop;
      document.getElementById("input-last-ccr-stop").value = defs.last_ccr_stop;
      document.getElementById("input-rate-desc").value = defs.descent_rate;
      document.getElementById("input-rate-asc").value = defs.ascent_rate;
      document.getElementById("input-rate-deco").value = defs.deco_ascent_rate;
      document.getElementById("input-rate-surf").value = defs.surface_ascent_rate;
      document.getElementById("input-rmv-bottom").value = defs.bottom_rmv;
      document.getElementById("input-rmv-deco").value = defs.deco_rmv;

      appState.gases.forEach(g => {
        if (g.switch_depth) g.switch_depth = Math.round(g.switch_depth * factor);
      });
      renderGasInventoryTable();
      recomputeDashboard(false);
      runAllUtilities();
    }

    function applyGfPreset(low, high) {
      document.getElementById("input-gf-low").value = low;
      document.getElementById("input-gf-high").value = high;
      recomputeDashboard();
    }

    function isValidGasPercent(o2Pct, hePct) {
      return o2Pct >= 1 && o2Pct <= 100 && hePct >= 0 && hePct <= 99 && o2Pct + hePct <= 100.01;
    }

    function computeBestMix(depth, maxPo2, maxEnd, allowHe, cfg) {
      const pSurf = getSurfacePressureBar(cfg.elevationFt);
      const kBar = getHydroGradientBar(cfg.depthUnits, cfg.waterType);
      const dSurf = pSurf / kBar;
      const pAmbAta = (pSurf + depth * kBar) / P0_BAR;
      const fO2 = Math.max(0.05, Math.floor(Math.min(1.0, maxPo2 / pAmbAta) * 100.0 + 1e-9) / 100.0);
      let fHe = 0.0;
      if (allowHe) {
        let fHeNarc;
        if (cfg.o2Narcotic) {
          fHeNarc = Math.max(0.0, 1.0 - ((maxEnd + dSurf) / (depth + dSurf)));
        } else {
          const fN2Max = Math.min(1.0 - fO2, AIR_F_N2 * ((maxEnd + dSurf) / (depth + dSurf)));
          fHeNarc = Math.max(0.0, 1.0 - fO2 - fN2Max);
        }
        const targetRhoSurf = 5.20 / pAmbAta;
        const fHeDens = Math.max(0.0, (fO2 * (RHO_O2_STP - RHO_N2_STP) + RHO_N2_STP - targetRhoSurf) / (RHO_N2_STP - RHO_HE_STP));
        fHe = Math.min(Number((1.0 - fO2).toFixed(2)), Math.ceil(Math.max(fHeNarc, fHeDens) * 100.0 - 1e-9) / 100.0);
      }
      return { fO2, fHe, fN2: Math.max(0, 1.0 - fO2 - fHe), pSurf, kBar };
    }

    // Auto-Select Best Gas + Decompression Plan
    function autoSelectBestGasAndPlan() {
      const cfg = readCurrentConfig();
      const maxEnd = unitDefaults(cfg.depthUnits).max_end;
      const { fO2: fO2Best, fHe: fHeBest } = computeBestMix(cfg.depth, 1.40, maxEnd, true, cfg);
      const isFeet = cfg.depthUnits === "feet";
      const needsDoubles = cfg.depth >= (isFeet ? 130 : 40);

      const isCcr = cfg.diveMode === "CCR";
      const bestName = formatGasName(fO2Best, fHeBest);
      const newGases = [];
      if (isCcr) {
        newGases.push({
          name: `Diluent ${bestName}`,
          f_o2: fO2Best,
          f_he: fHeBest,
          role: "diluent",
          max_po2: 1.40,
          switch_depth: cfg.depth,
          cylinder_preset: "3L_200",
          start_pressure_psi: 2900,
          enabled: true
        });
      }
      newGases.push({
        name: isCcr ? `Bailout ${bestName}` : bestName,
        f_o2: fO2Best,
        f_he: fHeBest,
        role: isCcr ? "bailout" : "bottom",
        max_po2: 1.40,
        switch_depth: cfg.depth,
        cylinder_preset: needsDoubles ? "2xLP85" : "AL80",
        start_pressure_psi: needsDoubles ? 2640 : 3000,
        enabled: true
      });

      const decoRole = isCcr ? "bailout" : "deco";
      const decoPrefix = isCcr ? "Bailout " : "";
      if (fO2Best < 0.18) {
        newGases.push({
          name: `${decoPrefix}EAN32`, f_o2: 0.32, f_he: 0.0, role: decoRole, max_po2: 1.40,
          switch_depth: isFeet ? 110 : 33, cylinder_preset: "AL80", start_pressure_psi: 3000, enabled: true
        });
      }
      if (cfg.depth >= (isFeet ? 100 : 30)) {
        newGases.push({
          name: `${decoPrefix}EAN50`, f_o2: 0.50, f_he: 0.0, role: decoRole, max_po2: 1.60,
          switch_depth: isFeet ? 70 : 21, cylinder_preset: "AL80", start_pressure_psi: 3000, enabled: true
        });
        newGases.push({
          name: `${decoPrefix}O2 100%`, f_o2: 1.00, f_he: 0.0, role: decoRole, max_po2: 1.60,
          switch_depth: isFeet ? 20 : 6, cylinder_preset: "AL40", start_pressure_psi: 3000, enabled: true
        });
      }

      appState.gases = newGases;
      renderGasInventoryTable();
      recomputeDashboard();
    }

    // -----------------------------------------------------------------------
    // SVG Profile Renderer, Dual Y-Axis & Interactive Hover/Keyboard Tooltip
    // -----------------------------------------------------------------------
    function renderProfileSvg(plan, depthUnits) {
      const container = document.getElementById("profile-chart-container");
      const pts = plan.profile_points;
      if (!pts || !pts.length) return;

      const width = container.clientWidth - 24 || 800;
      const height = 290;
      const padL = 54, padR = 64, padT = 22, padB = 32;
      const plotW = Math.max(100, width - padL - padR);
      const plotH = Math.max(80, height - padT - padB);

      const maxT = Math.max(...pts.map(p => p.time_min), 1);
      const maxD = Math.max(...pts.map(p => p.depth), 10) * 1.08;
      const dUnitLbl = depthUnits === "feet" ? "ft" : "m";

      appState.chartGeom = { width, height, padL, padR, padT, padB, plotW, plotH, maxT, maxD, depthUnits, dUnitLbl };
      appState.keyboardChartTime = 0;

      const xOf = t => padL + (t / maxT) * plotW;
      const yOf = d => padT + (d / maxD) * plotH;
      const yPo2 = po2 => padT + plotH - (Math.min(2.0, Math.max(0, po2)) / 2.0) * plotH;

      const depthPath = pts.map((p, i) => `${i === 0 ? "M" : "L"}${xOf(p.time_min).toFixed(1)},${yOf(p.depth).toFixed(1)}`).join(" ");
      const areaPath = `${depthPath} L${xOf(pts[pts.length - 1].time_min).toFixed(1)},${padT} L${padL},${padT} Z`;
      const ceilPath = pts.map((p, i) => `${i === 0 ? "M" : "L"}${xOf(p.time_min).toFixed(1)},${yOf(p.ceiling_depth).toFixed(1)}`).join(" ");
      const po2Path = pts.map((p, i) => `${i === 0 ? "M" : "L"}${xOf(p.time_min).toFixed(1)},${yPo2(p.po2_ata).toFixed(1)}`).join(" ");

      let gridLines = `
        <text x="${padL - 6}" y="${padT - 8}" text-anchor="end" fill="var(--text-secondary)" font-family="var(--font-mono)" font-size="9" font-weight="600">DEPTH (${dUnitLbl.toUpperCase()})</text>
        <text x="${padL + plotW + 6}" y="${padT - 8}" text-anchor="start" fill="var(--accent-tertiary-text)" font-family="var(--font-mono)" font-size="9" font-weight="600">PO2 (ATA)</text>
      `;
      for (let i = 0; i <= 4; i++) {
        const dVal = (maxD / 4) * i;
        const po2Val = 2.0 - 0.5 * i;
        const y = yOf(dVal);
        gridLines += `<line x1="${padL}" y1="${y.toFixed(1)}" x2="${padL + plotW}" y2="${y.toFixed(1)}" stroke="var(--border-color)" stroke-dasharray="3,3" />`;
        gridLines += `<text x="${padL - 6}" y="${(y + 4).toFixed(1)}" text-anchor="end" fill="var(--text-secondary)" font-family="var(--font-mono)" font-size="10">${Math.round(dVal)}${dUnitLbl}</text>`;
        gridLines += `<text x="${padL + plotW + 6}" y="${(y + 4).toFixed(1)}" text-anchor="start" fill="var(--accent-tertiary-text)" font-family="var(--font-mono)" font-size="10">${po2Val.toFixed(2)} ATA</text>`;
      }

      for (let i = 0; i <= 5; i++) {
        const tVal = (maxT / 5) * i;
        const x = xOf(tVal);
        gridLines += `<text x="${x.toFixed(1)}" y="${height - 6}" text-anchor="middle" fill="var(--text-secondary)" font-family="var(--font-mono)" font-size="10">${Math.round(tVal)}m</text>`;
      }

      // Stop markers
      let stopMarkers = "";
      plan.steps.forEach(s => {
        if (s.phase === "DECO_STOP") {
          const cx = xOf(s.runtime_min);
          const cy = yOf(s.depth);
          stopMarkers += `<circle cx="${cx.toFixed(1)}" cy="${cy.toFixed(1)}" r="3.5" fill="#D97706" />`;
        }
      });

      container.innerHTML = `
        <svg id="profile-chart-svg" tabindex="0" role="img" aria-label="Interactive dive depth, gradient factor ceiling, and inspired PO2 profile chart. Use Left and Right arrow keys to inspect telemetry across dive runtime." width="100%" height="${height}" viewBox="0 0 ${width} ${height}" onkeydown="handleChartKeydown(event)" onblur="handleChartMouseLeave()">
          <defs>
            <linearGradient id="depthGrad" x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stop-color="#0D9488" stop-opacity="0.06" />
              <stop offset="100%" stop-color="#0D9488" stop-opacity="0.24" />
            </linearGradient>
          </defs>
          ${gridLines}
          <path d="${areaPath}" fill="url(#depthGrad)" />
          <path d="${po2Path}" fill="none" stroke="#4F46E5" stroke-width="1.5" stroke-dasharray="4,3" opacity="0.85" />
          <path d="${ceilPath}" fill="none" stroke="#E11D48" stroke-width="2" />
          <path d="${depthPath}" fill="none" stroke="#0D9488" stroke-width="2.5" />
          ${stopMarkers}
          <g id="chart-hover-group" style="display:none;pointer-events:none;">
            <line id="hover-crosshair-line" x1="0" y1="${padT}" x2="0" y2="${padT + plotH}" stroke="var(--text-secondary)" stroke-width="1" stroke-dasharray="3,3" />
            <circle id="hover-dot-depth" cx="0" cy="0" r="4.5" fill="#0D9488" stroke="var(--bg-card)" stroke-width="1.5" />
            <circle id="hover-dot-ceil" cx="0" cy="0" r="4.5" fill="#E11D48" stroke="var(--bg-card)" stroke-width="1.5" />
            <circle id="hover-dot-po2" cx="0" cy="0" r="4.5" fill="#4F46E5" stroke="var(--bg-card)" stroke-width="1.5" />
          </g>
          <rect class="chart-hit-area" x="${padL}" y="${padT}" width="${plotW}" height="${plotH}" fill="transparent" style="cursor:crosshair;" onmousemove="handleChartMouseMove(event)" onmouseleave="handleChartMouseLeave()" />
        </svg>
        <div id="chart-hover-tooltip" class="chart-tooltip" role="status" aria-live="polite"></div>
      `;
    }

    function interpolatePlanAtTime(plan, tQuery) {
      if (!plan || !plan.steps || !plan.steps.length) return null;
      const tClamped = Math.min(plan.summary.total_runtime_min, Math.max(0, tQuery));
      let st = plan.steps.find(s => tClamped >= s.start_time_min - 1e-6 && tClamped <= s.runtime_min + 1e-6);
      if (!st) st = tClamped <= 0 ? plan.steps[0] : plan.steps[plan.steps.length - 1];
      const frac = st.duration_min > 1e-9 ? Math.min(1, Math.max(0, (tClamped - st.start_time_min) / st.duration_min)) : 1.0;
      const lerp = (a, b) => a + (b - a) * frac;
      return {
        time_min: tClamped,
        time_mmss: formatMMSS(tClamped),
        phase: st.phase,
        gas_name: st.gas_name,
        leading_compartment: st.leading_compartment,
        depth: lerp(st.start_depth, st.depth),
        ceiling_depth: lerp(st.start_ceiling_depth, st.ceiling_depth),
        po2_ata: lerp(st.start_po2_ata, st.po2_ata),
        end: lerp(st.start_end, st.end),
        density_g_l: lerp(st.start_density_g_l, st.density_g_l),
        cns_pct: lerp(st.start_cns_pct, st.cns_pct),
        otu: lerp(st.start_otu, st.otu)
      };
    }

    function renderChartHoverAtTime(tQuery, relX, relY, preReadContainerRect) {
      const g = appState.chartGeom;
      const plan = appState.lastPlanResult;
      const hoverGrp = document.getElementById("chart-hover-group");
      const tooltip = document.getElementById("chart-hover-tooltip");
      const container = document.getElementById("profile-chart-container");
      if (!g || !plan || !hoverGrp || !tooltip || !container) return;

      const snap = interpolatePlanAtTime(plan, tQuery);
      if (!snap) return;

      const xPx = g.padL + (snap.time_min / g.maxT) * g.plotW;
      const yDepth = g.padT + (snap.depth / g.maxD) * g.plotH;
      const yCeil = g.padT + (snap.ceiling_depth / g.maxD) * g.plotH;
      const yPo2 = g.padT + g.plotH - (Math.min(2.0, Math.max(0, snap.po2_ata)) / 2.0) * g.plotH;

      const line = document.getElementById("hover-crosshair-line");
      const dotD = document.getElementById("hover-dot-depth");
      const dotC = document.getElementById("hover-dot-ceil");
      const dotP = document.getElementById("hover-dot-po2");

      line.setAttribute("x1", xPx.toFixed(1));
      line.setAttribute("x2", xPx.toFixed(1));
      dotD.setAttribute("cx", xPx.toFixed(1));
      dotD.setAttribute("cy", yDepth.toFixed(1));
      dotC.setAttribute("cx", xPx.toFixed(1));
      dotC.setAttribute("cy", yCeil.toFixed(1));
      dotP.setAttribute("cx", xPx.toFixed(1));
      dotP.setAttribute("cy", yPo2.toFixed(1));
      hoverGrp.style.display = "block";

      tooltip.innerHTML = `
        <div style="font-weight:600;border-bottom:1px solid var(--border-color);padding-bottom:4px;margin-bottom:5px;display:flex;justify-content:space-between;gap:10px;">
          <span>Time: ${escapeHtml(snap.time_mmss)}</span>
          <span style="color:var(--accent-primary-text);">${escapeHtml(snap.phase)}</span>
        </div>
        <div><span style="color:var(--accent-primary-text);font-weight:600;">Depth:</span> ${snap.depth.toFixed(1)} ${escapeHtml(g.dUnitLbl)}</div>
        <div><span style="color:var(--status-warning-text);font-weight:600;">GF Ceiling:</span> ${snap.ceiling_depth.toFixed(1)} ${escapeHtml(g.dUnitLbl)} (Comp #${escapeHtml(snap.leading_compartment)})</div>
        <div><span style="color:var(--accent-tertiary-text);font-weight:600;">Inspired PO2:</span> ${snap.po2_ata.toFixed(2)} ATA</div>
        <div><span style="color:var(--accent-secondary-text);font-weight:600;">Gas Mix:</span> ${escapeHtml(snap.gas_name)}</div>
        <div><span style="color:var(--text-secondary);">END / Density:</span> ${snap.end.toFixed(0)} ${escapeHtml(g.dUnitLbl)} / ${snap.density_g_l.toFixed(2)} g/L</div>
        <div><span style="color:var(--text-secondary);">CNS / OTU:</span> ${snap.cns_pct.toFixed(1)}% / ${snap.otu.toFixed(1)}</div>
      `;
      tooltip.style.display = "block";

      const containerRect = preReadContainerRect || container.getBoundingClientRect();
      const ttWidth = tooltip.offsetWidth || 235;
      const ttHeight = tooltip.offsetHeight || 145;
      const leftPos = (relX + 16 + ttWidth > containerRect.width - 12)
        ? Math.max(12, relX - ttWidth - 14)
        : relX + 16;
      const topPos = Math.min(Math.max(12, relY - 24), Math.max(12, containerRect.height - ttHeight - 12));
      tooltip.style.left = `${leftPos}px`;
      tooltip.style.top = `${topPos}px`;
    }

    function handleChartMouseMove(evt) {
      const g = appState.chartGeom;
      const svgEl = document.getElementById("profile-chart-svg");
      const container = document.getElementById("profile-chart-container");
      if (!g || !svgEl || !container) return;

      const rect = svgEl.getBoundingClientRect();
      const scaleX = g.width / Math.max(1, rect.width);
      const svgX = (evt.clientX - rect.left) * scaleX;
      const clampedX = Math.min(g.padL + g.plotW, Math.max(g.padL, svgX));
      const tQuery = ((clampedX - g.padL) / g.plotW) * g.maxT;
      const containerRect = container.getBoundingClientRect();
      renderChartHoverAtTime(tQuery, evt.clientX - containerRect.left, evt.clientY - containerRect.top, containerRect);
    }

    function handleChartKeydown(evt) {
      const g = appState.chartGeom;
      if (!g) return;
      const stepMin = Math.max(0.5, g.maxT / 20.0);
      let nextT = appState.keyboardChartTime || 0;
      if (evt.key === "ArrowRight") {
        nextT = Math.min(g.maxT, nextT + stepMin);
      } else if (evt.key === "ArrowLeft") {
        nextT = Math.max(0, nextT - stepMin);
      } else if (evt.key === "Home") {
        nextT = 0;
      } else if (evt.key === "End") {
        nextT = g.maxT;
      } else if (evt.key === "Escape") {
        handleChartMouseLeave();
        return;
      } else {
        return;
      }
      evt.preventDefault();
      appState.keyboardChartTime = nextT;
      const relX = g.padL + (nextT / g.maxT) * g.plotW;
      renderChartHoverAtTime(nextT, relX, g.padT + 20);
    }

    function handleChartMouseLeave() {
      const hoverGrp = document.getElementById("chart-hover-group");
      const tooltip = document.getElementById("chart-hover-tooltip");
      if (hoverGrp) hoverGrp.style.display = "none";
      if (tooltip) tooltip.style.display = "none";
    }

    function recomputeDashboard(refreshRockBottom = true) {
      const cfg = readCurrentConfig();
      const primaryMode = cfg.diveMode === "CCR" && appState.scheduleView === "bailout" ? "BAILOUT" : cfg.diveMode;
      const plan = executeSingleSchedule(cfg, primaryMode);
      appState.lastPlanResult = plan;

      const s = plan.summary;
      const dUnit = cfg.depthUnits === "feet" ? "ft" : "m";
      const vUnit = cfg.volumeUnits;

      document.getElementById("active-model-badge").textContent =
        `ZH-L16C (${cfg.comp1}) | GF ${cfg.gfLow}/${cfg.gfHigh} | ${primaryMode}`;

      // Update Top KPI Cards
      document.getElementById("kpi-tts-val").textContent = s.total_runtime_mmss;
      document.getElementById("kpi-deco-sub").textContent =
        `Total Deco: ${s.total_deco_mmss} | 1st Stop: ${s.first_stop_depth.toFixed(0)} ${dUnit}`;
      const decoBadge = document.getElementById("kpi-deco-badge");
      decoBadge.textContent = s.is_deco_dive ? "[DECO REQUIRED]" : "[NO-DECO (NDL)]";
      decoBadge.className = "status-badge " + (s.is_deco_dive ? "status-caution" : "status-nominal");

      document.getElementById("kpi-depth-val").textContent = `${s.max_depth.toFixed(1)} ${dUnit}`;
      document.getElementById("kpi-gf-badge").textContent = `[GF ${cfg.gfLow}/${cfg.gfHigh}]`;
      document.getElementById("kpi-tissue-sub").textContent =
        `Leading Comp: #${s.surfacing_leading_compartment} | Surf GF: ${s.surfacing_gf_pct.toFixed(1)}%`;

      document.getElementById("kpi-oxtox-val").textContent = `${s.final_cns_pct.toFixed(1)}% / ${s.final_otu.toFixed(0)}`;
      document.getElementById("kpi-po2-sub").textContent = `Peak PO2: ${s.max_po2_ata.toFixed(2)} ATA (NOAA Max 1.60)`;
      const oxBadge = document.getElementById("kpi-oxtox-badge");
      oxBadge.textContent = s.final_cns_pct > 100 ? "[CRITICAL >100%]" : (s.final_cns_pct > 80 ? "[CAUTION >80%]" : "[NOMINAL]");
      oxBadge.className = "status-badge " + (s.final_cns_pct > 100 ? "status-critical" : (s.final_cns_pct > 80 ? "status-caution" : "status-nominal"));

      document.getElementById("kpi-density-val").textContent = `${s.max_density_g_l.toFixed(2)} g/L`;
      document.getElementById("kpi-end-sub").textContent = `Max END: ${s.max_end.toFixed(1)} ${dUnit} (UHMS Limit 5.2 g/L)`;
      const densBadge = document.getElementById("kpi-density-badge");
      densBadge.textContent = s.max_density_g_l > 6.2 ? "[CRITICAL >6.2]" : (s.max_density_g_l > 5.2 ? "[WARNING >5.2]" : "[NOMINAL]");
      densBadge.className = "status-badge " + (s.max_density_g_l > 6.2 ? "status-critical" : (s.max_density_g_l > 5.2 ? "status-caution" : "status-nominal"));

      // Warnings
      const warnBox = document.getElementById("active-warnings-box");
      warnBox.innerHTML = plan.warnings.map(w => `<div class="alert-item">[ALERT] ${escapeHtml(w)}</div>`).join("");

      // Render SVG Chart
      renderProfileSvg(plan, cfg.depthUnits);

      // Render Ascent & Decompression Table
      const stepsTbody = document.getElementById("deco-steps-tbody");
      stepsTbody.innerHTML = plan.steps.map(st => `
        <tr class="${st.phase === 'DECO_STOP' ? 'row-deco' : ''}">
          <td><strong>${escapeHtml(st.phase)}</strong></td>
          <td>${st.depth.toFixed(0)} ${escapeHtml(dUnit)}</td>
          <td>${escapeHtml(st.duration_mmss)}</td>
          <td>${escapeHtml(st.runtime_mmss)}</td>
          <td>${escapeHtml(st.gas_name)}</td>
          <td>${st.po2_ata.toFixed(2)}</td>
          <td>${st.end.toFixed(0)} ${escapeHtml(dUnit)}</td>
          <td>${st.density_g_l.toFixed(2)} g/L</td>
          <td>${st.gf_target.toFixed(0)}% (#${escapeHtml(st.leading_compartment)})</td>
          <td>${st.cns_pct.toFixed(1)}%</td>
          <td>${st.otu.toFixed(1)}</td>
          <td>${st.gas_volume_used.toFixed(1)} ${escapeHtml(vUnit)}</td>
        </tr>
      `).join("");

      // Render Cylinder Logistics Table
      const cylTbody = document.getElementById("cylinder-logistics-tbody");
      cylTbody.innerHTML = plan.cylinder_logistics.map(c => `
        <tr>
          <td><strong>${escapeHtml(c.gas_name)}</strong></td>
          <td>${escapeHtml(String(c.role || "").toUpperCase())}</td>
          <td>${escapeHtml(c.cylinder_preset)}</td>
          <td>${c.start_pressure_psi} psi</td>
          <td>${c.end_pressure_psi} psi</td>
          <td>${c.turn_pressure_thirds_psi} psi</td>
          <td>${c.volume_consumed.toFixed(1)} / ${c.volume_available.toFixed(1)} ${escapeHtml(c.volume_units)}</td>
          <td>${c.percent_consumed.toFixed(1)}%</td>
          <td><span class="status-badge ${c.status === 'OK' ? 'status-nominal' : 'status-critical'}">[${escapeHtml(c.status)}]</span></td>
        </tr>
      `).join("");

      // Render 16-Compartment Matrix
      const compTbody = document.getElementById("compartments-tbody");
      compTbody.innerHTML = plan.final_compartments.map(c => {
        const isOver = c.surface_gf_pct > cfg.gfHigh;
        const isCaution = !isOver && c.surface_gf_pct > cfg.gfHigh * 0.85;
        const barColor = isOver ? "#E11D48" : (isCaution ? "#D97706" : "#0D9488");
        const stateTag = isOver ? "[OVER GF]" : (isCaution ? "[CAUTION]" : "[OK]");
        const stateClass = isOver ? "status-critical" : (isCaution ? "status-caution" : "status-nominal");
        const pctVal = Math.min(100, Math.max(0, c.pct_of_m0_raw));
        return `
          <tr>
            <td><strong>#${escapeHtml(c.compartment)}</strong></td>
            <td>${c.t_half_n2_min.toFixed(2)}</td>
            <td>${c.t_half_he_min.toFixed(2)}</td>
            <td>${c.p_n2_bar.toFixed(4)}</td>
            <td>${c.p_he_bar.toFixed(4)}</td>
            <td>${c.p_total_bar.toFixed(4)}</td>
            <td>${c.m0_raw_bar.toFixed(4)}</td>
            <td>${c.m0_gf_high_bar.toFixed(4)}</td>
            <td>${c.surface_gf_pct.toFixed(1)}%</td>
            <td>
              <div class="progress-bar-row">
                <div class="progress-bar-track" role="progressbar" aria-valuenow="${pctVal.toFixed(0)}" aria-valuemin="0" aria-valuemax="100" aria-label="Compartment ${escapeHtml(c.compartment)} loading ${pctVal.toFixed(1)} percent of M0">
                  <div class="progress-bar-fill" style="width:${pctVal.toFixed(1)}%;background:${barColor};"></div>
                </div>
                <span class="status-badge ${stateClass}">${stateTag}</span>
              </div>
            </td>
          </tr>
        `;
      }).join("");

      if (refreshRockBottom) runUtilityDensityAndRockBottom(cfg);
    }

    // -----------------------------------------------------------------------
    // Diver Utility Tools Live Calculators
    // -----------------------------------------------------------------------
    function readNumericInput(elementId, fallback) {
      const el = document.getElementById(elementId);
      if (!el) return fallback;
      const parsed = asStrictFiniteNumber(el.value);
      return Number.isFinite(parsed) ? parsed : fallback;
    }

    function runUtilityModAndMaxDepth(sharedCfg) {
      const cfg = sharedCfg || readCurrentConfig();
      const dUnit = cfg.depthUnits === "feet" ? "ft" : "m";
      const depth = Math.max(1, readNumericInput("u1-depth", 130));
      const o2Pct = readNumericInput("u1-fo2", 32);
      const hePct = readNumericInput("u1-fhe", 0);
      const u1CylEl = document.getElementById("u1-cylinder");
      const cylKey = (u1CylEl && u1CylEl.value) || "AL80";
      const maxPo2 = Math.max(0.2, readNumericInput("u1-max-po2", 1.40));
      const maxEnd = Math.max(10, readNumericInput("u1-max-end", 100));
      const resultsBox = document.getElementById("u1-results-box");

      if (!isValidGasPercent(o2Pct, hePct)) {
        resultsBox.innerHTML = `<div class="alert-item" role="alert">[INVALID GAS MIX] Oxygen % must be 1-100%, Helium % must be 0-99%, and O2% + He% cannot exceed 100%.</div>`;
        return;
      }

      const fO2 = o2Pct / 100.0;
      const fHe = hePct / 100.0;

      const props = calcGasProps(depth, fO2, fHe, cfg.o2Narcotic, cfg.elevationFt, cfg.depthUnits, "OC", 1.2, maxPo2, maxEnd, cfg.waterType);
      const spec = getCylinderSpec(cylKey, "AL80");
      const usableVol = (cfg.volumeUnits === "cuft" ? spec.rated_cuft : (spec.water_liters * spec.rated_bar / P0_BAR)) * (2.0 / 3.0);

      // Compute max depth where usable volume supports >= 10 min bottom time + ascent
      const pSurf = getSurfacePressureBar(cfg.elevationFt);
      const kBar = getHydroGradientBar(cfg.depthUnits, cfg.waterType);
      let tankMaxD = 0;
      const stepD = cfg.depthUnits === "feet" ? 10 : 3;
      const maxSearchD = cfg.depthUnits === "feet" ? 350 : 105;
      const gas10MinAt = d => {
        const pAmb = pSurf + d * kBar;
        return cfg.bottomRmv * (pAmb / P0_BAR) * 10.0 + cfg.decoRmv * ((pAmb + pSurf) * 0.5 / P0_BAR) * (d / cfg.ascentRate);
      };
      const loopLimit = Math.min(maxSearchD, props.modWork + stepD);
      if (loopLimit < stepD * 2) {
        if (props.modWork > 0 && gas10MinAt(props.modWork) <= usableVol) tankMaxD = props.modWork;
      } else {
        for (let d = stepD * 2; d <= loopLimit; d += stepD) {
          if (gas10MinAt(d) <= usableVol) tankMaxD = d;
        }
      }

      const maxSafeD = Math.min(props.modWork, props.mnd, props.mdd52, tankMaxD);
      const densStatus = props.rhoDepth > 6.20
        ? "[CRITICAL > 6.2]"
        : (props.rhoDepth > 5.20 ? "[CAUTION > 5.2]" : "[NOMINAL]");

      resultsBox.innerHTML = `
        <div class="table-wrap">
          <table>
            <thead>
              <tr>
                <th scope="col">Gas Mix</th>
                <th scope="col">MOD (${maxPo2.toFixed(2)} ATA)</th>
                <th scope="col">Deco MOD (1.60)</th>
                <th scope="col">MinOD (0.16)</th>
                <th scope="col">EAD @ ${depth}${escapeHtml(dUnit)}</th>
                <th scope="col">END @ ${depth}${escapeHtml(dUnit)}</th>
                <th scope="col">MND Limit</th>
                <th scope="col">Density @ ${depth}${escapeHtml(dUnit)}</th>
                <th scope="col">MDD (5.2 / 6.2 g/L)</th>
                <th scope="col">Max Safe Depth (${escapeHtml(cylKey)})</th>
              </tr>
            </thead>
            <tbody>
              <tr>
                <td><strong>${escapeHtml(formatGasName(fO2, fHe))}</strong></td>
                <td>${props.modWork.toFixed(1)} ${escapeHtml(dUnit)}</td>
                <td>${props.modDeco.toFixed(1)} ${escapeHtml(dUnit)}</td>
                <td>${props.minOd.toFixed(1)} ${escapeHtml(dUnit)}</td>
                <td>${props.ead.toFixed(1)} ${escapeHtml(dUnit)}</td>
                <td>${props.end.toFixed(1)} ${escapeHtml(dUnit)}</td>
                <td>${props.mnd.toFixed(1)} ${escapeHtml(dUnit)}</td>
                <td><strong>${props.rhoDepth.toFixed(2)} g/L</strong> ${densStatus}</td>
                <td>${props.mdd52.toFixed(1)} / ${props.mdd62.toFixed(1)} ${escapeHtml(dUnit)}</td>
                <td><strong>${maxSafeD.toFixed(1)} ${escapeHtml(dUnit)}</strong></td>
              </tr>
            </tbody>
          </table>
        </div>
      `;
    }

    function setBestMixGasMode(allowHe) {
      appState.bestMixAllowHe = Boolean(allowHe);
      const btnTrimix = document.getElementById("u2-mode-trimix");
      const btnNitrox = document.getElementById("u2-mode-nitrox");
      const endLbl = document.getElementById("u2-end-label-text");
      if (btnTrimix) {
        btnTrimix.classList.toggle("active", appState.bestMixAllowHe);
        btnTrimix.setAttribute("aria-pressed", appState.bestMixAllowHe ? "true" : "false");
      }
      if (btnNitrox) {
        btnNitrox.classList.toggle("active", !appState.bestMixAllowHe);
        btnNitrox.setAttribute("aria-pressed", !appState.bestMixAllowHe ? "true" : "false");
      }
      if (endLbl) {
        endLbl.textContent = appState.bestMixAllowHe ? "Target Max END" : "Max END Alert Threshold";
      }
      runUtilityBestMix();
    }

    function runUtilityBestMix(sharedCfg) {
      const cfg = sharedCfg || readCurrentConfig();
      const dUnit = cfg.depthUnits === "feet" ? "ft" : "m";
      const allowHe = appState.bestMixAllowHe;
      const depth = Math.max(1, readNumericInput("u2-depth", 200));
      const maxPo2 = Math.max(0.2, readNumericInput("u2-po2", 1.40));
      const maxEnd = Math.max(10, readNumericInput("u2-end", 100));
      const { fO2: fO2Best, fHe: fHeBest, fN2: fN2Best, pSurf, kBar } = computeBestMix(depth, maxPo2, maxEnd, allowHe, cfg);
      const props = calcGasProps(depth, fO2Best, fHeBest, cfg.o2Narcotic, cfg.elevationFt, cfg.depthUnits, "OC", 1.2, maxPo2, maxEnd, cfg.waterType);

      const alerts = [];
      if (!allowHe) {
        if (fO2Best < AIR_F_O2) {
          const maxAirDepth = Math.max(0.0, (maxPo2 * P0_BAR / AIR_F_O2 - pSurf) / kBar);
          alerts.push(
            `[TRIMIX / SHALLOWER DEPTH REQUIRED] ${depth.toFixed(0)} ${dUnit} at ${maxPo2.toFixed(2)} ATA requires ${Math.round(fO2Best * 100)}% O2 (< 21% Air). Switch to Trimix (Allow He) or stay <= ${maxAirDepth.toFixed(1)} ${dUnit} on Air (21%).`
          );
        }
        if (props.end > maxEnd + 0.5) {
          alerts.push(
            `[NARCOSIS WARNING] END (${props.end.toFixed(1)} ${dUnit}) exceeds your ${maxEnd.toFixed(1)} ${dUnit} alert threshold without helium.`
          );
        }
        if (props.rhoDepth > 6.20) {
          alerts.push(
            `[CRITICAL GAS DENSITY] Breathing gas density (${props.rhoDepth.toFixed(2)} g/L) exceeds the 6.20 g/L critical threshold without helium.`
          );
        } else if (props.rhoDepth > 5.20) {
          alerts.push(
            `[GAS DENSITY CAUTION] Breathing gas density (${props.rhoDepth.toFixed(2)} g/L) exceeds the 5.20 g/L recommended threshold without helium.`
          );
        }
      }
      const alertsHtml = alerts.length
        ? `<div class="alert-list" style="margin-top:10px;margin-bottom:0;">${alerts.map(a => `<div class="alert-item" role="alert">${escapeHtml(a)}</div>`).join("")}</div>`
        : "";

      document.getElementById("u2-results-box").innerHTML = `
        <div class="table-wrap">
          <table>
            <thead>
              <tr>
                <th scope="col">${allowHe ? "Recommended Ideal Mix" : "Best Nitrox / Air (No He)"}</th>
                <th scope="col">O2 %</th>
                <th scope="col">He %</th>
                <th scope="col">N2 %</th>
                <th scope="col">MOD (${maxPo2.toFixed(2)} ATA)</th>
                <th scope="col">PO2 @ ${depth}${escapeHtml(dUnit)}</th>
                <th scope="col">END @ ${depth}${escapeHtml(dUnit)}</th>
                <th scope="col">Density @ ${depth}${escapeHtml(dUnit)}</th>
                <th scope="col">Surface Breathable</th>
              </tr>
            </thead>
            <tbody>
              <tr>
                <td><strong>${escapeHtml(formatGasName(fO2Best, fHeBest))}</strong></td>
                <td>${Math.round(fO2Best * 100)}%</td>
                <td>${Math.round(fHeBest * 100)}%</td>
                <td>${Math.round(fN2Best * 100)}%</td>
                <td>${props.modWork.toFixed(1)} ${escapeHtml(dUnit)}</td>
                <td>${props.po2Ata.toFixed(2)} ATA</td>
                <td>${props.end.toFixed(1)} ${escapeHtml(dUnit)}</td>
                <td>${props.rhoDepth.toFixed(2)} g/L</td>
                <td>${fO2Best >= 0.18 ? "[YES]" : "[NO - Travel Mix Req]"}</td>
              </tr>
            </tbody>
          </table>
        </div>
        ${alertsHtml}
      `;
    }

    function runUtilityBlender(sharedCfg) {
      const cfg = sharedCfg || readCurrentConfig();
      const isMetric = cfg.depthUnits === "meters";
      const pUnit = isMetric ? "bar" : "psi";
      const cylKey = document.getElementById("u3-cylinder").value;
      const pStart = readNumericInput("u3-start-psi", 0);
      const pTarget = readNumericInput("u3-target-psi", isMetric ? 200 : 2640);
      const o2StartPct = readNumericInput("u3-start-fo2", 21);
      const heStartPct = readNumericInput("u3-start-fhe", 0);
      const o2TargetPct = readNumericInput("u3-target-fo2", 21);
      const heTargetPct = readNumericInput("u3-target-fhe", 0);
      const resultsBox = document.getElementById("u3-results-box");

      if (pStart < 0 || pTarget <= 0) {
        resultsBox.innerHTML = `<div class="alert-item" role="alert">[INVALID PRESSURE] Residual pressure must be &gt;= 0 ${pUnit} and target fill pressure must be &gt; 0 ${pUnit}.</div>`;
        return;
      }

      if (!isValidGasPercent(o2StartPct, heStartPct) || !isValidGasPercent(o2TargetPct, heTargetPct)) {
        resultsBox.innerHTML = `<div class="alert-item" role="alert">[INVALID GAS MIX] Oxygen % must be 1-100%, Helium % must be 0-99%, and O2% + He% cannot exceed 100% for residual or target mixes.</div>`;
        return;
      }

      const fO2Start = o2StartPct / 100.0;
      const fHeStart = heStartPct / 100.0;
      const fN2Start = Math.max(0, 1.0 - fO2Start - fHeStart);

      const fO2Target = o2TargetPct / 100.0;
      const fHeTarget = heTargetPct / 100.0;
      const fN2Target = Math.max(0, 1.0 - fO2Target - fHeTarget);

      const pMaxHe = fHeStart > 1e-6 ? pTarget * (fHeTarget / fHeStart) : Infinity;
      const pMaxN2 = fN2Start > 1e-6 ? pTarget * (fN2Target / fN2Start) : Infinity;
      const denomO2 = fO2Start - fN2Start * (AIR_F_O2 / AIR_F_N2);
      const numerO2 = fO2Target - fN2Target * (AIR_F_O2 / AIR_F_N2);
      const pMaxO2 = denomO2 > 1e-6 ? Math.max(0, pTarget * (numerO2 / denomO2)) : Infinity;

      const pInit = Math.max(0, Math.min(pStart, pTarget, pMaxHe, pMaxN2, pMaxO2));
      const bleedVal = Math.max(0, pStart - pInit);
      const rawAddHe = pTarget * fHeTarget - pInit * fHeStart;
      const rawAddAir = (pTarget * fN2Target - pInit * fN2Start) / AIR_F_N2;
      const rawAddO2 = pTarget - (pInit + rawAddHe) - rawAddAir;

      if (rawAddHe < -0.5 || rawAddO2 < -0.5 || rawAddAir < -0.5) {
        resultsBox.innerHTML = `<div class="alert-item" role="alert">[BLEND IMPOSSIBLE] Target mix ${escapeHtml(formatGasName(fO2Target, fHeTarget))} cannot be blended using Air (21% O2) top-up (computed O2 delta = ${rawAddO2.toFixed(1)} ${pUnit}; requires pure N2/Argon or lower-O2 top-up bank).</div>`;
        return;
      }

      const addHe = Math.max(0, rawAddHe);
      const addO2 = Math.max(0, rawAddO2);
      const addAir = Math.max(0, pTarget - pInit - addHe - addO2);

      const spec = getCylinderSpec(cylKey, "2xLP85");
      const capText = isMetric
        ? `<strong>${(spec.water_liters * (pTarget / P0_BAR)).toFixed(0)} L</strong> (${spec.water_liters}L)`
        : `<strong>${(spec.rated_cuft * (pTarget / spec.rated_psi)).toFixed(1)} cuft</strong> (${spec.water_liters}L)`;
      const residualLabel = pStart > 0
        ? `${formatGasName(fO2Start, fHeStart)} @ ${pStart.toFixed(0)} ${pUnit}`
        : `Empty (0 ${pUnit})`;

      resultsBox.innerHTML = `
        <div class="table-wrap">
          <table>
            <thead>
              <tr>
                <th scope="col">Residual Mix</th>
                <th scope="col">Target Mix</th>
                <th scope="col">Bleed Down</th>
                <th scope="col">Step 1: Start ${pUnit.toUpperCase()}</th>
                <th scope="col">Step 2: Add Helium</th>
                <th scope="col">Step 3: Add Oxygen</th>
                <th scope="col">Step 4: Top-Up Air</th>
                <th scope="col">Deliverable Capacity (${escapeHtml(cylKey)})</th>
              </tr>
            </thead>
            <tbody>
              <tr>
                <td>${escapeHtml(residualLabel)}</td>
                <td><strong>${escapeHtml(formatGasName(fO2Target, fHeTarget))}</strong></td>
                <td>${bleedVal.toFixed(0)} ${pUnit}</td>
                <td>${pInit.toFixed(0)} ${pUnit}</td>
                <td>+${addHe.toFixed(0)} ${pUnit} (to ${(pInit + addHe).toFixed(0)} ${pUnit})</td>
                <td>+${addO2.toFixed(0)} ${pUnit} (to ${(pInit + addHe + addO2).toFixed(0)} ${pUnit})</td>
                <td>+${addAir.toFixed(0)} ${pUnit} (to ${pTarget.toFixed(0)} ${pUnit})</td>
                <td>${capText}</td>
              </tr>
            </tbody>
          </table>
        </div>
      `;
    }

    function onRockBottomCylinderChange() {
      const cylEl = document.getElementById("u4-cylinder");
      const fillEl = document.getElementById("u4-fill-pressure");
      if (cylEl && fillEl) {
        const allCyls = getAllCylinders();
        const spec = allCyls[cylEl.value];
        if (spec) {
          fillEl.value = appState.depthUnits === "meters" ? Math.round(spec.rated_bar) : Math.round(spec.rated_psi);
        }
      }
      runUtilityDensityAndRockBottom();
    }

    function syncRockBottomFromPlan() {
      const cfg = readCurrentConfig();
      const isMetric = cfg.depthUnits === "meters";
      const bGas = cfg.gases[0] || { cylinder_preset: "2xLP85", start_pressure_psi: 2640 };
      const allCyls = getAllCylinders();
      const spec = getCylinderSpec(bGas.cylinder_preset, "2xLP85");
      const firstDeco = cfg.gases
        .filter(g => g.enabled && (g.role === "deco" || g.role === "bailout") && g.switch_depth !== null && g.switch_depth !== undefined && g.switch_depth < cfg.depth)
        .sort((a, b) => Number(b.switch_depth) - Number(a.switch_depth))[0];

      const depthEl = document.getElementById("u4-depth");
      const cylEl = document.getElementById("u4-cylinder");
      const fillEl = document.getElementById("u4-fill-pressure");
      const swEl = document.getElementById("u4-switch-depth");
      const ascEl = document.getElementById("u4-ascent-rate");

      if (depthEl) depthEl.value = Math.round(cfg.depth);
      const hasMatchingOption = Boolean(cylEl && cylEl.options && Array.from(cylEl.options).some(o => o.value === bGas.cylinder_preset));
      if (cylEl && (hasOwn(allCyls, bGas.cylinder_preset) || hasMatchingOption)) {
        cylEl.value = bGas.cylinder_preset;
      }
      if (fillEl) {
        const startPsi = Number(bGas.start_pressure_psi) || spec.rated_psi;
        fillEl.value = isMetric ? Math.round(startPsi * (P0_BAR / P0_PSI)) : Math.round(startPsi);
      }
      if (swEl) swEl.value = firstDeco ? Math.round(Number(firstDeco.switch_depth)) : 0;
      if (ascEl) ascEl.value = Math.round(cfg.ascentRate);
      runUtilityDensityAndRockBottom();
    }

    function runUtilityDensityAndRockBottom(sharedCfg) {
      const cfg = sharedCfg || readCurrentConfig();
      const isMetric = cfg.depthUnits === "meters";
      const dUnit = isMetric ? "m" : "ft";
      const vUnit = cfg.volumeUnits;
      const pUnit = isMetric ? "bar" : "psi";
      const roundStep = isMetric ? 5.0 : 50.0;

      const depth = Math.max(1, readNumericInput("u4-depth", cfg.depth));
      const cylEl = document.getElementById("u4-cylinder");
      const bGas = cfg.gases[0] || { cylinder_preset: "2xLP85", start_pressure_psi: 2640 };
      const cylKey = (cylEl && cylEl.value) || bGas.cylinder_preset;
      const spec = getCylinderSpec(cylKey, "2xLP85");
      const defaultFill = isMetric ? spec.rated_bar : spec.rated_psi;

      const fillPressure = Math.max(10, readNumericInput("u4-fill-pressure", defaultFill));
      const swDepth = Math.max(0, readNumericInput("u4-switch-depth", 70));
      const stressedRmv = Math.max(0.1, readNumericInput("u4-stressed-rmv", unitDefaults(cfg.depthUnits).stressed_rmv));
      const numDivers = Math.max(1, Math.round(readNumericInput("u4-divers", 2)));
      const problemMin = Math.max(0, readNumericInput("u4-problem-min", 1.0));
      const ascentRate = Math.max(1, readNumericInput("u4-ascent-rate", cfg.ascentRate));

      const pSurf = getSurfacePressureBar(cfg.elevationFt);
      const kBar = getHydroGradientBar(cfg.depthUnits, cfg.waterType);
      const pBottom = pSurf + depth * kBar;
      const targetSw = Math.min(depth, Math.max(0, swDepth));
      const pSwitch = pSurf + targetSw * kBar;

      const teamRmv = stressedRmv * numDivers;
      const volProb = teamRmv * (pBottom / P0_BAR) * problemMin;
      const ascTime = Math.abs(depth - targetSw) / ascentRate;
      const volAsc = teamRmv * ((0.5 * (pBottom + pSwitch)) / P0_BAR) * ascTime;
      const rockBottomVol = volProb + volAsc;

      const pressurePerVol = isMetric
        ? (P0_BAR / Math.max(1e-6, spec.water_liters))
        : (spec.rated_psi / Math.max(1e-6, spec.rated_cuft));
      const rockBottomP = Math.ceil((rockBottomVol * pressurePerVol) / roundStep) * roundStep;
      const thirdsTurnP = Math.ceil((fillPressure * (2.0 / 3.0)) / roundStep) * roundStep;
      const rbTurnP = Math.min(
        fillPressure,
        Math.ceil(((fillPressure + rockBottomP) * 0.5) / roundStep) * roundStep
      );

      let effectiveTurnP = thirdsTurnP;
      let govTag = "[RULE OF THIRDS]";
      const alerts = [];
      if (rockBottomP >= fillPressure) {
        effectiveTurnP = fillPressure;
        govTag = "[INSUFFICIENT TANK]";
        alerts.push(
          `[INSUFFICIENT CYLINDER CAPACITY] Rock bottom reserve (${rockBottomP.toFixed(0)} ${pUnit}) meets or exceeds starting fill (${fillPressure.toFixed(0)} ${pUnit}). Use a larger cylinder, shallower depth, or higher 1st deco switch depth.`
        );
      } else if (rbTurnP > thirdsTurnP) {
        effectiveTurnP = rbTurnP;
        govTag = "[ROCK BOTTOM GOVERNS]";
        alerts.push(
          `[ROCK BOTTOM EXCEEDS THIRDS] Minimum reserve (${rockBottomP.toFixed(0)} ${pUnit}) exceeds one-third of starting fill (${(fillPressure / 3.0).toFixed(0)} ${pUnit}). Effective Turn Pressure raised from ${thirdsTurnP.toFixed(0)} ${pUnit} (Rule of Thirds) to ${effectiveTurnP.toFixed(0)} ${pUnit}.`
        );
      }

      const usableBeforeTurnP = Math.max(0, fillPressure - effectiveTurnP);
      const usableBeforeTurnVol = usableBeforeTurnP / Math.max(1e-6, pressurePerVol);
      const alertsHtml = alerts.length
        ? `<div class="alert-list" style="margin-top:10px;margin-bottom:0;">${alerts.map(a => `<div class="alert-item" role="alert">${escapeHtml(a)}</div>`).join("")}</div>`
        : "";

      document.getElementById("u4-results-box").innerHTML = `
        <div class="table-wrap">
          <table>
            <thead>
              <tr>
                <th scope="col">Rock Bottom Volume (${numDivers} ${numDivers === 1 ? "Diver" : "Divers"})</th>
                <th scope="col">Minimum Reserve (${escapeHtml(cylKey)})</th>
                <th scope="col">Rule of Thirds Turn</th>
                <th scope="col">Effective Turn Pressure</th>
                <th scope="col">Usable Gas Before Turn</th>
              </tr>
            </thead>
            <tbody>
              <tr>
                <td><strong>${rockBottomVol.toFixed(1)} ${escapeHtml(vUnit)}</strong> (${problemMin.toFixed(1)}m solve + ascent to ${targetSw}${escapeHtml(dUnit)})</td>
                <td><strong>${rockBottomP.toFixed(0)} ${escapeHtml(pUnit)}</strong> (of ${fillPressure.toFixed(0)} ${escapeHtml(pUnit)})</td>
                <td>${thirdsTurnP.toFixed(0)} ${escapeHtml(pUnit)}</td>
                <td><strong>${effectiveTurnP.toFixed(0)} ${escapeHtml(pUnit)}</strong> ${govTag}</td>
                <td>${usableBeforeTurnP.toFixed(0)} ${escapeHtml(pUnit)} (${usableBeforeTurnVol.toFixed(1)} ${escapeHtml(vUnit)})</td>
              </tr>
            </tbody>
          </table>
        </div>
        ${alertsHtml}
      `;
    }

    function syncSurfaceIntervalFromPlan() {
      const cnsEl = document.getElementById("u5-start-cns");
      const curCns = appState.lastPlanResult ? appState.lastPlanResult.summary.final_cns_pct : 45.0;
      if (cnsEl) cnsEl.value = curCns.toFixed(1);
      runUtilitySurfaceInterval();
    }

    function runUtilitySurfaceInterval() {
      const resultsBox = document.getElementById("u5-results-box");
      if (!resultsBox) return;
      const fallbackCns = appState.lastPlanResult ? appState.lastPlanResult.summary.final_cns_pct : 45.0;
      const startCns = Math.max(0, readNumericInput("u5-start-cns", fallbackCns));
      const siMin = Math.max(0, readNumericInput("u4-si-min", 90));
      const halfTimes = siMin / 90.0;
      const cnsAfterSi = startCns * Math.exp(-(LN2 / 90.0) * siMin);
      const recoveredCns = Math.max(0, startCns - cnsAfterSi);
      const margin80 = Math.max(0, 80.0 - cnsAfterSi);
      const margin100 = Math.max(0, 100.0 - cnsAfterSi);

      resultsBox.innerHTML = `
        <div class="table-wrap">
          <table>
            <thead>
              <tr>
                <th scope="col">CNS % Before SI</th>
                <th scope="col">Surface Interval</th>
                <th scope="col">90m Half-Times Elapsed</th>
                <th scope="col">CNS % After SI</th>
                <th scope="col">CNS % Recovered</th>
                <th scope="col">Dive 2 Margin (to 80% / 100%)</th>
              </tr>
            </thead>
            <tbody>
              <tr>
                <td>${startCns.toFixed(1)}%</td>
                <td>${siMin.toFixed(0)} min</td>
                <td>${halfTimes.toFixed(2)}x</td>
                <td><strong>${cnsAfterSi.toFixed(1)}%</strong></td>
                <td>-${recoveredCns.toFixed(1)}%</td>
                <td>${margin80.toFixed(1)}% / ${margin100.toFixed(1)}%</td>
              </tr>
            </tbody>
          </table>
        </div>
      `;
    }

    function runAllUtilities(sharedCfg) {
      const cfg = sharedCfg || readCurrentConfig();
      runUtilityModAndMaxDepth(cfg);
      runUtilityBestMix(cfg);
      runUtilityBlender(cfg);
      runUtilityDensityAndRockBottom(cfg);
      runUtilitySurfaceInterval();
    }

    function handleTablistKeydown(evt) {
      const tablist = evt.currentTarget;
      if (!tablist) return;
      const tabs = Array.from(tablist.querySelectorAll('[role="tab"]'));
      if (!tabs.length) return;
      const curIdx = tabs.indexOf(document.activeElement);
      if (curIdx < 0) return;
      let nextIdx = curIdx;
      if (evt.key === "ArrowRight") nextIdx = (curIdx + 1) % tabs.length;
      else if (evt.key === "ArrowLeft") nextIdx = (curIdx - 1 + tabs.length) % tabs.length;
      else if (evt.key === "Home") nextIdx = 0;
      else if (evt.key === "End") nextIdx = tabs.length - 1;
      else return;
      evt.preventDefault();
      tabs[nextIdx].focus();
      tabs[nextIdx].click();
    }

    function switchMainWorkspaceTab(viewId) {
      ["main-view-planner", "main-view-tools"].forEach(id => {
        const el = document.getElementById(id);
        if (el) el.classList.toggle("active", id === viewId);
      });
      const btnPlanner = document.getElementById("main-tab-btn-planner");
      const btnTools = document.getElementById("main-tab-btn-tools");
      if (btnPlanner) {
        const isPlanner = (viewId === "main-view-planner");
        btnPlanner.classList.toggle("active", isPlanner);
        btnPlanner.setAttribute("aria-selected", isPlanner ? "true" : "false");
        btnPlanner.setAttribute("tabindex", isPlanner ? "0" : "-1");
      }
      if (btnTools) {
        const isTools = (viewId === "main-view-tools");
        btnTools.classList.toggle("active", isTools);
        btnTools.setAttribute("aria-selected", isTools ? "true" : "false");
        btnTools.setAttribute("tabindex", isTools ? "0" : "-1");
      }
      if (viewId === "main-view-planner" && appState.lastPlanResult) {
        renderProfileSvg(appState.lastPlanResult, appState.depthUnits);
      } else if (viewId === "main-view-tools") {
        runAllUtilities();
      }
    }

    function createNewBlankProfile() {
      switchMainWorkspaceTab("main-view-planner");
      appState.waterType = "salt";
      const isMeters = (appState.depthUnits === "meters");
      const nameInput = document.getElementById("input-profile-name");
      if (nameInput) {
        nameInput.value = isMeters ? "New Custom Dive Plan (30 m / 25 min)" : "New Custom Dive Plan (100 ft / 25 min)";
        nameInput.focus();
      }
      document.getElementById("input-depth").value = isMeters ? 30 : 100;
      document.getElementById("input-time").value = 25;
      document.getElementById("input-gf-low").value = 30;
      document.getElementById("input-gf-high").value = 85;
      appState.gases = [
        {
          name: "EAN32", f_o2: 0.32, f_he: 0.0, role: "bottom", max_po2: 1.40,
          switch_depth: isMeters ? 30 : 100, cylinder_preset: "AL80", start_pressure_psi: 3000, enabled: true
        },
        {
          name: "EAN50", f_o2: 0.50, f_he: 0.0, role: "deco", max_po2: 1.60,
          switch_depth: isMeters ? 21 : 70, cylinder_preset: "AL40", start_pressure_psi: 3000, enabled: true
        }
      ];
      renderGasInventoryTable();
      recomputeDashboard();
      flashProfileStatus("[NEW PROFILE INITIALIZED]");
    }

    function switchScheduleTab(tabId, btnEl) {
      ["tab-deco-steps", "tab-cylinders", "tab-compartments"].forEach(id => {
        document.getElementById(id).classList.toggle("active", id === tabId);
      });
      btnEl.parentElement.querySelectorAll(".tab-btn").forEach(b => {
        const isActive = (b === btnEl);
        b.classList.toggle("active", isActive);
        b.setAttribute("aria-selected", isActive ? "true" : "false");
        b.setAttribute("tabindex", isActive ? "0" : "-1");
      });
    }

    function switchUtilityTab(tabId, btnEl) {
      ["util-tab-mod", "util-tab-bestmix", "util-tab-blender", "util-tab-density", "util-tab-surface-interval"].forEach(id => {
        const el = document.getElementById(id);
        if (el) el.classList.toggle("active", id === tabId);
      });
      btnEl.parentElement.querySelectorAll(".tab-btn").forEach(b => {
        const isActive = (b === btnEl);
        b.classList.toggle("active", isActive);
        b.setAttribute("aria-selected", isActive ? "true" : "false");
        b.setAttribute("tabindex", isActive ? "0" : "-1");
      });
    }

    const CUSTOM_PROFILES_STORAGE_KEY = "zhl16c-custom-profiles";
    const CUSTOM_CYLINDERS_STORAGE_KEY = "zhl16c-custom-cylinders";
    const MAX_IMPORT_BYTES = 1048576;
    const CYLINDER_ID_REGEX = new RegExp(PLANNER_CONSTANTS.CYLINDER_ID_PATTERN);
    const UNSAFE_OBJECT_KEYS = new Set(PLANNER_CONSTANTS.UNSAFE_OBJECT_KEYS);
    let _browserCylCache = { raw: undefined, value: null };
    let _allCylCache = { raw: undefined, std: null, cli: null, value: null };
    let _customProfilesCache = { raw: undefined, cylRaw: undefined, value: null };
    let cylinderModalUnitMode = "imperial";
    let lastCylinderModalTrigger = null;

    function isValidCylinderId(rawId) {
      if (typeof rawId !== "string") return false;
      const clean = rawId.trim();
      return Boolean(clean) && !UNSAFE_OBJECT_KEYS.has(clean) && CYLINDER_ID_REGEX.test(clean);
    }

    function deriveCylinderSpec(rawName, opts) {
      const cleanName = String(rawName || "").trim().slice(0, 64);
      if (!cleanName) return { error: "Display name cannot be empty." };

      const isProvided = v => v !== null && v !== undefined && !(typeof v === "string" && v.trim() === "");
      const hasCuft = isProvided(opts.rated_cuft);
      const hasPsi = isProvided(opts.rated_psi);
      const hasLiters = isProvided(opts.water_liters);
      const hasBar = isProvided(opts.rated_bar);

      if (!(hasPsi || hasBar) || !(hasCuft || hasLiters)) {
        return { error: "Provide Imperial (cuft + psi) or Metric (water liters + bar) cylinder specs." };
      }

      let rPsi = hasPsi ? asStrictFiniteNumber(opts.rated_psi) : null;
      let rBar = hasBar ? asStrictFiniteNumber(opts.rated_bar) : null;
      let rCuft = hasCuft ? asStrictFiniteNumber(opts.rated_cuft) : null;
      let wLiters = hasLiters ? asStrictFiniteNumber(opts.water_liters) : null;

      if ((rPsi !== null && !Number.isFinite(rPsi)) || (rBar !== null && !Number.isFinite(rBar)) ||
          (rCuft !== null && !Number.isFinite(rCuft)) || (wLiters !== null && !Number.isFinite(wLiters))) {
        return { error: "All numeric cylinder specifications must be finite numbers." };
      }

      if (rPsi !== null && rBar === null) {
        rBar = Math.round((rPsi * (P0_BAR / P0_PSI)) * 10) / 10;
      } else if (rBar !== null && rPsi === null) {
        rPsi = Math.round((rBar * (P0_PSI / P0_BAR)) * 10) / 10;
      }

      if (rPsi < 100 || rPsi > 6000) return { error: "Working pressure must be between 100 and 6000 psi." };
      if (rBar < 10 || rBar > 420) return { error: "Working pressure must be between 10 and 420 bar." };

      if (rCuft !== null && wLiters === null) {
        if (rCuft <= 0 || rCuft > 1000) return { error: "Rated capacity must be in (0, 1000] cuft." };
        wLiters = Math.round(((rCuft * CUFT_TO_LITERS) / (rBar / P0_BAR)) * 100) / 100;
      } else if (wLiters !== null && rCuft === null) {
        if (wLiters <= 0 || wLiters > 200) return { error: "Water volume must be in (0, 200] L." };
        rCuft = Math.round(((wLiters * (rBar / P0_BAR)) / CUFT_TO_LITERS) * 10) / 10;
      }

      if (rCuft <= 0 || rCuft > 1000) return { error: "Rated capacity must be in (0, 1000] cuft." };
      if (wLiters <= 0 || wLiters > 200) return { error: "Water volume must be in (0, 200] L." };

      return {
        spec: {
          name: cleanName,
          rated_cuft: Math.round(rCuft * 10) / 10,
          rated_psi: Math.round(rPsi * 10) / 10,
          water_liters: Math.round(wLiters * 100) / 100,
          rated_bar: Math.round(rBar * 10) / 10
        }
      };
    }

    function sanitizeImportedCylinder(cid, rawSpec) {
      if (!isValidCylinderId(cid) || !rawSpec || typeof rawSpec !== "object") return null;
      const cleanId = cid.trim();
      if (hasOwn(BENCHMARK_DATA.standard_cylinders, cleanId)) return null;
      const derived = deriveCylinderSpec(rawSpec.name || cleanId, rawSpec);
      return derived && derived.spec ? { id: cleanId, spec: derived.spec } : null;
    }

    function mergeSanitizedCylinders(targetMap, rawMap) {
      let added = 0;
      Object.keys(rawMap).slice(0, 50).forEach(cid => {
        const clean = sanitizeImportedCylinder(cid, rawMap[cid]);
        if (clean) {
          targetMap[clean.id] = clean.spec;
          added += 1;
        }
      });
      return added;
    }

    function _readBrowserCustomCylindersCached(raw) {
      if (raw === _browserCylCache.raw) return _browserCylCache.value;
      let cleanMap = {};
      if (raw) {
        try {
          const parsed = stripUnsafeKeys(JSON.parse(raw));
          if (parsed && typeof parsed === "object" && !Array.isArray(parsed)) {
            mergeSanitizedCylinders(cleanMap, parsed);
          }
        } catch (e) {
          cleanMap = {};
        }
      }
      _browserCylCache = { raw, value: cleanMap };
      return cleanMap;
    }

    function getBrowserCustomCylinders() {
      const raw = safeStorageGet(CUSTOM_CYLINDERS_STORAGE_KEY, null);
      return { ..._readBrowserCustomCylindersCached(raw) };
    }

    function saveBrowserCustomCylinders(cylMap) {
      return safeStorageSet(CUSTOM_CYLINDERS_STORAGE_KEY, JSON.stringify(cylMap));
    }

    function getAllCylinders() {
      const raw = safeStorageGet(CUSTOM_CYLINDERS_STORAGE_KEY, null);
      const builtins = BENCHMARK_DATA.standard_cylinders || {};
      const cliCustom = BENCHMARK_DATA.custom_cylinders || {};
      if (raw === _allCylCache.raw && builtins === _allCylCache.std && cliCustom === _allCylCache.cli) {
        return _allCylCache.value;
      }
      const merged = {};
      Object.keys(builtins).forEach(k => {
        merged[k] = { ...builtins[k], _source: "builtin" };
      });
      Object.keys(cliCustom).forEach(k => {
        if (!hasOwn(merged, k)) {
          merged[k] = { ...cliCustom[k], _source: "cli" };
        }
      });
      const browserCustom = _readBrowserCustomCylindersCached(raw);
      Object.keys(browserCustom).forEach(k => {
        if (!hasOwn(builtins, k)) {
          merged[k] = { ...browserCustom[k], _source: "browser" };
        }
      });
      _allCylCache = { raw, std: builtins, cli: cliCustom, value: merged };
      return merged;
    }

    function partitionCylinderKeys(all) {
      const customKeys = [];
      const builtinKeys = [];
      Object.keys(all).forEach(k => {
        (all[k]._source === "builtin" ? builtinKeys : customKeys).push(k);
      });
      return { customKeys, builtinKeys };
    }

    function getCylinderSpec(cylKey, fallbackKey = "AL80") {
      const all = getAllCylinders();
      if (cylKey && hasOwn(all, cylKey)) return all[cylKey];
      if (fallbackKey && hasOwn(all, fallbackKey)) return all[fallbackKey];
      return all["AL80"];
    }

    function formatCylinderOptionLabel(id, spec) {
      return `${id} - ${spec.name} (${spec.rated_cuft} cuft @ ${Math.round(spec.rated_psi)} psi | ${spec.water_liters}L @ ${Math.round(spec.rated_bar)} bar)`;
    }

    function buildGasTableCylinderOptionsHtml(selectedKey, allCyls, keyGroups) {
      const all = allCyls || getAllCylinders();
      const { customKeys, builtinKeys } = keyGroups || partitionCylinderKeys(all);
      const optHtml = k => `<option value="${escapeHtml(k)}" ${selectedKey === k ? "selected" : ""}>${escapeHtml(k)}</option>`;
      if (customKeys.length > 0) {
        return `<optgroup label="Custom">${customKeys.map(optHtml).join("")}</optgroup><optgroup label="Standard">${builtinKeys.map(optHtml).join("")}</optgroup>`;
      }
      return builtinKeys.map(optHtml).join("");
    }

    function populateCylinderSelect(selectId, allCyls, keyGroups) {
      const sel = document.getElementById(selectId);
      if (!sel) return;
      const all = allCyls || getAllCylinders();
      const { customKeys, builtinKeys } = keyGroups || partitionCylinderKeys(all);
      const attrDef = sel.getAttribute ? sel.getAttribute("data-default-cylinder") : null;
      const fallback = attrDef || "AL80";
      const prevVal = sel.value;
      let chosen;
      if (prevVal && hasOwn(all, prevVal)) {
        chosen = prevVal;
      } else if (hasOwn(all, fallback)) {
        chosen = fallback;
      } else {
        chosen = builtinKeys[0] || "AL80";
      }

      const optHtml = k => `<option value="${escapeHtml(k)}" ${chosen === k ? "selected" : ""}>${escapeHtml(formatCylinderOptionLabel(k, all[k]))}</option>`;
      if (customKeys.length > 0) {
        sel.innerHTML = `<optgroup label="Custom Cylinders">${customKeys.map(optHtml).join("")}</optgroup><optgroup label="Standard Cylinders">${builtinKeys.map(optHtml).join("")}</optgroup>`;
      } else {
        sel.innerHTML = `<optgroup label="Standard Cylinders">${builtinKeys.map(optHtml).join("")}</optgroup>`;
      }
      sel.value = chosen;
    }

    function populateAllCylinderDropdowns(includeGasTable = true) {
      const all = getAllCylinders();
      const keyGroups = partitionCylinderKeys(all);
      populateCylinderSelect("u1-cylinder", all, keyGroups);
      populateCylinderSelect("u3-cylinder", all, keyGroups);
      populateCylinderSelect("u4-cylinder", all, keyGroups);
      if (includeGasTable) renderGasInventoryTable(all);
    }

    function showCylinderModalAlert(msg, isError = true) {
      const box = document.getElementById("cyl-modal-alert");
      if (!box) return;
      if (!msg) {
        box.style.display = "none";
        box.innerHTML = "";
        return;
      }
      box.style.display = "block";
      box.innerHTML = isError
        ? `<div class="alert-item">${escapeHtml(msg)}</div>`
        : `<div class="modal-preview-box" style="color:var(--status-positive-text);border-color:var(--status-positive);">${escapeHtml(msg)}</div>`;
    }

    function setCylinderModalUnitMode(mode) {
      cylinderModalUnitMode = (mode === "metric") ? "metric" : "imperial";
      const btnImp = document.getElementById("cyl-unit-imperial");
      const btnMet = document.getElementById("cyl-unit-metric");
      const grpImp = document.getElementById("cyl-inputs-imperial");
      const grpMet = document.getElementById("cyl-inputs-metric");
      if (btnImp) {
        btnImp.classList.toggle("active", cylinderModalUnitMode === "imperial");
        btnImp.setAttribute("aria-pressed", cylinderModalUnitMode === "imperial" ? "true" : "false");
      }
      if (btnMet) {
        btnMet.classList.toggle("active", cylinderModalUnitMode === "metric");
        btnMet.setAttribute("aria-pressed", cylinderModalUnitMode === "metric" ? "true" : "false");
      }
      if (grpImp) grpImp.style.display = cylinderModalUnitMode === "imperial" ? "grid" : "none";
      if (grpMet) grpMet.style.display = cylinderModalUnitMode === "metric" ? "grid" : "none";
      updateCylinderConversionPreview();
    }

    function updateCylinderConversionPreview() {
      const box = document.getElementById("cyl-conversion-preview");
      if (!box) return;
      const idVal = (document.getElementById("cyl-input-id") && document.getElementById("cyl-input-id").value.trim()) || "Custom";
      const nameVal = (document.getElementById("cyl-input-name") && document.getElementById("cyl-input-name").value.trim()) || idVal;
      const opts = cylinderModalUnitMode === "imperial"
        ? {
            rated_cuft: readNumericInput("cyl-input-cuft", NaN),
            rated_psi: readNumericInput("cyl-input-psi", NaN)
          }
        : {
            water_liters: readNumericInput("cyl-input-liters", NaN),
            rated_bar: readNumericInput("cyl-input-bar", NaN)
          };
      const res = deriveCylinderSpec(nameVal, opts);
      if (res.error) {
        box.textContent = `[PREVIEW] ${res.error}`;
        return;
      }
      const s = res.spec;
      if (cylinderModalUnitMode === "imperial") {
        box.textContent = `Auto-derived Metric equivalent: ${s.water_liters} L water volume @ ${s.rated_bar} bar`;
      } else {
        box.textContent = `Auto-derived Imperial equivalent: ${s.rated_cuft} cuft @ ${s.rated_psi} psi`;
      }
    }

    function renderCustomCylindersTable() {
      const tbody = document.getElementById("custom-cylinders-tbody");
      if (!tbody) return;
      const all = getAllCylinders();
      const customKeys = Object.keys(all).filter(k => all[k]._source !== "builtin");
      if (!customKeys.length) {
        tbody.innerHTML = `<tr><td colspan="6" style="color:var(--text-secondary);">No custom cylinder types added yet. Add one above or via CLI.</td></tr>`;
        return;
      }
      tbody.innerHTML = customKeys.map(cid => {
        const s = all[cid];
        const srcTag = s._source === "browser" ? "[BROWSER]" : "[CLI]";
        const actionCell = s._source === "browser"
          ? `<button type="button" class="btn btn-sm" aria-label="Delete custom cylinder ${escapeHtml(cid)}" onclick="deleteBrowserCustomCylinder('${escapeHtml(cid)}')">Delete</button>`
          : `<span style="color:var(--text-secondary);font-size:0.75rem;">Manage via CLI</span>`;
        return `
          <tr>
            <td><strong>${escapeHtml(cid)}</strong></td>
            <td>${escapeHtml(s.name)}</td>
            <td>${s.rated_cuft} cuft @ ${Math.round(s.rated_psi)} psi</td>
            <td>${s.water_liters} L @ ${Math.round(s.rated_bar)} bar</td>
            <td><span class="status-badge status-nominal">${srcTag}</span></td>
            <td>${actionCell}</td>
          </tr>
        `;
      }).join("");
    }

    function openCylinderManagerModal(triggerBtn) {
      lastCylinderModalTrigger = triggerBtn || null;
      const modal = document.getElementById("cylinder-manager-modal");
      if (!modal) return;
      showCylinderModalAlert("");
      setCylinderModalUnitMode(appState.depthUnits === "meters" ? "metric" : "imperial");
      renderCustomCylindersTable();
      modal.removeAttribute("hidden");
      const idInput = document.getElementById("cyl-input-id");
      if (idInput && idInput.focus) idInput.focus();
    }

    function closeCylinderManagerModal() {
      const modal = document.getElementById("cylinder-manager-modal");
      if (modal) modal.setAttribute("hidden", "");
      if (lastCylinderModalTrigger && lastCylinderModalTrigger.focus) {
        lastCylinderModalTrigger.focus();
      }
      lastCylinderModalTrigger = null;
    }

    function saveCustomCylinderFromModal() {
      const idEl = document.getElementById("cyl-input-id");
      const nameEl = document.getElementById("cyl-input-name");
      const rawId = idEl ? idEl.value.trim() : "";
      if (!isValidCylinderId(rawId)) {
        showCylinderModalAlert("[INVALID ID] Cylinder ID must be 1-32 ASCII chars matching [A-Za-z0-9._-] starting with a letter or digit.", true);
        return false;
      }
      if (hasOwn(BENCHMARK_DATA.standard_cylinders, rawId)) {
        showCylinderModalAlert(`[BUILT-IN PROTECTED] '${rawId}' is a standard built-in cylinder and cannot be overwritten. Choose a custom ID.`, true);
        return false;
      }
      const rawName = (nameEl && nameEl.value.trim()) ? nameEl.value.trim() : rawId;
      const opts = cylinderModalUnitMode === "imperial"
        ? {
            rated_cuft: readNumericInput("cyl-input-cuft", NaN),
            rated_psi: readNumericInput("cyl-input-psi", NaN)
          }
        : {
            water_liters: readNumericInput("cyl-input-liters", NaN),
            rated_bar: readNumericInput("cyl-input-bar", NaN)
          };
      const derived = deriveCylinderSpec(rawName, opts);
      if (derived.error) {
        showCylinderModalAlert(`[INVALID SPEC] ${derived.error}`, true);
        return false;
      }
      const browserMap = getBrowserCustomCylinders();
      browserMap[rawId] = derived.spec;
      const persisted = saveBrowserCustomCylinders(browserMap);
      if (!persisted) {
        showCylinderModalAlert("[STORAGE UNAVAILABLE] Browser localStorage is blocked or full; custom cylinder could not be saved.", true);
        flashProfileStatus("[STORAGE UNAVAILABLE]", true);
        return false;
      }
      refreshAfterCylinderMutation();
      showCylinderModalAlert(`[SAVED] '${rawId}' (${derived.spec.rated_cuft} cuft @ ${Math.round(derived.spec.rated_psi)} psi | ${derived.spec.water_liters} L @ ${Math.round(derived.spec.rated_bar)} bar) added to Dive Planner and Diver Tools.`, false);
      flashProfileStatus(`[SAVED CYLINDER: ${rawId}]`);
      if (idEl) idEl.value = "";
      if (nameEl) nameEl.value = "";
      return true;
    }

    function refreshAfterCylinderMutation() {
      populateAllCylinderDropdowns();
      recomputeDashboard(false);
      runAllUtilities();
      renderCustomCylindersTable();
    }

    function deleteBrowserCustomCylinder(cid) {
      const browserMap = getBrowserCustomCylinders();
      if (!hasOwn(browserMap, cid)) return false;
      delete browserMap[cid];
      const persisted = saveBrowserCustomCylinders(browserMap);
      if (!persisted) {
        showCylinderModalAlert("[STORAGE UNAVAILABLE] Browser localStorage is blocked; custom cylinder could not be deleted.", true);
        flashProfileStatus("[STORAGE UNAVAILABLE]", true);
        return false;
      }
      const allAfter = getAllCylinders();
      const al80Psi = (allAfter["AL80"] && Number.isFinite(allAfter["AL80"].rated_psi)) ? allAfter["AL80"].rated_psi : 3000;
      appState.gases.forEach(g => {
        if (!hasOwn(allAfter, g.cylinder_preset)) {
          g.cylinder_preset = "AL80";
          g.start_pressure_psi = al80Psi;
        }
      });
      refreshAfterCylinderMutation();
      showCylinderModalAlert(`[DELETED] Removed custom cylinder '${cid}'.`, false);
      flashProfileStatus(`[DELETED CYLINDER: ${cid}]`);
      return true;
    }

    function normalizeProfileEntry(item, fallbackId, scenarioType, rawCfg, allCyls) {
      const cfg = sanitizeImportedConfig(rawCfg, allCyls, true);
      if (!cfg) return null;
      const pid = String(item.profile_id || fallbackId).replace(/[^a-zA-Z0-9_-]+/g, "-").slice(0, 64) || fallbackId;
      const title = String(item.title || pid).trim().slice(0, 120) || pid;
      return { profile_id: pid, title, scenario_type: scenarioType, config: cfg };
    }

    function upsertProfile(list, entry) {
      const existingIdx = list.findIndex(p => p.profile_id === entry.profile_id);
      if (existingIdx >= 0) list[existingIdx] = entry;
      else list.unshift(entry);
    }

    function getCustomProfiles() {
      const raw = safeStorageGet(CUSTOM_PROFILES_STORAGE_KEY, null);
      const cylRaw = safeStorageGet(CUSTOM_CYLINDERS_STORAGE_KEY, null);
      if (raw === _customProfilesCache.raw && cylRaw === _customProfilesCache.cylRaw) {
        return _customProfilesCache.value.slice();
      }
      const sanitized = [];
      if (raw) {
        try {
          const parsed = stripUnsafeKeys(JSON.parse(raw));
          if (Array.isArray(parsed)) {
            const allCyls = getAllCylinders();
            parsed.slice(0, 50).forEach((item, idx) => {
              if (!item || typeof item !== "object") return;
              const entry = normalizeProfileEntry(
                item,
                "custom-profile-" + (idx + 1),
                String(item.scenario_type || "User Saved Dive Profile").slice(0, 80),
                item.config,
                allCyls
              );
              if (entry) sanitized.push(entry);
            });
          }
        } catch (e) {
          sanitized.length = 0;
        }
      }
      _customProfilesCache = { raw, cylRaw, value: sanitized };
      return sanitized.slice();
    }

    function saveCustomProfiles(list) {
      return safeStorageSet(CUSTOM_PROFILES_STORAGE_KEY, JSON.stringify(list));
    }

    function clearAllLocalData() {
      try {
        localStorage.removeItem(CUSTOM_PROFILES_STORAGE_KEY);
        localStorage.removeItem(CUSTOM_CYLINDERS_STORAGE_KEY);
        localStorage.removeItem("theme-preference");
      } catch (e) {
        // Storage unavailable
      }
      currentThemeMode = "light";
      applyEffectiveTheme("light");
      populateAllCylinderDropdowns();
      renderCustomCylindersTable();
      const firstId = BENCHMARK_DATA.profiles[0] && BENCHMARK_DATA.profiles[0].profile_id;
      populatePresetDropdown(firstId);
      if (firstId) loadBenchmarkPreset(firstId);
      flashProfileStatus("[LOCAL DATA CLEARED]");
    }

    function flashProfileStatus(msg, isWarning = false) {
      const badge = document.getElementById("profile-save-status");
      if (!badge) return;
      badge.textContent = msg;
      badge.className = "status-badge " + (isWarning ? "status-caution" : "status-nominal");
      badge.style.display = "inline-block";
      setTimeout(() => {
        badge.style.display = "none";
      }, 3000);
    }

    function populatePresetDropdown(selectedId, preloadedCustomList) {
      const sel = document.getElementById("preset-select");
      if (!sel) return;
      sel.innerHTML = "";

      const customList = preloadedCustomList || getCustomProfiles();
      if (customList.length > 0) {
        const grpCustom = document.createElement("optgroup");
        grpCustom.label = "Saved Profiles";
        customList.forEach(p => {
          const opt = document.createElement("option");
          opt.value = p.profile_id;
          opt.textContent = p.title;
          grpCustom.appendChild(opt);
        });
        sel.appendChild(grpCustom);
      }

      const grpBuiltin = document.createElement("optgroup");
      grpBuiltin.label = "Default Profiles";
      BENCHMARK_DATA.profiles.forEach(p => {
        const opt = document.createElement("option");
        opt.value = p.profile_id;
        opt.textContent = p.title;
        grpBuiltin.appendChild(opt);
      });
      sel.appendChild(grpBuiltin);

      if (selectedId) {
        sel.value = selectedId;
      }
    }

    function buildConfigObjectFromCurrentUi() {
      const cfg = readCurrentConfig();
      const gasesCopy = cfg.gases.map(g => ({ ...g }));
      let ocGases = [];
      let ccrDiluent = null;
      let bailoutGases = [];
      let segGasName = "Mix";
      if (cfg.diveMode === "CCR") {
        const dilIdx = gasesCopy.findIndex(g => g.role === "diluent");
        if (dilIdx >= 0) {
          ccrDiluent = { ...gasesCopy[dilIdx], role: "diluent" };
          bailoutGases = gasesCopy
            .filter((_, i) => i !== dilIdx)
            .map(g => ({ ...g, role: g.role === "diluent" ? "bailout" : (g.role || "bailout") }));
        } else if (gasesCopy.length > 0) {
          ccrDiluent = { ...gasesCopy[0], role: "diluent" };
          bailoutGases = gasesCopy.map(g => ({ ...g, role: g.role === "diluent" ? "bailout" : (g.role || "bailout") }));
        }
        segGasName = (ccrDiluent && ccrDiluent.name) || "Mix";
      } else {
        const allowedOcRoles = ["bottom", "travel", "deco"];
        ocGases = gasesCopy.map((g, idx) => ({
          ...g,
          role: allowedOcRoles.includes(g.role) ? g.role : (idx === 0 ? "bottom" : "deco")
        }));
        segGasName = (ocGases[0] && ocGases[0].name) || "Mix";
      }
      return {
        dive_mode: cfg.diveMode,
        include_bailout: cfg.diveMode === "CCR",
        zhl16c_comp1_variant: cfg.comp1,
        gf_low: cfg.gfLow,
        gf_high: cfg.gfHigh,
        o2_narcotic: cfg.o2Narcotic,
        depth_units: cfg.depthUnits,
        volume_units: cfg.volumeUnits,
        pressure_units: cfg.depthUnits === "meters" ? "bar" : "psi",
        setpoint_units: cfg.spUnits,
        elevation_ft: cfg.elevationFt,
        water_type: cfg.waterType,
        stop_size: cfg.stopSize,
        last_oc_stop: cfg.lastOcStop,
        last_ccr_stop: cfg.lastCcrStop,
        min_stop_time_sec: cfg.minStopSec,
        descent_rate: cfg.descentRate,
        ascent_rate: cfg.ascentRate,
        deco_ascent_rate: cfg.decoAscentRate,
        surface_ascent_rate: cfg.surfaceAscentRate,
        bottom_rmv: cfg.bottomRmv,
        deco_rmv: cfg.decoRmv,
        ccr_setpoint_bottom: cfg.spBottom,
        ccr_setpoint_deco: cfg.spDeco,
        segments: [{ depth: cfg.depth, time_min: cfg.bottomTime, gas_name: segGasName }],
        oc_gases: ocGases,
        ccr_diluent: ccrDiluent,
        bailout_gases: bailoutGases
      };
    }

    function saveCurrentProfileToBrowser() {
      const cfgObj = buildConfigObjectFromCurrentUi();
      const nameInput = document.getElementById("input-profile-name");
      const dUnit = cfgObj.depth_units === "feet" ? "ft" : "m";
      const primaryGas = (cfgObj.oc_gases[0] && cfgObj.oc_gases[0].name) || (cfgObj.ccr_diluent && cfgObj.ccr_diluent.name) || "Mix";
      const defaultTitle = `${cfgObj.dive_mode} ${primaryGas} - ${cfgObj.segments[0].depth} ${dUnit} for ${cfgObj.segments[0].time_min} min (GF ${cfgObj.gf_low}/${cfgObj.gf_high})`;
      const rawTitle = (nameInput && nameInput.value.trim()) ? nameInput.value.trim().slice(0, 120) : defaultTitle;
      if (nameInput) nameInput.value = rawTitle;

      const slugId = "custom-" + rawTitle.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "").slice(0, 48);
      const customList = getCustomProfiles();
      const entry = {
        profile_id: slugId,
        title: rawTitle,
        scenario_type: "User Saved Dive Profile",
        config: cfgObj
      };

      upsertProfile(customList, entry);
      const persisted = saveCustomProfiles(customList);
      populatePresetDropdown(slugId, persisted ? customList : undefined);
      flashProfileStatus(persisted ? "[SAVED TO DROPDOWN]" : "[STORAGE UNAVAILABLE - NOT PERSISTED]", !persisted);
    }

    function deleteSelectedProfileFromBrowser() {
      const sel = document.getElementById("preset-select");
      if (!sel) return;
      const targetId = sel.value;
      const customList = getCustomProfiles();
      const filtered = customList.filter(p => p.profile_id !== targetId);
      if (filtered.length === customList.length) {
        flashProfileStatus("[BUILT-IN PROFILE]", true);
        return;
      }
      const persisted = saveCustomProfiles(filtered);
      const fallbackId = (filtered[0] && filtered[0].profile_id) || (BENCHMARK_DATA.profiles[0] && BENCHMARK_DATA.profiles[0].profile_id);
      const updatedList = persisted ? filtered : undefined;
      populatePresetDropdown(fallbackId, updatedList);
      if (fallbackId) loadBenchmarkPreset(fallbackId, updatedList);
      flashProfileStatus(persisted ? "[DELETED PROFILE]" : "[STORAGE UNAVAILABLE]", !persisted);
    }

    function buildExportPayload() {
      const customList = getCustomProfiles();
      const currentEntry = {
        profile_id: "exported-active-profile",
        title: (document.getElementById("input-profile-name").value || "Active Dive Profile").trim(),
        scenario_type: "Exported Dive Profile",
        config: buildConfigObjectFromCurrentUi()
      };
      return {
        dataset_name: "exported_technical_dive_profiles",
        description: "Exported technical scuba diving profiles and custom cylinder types.",
        safety_notice: SAFETY_VERIFICATION_NOTICE,
        custom_cylinders: getBrowserCustomCylinders(),
        profiles: customList.length > 0 ? customList : [currentEntry]
      };
    }

    function exportProfilesJson() {
      const exportPayload = buildExportPayload();
      const blob = new Blob([JSON.stringify(exportPayload, null, 2)], { type: "application/json" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = "dive_profiles_export.json";
      document.body.appendChild(a);
      a.click();
      document.body.removeChild(a);
      URL.revokeObjectURL(url);
      flashProfileStatus("[EXPORTED JSON]");
    }

    function stripUnsafeKeys(obj) {
      if (Array.isArray(obj)) return obj.map(stripUnsafeKeys);
      if (!obj || typeof obj !== "object") return obj;
      const clean = {};
      Object.keys(obj).forEach(k => {
        if (UNSAFE_OBJECT_KEYS.has(k)) return;
        clean[k] = stripUnsafeKeys(obj[k]);
      });
      return clean;
    }

    function sanitizeImportedGas(rawGas, fallbackRole, preloadedCyls) {
      if (!rawGas || typeof rawGas !== "object") return null;
      if (rawGas.enabled !== undefined && typeof rawGas.enabled !== "boolean") return null;
      const fO2 = asStrictFiniteNumber(rawGas.f_o2);
      const fHe = rawGas.f_he === undefined ? 0 : asStrictFiniteNumber(rawGas.f_he);
      if (!Number.isFinite(fO2) || !Number.isFinite(fHe) || fO2 < 0.01 || fO2 > 1.0 || fHe < 0 || fHe > 0.99 || fO2 + fHe > 1.0001) {
        return null;
      }
      const allowedRoles = ["bottom", "travel", "deco", "diluent", "bailout"];
      const role = allowedRoles.includes(rawGas.role) ? rawGas.role : fallbackRole;
      const allCyls = preloadedCyls || getAllCylinders();
      const cyl = hasOwn(allCyls, rawGas.cylinder_preset)
        ? rawGas.cylinder_preset
        : "AL80";
      const startPsi = asStrictFiniteNumber(rawGas.start_pressure_psi);
      const maxPo2 = asStrictFiniteNumber(rawGas.max_po2);
      const swDepth = rawGas.switch_depth === null || rawGas.switch_depth === undefined
        ? null
        : asStrictFiniteNumber(rawGas.switch_depth);
      return {
        name: String(rawGas.name || formatGasName(fO2, fHe)).trim().slice(0, 64) || formatGasName(fO2, fHe),
        f_o2: fO2,
        f_he: fHe,
        role,
        max_po2: Number.isFinite(maxPo2) && maxPo2 >= 0.5 && maxPo2 <= 2.0 ? maxPo2 : 1.40,
        switch_depth: swDepth !== null && Number.isFinite(swDepth) && swDepth >= 0 ? swDepth : null,
        cylinder_preset: cyl,
        start_pressure_psi: Number.isFinite(startPsi) && startPsi > 0 ? startPsi : 3000,
        enabled: rawGas.enabled !== undefined ? rawGas.enabled : true
      };
    }

    function sanitizeImportedConfig(rawCfg, preloadedCyls, alreadyStripped = false) {
      if (!rawCfg || typeof rawCfg !== "object") return null;
      const c = alreadyStripped ? rawCfg : stripUnsafeKeys(rawCfg);
      const diveMode = (c.dive_mode === "CCR" || c.dive_mode === "OC") ? c.dive_mode : null;
      if (!diveMode || !Array.isArray(c.segments) || !c.segments.length) return null;
      if (c.include_bailout !== undefined && typeof c.include_bailout !== "boolean") return null;
      if (c.o2_narcotic !== undefined && typeof c.o2_narcotic !== "boolean") return null;
      const depthUnits = c.depth_units === "meters" ? "meters" : "feet";
      const defs = unitDefaults(depthUnits);
      const maxD = depthUnits === "feet" ? 1000 : 305;
      const seg0 = c.segments[0];
      const depth = asStrictFiniteNumber(seg0 && seg0.depth);
      const timeMin = asStrictFiniteNumber(seg0 && seg0.time_min);
      if (!Number.isFinite(depth) || depth <= 0 || depth > maxD || !Number.isFinite(timeMin) || timeMin <= 0) {
        return null;
      }
      const finiteInRangeOrDefault = (v, minV, maxV, defV) => {
        const n = asStrictFiniteNumber(v);
        return Number.isFinite(n) && n >= minV && n <= maxV ? n : defV;
      };
      const allCyls = preloadedCyls || getAllCylinders();
      const gfLow = finiteInRangeOrDefault(c.gf_low, 1, 100, 30);
      const gfHigh = Math.max(gfLow, finiteInRangeOrDefault(c.gf_high, 1, 100, 85));
      const ocGases = Array.isArray(c.oc_gases)
        ? c.oc_gases.map(g => sanitizeImportedGas(g, "bottom", allCyls)).filter(Boolean)
        : [];
      const bailoutGases = Array.isArray(c.bailout_gases)
        ? c.bailout_gases.map(g => sanitizeImportedGas(g, "bailout", allCyls)).filter(Boolean)
        : [];
      const ccrDil = c.ccr_diluent ? sanitizeImportedGas(c.ccr_diluent, "diluent", allCyls) : null;
      return {
        dive_mode: diveMode,
        include_bailout: c.include_bailout !== undefined ? c.include_bailout : true,
        zhl16c_comp1_variant: c.zhl16c_comp1_variant === "1" ? "1" : "1b",
        gf_low: gfLow,
        gf_high: gfHigh,
        o2_narcotic: c.o2_narcotic !== undefined ? c.o2_narcotic : true,
        depth_units: depthUnits,
        volume_units: c.volume_units === "liters" ? "liters" : "cuft",
        pressure_units: c.pressure_units === "bar" ? "bar" : "psi",
        setpoint_units: c.setpoint_units === "BAR" ? "BAR" : "ATA",
        elevation_ft: finiteInRangeOrDefault(c.elevation_ft, 0, 15000, 0),
        water_type: c.water_type === "fresh" ? "fresh" : "salt",
        stop_size: finiteInRangeOrDefault(c.stop_size, 1, 50, defs.stop_size),
        last_oc_stop: finiteInRangeOrDefault(c.last_oc_stop, 1, 50, defs.last_oc_stop),
        last_ccr_stop: finiteInRangeOrDefault(c.last_ccr_stop, 1, 50, defs.last_ccr_stop),
        min_stop_time_sec: Math.round(finiteInRangeOrDefault(c.min_stop_time_sec, 1, 60, 60)),
        descent_rate: finiteInRangeOrDefault(c.descent_rate, 1, 200, defs.descent_rate),
        ascent_rate: finiteInRangeOrDefault(c.ascent_rate, 1, 200, defs.ascent_rate),
        deco_ascent_rate: finiteInRangeOrDefault(c.deco_ascent_rate, 1, 200, defs.deco_ascent_rate),
        surface_ascent_rate: finiteInRangeOrDefault(c.surface_ascent_rate, 1, 100, defs.surface_ascent_rate),
        bottom_rmv: finiteInRangeOrDefault(c.bottom_rmv, 0.1, 100, defs.bottom_rmv),
        deco_rmv: finiteInRangeOrDefault(c.deco_rmv, 0.1, 100, defs.deco_rmv),
        ccr_setpoint_bottom: finiteInRangeOrDefault(c.ccr_setpoint_bottom, 0.4, 1.6, 1.2),
        ccr_setpoint_deco: finiteInRangeOrDefault(c.ccr_setpoint_deco, 0.4, 1.6, 1.3),
        segments: [{ depth, time_min: timeMin, gas_name: String((seg0 && seg0.gas_name) || "").slice(0, 64) }],
        oc_gases: ocGases,
        ccr_diluent: ccrDil,
        bailout_gases: bailoutGases
      };
    }

    function applyImportedJsonPayload(rawParsed) {
      const parsed = stripUnsafeKeys(rawParsed);
      if (!parsed || typeof parsed !== "object") {
        return { importedProfiles: 0, importedCylinders: 0, firstId: null };
      }

      // 1. Import custom cylinders FIRST so imported profiles referencing them resolve cleanly
      let importedCylinders = 0;
      let storageFailed = false;
      if (parsed.custom_cylinders && typeof parsed.custom_cylinders === "object" && !Array.isArray(parsed.custom_cylinders)) {
        const browserMap = getBrowserCustomCylinders();
        importedCylinders = mergeSanitizedCylinders(browserMap, parsed.custom_cylinders);
        if (importedCylinders > 0) {
          if (saveBrowserCustomCylinders(browserMap)) {
            populateAllCylinderDropdowns();
            renderCustomCylindersTable();
          } else {
            storageFailed = true;
            importedCylinders = 0;
          }
        }
      }

      // 2. Import profiles
      let incoming = [];
      if (Array.isArray(parsed.profiles)) incoming = parsed.profiles;
      else if (parsed.config) incoming = [parsed];
      const allCyls = getAllCylinders();
      const customList = getCustomProfiles();
      let firstId = null;
      let importedProfiles = 0;
      incoming.slice(0, 50).forEach((item, idx) => {
        const rawCfg = item && (item.config || (item.plan && item.plan.config));
        const newEntry = normalizeProfileEntry(item, "imported-profile-" + (idx + 1), "Imported Profile", rawCfg, allCyls);
        if (!newEntry) return;
        if (!firstId) firstId = newEntry.profile_id;
        upsertProfile(customList, newEntry);
        importedProfiles += 1;
      });
      if (importedProfiles > 0) {
        if (!saveCustomProfiles(customList)) {
          storageFailed = true;
          importedProfiles = 0;
          firstId = null;
        }
      }
      return { importedProfiles, importedCylinders, firstId, storageFailed };
    }

    function importProfilesJson(event) {
      const file = event.target.files && event.target.files[0];
      if (!file) return;
      if (file.size > MAX_IMPORT_BYTES) {
        flashProfileStatus("[IMPORT FILE EXCEEDS 1 MB LIMIT]", true);
        event.target.value = "";
        return;
      }
      const reader = new FileReader();
      reader.onload = function(evt) {
        try {
          const parsed = JSON.parse(evt.target.result);
          const summary = applyImportedJsonPayload(parsed);
          if (summary.storageFailed && !summary.importedProfiles && !summary.importedCylinders) {
            flashProfileStatus("[STORAGE UNAVAILABLE - NOT PERSISTED]", true);
            return;
          }
          if (!summary.importedProfiles && !summary.importedCylinders) {
            flashProfileStatus("[NO VALID PROFILES OR CYLINDERS FOUND]", true);
            return;
          }
          if (summary.firstId) {
            const refreshedProfiles = getCustomProfiles();
            populatePresetDropdown(summary.firstId, refreshedProfiles);
            loadBenchmarkPreset(summary.firstId, refreshedProfiles);
          } else {
            recomputeDashboard(false);
            runAllUtilities();
          }
          let importMsg = "[IMPORTED PROFILES]";
          if (summary.storageFailed) {
            importMsg = "[PARTIAL IMPORT - STORAGE UNAVAILABLE]";
          } else if (summary.importedCylinders > 0 && summary.importedProfiles > 0) {
            importMsg = "[IMPORTED PROFILES & CYLINDERS]";
          } else if (summary.importedCylinders > 0) {
            importMsg = "[IMPORTED CYLINDERS]";
          }
          flashProfileStatus(importMsg, summary.storageFailed);
        } catch (err) {
          flashProfileStatus("[JSON PARSE ERROR]", true);
        } finally {
          event.target.value = "";
        }
      };
      reader.onerror = function() {
        flashProfileStatus("[FILE READ ERROR]", true);
        event.target.value = "";
      };
      reader.readAsText(file);
    }

    function loadBenchmarkPreset(profileId, preloadedCustomList) {
      const customList = preloadedCustomList || getCustomProfiles();
      const customMatch = customList.find(p => p.profile_id === profileId);
      const builtinMatch = BENCHMARK_DATA.profiles.find(p => p.profile_id === profileId);
      const item = customMatch || builtinMatch;
      if (!item) return;
      const c = item.config || (item.plan && item.plan.config);
      if (!c) return;

      const nameInput = document.getElementById("input-profile-name");
      if (nameInput && item.title) {
        nameInput.value = item.title;
      }

      const prevDepthUnits = appState.depthUnits;
      appState.diveMode = c.dive_mode;
      appState.depthUnits = c.depth_units;
      appState.volumeUnits = c.volume_units;
      appState.waterType = c.water_type === "fresh" ? "fresh" : "salt";

      const btnOc = document.getElementById("mode-btn-oc");
      const btnCcr = document.getElementById("mode-btn-ccr");
      btnOc.classList.toggle("active", c.dive_mode === "OC");
      btnOc.setAttribute("aria-pressed", c.dive_mode === "OC" ? "true" : "false");
      btnCcr.classList.toggle("active", c.dive_mode === "CCR");
      btnCcr.setAttribute("aria-pressed", c.dive_mode === "CCR" ? "true" : "false");
      document.getElementById("bailout-view-toggle").style.display = c.dive_mode === "CCR" ? "inline-flex" : "none";
      syncScheduleViewState("primary");
      applyUnitLabelsAndConvertTools(prevDepthUnits, c.depth_units);

      document.getElementById("input-depth").value = c.segments[0].depth;
      document.getElementById("input-time").value = c.segments[0].time_min;
      document.getElementById("input-gf-low").value = c.gf_low;
      document.getElementById("input-gf-high").value = c.gf_high;
      document.getElementById("input-comp1").value = c.zhl16c_comp1_variant;
      document.getElementById("input-o2-narc").value = String(c.o2_narcotic);
      document.getElementById("input-sp-bottom").value = c.ccr_setpoint_bottom;
      document.getElementById("input-sp-deco").value = c.ccr_setpoint_deco;
      document.getElementById("input-sp-units").value = c.setpoint_units;
      document.getElementById("input-stop-size").value = c.stop_size;
      document.getElementById("input-last-oc-stop").value = c.last_oc_stop;
      document.getElementById("input-last-ccr-stop").value = c.last_ccr_stop;
      document.getElementById("input-min-stop-sec").value = c.min_stop_time_sec;
      document.getElementById("input-rmv-bottom").value = c.bottom_rmv;
      document.getElementById("input-rmv-deco").value = c.deco_rmv;
      document.getElementById("input-rate-desc").value = c.descent_rate;
      document.getElementById("input-rate-asc").value = c.ascent_rate;
      document.getElementById("input-rate-deco").value = c.deco_ascent_rate;
      document.getElementById("input-rate-surf").value = c.surface_ascent_rate;
      document.getElementById("input-elevation").value = c.elevation_ft;

      if (c.dive_mode === "CCR") {
        const dil = c.ccr_diluent ? { ...c.ccr_diluent, role: "diluent" } : null;
        const bos = (c.bailout_gases || []).map(g => ({ ...g, role: (!g.role || g.role === "diluent") ? "bailout" : g.role }));
        appState.gases = [dil, ...bos].filter(Boolean);
      } else {
        appState.gases = (c.oc_gases || []).map(g => ({ ...g }));
      }
      renderGasInventoryTable();
      recomputeDashboard(false);
      runAllUtilities();
    }

    window.addEventListener("DOMContentLoaded", () => {
      applyEffectiveTheme(currentThemeMode);
      const sel = document.getElementById("preset-select");
      const customList = getCustomProfiles();
      const initialId = (customList[0] && customList[0].profile_id) ||
        (BENCHMARK_DATA.profiles[0] && BENCHMARK_DATA.profiles[0].profile_id);
      populateAllCylinderDropdowns(!initialId);
      populatePresetDropdown(initialId, customList);
      sel.addEventListener("change", () => loadBenchmarkPreset(sel.value));
      if (initialId) {
        loadBenchmarkPreset(initialId, customList);
      } else {
        recomputeDashboard(false);
        runAllUtilities();
      }
      let lastChartWidth = 0;
      let resizeRaf = 0;
      window.addEventListener("resize", () => {
        if (!appState.lastPlanResult) return;
        const container = document.getElementById("profile-chart-container");
        const width = container ? container.clientWidth : 0;
        if (width && width === lastChartWidth) return;
        if (!resizeRaf) {
          resizeRaf = requestAnimationFrame(() => {
            resizeRaf = 0;
            lastChartWidth = width;
            if (appState.lastPlanResult) renderProfileSvg(appState.lastPlanResult, appState.depthUnits);
          });
        }
      });
      document.addEventListener("keydown", evt => {
        if (evt.key === "Escape") {
          const modal = document.getElementById("cylinder-manager-modal");
          if (modal && !modal.hasAttribute("hidden")) {
            closeCylinderManagerModal();
          }
        }
      });
    });
  </script>
</body>
</html>
"""
    return (
        html_template
        .replace("__EMBEDDED_BENCHMARK_JSON__", embedded_json)
        .replace("__EMBEDDED_CONSTANTS_JSON__", embedded_constants_json)
    )


def main() -> int:
    planner._configure_stdio_utf8()
    benchmarks = load_precomputed_benchmarks()
    html_out = generate_dashboard_html(benchmarks)
    out_path = PROJECT_ROOT / "dashboard.html"
    planner._write_text_atomic(out_path, html_out, prefix=".dashboard.")
    rel_path = out_path.relative_to(PROJECT_ROOT).as_posix()
    print(f"Generated {rel_path} ({len(html_out)} bytes) with {len(benchmarks['profiles'])} benchmark profiles.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
