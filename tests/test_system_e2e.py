#!/usr/bin/env python3
"""End-to-end system tests for benchmark profiles, dashboard generation, and repository structure."""

from __future__ import annotations

import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import unittest

PROJECT_ROOT = Path(__file__).resolve().parent.parent

if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from scripts import build_dashboard
from scripts import zhl16c_planner as p


class TestSystemEndToEnd(unittest.TestCase):
    """End-to-end verification of benchmark profiles, dashboard generation, and repository files."""

    def test_synthetic_profiles_end_to_end(self) -> None:
        profiles_path = PROJECT_ROOT / "assets" / "synthetic_dive_profiles.json"
        self.assertTrue(profiles_path.exists())
        payload = json.loads(profiles_path.read_text(encoding="utf-8"))
        profiles = payload.get("profiles", [])
        self.assertGreaterEqual(len(profiles), 3)

        for item in profiles:
            with self.subTest(profile_id=item["profile_id"]):
                cfg = p.config_from_dict(item["config"])
                res = p.plan_dive(cfg)
                summary = res["primary_plan"]["summary"]
                self.assertTrue(summary["is_deco_dive"])
                self.assertGreater(summary["total_deco_min"], 0.0)
                self.assertGreater(summary["total_runtime_min"], summary["total_deco_min"])
                self.assertEqual(len(res["primary_plan"]["final_compartments"]), 16)
                if cfg.dive_mode == "CCR" and cfg.include_bailout:
                    self.assertIsNotNone(res["bailout_plan"])
                    self.assertGreater(
                        len(res["bailout_plan"]["cylinder_logistics"]),
                        0,
                    )

    def test_all_eight_query_variants_programmatic(self) -> None:
        # Variant 1: Auto-best-gas dive plan
        cfg_v1 = p.DiveConfig(segments=[{"depth": 200.0, "time_min": 25.0}])
        res_v1 = p.plan_dive(cfg_v1, auto_best_gas=True)
        self.assertIsNotNone(res_v1["auto_selected_best_gas"])
        self.assertGreater(res_v1["primary_plan"]["summary"]["total_deco_min"], 20.0)

        # Variant 2: Tank & Gas Mix -> Max Depth Envelope
        res_v2 = p.solve_max_depth_envelope(cylinder_preset="AL80", fill_pressure_psi=3000.0, f_o2=0.32, f_he=0.0)
        self.assertGreater(res_v2["max_safe_operating_depth"], 80.0)
        self.assertLessEqual(res_v2["max_safe_operating_depth"], 112.0)

        # Variant 3A: NDL & Max Bottom Time at Depth
        res_v3a = p.solve_max_time_at_depth(depth=100.0, f_o2=0.32, f_he=0.0)
        self.assertGreater(res_v3a["no_decompression_limit_min"], 15.0)
        self.assertGreater(res_v3a["tank_limited_max_bottom_time_min"], 15.0)

        # Variant 3B: Rock Bottom
        res_v3b = p.solve_rock_bottom(depth=180.0, bottom_time_min=25.0, cylinder_preset="2xLP85", fill_pressure_psi=2640.0)
        self.assertGreater(res_v3b["rock_bottom_volume"], 20.0)
        self.assertGreater(res_v3b["rock_bottom_pressure_psi"], 300.0)

        # Variant 3C: What-If GF and Lost Gas
        cfg_v3c = p.DiveConfig(
            segments=[{"depth": 180.0, "time_min": 25.0}],
            oc_gases=[
                p.GasMix(name="Tx 18/45", f_o2=0.18, f_he=0.45, role="bottom"),
                p.GasMix(name="EAN50", f_o2=0.50, f_he=0.0, role="deco", max_po2=1.6, switch_depth=70.0),
                p.GasMix(name="O2 100%", f_o2=1.00, f_he=0.0, role="deco", max_po2=1.6, switch_depth=20.0),
            ],
        )
        res_v3c = p.solve_what_if_comparison(cfg_v3c)
        self.assertGreaterEqual(len(res_v3c["scenarios"]), 6)

        # Variant 3D: Repetitive Dive
        d1 = p.DiveConfig(
            segments=[{"depth": 120.0, "time_min": 20.0}],
            oc_gases=[p.GasMix(name="EAN32", f_o2=0.32, f_he=0.0, role="bottom")],
        )
        d2 = p.DiveConfig(
            segments=[{"depth": 100.0, "time_min": 20.0}],
            oc_gases=[p.GasMix(name="EAN32", f_o2=0.32, f_he=0.0, role="bottom")],
        )
        res_v3d = p.solve_repetitive_dive(d1, 60.0, d2)
        self.assertLess(res_v3d["cns_after_si_pct"], res_v3d["cns_before_si_pct"])

        # Variant 3E: CCR Bailout Sizing
        res_v3e = p.solve_ccr_bailout_sizing(depth=220.0, bottom_time_min=25.0)
        self.assertEqual(len(res_v3e["stage_cylinder_recommendations"]), 3)

    def test_dashboard_design_md_compliance(self) -> None:
        generated_html = build_dashboard.generate_dashboard_html(build_dashboard.load_precomputed_benchmarks())
        dash_path = PROJECT_ROOT / "dashboard.html"
        self.assertTrue(dash_path.exists())
        html = dash_path.read_text(encoding="utf-8")
        self.assertEqual(
            html,
            generated_html,
            msg="Committed dashboard.html is out of sync with build_dashboard.py",
        )

        # Verify required DESIGN.md theme selector elements and tokens
        for required_token in [
            'id="theme-btn-light"',
            'id="theme-btn-dark"',
            'id="theme-btn-system"',
            'title="Light Theme"',
            'title="Dark Theme"',
            'title="System Theme"',
            'data-theme-mode="light"',
            'data-theme-mode="dark"',
            'data-theme-mode="system"',
            "prefers-color-scheme: dark",
            "localStorage",
            # Exact Light Mode tokens
            "#FAFAF9",
            "#FFFFFF",
            "#1C1917",
            "#787774",
            "#E7E5E4",
            # Exact Dark Mode tokens
            "#0D0E11",
            "#16171D",
            "#ECE8E2",
            "#9A9895",
            "#292A30",
            # Exact Semantic Palette tokens
            "#0D9488",
            "#D97706",
            "#4F46E5",
            "#059669",
            "#E11D48",
            # Required Typography
            "DM Sans",
            "Instrument Serif",
            "IBM Plex Mono",
            "tabular-nums",
            # In-Browser Profile Management Controls
            'id="btn-new-profile"',
            'id="btn-save-profile"',
            'id="btn-delete-profile"',
            'id="btn-export-profiles"',
            'id="btn-import-profiles"',
            'id="input-profile-name"',
            "zhl16c-custom-profiles",
            "createNewBlankProfile",
            "saveCurrentProfileToBrowser",
            "deleteSelectedProfileFromBrowser",
            # Primary Two-Tab Workspace Controls
            'id="main-tab-btn-planner"',
            'id="main-tab-btn-tools"',
            'id="main-view-planner"',
            'id="main-view-tools"',
            "switchMainWorkspaceTab",
            # Dual Y-Axis & Hover Tooltip Controls
            "PO2 (ATA)",
            "chart-hover-tooltip",
            "handleChartMouseMove",
            "handleChartMouseLeave",
        ]:
            self.assertIn(required_token, html, msg=f"Missing DESIGN.md token in dashboard.html: {required_token}")

    def test_project_structure_and_schema_integrity(self) -> None:
        required_files = [
            PROJECT_ROOT / "SKILL.md",
            PROJECT_ROOT / "README.md",
            PROJECT_ROOT / "PRD.md",
            PROJECT_ROOT / "DESIGN.md",
            PROJECT_ROOT / "LICENSE",
            PROJECT_ROOT / "NOTICE",
            PROJECT_ROOT / "requirements.txt",
            PROJECT_ROOT / "documents" / "prd.md",
            PROJECT_ROOT / "references" / "zhl16c_math_reference.md",
            PROJECT_ROOT / "assets" / "dive_plan_schema.json",
            PROJECT_ROOT / "assets" / "synthetic_dive_profiles.json",
            PROJECT_ROOT / "scripts" / "zhl16c_planner.py",
            PROJECT_ROOT / "scripts" / "build_dashboard.py",
            PROJECT_ROOT / "dashboard.html",
        ]
        for fpath in required_files:
            self.assertTrue(fpath.exists(), msg=f"Required file missing: {fpath.name}")
            content = fpath.read_text(encoding="utf-8")
            self.assertGreater(len(content.strip()), 0)

        # Verify LICENSE stays verbatim Apache License, Version 2.0 and NOTICE carries safety notice
        license_head = (PROJECT_ROOT / "LICENSE").read_text(encoding="utf-8")[:200]
        self.assertIn("Apache License", license_head)
        self.assertIn("Version 2.0, January 2004", license_head)
        notice_text = (PROJECT_ROOT / "NOTICE").read_text(encoding="utf-8")
        self.assertIn("MANDATORY VERIFICATION, PROFESSIONAL CONFIRMATION, AND ASSUMPTION OF RISK NOTICE", notice_text)
        self.assertIn("DRAFT — REQUIRES LEGAL REVIEW", notice_text)

        overview_img = PROJECT_ROOT / "assets" / "skill_overview.png"
        self.assertTrue(overview_img.exists(), msg="Required image missing: assets/skill_overview.png")
        self.assertGreater(overview_img.stat().st_size, 1024)

        schema_data = json.loads((PROJECT_ROOT / "assets" / "dive_plan_schema.json").read_text(encoding="utf-8"))
        self.assertIn("properties", schema_data)
        self.assertEqual(schema_data.get("title"), "TechnicalScubaDivePlanConfig")

        listed = p.list_saved_profiles()
        self.assertEqual(listed["profiles_file"], "assets/synthetic_dive_profiles.json")

        # Verify legal draft templates exist and carry required legal-review banner
        for legal_name in ["privacy.md", "terms.md", "refunds.md", "cookies.md"]:
            legal_path = PROJECT_ROOT / "legal" / legal_name
            self.assertTrue(legal_path.exists(), msg=f"Missing legal draft: legal/{legal_name}")
            legal_text = legal_path.read_text(encoding="utf-8")
            self.assertIn("DRAFT — REQUIRES LEGAL REVIEW", legal_text)

    def test_dashboard_security_csp_xss_and_wcag_compliance(self) -> None:
        # 1. Verify script-tag breakout escaping in embedded JSON
        malicious = {
            "profiles": [
                {"profile_id": "xss-test", "title": "</script><script>alert(1)</script>"}
            ],
            "standard_cylinders": p.STANDARD_CYLINDERS,
            "standard_agency_mixes": p.STANDARD_AGENCY_MIXES,
        }
        rendered = build_dashboard.generate_dashboard_html(malicious)
        self.assertNotIn("</script><script>alert(1)</script>", rendered)
        self.assertIn("\\u003c/script\\u003e\\u003cscript\\u003ealert(1)\\u003c/script\\u003e", rendered)

        # 2. Verify CSP, offline isolation, XSS helpers, local erasure, print safety layout, and WCAG controls
        html = (PROJECT_ROOT / "dashboard.html").read_text(encoding="utf-8")
        for required_security_or_a11y in [
            'http-equiv="Content-Security-Policy"',
            "default-src 'none'",
            "connect-src 'none'",
            'name="referrer" content="no-referrer"',
            "function escapeHtml(",
            "function sanitizeImportedConfig(",
            "function clearAllLocalData(",
            "function handleTablistKeydown(",
            "function handleChartKeydown(",
            'class="skip-link"',
            ":focus-visible",
            "<footer ",
            'role="progressbar"',
            'id="btn-clear-local-data"',
            'id="btn-print-plan"',
            "@media print",
            'class="print-safety-block"',
            "Pre-Dive Verification Checklist",
            "safety_notice: SAFETY_VERIFICATION_NOTICE",
        ]:
            self.assertIn(required_security_or_a11y, html, msg=f"Missing hardened dashboard token: {required_security_or_a11y}")

        # Verify previously removed execution/Apache footer line remains omitted
        self.assertNotIn("Execution: Local offline browser only", html)

        # Verify zero external URLs, dedicated settings row under Profile, and icon-only SVG theme switcher
        self.assertNotIn("http://", html)
        self.assertNotIn("https://", html)
        profile_row_start = html.index('class="navbar-profile-row"')
        settings_row_start = html.index('class="navbar-settings-row"')
        self.assertGreater(settings_row_start, profile_row_start)
        profile_row_block = html[profile_row_start:settings_row_start]
        settings_row_end = html.index("</header>", settings_row_start)
        settings_row_block = html[settings_row_start:settings_row_end]
        for action_id in ('id="preset-select"', 'id="btn-new-profile"', 'id="btn-save-profile"', 'id="btn-clear-local-data"'):
            self.assertIn(action_id, profile_row_block)
            self.assertNotIn(action_id, settings_row_block)
        for setting_id in ('id="mode-btn-oc"', 'id="unit-btn-feet"', 'class="theme-switcher"'):
            self.assertIn(setting_id, settings_row_block)
            self.assertNotIn(setting_id, profile_row_block)

        theme_start = html.index('class="theme-switcher"')
        theme_end = html.index("</div>", theme_start)
        theme_block = html[theme_start:theme_end]
        self.assertEqual(theme_block.count("<svg "), 3)
        self.assertEqual(theme_block.count('aria-hidden="true"'), 3)
        self.assertNotIn(">Light<", theme_block)
        self.assertNotIn(">Dark<", theme_block)
        self.assertNotIn(">System<", theme_block)

        # 3. Verify WCAG 2.2 AA contrast ratios (>= 4.5:1 text, >= 3.0:1 UI control borders)
        def _contrast(h1: str, h2: str) -> float:
            def _lum(hx: str) -> float:
                rgb = [int(hx.lstrip("#")[i:i + 2], 16) / 255.0 for i in (0, 2, 4)]
                lin = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb]
                return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]
            l1, l2 = _lum(h1), _lum(h2)
            return (max(l1, l2) + 0.05) / (min(l1, l2) + 0.05)

        text_pairs = [
            ("#1C1917", "#FFFFFF"),
            ("#57534E", "#FAFAF9"),
            ("#57534E", "#F5F5F4"),
            ("#0F766E", "#FFFFFF"),
            ("#B45309", "#FFFFFF"),
            ("#4338CA", "#FAFAF9"),
            ("#047857", "#FFFFFF"),
            ("#BE123C", "#FFFFFF"),
            ("#ECE8E2", "#16171D"),
            ("#9A9895", "#1E2028"),
            ("#2DD4BF", "#16171D"),
            ("#0D0E11", "#14B8A6"),
            ("#0D0E11", "#F59E0B"),
            ("#F59E0B", "#16171D"),
            ("#818CF8", "#16171D"),
            ("#34D399", "#16171D"),
            ("#FB7185", "#16171D"),
        ]
        for fg, bg in text_pairs:
            self.assertGreaterEqual(_contrast(fg, bg), 4.5, msg=f"WCAG AA text contrast failed for {fg} on {bg}")

        control_border_pairs = [
            ("#787774", "#FAFAF9"),
            ("#787774", "#FFFFFF"),
            ("#6E707A", "#16171D"),
            ("#6E707A", "#0D0E11"),
        ]
        for fg, bg in control_border_pairs:
            self.assertGreaterEqual(_contrast(fg, bg), 3.0, msg=f"WCAG AA UI border contrast failed for {fg} on {bg}")

    def test_repository_hygiene_and_algorithm_preservation(self) -> None:
        # Ensure zero local machine absolute paths and zero Unicode emojis across text files
        abs_prefixes = ["/Users" + "/", "/home" + "/", "/usr/" + "local/", "C:" + "\\"]
        skip_dirs = {".git", "__pycache__"}
        for path in sorted(PROJECT_ROOT.rglob("*")):
            if any(part in skip_dirs for part in path.parts) or not path.is_file():
                continue
            if path.suffix in {".png", ".pyc"}:
                continue
            content = path.read_text(encoding="utf-8")
            for prefix in abs_prefixes:
                self.assertNotIn(prefix, content, msg=f"Local absolute path found in {path.name}")
            for ch in content:
                codepoint = ord(ch)
                self.assertFalse(
                    0x1F300 <= codepoint <= 0x1FAFF or 0x2600 <= codepoint <= 0x27BF,
                    msg=f"Decorative emoji/symbol U+{codepoint:04X} found in {path.name}",
                )

        # Ensure algorithm names and Apache 2.0 license remain preserved
        readme_text = (PROJECT_ROOT / "README.md").read_text(encoding="utf-8")
        for preserved in ["Bühlmann", "ZH-L16C", "Gradient Factors", "Haldane", "Schreiner", "NOAA", "Lambertsen", "Apache License"]:
            self.assertIn(preserved, readme_text, msg=f"Expected preserved term missing from README.md: {preserved}")

    def test_dashboard_gas_blender_zero_he_and_residual_updates(self) -> None:
        html = (PROJECT_ROOT / "dashboard.html").read_text(encoding="utf-8")

        # 1. Static checks: safe numeric parser, 5-tab Diver Tools layout, live oninput wiring, and removal of falsy-zero fallbacks
        self.assertIn("function readNumericInput(", html)
        self.assertIn("function setBestMixGasMode(", html)
        self.assertIn("function syncRockBottomFromPlan(", html)
        self.assertIn("function runUtilitySurfaceInterval(", html)
        self.assertIn('id="u2-mode-trimix"', html)
        self.assertIn('id="u2-mode-nitrox"', html)
        self.assertIn('id="util-tab-btn-si"', html)
        self.assertIn('id="util-tab-surface-interval"', html)
        self.assertIn('id="btn-u4-sync-plan"', html)
        self.assertIn('id="btn-u5-sync-plan"', html)
        self.assertIn('class="blender-mix-row"', html)
        self.assertIn('class="blender-mix-pair"', html)
        self.assertNotIn('Number(document.getElementById("u3-target-fhe").value) || 35', html)
        self.assertNotIn('Number(document.getElementById("u4-switch-depth").value) || 70', html)
        for input_id in [
            "u3-start-psi",
            "u3-target-psi",
            "u3-start-fo2",
            "u3-start-fhe",
            "u3-target-fo2",
            "u3-target-fhe",
        ]:
            self.assertRegex(
                html,
                rf'id="{input_id}"[^>]*oninput="runUtilityBlender\(\)"',
                msg=f"Missing live oninput handler on #{input_id}",
            )

        # 2. Execute the actual inline dashboard script under Node.js to verify runtime behavior & Python parity
        node_bin = shutil.which("node")
        self.assertIsNotNone(node_bin, msg="Node.js is required for client-side dashboard verification.")
        script_match = re.search(r"<script>(.*)</script>", html, re.S)
        self.assertIsNotNone(script_match, "Inline <script> not found in dashboard.html")
        inline_js = script_match.group(1)

        harness = (
            """
            const vm = require('vm');
            function makeBtn() {
              return {
                attrs: {},
                classList: { toggle: () => {} },
                setAttribute(k, v) { this.attrs[k] = v; },
              };
            }
            const elements = {
              'u1-depth': { value: '130' },
              'u1-fo2': { value: '32' },
              'u1-fhe': { value: '0' },
              'u1-cylinder': { value: 'AL80' },
              'u1-max-po2': { value: '1.40' },
              'u1-max-end': { value: '100' },
              'u1-results-box': { innerHTML: '' },
              'u2-depth': { value: '100' },
              'u2-po2': { value: '1.40' },
              'u2-end': { value: '100' },
              'u2-mode-trimix': makeBtn(),
              'u2-mode-nitrox': makeBtn(),
              'u2-end-label-text': { textContent: 'Target Max END' },
              'u2-results-box': { innerHTML: '' },
              'u3-cylinder': { value: '2xLP85' },
              'u3-start-psi': { value: '500' },
              'u3-target-psi': { value: '2640' },
              'u3-start-fo2': { value: '18' },
              'u3-start-fhe': { value: '45' },
              'u3-target-fo2': { value: '21' },
              'u3-target-fhe': { value: '35' },
              'u3-results-box': { innerHTML: '' },
              'u4-depth': { value: '180' },
              'u4-cylinder': {
                value: '2xLP85',
                options: [{ value: '2xLP85' }, { value: 'AL80' }, { value: 'D12_232' }],
              },
              'u4-fill-pressure': { value: '2640' },
              'u4-switch-depth': { value: '70' },
              'u4-stressed-rmv': { value: '1.00' },
              'u4-divers': { value: '2' },
              'u4-problem-min': { value: '1.0' },
              'u4-ascent-rate': { value: '30' },
              'u4-results-box': { innerHTML: '' },
              'u5-start-cns': { value: '60.0' },
              'u4-si-min': { value: '90' },
              'u5-results-box': { innerHTML: '' },
              'input-depth': { value: '180' },
              'input-time': { value: '25' },
              'input-gf-low': { value: '30' },
              'input-gf-high': { value: '85' },
              'input-comp1': { value: '1b' },
              'input-o2-narc': { value: 'true' },
              'input-sp-bottom': { value: '1.20' },
              'input-sp-deco': { value: '1.30' },
              'input-sp-units': { value: 'ATA' },
              'input-stop-size': { value: '10' },
              'input-last-oc-stop': { value: '10' },
              'input-last-ccr-stop': { value: '10' },
              'input-min-stop-sec': { value: '60' },
              'input-rmv-bottom': { value: '0.75' },
              'input-rmv-deco': { value: '0.60' },
              'input-rate-desc': { value: '60' },
              'input-rate-asc': { value: '30' },
              'input-rate-deco': { value: '30' },
              'input-rate-surf': { value: '10' },
              'input-elevation': { value: '0' },
            };
            const ctx = {
              console,
              Math,
              Number,
              String,
              Boolean,
              Object,
              Array,
              JSON,
              Date,
              Infinity,
              NaN,
              isNaN,
              isFinite,
              document: {
                getElementById: (id) => elements[id] || null,
                querySelectorAll: () => [],
                documentElement: { setAttribute: () => {} },
                addEventListener: () => {},
              },
              window: {
                addEventListener: () => {},
                matchMedia: () => ({ matches: false, addEventListener: () => {} }),
              },
              localStorage: { getItem: () => null, setItem: () => {}, removeItem: () => {} },
            };
            vm.createContext(ctx);
            vm.runInContext(SCRIPT_SRC, ctx);

            function runBlendCase(vals) {
              Object.keys(vals).forEach(k => { elements[k].value = String(vals[k]); });
              ctx.runUtilityBlender();
              return elements['u3-results-box'].innerHTML;
            }

            function runBestMixCase(depth, allowHe) {
              elements['u2-depth'].value = String(depth);
              elements['u2-po2'].value = '1.40';
              elements['u2-end'].value = '100';
              ctx.setBestMixGasMode(allowHe);
              return {
                html: elements['u2-results-box'].innerHTML,
                endLabel: elements['u2-end-label-text'].textContent,
                trimixPressed: elements['u2-mode-trimix'].attrs['aria-pressed'],
                nitroxPressed: elements['u2-mode-nitrox'].attrs['aria-pressed'],
              };
            }

            function runRockBottomCase(vals) {
              Object.keys(vals).forEach(k => { elements[k].value = String(vals[k]); });
              ctx.runUtilityDensityAndRockBottom();
              return elements['u4-results-box'].innerHTML;
            }

            ctx.runUtilityModAndMaxDepth();
            const u1DensityHtml = elements['u1-results-box'].innerHTML;

            const results = {
              u1_density: u1DensityHtml,
              zero_he_ean32: runBlendCase({
                'u3-cylinder': '2xLP85', 'u3-start-psi': '500', 'u3-target-psi': '2640',
                'u3-start-fo2': '18', 'u3-start-fhe': '45', 'u3-target-fo2': '32', 'u3-target-fhe': '0',
              }),
              zero_he_air: runBlendCase({
                'u3-cylinder': '2xLP85', 'u3-start-psi': '500', 'u3-target-psi': '2640',
                'u3-start-fo2': '21', 'u3-start-fhe': '0', 'u3-target-fo2': '21', 'u3-target-fhe': '0',
              }),
              partial_bleed_ean36_to_ean32: runBlendCase({
                'u3-cylinder': 'AL80', 'u3-start-psi': '2500', 'u3-target-psi': '3000',
                'u3-start-fo2': '36', 'u3-start-fhe': '0', 'u3-target-fo2': '32', 'u3-target-fhe': '0',
              }),
              empty_start_to_ean32: runBlendCase({
                'u3-cylinder': 'AL80', 'u3-start-psi': '0', 'u3-target-psi': '3000',
                'u3-start-fo2': '21', 'u3-start-fhe': '0', 'u3-target-fo2': '32', 'u3-target-fhe': '0',
              }),
              default_trimix_cascade: runBlendCase({
                'u3-cylinder': '2xLP85', 'u3-start-psi': '500', 'u3-target-psi': '2640',
                'u3-start-fo2': '18', 'u3-start-fhe': '45', 'u3-target-fo2': '21', 'u3-target-fhe': '35',
              }),
              impossible_air_topup: runBlendCase({
                'u3-cylinder': 'AL80', 'u3-start-psi': '0', 'u3-target-psi': '3000',
                'u3-start-fo2': '21', 'u3-start-fhe': '0', 'u3-target-fo2': '18', 'u3-target-fhe': '0',
              }),
              invalid_sum_over_100: runBlendCase({
                'u3-cylinder': 'AL80', 'u3-start-psi': '0', 'u3-target-psi': '3000',
                'u3-start-fo2': '21', 'u3-start-fhe': '0', 'u3-target-fo2': '70', 'u3-target-fhe': '40',
              }),
              bestmix_100_nitrox: runBestMixCase(100, false),
              bestmix_130_nitrox: runBestMixCase(130, false),
              bestmix_200_nitrox: runBestMixCase(200, false),
              bestmix_200_trimix: runBestMixCase(200, true),
              u4_thirds_governs: runRockBottomCase({
                'u4-depth': '180', 'u4-cylinder': '2xLP85', 'u4-fill-pressure': '2640',
                'u4-switch-depth': '70', 'u4-stressed-rmv': '1.00', 'u4-divers': '2',
                'u4-problem-min': '1.0', 'u4-ascent-rate': '30',
              }),
              u4_switch_depth_zero: runRockBottomCase({
                'u4-depth': '130', 'u4-cylinder': 'AL80', 'u4-fill-pressure': '3000',
                'u4-switch-depth': '0', 'u4-stressed-rmv': '1.00', 'u4-divers': '2',
                'u4-problem-min': '1.0', 'u4-ascent-rate': '30',
              }),
            };

            // Verify one-click Sync from Dive Plan restores active Dive Planner depth & deco switch
            elements['input-depth'].value = '200';
            ctx.syncRockBottomFromPlan();
            results.u4_synced_depth = elements['u4-depth'].value;
            results.u4_synced_switch = elements['u4-switch-depth'].value;

            // Verify Tab 5 Repetitive / Surface Interval CNS % decay
            elements['u5-start-cns'].value = '60.0';
            elements['u4-si-min'].value = '90';
            ctx.runUtilitySurfaceInterval();
            results.u5_si_decay = elements['u5-results-box'].innerHTML;

            process.stdout.write(JSON.stringify(results));
            """.replace("SCRIPT_SRC", json.dumps(inline_js))
        )
        proc = subprocess.run([node_bin], input=harness, capture_output=True, text=True, encoding="utf-8", check=False)
        self.assertEqual(proc.returncode, 0, msg=f"Node execution failed: {proc.stderr}")
        out = json.loads(proc.stdout)

        # Tab 1: Verify Gas Density @ Depth and MDD (5.2 / 6.2 g/L)
        self.assertIn("Density @ 130ft", out["u1_density"])
        self.assertIn("MDD (5.2 / 6.2 g/L)", out["u1_density"])
        self.assertIn("g/L", out["u1_density"])

        # Case 1: Target He% = 0, O2% = 32 with residual Tx 18/45 @ 500 psi -> EAN32 (NOT Tx 32/35)
        py_ean32 = p.calculate_gas_blender(
            mode="partial_pressure", start_pressure=500, start_f_o2=0.18, start_f_he=0.45,
            target_pressure=2640, target_f_o2=0.32, target_f_he=0.0, cylinder_preset="2xLP85",
        )
        self.assertIn("<td><strong>EAN32</strong></td>", out["zero_he_ean32"])
        self.assertNotIn("Tx 32/35", out["zero_he_ean32"])
        self.assertIn("Tx 18/45 @ 500 psi", out["zero_he_ean32"])
        self.assertIn(f"{py_ean32['bleed_down_amount']:.0f} psi", out["zero_he_ean32"])
        self.assertIn(f"+{py_ean32['add_helium']:.0f} psi", out["zero_he_ean32"])
        self.assertIn(f"+{py_ean32['add_oxygen']:.0f} psi", out["zero_he_ean32"])
        self.assertIn(f"+{py_ean32['add_topup_air']:.0f} psi", out["zero_he_ean32"])

        # Case 2: Target He% = 0, O2% = 21 with residual Air @ 500 psi -> Air (21%), 0 psi bleed
        py_air = p.calculate_gas_blender(
            mode="partial_pressure", start_pressure=500, start_f_o2=0.21, start_f_he=0.0,
            target_pressure=2640, target_f_o2=0.21, target_f_he=0.0, cylinder_preset="2xLP85",
        )
        self.assertIn("<td><strong>Air (21%)</strong></td>", out["zero_he_air"])
        self.assertIn("Air (21%) @ 500 psi", out["zero_he_air"])
        self.assertIn(f"+{py_air['add_topup_air']:.0f} psi (to 2640 psi)", out["zero_he_air"])

        # Case 3: Residual EAN36 @ 2500 psi -> Target EAN32 @ 3000 psi -> 300 psi bleed-down
        py_bleed = p.calculate_gas_blender(
            mode="partial_pressure", start_pressure=2500, start_f_o2=0.36, start_f_he=0.0,
            target_pressure=3000, target_f_o2=0.32, target_f_he=0.0, cylinder_preset="AL80",
        )
        self.assertIn("EAN36 @ 2500 psi", out["partial_bleed_ean36_to_ean32"])
        self.assertIn(f"<td>{py_bleed['bleed_down_amount']:.0f} psi</td>", out["partial_bleed_ean36_to_ean32"])
        self.assertIn(f"<td>{py_bleed['usable_initial_pressure']:.0f} psi</td>", out["partial_bleed_ean36_to_ean32"])
        self.assertIn(f"+{py_bleed['add_topup_air']:.0f} psi (to 3000 psi)", out["partial_bleed_ean36_to_ean32"])

        # Case 4: Empty start (0 psi) -> Target EAN32 @ 3000 psi
        py_empty = p.calculate_gas_blender(
            mode="partial_pressure", start_pressure=0, start_f_o2=0.21, start_f_he=0.0,
            target_pressure=3000, target_f_o2=0.32, target_f_he=0.0, cylinder_preset="AL80",
        )
        self.assertIn("Empty (0 psi)", out["empty_start_to_ean32"])
        self.assertIn(f"+{py_empty['add_oxygen']:.0f} psi", out["empty_start_to_ean32"])
        self.assertIn(f"+{py_empty['add_topup_air']:.0f} psi", out["empty_start_to_ean32"])

        # Case 5: Default Trimix cascade (Tx 18/45 @ 500 psi -> Tx 21/35 @ 2640 psi)
        py_tx = p.calculate_gas_blender(
            mode="partial_pressure", start_pressure=500, start_f_o2=0.18, start_f_he=0.45,
            target_pressure=2640, target_f_o2=0.21, target_f_he=0.35, cylinder_preset="2xLP85",
        )
        self.assertIn("<td><strong>Tx 21/35</strong></td>", out["default_trimix_cascade"])
        self.assertIn(f"+{py_tx['add_helium']:.0f} psi", out["default_trimix_cascade"])
        self.assertIn(f"+{py_tx['add_oxygen']:.0f} psi", out["default_trimix_cascade"])
        self.assertIn(f"+{py_tx['add_topup_air']:.0f} psi", out["default_trimix_cascade"])

        # Case 6 & 7: Impossible Air top-up and invalid gas sum alerts
        self.assertIn("[BLEND IMPOSSIBLE]", out["impossible_air_topup"])
        self.assertIn("[INVALID GAS MIX]", out["invalid_sum_over_100"])

        # Case 8: Tab 4 Rock Bottom — Rule of Thirds governs, Rock Bottom governs (switch=0), and Sync from Plan
        py_rb_thirds = p.solve_rock_bottom(
            depth=180.0, bottom_time_min=25.0, cylinder_preset="2xLP85",
            fill_pressure_psi=2640.0, first_switch_depth=70.0, stressed_rmv_per_diver=1.00,
        )
        self.assertIn("[RULE OF THIRDS]", out["u4_thirds_governs"])
        self.assertIn(f"<strong>{py_rb_thirds['effective_turn_pressure_psi']:.0f} psi</strong>", out["u4_thirds_governs"])

        py_rb_gov = p.solve_rock_bottom(
            depth=130.0, bottom_time_min=20.0, cylinder_preset="AL80",
            fill_pressure_psi=3000.0, first_switch_depth=0.0, stressed_rmv_per_diver=1.00,
        )
        self.assertIn("ascent to 0ft", out["u4_switch_depth_zero"])
        self.assertNotIn("ascent to 70ft", out["u4_switch_depth_zero"])
        self.assertIn("[ROCK BOTTOM GOVERNS]", out["u4_switch_depth_zero"])
        self.assertIn("[ROCK BOTTOM EXCEEDS THIRDS]", out["u4_switch_depth_zero"])
        self.assertIn(f"<strong>{py_rb_gov['effective_turn_pressure_psi']:.0f} psi</strong>", out["u4_switch_depth_zero"])
        self.assertEqual(str(out["u4_synced_depth"]), "200")
        self.assertEqual(str(out["u4_synced_switch"]), "70")

        # Tab 5: Repetitive / Surface Interval CNS % decay (60% over 90 min -> 30.0%)
        self.assertIn("<td><strong>30.0%</strong></td>", out["u5_si_decay"])
        self.assertIn("<td>1.00x</td>", out["u5_si_decay"])

        # Case 9-12: Best Mix Gas Mode toggle (Nitrox/Air Only vs Trimix) parity with Python engine
        bm100 = out["bestmix_100_nitrox"]
        py_bm100 = p.calculate_best_mix_for_depth(100.0, max_po2_ata=1.40, max_end=100.0, allow_helium=False)
        self.assertEqual(bm100["nitroxPressed"], "true")
        self.assertEqual(bm100["trimixPressed"], "false")
        self.assertEqual(bm100["endLabel"], "Max END Alert Threshold")
        self.assertIn(f"<td><strong>{py_bm100['best_mix_name']}</strong></td>", bm100["html"])
        self.assertIn("<td>0%</td>", bm100["html"])
        self.assertIn("[GAS DENSITY CAUTION]", bm100["html"])

        bm130 = out["bestmix_130_nitrox"]
        py_bm130 = p.calculate_best_mix_for_depth(130.0, max_po2_ata=1.40, max_end=100.0, allow_helium=False)
        self.assertIn(f"<td><strong>{py_bm130['best_mix_name']}</strong></td>", bm130["html"])
        self.assertIn("[NARCOSIS WARNING]", bm130["html"])
        self.assertIn("[CRITICAL GAS DENSITY]", bm130["html"])

        bm200_no_he = out["bestmix_200_nitrox"]
        self.assertIn("[TRIMIX / SHALLOWER DEPTH REQUIRED]", bm200_no_he["html"])

        bm200_tx = out["bestmix_200_trimix"]
        py_bm200_tx = p.calculate_best_mix_for_depth(200.0, max_po2_ata=1.40, max_end=100.0, allow_helium=True)
        self.assertEqual(bm200_tx["trimixPressed"], "true")
        self.assertEqual(bm200_tx["endLabel"], "Target Max END")
        self.assertIn(f"<td><strong>{py_bm200_tx['best_mix_name']}</strong></td>", bm200_tx["html"])

    def test_dashboard_custom_cylinder_manager_and_unified_dropdowns(self) -> None:
        html = (PROJECT_ROOT / "dashboard.html").read_text(encoding="utf-8")
        # 1. Verify accessible modal and triggers in both Dive Planner and Diver Tools
        for token in [
            'id="btn-manage-cylinders-planner"',
            'id="btn-manage-cylinders-tools"',
            'id="cylinder-manager-modal"',
            'role="dialog"',
            'aria-modal="true"',
            'CUSTOM_CYLINDERS_STORAGE_KEY',
            'function populateAllCylinderDropdowns(',
            'function saveCustomCylinderFromModal(',
            'function deleteBrowserCustomCylinder(',
            'function applyImportedJsonPayload(',
            'data-default-cylinder="AL80"',
            'data-default-cylinder="2xLP85"',
        ]:
            self.assertIn(token, html, msg=f"Missing custom cylinder token in dashboard.html: {token}")

        # Verify hardcoded incomplete <option> lists were removed from Diver Tools cylinder selects
        for sel_id in ("u1-cylinder", "u3-cylinder", "u4-cylinder"):
            self.assertIn(f'<select id="{sel_id}"', html)
            sel_idx = html.index(f'<select id="{sel_id}"')
            sel_end = html.index("</select>", sel_idx)
            self.assertNotIn("<option", html[sel_idx:sel_end], msg=f"{sel_id} should be populated dynamically")

        # 2. Execute inline <script> in Node.js VM to verify dynamic dropdown sync, CRUD, parity, and Export/Import
        node_bin = shutil.which("node")
        self.assertIsNotNone(node_bin, msg="Node.js is required for client-side dashboard verification.")
        m = re.search(r"<script>(.*?)</script>", html, re.S)
        self.assertIsNotNone(m)
        script_src = m.group(1)

        harness = (
            """
            const vm = require('vm');
            function makeEl(extra = {}) {
              return Object.assign({
                value: '',
                innerHTML: '',
                textContent: '',
                style: {},
                attrs: {},
                children: [],
                classList: { toggle: () => {} },
                setAttribute(k, v) { this.attrs[k] = String(v); },
                getAttribute(k) { return this.attrs[k] !== undefined ? this.attrs[k] : null; },
                removeAttribute(k) { delete this.attrs[k]; },
                hasAttribute(k) { return Object.prototype.hasOwnProperty.call(this.attrs, k); },
                appendChild(ch) { this.children.push(ch); },
                focus() {},
              }, extra);
            }
            const storage = {};
            const elements = {
              'u1-depth': makeEl({ value: '130' }),
              'u1-fo2': makeEl({ value: '32' }),
              'u1-fhe': makeEl({ value: '0' }),
              'u1-cylinder': makeEl({ value: '', attrs: { 'data-default-cylinder': 'AL80' } }),
              'u1-max-po2': makeEl({ value: '1.40' }),
              'u1-max-end': makeEl({ value: '100' }),
              'u1-results-box': makeEl(),
              'u2-depth': makeEl({ value: '100' }),
              'u2-po2': makeEl({ value: '1.40' }),
              'u2-end': makeEl({ value: '100' }),
              'u2-results-box': makeEl(),
              'u3-cylinder': makeEl({ value: '', attrs: { 'data-default-cylinder': '2xLP85' } }),
              'u3-start-psi': makeEl({ value: '0' }),
              'u3-target-psi': makeEl({ value: '3442' }),
              'u3-start-fo2': makeEl({ value: '21' }),
              'u3-start-fhe': makeEl({ value: '0' }),
              'u3-target-fo2': makeEl({ value: '32' }),
              'u3-target-fhe': makeEl({ value: '0' }),
              'u3-results-box': makeEl(),
              'u4-depth': makeEl({ value: '150' }),
              'u4-cylinder': makeEl({ value: '', attrs: { 'data-default-cylinder': '2xLP85' } }),
              'u4-fill-pressure': makeEl({ value: '3442' }),
              'u4-switch-depth': makeEl({ value: '70' }),
              'u4-stressed-rmv': makeEl({ value: '1.00' }),
              'u4-divers': makeEl({ value: '2' }),
              'u4-problem-min': makeEl({ value: '1.0' }),
              'u4-ascent-rate': makeEl({ value: '30' }),
              'u4-results-box': makeEl(),
              'u5-start-cns': makeEl({ value: '45' }),
              'u4-si-min': makeEl({ value: '90' }),
              'u5-results-box': makeEl(),
              'gas-inventory-tbody': makeEl(),
              'cylinder-manager-modal': makeEl({ attrs: { hidden: '' } }),
              'cyl-modal-alert': makeEl(),
              'cyl-input-id': makeEl({ value: '' }),
              'cyl-input-name': makeEl({ value: '' }),
              'cyl-unit-imperial': makeEl(),
              'cyl-unit-metric': makeEl(),
              'cyl-inputs-imperial': makeEl(),
              'cyl-inputs-metric': makeEl(),
              'cyl-input-cuft': makeEl({ value: '130' }),
              'cyl-input-psi': makeEl({ value: '3442' }),
              'cyl-input-liters': makeEl({ value: '15.0' }),
              'cyl-input-bar': makeEl({ value: '232' }),
              'cyl-conversion-preview': makeEl(),
              'custom-cylinders-tbody': makeEl(),
              'preset-select': makeEl(),
              'input-profile-name': makeEl({ value: 'HP130 Test Plan' }),
              'profile-save-status': makeEl(),
              'input-depth': makeEl({ value: '150' }),
              'input-time': makeEl({ value: '20' }),
              'input-gf-low': makeEl({ value: '30' }),
              'input-gf-high': makeEl({ value: '85' }),
              'input-comp1': makeEl({ value: '1b' }),
              'input-o2-narc': makeEl({ value: 'true' }),
              'input-sp-bottom': makeEl({ value: '1.20' }),
              'input-sp-deco': makeEl({ value: '1.30' }),
              'input-sp-units': makeEl({ value: 'ATA' }),
              'input-stop-size': makeEl({ value: '10' }),
              'input-last-oc-stop': makeEl({ value: '10' }),
              'input-last-ccr-stop': makeEl({ value: '10' }),
              'input-min-stop-sec': makeEl({ value: '60' }),
              'input-rmv-bottom': makeEl({ value: '0.75' }),
              'input-rmv-deco': makeEl({ value: '0.60' }),
              'input-rate-desc': makeEl({ value: '60' }),
              'input-rate-asc': makeEl({ value: '30' }),
              'input-rate-deco': makeEl({ value: '30' }),
              'input-rate-surf': makeEl({ value: '10' }),
              'input-elevation': makeEl({ value: '0' }),
              'mode-btn-oc': makeEl(),
              'mode-btn-ccr': makeEl(),
              'unit-btn-feet': makeEl(),
              'unit-btn-meters': makeEl(),
              'bailout-view-toggle': makeEl(),
            };
            const sandbox = {
              console,
              Math,
              Number,
              String,
              Boolean,
              Array,
              Object,
              Set,
              JSON,
              RegExp,
              Date,
              setTimeout: () => {},
              localStorage: {
                getItem: k => (Object.prototype.hasOwnProperty.call(storage, k) ? storage[k] : null),
                setItem: (k, v) => { storage[k] = String(v); },
                removeItem: k => { delete storage[k]; },
              },
              window: {
                addEventListener: () => {},
                matchMedia: () => ({ matches: false, addEventListener: () => {} }),
              },
              document: {
                documentElement: { setAttribute: () => {} },
                getElementById: id => elements[id] || null,
                querySelectorAll: () => [],
                addEventListener: () => {},
                createElement: () => makeEl(),
              },
            };
            vm.createContext(sandbox);
            vm.runInContext("""
            + json.dumps(script_src)
            + """, sandbox);
            // Stub heavy chart/table renderers not needed for cylinder logic verification
            sandbox.recomputeDashboard = () => {};
            sandbox.loadBenchmarkPreset = () => {};

            // 1. Initial populate should expose all 14 built-in cylinders in u1, u3, u4, and Dive Planner
            sandbox.populateAllCylinderDropdowns();
            const initU1Count = (elements['u1-cylinder'].innerHTML.match(/<option /g) || []).length;
            const initU3Count = (elements['u3-cylinder'].innerHTML.match(/<option /g) || []).length;
            const initU4Count = (elements['u4-cylinder'].innerHTML.match(/<option /g) || []).length;
            const initPlannerHtml = elements['gas-inventory-tbody'].children.map(c => c.innerHTML).join('');

            // 2. Reject invalid / XSS ID and built-in collision
            elements['cyl-input-id'].value = '<script>x</script>';
            elements['cyl-input-name'].value = 'Bad';
            const badIdOk = sandbox.saveCustomCylinderFromModal();

            elements['cyl-input-id'].value = 'AL80';
            elements['cyl-input-name'].value = 'Overwrite Builtin';
            const builtinCollisionOk = sandbox.saveCustomCylinderFromModal();

            // 3. Save custom Imperial cylinder HP130 (130 cuft @ 3442 psi)
            sandbox.setCylinderModalUnitMode('imperial');
            elements['cyl-input-id'].value = 'HP130';
            elements['cyl-input-name'].value = 'High Pressure Steel 130';
            elements['cyl-input-cuft'].value = '130';
            elements['cyl-input-psi'].value = '3442';
            const savedHp130 = sandbox.saveCustomCylinderFromModal();
            const hp130Spec = sandbox.getCylinderSpec('HP130');
            const plannerAfterSave = elements['gas-inventory-tbody'].children.map(c => c.innerHTML).join('');
            const u1AfterSave = elements['u1-cylinder'].innerHTML;
            const u3AfterSave = elements['u3-cylinder'].innerHTML;
            const u4AfterSave = elements['u4-cylinder'].innerHTML;

            // 4. Run Gas Blender and Rock Bottom with custom HP130
            elements['u3-cylinder'].value = 'HP130';
            sandbox.runUtilityBlender();
            const u3BlendHtml = elements['u3-results-box'].innerHTML;

            elements['u4-cylinder'].value = 'HP130';
            elements['u4-fill-pressure'].value = '3442';
            sandbox.runUtilityDensityAndRockBottom();
            const u4RbHtml = elements['u4-results-box'].innerHTML;

            // 5. Export -> Clear Local Data -> Import round-trip
            const exported = sandbox.buildExportPayload();
            sandbox.clearAllLocalData();
            const afterClearHasHp130 = Object.prototype.hasOwnProperty.call(sandbox.getAllCylinders(), 'HP130');
            const importSummary = sandbox.applyImportedJsonPayload(exported);
            const afterImportHasHp130 = Object.prototype.hasOwnProperty.call(sandbox.getAllCylinders(), 'HP130');

            // 6. Delete custom cylinder cleanly
            const deletedHp130 = sandbox.deleteBrowserCustomCylinder('HP130');
            const afterDeleteHasHp130 = Object.prototype.hasOwnProperty.call(sandbox.getAllCylinders(), 'HP130');

            console.log(JSON.stringify({
              initU1Count,
              initU3Count,
              initU4Count,
              initPlannerHasD12: initPlannerHtml.includes('value="D12_232"'),
              badIdOk,
              builtinCollisionOk,
              savedHp130,
              hp130Spec,
              inPlanner: plannerAfterSave.includes('value="HP130"'),
              inU1: u1AfterSave.includes('value="HP130"'),
              inU3: u3AfterSave.includes('value="HP130"'),
              inU4: u4AfterSave.includes('value="HP130"'),
              u3BlendHtml,
              u4RbHtml,
              exportedHasHp130: Boolean(exported.custom_cylinders && exported.custom_cylinders.HP130),
              afterClearHasHp130,
              importSummary,
              afterImportHasHp130,
              deletedHp130,
              afterDeleteHasHp130,
            }));
            """
        )

        proc = subprocess.run(
            [node_bin],
            input=harness,
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )
        self.assertEqual(proc.returncode, 0, msg=f"Node execution failed: {proc.stderr}")
        out = json.loads(proc.stdout.strip())

        # All 4 selectors dynamically expose all 14 built-in presets
        self.assertEqual(out["initU1Count"], 14)
        self.assertEqual(out["initU3Count"], 14)
        self.assertEqual(out["initU4Count"], 14)
        self.assertTrue(out["initPlannerHasD12"])

        # Validation & built-in protection
        self.assertFalse(out["badIdOk"])
        self.assertFalse(out["builtinCollisionOk"])
        self.assertTrue(out["savedHp130"])

        # Exact JS <-> Python Virial Z-factor conversion parity for HP130
        py_spec = p.build_cylinder_spec(name="High Pressure Steel 130", rated_cuft=130.0, rated_psi=3442.0)
        self.assertEqual(out["hp130Spec"]["rated_cuft"], py_spec["rated_cuft"])
        self.assertEqual(out["hp130Spec"]["rated_psi"], py_spec["rated_psi"])
        self.assertEqual(out["hp130Spec"]["rated_bar"], py_spec["rated_bar"])
        self.assertAlmostEqual(out["hp130Spec"]["water_liters"], py_spec["water_liters"], delta=0.02)

        # Custom HP130 appears in Dive Planner AND all 3 Diver Tools dropdowns
        self.assertTrue(out["inPlanner"])
        self.assertTrue(out["inU1"])
        self.assertTrue(out["inU3"])
        self.assertTrue(out["inU4"])
        self.assertIn("130.0 cuft", out["u3BlendHtml"])
        self.assertIn("Deliverable Capacity (HP130)", out["u3BlendHtml"])
        self.assertIn("HP130", out["u4RbHtml"])

        # Export -> Clear Local Data -> Import -> Delete lifecycle
        self.assertTrue(out["exportedHasHp130"])
        self.assertFalse(out["afterClearHasHp130"])
        self.assertEqual(out["importSummary"]["importedCylinders"], 1)
        self.assertTrue(out["afterImportHasHp130"])
        self.assertTrue(out["deletedHp130"])
        self.assertFalse(out["afterDeleteHasHp130"])

    def test_dashboard_storage_guard_parity_and_sanitization(self) -> None:
        html = (PROJECT_ROOT / "dashboard.html").read_text(encoding="utf-8")
        self.assertIn("#chart-hover-tooltip,", html)
        self.assertIn(".chart-tooltip,", html)
        self.assertIn("reader.onerror", html)

        node_bin = shutil.which("node")
        self.assertIsNotNone(node_bin, msg="Node.js is required for client-side dashboard verification.")
        m = re.search(r"<script>(.*?)</script>", html, re.S)
        self.assertIsNotNone(m)
        script_src = m.group(1)

        # Compute Python reference for SYNTH-ALTITUDE-METRIC-40M and SYNTH-CCR-BAILOUT-250FT
        profiles_payload = json.loads((PROJECT_ROOT / "assets" / "synthetic_dive_profiles.json").read_text(encoding="utf-8"))
        alt_profile = next(x for x in profiles_payload["profiles"] if x["profile_id"] == "SYNTH-ALTITUDE-METRIC-40M")
        py_alt = p.plan_dive(p.config_from_dict(alt_profile["config"]))["primary_plan"]["summary"]

        harness = (
            """
            const vm = require('vm');
            const SCRIPT = __SCRIPT_SRC__;

            function makeEl(extra = {}) {
              return Object.assign({
                value: '',
                innerHTML: '',
                textContent: '',
                style: {},
                attrs: {},
                children: [],
                classList: { toggle: () => {} },
                setAttribute(k, v) { this.attrs[k] = String(v); },
                getAttribute(k) { return this.attrs[k] !== undefined ? this.attrs[k] : null; },
                removeAttribute(k) { delete this.attrs[k]; },
                hasAttribute(k) { return Object.prototype.hasOwnProperty.call(this.attrs, k); },
                appendChild(ch) { this.children.push(ch); },
                focus() {},
              }, extra);
            }

            // 1. Strict localStorage SecurityError must NOT crash script init
            const deniedCtx = {
              console, Math, Number, String, Boolean, Array, Object, Set, JSON, RegExp, Date,
              Infinity, NaN, isNaN, isFinite,
              setTimeout: () => {},
              localStorage: {
                getItem: () => { throw new Error('SecurityError: Access is denied'); },
                setItem: () => { throw new Error('QuotaExceededError'); },
                removeItem: () => { throw new Error('SecurityError'); },
              },
              window: { addEventListener: () => {}, matchMedia: () => ({ matches: false, addEventListener: () => {} }) },
              document: {
                documentElement: { setAttribute: () => {} },
                getElementById: () => null,
                querySelectorAll: () => [],
                addEventListener: () => {},
              },
            };
            vm.createContext(deniedCtx);
            vm.runInContext(SCRIPT, deniedCtx);
            const storageInitOk = vm.runInContext('currentThemeMode', deniedCtx) === 'light';
            const saveFailedGracefully = deniedCtx.saveCustomProfiles([]) === false;

            // 2. Full interactive VM for Python-vs-JS parity, metric UI conversion, shallow surfacing, and sanitization
            const storage = {};
            const lblDepth = [makeEl({ textContent: 'ft' })];
            const lblRmv = [makeEl({ textContent: 'cuft/min' })];
            const lblRate = [makeEl({ textContent: 'fpm' })];
            const lblPress = [makeEl({ textContent: 'psi' })];
            const elements = {
              'input-profile-name': makeEl({ value: '' }),
              'input-depth': makeEl({ value: '180' }),
              'input-time': makeEl({ value: '25' }),
              'input-gf-low': makeEl({ value: '30' }),
              'input-gf-high': makeEl({ value: '85' }),
              'input-comp1': makeEl({ value: '1b' }),
              'input-o2-narc': makeEl({ value: 'true' }),
              'input-sp-bottom': makeEl({ value: '1.20' }),
              'input-sp-deco': makeEl({ value: '1.30' }),
              'input-sp-units': makeEl({ value: 'ATA' }),
              'input-stop-size': makeEl({ value: '10' }),
              'input-last-oc-stop': makeEl({ value: '10' }),
              'input-last-ccr-stop': makeEl({ value: '10' }),
              'input-min-stop-sec': makeEl({ value: '60' }),
              'input-rmv-bottom': makeEl({ value: '0.75' }),
              'input-rmv-deco': makeEl({ value: '0.60' }),
              'input-rate-desc': makeEl({ value: '60' }),
              'input-rate-asc': makeEl({ value: '30' }),
              'input-rate-deco': makeEl({ value: '30' }),
              'input-rate-surf': makeEl({ value: '10' }),
              'input-elevation': makeEl({ value: '0' }),
              'mode-btn-oc': makeEl(),
              'mode-btn-ccr': makeEl(),
              'unit-btn-feet': makeEl(),
              'unit-btn-meters': makeEl(),
              'bailout-view-toggle': makeEl(),
              'gas-inventory-tbody': makeEl(),
              'u1-depth': makeEl({ value: '130' }),
              'u1-fo2': makeEl({ value: '32' }),
              'u1-fhe': makeEl({ value: '0' }),
              'u1-cylinder': makeEl({ value: 'AL80' }),
              'u1-max-po2': makeEl({ value: '1.40' }),
              'u1-max-end': makeEl({ value: '100' }),
              'u1-results-box': makeEl(),
              'u2-depth': makeEl({ value: '200' }),
              'u2-po2': makeEl({ value: '1.40' }),
              'u2-end': makeEl({ value: '100' }),
              'u2-results-box': makeEl(),
              'u3-cylinder': makeEl({ value: '2xLP85' }),
              'u3-start-psi': makeEl({ value: '500' }),
              'u3-target-psi': makeEl({ value: '2640' }),
              'u3-start-fo2': makeEl({ value: '18' }),
              'u3-start-fhe': makeEl({ value: '45' }),
              'u3-target-fo2': makeEl({ value: '21' }),
              'u3-target-fhe': makeEl({ value: '35' }),
              'u3-results-box': makeEl(),
              'u4-depth': makeEl({ value: '180' }),
              'u4-cylinder': makeEl({ value: '2xLP85' }),
              'u4-fill-pressure': makeEl({ value: '2640' }),
              'u4-switch-depth': makeEl({ value: '70' }),
              'u4-stressed-rmv': makeEl({ value: '1.00' }),
              'u4-divers': makeEl({ value: '2' }),
              'u4-problem-min': makeEl({ value: '1.0' }),
              'u4-ascent-rate': makeEl({ value: '30' }),
              'u4-results-box': makeEl(),
              'u5-start-cns': makeEl({ value: '45' }),
              'u4-si-min': makeEl({ value: '90' }),
              'u5-results-box': makeEl(),
            };
            const ctx = {
              console, Math, Number, String, Boolean, Array, Object, Set, JSON, RegExp, Date,
              Infinity, NaN, isNaN, isFinite,
              setTimeout: () => {},
              localStorage: {
                getItem: k => (Object.prototype.hasOwnProperty.call(storage, k) ? storage[k] : null),
                setItem: (k, v) => { storage[k] = String(v); },
                removeItem: k => { delete storage[k]; },
              },
              window: { addEventListener: () => {}, matchMedia: () => ({ matches: false, addEventListener: () => {} }) },
              document: {
                documentElement: { setAttribute: () => {} },
                getElementById: id => elements[id] || null,
                querySelectorAll: sel => {
                  if (sel === '.unit-depth-lbl') return lblDepth;
                  if (sel === '.unit-rmv-lbl') return lblRmv;
                  if (sel === '.unit-rate-lbl') return lblRate;
                  if (sel === '.unit-pressure-lbl') return lblPress;
                  return [];
                },
                addEventListener: () => {},
                createElement: () => makeEl(),
              },
            };
            vm.createContext(ctx);
            vm.runInContext(SCRIPT, ctx);
            ctx.recomputeDashboard = () => {};

            // 2A. Load SYNTH-ALTITUDE-METRIC-40M: check freshwater + exact CNS parity + metric tool conversion
            ctx.loadBenchmarkPreset('SYNTH-ALTITUDE-METRIC-40M');
            const altCfg = ctx.readCurrentConfig();
            const altPlan = ctx.executeSingleSchedule(altCfg, 'OC');
            const metricToolsState = {
              u1Depth: Number(elements['u1-depth'].value),
              u1MaxEnd: Number(elements['u1-max-end'].value),
              u2Depth: Number(elements['u2-depth'].value),
              u2End: Number(elements['u2-end'].value),
              u3Target: Number(elements['u3-target-psi'].value),
              u4Depth: Number(elements['u4-depth'].value),
              u4Fill: Number(elements['u4-fill-pressure'].value),
              u4Rmv: Number(elements['u4-stressed-rmv'].value),
              lblPress: lblPress[0].textContent,
              lblRmv: lblRmv[0].textContent,
              u3Html: elements['u3-results-box'].innerHTML,
            };

            // 2B. Load SYNTH-CCR-BAILOUT-250FT: check CCR vs BAILOUT cylinder logistics separation
            ctx.loadBenchmarkPreset('SYNTH-CCR-BAILOUT-250FT');
            const ccrCfg = ctx.readCurrentConfig();
            const ccrPrimary = ctx.executeSingleSchedule(ccrCfg, 'CCR');
            const ccrBailout = ctx.executeSingleSchedule(ccrCfg, 'BAILOUT');

            // 2C. Shallow deco-requiring dive surfaces cleanly to 0 ft
            const shallowPlan = ctx.executeSingleSchedule({
              diveMode: 'OC', depthUnits: 'feet', volumeUnits: 'cuft', waterType: 'salt',
              depth: 8, bottomTime: 60, gfLow: 1, gfHigh: 1, comp1: '1b', o2Narcotic: true,
              spBottom: 1.2, spDeco: 1.3, spUnits: 'ATA', stopSize: 10, lastOcStop: 10, lastCcrStop: 10,
              minStopSec: 60, bottomRmv: 0.75, decoRmv: 0.60, descentRate: 60, ascentRate: 30,
              decoAscentRate: 30, surfaceAscentRate: 10, elevationFt: 15000,
              gases: [{ name: 'Air (21%)', f_o2: 0.21, f_he: 0.0, role: 'bottom', max_po2: 1.4, switch_depth: null, cylinder_preset: 'AL80', start_pressure_psi: 3000, enabled: true }],
            }, 'OC');

            // 2D. Client validation: gfLow > gfHigh clamped, elevation > 15000 clamped (no NaN), negative setpoint clamped
            elements['input-gf-low'].value = '90';
            elements['input-gf-high'].value = '50';
            elements['input-elevation'].value = '200000';
            elements['input-sp-bottom'].value = '-5';
            const clampedCfg = ctx.readCurrentConfig();
            const clampedPlan = ctx.executeSingleSchedule(clampedCfg, 'OC');

            // 2E. Strict import & localStorage sanitization (reject booleans/strings)
            const boolCyl = ctx.deriveCylinderSpec('BoolTank', { rated_cuft: true, rated_psi: 3000 });
            const badStrBoolCfg = ctx.sanitizeImportedConfig({
              dive_mode: 'OC', o2_narcotic: 'false', segments: [{ depth: 100, time_min: 20 }],
            });
            const boolGfAndEmptySw = ctx.sanitizeImportedConfig({
              dive_mode: 'OC', gf_low: true, segments: [{ depth: 100, time_min: 20 }],
              oc_gases: [
                { name: 'EAN32', f_o2: 0.32, f_he: 0.0, switch_depth: '', enabled: true },
                { name: 'BadGas', f_o2: 0.50, f_he: 0.0, enabled: 'false' },
              ],
            });
            storage['zhl16c-custom-profiles'] = JSON.stringify([
              { profile_id: 'bad1', config: { dive_mode: 'OC', o2_narcotic: 'false', segments: [{ depth: 100, time_min: 20 }] } },
              { profile_id: 'good1', title: 'Good', config: { dive_mode: 'OC', segments: [{ depth: 100, time_min: 20 }] } },
            ]);
            const sanitizedStoredProfiles = ctx.getCustomProfiles();

            // 2F. selectBestDecoGas treats switch_depth=0 as auto-MOD (matches Python)
            const autoSwGas = ctx.selectBestDecoGas(
              10,
              [{ name: 'O2 100%', f_o2: 1.0, f_he: 0.0, role: 'deco', max_po2: 1.6, switch_depth: 0, enabled: true }],
              { name: 'Air', f_o2: 0.21, f_he: 0.0, role: 'bottom', max_po2: 1.4, enabled: true },
              1.01325, 1.01325 / 33.0, 10
            );

            // 2G. Undersized tankMaxD=0 must NOT fall back to modWork; shallow MOD still works on full tank
            ctx.loadBenchmarkPreset('SYNTH-OC-TRIMIX-200FT');
            elements['input-rmv-bottom'].value = '1.5';
            elements['u1-depth'].value = '60';
            elements['u1-fo2'].value = '32';
            elements['u1-fhe'].value = '0';
            elements['u1-cylinder'].value = '3L_200';
            elements['u1-max-po2'].value = '1.40';
            elements['u1-max-end'].value = '100';
            ctx.runUtilityModAndMaxDepth();
            const u1TinyTankHtml = elements['u1-results-box'].innerHTML;

            elements['input-rmv-bottom'].value = '0.75';
            elements['u1-fo2'].value = '100';
            elements['u1-fhe'].value = '0';
            elements['u1-cylinder'].value = 'AL80';
            elements['u1-max-po2'].value = '1.20';
            ctx.runUtilityModAndMaxDepth();
            const u1ShallowModHtml = elements['u1-results-box'].innerHTML;

            // 2H. Switching OC -> CCR or clicking Auto Best Gas in CCR retains bottom bailout gas in cylinder_logistics
            ctx.loadBenchmarkPreset('SYNTH-OC-TRIMIX-200FT');
            ctx.setDiveMode('CCR');
            const switchedBailout = ctx.executeSingleSchedule(ctx.readCurrentConfig(), 'BAILOUT');
            ctx.autoSelectBestGasAndPlan();
            const autoCcrCfg = ctx.readCurrentConfig();
            const autoCcrBailout = ctx.executeSingleSchedule(autoCcrCfg, 'BAILOUT');

            process.stdout.write(JSON.stringify({
              storageInitOk,
              saveFailedGracefully,
              altWaterType: altCfg.waterType,
              altSummary: altPlan.summary,
              metricToolsState,
              ccrPrimaryCylCount: ccrPrimary.cylinder_logistics.length,
              ccrBailoutCylCount: ccrBailout.cylinder_logistics.length,
              ccrBailoutIncludesDiluent: ccrBailout.cylinder_logistics.some(c => c.role === 'diluent'),
              shallowFinalDepth: shallowPlan.steps[shallowPlan.steps.length - 1].depth,
              clampedGfLow: clampedCfg.gfLow,
              clampedGfHigh: clampedCfg.gfHigh,
              clampedElev: clampedCfg.elevationFt,
              clampedSpBottom: clampedCfg.spBottom,
              clampedSurfGfFinite: Number.isFinite(clampedPlan.summary.surfacing_gf_pct),
              boolCylHasError: Boolean(boolCyl && boolCyl.error),
              badStrBoolCfg,
              boolGfAndEmptySw,
              sanitizedStoredIds: sanitizedStoredProfiles.map(x => x.profile_id),
              autoSwGasName: autoSwGas.name,
              u1TinyTankHtml,
              u1ShallowModHtml,
              switchedBailoutBottomCyl: switchedBailout.cylinder_logistics.find(c => c.gas_name === 'Tx 18/45') || null,
              autoCcrHasDiluent: autoCcrCfg.gases.some(g => g.role === 'diluent'),
              autoCcrBailoutBottomUsed: autoCcrBailout.cylinder_logistics[0] ? autoCcrBailout.cylinder_logistics[0].volume_consumed : 0,
            }));
            """.replace("__SCRIPT_SRC__", json.dumps(script_src))
        )

        proc = subprocess.run(
            [node_bin],
            input=harness,
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )
        self.assertEqual(proc.returncode, 0, msg=f"Node verification failed: {proc.stderr}")
        out = json.loads(proc.stdout)

        # Finding #7: localStorage SecurityError / QuotaExceededError graceful fallback
        self.assertTrue(out["storageInitOk"])
        self.assertTrue(out["saveFailedGracefully"])

        # Finding #8: Python-vs-JS parity on SYNTH-ALTITUDE-METRIC-40M (freshwater + exact CNS)
        self.assertEqual(out["altWaterType"], "fresh")
        self.assertAlmostEqual(out["altSummary"]["final_cns_pct"], py_alt["final_cns_pct"], delta=0.15)
        self.assertAlmostEqual(out["altSummary"]["final_otu"], py_alt["final_otu"], delta=0.15)
        self.assertAlmostEqual(out["altSummary"]["max_density_g_l"], py_alt["max_density_g_l"], delta=0.05)
        self.assertAlmostEqual(out["altSummary"]["total_deco_min"], py_alt["total_deco_min"], delta=0.1)

        # Finding #8: Metric preset converts Diver Tools & unit labels cleanly
        mt = out["metricToolsState"]
        self.assertLess(mt["u1Depth"], 60)
        self.assertLess(mt["u1MaxEnd"], 40)
        self.assertLess(mt["u2Depth"], 80)
        self.assertLess(mt["u2End"], 40)
        self.assertLess(mt["u3Target"], 250)
        self.assertLess(mt["u4Depth"], 80)
        self.assertLess(mt["u4Fill"], 250)
        self.assertEqual(mt["u4Rmv"], 28.0)
        self.assertEqual(mt["lblPress"], "bar")
        self.assertEqual(mt["lblRmv"], "L/min")
        self.assertIn("bar", mt["u3Html"])

        # Finding #8: CCR vs BAILOUT cylinder logistics separation & switch_depth=0 auto-MOD
        self.assertEqual(out["ccrPrimaryCylCount"], 1)
        self.assertEqual(out["ccrBailoutCylCount"], 4)
        self.assertFalse(out["ccrBailoutIncludesDiluent"])
        self.assertEqual(out["autoSwGasName"], "O2 100%")

        # Finding #4 (JS): shallow dive surfaces cleanly
        self.assertEqual(out["shallowFinalDepth"], 0.0)

        # Finding #9: Client clamping & strict sanitization
        self.assertEqual(out["clampedGfLow"], 50)
        self.assertEqual(out["clampedGfHigh"], 50)
        self.assertEqual(out["clampedElev"], 15000)
        self.assertEqual(out["clampedSpBottom"], 0.4)
        self.assertTrue(out["clampedSurfGfFinite"])
        self.assertTrue(out["boolCylHasError"])
        self.assertIsNone(out["badStrBoolCfg"])
        self.assertEqual(out["boolGfAndEmptySw"]["gf_low"], 30)
        self.assertEqual(len(out["boolGfAndEmptySw"]["oc_gases"]), 1)
        self.assertIsNone(out["boolGfAndEmptySw"]["oc_gases"][0]["switch_depth"])
        self.assertEqual(out["sanitizedStoredIds"], ["good1"])

        # Regression: undersized tankMaxD=0 enforces 0.0 ft max safe depth; shallow MOD on full tank stays 6.6 ft
        self.assertIn("<td><strong>0.0 ft</strong></td>", out["u1TinyTankHtml"])
        self.assertIn("<td><strong>6.6 ft</strong></td>", out["u1ShallowModHtml"])

        # Regression: OC->CCR switch and CCR Auto Best Gas preserve bottom bailout cylinder logistics
        self.assertIsNotNone(out["switchedBailoutBottomCyl"])
        self.assertGreater(out["switchedBailoutBottomCyl"]["volume_consumed"], 0.0)
        self.assertTrue(out["autoCcrHasDiluent"])
        self.assertGreater(out["autoCcrBailoutBottomUsed"], 0.0)

    def test_dashboard_p1_p2_client_state_and_storage_failure_hardening(self) -> None:
        html = (PROJECT_ROOT / "dashboard.html").read_text(encoding="utf-8")
        node_bin = shutil.which("node")
        self.assertIsNotNone(node_bin, msg="Node.js is required for client-side dashboard verification.")
        m = re.search(r"<script>(.*?)</script>", html, re.S)
        self.assertIsNotNone(m)
        script_src = m.group(1)

        harness = (
            """
            const vm = require('vm');
            const SCRIPT = __SCRIPT_SRC__;
            function makeEl(extra = {}) {
              return Object.assign({
                value: '',
                innerHTML: '',
                textContent: '',
                style: {},
                attrs: {},
                children: [],
                classList: {
                  set: new Set(),
                  toggle(cls, on) { if (on) this.set.add(cls); else this.set.delete(cls); },
                },
                setAttribute(k, v) { this.attrs[k] = String(v); },
                getAttribute(k) { return this.attrs[k] !== undefined ? this.attrs[k] : null; },
                removeAttribute(k) { delete this.attrs[k]; },
                hasAttribute(k) { return Object.prototype.hasOwnProperty.call(this.attrs, k); },
                appendChild(ch) { this.children.push(ch); },
                focus() {},
              }, extra);
            }

            // 1. Storage write failure in custom cylinder modal & JSON import must fail closed
            const denyEls = {
              'cyl-input-id': makeEl({ value: 'HP130' }),
              'cyl-input-name': makeEl({ value: 'HP130' }),
              'cyl-input-cuft': makeEl({ value: '130' }),
              'cyl-input-psi': makeEl({ value: '3442' }),
              'cyl-modal-alert': makeEl(),
              'profile-save-status': makeEl(),
            };
            const denyCtx = {
              console, Math, Number, String, Boolean, Array, Object, Set, JSON, RegExp, Date,
              Infinity, NaN, isNaN, isFinite,
              setTimeout: () => {},
              localStorage: {
                getItem: () => null,
                setItem: () => { throw new Error('QuotaExceededError'); },
                removeItem: () => {},
              },
              window: { addEventListener: () => {}, matchMedia: () => ({ matches: false, addEventListener: () => {} }) },
              document: {
                documentElement: { setAttribute: () => {} },
                getElementById: id => denyEls[id] || null,
                querySelectorAll: () => [],
                addEventListener: () => {},
              },
            };
            vm.createContext(denyCtx);
            vm.runInContext(SCRIPT, denyCtx);
            const saveDenied = denyCtx.saveCustomCylinderFromModal();
            const denyAlertHtml = denyEls['cyl-modal-alert'].innerHTML;
            const denyInputKept = denyEls['cyl-input-id'].value;
            const importDenied = denyCtx.applyImportedJsonPayload({
              custom_cylinders: { HP130: { name: 'HP130', rated_cuft: 130, rated_psi: 3442 } },
              profiles: [{ profile_id: 'p1', title: 'P1', config: { dive_mode: 'OC', segments: [{ depth: 100, time_min: 20 }] } }],
            });

            // 2. Interactive state tests: theme normalization, gas clamping, scheduleView sync, CCR/OC export, GAS_CRITICAL
            const storage = { 'theme-preference': 'invalid-theme-value' };
            const elements = {
              'theme-btn-light': makeEl(),
              'theme-btn-dark': makeEl(),
              'theme-btn-system': makeEl(),
              'mode-btn-oc': makeEl(),
              'mode-btn-ccr': makeEl(),
              'view-btn-ccr': makeEl(),
              'view-btn-bailout': makeEl(),
              'bailout-view-toggle': makeEl(),
              'unit-btn-feet': makeEl(),
              'unit-btn-meters': makeEl(),
              'gas-inventory-tbody': makeEl(),
              'input-profile-name': makeEl({ value: 'Test' }),
              'input-depth': makeEl({ value: '200' }),
              'input-time': makeEl({ value: '25' }),
              'input-gf-low': makeEl({ value: '30' }),
              'input-gf-high': makeEl({ value: '85' }),
              'input-comp1': makeEl({ value: '1b' }),
              'input-o2-narc': makeEl({ value: 'true' }),
              'input-sp-bottom': makeEl({ value: '1.20' }),
              'input-sp-deco': makeEl({ value: '1.30' }),
              'input-sp-units': makeEl({ value: 'ATA' }),
              'input-stop-size': makeEl({ value: '10' }),
              'input-last-oc-stop': makeEl({ value: '10' }),
              'input-last-ccr-stop': makeEl({ value: '10' }),
              'input-min-stop-sec': makeEl({ value: '60' }),
              'input-rmv-bottom': makeEl({ value: '0.75' }),
              'input-rmv-deco': makeEl({ value: '0.60' }),
              'input-rate-desc': makeEl({ value: '60' }),
              'input-rate-asc': makeEl({ value: '30' }),
              'input-rate-deco': makeEl({ value: '30' }),
              'input-rate-surf': makeEl({ value: '10' }),
              'input-elevation': makeEl({ value: '0' }),
              'cyl-modal-alert': makeEl(),
              'profile-save-status': makeEl(),
              'custom-cylinders-tbody': makeEl(),
              'cyl-input-id': makeEl({ value: 'HP130' }),
              'cyl-input-name': makeEl({ value: 'HP130' }),
              'cyl-input-cuft': makeEl({ value: '130' }),
              'cyl-input-psi': makeEl({ value: '3442' }),
            };
            let appliedThemeAttr = '';
            const ctx = {
              console, Math, Number, String, Boolean, Array, Object, Set, JSON, RegExp, Date,
              Infinity, NaN, isNaN, isFinite,
              setTimeout: () => {},
              localStorage: {
                getItem: k => (Object.prototype.hasOwnProperty.call(storage, k) ? storage[k] : null),
                setItem: (k, v) => { storage[k] = String(v); },
                removeItem: k => { delete storage[k]; },
              },
              window: { addEventListener: () => {}, matchMedia: () => ({ matches: false, addEventListener: () => {} }) },
              document: {
                documentElement: { setAttribute: (k, v) => { if (k === 'data-theme') appliedThemeAttr = v; } },
                getElementById: id => elements[id] || null,
                querySelectorAll: () => [],
                addEventListener: () => {},
                createElement: () => makeEl(),
              },
            };
            vm.createContext(ctx);
            vm.runInContext(SCRIPT, ctx);
            ctx.recomputeDashboard = () => {};
            ctx.runAllUtilities = () => {};

            // 2A. Corrupted theme-preference normalizes to light with active button
            ctx.applyEffectiveTheme(vm.runInContext('currentThemeMode', ctx));
            const themeLightPressed = elements['theme-btn-light'].attrs['aria-pressed'];

            // 2B. updateGasFraction clamps O2 >= 1% and O2+He <= 100%; updateGasField clamps negative switch_depth
            ctx.updateGasFraction(0, 'f_o2', '0');
            const clampedO2 = vm.runInContext('appState.gases[0].f_o2', ctx);
            ctx.updateGasFraction(0, 'f_he', '100');
            const sumAfter100He = vm.runInContext('appState.gases[0].f_o2 + appState.gases[0].f_he', ctx);
            ctx.updateGasField(0, 'switch_depth', -15);
            const clampedSw = vm.runInContext('appState.gases[0].switch_depth', ctx);

            // 2C. CCR -> Bailout -> OC resets #view-btn-ccr / #view-btn-bailout aria-pressed
            ctx.loadBenchmarkPreset('SYNTH-CCR-BAILOUT-250FT');
            ctx.setScheduleView('bailout');
            const boPressedBefore = elements['view-btn-bailout'].attrs['aria-pressed'];
            ctx.setDiveMode('OC');
            const ccrPressedAfterOc = elements['view-btn-ccr'].attrs['aria-pressed'];
            const boPressedAfterOc = elements['view-btn-bailout'].attrs['aria-pressed'];

            // 2D. OC->CCR and CCR->OC buildConfigObjectFromCurrentUi produce schema-valid roles
            ctx.loadBenchmarkPreset('SYNTH-OC-TRIMIX-200FT');
            ctx.setDiveMode('CCR');
            const exportedCcrCfg = ctx.buildConfigObjectFromCurrentUi();
            ctx.loadBenchmarkPreset('SYNTH-CCR-BAILOUT-250FT');
            ctx.setDiveMode('OC');
            const exportedOcCfg = ctx.buildConfigObjectFromCurrentUi();

            // 2E. Deleting a custom cylinder reverts gas start_pressure_psi to AL80 rated_psi (3000)
            ctx.saveCustomCylinderFromModal();
            ctx.updateGasField(0, 'cylinder_preset', 'HP130');
            const psiOnHp130 = vm.runInContext('appState.gases[0].start_pressure_psi', ctx);
            ctx.deleteBrowserCustomCylinder('HP130');
            const psiAfterDelete = vm.runInContext('appState.gases[0].start_pressure_psi', ctx);

            // 2F. BAILOUT with all gases disabled still populates cylinder_logistics; >85% deco/bailout emits GAS_CRITICAL
            const allDisabledBailout = ctx.executeSingleSchedule({
              ...ctx.readCurrentConfig(),
              diveMode: 'CCR',
              gases: [{ name: 'Disabled', f_o2: 0.21, f_he: 0.0, role: 'bailout', max_po2: 1.4, cylinder_preset: 'AL80', start_pressure_psi: 3000, enabled: false }],
            }, 'BAILOUT');
            const exhaustedBailout = ctx.executeSingleSchedule({
              ...ctx.readCurrentConfig(),
              diveMode: 'CCR',
              depth: 200,
              bottomTime: 25,
              gases: [
                { name: 'Diluent', f_o2: 0.13, f_he: 0.54, role: 'diluent', max_po2: 1.4, cylinder_preset: '3L_200', start_pressure_psi: 2900, enabled: true },
                { name: 'Bailout Tiny', f_o2: 0.18, f_he: 0.45, role: 'bailout', max_po2: 1.4, switch_depth: 200, cylinder_preset: '3L_200', start_pressure_psi: 2900, enabled: true },
              ],
            }, 'BAILOUT');

            process.stdout.write(JSON.stringify({
              saveDenied,
              denyAlertHtml,
              denyInputKept,
              importDenied,
              appliedThemeAttr,
              themeLightPressed,
              clampedO2,
              sumAfter100He,
              clampedSw,
              boPressedBefore,
              ccrPressedAfterOc,
              boPressedAfterOc,
              exportedCcrCfg,
              exportedOcCfg,
              psiOnHp130,
              psiAfterDelete,
              allDisabledBailoutCyls: allDisabledBailout.cylinder_logistics.length,
              exhaustedBailoutWarnings: exhaustedBailout.warnings,
            }));
            """.replace("__SCRIPT_SRC__", json.dumps(script_src))
        )

        proc = subprocess.run([node_bin], input=harness, capture_output=True, text=True, encoding="utf-8", check=False)
        self.assertEqual(proc.returncode, 0, msg=f"Node verification failed: {proc.stderr}")
        out = json.loads(proc.stdout)

        # Storage write failures fail closed
        self.assertFalse(out["saveDenied"])
        self.assertIn("STORAGE UNAVAILABLE", out["denyAlertHtml"])
        self.assertEqual(out["denyInputKept"], "HP130")
        self.assertTrue(out["importDenied"]["storageFailed"])
        self.assertEqual(out["importDenied"]["importedCylinders"], 0)
        self.assertEqual(out["importDenied"]["importedProfiles"], 0)

        # Theme normalization & gas clamping
        self.assertEqual(out["appliedThemeAttr"], "light")
        self.assertEqual(out["themeLightPressed"], "true")
        self.assertGreaterEqual(out["clampedO2"], 0.01)
        self.assertLessEqual(out["sumAfter100He"], 1.0001)
        self.assertEqual(out["clampedSw"], 0)

        # Schedule view toggle aria-pressed sync
        self.assertEqual(out["boPressedBefore"], "true")
        self.assertEqual(out["ccrPressedAfterOc"], "true")
        self.assertEqual(out["boPressedAfterOc"], "false")

        # Exported OC/CCR configs conform to schema and round-trip cleanly through Python config_from_dict
        self.assertEqual(out["exportedCcrCfg"]["ccr_diluent"]["role"], "diluent")
        self.assertGreaterEqual(len(out["exportedCcrCfg"]["bailout_gases"]), 3)
        self.assertTrue(all(g["role"] in ("bottom", "travel", "deco") for g in out["exportedOcCfg"]["oc_gases"]))
        p.config_from_dict(out["exportedCcrCfg"])
        p.config_from_dict(out["exportedOcCfg"])

        # Deleted custom cylinder resets start_pressure_psi to AL80 rated_psi
        self.assertEqual(out["psiOnHp130"], 3442)
        self.assertEqual(out["psiAfterDelete"], 3000)

        # Bailout all-disabled fallback & GAS_CRITICAL warning
        self.assertEqual(out["allDisabledBailoutCyls"], 1)
        self.assertTrue(any("GAS_CRITICAL" in w for w in out["exhaustedBailoutWarnings"]))


if __name__ == "__main__":
    unittest.main()
