#!/usr/bin/env python3
"""Unit tests for the Bühlmann ZH-L16C + Gradient Factors mathematical engine and diver utilities."""

from __future__ import annotations

import json
import math
from pathlib import Path
import sys
import tempfile
import unittest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from scripts import zhl16c_planner as p


class TestZhl16cMathematics(unittest.TestCase):
    """Verifies exact Bühlmann ZH-L16C, Haldane, Schreiner, Baker GF, CNS, and OTU equations."""

    def test_compartment_1b_vs_1_toggle(self) -> None:
        table_1b = p.get_zhl16c_table("1b")
        table_1a = p.get_zhl16c_table("1")
        self.assertEqual(len(table_1b), 16)
        self.assertEqual(len(table_1a), 16)
        self.assertEqual(table_1b[0][:4], ("1b", 5.0, 1.1696, 0.5578))
        self.assertEqual(table_1a[0][:4], ("1", 4.0, 1.2599, 0.5050))
        self.assertEqual(table_1b[1:], table_1a[1:])

    def test_surface_pressure_altitude(self) -> None:
        p0 = p.surface_pressure_bar(0.0)
        self.assertAlmostEqual(p0, 1.01325, places=5)
        p_5000 = p.surface_pressure_bar(5000.0)
        # At 5000 ft (~1524 m), barometric pressure is ~0.843 bar
        self.assertAlmostEqual(p_5000, 0.84307, places=4)

    def test_haldane_and_schreiner_steps(self) -> None:
        # After 1 half-time at constant Pi0 = 3.0 bar starting from P0 = 1.0 bar, P = 2.0 bar
        p_after = p.haldane_step(1.0, 3.0, 5.0, 5.0)
        self.assertAlmostEqual(p_after, 2.0, places=7)

        # Schreiner with zero rate must equal Haldane
        p_sch_flat = p.schreiner_step(1.0, 3.0, 3.0, 5.0, 5.0)
        self.assertAlmostEqual(p_sch_flat, p_after, places=7)

        # Schreiner during linear descent (Pi increases from 0.75 to 3.75 over 3 minutes)
        p_sch_desc = p.schreiner_step(0.75, 0.75, 3.75, 5.0, 3.0)
        self.assertGreater(p_sch_desc, 0.75)
        self.assertLess(p_sch_desc, 3.75)

    def test_alveolar_inert_pressures_oc_and_ccr(self) -> None:
        # OC Air at 4.0 bar ambient
        pi_n2, pi_he, fo2, fn2, fhe = p.alveolar_inert_pressures(4.0, 0.21, 0.0, "OC")
        self.assertAlmostEqual(pi_n2, (4.0 - p.P_H2O_BAR) * 0.79, places=6)
        self.assertAlmostEqual(pi_he, 0.0, places=6)
        self.assertAlmostEqual(fo2, 0.21, places=6)

        # CCR at 4.0 bar with 1.3 bar setpoint and Tx 10/50 diluent (40% N2, 50% He -> 4:5 ratio)
        pi_n2_c, pi_he_c, fo2_c, fn2_c, fhe_c = p.alveolar_inert_pressures(
            4.0, 0.10, 0.50, "CCR", setpoint_bar=1.3
        )
        self.assertAlmostEqual(fo2_c, 1.3 / 4.0, places=6)
        self.assertAlmostEqual(pi_n2_c / pi_he_c, 0.40 / 0.50, places=6)
        self.assertAlmostEqual(fo2_c + fn2_c + fhe_c, 1.0, places=6)

    def test_baker_gradient_factor_ceiling(self) -> None:
        # Pure N2 in Comp 1b (a=1.1696, b=0.5578) with P_N2 = 3.0 bar at GF=0.30
        p_tol_30, a_w, b_w = p.compartment_ceiling_bar(
            3.0, 0.0, 1.1696, 0.5578, 1.6189, 0.4770, 0.30
        )
        self.assertAlmostEqual(a_w, 1.1696, places=6)
        self.assertAlmostEqual(b_w, 0.5578, places=6)
        expected = (3.0 - 1.1696 * 0.30) / (0.30 / 0.5578 - 0.30 + 1.0)
        self.assertAlmostEqual(p_tol_30, expected, places=6)

    def test_noaa_cns_and_otu_calculations(self) -> None:
        # At 1.40 ATA, NOAA T_lim = -300*(1.4) + 570 = 150 min. 30 min -> 20.0% CNS
        self.assertAlmostEqual(p.noaa_t_lim_min(1.40), 150.0, places=5)
        self.assertAlmostEqual(p.calculate_cns_segment(1.40, 1.40, 30.0), 20.0, places=5)
        # At 1.60 ATA, NOAA T_lim = -750*(1.6) + 1245 = 45 min. 45 min -> 100.0% CNS
        self.assertAlmostEqual(p.noaa_t_lim_min(1.60), 45.0, places=5)
        self.assertAlmostEqual(p.calculate_cns_segment(1.60, 1.60, 45.0), 100.0, places=5)
        # Surface interval decay: 90 min halves CNS %
        self.assertAlmostEqual(p.decay_cns_surface_interval(80.0, 90.0), 40.0, places=5)
        # OTU at 1.00 ATA: ((1.0 - 0.5)/0.5)^(5/6) = 1.0 OTU/min
        self.assertAlmostEqual(p.calculate_otu_segment(1.00, 1.00, 25.0), 25.0, places=5)

    def test_diver_utility_tools_1_to_4(self) -> None:
        # Tool 1 & 4: EAD, END, MOD, Gas Density for EAN32 at 100 fsw
        props = p.calculate_ead_end_mod_density(100.0, 0.32, 0.0, o2_narcotic=True)
        self.assertAlmostEqual(props["mod_working"], 111.4, places=1)
        self.assertAlmostEqual(props["ead"], 81.5, places=1)
        self.assertAlmostEqual(props["end"], 100.0, places=1)
        self.assertEqual(props["density_status"], "WARNING_HIGH_DENSITY")

        # Compare END with O2 non-narcotic on Tx 18/45 at 200 fsw
        p_narc = p.calculate_ead_end_mod_density(200.0, 0.18, 0.45, o2_narcotic=True)
        p_non = p.calculate_ead_end_mod_density(200.0, 0.18, 0.45, o2_narcotic=False)
        self.assertGreater(p_narc["end"], p_non["end"])

        # Tool 2: Best Mix for 200 fsw
        best = p.calculate_best_mix_for_depth(200.0, max_po2_ata=1.40, max_end=100.0)
        self.assertEqual(best["f_o2"], 0.19)
        self.assertGreaterEqual(best["f_he"], 0.45)
        self.assertLessEqual(best["properties_at_depth"]["po2_at_depth_ata"], 1.40)
        self.assertLessEqual(best["properties_at_depth"]["end"], 100.0)

        # Tool 3: Partial-pressure Trimix blending and Top-Up
        blend = p.calculate_gas_blender(
            mode="partial_pressure",
            start_pressure=500.0,
            start_f_o2=0.18,
            start_f_he=0.45,
            target_pressure=2640.0,
            target_f_o2=0.21,
            target_f_he=0.35,
            cylinder_preset="2xLP85",
        )
        self.assertEqual(blend["bleed_down_amount"], 0.0)
        self.assertAlmostEqual(
            blend["usable_initial_pressure"]
            + blend["add_helium"]
            + blend["add_oxygen"]
            + blend["add_topup_air"],
            2640.0,
            places=1,
        )

    def test_validation_error_codes(self) -> None:
        with self.assertRaises(p.DivePlannerValidationError) as ctx:
            p.validate_gas_fractions(0.60, 0.50)
        self.assertEqual(ctx.exception.code, "ERR_GAS_FRACTIONS")

        with self.assertRaises(p.DivePlannerValidationError) as ctx2:
            cfg = p.DiveConfig(gf_low=90.0, gf_high=70.0)
            cfg.validate()
        self.assertEqual(ctx2.exception.code, "ERR_GF_RANGE")

        with self.assertRaises(p.DivePlannerValidationError) as ctx3:
            cfg = p.DiveConfig(min_stop_time_sec=120)
            cfg.validate()
        self.assertEqual(ctx3.exception.code, "ERR_STOP_INTERVAL")

        with self.assertRaises(p.DivePlannerValidationError) as ctx4:
            cfg = p.DiveConfig(descent_rate=0.0)
            cfg.validate()
        self.assertEqual(ctx4.exception.code, "ERR_KINEMATIC_RATE")

        with self.assertRaises(p.DivePlannerValidationError) as ctx5:
            p.calculate_gas_blender(
                mode="partial_pressure",
                start_pressure=0.0,
                target_pressure=3000.0,
                target_f_o2=0.10,
                target_f_he=0.0,
                topup_f_o2=0.21,
                topup_f_he=0.0,
            )
        self.assertEqual(ctx5.exception.code, "ERR_BLEND_IMPOSSIBLE")

    def test_strict_schema_and_finite_validation(self) -> None:
        # Reject undefined top-level keys
        with self.assertRaises(p.DivePlannerValidationError) as ctx_top:
            p.config_from_dict({
                "dive_mode": "OC",
                "segments": [{"depth": 100, "time_min": 20}],
                "unexpected_key": 123,
            })
        self.assertEqual(ctx_top.exception.code, "ERR_UNKNOWN_KEY")

        # Reject undefined gas mix keys
        with self.assertRaises(p.DivePlannerValidationError) as ctx_gas:
            p.config_from_dict({
                "dive_mode": "OC",
                "segments": [{"depth": 100, "time_min": 20}],
                "oc_gases": [{"name": "EAN32", "f_o2": 0.32, "f_he": 0.0, "extra": True}],
            })
        self.assertEqual(ctx_gas.exception.code, "ERR_UNKNOWN_KEY")

        # Reject undefined segment keys
        with self.assertRaises(p.DivePlannerValidationError) as ctx_seg:
            p.config_from_dict({
                "dive_mode": "OC",
                "segments": [{"depth": 100, "time_min": 20, "bad_field": 1}],
            })
        self.assertEqual(ctx_seg.exception.code, "ERR_UNKNOWN_KEY")

        # Reject NaN / Inf numeric parameters
        with self.assertRaises(p.DivePlannerValidationError) as ctx_nan:
            cfg = p.DiveConfig(gf_low=float("nan"), gf_high=85.0)
            cfg.validate()
        self.assertEqual(ctx_nan.exception.code, "ERR_GF_RANGE")

        with self.assertRaises(p.DivePlannerValidationError) as ctx_inf:
            p.surface_pressure_bar(float("inf"))
        self.assertEqual(ctx_inf.exception.code, "ERR_ELEVATION")

        # Reject out-of-range CCR setpoints
        with self.assertRaises(p.DivePlannerValidationError) as ctx_sp:
            cfg = p.DiveConfig(ccr_setpoint_bottom=2.10)
            cfg.validate()
        self.assertEqual(ctx_sp.exception.code, "ERR_SETPOINT")

        # Reject invalid ascent_rate in solve_rock_bottom (prevents division by zero)
        with self.assertRaises(p.DivePlannerValidationError) as ctx_rb:
            p.solve_rock_bottom(depth=180.0, bottom_time_min=25.0, ascent_rate=0.0)
        self.assertEqual(ctx_rb.exception.code, "ERR_KINEMATIC_RATE")

    def test_best_mix_no_helium_mode(self) -> None:
        # 100 fsw at 1.40 ATA: with allow_helium=True density forces 2% He (Tx 34/2); allow_helium=False -> EAN34
        bm_trimix = p.calculate_best_mix_for_depth(100.0, max_po2_ata=1.40, max_end=100.0, allow_helium=True)
        self.assertGreater(bm_trimix["f_he"], 0.0)
        self.assertTrue(bm_trimix["allow_helium"])

        bm_nitrox_100 = p.calculate_best_mix_for_depth(100.0, max_po2_ata=1.40, max_end=100.0, allow_helium=False)
        self.assertFalse(bm_nitrox_100["allow_helium"])
        self.assertEqual(bm_nitrox_100["best_mix_name"], "EAN34")
        self.assertEqual(bm_nitrox_100["f_o2"], 0.34)
        self.assertEqual(bm_nitrox_100["f_he"], 0.0)
        self.assertEqual(bm_nitrox_100["closest_standard_agency_mix"]["f_he"], 0.0)
        self.assertTrue(any("GAS_DENSITY_CAUTION" in w for w in bm_nitrox_100["warnings"]))

        # 130 fsw without helium -> EAN28 with narcosis and critical density warnings
        bm_nitrox_130 = p.calculate_best_mix_for_depth(130.0, max_po2_ata=1.40, max_end=100.0, allow_helium=False)
        self.assertEqual(bm_nitrox_130["best_mix_name"], "EAN28")
        self.assertEqual(bm_nitrox_130["f_he"], 0.0)
        self.assertTrue(any("NARCOSIS_WARNING" in w for w in bm_nitrox_130["warnings"]))
        self.assertTrue(any("GAS_DENSITY_CRITICAL" in w for w in bm_nitrox_130["warnings"]))

        # 200 fsw without helium -> flags TRIMIX_REQUIRED_FOR_PO2 (< 21% O2)
        bm_nitrox_200 = p.calculate_best_mix_for_depth(200.0, max_po2_ata=1.40, max_end=100.0, allow_helium=False)
        self.assertEqual(bm_nitrox_200["f_he"], 0.0)
        self.assertTrue(any("TRIMIX_REQUIRED_FOR_PO2" in w for w in bm_nitrox_200["warnings"]))

        # plan_dive with auto_best_gas=True and allow_helium=False selects EAN34 (0% He)
        cfg = p.DiveConfig(segments=[{"depth": 100.0, "time_min": 25.0}])
        res = p.plan_dive(cfg, auto_best_gas=True, allow_helium=False)
        self.assertEqual(res["auto_selected_best_gas"]["best_mix_name"], "EAN34")
        self.assertEqual(res["auto_selected_best_gas"]["f_he"], 0.0)
        self.assertEqual(res["config"]["oc_gases"][0]["f_he"], 0.0)

    def test_rock_bottom_effective_turn_pressure_rules(self) -> None:
        # 1. Rule of Thirds governs when rock bottom < 1/3 of starting fill (2xLP85 @ 2640 psi, 180 ft -> 70 ft switch)
        rb_thirds = p.solve_rock_bottom(
            depth=180.0, bottom_time_min=25.0, cylinder_preset="2xLP85",
            fill_pressure_psi=2640.0, first_switch_depth=70.0, stressed_rmv_per_diver=1.00,
        )
        self.assertEqual(rb_thirds["turn_governing_rule"], "RULE_OF_THIRDS")
        self.assertEqual(rb_thirds["effective_turn_pressure_psi"], rb_thirds["rule_of_thirds_turn_pressure_psi"])
        self.assertEqual(rb_thirds["warnings"], [])

        # 2. Rock Bottom governs when reserve > 1/3 of starting fill (AL80 @ 3000 psi, 130 ft -> 0 ft surface)
        rb_gov = p.solve_rock_bottom(
            depth=130.0, bottom_time_min=20.0, cylinder_preset="AL80",
            fill_pressure_psi=3000.0, first_switch_depth=0.0, stressed_rmv_per_diver=1.00,
            num_divers_sharing=2, problem_solving_time_min=1.0, ascent_rate=30.0,
        )
        self.assertEqual(rb_gov["turn_governing_rule"], "ROCK_BOTTOM")
        self.assertGreater(rb_gov["effective_turn_pressure_psi"], rb_gov["rule_of_thirds_turn_pressure_psi"])
        self.assertTrue(any("ROCK_BOTTOM_EXCEEDS_THIRDS" in w for w in rb_gov["warnings"]))

        # 3. Insufficient cylinder capacity when rock bottom >= starting fill (AL80 @ 3000 psi, 220 ft -> 0 ft)
        rb_insuff = p.solve_rock_bottom(
            depth=220.0, bottom_time_min=20.0, cylinder_preset="AL80",
            fill_pressure_psi=3000.0, first_switch_depth=0.0, stressed_rmv_per_diver=1.00,
        )
        self.assertEqual(rb_insuff["turn_governing_rule"], "INSUFFICIENT_CYLINDER")
        self.assertEqual(rb_insuff["usable_before_turn_psi"], 0.0)
        self.assertTrue(any("INSUFFICIENT_CYLINDER_CAPACITY" in w for w in rb_insuff["warnings"]))

    def test_custom_cylinder_crud_and_physics_parity(self) -> None:
        # 1. Imperial auto-derivation (HP130: 130 cuft @ 3442 psi -> 15.72 L @ 237.3 bar, exact 1:1 volume)
        imp = p.build_cylinder_spec(name="High Pressure Steel 130", rated_cuft=130.0, rated_psi=3442.0)
        self.assertEqual(imp["rated_cuft"], 130.0)
        self.assertEqual(imp["rated_psi"], 3442.0)
        self.assertAlmostEqual(imp["rated_bar"], 237.3, delta=0.2)
        self.assertAlmostEqual(imp["water_liters"], 15.72, delta=0.05)

        # 2. Metric auto-derivation (D15_232: 30 L @ 232 bar -> 242.6 cuft @ 3364.9 psi, exact 1:1 volume)
        met = p.build_cylinder_spec(name="Twin 2x15L Euro Doubles", water_liters=30.0, rated_bar=232.0)
        self.assertEqual(met["water_liters"], 30.0)
        self.assertEqual(met["rated_bar"], 232.0)
        self.assertAlmostEqual(met["rated_psi"], 3364.9, delta=0.5)
        self.assertAlmostEqual(met["rated_cuft"], 242.6, delta=0.2)

        # 3. Validation errors for invalid ID, built-in collision, and out-of-range specs
        for bad_id in ("", "bad id", "../etc", "__proto__", "<script>"):
            with self.assertRaises(p.DivePlannerValidationError) as ctx:
                p.validate_cylinder_id(bad_id)
            self.assertEqual(ctx.exception.code, "ERR_CYLINDER_ID")

        with self.assertRaises(p.DivePlannerValidationError) as ctx:
            p.build_cylinder_spec(name="Bad", rated_cuft=100.0)  # missing working pressure
        self.assertEqual(ctx.exception.code, "ERR_CYLINDER_SPEC")

        with tempfile.TemporaryDirectory() as tmpdir:
            store = Path(tmpdir) / "cyl_store.json"
            with self.assertRaises(p.DivePlannerValidationError) as ctx:
                p.save_cylinder_to_store("AL80", name="Overwrite", rated_cuft=80.0, rated_psi=3000.0, profiles_file=store, rebuild_dashboard=False)
            self.assertEqual(ctx.exception.code, "ERR_CYLINDER_BUILTIN")

            # 4. Save, list, calculate capacity / blend / rock-bottom / plan, and delete
            saved = p.save_cylinder_to_store(
                "HP130", name="High Pressure Steel 130", rated_cuft=130.0, rated_psi=3442.0,
                profiles_file=store, rebuild_dashboard=False,
            )
            self.assertEqual(saved["action"], "created")
            self.assertEqual(saved["custom_count"], 1)

            listed = p.list_cylinders(profiles_file=store)
            self.assertEqual(listed["builtin_count"], 14)
            self.assertEqual(listed["custom_count"], 1)

            cap = p.calculate_cylinder_fill_capacity("HP130", 3442.0, "psi", 0.32, 0.0, profiles_file=store)
            self.assertEqual(cap["ideal_volume_cuft"], 130.0)
            self.assertEqual(cap["cylinder_name"], "High Pressure Steel 130")

            rb = p.solve_rock_bottom(
                depth=150.0, bottom_time_min=20.0, cylinder_preset="HP130",
                fill_pressure_psi=3442.0, profiles_file=store,
            )
            self.assertEqual(rb["cylinder_preset"], "HP130")

            cfg = p.DiveConfig(
                segments=[{"depth": 150.0, "time_min": 20.0}],
                oc_gases=[p.GasMix(name="Tx 21/35", f_o2=0.21, f_he=0.35, role="bottom", cylinder_preset="HP130", start_pressure_psi=3442.0)],
            )
            plan_res = p.plan_dive(cfg, profiles_file=store)
            self.assertEqual(plan_res["primary_plan"]["cylinder_logistics"][0]["cylinder_preset"], "HP130")
            self.assertEqual(plan_res["primary_plan"]["cylinder_logistics"][0]["volume_available"], 130.0)

            deleted = p.delete_cylinder_from_store("HP130", profiles_file=store, rebuild_dashboard=False)
            self.assertEqual(deleted["custom_count"], 0)

            with self.assertRaises(p.DivePlannerValidationError) as ctx:
                p.calculate_cylinder_fill_capacity("HP130", 3442.0, "psi", profiles_file=store)
            self.assertEqual(ctx.exception.code, "ERR_CYLINDER_ID")

    def test_metric_mode_solvers_use_metric_defaults(self) -> None:
        # 1. Metric CCR bailout sizing must use 3 m stops (using O2 at 6 m) and metric RMV (~25 L/min)
        bs = p.solve_ccr_bailout_sizing(
            depth=70.0, bottom_time_min=25.0, depth_units="meters", volume_units="liters"
        )
        o2_rec = next(r for r in bs["stage_cylinder_recommendations"] if "O2" in r["gas_name"])
        self.assertGreater(o2_rec["volume_consumed"], 100.0)
        total_bo_liters = sum(r["volume_consumed"] for r in bs["stage_cylinder_recommendations"])
        self.assertGreater(total_bo_liters, 2000.0)
        self.assertNotEqual(bs["stage_cylinder_recommendations"][0]["recommended_stage_cylinder"], "AL40")

        # 2. Metric max-time solver must use 20 L/min RMV, yielding realistic bottom time on a 12L tank
        mt = p.solve_max_time_at_depth(
            depth=30.0, f_o2=0.32, f_he=0.0, cylinder_preset="12L_232",
            fill_pressure_psi=3365.0, depth_units="meters", volume_units="liters",
        )
        self.assertLess(mt["tank_limited_max_bottom_time_min"], 45.0)
        self.assertGreater(mt["tank_limited_max_bottom_time_min"], 10.0)

        # 3. Direct DiveConfig(depth_units="meters") at 50 m / 25 min on Air clears cleanly on 3 m stops
        cfg_m = p.DiveConfig(
            depth_units="meters",
            volume_units="liters",
            segments=[{"depth": 50.0, "time_min": 25.0}],
            oc_gases=[p.GasMix(name="Air (21%)", f_o2=0.21, f_he=0.0, role="bottom")],
        )
        self.assertEqual(cfg_m.stop_size, 3.0)
        self.assertEqual(cfg_m.last_oc_stop, 3.0)
        self.assertEqual(cfg_m.bottom_rmv, 20.0)
        res_m = p.plan_dive(cfg_m)
        self.assertLess(res_m["primary_plan"]["summary"]["total_deco_min"], 200.0)
        self.assertFalse(any("DECO_TIMEOUT_WARNING" in w for w in res_m["primary_plan"]["warnings"]))

        # 4. Metric max-depth and rock-bottom use metric defaults (30 m END, 21 m switch, 28 L/min, 9 m/min)
        md = p.solve_max_depth_envelope(
            cylinder_preset="12L_232", fill_pressure_psi=3365.0, f_o2=0.21, f_he=0.0,
            depth_units="meters", volume_units="liters",
        )
        self.assertAlmostEqual(md["ceilings"]["mnd_narcosis_limit"], 30.0, delta=0.5)

        rb = p.solve_rock_bottom(
            depth=55.0, bottom_time_min=25.0, cylinder_preset="D12_232", fill_pressure_psi=3365.0,
            depth_units="meters", volume_units="liters",
        )
        self.assertEqual(rb["first_gas_switch_depth"], 21.0)
        self.assertEqual(rb["ascent_rate"], 9.0)
        self.assertEqual(rb["team_stressed_rmv"], 56.0)

    def test_trimix_topup_blending_and_mode_validation(self) -> None:
        # Invalid mode raises ERR_MODE
        with self.assertRaises(p.DivePlannerValidationError) as ctx_mode:
            p.calculate_gas_blender(mode="invalid_mode", target_pressure=3000.0)
        self.assertEqual(ctx_mode.exception.code, "ERR_MODE")

        # Tx 50/20 @ 3000 psi from empty using Tx 21/35 top-up is impossible (top-up adds >20% He)
        with self.assertRaises(p.DivePlannerValidationError) as ctx_imp:
            p.calculate_gas_blender(
                mode="partial_pressure",
                start_pressure=0.0,
                target_pressure=3000.0,
                target_f_o2=0.50,
                target_f_he=0.20,
                topup_f_o2=0.21,
                topup_f_he=0.35,
            )
        self.assertEqual(ctx_imp.exception.code, "ERR_BLEND_IMPOSSIBLE")

        # Tx 18/45 @ 3000 psi from empty using Tx 21/35 top-up is physically valid and exact
        tx_valid = p.calculate_gas_blender(
            mode="partial_pressure",
            start_pressure=0.0,
            target_pressure=3000.0,
            target_f_o2=0.18,
            target_f_he=0.45,
            topup_f_o2=0.21,
            topup_f_he=0.35,
        )
        final_o2 = (tx_valid["add_oxygen"] + tx_valid["add_topup_air"] * 0.21) / 3000.0
        final_he = (tx_valid["add_helium"] + tx_valid["add_topup_air"] * 0.35) / 3000.0
        final_n2 = (tx_valid["add_topup_air"] * 0.44) / 3000.0
        self.assertAlmostEqual(final_o2, 0.18, places=3)
        self.assertAlmostEqual(final_he, 0.45, places=3)
        self.assertAlmostEqual(final_n2, 0.37, places=3)

        # Residual Air (1000 psi) + Tx 21/35 top-up -> Tx 50/20 @ 3000 psi is valid and exact
        tx_res = p.calculate_gas_blender(
            mode="partial_pressure",
            start_pressure=1000.0,
            start_f_o2=0.21,
            start_f_he=0.0,
            target_pressure=3000.0,
            target_f_o2=0.50,
            target_f_he=0.20,
            topup_f_o2=0.21,
            topup_f_he=0.35,
        )
        res_o2 = (tx_res["usable_initial_pressure"] * 0.21 + tx_res["add_oxygen"] + tx_res["add_topup_air"] * 0.21) / 3000.0
        res_he = (tx_res["add_helium"] + tx_res["add_topup_air"] * 0.35) / 3000.0
        self.assertAlmostEqual(res_o2, 0.50, places=3)
        self.assertAlmostEqual(res_he, 0.20, places=3)

    def test_shallow_dive_surfacing_and_deco_timeout_warning(self) -> None:
        # Depth (8 ft) < last_oc_stop (10 ft) with deco required must still surface cleanly to 0.0 ft
        shallow_cfg = p.DiveConfig(
            elevation_ft=15000.0,
            gf_low=1.0,
            gf_high=1.0,
            last_oc_stop=10.0,
            stop_size=10.0,
            segments=[{"depth": 8.0, "time_min": 60.0}],
            oc_gases=[p.GasMix(name="Air (21%)", f_o2=0.21, f_he=0.0, role="bottom")],
        )
        res = p.plan_dive(shallow_cfg)
        steps = res["primary_plan"]["steps"]
        self.assertEqual(steps[-1]["depth"], 0.0)
        self.assertLessEqual(res["primary_plan"]["summary"]["first_stop_depth"], 8.0)

        # Impossible clearance at explicit 10 m last stop on Air emits DECO_TIMEOUT_WARNING
        stuck_cfg = p.DiveConfig(
            depth_units="meters",
            volume_units="liters",
            stop_size=10.0,
            last_oc_stop=10.0,
            segments=[{"depth": 50.0, "time_min": 25.0}],
            oc_gases=[p.GasMix(name="Air (21%)", f_o2=0.21, f_he=0.0, role="bottom")],
        )
        stuck_res = p.plan_dive(stuck_cfg)
        self.assertTrue(any("DECO_TIMEOUT_WARNING" in w for w in stuck_res["primary_plan"]["warnings"]))

    def test_boundary_validation_and_schema_parity(self) -> None:
        # gas-tools rejects NaN, Inf, negative max_po2, non-bool o2_narcotic
        with self.assertRaises(p.DivePlannerValidationError):
            p.calculate_ead_end_mod_density(100.0, 0.32, 0.0, max_po2_ata=float("nan"))
        with self.assertRaises(p.DivePlannerValidationError):
            p.calculate_ead_end_mod_density(100.0, 0.32, 0.0, max_po2_ata=-1.4)
        with self.assertRaises(p.DivePlannerValidationError):
            p.calculate_ead_end_mod_density(100.0, 0.32, 0.0, o2_narcotic="false")  # type: ignore[arg-type]

        # config_from_dict rejects string booleans and all-disabled OC gases
        with self.assertRaises(p.DivePlannerValidationError):
            p.config_from_dict({
                "dive_mode": "OC",
                "o2_narcotic": "false",
                "segments": [{"depth": 100, "time_min": 20}],
            })
        with self.assertRaises(p.DivePlannerValidationError):
            p.config_from_dict({
                "dive_mode": "OC",
                "segments": [{"depth": 100, "time_min": 20}],
                "oc_gases": [{"name": "EAN32", "f_o2": 0.32, "f_he": 0.0, "enabled": "false"}],
            })
        with self.assertRaises(p.DivePlannerValidationError) as ctx_dis:
            p.config_from_dict({
                "dive_mode": "OC",
                "segments": [{"depth": 100, "time_min": 20}],
                "oc_gases": [{"name": "DisabledGas", "f_o2": 0.32, "f_he": 0.0, "enabled": False}],
            })
        self.assertEqual(ctx_dis.exception.code, "ERR_GAS_FRACTIONS")

        # Malformed profile stores raise ERR_MALFORMED_JSON instead of TypeError/IndexError
        with tempfile.TemporaryDirectory() as tmpdir:
            bad_store = Path(tmpdir) / "bad_profiles.json"
            bad_store.write_text('{"profiles": null}', encoding="utf-8")
            with self.assertRaises(p.DivePlannerValidationError) as ctx_s1:
                p.list_saved_profiles(bad_store)
            self.assertEqual(ctx_s1.exception.code, "ERR_MALFORMED_JSON")

            bad_store.write_text('{"profiles": [{"profile_id": "p1", "config": {"segments": []}}]}', encoding="utf-8")
            with self.assertRaises(p.DivePlannerValidationError) as ctx_s2:
                p.list_saved_profiles(bad_store)
            self.assertEqual(ctx_s2.exception.code, "ERR_MALFORMED_JSON")

        # Schema parity: dive_plan_schema.json accepts plan_dive()["config"] (null ccr_diluent & null switch_depth)
        schema = json.loads((PROJECT_ROOT / "assets" / "dive_plan_schema.json").read_text(encoding="utf-8"))
        self.assertEqual(schema["properties"]["segments"]["items"]["properties"]["depth"]["exclusiveMinimum"], 0)
        self.assertEqual(schema["properties"]["oc_gases"]["items"]["properties"]["switch_depth"]["type"], ["number", "null"])
        self.assertEqual(schema["properties"]["bailout_gases"]["items"]["properties"]["switch_depth"]["type"], ["number", "null"])
        self.assertEqual(schema["properties"]["ccr_diluent"]["type"], ["object", "null"])
        self.assertEqual(schema["properties"]["ccr_diluent"]["required"], ["name", "f_o2", "f_he"])

        oc_res = p.plan_dive(p.DiveConfig(segments=[{"depth": 100.0, "time_min": 20.0}]), auto_best_gas=True)
        self.assertIsNone(oc_res["config"]["ccr_diluent"])
        self.assertIsNone(oc_res["config"]["oc_gases"][0]["switch_depth"])
        # Round-trip plan_dive()["config"] back through config_from_dict() cleanly
        round_tripped = p.config_from_dict(oc_res["config"])
        self.assertEqual(round_tripped.dive_mode, "OC")

    def test_impossible_single_tank_max_time_returns_zero(self) -> None:
        # 3L_200 at 200 fsw has ~14.1 cuft usable (thirds) while even 1 min requires >30 cuft
        mt = p.solve_max_time_at_depth(
            depth=200.0,
            f_o2=0.21,
            f_he=0.0,
            cylinder_preset="3L_200",
            fill_pressure_psi=2900.0,
            reserve_rule="thirds",
        )
        self.assertEqual(mt["tank_limited_max_bottom_time_min"], 0.0)

        env = p.solve_max_depth_envelope(
            cylinder_preset="3L_200",
            fill_pressure_psi=2900.0,
            f_o2=0.21,
            f_he=0.0,
            min_practical_bottom_time_min=1.0,
        )
        self.assertLess(env["ceilings"]["tank_volume_limit_for_min_time"], 150.0)

    def test_p1_p2_boundary_parity_and_fail_closed_hardening(self) -> None:
        # 1. NaN/Inf gas fractions raise ERR_GAS_FRACTIONS instead of ValueError/OverflowError
        for bad_val in (float("nan"), float("inf")):
            with self.assertRaises(p.DivePlannerValidationError) as ctx_fn:
                p.format_gas_name(bad_val, 0.0)
            self.assertEqual(ctx_fn.exception.code, "ERR_GAS_FRACTIONS")
            with self.assertRaises(p.DivePlannerValidationError) as ctx_bs:
                p.solve_ccr_bailout_sizing(depth=200.0, bottom_time_min=20.0, diluent_f_o2=bad_val)
            self.assertEqual(ctx_bs.exception.code, "ERR_GAS_FRACTIONS")

        # 2. Explicit invalid custom cylinder overrides fail closed (never silently fall back to AL80)
        for kwargs in (
            {"cylinder_preset": "UNKNOWN", "custom_rated_cuft": 0.0},
            {"cylinder_preset": "AL80", "custom_rated_cuft": -50.0},
            {"cylinder_preset": "AL80", "custom_rated_psi": float("nan")},
            {"cylinder_preset": "AL80", "custom_water_liters": 0.0},
        ):
            with self.assertRaises(p.DivePlannerValidationError) as ctx_cyl:
                p.calculate_cylinder_fill_capacity(**kwargs)  # type: ignore[arg-type]
            self.assertEqual(ctx_cyl.exception.code, "ERR_CYLINDER_SPEC")

        # 3. Shallow MOD (O2 100% @ 1.20 ATA -> 6.6 ft) evaluates mod_limit instead of returning 0.0 ft
        o2_env = p.solve_max_depth_envelope(
            cylinder_preset="AL80", fill_pressure_psi=3000.0, f_o2=1.0, f_he=0.0, max_po2_ata=1.20
        )
        self.assertEqual(o2_env["limiting_factor"], "MOD_PO2_LIMIT")
        self.assertAlmostEqual(o2_env["max_safe_operating_depth"], 6.6, places=1)
        self.assertEqual(len(o2_env["depth_time_envelope"]), 1)

        # 4. solve_max_depth_envelope propagates o2_narcotic=False into envelope_table END rows
        env_narc = p.solve_max_depth_envelope(f_o2=0.32, f_he=0.0, o2_narcotic=True)
        env_non = p.solve_max_depth_envelope(f_o2=0.32, f_he=0.0, o2_narcotic=False)
        self.assertGreater(env_narc["depth_time_envelope"][-1]["end"], env_non["depth_time_envelope"][-1]["end"])

        # 5. config_from_dict enforces schema-required dive_mode and segments; DiveConfig validates gas_name type
        with self.assertRaises(p.DivePlannerValidationError) as ctx_empty:
            p.config_from_dict({})
        self.assertEqual(ctx_empty.exception.code, "ERR_MODE")
        with self.assertRaises(p.DivePlannerValidationError) as ctx_noseg:
            p.config_from_dict({"dive_mode": "OC"})
        self.assertEqual(ctx_noseg.exception.code, "ERR_DEPTH_TIME")
        with self.assertRaises(p.DivePlannerValidationError) as ctx_gn:
            p.config_from_dict({"dive_mode": "OC", "segments": [{"depth": 100, "time_min": 20, "gas_name": 123}]})
        self.assertEqual(ctx_gn.exception.code, "ERR_TYPE")

        # 6. Disabled gas referenced by segment gas_name is not breathed; CCR bailout fallback ignores disabled OC gases
        cfg_dis_seg = p.DiveConfig(
            segments=[{"depth": 100.0, "time_min": 15.0, "gas_name": "DisabledMix"}],
            oc_gases=[
                p.GasMix(name="EAN32", f_o2=0.32, f_he=0.0, role="bottom", enabled=True),
                p.GasMix(name="DisabledMix", f_o2=0.50, f_he=0.0, role="deco", enabled=False),
            ],
        )
        res_dis_seg = p.plan_dive(cfg_dis_seg)
        self.assertTrue(all(s["gas_name"] == "EAN32" for s in res_dis_seg["primary_plan"]["steps"]))

        cfg_ccr_dis_oc = p.DiveConfig(
            dive_mode="CCR",
            include_bailout=True,
            segments=[{"depth": 150.0, "time_min": 20.0}],
            oc_gases=[p.GasMix(name="DisabledOC", f_o2=0.21, f_he=0.0, role="bottom", enabled=False)],
        )
        res_ccr_dis_oc = p.plan_dive(cfg_ccr_dis_oc)
        self.assertGreater(len(res_ccr_dis_oc["bailout_plan"]["cylinder_logistics"]), 0)

        # 7. what-if rejects NaN gf_pairs with ERR_GF_RANGE and does not re-enable disabled gases
        cfg_wi = p.DiveConfig(
            segments=[{"depth": 150.0, "time_min": 20.0}],
            oc_gases=[
                p.GasMix(name="Tx 21/35", f_o2=0.21, f_he=0.35, role="bottom", enabled=True),
                p.GasMix(name="EAN50", f_o2=0.50, f_he=0.0, role="deco", switch_depth=70.0, enabled=True),
                p.GasMix(name="O2 100%", f_o2=1.00, f_he=0.0, role="deco", switch_depth=20.0, enabled=False),
            ],
        )
        with self.assertRaises(p.DivePlannerValidationError) as ctx_wi_nan:
            p.solve_what_if_comparison(cfg_wi, gf_pairs=[(float("nan"), 85.0)], include_lost_gas=False)
        self.assertEqual(ctx_wi_nan.exception.code, "ERR_GF_RANGE")
        wi_out = p.solve_what_if_comparison(cfg_wi, gf_pairs=[(30.0, 85.0)], include_lost_gas=True)
        labels = [s["scenario"] for s in wi_out["scenarios"]]
        self.assertIn("Lost Deco Gas: EAN50", labels)
        self.assertNotIn("Lost Deco Gas: O2 100%", labels)
        # Losing EAN50 must NOT re-enable O2 100% (deco time must be >= all-enabled-gases baseline)
        self.assertGreaterEqual(wi_out["scenarios"][1]["total_deco_min"], wi_out["scenarios"][0]["total_deco_min"])

        # 8. UTF-8 BOM JSON store parsing & store mutation validation parity
        with tempfile.TemporaryDirectory() as tmpdir:
            bom_store = Path(tmpdir) / "bom_store.json"
            bom_store.write_bytes(b'\xef\xbb\xbf{"profiles": []}')
            self.assertEqual(p.list_saved_profiles(bom_store)["count"], 0)

            # save_profile_to_store rejects invalid cfg_dict
            with self.assertRaises(p.DivePlannerValidationError):
                p.save_profile_to_store("bad-prof", {"dive_mode": "OC", "segments": [{"depth": "bad", "time_min": 20}]}, profiles_file=bom_store, rebuild_dashboard=False)
            # delete_profile_from_store strips profile_id
            p.save_profile_to_store("  trimmed-id  ", {"dive_mode": "OC", "segments": [{"depth": 100, "time_min": 20}]}, profiles_file=bom_store, rebuild_dashboard=False)
            deleted = p.delete_profile_from_store("  trimmed-id  ", profiles_file=bom_store, rebuild_dashboard=False)
            self.assertEqual(deleted["profile_id"], "trimmed-id")

            # save_cylinder_to_store fails closed on corrupt non-dict custom_cylinders
            bad_cyl_store = Path(tmpdir) / "corrupt_cyls.json"
            bad_cyl_store.write_text('{"profiles": [], "custom_cylinders": []}', encoding="utf-8")
            with self.assertRaises(p.DivePlannerValidationError) as ctx_corrupt:
                p.save_cylinder_to_store("HP130", rated_cuft=130.0, rated_psi=3442.0, profiles_file=bad_cyl_store, rebuild_dashboard=False)
            self.assertEqual(ctx_corrupt.exception.code, "ERR_CYLINDER_SPEC")

        # 9. Boundary checks in ambient_bar_to_depth, alveolar_inert_pressures, calculate_best_mix_for_depth
        with self.assertRaises(p.DivePlannerValidationError):
            p.ambient_bar_to_depth(float("nan"))
        with self.assertRaises(p.DivePlannerValidationError):
            p.alveolar_inert_pressures(-1.0, 0.21, 0.0)
        with self.assertRaises(p.DivePlannerValidationError):
            p.calculate_best_mix_for_depth(100.0, allow_helium="false")  # type: ignore[arg-type]


if __name__ == "__main__":
    unittest.main()
