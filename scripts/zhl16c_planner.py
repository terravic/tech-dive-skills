#!/usr/bin/env python3
"""Deterministic Bühlmann ZH-L16C + Gradient Factors Dive Planner and Diver Utility Engine.

Implements:
- Bühlmann ZH-L16C 16-compartment model (Compartment 1b default, Compartment 1 toggle)
- Erik C. Baker Gradient Factors (GF Low / GF High) ceiling and linear ramp solver
- Open Circuit (OC), Constant-Setpoint Rebreather (CCR), and CCR -> OC Bailout planning
- Haldane (isobaric) and Schreiner (linear depth change) inert gas transport equations
- NOAA 7-segment piecewise linear CNS % oxygen toxicity and 90-minute surface decay
- Lambertsen / Baker pulmonary oxygen toxicity (OTU / UPTD) equations
- All 8 Diver Query Variants and 4 Diver Utility Tools (EAD/END/MOD, Best Mix,
  Nitrox/Trimix/Top-Up/Fill Capacity Gas Blender, and Gas Density analyzer)
"""

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass, field, fields, replace
import json
import logging
import math
import os
from pathlib import Path
import re
import sys
import tempfile
from typing import Any, Dict, List, Optional, Sequence, Tuple

LOGGER = logging.getLogger("zhl16c_planner")

SAFETY_VERIFICATION_NOTICE: str = (
    "SAFETY & VERIFICATION NOTICE: Theoretical mathematical estimate only "
    "(not a certified dive computer or life-support system). You MUST independently "
    "verify all outputs, confirm any dive plan or gas blend with a certified dive "
    "professional, instructor, or gas blender, and physically analyze every cylinder "
    "(O2/He) before diving. Provided \"AS IS\" under Apache License 2.0 "
    "(see LICENSE, NOTICE, legal/terms.md); you assume all risk."
)

SAFETY_VERIFICATION_TABLE_LINES: Tuple[str, ...] = (
    "SAFETY & VERIFICATION NOTICE (MANDATORY PRE-DIVE CHECK):",
    "  1. VERIFY & CONFIRM: Theoretical mathematical estimate only (not a certified dive computer",
    "     or life-support system). Independently verify all numerical outputs and confirm any dive",
    "     plan or gas blend with a certified dive professional, instructor, or gas blender.",
    "  2. INHERENT RISKS & MODEL LIMITS: Scuba diving, decompression, altitude diving, and",
    "     high-pressure gas blending carry inherent risks (DCS, AGE, barotrauma, CNS/pulmonary O2",
    "     toxicity, hypoxia, hypercapnia, narcosis, CCR failure, O2 fire/explosion, injury, or",
    "     death). DCS or O2 toxicity can occur even when strictly following a computed schedule.",
    "  3. GAS ANALYSIS & CERTIFICATION: Hold appropriate agency certification and medical fitness;",
    "     personally analyze every cylinder (calibrated O2/He analyzer) and label its MOD.",
    "  4. ASSUMPTION OF RISK & LICENSE: Provided \"AS IS\" under Apache License 2.0 without warranty",
    "     or liability (see LICENSE, NOTICE, legal/terms.md). You voluntarily assume all risk.",
)

# ---------------------------------------------------------------------------
# Physical Constants
# ---------------------------------------------------------------------------
P0_BAR: float = 1.01325
P0_PSI: float = 14.69595
P_H2O_BAR: float = 0.0627  # Alveolar water vapor pressure at 37 C (47 mmHg)
LN2: float = math.log(2.0)
AIR_F_O2: float = 0.21
AIR_F_N2: float = 0.79

# Hydrostatic pressure gradients (bar per unit depth)
K_MSW_BAR: float = 0.10000
K_FSW_BAR: float = P0_BAR / 33.0  # 33.0 fsw = 1.0 ATA = 1.01325 bar
K_MFW_BAR: float = 0.0980665
K_FFW_BAR: float = 0.0980665 * 0.3048

# Surface dry gas densities at 0 C, 1 ATA (g/L)
RHO_O2_STP: float = 1.4290
RHO_N2_STP: float = 1.2506
RHO_HE_STP: float = 0.1786

# Virial coefficients at 293.15 K (20 C) for Z(P_bar) = 1 + B*P + C*P^2
VIRIAL_COEFFS: Dict[str, Tuple[float, float]] = {
    "O2": (-6.48e-4, 4.20e-6),
    "N2": (-2.01e-4, 4.55e-6),
    "He": (4.85e-4, -1.50e-7),
}

# ---------------------------------------------------------------------------
# Bühlmann ZH-L16C 16-Compartment Parameter Tables
# Format: (label, t_half_n2, a_n2, b_n2, t_half_he, a_he, b_he)
# ---------------------------------------------------------------------------
ZHL16C_COMP_1B: Tuple[str, float, float, float, float, float, float] = (
    "1b", 5.0, 1.1696, 0.5578, 1.88, 1.6189, 0.4770
)
ZHL16C_COMP_1A: Tuple[str, float, float, float, float, float, float] = (
    "1", 4.0, 1.2599, 0.5050, 1.51, 1.7424, 0.4245
)

ZHL16C_COMPARTMENTS_2_TO_16: List[Tuple[str, float, float, float, float, float, float]] = [
    ("2", 8.0, 1.0000, 0.6514, 3.02, 1.3830, 0.5747),
    ("3", 12.5, 0.8618, 0.7222, 4.72, 1.1919, 0.6527),
    ("4", 18.5, 0.7562, 0.7825, 6.99, 1.0458, 0.7223),
    ("5", 27.0, 0.6200, 0.8126, 10.21, 0.9220, 0.7582),
    ("6", 38.3, 0.5043, 0.8434, 14.48, 0.8205, 0.7957),
    ("7", 54.3, 0.4410, 0.8693, 20.53, 0.7305, 0.8279),
    ("8", 77.0, 0.4000, 0.8910, 29.11, 0.6502, 0.8553),
    ("9", 109.0, 0.3750, 0.9092, 41.20, 0.5950, 0.8757),
    ("10", 146.0, 0.3500, 0.9222, 55.19, 0.5545, 0.8903),
    ("11", 187.0, 0.3295, 0.9319, 70.69, 0.5333, 0.8997),
    ("12", 239.0, 0.3065, 0.9403, 90.34, 0.5189, 0.9073),
    ("13", 305.0, 0.2835, 0.9477, 115.29, 0.5181, 0.9122),
    ("14", 390.0, 0.2610, 0.9544, 147.42, 0.5176, 0.9171),
    ("15", 498.0, 0.2480, 0.9602, 188.24, 0.5172, 0.9217),
    ("16", 635.0, 0.2327, 0.9653, 240.03, 0.5119, 0.9267),
]

# NOAA / Erik Baker 7-segment CNS slope-intercept table:
# (po2_min_ata, po2_max_ata, slope_m, intercept_b)
NOAA_CNS_SEGMENTS: List[Tuple[float, float, float, float]] = [
    (0.50, 0.60, -1800.0, 1800.0),
    (0.60, 0.70, -1500.0, 1620.0),
    (0.70, 0.80, -1200.0, 1410.0),
    (0.80, 0.90, -900.0, 1170.0),
    (0.90, 1.10, -600.0, 900.0),
    (1.10, 1.50, -300.0, 570.0),
    (1.50, 1.60, -750.0, 1245.0),
]

NOAA_CNS_BOUNDARIES: Tuple[float, ...] = (
    NOAA_CNS_SEGMENTS[0][0],
    *(high for _, high, _, _ in NOAA_CNS_SEGMENTS),
)

# Usable fraction of single-cylinder capacity ("all" retains a 10% safety margin).
_RESERVE_USABLE_FRACTIONS: Dict[str, float] = {
    "thirds": 2.0 / 3.0,
    "half": 0.50,
    "all": 0.90,
}

# Standard Cylinder Library
STANDARD_CYLINDERS: Dict[str, Dict[str, Any]] = {
    "AL40": {"name": "Aluminum 40 Stage", "rated_cuft": 40.0, "rated_psi": 3000.0, "water_liters": 5.7, "rated_bar": 207.0},
    "AL80": {"name": "Aluminum 80", "rated_cuft": 77.4, "rated_psi": 3000.0, "water_liters": 11.1, "rated_bar": 207.0},
    "LP85": {"name": "Low Pressure Steel 85", "rated_cuft": 85.0, "rated_psi": 2640.0, "water_liters": 13.4, "rated_bar": 182.0},
    "LP108": {"name": "Low Pressure Steel 108", "rated_cuft": 108.0, "rated_psi": 2640.0, "water_liters": 17.0, "rated_bar": 182.0},
    "HP100": {"name": "High Pressure Steel 100", "rated_cuft": 100.0, "rated_psi": 3442.0, "water_liters": 12.9, "rated_bar": 237.0},
    "HP120": {"name": "High Pressure Steel 120", "rated_cuft": 120.0, "rated_psi": 3442.0, "water_liters": 15.3, "rated_bar": 237.0},
    "2xAL80": {"name": "Doubles Aluminum 80", "rated_cuft": 154.8, "rated_psi": 3000.0, "water_liters": 22.2, "rated_bar": 207.0},
    "2xLP85": {"name": "Doubles Steel LP85", "rated_cuft": 170.0, "rated_psi": 2640.0, "water_liters": 26.8, "rated_bar": 182.0},
    "2xLP108": {"name": "Doubles Steel LP108", "rated_cuft": 216.0, "rated_psi": 2640.0, "water_liters": 34.0, "rated_bar": 182.0},
    "2xHP100": {"name": "Doubles Steel HP100", "rated_cuft": 200.0, "rated_psi": 3442.0, "water_liters": 25.8, "rated_bar": 237.0},
    "3L_200": {"name": "3L CCR Cylinder", "rated_cuft": 21.2, "rated_psi": 2900.0, "water_liters": 3.0, "rated_bar": 200.0},
    "7L_232": {"name": "7L Euro Stage", "rated_cuft": 57.3, "rated_psi": 3365.0, "water_liters": 7.0, "rated_bar": 232.0},
    "12L_232": {"name": "Single 12L Euro", "rated_cuft": 98.3, "rated_psi": 3365.0, "water_liters": 12.0, "rated_bar": 232.0},
    "D12_232": {"name": "Twin 2x12L Euro Doubles", "rated_cuft": 196.6, "rated_psi": 3365.0, "water_liters": 24.0, "rated_bar": 232.0},
}

STANDARD_AGENCY_MIXES: List[Dict[str, Any]] = [
    {"name": "EAN32", "f_o2": 0.32, "f_he": 0.00},
    {"name": "EAN30", "f_o2": 0.30, "f_he": 0.00},
    {"name": "Air (21%)", "f_o2": 0.21, "f_he": 0.00},
    {"name": "Tx 21/35", "f_o2": 0.21, "f_he": 0.35},
    {"name": "Tx 18/45", "f_o2": 0.18, "f_he": 0.45},
    {"name": "Tx 15/55", "f_o2": 0.15, "f_he": 0.55},
    {"name": "Tx 13/54", "f_o2": 0.13, "f_he": 0.54},
    {"name": "Tx 12/60", "f_o2": 0.12, "f_he": 0.60},
    {"name": "Tx 10/70", "f_o2": 0.10, "f_he": 0.70},
]


class DivePlannerValidationError(ValueError):
    """Raised when user inputs violate physical or algorithmic constraints."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(f"[{code}] {message}")
        self.code = code
        self.message = message


def _require_finite(name: str, value: Any, code: str = "ERR_NUMERIC") -> float:
    """Validates that a numeric parameter is a finite real number (rejecting NaN, Inf, and booleans)."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise DivePlannerValidationError(
            code, f"Parameter '{name}' must be a finite number, got {type(value).__name__}."
        )
    fval = float(value)
    if not math.isfinite(fval):
        raise DivePlannerValidationError(
            code, f"Parameter '{name}' must be finite, got {value}."
        )
    return fval


def get_zhl16c_table(
    comp1_variant: str = "1b",
) -> List[Tuple[str, float, float, float, float, float, float]]:
    """Returns the 16-compartment Bühlmann ZH-L16C parameter list."""
    if comp1_variant not in ("1b", "1"):
        raise DivePlannerValidationError(
            "ERR_COMP1_VARIANT",
            f"Unsupported ZH-L16C compartment 1 variant '{comp1_variant}'. Must be '1b' or '1'.",
        )
    first = ZHL16C_COMP_1B if comp1_variant == "1b" else ZHL16C_COMP_1A
    return [first] + ZHL16C_COMPARTMENTS_2_TO_16


def get_hydrostatic_gradient_bar(depth_units: str = "feet", water_type: str = "salt") -> float:
    """Returns hydrostatic pressure change in bar per unit of depth."""
    if depth_units not in ("feet", "meters"):
        raise DivePlannerValidationError(
            "ERR_UNITS", f"depth_units must be 'feet' or 'meters', got '{depth_units}'."
        )
    if water_type not in ("salt", "fresh"):
        raise DivePlannerValidationError(
            "ERR_WATER_TYPE", f"water_type must be 'salt' or 'fresh', got '{water_type}'."
        )
    if depth_units == "feet":
        return K_FSW_BAR if water_type == "salt" else K_FFW_BAR
    return K_MSW_BAR if water_type == "salt" else K_MFW_BAR


def surface_pressure_bar(elevation_ft: float = 0.0) -> float:
    """Computes ISA barometric surface pressure in bar for an elevation in feet."""
    elevation_ft = _require_finite("elevation_ft", elevation_ft, "ERR_ELEVATION")
    if elevation_ft < 0.0 or elevation_ft > 15000.0:
        raise DivePlannerValidationError(
            "ERR_ELEVATION",
            f"Dive site elevation must be between 0 and 15000 ft, got {elevation_ft}.",
        )
    h_m = elevation_ft * 0.3048
    return P0_BAR * math.pow(1.0 - 2.25577e-5 * h_m, 5.25588)


def depth_to_ambient_bar(
    depth: float,
    p_surf_bar: float = P0_BAR,
    depth_units: str = "feet",
    water_type: str = "salt",
) -> float:
    """Converts gauge depth to absolute ambient pressure in bar."""
    depth = _require_finite("depth", depth, "ERR_DEPTH_TIME")
    p_surf_bar = _require_finite("p_surf_bar", p_surf_bar, "ERR_PRESSURE")
    if depth < -1e-6:
        raise DivePlannerValidationError("ERR_DEPTH_TIME", f"Depth cannot be negative: {depth}.")
    k = get_hydrostatic_gradient_bar(depth_units, water_type)
    return p_surf_bar + max(0.0, depth) * k


def ambient_bar_to_depth(
    p_amb_bar: float,
    p_surf_bar: float = P0_BAR,
    depth_units: str = "feet",
    water_type: str = "salt",
) -> float:
    """Converts absolute ambient pressure in bar to gauge depth."""
    p_amb_bar = _require_finite("p_amb_bar", p_amb_bar, "ERR_PRESSURE")
    p_surf_bar = _require_finite("p_surf_bar", p_surf_bar, "ERR_PRESSURE")
    k = get_hydrostatic_gradient_bar(depth_units, water_type)
    return max(0.0, (p_amb_bar - p_surf_bar) / k)


def validate_gas_fractions(f_o2: float, f_he: float, label: str = "Gas") -> float:
    """Validates O2 and He fractions and returns the N2 fraction."""
    f_o2 = _require_finite(f"{label}.f_o2", f_o2, "ERR_GAS_FRACTIONS")
    f_he = _require_finite(f"{label}.f_he", f_he, "ERR_GAS_FRACTIONS")
    if f_o2 < 0.01 or f_o2 > 1.000001:
        raise DivePlannerValidationError(
            "ERR_GAS_FRACTIONS", f"{label} oxygen fraction must be in [0.01, 1.0], got {f_o2:.4f}."
        )
    if f_he < -1e-6 or f_he > 0.990001:
        raise DivePlannerValidationError(
            "ERR_GAS_FRACTIONS", f"{label} helium fraction must be in [0.0, 0.99], got {f_he:.4f}."
        )
    if f_o2 + f_he > 1.0001:
        raise DivePlannerValidationError(
            "ERR_GAS_FRACTIONS",
            f"{label} O2 ({f_o2*100:.1f}%) + He ({f_he*100:.1f}%) exceeds 100%.",
        )
    return max(0.0, 1.0 - f_o2 - f_he)


def format_gas_name(f_o2: float, f_he: float) -> str:
    """Formats standard gas name (e.g., Air, EAN32, O2 100%, Tx 18/45)."""
    f_o2 = _require_finite("f_o2", f_o2, "ERR_GAS_FRACTIONS")
    f_he = _require_finite("f_he", f_he, "ERR_GAS_FRACTIONS")
    o2_pct = round(f_o2 * 100)
    he_pct = round(f_he * 100)
    if he_pct > 0:
        return f"Tx {o2_pct}/{he_pct}"
    if o2_pct == 21:
        return "Air (21%)"
    if o2_pct == 100:
        return "O2 100%"
    return f"EAN{o2_pct}"


def _alveolar_inert_unchecked(
    p_amb_bar: float,
    f_o2: float,
    f_he: float,
    f_n2: float,
    dive_mode: str,
    setpoint_bar: float,
) -> Tuple[float, float, float, float, float]:
    p_dry = max(0.0, p_amb_bar - P_H2O_BAR)
    if dive_mode == "OC":
        return p_dry * f_n2, p_dry * f_he, f_o2, f_n2, f_he

    p_o2_loop = min(setpoint_bar, p_amb_bar)
    f_inert_dil = f_n2 + f_he
    if f_inert_dil <= 1e-9 or p_amb_bar <= 1e-9:
        return 0.0, 0.0, 1.0, 0.0, 0.0

    n2_share = f_n2 / f_inert_dil
    he_share = f_he / f_inert_dil
    p_inert_alv = max(0.0, p_amb_bar - P_H2O_BAR - p_o2_loop)
    p_inert_loop = max(0.0, p_amb_bar - p_o2_loop)
    return (
        p_inert_alv * n2_share,
        p_inert_alv * he_share,
        p_o2_loop / p_amb_bar,
        (p_inert_loop / p_amb_bar) * n2_share,
        (p_inert_loop / p_amb_bar) * he_share,
    )


def alveolar_inert_pressures(
    p_amb_bar: float,
    f_o2: float,
    f_he: float,
    dive_mode: str = "OC",
    setpoint_bar: float = 1.2 * P0_BAR,
) -> Tuple[float, float, float, float, float]:
    """Computes alveolar inspired (P_i_N2, P_i_He) and loop fractions (F_O2_eff, F_N2_eff, F_He_eff).

    In OC mode:
      P_i_g = (P_amb - P_H2O) * F_g
    In CCR mode:
      P_O2_loop = min(setpoint_bar, P_amb)
      Remaining pressure (P_amb - P_O2_loop) is filled by the inert gases of the diluent
      in proportion to their diluent ratio.
    """
    p_amb_bar = _require_finite("p_amb_bar", p_amb_bar, "ERR_PRESSURE")
    setpoint_bar = _require_finite("setpoint_bar", setpoint_bar, "ERR_SETPOINT")
    if p_amb_bar < 0.0:
        raise DivePlannerValidationError("ERR_PRESSURE", f"Ambient pressure must be >= 0, got {p_amb_bar}.")
    if setpoint_bar < 0.0:
        raise DivePlannerValidationError("ERR_SETPOINT", f"Setpoint pressure must be >= 0, got {setpoint_bar}.")
    f_n2 = validate_gas_fractions(f_o2, f_he)
    if dive_mode not in ("OC", "CCR"):
        raise DivePlannerValidationError("ERR_MODE", f"Unsupported dive_mode: '{dive_mode}'.")
    return _alveolar_inert_unchecked(p_amb_bar, f_o2, f_he, f_n2, dive_mode, setpoint_bar)


def haldane_step(p_0: float, p_i0: float, half_time_min: float, dt_min: float) -> float:
    """Computes constant-depth (isobaric) tissue gas tension after dt_min using Haldane's equation."""
    if dt_min <= 0.0:
        return p_0
    k = LN2 / half_time_min
    return p_i0 + (p_0 - p_i0) * math.exp(-k * dt_min)


def schreiner_step(
    p_0: float,
    p_i0: float,
    p_i_end: float,
    half_time_min: float,
    dt_min: float,
) -> float:
    """Computes variable-depth tissue gas tension after dt_min using Schreiner's equation."""
    if dt_min <= 0.0:
        return p_0
    r = (p_i_end - p_i0) / dt_min
    if abs(r) < 1e-12:
        return haldane_step(p_0, p_i0, half_time_min, dt_min)
    k = LN2 / half_time_min
    return p_i0 + r * (dt_min - 1.0 / k) - (p_i0 - p_0 - r / k) * math.exp(-k * dt_min)


def compartment_ceiling_bar(
    p_n2: float,
    p_he: float,
    a_n2: float,
    b_n2: float,
    a_he: float,
    b_he: float,
    gf: float,
) -> Tuple[float, float, float]:
    """Computes Erik Baker's Gradient Factor tolerated ambient pressure (ceiling) in bar.

    Returns (p_amb_tol_bar, a_weighted, b_weighted).
    """
    p_total = p_n2 + p_he
    if p_total <= 1e-12:
        return 0.0, a_n2, b_n2
    a_w = (a_n2 * p_n2 + a_he * p_he) / p_total
    b_w = (b_n2 * p_n2 + b_he * p_he) / p_total
    denom = gf / b_w - gf + 1.0
    p_tol = (p_total - a_w * gf) / denom
    return max(0.0, p_tol), a_w, b_w


def compartment_instantaneous_gf(
    p_n2: float,
    p_he: float,
    a_n2: float,
    b_n2: float,
    a_he: float,
    b_he: float,
    p_amb_bar: float,
) -> float:
    """Computes the current fraction of the raw Bühlmann M-value gradient at p_amb_bar."""
    p_total = p_n2 + p_he
    if p_total <= 1e-12:
        return 0.0
    a_w = (a_n2 * p_n2 + a_he * p_he) / p_total
    b_w = (b_n2 * p_n2 + b_he * p_he) / p_total
    m_val = a_w + p_amb_bar / b_w
    if m_val <= p_amb_bar + 1e-9:
        return 0.0
    return (p_total - p_amb_bar) / (m_val - p_amb_bar)


# ---------------------------------------------------------------------------
# Oxygen Toxicity: NOAA CNS % and Lambertsen / Baker OTU
# ---------------------------------------------------------------------------
def noaa_t_lim_min(po2_ata: float) -> Optional[float]:
    """Returns NOAA single-exposure CNS time limit in minutes for a given PO2 in ATA."""
    if po2_ata <= 0.50:
        return None
    for _, high, m, b in NOAA_CNS_SEGMENTS:
        if po2_ata <= high + 1e-9:
            return max(1.0, m * po2_ata + b)
    # Above 1.60 ATA: severe exponential penalty beyond the 45-minute limit at 1.60 ATA
    return max(1.0, 45.0 * math.exp(-5.0 * (po2_ata - 1.60)))


def calculate_cns_segment(po2_start_ata: float, po2_end_ata: float, dt_min: float) -> float:
    """Calculates CNS % accumulated over a constant or linearly changing PO2 segment."""
    if dt_min <= 0.0:
        return 0.0
    if max(po2_start_ata, po2_end_ata) <= 0.50:
        return 0.0

    # Isobaric / constant PO2 segment
    if abs(po2_end_ata - po2_start_ata) < 1e-7:
        t_lim = noaa_t_lim_min(po2_start_ata)
        return 0.0 if t_lim is None else (dt_min / t_lim) * 100.0

    # Linearly varying PO2 segment: split across NOAA range boundaries
    p_min = min(po2_start_ata, po2_end_ata)
    p_max = max(po2_start_ata, po2_end_ata)
    total_dp = p_max - p_min
    cuts = [p_min, *(b_pt for b_pt in NOAA_CNS_BOUNDARIES if p_min + 1e-9 < b_pt < p_max - 1e-9), p_max]

    cns_total = 0.0
    for pa, pb in zip(cuts, cuts[1:]):
        sub_dt = dt_min * ((pb - pa) / total_dp)
        p_mid = 0.5 * (pa + pb)
        if p_mid <= 0.50:
            continue
        seg = next(
            ((m, b) for low, high, m, b in NOAA_CNS_SEGMENTS if low - 1e-9 <= p_mid <= high + 1e-9),
            None,
        )
        if seg is not None:
            seg_m, seg_b = seg
            r_o2 = (pb - pa) / sub_dt
            t_a = max(1.0, seg_m * pa + seg_b)
            t_b = max(1.0, seg_m * pb + seg_b)
            cns_total += (1.0 / (seg_m * r_o2)) * math.log(t_b / t_a) * 100.0
            continue
        t_mid = noaa_t_lim_min(p_mid)
        if t_mid is not None:
            cns_total += (sub_dt / t_mid) * 100.0
    return max(0.0, cns_total)


def decay_cns_surface_interval(cns_pct: float, surface_interval_min: float) -> float:
    """Decays accumulated CNS % across a surface interval using a 90-minute half-time."""
    if surface_interval_min <= 0.0:
        return max(0.0, cns_pct)
    return max(0.0, cns_pct * math.exp(-(LN2 / 90.0) * surface_interval_min))


def calculate_otu_segment(po2_start_ata: float, po2_end_ata: float, dt_min: float) -> float:
    """Calculates Pulmonary Oxygen Toxicity Units (OTU / UPTD) using Lambertsen / Baker equations."""
    if dt_min <= 0.0 or max(po2_start_ata, po2_end_ata) <= 0.50:
        return 0.0

    if abs(po2_end_ata - po2_start_ata) < 1e-7:
        if po2_start_ata <= 0.50:
            return 0.0
        return dt_min * math.pow((po2_start_ata - 0.50) / 0.50, 5.0 / 6.0)

    # If segment crosses 0.50 ATA threshold, clip to the active portion > 0.50 ATA
    p_low = min(po2_start_ata, po2_end_ata)
    p_high = max(po2_start_ata, po2_end_ata)
    active_dt = dt_min
    if p_low < 0.50:
        active_dt = dt_min * ((p_high - 0.50) / (p_high - p_low))
        p_low = 0.50

    if p_high - p_low < 1e-7:
        return active_dt * math.pow((p_high - 0.50) / 0.50, 5.0 / 6.0)

    term_high = math.pow((p_high - 0.50) / 0.50, 11.0 / 6.0)
    term_low = math.pow((p_low - 0.50) / 0.50, 11.0 / 6.0)
    return (3.0 * active_dt) / (11.0 * (p_high - p_low)) * (term_high - term_low)


# ---------------------------------------------------------------------------
# Diver Utility Tools 1, 2, 3, and 4
# ---------------------------------------------------------------------------
def _density_from_loop_fractions(
    f_o2_eff: float, f_n2_eff: float, f_he_eff: float, p_amb_bar: float
) -> Tuple[float, float, str]:
    rho_surf = f_o2_eff * RHO_O2_STP + f_n2_eff * RHO_N2_STP + f_he_eff * RHO_HE_STP
    rho_depth = rho_surf * (p_amb_bar / P0_BAR)
    # 1e-4 g/L slack avoids flagging values sitting right on the 5.2 / 6.2 g/L boundary.
    if rho_depth <= 5.2001:
        status = "NOMINAL"
    elif rho_depth <= 6.2001:
        status = "WARNING_HIGH_DENSITY"
    else:
        status = "CRITICAL_HYPERCAPNIA_RISK"
    return rho_surf, rho_depth, status


def calculate_gas_density_g_per_l(
    f_o2: float,
    f_he: float,
    p_amb_bar: float = P0_BAR,
    dive_mode: str = "OC",
    setpoint_bar: float = 1.2 * P0_BAR,
) -> Tuple[float, float, str]:
    """Calculates surface density (g/L), density at p_amb_bar (g/L), and UHMS/DAN status."""
    _, _, f_o2_eff, f_n2_eff, f_he_eff = alveolar_inert_pressures(
        p_amb_bar, f_o2, f_he, dive_mode=dive_mode, setpoint_bar=setpoint_bar
    )
    return _density_from_loop_fractions(f_o2_eff, f_n2_eff, f_he_eff, p_amb_bar)


def _format_mmss(minutes: float) -> str:
    mins, secs = divmod(int(round(minutes * 60)), 60)
    return f"{mins:02d}:{secs:02d}"


def _validate_unit_pair(depth_units: str, volume_units: str) -> None:
    if depth_units not in ("feet", "meters"):
        raise DivePlannerValidationError("ERR_UNITS", f"Invalid depth_units: {depth_units}")
    if volume_units not in ("cuft", "liters"):
        raise DivePlannerValidationError("ERR_UNITS", f"Invalid volume_units: {volume_units}")


def _standard_deco_gases(
    depth_units: str, role: str = "deco", name_prefix: str = ""
) -> List[GasMix]:
    is_feet = depth_units == "feet"
    return [
        GasMix(
            name=f"{name_prefix}EAN50",
            f_o2=0.50,
            f_he=0.0,
            role=role,
            max_po2=1.60,
            switch_depth=70.0 if is_feet else 21.0,
            cylinder_preset="AL80",
            start_pressure_psi=3000.0,
        ),
        GasMix(
            name=f"{name_prefix}O2 100%",
            f_o2=1.00,
            f_he=0.0,
            role=role,
            max_po2=1.60,
            switch_depth=20.0 if is_feet else 6.0,
            cylinder_preset="AL40",
            start_pressure_psi=3000.0,
        ),
    ]


def _unit_defaults(depth_units: str, volume_units: str) -> Dict[str, float]:
    """Returns physically consistent default stops, rates, RMVs, and depth limits for unit choices."""
    is_m = depth_units == "meters"
    is_l = volume_units == "liters"
    return {
        "stop_size": 3.0 if is_m else 10.0,
        "last_oc_stop": 3.0 if is_m else 10.0,
        "last_ccr_stop": 3.0 if is_m else 10.0,
        "descent_rate": 18.0 if is_m else 60.0,
        "ascent_rate": 9.0 if is_m else 30.0,
        "deco_ascent_rate": 9.0 if is_m else 30.0,
        "surface_ascent_rate": 3.0 if is_m else 10.0,
        "bottom_rmv": 20.0 if is_l else 0.75,
        "deco_rmv": 16.0 if is_l else 0.60,
        "bailout_bottom_rmv": 25.0 if is_l else 0.90,
        "bailout_deco_rmv": 20.0 if is_l else 0.70,
        "stressed_rmv": 28.0 if is_l else 1.00,
        "max_end": 30.0 if is_m else 100.0,
        "first_switch_depth": 21.0 if is_m else 70.0,
    }


def calculate_ead_end_mod_density(
    depth: float,
    f_o2: float,
    f_he: float,
    o2_narcotic: bool = True,
    max_po2_ata: float = 1.40,
    deco_po2_ata: float = 1.60,
    min_po2_ata: float = 0.16,
    max_end: Optional[float] = None,
    elevation_ft: float = 0.0,
    depth_units: str = "feet",
    water_type: str = "salt",
    dive_mode: str = "OC",
    setpoint_ata: float = 1.20,
) -> Dict[str, Any]:
    """Tool 1 & Tool 4: Computes MOD, MinOD, EAD, END, MND, Gas Density (g/L), and MDD."""
    if not isinstance(o2_narcotic, bool):
        raise DivePlannerValidationError("ERR_TYPE", f"o2_narcotic must be a boolean, got {o2_narcotic!r}.")
    if dive_mode not in ("OC", "CCR"):
        raise DivePlannerValidationError("ERR_MODE", f"Invalid dive_mode: {dive_mode}")
    f_n2 = validate_gas_fractions(f_o2, f_he)
    depth = _require_finite("depth", depth, "ERR_DEPTH_TIME")
    if depth < 0.0:
        raise DivePlannerValidationError("ERR_DEPTH_TIME", f"Depth must be >= 0, got {depth}.")
    max_po2_ata = _require_finite("max_po2_ata", max_po2_ata, "ERR_PO2")
    deco_po2_ata = _require_finite("deco_po2_ata", deco_po2_ata, "ERR_PO2")
    min_po2_ata = _require_finite("min_po2_ata", min_po2_ata, "ERR_PO2")
    setpoint_ata = _require_finite("setpoint_ata", setpoint_ata, "ERR_SETPOINT")
    if max_po2_ata <= 0.16 or max_po2_ata > 2.0:
        raise DivePlannerValidationError("ERR_PO2", f"Invalid max_po2_ata: {max_po2_ata}.")
    if deco_po2_ata <= 0.16 or deco_po2_ata > 2.0:
        raise DivePlannerValidationError("ERR_PO2", f"Invalid deco_po2_ata: {deco_po2_ata}.")
    if min_po2_ata <= 0.0 or min_po2_ata >= 1.0:
        raise DivePlannerValidationError("ERR_PO2", f"Invalid min_po2_ata: {min_po2_ata}.")
    if setpoint_ata < 0.40 or setpoint_ata > 1.60:
        raise DivePlannerValidationError("ERR_SETPOINT", f"Invalid setpoint_ata: {setpoint_ata}.")

    p_surf = surface_pressure_bar(elevation_ft)
    k = get_hydrostatic_gradient_bar(depth_units, water_type)
    if max_end is None:
        max_end = _unit_defaults(depth_units, "cuft")["max_end"]
    max_end = _require_finite("max_end", max_end, "ERR_DEPTH_TIME")
    if max_end <= 0.0:
        raise DivePlannerValidationError("ERR_DEPTH_TIME", f"max_end must be > 0, got {max_end}.")
    d_surf = p_surf / k
    p_amb = p_surf + depth * k

    setpoint_bar = setpoint_ata * P0_BAR
    _, _, f_o2_eff, f_n2_eff, f_he_eff = _alveolar_inert_unchecked(
        p_amb, f_o2, f_he, f_n2, dive_mode, setpoint_bar
    )

    # MOD & MinOD (based on cylinder mix for OC, or diluent for CCR)
    p_max_work_bar = max_po2_ata * P0_BAR / f_o2
    p_max_deco_bar = deco_po2_ata * P0_BAR / f_o2
    p_min_bar = min_po2_ata * P0_BAR / f_o2

    mod_working = max(0.0, (p_max_work_bar - p_surf) / k)
    mod_deco = max(0.0, (p_max_deco_bar - p_surf) / k)
    min_od = max(0.0, (p_min_bar - p_surf) / k) if f_o2 < 0.18 else 0.0

    # EAD (Nitrogen equivalent relative to Air 79% N2)
    ead = max(0.0, (depth + d_surf) * (f_n2_eff / AIR_F_N2) - d_surf)

    # END & MND
    if o2_narcotic:
        narc_frac = max(1e-6, 1.0 - f_he_eff)
        end_val = max(0.0, (depth + d_surf) * narc_frac - d_surf)
        mnd_val = max(0.0, ((max_end + d_surf) / max(1e-6, 1.0 - f_he)) - d_surf)
    else:
        end_val = ead
        mnd_val = (
            max(0.0, ((max_end + d_surf) * AIR_F_N2 / f_n2) - d_surf)
            if f_n2 > 1e-6
            else 1000.0
        )

    rho_surf, rho_depth, density_status = _density_from_loop_fractions(
        f_o2_eff, f_n2_eff, f_he_eff, p_amb
    )
    rho_oc_surf = f_o2 * RHO_O2_STP + f_n2 * RHO_N2_STP + f_he * RHO_HE_STP
    mdd_5_2 = max(0.0, (((5.2 / rho_oc_surf) * P0_BAR) - p_surf) / k)
    mdd_6_2 = max(0.0, (((6.2 / rho_oc_surf) * P0_BAR) - p_surf) / k)

    po2_at_depth_ata = (p_amb * f_o2_eff) / P0_BAR

    return {
        "depth": round(depth, 2),
        "depth_units": depth_units,
        "gas_name": format_gas_name(f_o2, f_he),
        "f_o2": round(f_o2, 4),
        "f_he": round(f_he, 4),
        "f_n2": round(f_n2, 4),
        "o2_narcotic": o2_narcotic,
        "ambient_pressure_bar": round(p_amb, 4),
        "ambient_pressure_ata": round(p_amb / P0_BAR, 4),
        "po2_at_depth_ata": round(po2_at_depth_ata, 3),
        "mod_working": round(mod_working, 1),
        "mod_deco": round(mod_deco, 1),
        "min_operating_depth": round(min_od, 1),
        "ead": round(ead, 1),
        "end": round(end_val, 1),
        "mnd": round(mnd_val, 1),
        "surface_density_g_l": round(rho_surf, 3),
        "density_at_depth_g_l": round(rho_depth, 2),
        "density_status": density_status,
        "mdd_5_2_g_l": round(mdd_5_2, 1),
        "mdd_6_2_g_l": round(mdd_6_2, 1),
        "safety_notice": SAFETY_VERIFICATION_NOTICE,
    }


def calculate_best_mix_for_depth(
    depth: float,
    max_po2_ata: float = 1.40,
    max_end: Optional[float] = None,
    max_density_g_l: float = 5.20,
    o2_narcotic: bool = True,
    elevation_ft: float = 0.0,
    depth_units: str = "feet",
    water_type: str = "salt",
    allow_helium: bool = True,
) -> Dict[str, Any]:
    """Tool 2: Computes Best Nitrox, Best Trimix, and closest Standard Agency Mix for depth."""
    if not isinstance(o2_narcotic, bool):
        raise DivePlannerValidationError("ERR_TYPE", f"o2_narcotic must be a boolean, got {o2_narcotic!r}.")
    if not isinstance(allow_helium, bool):
        raise DivePlannerValidationError("ERR_TYPE", f"allow_helium must be a boolean, got {allow_helium!r}.")
    p_surf = surface_pressure_bar(elevation_ft)
    k = get_hydrostatic_gradient_bar(depth_units, water_type)
    if max_end is None:
        max_end = _unit_defaults(depth_units, "cuft")["max_end"]
    depth = _require_finite("depth", depth, "ERR_DEPTH_TIME")
    max_po2_ata = _require_finite("max_po2_ata", max_po2_ata, "ERR_PO2")
    max_end = _require_finite("max_end", max_end, "ERR_DEPTH_TIME")
    max_density_g_l = _require_finite("max_density_g_l", max_density_g_l, "ERR_NUMERIC")
    if depth <= 0.0:
        raise DivePlannerValidationError("ERR_DEPTH_TIME", f"Target depth must be > 0, got {depth}.")
    if max_po2_ata <= 0.16 or max_po2_ata > 2.0:
        raise DivePlannerValidationError("ERR_PO2", f"Invalid max_po2_ata: {max_po2_ata}.")
    if max_end <= 0.0:
        raise DivePlannerValidationError("ERR_DEPTH_TIME", f"max_end must be > 0, got {max_end}.")
    if max_density_g_l <= 0.0:
        raise DivePlannerValidationError("ERR_NUMERIC", f"max_density_g_l must be > 0, got {max_density_g_l}.")

    d_surf = p_surf / k
    p_amb = depth_to_ambient_bar(depth, p_surf, depth_units, water_type)
    p_amb_ata = p_amb / P0_BAR

    # 1. Best O2 fraction (floored to whole percent so PO2 <= max_po2_ata)
    raw_f_o2 = min(1.0, max_po2_ata / p_amb_ata)
    f_o2_best = max(0.05, math.floor(raw_f_o2 * 100.0 + 1e-9) / 100.0)

    if allow_helium:
        # 2. Required Helium fraction for END constraint
        if o2_narcotic:
            f_he_narc = max(0.0, 1.0 - ((max_end + d_surf) / (depth + d_surf)))
        else:
            f_n2_max = min(1.0 - f_o2_best, AIR_F_N2 * ((max_end + d_surf) / (depth + d_surf)))
            f_he_narc = max(0.0, 1.0 - f_o2_best - f_n2_max)

        # 3. Required Helium fraction for Gas Density <= max_density_g_l
        target_rho_surf = max_density_g_l / p_amb_ata
        numer = f_o2_best * (RHO_O2_STP - RHO_N2_STP) + RHO_N2_STP - target_rho_surf
        denom = RHO_N2_STP - RHO_HE_STP
        f_he_dens = max(0.0, numer / denom)

        f_he_best = min(
            round(1.0 - f_o2_best, 2),
            math.ceil(max(f_he_narc, f_he_dens) * 100.0 - 1e-9) / 100.0,
        )
    else:
        f_he_best = 0.0

    f_n2_best = round(max(0.0, 1.0 - f_o2_best - f_he_best), 2)

    # Evaluate properties of the computed best mix
    best_props = calculate_ead_end_mod_density(
        depth=depth,
        f_o2=f_o2_best,
        f_he=f_he_best,
        o2_narcotic=o2_narcotic,
        max_po2_ata=max_po2_ata,
        max_end=max_end,
        elevation_ft=elevation_ft,
        depth_units=depth_units,
        water_type=water_type,
    )

    warnings: List[str] = []
    if not allow_helium:
        d_unit_short = "ft" if depth_units == "feet" else "m"
        if f_o2_best < AIR_F_O2:
            max_air_depth = max(0.0, (max_po2_ata * P0_BAR / AIR_F_O2 - p_surf) / k)
            warnings.append(
                f"TRIMIX_REQUIRED_FOR_PO2: {depth:.0f} {d_unit_short} at {max_po2_ata:.2f} ATA requires "
                f"{f_o2_best*100:.0f}% O2 (< 21% Air). Use Trimix (allow helium) or stay <= "
                f"{max_air_depth:.1f} {d_unit_short} on Air (21%)."
            )
        if best_props["end"] > max_end + 0.5:
            warnings.append(
                f"NARCOSIS_WARNING: END ({best_props['end']:.1f} {d_unit_short}) exceeds target max END "
                f"({max_end:.1f} {d_unit_short}) without helium."
            )
        if best_props["density_at_depth_g_l"] > 6.20:
            warnings.append(
                f"GAS_DENSITY_CRITICAL: Gas density ({best_props['density_at_depth_g_l']:.2f} g/L) "
                f"exceeds 6.20 g/L critical threshold without helium."
            )
        elif best_props["density_at_depth_g_l"] > max_density_g_l:
            warnings.append(
                f"GAS_DENSITY_CAUTION: Gas density ({best_props['density_at_depth_g_l']:.2f} g/L) "
                f"exceeds {max_density_g_l:.2f} g/L recommended threshold without helium."
            )

    # Find closest standard agency mix
    is_feet = depth_units == "feet"
    end_slack = 15.0 if is_feet else 5.0
    recommended_standard = None
    best_score = 1e9
    for candidate in STANDARD_AGENCY_MIXES:
        if not allow_helium and candidate["f_he"] > 1e-6:
            continue
        c_props = calculate_ead_end_mod_density(
            depth=depth,
            f_o2=candidate["f_o2"],
            f_he=candidate["f_he"],
            o2_narcotic=o2_narcotic,
            max_po2_ata=max_po2_ata,
            max_end=max_end,
            elevation_ft=elevation_ft,
            depth_units=depth_units,
            water_type=water_type,
        )
        end_ok = (not allow_helium) or (c_props["end"] <= max_end + end_slack)
        if c_props["po2_at_depth_ata"] > max_po2_ata + 0.02 or not end_ok:
            continue
        score = abs(candidate["f_o2"] - f_o2_best) * 2.0 + abs(candidate["f_he"] - f_he_best)
        if score >= best_score:
            continue
        best_score = score
        recommended_standard = {
            "name": candidate["name"],
            "f_o2": candidate["f_o2"],
            "f_he": candidate["f_he"],
            "f_n2": round(1.0 - candidate["f_o2"] - candidate["f_he"], 2),
            "po2_at_depth_ata": c_props["po2_at_depth_ata"],
            "end": c_props["end"],
            "density_at_depth_g_l": c_props["density_at_depth_g_l"],
            "mod_working": c_props["mod_working"],
        }

    # Auto-recommend decompression gases based on depth
    recommended_deco_gases: List[Dict[str, Any]] = []
    stop_inc = _unit_defaults(depth_units, "cuft")["stop_size"]
    if f_o2_best < 0.18:
        # Hypoxic bottom mix requires a travel/deep deco mix
        recommended_deco_gases.append({
            "name": "EAN32",
            "role": "travel",
            "f_o2": 0.32,
            "f_he": 0.0,
            "max_po2": 1.4,
            "switch_depth": math.floor((1.4 * P0_BAR / 0.32 - p_surf) / k / stop_inc) * stop_inc,
        })
    if depth >= (100.0 if is_feet else 30.0):
        for dg in _standard_deco_gases(depth_units):
            recommended_deco_gases.append({
                "name": dg.name,
                "role": dg.role,
                "f_o2": dg.f_o2,
                "f_he": dg.f_he,
                "max_po2": dg.max_po2,
                "switch_depth": dg.switch_depth,
            })

    return {
        "target_depth": depth,
        "depth_units": depth_units,
        "allow_helium": allow_helium,
        "best_nitrox_f_o2": f_o2_best if f_he_best == 0.0 else min(0.40, f_o2_best),
        "best_mix_name": format_gas_name(f_o2_best, f_he_best),
        "f_o2": f_o2_best,
        "f_he": f_he_best,
        "f_n2": f_n2_best,
        "is_hypoxic_at_surface": f_o2_best < 0.18,
        "properties_at_depth": {key: v for key, v in best_props.items() if key != "safety_notice"},
        "closest_standard_agency_mix": recommended_standard,
        "recommended_deco_gases": recommended_deco_gases,
        "warnings": warnings,
        "safety_notice": SAFETY_VERIFICATION_NOTICE,
    }


def virial_z_factor(p_bar: float, f_o2: float, f_he: float) -> float:
    """Computes Real-Gas Compressibility Factor Z(P_bar, mix) at 20 C."""
    f_n2 = max(0.0, 1.0 - f_o2 - f_he)
    b_o2, c_o2 = VIRIAL_COEFFS["O2"]
    b_n2, c_n2 = VIRIAL_COEFFS["N2"]
    b_he, c_he = VIRIAL_COEFFS["He"]
    z_o2 = 1.0 + b_o2 * p_bar + c_o2 * (p_bar ** 2)
    z_n2 = 1.0 + b_n2 * p_bar + c_n2 * (p_bar ** 2)
    z_he = 1.0 + b_he * p_bar + c_he * (p_bar ** 2)
    return f_o2 * z_o2 + f_n2 * z_n2 + f_he * z_he


CUFT_TO_LITERS: float = 28.316846592
CYLINDER_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,31}$")
UNSAFE_OBJECT_KEYS = frozenset({"__proto__", "constructor", "prototype"})


def validate_cylinder_id(cylinder_id: str) -> str:
    """Validates a cylinder preset identifier for safe CLI, JSON, and browser DOM usage."""
    if not isinstance(cylinder_id, str):
        raise DivePlannerValidationError("ERR_CYLINDER_ID", "Cylinder ID must be a string.")
    clean = cylinder_id.strip()
    if not clean or clean in UNSAFE_OBJECT_KEYS or not CYLINDER_ID_PATTERN.match(clean):
        raise DivePlannerValidationError(
            "ERR_CYLINDER_ID",
            f"Invalid cylinder ID '{cylinder_id}'. Use 1-32 ASCII characters matching [A-Za-z0-9._-] starting with a letter or digit.",
        )
    return clean


def build_cylinder_spec(
    name: str,
    rated_cuft: Optional[float] = None,
    rated_psi: Optional[float] = None,
    water_liters: Optional[float] = None,
    rated_bar: Optional[float] = None,
) -> Dict[str, Any]:
    """Builds and validates a complete cylinder specification, deriving 1:1 Imperial/Metric equivalents (or preserving explicit 4-value inputs)."""
    if not isinstance(name, str) or not name.strip():
        raise DivePlannerValidationError("ERR_CYLINDER_SPEC", "Cylinder display name cannot be empty.")
    clean_name = name.strip()[:64]

    has_cuft = rated_cuft is not None
    has_psi = rated_psi is not None
    has_liters = water_liters is not None
    has_bar = rated_bar is not None

    if not (has_psi or has_bar):
        raise DivePlannerValidationError(
            "ERR_CYLINDER_SPEC",
            "Must provide working pressure via --rated-psi (Imperial) or --rated-bar (Metric).",
        )
    if not (has_cuft or has_liters):
        raise DivePlannerValidationError(
            "ERR_CYLINDER_SPEC",
            "Must provide cylinder capacity via --rated-cuft (Imperial) or --water-liters (Metric).",
        )

    r_psi = _require_finite("rated_psi", rated_psi, "ERR_CYLINDER_SPEC") if has_psi else None
    r_bar = _require_finite("rated_bar", rated_bar, "ERR_CYLINDER_SPEC") if has_bar else None
    r_cuft = _require_finite("rated_cuft", rated_cuft, "ERR_CYLINDER_SPEC") if has_cuft else None
    w_liters = _require_finite("water_liters", water_liters, "ERR_CYLINDER_SPEC") if has_liters else None

    if r_psi is not None and r_bar is None:
        r_bar = round(r_psi * (P0_BAR / P0_PSI), 1)
    elif r_bar is not None and r_psi is None:
        r_psi = round(r_bar * (P0_PSI / P0_BAR), 1)

    assert r_psi is not None and r_bar is not None
    if r_psi < 100.0 or r_psi > 6000.0:
        raise DivePlannerValidationError("ERR_CYLINDER_SPEC", f"rated_psi must be between 100 and 6000 psi, got {r_psi}.")
    if r_bar < 10.0 or r_bar > 420.0:
        raise DivePlannerValidationError("ERR_CYLINDER_SPEC", f"rated_bar must be between 10 and 420 bar, got {r_bar}.")

    if r_cuft is not None and w_liters is None:
        if r_cuft <= 0.0 or r_cuft > 1000.0:
            raise DivePlannerValidationError("ERR_CYLINDER_SPEC", f"rated_cuft must be in (0, 1000], got {r_cuft}.")
        w_liters = round((r_cuft * CUFT_TO_LITERS) / (r_bar / P0_BAR), 2)
    elif w_liters is not None and r_cuft is None:
        if w_liters <= 0.0 or w_liters > 200.0:
            raise DivePlannerValidationError("ERR_CYLINDER_SPEC", f"water_liters must be in (0, 200], got {w_liters}.")
        r_cuft = round((w_liters * (r_bar / P0_BAR)) / CUFT_TO_LITERS, 1)

    assert r_cuft is not None and w_liters is not None
    if r_cuft <= 0.0 or r_cuft > 1000.0:
        raise DivePlannerValidationError("ERR_CYLINDER_SPEC", f"rated_cuft must be in (0, 1000], got {r_cuft}.")
    if w_liters <= 0.0 or w_liters > 200.0:
        raise DivePlannerValidationError("ERR_CYLINDER_SPEC", f"water_liters must be in (0, 200], got {w_liters}.")

    return {
        "name": clean_name,
        "rated_cuft": round(r_cuft, 1),
        "rated_psi": round(r_psi, 1),
        "water_liters": round(w_liters, 2),
        "rated_bar": round(r_bar, 1),
    }


def _calculate_cylinder_fill_capacity_with_catalog(
    catalog: Dict[str, Dict[str, Any]],
    cylinder_preset: str,
    fill_pressure: float,
    pressure_units: str,
    f_o2: float,
    f_he: float,
    custom_rated_cuft: Optional[float] = None,
    custom_rated_psi: Optional[float] = None,
    custom_water_liters: Optional[float] = None,
) -> Dict[str, Any]:
    if custom_rated_cuft is not None:
        custom_rated_cuft = _require_finite("custom_rated_cuft", custom_rated_cuft, "ERR_CYLINDER_SPEC")
        if custom_rated_cuft <= 0.0:
            raise DivePlannerValidationError(
                "ERR_CYLINDER_SPEC", f"custom_rated_cuft must be > 0, got {custom_rated_cuft}."
            )
    if custom_rated_psi is not None:
        custom_rated_psi = _require_finite("custom_rated_psi", custom_rated_psi, "ERR_CYLINDER_SPEC")
        if custom_rated_psi <= 0.0:
            raise DivePlannerValidationError(
                "ERR_CYLINDER_SPEC", f"custom_rated_psi must be > 0, got {custom_rated_psi}."
            )
    if custom_water_liters is not None:
        custom_water_liters = _require_finite("custom_water_liters", custom_water_liters, "ERR_CYLINDER_SPEC")
        if custom_water_liters <= 0.0:
            raise DivePlannerValidationError(
                "ERR_CYLINDER_SPEC", f"custom_water_liters must be > 0, got {custom_water_liters}."
            )

    if cylinder_preset in catalog:
        spec = catalog[cylinder_preset].copy()
    elif any(v is not None for v in (custom_rated_cuft, custom_rated_psi, custom_water_liters)):
        spec = STANDARD_CYLINDERS["AL80"].copy()
    else:
        raise DivePlannerValidationError(
            "ERR_CYLINDER_ID",
            f"Unknown cylinder preset '{cylinder_preset}'. Run 'cylinders --action list' to view available types or 'cylinders --action save' to add a custom cylinder.",
        )

    if custom_rated_cuft is not None:
        spec["rated_cuft"] = custom_rated_cuft
    if custom_rated_psi is not None:
        spec["rated_psi"] = custom_rated_psi
        spec["rated_bar"] = custom_rated_psi * (P0_BAR / P0_PSI)
    if custom_water_liters is not None:
        spec["water_liters"] = custom_water_liters

    if pressure_units == "psi":
        fill_psi = fill_pressure
        fill_bar = fill_pressure / P0_PSI * P0_BAR
    elif pressure_units == "bar":
        fill_bar = fill_pressure
        fill_psi = fill_pressure / P0_BAR * P0_PSI
    else:
        raise DivePlannerValidationError("ERR_UNITS", f"Unsupported pressure_units: {pressure_units}")

    ideal_cuft = spec["rated_cuft"] * (fill_psi / spec["rated_psi"])
    ideal_liters = spec["water_liters"] * (fill_bar / P0_BAR)

    z_fill = virial_z_factor(fill_bar, f_o2, f_he)
    z_rated = virial_z_factor(spec["rated_bar"], f_o2, f_he)
    real_cuft = ideal_cuft * (z_rated / z_fill)
    real_liters = ideal_liters * (1.0 / z_fill)

    return {
        "cylinder_preset": cylinder_preset,
        "cylinder_name": spec["name"],
        "fill_pressure_psi": round(fill_psi, 1),
        "fill_pressure_bar": round(fill_bar, 1),
        "water_volume_liters": spec["water_liters"],
        "z_factor_at_fill": round(z_fill, 4),
        "ideal_volume_cuft": round(ideal_cuft, 1),
        "real_volume_cuft": round(real_cuft, 1),
        "ideal_volume_liters": round(ideal_liters, 1),
        "real_volume_liters": round(real_liters, 1),
    }


def _cylinder_ideal_volume(
    catalog: Dict[str, Dict[str, Any]],
    cylinder_preset: str,
    fill_pressure_psi: float,
    f_o2: float,
    f_he: float,
    volume_units: str,
) -> Tuple[Dict[str, Any], float]:
    validate_gas_fractions(f_o2, f_he)
    fill_pressure_psi = _require_finite("fill_pressure", fill_pressure_psi, "ERR_PRESSURE")
    if fill_pressure_psi <= 0.0:
        raise DivePlannerValidationError("ERR_PRESSURE", f"Fill pressure must be > 0, got {fill_pressure_psi}.")
    cap = _calculate_cylinder_fill_capacity_with_catalog(
        catalog=catalog,
        cylinder_preset=cylinder_preset,
        fill_pressure=fill_pressure_psi,
        pressure_units="psi",
        f_o2=f_o2,
        f_he=f_he,
    )
    return cap, cap["ideal_volume_cuft"] if volume_units == "cuft" else cap["ideal_volume_liters"]


def calculate_cylinder_fill_capacity(
    cylinder_preset: str = "AL80",
    fill_pressure: float = 3000.0,
    pressure_units: str = "psi",
    f_o2: float = 0.21,
    f_he: float = 0.0,
    custom_rated_cuft: Optional[float] = None,
    custom_rated_psi: Optional[float] = None,
    custom_water_liters: Optional[float] = None,
    profiles_file: Optional[Path] = None,
) -> Dict[str, Any]:
    """Tool 3 Mode D: Calculates Ideal and Real-Gas (Z-factor) deliverable volume of a cylinder."""
    validate_gas_fractions(f_o2, f_he)
    fill_pressure = _require_finite("fill_pressure", fill_pressure, "ERR_PRESSURE")
    if fill_pressure <= 0.0:
        raise DivePlannerValidationError("ERR_PRESSURE", f"Fill pressure must be > 0, got {fill_pressure}.")
    return _calculate_cylinder_fill_capacity_with_catalog(
        catalog=get_cylinder_catalog(profiles_file),
        cylinder_preset=cylinder_preset,
        fill_pressure=fill_pressure,
        pressure_units=pressure_units,
        f_o2=f_o2,
        f_he=f_he,
        custom_rated_cuft=custom_rated_cuft,
        custom_rated_psi=custom_rated_psi,
        custom_water_liters=custom_water_liters,
    )


def calculate_gas_blender(
    mode: str = "partial_pressure",
    start_pressure: float = 0.0,
    start_f_o2: float = 0.21,
    start_f_he: float = 0.0,
    target_pressure: float = 3000.0,
    target_f_o2: float = 0.32,
    target_f_he: float = 0.0,
    topup_f_o2: float = 0.21,
    topup_f_he: float = 0.0,
    pressure_units: str = "psi",
    cylinder_preset: str = "2xLP85",
    profiles_file: Optional[Path] = None,
) -> Dict[str, Any]:
    """Tool 3 (Modes A, B, C, D): Nitrox/Trimix Partial-Pressure Blender, Top-Up, and Fill Capacity."""
    if mode not in ("partial_pressure", "topup_result"):
        raise DivePlannerValidationError("ERR_MODE", f"Unsupported blend mode '{mode}'.")
    start_f_n2 = validate_gas_fractions(start_f_o2, start_f_he, "Starting Gas")
    target_f_n2 = validate_gas_fractions(target_f_o2, target_f_he, "Target Gas")
    topup_f_n2 = validate_gas_fractions(topup_f_o2, topup_f_he, "Top-Up Gas")

    start_pressure = _require_finite("start_pressure", start_pressure, "ERR_PRESSURE")
    target_pressure = _require_finite("target_pressure", target_pressure, "ERR_PRESSURE")
    if start_pressure < 0.0 or target_pressure <= 0.0:
        raise DivePlannerValidationError(
            "ERR_PRESSURE",
            f"Invalid pressures: start={start_pressure}, target={target_pressure}.",
        )

    if mode == "topup_result":
        if target_pressure <= start_pressure:
            raise DivePlannerValidationError(
                "ERR_PRESSURE",
                f"Top-up final pressure ({target_pressure}) must exceed start pressure ({start_pressure}).",
            )
        dp = target_pressure - start_pressure
        final_o2 = (start_pressure * start_f_o2 + dp * topup_f_o2) / target_pressure
        final_he = (start_pressure * start_f_he + dp * topup_f_he) / target_pressure
        final_n2 = max(0.0, 1.0 - final_o2 - final_he)
        cap = calculate_cylinder_fill_capacity(
            cylinder_preset=cylinder_preset,
            fill_pressure=target_pressure,
            pressure_units=pressure_units,
            f_o2=final_o2,
            f_he=final_he,
            profiles_file=profiles_file,
        )
        props = calculate_ead_end_mod_density(
            depth=100.0,
            f_o2=final_o2,
            f_he=final_he,
        )
        return {
            "mode": "topup_result",
            "pressure_units": pressure_units,
            "start_pressure": round(start_pressure, 1),
            "final_pressure": round(target_pressure, 1),
            "added_topup_pressure": round(dp, 1),
            "resulting_mix_name": format_gas_name(final_o2, final_he),
            "resulting_f_o2": round(final_o2, 4),
            "resulting_f_he": round(final_he, 4),
            "resulting_f_n2": round(final_n2, 4),
            "mod_working_fsw": props["mod_working"],
            "mod_deco_fsw": props["mod_deco"],
            "cylinder_capacity": cap,
            "safety_notice": SAFETY_VERIFICATION_NOTICE,
        }

    # Mode A: Partial-Pressure Blending (He + O2 + Top-Up Gas with Bleed-Down check)
    if topup_f_n2 <= 1e-6:
        raise DivePlannerValidationError(
            "ERR_BLEND_IMPOSSIBLE", "Top-up gas must contain nitrogen to balance the blend."
        )

    def _max_retainable_pressure(start_f: float, target_f: float, topup_f: float) -> float:
        # Cap retained fill using excess fraction relative to the N2-balancing top-up mix.
        ratio = topup_f / topup_f_n2
        denom = start_f - start_f_n2 * ratio
        if denom <= 1e-6:
            return float("inf")
        numer = target_f - target_f_n2 * ratio
        return max(0.0, target_pressure * (numer / denom))

    p_max_he = _max_retainable_pressure(start_f_he, target_f_he, topup_f_he)
    p_max_n2 = (
        target_pressure * (target_f_n2 / start_f_n2)
        if start_f_n2 > 1e-6
        else float("inf")
    )
    p_max_o2 = _max_retainable_pressure(start_f_o2, target_f_o2, topup_f_o2)

    p_init = max(0.0, min(start_pressure, target_pressure, p_max_he, p_max_n2, p_max_o2))
    bleed_down = max(0.0, start_pressure - p_init)

    dp_top = (target_pressure * target_f_n2 - p_init * start_f_n2) / topup_f_n2
    dp_he = target_pressure * target_f_he - p_init * start_f_he - dp_top * topup_f_he
    p_after_he = p_init + dp_he
    dp_o2 = target_pressure - p_after_he - dp_top

    if dp_he < -0.5 or dp_o2 < -0.5 or dp_top < -0.5:
        raise DivePlannerValidationError(
            "ERR_BLEND_IMPOSSIBLE",
            (
                f"Target mix {format_gas_name(target_f_o2, target_f_he)} cannot be blended using "
                f"top-up gas {format_gas_name(topup_f_o2, topup_f_he)} "
                f"(computed dP_He={dp_he:.1f}, dP_O2={dp_o2:.1f}, dP_top={dp_top:.1f})."
            ),
        )

    dp_he = max(0.0, dp_he)
    dp_o2 = max(0.0, dp_o2)
    dp_top = max(0.0, target_pressure - p_init - dp_he - dp_o2)

    # Continuous nitrox stick alternative after adding Helium
    rem_after_he = target_pressure - (p_init + dp_he)
    continuous_nitrox_f_o2 = (
        (target_pressure * target_f_o2 - p_init * start_f_o2) / rem_after_he
        if rem_after_he > 1e-6
        else 0.0
    )

    # Real-gas Z-factor corrected step pressures
    to_bar = (P0_BAR / P0_PSI) if pressure_units == "psi" else 1.0
    z_target = virial_z_factor(target_pressure * to_bar, target_f_o2, target_f_he)
    z_he_step = virial_z_factor(max(1.0, p_after_he * to_bar), 0.0, 1.0)
    real_dp_he = dp_he * (z_he_step / z_target)

    cap = calculate_cylinder_fill_capacity(
        cylinder_preset=cylinder_preset,
        fill_pressure=target_pressure,
        pressure_units=pressure_units,
        f_o2=target_f_o2,
        f_he=target_f_he,
        profiles_file=profiles_file,
    )

    return {
        "mode": "partial_pressure",
        "pressure_units": pressure_units,
        "target_mix_name": format_gas_name(target_f_o2, target_f_he),
        "start_pressure": round(start_pressure, 1),
        "bleed_down_amount": round(bleed_down, 1),
        "usable_initial_pressure": round(p_init, 1),
        "add_helium": round(dp_he, 1),
        "pressure_after_helium": round(p_init + dp_he, 1),
        "add_oxygen": round(dp_o2, 1),
        "pressure_after_oxygen": round(p_init + dp_he + dp_o2, 1),
        "add_topup_air": round(dp_top, 1),
        "final_target_pressure": round(target_pressure, 1),
        "real_gas_z_adjusted_helium": round(real_dp_he, 1),
        "continuous_nitrox_stick_f_o2_needed": round(continuous_nitrox_f_o2, 4),
        "cylinder_capacity": cap,
        "safety_notice": SAFETY_VERIFICATION_NOTICE,
    }


# ---------------------------------------------------------------------------
# Full ZH-L16C + Gradient Factors Dive Planner Data Structures & Solver
# ---------------------------------------------------------------------------
@dataclass
class GasMix:
    name: str
    f_o2: float
    f_he: float
    role: str = "bottom"  # bottom | travel | deco | diluent | bailout
    max_po2: float = 1.40
    switch_depth: Optional[float] = None
    cylinder_preset: str = "AL80"
    start_pressure_psi: float = 3000.0
    enabled: bool = True

    @property
    def f_n2(self) -> float:
        return validate_gas_fractions(self.f_o2, self.f_he, self.name)


@dataclass
class DiveConfig:
    dive_mode: str = "OC"  # "OC" or "CCR"
    include_bailout: bool = True
    zhl16c_comp1_variant: str = "1b"  # "1b" or "1"
    gf_low: float = 30.0
    gf_high: float = 85.0
    o2_narcotic: bool = True
    depth_units: str = "feet"  # "feet" or "meters"
    volume_units: str = "cuft"  # "cuft" or "liters"
    pressure_units: str = "psi"  # "psi" or "bar"
    setpoint_units: str = "ATA"  # "ATA" or "BAR"
    elevation_ft: float = 0.0
    water_type: str = "salt"  # "salt" or "fresh"
    stop_size: Optional[float] = None
    last_oc_stop: Optional[float] = None
    last_ccr_stop: Optional[float] = None
    min_stop_time_sec: int = 60
    descent_rate: Optional[float] = None
    ascent_rate: Optional[float] = None
    deco_ascent_rate: Optional[float] = None
    surface_ascent_rate: Optional[float] = None
    bottom_rmv: Optional[float] = None
    deco_rmv: Optional[float] = None
    ccr_setpoint_bottom: float = 1.20
    ccr_setpoint_deco: float = 1.30
    segments: List[Dict[str, Any]] = field(default_factory=lambda: [{"depth": 150.0, "time_min": 25.0}])
    oc_gases: List[GasMix] = field(default_factory=list)
    ccr_diluent: Optional[GasMix] = None
    bailout_gases: List[GasMix] = field(default_factory=list)

    def __post_init__(self) -> None:
        defs = _unit_defaults(self.depth_units, self.volume_units)
        for attr in (
            "stop_size",
            "last_oc_stop",
            "last_ccr_stop",
            "descent_rate",
            "ascent_rate",
            "deco_ascent_rate",
            "surface_ascent_rate",
            "bottom_rmv",
            "deco_rmv",
        ):
            if getattr(self, attr) is None:
                setattr(self, attr, defs[attr])

    def validate(self) -> None:
        if self.dive_mode not in ("OC", "CCR"):
            raise DivePlannerValidationError("ERR_MODE", f"Invalid dive_mode: {self.dive_mode}")
        if not isinstance(self.include_bailout, bool):
            raise DivePlannerValidationError(
                "ERR_TYPE", f"include_bailout must be a boolean, got {self.include_bailout!r}."
            )
        if not isinstance(self.o2_narcotic, bool):
            raise DivePlannerValidationError(
                "ERR_TYPE", f"o2_narcotic must be a boolean, got {self.o2_narcotic!r}."
            )
        if self.zhl16c_comp1_variant not in ("1b", "1"):
            raise DivePlannerValidationError(
                "ERR_COMP1_VARIANT",
                f"Unsupported ZH-L16C compartment 1 variant '{self.zhl16c_comp1_variant}'. Must be '1b' or '1'.",
            )
        if self.depth_units not in ("feet", "meters"):
            raise DivePlannerValidationError("ERR_UNITS", f"Invalid depth_units: {self.depth_units}")
        if self.volume_units not in ("cuft", "liters"):
            raise DivePlannerValidationError("ERR_UNITS", f"Invalid volume_units: {self.volume_units}")
        if self.pressure_units not in ("psi", "bar"):
            raise DivePlannerValidationError("ERR_UNITS", f"Invalid pressure_units: {self.pressure_units}")
        if self.setpoint_units not in ("ATA", "BAR"):
            raise DivePlannerValidationError("ERR_UNITS", f"Invalid setpoint_units: {self.setpoint_units}")
        if self.water_type not in ("salt", "fresh"):
            raise DivePlannerValidationError("ERR_WATER_TYPE", f"Invalid water_type: {self.water_type}")

        gf_low = _require_finite("gf_low", self.gf_low, "ERR_GF_RANGE")
        gf_high = _require_finite("gf_high", self.gf_high, "ERR_GF_RANGE")
        if gf_low < 1.0 or gf_high > 100.0 or gf_low > gf_high:
            raise DivePlannerValidationError(
                "ERR_GF_RANGE",
                f"Invalid Gradient Factors: GF Low ({gf_low}%) must be in [1, GF High] and GF High ({gf_high}%) <= 100%.",
            )

        if isinstance(self.min_stop_time_sec, bool) or not isinstance(self.min_stop_time_sec, int):
            raise DivePlannerValidationError(
                "ERR_STOP_INTERVAL",
                f"min_stop_time_sec must be an integer between 1 and 60, got {self.min_stop_time_sec!r}.",
            )
        if not (1 <= self.min_stop_time_sec <= 60):
            raise DivePlannerValidationError(
                "ERR_STOP_INTERVAL",
                f"min_stop_time_sec must be between 1s minimum and 60s (1 min) maximum, got {self.min_stop_time_sec}.",
            )

        for sp_name, sp_val in [
            ("ccr_setpoint_bottom", self.ccr_setpoint_bottom),
            ("ccr_setpoint_deco", self.ccr_setpoint_deco),
        ]:
            sp_num = _require_finite(sp_name, sp_val, "ERR_SETPOINT")
            if sp_num < 0.40 or sp_num > 1.60:
                raise DivePlannerValidationError(
                    "ERR_SETPOINT",
                    f"Parameter '{sp_name}' must be within [0.40, 1.60], got {sp_num}.",
                )

        for rate_name, rate_val in [
            ("descent_rate", self.descent_rate),
            ("ascent_rate", self.ascent_rate),
            ("deco_ascent_rate", self.deco_ascent_rate),
            ("surface_ascent_rate", self.surface_ascent_rate),
            ("stop_size", self.stop_size),
            ("last_oc_stop", self.last_oc_stop),
            ("last_ccr_stop", self.last_ccr_stop),
            ("bottom_rmv", self.bottom_rmv),
            ("deco_rmv", self.deco_rmv),
        ]:
            num_val = _require_finite(rate_name, rate_val, "ERR_KINEMATIC_RATE")
            if num_val <= 0.0:
                raise DivePlannerValidationError(
                    "ERR_KINEMATIC_RATE", f"Parameter '{rate_name}' must be > 0, got {num_val}."
                )

        if not self.segments:
            raise DivePlannerValidationError("ERR_DEPTH_TIME", "At least one dive segment is required.")
        max_allowed_depth = 1000.0 if self.depth_units == "feet" else 305.0
        for idx, seg in enumerate(self.segments):
            if not isinstance(seg, dict):
                raise DivePlannerValidationError("ERR_DEPTH_TIME", f"Segment {idx} must be an object.")
            d = _require_finite(f"segments[{idx}].depth", seg.get("depth", -1), "ERR_DEPTH_TIME")
            t = _require_finite(f"segments[{idx}].time_min", seg.get("time_min", -1), "ERR_DEPTH_TIME")
            if d <= 0.0 or d > max_allowed_depth or t <= 0.0:
                raise DivePlannerValidationError(
                    "ERR_DEPTH_TIME",
                    f"Segment {idx} has invalid depth ({d}) or time_min ({t}).",
                )
            if "gas_name" in seg and not isinstance(seg["gas_name"], str):
                raise DivePlannerValidationError(
                    "ERR_TYPE",
                    f"Segment {idx} field 'gas_name' must be a string, got {seg['gas_name']!r}.",
                )

        all_gases: List[GasMix] = list(self.oc_gases) + list(self.bailout_gases)
        if self.ccr_diluent is not None:
            all_gases.append(self.ccr_diluent)
        for gas in all_gases:
            if not isinstance(gas.enabled, bool):
                raise DivePlannerValidationError(
                    "ERR_TYPE", f"Gas '{gas.name}' field 'enabled' must be a boolean, got {gas.enabled!r}."
                )
            if not isinstance(gas.name, str):
                raise DivePlannerValidationError("ERR_TYPE", f"Gas name must be a string, got {gas.name!r}.")
            if not isinstance(gas.cylinder_preset, str) or not gas.cylinder_preset.strip():
                raise DivePlannerValidationError(
                    "ERR_CYLINDER_ID", f"Gas '{gas.name}' cylinder_preset must be a non-empty string."
                )
            validate_gas_fractions(gas.f_o2, gas.f_he, gas.name or "Gas")
            if gas.role not in ("bottom", "travel", "deco", "diluent", "bailout"):
                raise DivePlannerValidationError("ERR_GAS_ROLE", f"Invalid gas role '{gas.role}' for '{gas.name}'.")
            max_po2 = _require_finite(f"{gas.name}.max_po2", gas.max_po2, "ERR_PO2")
            if max_po2 < 0.5 or max_po2 > 2.0:
                raise DivePlannerValidationError("ERR_PO2", f"Gas '{gas.name}' max_po2 must be in [0.5, 2.0], got {max_po2}.")
            start_psi = _require_finite(f"{gas.name}.start_pressure_psi", gas.start_pressure_psi, "ERR_PRESSURE")
            if start_psi <= 0.0:
                raise DivePlannerValidationError("ERR_PRESSURE", f"Gas '{gas.name}' start_pressure_psi must be > 0, got {start_psi}.")
            if gas.switch_depth is not None:
                sw = _require_finite(f"{gas.name}.switch_depth", gas.switch_depth, "ERR_DEPTH_TIME")
                if sw < 0.0:
                    raise DivePlannerValidationError("ERR_DEPTH_TIME", f"Gas '{gas.name}' switch_depth must be >= 0, got {sw}.")

        if self.dive_mode == "OC" and self.oc_gases and not any(g.enabled for g in self.oc_gases):
            raise DivePlannerValidationError(
                "ERR_GAS_FRACTIONS", "At least one OC gas in 'oc_gases' must be enabled."
            )
        if self.dive_mode == "CCR" and self.include_bailout and self.bailout_gases and not any(g.enabled for g in self.bailout_gases):
            raise DivePlannerValidationError(
                "ERR_GAS_FRACTIONS", "At least one bailout gas in 'bailout_gases' must be enabled."
            )

        surface_pressure_bar(self.elevation_ft)


def _setpoint_to_bar(sp_val: float, setpoint_units: str) -> float:
    return sp_val * P0_BAR if setpoint_units == "ATA" else sp_val


def _compute_default_switch_depth(
    gas: GasMix,
    p_surf_bar: float,
    k_bar: float,
    stop_size: float,
) -> float:
    if gas.switch_depth is not None and gas.switch_depth > 0:
        return float(gas.switch_depth)
    p_max_bar = gas.max_po2 * P0_BAR / gas.f_o2
    mod_raw = max(0.0, (p_max_bar - p_surf_bar) / k_bar)
    if gas.role == "deco":
        return max(stop_size, math.floor((mod_raw + 1e-6) / stop_size) * stop_size)
    return round(mod_raw, 1)


def _select_best_deco_gas(
    depth: float,
    gases: Sequence[GasMix],
    current_gas: GasMix,
    p_surf_bar: float,
    k_bar: float,
    stop_size: float,
) -> GasMix:
    """Selects the highest-FO2 enabled gas whose switch depth >= depth and is breathable."""
    p_amb = p_surf_bar + depth * k_bar
    candidates: List[GasMix] = []
    for g in gases:
        if not g.enabled:
            continue
        sw = _compute_default_switch_depth(g, p_surf_bar, k_bar, stop_size)
        po2_ata = (p_amb * g.f_o2) / P0_BAR
        if depth <= sw + 1e-6 and 0.16 <= po2_ata <= (g.max_po2 + 0.05):
            candidates.append(g)
    if not candidates:
        return current_gas
    # Prefer highest f_o2, then lowest f_n2
    candidates.sort(key=lambda g: (round(g.f_o2, 4), -round(max(0.0, 1.0 - g.f_o2 - g.f_he), 4)), reverse=True)
    return candidates[0]


def _evolve_tissues_from_pi(
    tissues_n2: Sequence[float],
    tissues_he: Sequence[float],
    table: Sequence[Tuple[str, float, float, float, float, float, float]],
    pi0_n2: float,
    pi0_he: float,
    pi1_n2: float,
    pi1_he: float,
    is_flat: bool,
    dt_min: float,
) -> Tuple[List[float], List[float]]:
    if is_flat:
        return (
            [haldane_step(tissues_n2[i], pi0_n2, row[1], dt_min) for i, row in enumerate(table)],
            [haldane_step(tissues_he[i], pi0_he, row[4], dt_min) for i, row in enumerate(table)],
        )
    return (
        [schreiner_step(tissues_n2[i], pi0_n2, pi1_n2, row[1], dt_min) for i, row in enumerate(table)],
        [schreiner_step(tissues_he[i], pi0_he, pi1_he, row[4], dt_min) for i, row in enumerate(table)],
    )


def _evolve_tissues(
    tissues_n2: List[float],
    tissues_he: List[float],
    table: List[Tuple[str, float, float, float, float, float, float]],
    p_start_bar: float,
    p_end_bar: float,
    dt_min: float,
    gas: GasMix,
    dive_mode: str,
    setpoint_bar: float,
) -> Tuple[List[float], List[float]]:
    """Evolves all 16 compartments over a constant or linear-depth-change segment."""
    f_n2 = max(0.0, 1.0 - gas.f_o2 - gas.f_he)
    pi0_n2, pi0_he, _, _, _ = _alveolar_inert_unchecked(
        p_start_bar, gas.f_o2, gas.f_he, f_n2, dive_mode, setpoint_bar
    )
    is_flat = abs(p_end_bar - p_start_bar) < 1e-9
    if is_flat:
        pi1_n2, pi1_he = pi0_n2, pi0_he
    else:
        pi1_n2, pi1_he, _, _, _ = _alveolar_inert_unchecked(
            p_end_bar, gas.f_o2, gas.f_he, f_n2, dive_mode, setpoint_bar
        )
    return _evolve_tissues_from_pi(
        tissues_n2, tissues_he, table, pi0_n2, pi0_he, pi1_n2, pi1_he, is_flat, dt_min
    )


def _controlling_ceiling_bar(
    tissues_n2: Sequence[float],
    tissues_he: Sequence[float],
    table: Sequence[Tuple[str, float, float, float, float, float, float]],
    gf: float,
) -> Tuple[float, str, int]:
    """Returns (max_ceiling_bar, leading_comp_label, leading_comp_index)."""
    max_p = 0.0
    lead_label = table[0][0]
    lead_idx = 0
    for idx, (label, _, a_n2, b_n2, _, a_he, b_he) in enumerate(table):
        p_tol, _, _ = compartment_ceiling_bar(
            tissues_n2[idx], tissues_he[idx], a_n2, b_n2, a_he, b_he, gf
        )
        if p_tol > max_p:
            max_p = p_tol
            lead_label = label
            lead_idx = idx
    return max_p, lead_label, lead_idx


def _build_candidate_stops(current_depth: float, effective_last_stop: float, stop_size: float) -> List[float]:
    max_stop = math.floor(current_depth / stop_size) * stop_size
    candidate_stops: List[float] = []
    d_cursor = max_stop
    while d_cursor >= effective_last_stop - 1e-6:
        if d_cursor > 0:
            candidate_stops.append(round(d_cursor, 4))
        d_cursor -= stop_size
    if effective_last_stop > 0 and (
        not candidate_stops or abs(candidate_stops[-1] - effective_last_stop) > 1e-4
    ):
        candidate_stops.append(round(effective_last_stop, 4))
    return sorted(set(candidate_stops), reverse=True)


def _can_ascend_to(
    d_from: float,
    d_to: float,
    n2_state: Sequence[float],
    he_state: Sequence[float],
    table: Sequence[Tuple[str, float, float, float, float, float, float]],
    p_surf: float,
    k_bar: float,
    gas_use: GasMix,
    ascent_mode: str,
    sp_deco_bar: float,
    gf_allow: float,
    rate_use: float,
) -> bool:
    dt = abs(d_from - d_to) / rate_use
    p_from = p_surf + d_from * k_bar
    p_to = p_surf + d_to * k_bar
    f_n2 = max(0.0, 1.0 - gas_use.f_o2 - gas_use.f_he)
    pi0_n2, pi0_he, _, _, _ = _alveolar_inert_unchecked(
        p_from, gas_use.f_o2, gas_use.f_he, f_n2, ascent_mode, sp_deco_bar
    )
    is_flat = abs(p_to - p_from) < 1e-9
    if is_flat:
        pi1_n2, pi1_he = pi0_n2, pi0_he
    else:
        pi1_n2, pi1_he, _, _, _ = _alveolar_inert_unchecked(
            p_to, gas_use.f_o2, gas_use.f_he, f_n2, ascent_mode, sp_deco_bar
        )
    p_limit = p_to + 1e-5
    for idx, (_, th_n2, a_n2, b_n2, th_he, a_he, b_he) in enumerate(table):
        if is_flat:
            p_n2 = haldane_step(n2_state[idx], pi0_n2, th_n2, dt)
            p_he = haldane_step(he_state[idx], pi0_he, th_he, dt)
        else:
            p_n2 = schreiner_step(n2_state[idx], pi0_n2, pi1_n2, th_n2, dt)
            p_he = schreiner_step(he_state[idx], pi0_he, pi1_he, th_he, dt)
        p_tol, _, _ = compartment_ceiling_bar(p_n2, p_he, a_n2, b_n2, a_he, b_he, gf_allow)
        if p_tol > p_limit:
            return False
    return True


def _find_first_stop_depth(
    current_depth: float,
    effective_last_stop: float,
    candidate_stops: Sequence[float],
    tissues_n2: Sequence[float],
    tissues_he: Sequence[float],
    table: Sequence[Tuple[str, float, float, float, float, float, float]],
    p_surf: float,
    k_bar: float,
    active_ascent_gas: GasMix,
    ascent_mode: str,
    sp_deco_bar: float,
    gf_low_dec: float,
    gf_high_dec: float,
    ascent_rate: float,
) -> float:
    if _can_ascend_to(
        current_depth, 0.0, tissues_n2, tissues_he, table, p_surf, k_bar,
        active_ascent_gas, ascent_mode, sp_deco_bar, gf_high_dec, ascent_rate,
    ):
        return 0.0
    for idx, cand_d in enumerate(candidate_stops):
        next_shallower = candidate_stops[idx + 1] if idx + 1 < len(candidate_stops) else 0.0
        gf_check = gf_low_dec if next_shallower > 0 else gf_high_dec
        if not _can_ascend_to(
            current_depth, next_shallower, tissues_n2, tissues_he, table, p_surf, k_bar,
            active_ascent_gas, ascent_mode, sp_deco_bar, gf_check, ascent_rate,
        ):
            return cand_d
    return effective_last_stop


def _quantum_decay_factors(
    table: Sequence[Tuple[str, float, float, float, float, float, float]],
    quantum_min: float,
) -> Tuple[List[float], List[float]]:
    return (
        [math.exp(-(LN2 / row[1]) * quantum_min) for row in table],
        [math.exp(-(LN2 / row[4]) * quantum_min) for row in table],
    )


def _solve_stop_wait_min(
    tissues_n2: Sequence[float],
    tissues_he: Sequence[float],
    table: Sequence[Tuple[str, float, float, float, float, float, float]],
    p_stop: float,
    p_next: float,
    dt_asc: float,
    quantum_min: float,
    decay_q_n2: Sequence[float],
    decay_q_he: Sequence[float],
    gas: GasMix,
    ascent_mode: str,
    sp_deco_bar: float,
    gf_next: float,
) -> Tuple[float, bool]:
    """Steps linearly by quantum_min (preserving first-clearance semantics) using precomputed stop constants."""
    f_n2 = max(0.0, 1.0 - gas.f_o2 - gas.f_he)
    pi0_n2, pi0_he, _, _, _ = _alveolar_inert_unchecked(
        p_stop, gas.f_o2, gas.f_he, f_n2, ascent_mode, sp_deco_bar
    )
    is_flat = abs(p_next - p_stop) < 1e-9 or dt_asc <= 0.0
    if is_flat:
        r_n2 = 0.0
        r_he = 0.0
        use_sch_n2 = False
        use_sch_he = False
    else:
        pi1_n2, pi1_he, _, _, _ = _alveolar_inert_unchecked(
            p_next, gas.f_o2, gas.f_he, f_n2, ascent_mode, sp_deco_bar
        )
        r_n2 = (pi1_n2 - pi0_n2) / dt_asc
        r_he = (pi1_he - pi0_he) / dt_asc
        use_sch_n2 = abs(r_n2) >= 1e-12
        use_sch_he = abs(r_he) >= 1e-12

    comp_asc = []
    for _, th_n2, a_n2, b_n2, th_he, a_he, b_he in table:
        if dt_asc <= 0.0:
            exp_n2 = exp_he = 1.0
            base_n2 = pi0_n2
            base_he = pi0_he
            rok_n2 = rok_he = 0.0
        else:
            k_n2 = LN2 / th_n2
            k_he = LN2 / th_he
            exp_n2 = math.exp(-k_n2 * dt_asc)
            exp_he = math.exp(-k_he * dt_asc)
            rok_n2 = r_n2 / k_n2 if use_sch_n2 else 0.0
            rok_he = r_he / k_he if use_sch_he else 0.0
            base_n2 = pi0_n2 + r_n2 * (dt_asc - 1.0 / k_n2) if use_sch_n2 else pi0_n2
            base_he = pi0_he + r_he * (dt_asc - 1.0 / k_he) if use_sch_he else pi0_he
        comp_asc.append((a_n2, b_n2, a_he, b_he, exp_n2, base_n2, rok_n2, exp_he, base_he, rok_he))

    sim_n2 = list(tissues_n2)
    sim_he = list(tissues_he)
    p_limit = p_next + 1e-5
    wait_min = 0.0
    blocker = 0
    while True:
        blocked = False
        for offset in range(16):
            idx = (blocker + offset) & 15
            a_n2, b_n2, a_he, b_he, exp_n2, base_n2, rok_n2, exp_he, base_he, rok_he = comp_asc[idx]
            p0_n2 = sim_n2[idx]
            p0_he = sim_he[idx]
            if dt_asc <= 0.0:
                p_n2 = p0_n2
                p_he = p0_he
            else:
                p_n2 = base_n2 - (pi0_n2 - p0_n2 - rok_n2) * exp_n2 if use_sch_n2 else pi0_n2 + (p0_n2 - pi0_n2) * exp_n2
                p_he = base_he - (pi0_he - p0_he - rok_he) * exp_he if use_sch_he else pi0_he + (p0_he - pi0_he) * exp_he
            p_tot = p_n2 + p_he
            if p_tot > 1e-12:
                a_w = (a_n2 * p_n2 + a_he * p_he) / p_tot
                b_w = (b_n2 * p_n2 + b_he * p_he) / p_tot
                p_tol = (p_tot - a_w * gf_next) / (gf_next / b_w - gf_next + 1.0)
                if p_tol > p_limit:
                    blocker = idx
                    blocked = True
                    break
        if not blocked:
            return wait_min, False
        wait_min += quantum_min
        for idx in range(16):
            sim_n2[idx] = pi0_n2 + (sim_n2[idx] - pi0_n2) * decay_q_n2[idx]
            sim_he[idx] = pi0_he + (sim_he[idx] - pi0_he) * decay_q_he[idx]
        if wait_min > 2400.0:
            return wait_min, True


def _execute_single_schedule(
    cfg: DiveConfig,
    schedule_mode: str,  # "OC", "CCR", or "BAILOUT"
    initial_n2: Optional[List[float]] = None,
    initial_he: Optional[List[float]] = None,
    initial_cns: float = 0.0,
    initial_otu: float = 0.0,
    profiles_file: Optional[Path] = None,
    catalog: Optional[Dict[str, Dict[str, Any]]] = None,
    validate: bool = True,
) -> Tuple[Dict[str, Any], List[float], List[float]]:
    """Executes the full descent, bottom, ascent, and ZH-L16C + GF decompression schedule."""
    if validate:
        cfg.validate()
    if catalog is None:
        catalog = get_cylinder_catalog(profiles_file)
    table = get_zhl16c_table(cfg.zhl16c_comp1_variant)
    p_surf = surface_pressure_bar(cfg.elevation_ft)
    k_bar = get_hydrostatic_gradient_bar(cfg.depth_units, cfg.water_type)
    d_surf = p_surf / k_bar
    gf_low_dec = cfg.gf_low / 100.0
    gf_high_dec = cfg.gf_high / 100.0

    if initial_n2 is not None and initial_he is not None:
        tissues_n2 = list(initial_n2)
        tissues_he = list(initial_he)
    else:
        n2_init = (p_surf - P_H2O_BAR) * AIR_F_N2
        tissues_n2 = [n2_init for _ in range(16)]
        tissues_he = [0.0 for _ in range(16)]

    if schedule_mode in ("CCR", "BAILOUT"):
        diluent = cfg.ccr_diluent or GasMix(name="Diluent Tx 13/54", f_o2=0.13, f_he=0.54, role="diluent")
        deco_gases = [g for g in cfg.bailout_gases if g.enabled] if schedule_mode == "BAILOUT" else [diluent]
        if schedule_mode == "BAILOUT" and not deco_gases:
            enabled_oc_fallback = [g for g in cfg.oc_gases if g.enabled]
            deco_gases = enabled_oc_fallback if enabled_oc_fallback else [
                GasMix(name="Bailout Tx 13/54", f_o2=0.13, f_he=0.54, role="bailout", max_po2=1.4, switch_depth=250.0 if cfg.depth_units == "feet" else 76.0),
                *_standard_deco_gases(cfg.depth_units, role="bailout", name_prefix="Bailout "),
            ]
        bottom_gas = diluent
        bottom_mode = "CCR"
    else:
        oc_list = list(cfg.oc_gases) if cfg.oc_gases else [
            GasMix(name="EAN32", f_o2=0.32, f_he=0.0, role="bottom", max_po2=1.4)
        ]
        enabled_oc = [g for g in oc_list if g.enabled]
        bottom_gas = next((g for g in enabled_oc if g.role == "bottom"), enabled_oc[0])
        deco_gases = enabled_oc
        bottom_mode = "OC"

    sp_bottom_bar = _setpoint_to_bar(cfg.ccr_setpoint_bottom, cfg.setpoint_units)
    sp_deco_bar = _setpoint_to_bar(cfg.ccr_setpoint_deco, cfg.setpoint_units)

    steps: List[Dict[str, Any]] = []
    profile_points: List[Dict[str, Any]] = []
    gas_consumption: Dict[str, float] = {}
    warnings: List[str] = []

    runtime_min = 0.0
    current_depth = 0.0
    cns_total = initial_cns
    otu_total = initial_otu

    def push_profile_point(
        d_val: float,
        t_val: float,
        ceil_depth: float,
        po2_ata: float,
        rho_d: float,
        gas_label: str,
        lead_lbl: str,
    ) -> None:
        profile_points.append({
            "time_min": round(t_val, 3),
            "depth": round(d_val, 2),
            "ceiling_depth": round(ceil_depth, 2),
            "po2_ata": round(po2_ata, 3),
            "density_g_l": round(rho_d, 2),
            "gas_name": gas_label,
            "leading_compartment": lead_lbl,
        })

    def append_segment(
        phase: str,
        d_start: float,
        d_end: float,
        dt_min: float,
        active_gas: GasMix,
        mode_str: str,
        sp_b: float,
        rmv_rate: float,
        gf_eval: float,
    ) -> None:
        nonlocal runtime_min, current_depth, tissues_n2, tissues_he, cns_total, otu_total
        if dt_min <= 1e-9:
            return
        p_start = p_surf + d_start * k_bar
        p_end = p_surf + d_end * k_bar
        f_n2 = max(0.0, 1.0 - active_gas.f_o2 - active_gas.f_he)
        pi0_n2, pi0_he, f_o2_s, f_n2_s, f_he_s = _alveolar_inert_unchecked(
            p_start, active_gas.f_o2, active_gas.f_he, f_n2, mode_str, sp_b
        )
        is_flat = abs(p_end - p_start) < 1e-9
        if is_flat:
            pi1_n2, pi1_he, f_o2_e, f_n2_e, f_he_e = pi0_n2, pi0_he, f_o2_s, f_n2_s, f_he_s
        else:
            pi1_n2, pi1_he, f_o2_e, f_n2_e, f_he_e = _alveolar_inert_unchecked(
                p_end, active_gas.f_o2, active_gas.f_he, f_n2, mode_str, sp_b
            )
        tissues_n2, tissues_he = _evolve_tissues_from_pi(
            tissues_n2, tissues_he, table, pi0_n2, pi0_he, pi1_n2, pi1_he, is_flat, dt_min
        )

        po2_s_ata = (p_start * f_o2_s) / P0_BAR
        po2_e_ata = (p_end * f_o2_e) / P0_BAR

        cns_total += calculate_cns_segment(po2_s_ata, po2_e_ata, dt_min)
        otu_total += calculate_otu_segment(po2_s_ata, po2_e_ata, dt_min)

        p_avg = 0.5 * (p_start + p_end)
        vol_used = rmv_rate * (p_avg / P0_BAR) * dt_min if mode_str == "OC" else 0.0
        if mode_str == "OC":
            gas_consumption[active_gas.name] = gas_consumption.get(active_gas.name, 0.0) + vol_used

        runtime_min += dt_min
        current_depth = d_end

        p_ceil, lead_lbl, _ = _controlling_ceiling_bar(tissues_n2, tissues_he, table, gf_eval)
        ceil_depth = max(0.0, (p_ceil - p_surf) / k_bar)

        ead_val = max(0.0, (d_end + d_surf) * (f_n2_e / AIR_F_N2) - d_surf)
        end_val = (
            max(0.0, (d_end + d_surf) * max(1e-6, 1.0 - f_he_e) - d_surf)
            if cfg.o2_narcotic
            else ead_val
        )
        _, rho_d, _ = _density_from_loop_fractions(f_o2_e, f_n2_e, f_he_e, p_end)
        rho_d_rounded = round(rho_d, 2)

        if po2_e_ata < 0.16 and d_end > 0:
            warnings.append(f"HYPOXIC_WARNING: PO2 ({po2_e_ata:.2f} ATA) below 0.16 ATA on {active_gas.name} at {d_end:.0f} {cfg.depth_units}.")
        if po2_e_ata > 1.65:
            warnings.append(f"HYPEROXIC_WARNING: PO2 ({po2_e_ata:.2f} ATA) exceeds 1.60 ATA on {active_gas.name} at {d_end:.0f} {cfg.depth_units}.")
        if rho_d_rounded > 5.2:
            warnings.append(f"GAS_DENSITY_ALERT: {rho_d_rounded:.2f} g/L at {d_end:.0f} {cfg.depth_units} on {active_gas.name}.")

        gas_label = active_gas.name if mode_str == "OC" else f"{active_gas.name} (SP {sp_b/P0_BAR:.2f})"
        steps.append({
            "phase": phase,
            "start_depth": round(d_start, 1),
            "depth": round(d_end, 1),
            "duration_min": round(dt_min, 2),
            "duration_mmss": _format_mmss(dt_min),
            "runtime_min": round(runtime_min, 2),
            "runtime_mmss": _format_mmss(runtime_min),
            "gas_name": gas_label,
            "f_o2_eff": round(f_o2_e, 3),
            "f_he_eff": round(f_he_e, 3),
            "f_n2_eff": round(f_n2_e, 3),
            "po2_ata": round(po2_e_ata, 2),
            "ead": round(ead_val, 1),
            "end": round(end_val, 1),
            "density_g_l": rho_d_rounded,
            "ceiling_depth": round(ceil_depth, 1),
            "gf_target": round(gf_eval * 100.0, 1),
            "leading_compartment": lead_lbl,
            "cns_pct": round(cns_total, 1),
            "otu": round(otu_total, 1),
            "gas_volume_used": round(vol_used, 1),
        })
        push_profile_point(d_end, runtime_min, ceil_depth, po2_e_ata, rho_d, gas_label, lead_lbl)

    init_ceil, init_lead, _ = _controlling_ceiling_bar(tissues_n2, tissues_he, table, gf_low_dec)
    bottom_f_n2 = max(0.0, 1.0 - bottom_gas.f_o2 - bottom_gas.f_he)
    _, _, init_fo2, init_fn2, init_fhe = _alveolar_inert_unchecked(
        p_surf, bottom_gas.f_o2, bottom_gas.f_he, bottom_f_n2, bottom_mode, sp_bottom_bar
    )
    _, init_rho, _ = _density_from_loop_fractions(init_fo2, init_fn2, init_fhe, p_surf)
    init_gas_lbl = bottom_gas.name if bottom_mode == "OC" else f"{bottom_gas.name} (SP {sp_bottom_bar/P0_BAR:.2f})"
    push_profile_point(0.0, 0.0, max(0.0, (init_ceil - p_surf) / k_bar), (p_surf * init_fo2) / P0_BAR, init_rho, init_gas_lbl, init_lead)

    # 1. Execute Descent and Bottom Segments
    for seg in cfg.segments:
        target_d = float(seg["depth"])
        seg_time = float(seg["time_min"])
        seg_gas_name = seg.get("gas_name")
        seg_gas = (
            next((g for g in deco_gases if g.name == seg_gas_name), bottom_gas)
            if seg_gas_name and bottom_mode == "OC"
            else bottom_gas
        )

        if abs(target_d - current_depth) > 1e-6:
            rate = cfg.descent_rate if target_d > current_depth else cfg.ascent_rate
            travel_dt = abs(target_d - current_depth) / rate
            phase_lbl = "DESCENT" if target_d > current_depth else "LEVEL_ASCENT"
            append_segment(
                phase_lbl,
                current_depth,
                target_d,
                travel_dt,
                seg_gas,
                bottom_mode,
                sp_bottom_bar,
                cfg.bottom_rmv,
                gf_low_dec,
            )
            bottom_time_rem = max(0.5, seg_time - travel_dt) if len(cfg.segments) == 1 else seg_time
        else:
            bottom_time_rem = seg_time

        append_segment(
            "BOTTOM",
            target_d,
            target_d,
            bottom_time_rem,
            seg_gas,
            bottom_mode,
            sp_bottom_bar,
            cfg.bottom_rmv,
            gf_low_dec,
        )

    # Capture bottom turn tissue state
    bottom_turn_tissues = [
        {
            "compartment": table[i][0],
            "p_n2_bar": round(tissues_n2[i], 4),
            "p_he_bar": round(tissues_he[i], 4),
            "p_total_bar": round(tissues_n2[i] + tissues_he[i], 4),
        }
        for i in range(16)
    ]

    # 2. Ascent & Decompression Phase
    ascent_mode = "CCR" if schedule_mode == "CCR" else "OC"
    last_stop_depth = cfg.last_ccr_stop if ascent_mode == "CCR" else cfg.last_oc_stop
    active_ascent_gas = (
        bottom_gas
        if ascent_mode == "CCR"
        else _select_best_deco_gas(current_depth, deco_gases, bottom_gas, p_surf, k_bar, cfg.stop_size)
    )

    if schedule_mode == "BAILOUT":
        steps.append({
            "phase": "BAILOUT_SWITCH",
            "start_depth": round(current_depth, 1),
            "depth": round(current_depth, 1),
            "duration_min": 0.0,
            "duration_mmss": "00:00",
            "runtime_min": round(runtime_min, 2),
            "runtime_mmss": _format_mmss(runtime_min),
            "gas_name": active_ascent_gas.name,
            "f_o2_eff": round(active_ascent_gas.f_o2, 3),
            "f_he_eff": round(active_ascent_gas.f_he, 3),
            "f_n2_eff": round(max(0.0, 1.0 - active_ascent_gas.f_o2 - active_ascent_gas.f_he), 3),
            "po2_ata": round(((p_surf + current_depth * k_bar) * active_ascent_gas.f_o2) / P0_BAR, 2),
            "ead": 0.0,
            "end": 0.0,
            "density_g_l": 0.0,
            "ceiling_depth": 0.0,
            "gf_target": round(gf_low_dec * 100.0, 1),
            "leading_compartment": table[0][0],
            "cns_pct": round(cns_total, 1),
            "otu": round(otu_total, 1),
            "gas_volume_used": 0.0,
        })

    effective_last_stop = min(last_stop_depth, current_depth)
    candidate_stops = _build_candidate_stops(current_depth, effective_last_stop, cfg.stop_size)
    first_stop_depth = _find_first_stop_depth(
        current_depth, effective_last_stop, candidate_stops, tissues_n2, tissues_he, table,
        p_surf, k_bar, active_ascent_gas, ascent_mode, sp_deco_bar, gf_low_dec, gf_high_dec, cfg.ascent_rate,
    )

    if first_stop_depth <= 0.0:
        asc_dt = current_depth / cfg.ascent_rate
        append_segment(
            "ASCENT_NO_DECO",
            current_depth,
            0.0,
            asc_dt,
            active_ascent_gas,
            ascent_mode,
            sp_deco_bar,
            cfg.bottom_rmv,
            gf_high_dec,
        )
        total_deco_min = 0.0
    else:
        # Ascend directly from bottom to first_stop_depth on active_ascent_gas
        active_stops = [s for s in candidate_stops if s <= first_stop_depth + 1e-6]
        asc_dt = (current_depth - first_stop_depth) / cfg.ascent_rate
        append_segment(
            "ASCENT_TO_DECO",
            current_depth,
            first_stop_depth,
            asc_dt,
            active_ascent_gas,
            ascent_mode,
            sp_deco_bar,
            cfg.bottom_rmv,
            gf_low_dec,
        )

        quantum_min = cfg.min_stop_time_sec / 60.0
        decay_q_n2, decay_q_he = _quantum_decay_factors(table, quantum_min)
        total_deco_min = 0.0

        for s_idx, stop_d in enumerate(active_stops):
            next_d = active_stops[s_idx + 1] if s_idx + 1 < len(active_stops) else 0.0
            asc_rate_next = cfg.deco_ascent_rate if next_d > 0 else cfg.surface_ascent_rate
            gf_next = gf_low_dec + (gf_high_dec - gf_low_dec) * ((first_stop_depth - next_d) / first_stop_depth)
            gf_curr = gf_low_dec + (gf_high_dec - gf_low_dec) * ((first_stop_depth - stop_d) / first_stop_depth)

            if ascent_mode == "OC":
                best_gas = _select_best_deco_gas(stop_d, deco_gases, active_ascent_gas, p_surf, k_bar, cfg.stop_size)
                if best_gas.name != active_ascent_gas.name:
                    active_ascent_gas = best_gas

            inter_dt = abs(stop_d - next_d) / asc_rate_next
            wait_min, timed_out = _solve_stop_wait_min(
                tissues_n2, tissues_he, table,
                p_surf + stop_d * k_bar, p_surf + next_d * k_bar,
                inter_dt, quantum_min, decay_q_n2, decay_q_he,
                active_ascent_gas, ascent_mode, sp_deco_bar, gf_next,
            )
            if timed_out:
                warnings.append(
                    f"DECO_TIMEOUT_WARNING: Stop at {stop_d:.1f} {cfg.depth_units} exceeded 2400 min cap; ceiling may not be cleared."
                )

            if wait_min > 0.0 or s_idx == 0:
                if wait_min == 0.0:
                    wait_min = quantum_min
                append_segment(
                    "DECO_STOP",
                    stop_d,
                    stop_d,
                    wait_min,
                    active_ascent_gas,
                    ascent_mode,
                    sp_deco_bar,
                    cfg.deco_rmv,
                    gf_curr,
                )
                total_deco_min += wait_min

            append_segment(
                "DECO_ASCENT" if next_d > 0 else "SURFACE_ASCENT",
                stop_d,
                next_d,
                inter_dt,
                active_ascent_gas,
                ascent_mode,
                sp_deco_bar,
                cfg.deco_rmv,
                gf_next,
            )
            total_deco_min += inter_dt

    # 3. Compute Final Surface 16-Compartment Matrix
    final_compartments: List[Dict[str, Any]] = []
    for idx, (label, th_n2, a_n2, b_n2, th_he, a_he, b_he) in enumerate(table):
        p_n2 = tissues_n2[idx]
        p_he = tissues_he[idx]
        p_tot = p_n2 + p_he
        p_tol_gf, a_w, b_w = compartment_ceiling_bar(
            p_n2, p_he, a_n2, b_n2, a_he, b_he, gf_high_dec
        )
        m0_raw = a_w + p_surf / b_w
        m0_gf = p_surf + gf_high_dec * (m0_raw - p_surf)
        gf_surf_now = (
            0.0
            if p_tot <= 1e-12 or m0_raw <= p_surf + 1e-9
            else (p_tot - p_surf) / (m0_raw - p_surf)
        )
        final_compartments.append({
            "compartment": label,
            "t_half_n2_min": th_n2,
            "t_half_he_min": th_he,
            "p_n2_bar": round(p_n2, 4),
            "p_he_bar": round(p_he, 4),
            "p_total_bar": round(p_tot, 4),
            "m0_raw_bar": round(m0_raw, 4),
            "m0_gf_high_bar": round(m0_gf, 4),
            "surface_gf_pct": round(max(0.0, gf_surf_now * 100.0), 1),
            "pct_of_m0_raw": round((p_tot / m0_raw) * 100.0, 1),
            "ceiling_depth": round(max(0.0, (p_tol_gf - p_surf) / k_bar), 1),
        })

    # 4. Cylinder Gas Logistics Summary
    cylinder_logistics: List[Dict[str, Any]] = []
    for g in deco_gases:
        used_vol = gas_consumption.get(g.name, 0.0)
        _, total_avail = _cylinder_ideal_volume(
            catalog, g.cylinder_preset, g.start_pressure_psi, g.f_o2, g.f_he, cfg.volume_units
        )
        pct_used = (used_vol / total_avail * 100.0) if total_avail > 0 else 0.0
        end_pressure_psi = max(0.0, g.start_pressure_psi * (1.0 - used_vol / max(1e-6, total_avail)))
        turn_pressure_thirds_psi = round(g.start_pressure_psi * (2.0 / 3.0), 0)
        status_str = "OK"
        if g.role == "bottom" and pct_used > 66.7:
            status_str = "EXCEEDS_RULE_OF_THIRDS"
            warnings.append(f"GAS_RESERVE_WARNING: {g.name} consumes {pct_used:.1f}% of cylinder ({g.cylinder_preset}), exceeding Rule of Thirds (66.7%).")
        elif pct_used > 85.0:
            status_str = "CRITICAL_LOW_RESERVE"
            warnings.append(f"GAS_CRITICAL: {g.name} consumes {pct_used:.1f}% of cylinder ({g.cylinder_preset}).")

        cylinder_logistics.append({
            "gas_name": g.name,
            "role": g.role,
            "cylinder_preset": g.cylinder_preset,
            "start_pressure_psi": round(g.start_pressure_psi, 0),
            "end_pressure_psi": round(end_pressure_psi, 0),
            "turn_pressure_thirds_psi": turn_pressure_thirds_psi,
            "volume_available": round(total_avail, 1),
            "volume_consumed": round(used_vol, 1),
            "volume_units": cfg.volume_units,
            "percent_consumed": round(pct_used, 1),
            "status": status_str,
        })

    max_depth_reached = max((s["depth"] for s in steps), default=0.0)
    max_end_reached = max((s["end"] for s in steps), default=0.0)
    max_po2_reached = max((s["po2_ata"] for s in steps), default=0.0)
    max_density_reached = max((s["density_g_l"] for s in steps), default=0.0)
    surf_lead = max(final_compartments, key=lambda c: c["surface_gf_pct"])

    schedule = {
        "schedule_mode": schedule_mode,
        "zhl16c_comp1_variant": cfg.zhl16c_comp1_variant,
        "gf_low": cfg.gf_low,
        "gf_high": cfg.gf_high,
        "o2_narcotic": cfg.o2_narcotic,
        "depth_units": cfg.depth_units,
        "volume_units": cfg.volume_units,
        "setpoint_units": cfg.setpoint_units,
        "elevation_ft": cfg.elevation_ft,
        "surface_pressure_bar": round(p_surf, 4),
        "surface_pressure_ata": round(p_surf / P0_BAR, 4),
        "summary": {
            "max_depth": round(max_depth_reached, 1),
            "total_runtime_min": round(runtime_min, 2),
            "total_runtime_mmss": _format_mmss(runtime_min),
            "total_deco_min": round(total_deco_min, 2),
            "total_deco_mmss": _format_mmss(total_deco_min),
            "first_stop_depth": round(first_stop_depth, 1),
            "is_deco_dive": first_stop_depth > 0.0,
            "max_po2_ata": round(max_po2_reached, 2),
            "max_end": round(max_end_reached, 1),
            "max_density_g_l": round(max_density_reached, 2),
            "final_cns_pct": round(cns_total, 1),
            "final_otu": round(otu_total, 1),
            "surfacing_leading_compartment": surf_lead["compartment"],
            "surfacing_gf_pct": surf_lead["surface_gf_pct"],
        },
        "steps": steps,
        "profile_points": profile_points,
        "bottom_turn_tissues": bottom_turn_tissues,
        "final_compartments": final_compartments,
        "cylinder_logistics": cylinder_logistics,
        "warnings": list(dict.fromkeys(warnings)),
    }
    return schedule, tissues_n2, tissues_he


def _apply_auto_best_gas(
    cfg: DiveConfig,
    allow_helium: bool,
    bottom_cylinder: Optional[str] = None,
    bottom_fill_psi: Optional[float] = None,
) -> Dict[str, Any]:
    max_d = max(float(s["depth"]) for s in cfg.segments)
    best = calculate_best_mix_for_depth(
        depth=max_d,
        max_po2_ata=1.40,
        max_density_g_l=5.20,
        o2_narcotic=cfg.o2_narcotic,
        elevation_ft=cfg.elevation_ft,
        depth_units=cfg.depth_units,
        water_type=cfg.water_type,
        allow_helium=allow_helium,
    )
    needs_doubles = max_d >= (130.0 if cfg.depth_units == "feet" else 40.0)
    bottom_mix = GasMix(
        name=best["best_mix_name"],
        f_o2=best["f_o2"],
        f_he=best["f_he"],
        role="bottom",
        max_po2=1.40,
        cylinder_preset=bottom_cylinder if bottom_cylinder is not None else ("2xLP85" if needs_doubles else "AL80"),
        start_pressure_psi=bottom_fill_psi if bottom_fill_psi is not None else (2640.0 if needs_doubles else 3000.0),
    )
    deco_mixes = [
        GasMix(
            name=dg["name"],
            f_o2=dg["f_o2"],
            f_he=dg["f_he"],
            role=dg["role"],
            max_po2=dg["max_po2"],
            switch_depth=dg["switch_depth"],
            cylinder_preset="AL80" if dg["f_o2"] < 0.99 else "AL40",
            start_pressure_psi=3000.0,
        )
        for dg in best["recommended_deco_gases"]
    ]
    if cfg.dive_mode == "OC":
        cfg.oc_gases = [bottom_mix] + deco_mixes
        for s in cfg.segments:
            s["gas_name"] = bottom_mix.name
    else:
        cfg.ccr_diluent = GasMix(
            name=f"Diluent {best['best_mix_name']}",
            f_o2=best["f_o2"],
            f_he=best["f_he"],
            role="diluent",
            max_po2=1.40,
            cylinder_preset="3L_200",
            start_pressure_psi=2900.0,
        )
        cfg.bailout_gases = [bottom_mix] + deco_mixes
    return {key: v for key, v in best.items() if key != "safety_notice"}


def _plan_dive_with_catalog(
    cfg: DiveConfig,
    catalog: Dict[str, Dict[str, Any]],
    auto_selected_info: Optional[Dict[str, Any]] = None,
    initial_n2: Optional[List[float]] = None,
    initial_he: Optional[List[float]] = None,
    initial_cns: float = 0.0,
    initial_otu: float = 0.0,
) -> Dict[str, Any]:
    primary, final_n2, final_he = _execute_single_schedule(
        cfg,
        schedule_mode=cfg.dive_mode,
        initial_n2=initial_n2,
        initial_he=initial_he,
        initial_cns=initial_cns,
        initial_otu=initial_otu,
        catalog=catalog,
        validate=False,
    )
    bailout_plan: Optional[Dict[str, Any]] = None
    if cfg.dive_mode == "CCR" and cfg.include_bailout:
        bailout_plan, _, _ = _execute_single_schedule(
            cfg,
            schedule_mode="BAILOUT",
            initial_n2=initial_n2,
            initial_he=initial_he,
            initial_cns=initial_cns,
            initial_otu=initial_otu,
            catalog=catalog,
            validate=False,
        )
    return {
        "config": asdict(cfg),
        "auto_selected_best_gas": auto_selected_info,
        "primary_plan": primary,
        "bailout_plan": bailout_plan,
        "safety_notice": SAFETY_VERIFICATION_NOTICE,
        "_final_n2_raw": final_n2,
        "_final_he_raw": final_he,
    }


def plan_dive(
    cfg: DiveConfig,
    auto_best_gas: bool = False,
    initial_n2: Optional[List[float]] = None,
    initial_he: Optional[List[float]] = None,
    initial_cns: float = 0.0,
    initial_otu: float = 0.0,
    allow_helium: bool = True,
    profiles_file: Optional[Path] = None,
) -> Dict[str, Any]:
    """Executes Variant 1 / Primary Dive Planning for OC, CCR, and CCR + Bailout."""
    cfg.validate()
    auto_selected_info = _apply_auto_best_gas(cfg, allow_helium) if auto_best_gas else None
    catalog = get_cylinder_catalog(profiles_file)
    return _plan_dive_with_catalog(
        cfg,
        catalog=catalog,
        auto_selected_info=auto_selected_info,
        initial_n2=initial_n2,
        initial_he=initial_he,
        initial_cns=initial_cns,
        initial_otu=initial_otu,
    )


def _solve_max_time_with_catalog(
    catalog: Dict[str, Dict[str, Any]],
    depth: float,
    f_o2: float,
    f_he: float,
    cylinder_preset: str,
    fill_pressure_psi: float,
    reserve_rule: str,
    gf_low: float,
    gf_high: float,
    bottom_rmv: Optional[float],
    deco_rmv: Optional[float],
    elevation_ft: float,
    depth_units: str,
    volume_units: str,
    comp1_variant: str,
    o2_narcotic: bool = True,
) -> Dict[str, Any]:
    validate_gas_fractions(f_o2, f_he)
    _validate_unit_pair(depth_units, volume_units)
    depth = _require_finite("depth", depth, "ERR_DEPTH_TIME")
    if depth <= 0.0:
        raise DivePlannerValidationError("ERR_DEPTH_TIME", f"Target depth must be > 0, got {depth}.")
    if reserve_rule not in _RESERVE_USABLE_FRACTIONS:
        raise DivePlannerValidationError("ERR_RESERVE_RULE", f"Invalid reserve_rule: {reserve_rule}")
    defs = _unit_defaults(depth_units, volume_units)
    bottom_rmv = _require_finite(
        "bottom_rmv", defs["bottom_rmv"] if bottom_rmv is None else bottom_rmv, "ERR_KINEMATIC_RATE"
    )
    deco_rmv = _require_finite(
        "deco_rmv", defs["deco_rmv"] if deco_rmv is None else deco_rmv, "ERR_KINEMATIC_RATE"
    )
    if bottom_rmv <= 0.0 or deco_rmv <= 0.0:
        raise DivePlannerValidationError("ERR_KINEMATIC_RATE", "RMV values must be > 0.")
    _, total_vol = _cylinder_ideal_volume(
        catalog, cylinder_preset, fill_pressure_psi, f_o2, f_he, volume_units
    )
    usable_vol = total_vol * _RESERVE_USABLE_FRACTIONS[reserve_rule]

    gas_name = format_gas_name(f_o2, f_he)
    gas = GasMix(
        name=gas_name,
        f_o2=f_o2,
        f_he=f_he,
        role="bottom",
        max_po2=1.6,
        cylinder_preset=cylinder_preset,
        start_pressure_psi=fill_pressure_psi,
    )
    base_cfg = DiveConfig(
        dive_mode="OC",
        zhl16c_comp1_variant=comp1_variant,
        gf_low=gf_low,
        gf_high=gf_high,
        depth_units=depth_units,
        volume_units=volume_units,
        elevation_ft=elevation_ft,
        bottom_rmv=bottom_rmv,
        deco_rmv=deco_rmv,
        segments=[{"depth": depth, "time_min": 1.0}],
        oc_gases=[gas],
    )
    base_cfg.validate()

    table = get_zhl16c_table(base_cfg.zhl16c_comp1_variant)
    p_surf = surface_pressure_bar(base_cfg.elevation_ft)
    k_bar = get_hydrostatic_gradient_bar(base_cfg.depth_units, base_cfg.water_type)
    p_bottom = p_surf + depth * k_bar
    gf_low_dec = base_cfg.gf_low / 100.0
    gf_high_dec = base_cfg.gf_high / 100.0
    sp_deco_bar = _setpoint_to_bar(base_cfg.ccr_setpoint_deco, base_cfg.setpoint_units)
    n2_init = (p_surf - P_H2O_BAR) * AIR_F_N2
    init_n2 = [n2_init] * 16
    init_he = [0.0] * 16
    f_n2 = max(0.0, 1.0 - f_o2 - f_he)
    pi_bottom_n2, pi_bottom_he, _, _, _ = _alveolar_inert_unchecked(
        p_bottom, f_o2, f_he, f_n2, "OC", sp_deco_bar
    )

    if depth > 1e-6:
        travel_dt = depth / base_cfg.descent_rate
        post_desc_n2, post_desc_he = _evolve_tissues(
            init_n2, init_he, table, p_surf, p_bottom, travel_dt, gas, "OC", sp_deco_bar
        )
        descent_vol = bottom_rmv * (0.5 * (p_surf + p_bottom) / P0_BAR) * travel_dt
    else:
        travel_dt = 0.0
        post_desc_n2, post_desc_he = init_n2, init_he
        descent_vol = 0.0

    effective_last_stop = min(base_cfg.last_oc_stop, depth)
    candidate_stops = _build_candidate_stops(depth, effective_last_stop, base_cfg.stop_size)
    quantum_min = base_cfg.min_stop_time_sec / 60.0
    decay_q_n2, decay_q_he = _quantum_decay_factors(table, quantum_min)

    def bottom_turn_state(t_min: float) -> Tuple[List[float], List[float], float]:
        rem = max(0.5, t_min - travel_dt) if depth > 1e-6 else t_min
        if rem <= 1e-9:
            return list(post_desc_n2), list(post_desc_he), 0.0
        n2_b, he_b = _evolve_tissues_from_pi(
            post_desc_n2, post_desc_he, table, pi_bottom_n2, pi_bottom_he, pi_bottom_n2, pi_bottom_he, True, rem
        )
        return n2_b, he_b, bottom_rmv * (p_bottom / P0_BAR) * rem

    def fits_single_tank(t_min: float) -> bool:
        n2_cur, he_cur, bottom_vol = bottom_turn_state(t_min)
        vol_used = descent_vol + bottom_vol
        if round(vol_used, 1) > usable_vol:
            return False
        first_stop = _find_first_stop_depth(
            depth, effective_last_stop, candidate_stops, n2_cur, he_cur, table,
            p_surf, k_bar, gas, "OC", sp_deco_bar, gf_low_dec, gf_high_dec, base_cfg.ascent_rate,
        )
        if first_stop <= 0.0:
            asc_dt = depth / base_cfg.ascent_rate
            if asc_dt > 1e-9:
                vol_used += bottom_rmv * (0.5 * (p_bottom + p_surf) / P0_BAR) * asc_dt
            return round(vol_used, 1) <= usable_vol

        asc_dt = (depth - first_stop) / base_cfg.ascent_rate
        p_first = p_surf + first_stop * k_bar
        if asc_dt > 1e-9:
            n2_cur, he_cur = _evolve_tissues(n2_cur, he_cur, table, p_bottom, p_first, asc_dt, gas, "OC", sp_deco_bar)
            vol_used += bottom_rmv * (0.5 * (p_bottom + p_first) / P0_BAR) * asc_dt
            if round(vol_used, 1) > usable_vol:
                return False

        active_stops = [s for s in candidate_stops if s <= first_stop + 1e-6]
        for s_idx, stop_d in enumerate(active_stops):
            next_d = active_stops[s_idx + 1] if s_idx + 1 < len(active_stops) else 0.0
            asc_rate_next = base_cfg.deco_ascent_rate if next_d > 0 else base_cfg.surface_ascent_rate
            gf_next = gf_low_dec + (gf_high_dec - gf_low_dec) * ((first_stop - next_d) / first_stop)
            p_stop = p_surf + stop_d * k_bar
            p_next = p_surf + next_d * k_bar
            inter_dt = abs(stop_d - next_d) / asc_rate_next
            wait_min, _ = _solve_stop_wait_min(
                n2_cur, he_cur, table, p_stop, p_next, inter_dt, quantum_min,
                decay_q_n2, decay_q_he, gas, "OC", sp_deco_bar, gf_next,
            )
            if wait_min > 0.0 or s_idx == 0:
                if wait_min == 0.0:
                    wait_min = quantum_min
                if wait_min > 1e-9:
                    n2_cur, he_cur = _evolve_tissues(n2_cur, he_cur, table, p_stop, p_stop, wait_min, gas, "OC", sp_deco_bar)
                    vol_used += deco_rmv * (p_stop / P0_BAR) * wait_min
                    if round(vol_used, 1) > usable_vol:
                        return False
            if inter_dt > 1e-9:
                n2_cur, he_cur = _evolve_tissues(n2_cur, he_cur, table, p_stop, p_next, inter_dt, gas, "OC", sp_deco_bar)
                vol_used += deco_rmv * (0.5 * (p_stop + p_next) / P0_BAR) * inter_dt
                if round(vol_used, 1) > usable_vol:
                    return False
        return round(vol_used, 1) <= usable_vol

    # 1. Binary search for exact No-Decompression Limit (NDL) in [1, 300] minutes
    low_t, high_t = 1.0, 300.0
    ndl_min = 0.0
    for _ in range(18):
        mid = 0.5 * (low_t + high_t)
        n2_b, he_b, _ = bottom_turn_state(mid)
        if _can_ascend_to(
            depth, 0.0, n2_b, he_b, table, p_surf, k_bar,
            gas, "OC", sp_deco_bar, gf_high_dec, base_cfg.ascent_rate,
        ):
            ndl_min = mid
            low_t = mid
        else:
            high_t = mid

    # 2. Binary search for Tank-Limited Max Bottom Time (including required deco gas if single tank)
    max_gas_time = 0.0
    if fits_single_tank(1.0):
        low_g, high_g = 1.0, 240.0
        max_gas_time = 1.0
        for _ in range(18):
            mid = 0.5 * (low_g + high_g)
            if fits_single_tank(mid):
                max_gas_time = mid
                low_g = mid
            else:
                high_g = mid

    props = calculate_ead_end_mod_density(
        depth=depth,
        f_o2=f_o2,
        f_he=f_he,
        o2_narcotic=o2_narcotic,
        elevation_ft=elevation_ft,
        depth_units=depth_units,
    )
    t_lim_cns = noaa_t_lim_min(props["po2_at_depth_ata"])

    return {
        "depth": depth,
        "depth_units": depth_units,
        "gas_name": gas_name,
        "cylinder_preset": cylinder_preset,
        "total_cylinder_volume": round(total_vol, 1),
        "usable_gas_volume": round(usable_vol, 1),
        "volume_units": volume_units,
        "reserve_rule": reserve_rule,
        "no_decompression_limit_min": round(ndl_min, 1),
        "tank_limited_max_bottom_time_min": round(max_gas_time, 1),
        "cns_100_pct_limit_min": round(t_lim_cns, 1) if t_lim_cns else None,
        "po2_at_depth_ata": props["po2_at_depth_ata"],
        "end_at_depth": props["end"],
        "density_at_depth_g_l": props["density_at_depth_g_l"],
        "safety_notice": SAFETY_VERIFICATION_NOTICE,
    }


def solve_max_time_at_depth(
    depth: float,
    f_o2: float = 0.32,
    f_he: float = 0.0,
    cylinder_preset: str = "AL80",
    fill_pressure_psi: float = 3000.0,
    reserve_rule: str = "thirds",  # "thirds" | "half" | "all"
    gf_low: float = 30.0,
    gf_high: float = 85.0,
    bottom_rmv: Optional[float] = None,
    deco_rmv: Optional[float] = None,
    elevation_ft: float = 0.0,
    depth_units: str = "feet",
    volume_units: str = "cuft",
    comp1_variant: str = "1b",
    profiles_file: Optional[Path] = None,
    o2_narcotic: bool = True,
) -> Dict[str, Any]:
    """Variant 3A: Solves for NDL, Tank-Limited Max Bottom Time, and CNS-Limited Bottom Time at depth."""
    return _solve_max_time_with_catalog(
        catalog=get_cylinder_catalog(profiles_file),
        depth=depth,
        f_o2=f_o2,
        f_he=f_he,
        cylinder_preset=cylinder_preset,
        fill_pressure_psi=fill_pressure_psi,
        reserve_rule=reserve_rule,
        gf_low=gf_low,
        gf_high=gf_high,
        bottom_rmv=bottom_rmv,
        deco_rmv=deco_rmv,
        elevation_ft=elevation_ft,
        depth_units=depth_units,
        volume_units=volume_units,
        comp1_variant=comp1_variant,
        o2_narcotic=o2_narcotic,
    )


def solve_max_depth_envelope(
    cylinder_preset: str = "AL80",
    fill_pressure_psi: float = 3000.0,
    f_o2: float = 0.32,
    f_he: float = 0.0,
    max_po2_ata: float = 1.40,
    max_end: Optional[float] = None,
    o2_narcotic: bool = True,
    reserve_rule: str = "thirds",
    min_practical_bottom_time_min: float = 10.0,
    bottom_rmv: Optional[float] = None,
    deco_rmv: Optional[float] = None,
    gf_low: float = 30.0,
    gf_high: float = 85.0,
    elevation_ft: float = 0.0,
    depth_units: str = "feet",
    volume_units: str = "cuft",
    profiles_file: Optional[Path] = None,
) -> Dict[str, Any]:
    """Variant 2: Given tank size and gas type, calculates how deep the diver can safely go."""
    validate_gas_fractions(f_o2, f_he)
    _validate_unit_pair(depth_units, volume_units)
    defs = _unit_defaults(depth_units, volume_units)
    if max_end is None:
        max_end = defs["max_end"]
    if bottom_rmv is None:
        bottom_rmv = defs["bottom_rmv"]
    if deco_rmv is None:
        deco_rmv = defs["deco_rmv"]
    max_po2_ata = _require_finite("max_po2_ata", max_po2_ata, "ERR_PO2")
    max_end = _require_finite("max_end", max_end, "ERR_DEPTH_TIME")
    min_practical_bottom_time_min = _require_finite(
        "min_practical_bottom_time_min", min_practical_bottom_time_min, "ERR_DEPTH_TIME"
    )
    if max_po2_ata <= 0.16 or max_po2_ata > 2.0:
        raise DivePlannerValidationError("ERR_PO2", f"Invalid max_po2_ata: {max_po2_ata}.")
    if max_end <= 0.0 or min_practical_bottom_time_min <= 0.0:
        raise DivePlannerValidationError("ERR_DEPTH_TIME", "max_end and min_practical_bottom_time_min must be > 0.")
    if reserve_rule not in _RESERVE_USABLE_FRACTIONS:
        raise DivePlannerValidationError("ERR_RESERVE_RULE", f"Invalid reserve_rule: {reserve_rule}")
    props = calculate_ead_end_mod_density(
        depth=100.0 if depth_units == "feet" else 30.0,
        f_o2=f_o2,
        f_he=f_he,
        o2_narcotic=o2_narcotic,
        max_po2_ata=max_po2_ata,
        max_end=max_end,
        elevation_ft=elevation_ft,
        depth_units=depth_units,
    )
    mod_limit = props["mod_working"]
    mnd_limit = props["mnd"]
    mdd_5_2 = props["mdd_5_2_g_l"]
    mdd_6_2 = props["mdd_6_2_g_l"]

    catalog = get_cylinder_catalog(profiles_file)
    cap, total_vol = _cylinder_ideal_volume(
        catalog, cylinder_preset, fill_pressure_psi, f_o2, f_he, volume_units
    )
    usable_vol = total_vol * _RESERVE_USABLE_FRACTIONS[reserve_rule]

    # Find maximum depth where usable_vol supports at least min_practical_bottom_time_min
    step_d = defs["stop_size"]
    max_search_d = min(350.0 if depth_units == "feet" else 105.0, mod_limit + step_d * 2)
    envelope_table: List[Dict[str, Any]] = []
    gas_volume_max_depth = 0.0

    def _record_envelope_depth(eval_d: float, depth_digits: int = 0) -> None:
        nonlocal gas_volume_max_depth
        t_info = _solve_max_time_with_catalog(
            catalog=catalog,
            depth=eval_d,
            f_o2=f_o2,
            f_he=f_he,
            cylinder_preset=cylinder_preset,
            fill_pressure_psi=fill_pressure_psi,
            reserve_rule=reserve_rule,
            gf_low=gf_low,
            gf_high=gf_high,
            bottom_rmv=bottom_rmv,
            deco_rmv=deco_rmv,
            elevation_ft=elevation_ft,
            depth_units=depth_units,
            volume_units=volume_units,
            comp1_variant="1b",
            o2_narcotic=o2_narcotic,
        )
        if t_info["tank_limited_max_bottom_time_min"] >= min_practical_bottom_time_min:
            gas_volume_max_depth = eval_d
        envelope_table.append({
            "depth": round(eval_d, depth_digits),
            "ndl_min": t_info["no_decompression_limit_min"],
            "max_tank_bottom_time_min": t_info["tank_limited_max_bottom_time_min"],
            "po2_ata": t_info["po2_at_depth_ata"],
            "end": t_info["end_at_depth"],
            "density_g_l": t_info["density_at_depth_g_l"],
            "within_mod": eval_d <= mod_limit + 0.5,
            "within_mnd": eval_d <= mnd_limit + 0.5,
            "within_density_5_2": t_info["density_at_depth_g_l"] <= 5.20,
        })

    d_cur = step_d * 3
    while d_cur <= max_search_d + 1e-6:
        _record_envelope_depth(d_cur, depth_digits=0)
        d_cur += step_d
    if not envelope_table and mod_limit > 0.0:
        _record_envelope_depth(mod_limit, depth_digits=1)

    ceilings = {
        "MOD_PO2_LIMIT": mod_limit,
        "MND_NARCOSIS_LIMIT": mnd_limit,
        "MDD_DENSITY_5_2_LIMIT": mdd_5_2,
        "TANK_VOLUME_LIMIT": gas_volume_max_depth,
    }
    limiting_factor = min(ceilings, key=lambda k: ceilings[k])
    max_safe_depth = ceilings[limiting_factor]

    return {
        "cylinder_preset": cylinder_preset,
        "cylinder_name": cap["cylinder_name"],
        "fill_pressure_psi": fill_pressure_psi,
        "gas_name": format_gas_name(f_o2, f_he),
        "f_o2": f_o2,
        "f_he": f_he,
        "depth_units": depth_units,
        "volume_units": volume_units,
        "total_volume": round(total_vol, 1),
        "usable_volume": round(usable_vol, 1),
        "reserve_rule": reserve_rule,
        "ceilings": {
            "mod_po2_limit": round(mod_limit, 1),
            "mnd_narcosis_limit": round(mnd_limit, 1),
            "mdd_density_5_2_limit": round(mdd_5_2, 1),
            "mdd_density_6_2_limit": round(mdd_6_2, 1),
            "tank_volume_limit_for_min_time": round(gas_volume_max_depth, 1),
        },
        "max_safe_operating_depth": round(max_safe_depth, 1),
        "limiting_factor": limiting_factor,
        "depth_time_envelope": envelope_table,
        "safety_notice": SAFETY_VERIFICATION_NOTICE,
    }


def solve_rock_bottom(
    depth: float,
    bottom_time_min: float,
    f_o2: float = 0.21,
    f_he: float = 0.0,
    cylinder_preset: str = "2xLP85",
    fill_pressure_psi: float = 2640.0,
    first_switch_depth: Optional[float] = None,
    stressed_rmv_per_diver: Optional[float] = None,
    num_divers_sharing: int = 2,
    problem_solving_time_min: float = 1.0,
    ascent_rate: Optional[float] = None,
    elevation_ft: float = 0.0,
    depth_units: str = "feet",
    volume_units: str = "cuft",
    profiles_file: Optional[Path] = None,
) -> Dict[str, Any]:
    """Variant 3B: Computes Minimum Gas ('Rock Bottom') and Turn Pressure for team gas sharing."""
    _validate_unit_pair(depth_units, volume_units)
    defs = _unit_defaults(depth_units, volume_units)
    if first_switch_depth is None:
        first_switch_depth = defs["first_switch_depth"]
    if stressed_rmv_per_diver is None:
        stressed_rmv_per_diver = defs["stressed_rmv"]
    if ascent_rate is None:
        ascent_rate = defs["ascent_rate"]
    depth = _require_finite("depth", depth, "ERR_DEPTH_TIME")
    bottom_time_min = _require_finite("bottom_time_min", bottom_time_min, "ERR_DEPTH_TIME")
    first_switch_depth = _require_finite("first_switch_depth", first_switch_depth, "ERR_DEPTH_TIME")
    stressed_rmv_per_diver = _require_finite("stressed_rmv_per_diver", stressed_rmv_per_diver, "ERR_KINEMATIC_RATE")
    problem_solving_time_min = _require_finite("problem_solving_time_min", problem_solving_time_min, "ERR_DEPTH_TIME")
    ascent_rate = _require_finite("ascent_rate", ascent_rate, "ERR_KINEMATIC_RATE")
    if depth <= 0.0 or bottom_time_min <= 0.0 or first_switch_depth < 0.0 or problem_solving_time_min < 0.0:
        raise DivePlannerValidationError("ERR_DEPTH_TIME", "Invalid depth or time inputs for rock-bottom calculation.")
    if ascent_rate <= 0.0 or stressed_rmv_per_diver <= 0.0:
        raise DivePlannerValidationError("ERR_KINEMATIC_RATE", "ascent_rate and stressed_rmv_per_diver must be > 0.")
    if isinstance(num_divers_sharing, bool) or not isinstance(num_divers_sharing, int) or num_divers_sharing < 1:
        raise DivePlannerValidationError("ERR_NUMERIC", "num_divers_sharing must be an integer >= 1.")
    p_surf = surface_pressure_bar(elevation_ft)
    k = get_hydrostatic_gradient_bar(depth_units, water_type="salt")
    p_bottom = p_surf + depth * k
    target_switch = min(depth, max(0.0, first_switch_depth))
    p_switch = p_surf + target_switch * k

    team_rmv = stressed_rmv_per_diver * num_divers_sharing
    vol_problem = team_rmv * (p_bottom / P0_BAR) * problem_solving_time_min
    asc_time = abs(depth - target_switch) / ascent_rate
    p_avg_asc = 0.5 * (p_bottom + p_switch)
    vol_ascent = team_rmv * (p_avg_asc / P0_BAR) * asc_time
    rock_bottom_vol = vol_problem + vol_ascent

    _, total_vol = _cylinder_ideal_volume(
        get_cylinder_catalog(profiles_file), cylinder_preset, fill_pressure_psi, f_o2, f_he, volume_units
    )
    psi_per_unit = fill_pressure_psi / max(1e-6, total_vol)
    rock_bottom_psi = math.ceil((rock_bottom_vol * psi_per_unit) / 50.0) * 50.0
    thirds_turn_psi = math.ceil((fill_pressure_psi * (2.0 / 3.0)) / 50.0) * 50.0
    rock_bottom_turn_psi = min(
        fill_pressure_psi,
        math.ceil(((fill_pressure_psi + rock_bottom_psi) * 0.5) / 50.0) * 50.0,
    )
    warnings: List[str] = []
    if rock_bottom_psi >= fill_pressure_psi:
        effective_turn_psi = fill_pressure_psi
        turn_governing_rule = "INSUFFICIENT_CYLINDER"
        warnings.append(
            f"INSUFFICIENT_CYLINDER_CAPACITY: Rock bottom reserve ({rock_bottom_psi:.0f} psi) meets or exceeds "
            f"starting cylinder fill ({fill_pressure_psi:.0f} psi). Use a larger cylinder, shallower depth, or higher switch depth."
        )
    elif rock_bottom_turn_psi > thirds_turn_psi:
        effective_turn_psi = rock_bottom_turn_psi
        turn_governing_rule = "ROCK_BOTTOM"
        warnings.append(
            f"ROCK_BOTTOM_EXCEEDS_THIRDS: Rock bottom reserve ({rock_bottom_psi:.0f} psi) exceeds one-third of starting fill "
            f"({fill_pressure_psi / 3.0:.0f} psi). Effective turn pressure raised from {thirds_turn_psi:.0f} psi (Rule of Thirds) "
            f"to {effective_turn_psi:.0f} psi."
        )
    else:
        effective_turn_psi = thirds_turn_psi
        turn_governing_rule = "RULE_OF_THIRDS"
    usable_before_turn_psi = max(0.0, fill_pressure_psi - effective_turn_psi)

    psi_to_bar = P0_BAR / P0_PSI
    return {
        "depth": depth,
        "bottom_time_min": bottom_time_min,
        "depth_units": depth_units,
        "cylinder_preset": cylinder_preset,
        "fill_pressure_psi": fill_pressure_psi,
        "first_gas_switch_depth": target_switch,
        "num_divers_sharing": num_divers_sharing,
        "problem_solving_time_min": problem_solving_time_min,
        "ascent_rate": ascent_rate,
        "team_stressed_rmv": round(team_rmv, 2),
        "problem_resolution_volume": round(vol_problem, 1),
        "emergency_ascent_volume": round(vol_ascent, 1),
        "rock_bottom_volume": round(rock_bottom_vol, 1),
        "volume_units": volume_units,
        "rock_bottom_pressure_psi": round(rock_bottom_psi, 0),
        "rock_bottom_pressure_bar": round(rock_bottom_psi * psi_to_bar, 0),
        "rule_of_thirds_turn_pressure_psi": round(thirds_turn_psi, 0),
        "rule_of_thirds_turn_pressure_bar": round(thirds_turn_psi * psi_to_bar, 0),
        "rock_bottom_turn_pressure_psi": round(rock_bottom_turn_psi, 0),
        "rock_bottom_turn_pressure_bar": round(rock_bottom_turn_psi * psi_to_bar, 0),
        "effective_turn_pressure_psi": round(effective_turn_psi, 0),
        "effective_turn_pressure_bar": round(effective_turn_psi * psi_to_bar, 0),
        "turn_governing_rule": turn_governing_rule,
        "usable_before_turn_psi": round(usable_before_turn_psi, 0),
        "warnings": warnings,
        "safety_notice": SAFETY_VERIFICATION_NOTICE,
    }


def _solve_what_if_with_catalog(
    cfg: DiveConfig,
    catalog: Dict[str, Dict[str, Any]],
    gf_pairs: Optional[List[Tuple[float, float]]] = None,
    include_lost_gas: bool = True,
) -> Dict[str, Any]:
    if gf_pairs is None:
        gf_pairs = [(20.0, 80.0), (30.0, 70.0), (30.0, 85.0), (40.0, 85.0)]
    scenarios: List[Dict[str, Any]] = []

    def record_scenario(label: str, scenario_cfg: DiveConfig, schedule_mode: str) -> None:
        res, _, _ = _execute_single_schedule(scenario_cfg, schedule_mode=schedule_mode, catalog=catalog)
        s = res["summary"]
        scenarios.append({
            "scenario": label,
            "gf_low": scenario_cfg.gf_low,
            "gf_high": scenario_cfg.gf_high,
            "first_stop_depth": s["first_stop_depth"],
            "total_deco_min": s["total_deco_min"],
            "total_runtime_min": s["total_runtime_min"],
            "final_cns_pct": s["final_cns_pct"],
            "final_otu": s["final_otu"],
        })

    for gfl, gfh in gf_pairs:
        gfl_val = _require_finite("gf_low", gfl, "ERR_GF_RANGE")
        gfh_val = _require_finite("gf_high", gfh, "ERR_GF_RANGE")
        record_scenario(f"GF {int(gfl_val)}/{int(gfh_val)} (All Gases)", replace(cfg, gf_low=gfl_val, gf_high=gfh_val), cfg.dive_mode)

    if include_lost_gas and cfg.dive_mode == "OC" and len(cfg.oc_gases) > 1:
        for lost_idx, lost_g in enumerate(cfg.oc_gases):
            if lost_g.role != "deco" or not lost_g.enabled:
                continue
            rem_gases = [replace(g, enabled=(g.enabled and idx != lost_idx)) for idx, g in enumerate(cfg.oc_gases)]
            if not any(g.enabled for g in rem_gases):
                continue
            c_copy = replace(cfg, oc_gases=rem_gases)
            record_scenario(f"Lost Deco Gas: {lost_g.name}", c_copy, "OC")

    return {
        "scenarios": scenarios,
        "safety_notice": SAFETY_VERIFICATION_NOTICE,
    }


def solve_what_if_comparison(
    cfg: DiveConfig,
    gf_pairs: Optional[List[Tuple[float, float]]] = None,
    include_lost_gas: bool = True,
) -> Dict[str, Any]:
    """Variant 3C: Runs sensitivity analysis across GF pairs and lost-deco-gas failure modes."""
    return _solve_what_if_with_catalog(cfg, get_cylinder_catalog(None), gf_pairs, include_lost_gas)


def solve_repetitive_dive(
    dive1_cfg: DiveConfig,
    surface_interval_min: float,
    dive2_cfg: DiveConfig,
) -> Dict[str, Any]:
    """Variant 3D: Evolves Dive 1 -> Surface Interval (Haldane + 90m CNS decay) -> Dive 2."""
    surface_interval_min = _require_finite("surface_interval_min", surface_interval_min, "ERR_SI")
    if surface_interval_min < 0.0:
        raise DivePlannerValidationError("ERR_SI", f"Surface interval must be >= 0, got {surface_interval_min}.")

    dive1_cfg.validate()
    dive2_cfg.validate()
    catalog = get_cylinder_catalog(None)
    primary1, n2_after_d1, he_after_d1 = _execute_single_schedule(
        dive1_cfg, schedule_mode=dive1_cfg.dive_mode, catalog=catalog, validate=False
    )
    cns_after_d1 = primary1["summary"]["final_cns_pct"]
    otu_after_d1 = primary1["summary"]["final_otu"]

    p_surf = surface_pressure_bar(dive1_cfg.elevation_ft)
    table = get_zhl16c_table(dive2_cfg.zhl16c_comp1_variant)
    air_surface = GasMix(name="Surface Air", f_o2=AIR_F_O2, f_he=0.0)
    n2_after_si, he_after_si = _evolve_tissues(
        n2_after_d1,
        he_after_d1,
        table,
        p_surf,
        p_surf,
        surface_interval_min,
        air_surface,
        "OC",
        P0_BAR,
    )
    cns_after_si = decay_cns_surface_interval(cns_after_d1, surface_interval_min)

    primary2, _, _ = _execute_single_schedule(
        dive2_cfg,
        schedule_mode=dive2_cfg.dive_mode,
        initial_n2=n2_after_si,
        initial_he=he_after_si,
        initial_cns=cns_after_si,
        initial_otu=otu_after_d1,
        catalog=catalog,
        validate=False,
    )

    return {
        "surface_interval_min": surface_interval_min,
        "cns_before_si_pct": cns_after_d1,
        "cns_after_si_pct": round(cns_after_si, 1),
        "dive_1": primary1["summary"],
        "dive_2": primary2["summary"],
        "dive_2_full_plan": primary2,
        "safety_notice": SAFETY_VERIFICATION_NOTICE,
    }


def solve_ccr_bailout_sizing(
    depth: float,
    bottom_time_min: float,
    diluent_f_o2: float = 0.13,
    diluent_f_he: float = 0.54,
    setpoint_bottom_ata: float = 1.20,
    setpoint_deco_ata: float = 1.30,
    bailout_bottom_rmv: Optional[float] = None,
    bailout_deco_rmv: Optional[float] = None,
    gf_low: float = 30.0,
    gf_high: float = 85.0,
    elevation_ft: float = 0.0,
    depth_units: str = "feet",
    volume_units: str = "cuft",
) -> Dict[str, Any]:
    """Variant 3E: Computes CCR loop failure bailout schedule and recommends stage cylinders."""
    _validate_unit_pair(depth_units, volume_units)
    validate_gas_fractions(diluent_f_o2, diluent_f_he, "CCR Diluent")
    defs = _unit_defaults(depth_units, volume_units)
    if bailout_bottom_rmv is None:
        bailout_bottom_rmv = defs["bailout_bottom_rmv"]
    if bailout_deco_rmv is None:
        bailout_deco_rmv = defs["bailout_deco_rmv"]
    best = calculate_best_mix_for_depth(
        depth=depth,
        max_po2_ata=1.40,
        max_end=defs["max_end"],
        elevation_ft=elevation_ft,
        depth_units=depth_units,
    )
    bailout_gases = [
        GasMix(
            name=f"Bailout {format_gas_name(diluent_f_o2, diluent_f_he)}",
            f_o2=diluent_f_o2,
            f_he=diluent_f_he,
            role="bailout",
            max_po2=1.40,
            switch_depth=depth,
            cylinder_preset="AL80",
            start_pressure_psi=3000.0,
        ),
        *_standard_deco_gases(depth_units, role="bailout", name_prefix="Bailout "),
    ]
    cfg = DiveConfig(
        dive_mode="CCR",
        include_bailout=True,
        gf_low=gf_low,
        gf_high=gf_high,
        depth_units=depth_units,
        volume_units=volume_units,
        elevation_ft=elevation_ft,
        bottom_rmv=bailout_bottom_rmv,
        deco_rmv=bailout_deco_rmv,
        ccr_setpoint_bottom=setpoint_bottom_ata,
        ccr_setpoint_deco=setpoint_deco_ata,
        segments=[{"depth": depth, "time_min": bottom_time_min}],
        ccr_diluent=GasMix(
            name=f"Diluent {format_gas_name(diluent_f_o2, diluent_f_he)}",
            f_o2=diluent_f_o2,
            f_he=diluent_f_he,
            role="diluent",
        ),
        bailout_gases=bailout_gases,
    )
    res = plan_dive(cfg)
    bo = res["bailout_plan"]
    stage_recommendations: List[Dict[str, Any]] = []
    al40_max, al80_max = (38.0, 77.0) if volume_units == "cuft" else (1050.0, 2150.0)
    for cyl in bo["cylinder_logistics"]:
        vol_req = cyl["volume_consumed"] * 1.25  # 25% safety margin for bailout stage sizing
        if vol_req <= al40_max:
            rec_cyl = "AL40"
        elif vol_req <= al80_max:
            rec_cyl = "AL80"
        else:
            rec_cyl = "2xAL80 (Two Stages)"
        stage_recommendations.append({
            "gas_name": cyl["gas_name"],
            "volume_consumed": cyl["volume_consumed"],
            "volume_with_25pct_margin": round(vol_req, 1),
            "volume_units": volume_units,
            "recommended_stage_cylinder": rec_cyl,
            "single_cylinder_status": cyl["status"],
        })
    return {
        "depth": depth,
        "bottom_time_min": bottom_time_min,
        "depth_units": depth_units,
        "ccr_primary_summary": res["primary_plan"]["summary"],
        "bailout_summary": bo["summary"],
        "stage_cylinder_recommendations": stage_recommendations,
        "recommended_diluent_for_depth": best["best_mix_name"],
        "safety_notice": SAFETY_VERIFICATION_NOTICE,
    }


ALLOWED_GAS_KEYS = {f.name for f in fields(GasMix)}
_GAS_CONFIG_KEYS = frozenset({"oc_gases", "bailout_gases", "ccr_diluent"})
_ALLOWED_CONFIG_SCALAR_KEYS = frozenset(f.name for f in fields(DiveConfig)) - _GAS_CONFIG_KEYS
_ALLOWED_CONFIG_TOP_KEYS = _ALLOWED_CONFIG_SCALAR_KEYS | _GAS_CONFIG_KEYS
ALLOWED_SEGMENT_KEYS = {"depth", "time_min", "gas_name"}


def _gas_mix_from_dict(raw_gas: Any, field_name: str, default_role: Optional[str] = None) -> GasMix:
    """Validates a raw gas dictionary against GasMix schema fields and rejects undefined keys."""
    if not isinstance(raw_gas, dict):
        raise DivePlannerValidationError("ERR_GAS_FRACTIONS", f"'{field_name}' entry must be an object.")
    unknown_keys = sorted(set(raw_gas.keys()) - ALLOWED_GAS_KEYS)
    if unknown_keys:
        raise DivePlannerValidationError(
            "ERR_UNKNOWN_KEY",
            f"Undefined key(s) in '{field_name}': {', '.join(unknown_keys)}.",
        )
    for req_key in ("name", "f_o2", "f_he"):
        if req_key not in raw_gas:
            raise DivePlannerValidationError(
                "ERR_GAS_FRACTIONS",
                f"Missing required key '{req_key}' in '{field_name}'.",
            )
    gas_kwargs = dict(raw_gas)
    if "role" not in gas_kwargs and default_role is not None:
        gas_kwargs["role"] = default_role
    return GasMix(**gas_kwargs)


def config_from_dict(data: Dict[str, Any]) -> DiveConfig:
    """Constructs a validated DiveConfig instance from a raw dictionary, rejecting undefined keys."""
    if not isinstance(data, dict):
        raise DivePlannerValidationError("ERR_MALFORMED_JSON", "Dive configuration must be a JSON object.")

    unknown_top_keys = sorted(set(data.keys()) - _ALLOWED_CONFIG_TOP_KEYS)
    if unknown_top_keys:
        raise DivePlannerValidationError(
            "ERR_UNKNOWN_KEY",
            f"Undefined configuration key(s): {', '.join(unknown_top_keys)}.",
        )
    if "dive_mode" not in data:
        raise DivePlannerValidationError("ERR_MODE", "Missing required configuration key 'dive_mode'.")
    if "segments" not in data:
        raise DivePlannerValidationError("ERR_DEPTH_TIME", "Missing required configuration key 'segments'.")

    oc_raw = data.get("oc_gases", [])
    if not isinstance(oc_raw, list):
        raise DivePlannerValidationError("ERR_GAS_FRACTIONS", "'oc_gases' must be a list.")
    oc_gases = [_gas_mix_from_dict(g, f"oc_gases[{i}]") for i, g in enumerate(oc_raw)]

    bo_raw = data.get("bailout_gases", [])
    if not isinstance(bo_raw, list):
        raise DivePlannerValidationError("ERR_GAS_FRACTIONS", "'bailout_gases' must be a list.")
    bailout_gases = [_gas_mix_from_dict(g, f"bailout_gases[{i}]", default_role="bailout") for i, g in enumerate(bo_raw)]

    dil_raw = data.get("ccr_diluent")
    if dil_raw is not None:
        ccr_dil: Optional[GasMix] = _gas_mix_from_dict(dil_raw, "ccr_diluent", default_role="diluent")
    else:
        ccr_dil = None

    if "segments" in data:
        if not isinstance(data["segments"], list):
            raise DivePlannerValidationError("ERR_DEPTH_TIME", "'segments' must be a list.")
        for idx, seg in enumerate(data["segments"]):
            if not isinstance(seg, dict):
                raise DivePlannerValidationError("ERR_DEPTH_TIME", f"Segment {idx} must be an object.")
            unknown_seg_keys = sorted(set(seg.keys()) - ALLOWED_SEGMENT_KEYS)
            if unknown_seg_keys:
                raise DivePlannerValidationError(
                    "ERR_UNKNOWN_KEY",
                    f"Undefined key(s) in segments[{idx}]: {', '.join(unknown_seg_keys)}.",
                )

    kwargs = {}
    for k, v in data.items():
        if k not in _ALLOWED_CONFIG_SCALAR_KEYS:
            continue
        if v is None:
            raise DivePlannerValidationError("ERR_TYPE", f"Configuration field '{k}' cannot be null.")
        kwargs[k] = v
    kwargs["oc_gases"] = oc_gases
    kwargs["bailout_gases"] = bailout_gases
    kwargs["ccr_diluent"] = ccr_dil
    cfg = DiveConfig(**kwargs)
    cfg.validate()
    return cfg


PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_PROFILES_PATH = PROJECT_ROOT / "assets" / "synthetic_dive_profiles.json"


def _to_relative_path_str(p: Path) -> str:
    """Formats a path relative to PROJECT_ROOT when inside the repository."""
    try:
        return p.resolve().relative_to(PROJECT_ROOT).as_posix()
    except ValueError:
        return p.name


def _read_json_file(target_path: Path) -> Dict[str, Any]:
    """Reads and parses a JSON object file, propagating FileNotFoundError and raising ERR_MALFORMED_JSON otherwise."""
    try:
        parsed = json.loads(target_path.read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        raise
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise DivePlannerValidationError(
            "ERR_MALFORMED_JSON", f"Failed to parse JSON from {_to_relative_path_str(target_path)}: {exc}"
        ) from exc
    if not isinstance(parsed, dict):
        raise DivePlannerValidationError(
            "ERR_MALFORMED_JSON", f"Expected top-level JSON object in {_to_relative_path_str(target_path)}."
        )
    return parsed


def _read_required_store(target_path: Path) -> Tuple[Dict[str, Any], str]:
    rel_str = _to_relative_path_str(target_path)
    try:
        return _read_json_file(target_path), rel_str
    except FileNotFoundError as exc:
        raise DivePlannerValidationError("ERR_FILE_NOT_FOUND", f"Profiles file not found: {rel_str}") from exc


def _write_text_atomic(target_path: Path, payload: str, prefix: Optional[str] = None) -> None:
    """Atomically writes a UTF-8 text payload via a sibling temp file and os.replace."""
    target_path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(
        prefix=prefix if prefix is not None else f".{target_path.name}.",
        suffix=".tmp",
        dir=str(target_path.parent),
    )
    fh = None
    try:
        fh = os.fdopen(fd, "w", encoding="utf-8")
        with fh:
            fh.write(payload)
        os.replace(tmp_name, target_path)
    except BaseException:
        if fh is None:
            try:
                os.close(fd)
            except OSError:
                pass
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def _write_json_atomic(target_path: Path, data: Dict[str, Any]) -> None:
    """Atomically writes a JSON payload via a sibling temp file and os.replace."""
    _write_text_atomic(target_path, json.dumps(data, indent=2) + "\n")


def _commit_store(target_path: Path, raw: Dict[str, Any], rebuild_dashboard: bool) -> bool:
    _write_json_atomic(target_path, raw)
    return rebuild_dashboard and target_path.resolve() == DEFAULT_PROFILES_PATH.resolve() and _rebuild_dashboard_if_present()


def _extract_profiles_list(raw: Dict[str, Any], target_path: Path) -> List[Dict[str, Any]]:
    """Extracts and validates the 'profiles' list from a profile store JSON object."""
    profiles = raw.get("profiles", [])
    if not isinstance(profiles, list):
        raise DivePlannerValidationError(
            "ERR_MALFORMED_JSON", f"'profiles' in {_to_relative_path_str(target_path)} must be a list."
        )
    for idx, item in enumerate(profiles):
        if not isinstance(item, dict):
            raise DivePlannerValidationError(
                "ERR_MALFORMED_JSON", f"profiles[{idx}] in {_to_relative_path_str(target_path)} must be a JSON object."
            )
        pid = item.get("profile_id")
        if not isinstance(pid, str) or not pid.strip():
            raise DivePlannerValidationError(
                "ERR_MALFORMED_JSON", f"profiles[{idx}] in {_to_relative_path_str(target_path)} is missing a valid 'profile_id'."
            )
    return profiles


def _rebuild_dashboard_if_present() -> bool:
    """Regenerates dashboard.html when the default profile store is updated."""
    try:
        root_str = str(PROJECT_ROOT)
        if root_str not in sys.path:
            sys.path.insert(0, root_str)
        from scripts import build_dashboard
        build_dashboard.main()
        return True
    except Exception as exc:
        LOGGER.warning("Dashboard rebuild failed: %s", exc)
        return False


def list_saved_profiles(profiles_file: Optional[Path] = None) -> Dict[str, Any]:
    """Lists all saved dive profiles in the JSON profile store."""
    target_path = profiles_file or DEFAULT_PROFILES_PATH
    rel_str = _to_relative_path_str(target_path)
    try:
        raw = _read_json_file(target_path)
    except FileNotFoundError:
        return {"profiles_file": rel_str, "count": 0, "profiles": []}
    profiles = _extract_profiles_list(raw, target_path)
    summary_list: List[Dict[str, Any]] = []
    for idx, item in enumerate(profiles):
        cfg = item.get("config")
        if not isinstance(cfg, dict):
            raise DivePlannerValidationError(
                "ERR_MALFORMED_JSON", f"profiles[{idx}].config in {rel_str} must be a JSON object."
            )
        segs = cfg.get("segments")
        if not isinstance(segs, list) or not segs or not isinstance(segs[0], dict):
            raise DivePlannerValidationError(
                "ERR_MALFORMED_JSON", f"profiles[{idx}].config.segments in {rel_str} must be a non-empty list of objects."
            )
        summary_list.append({
            "profile_id": item.get("profile_id", ""),
            "title": item.get("title", ""),
            "scenario_type": item.get("scenario_type", item.get("description", "Custom Dive Profile")),
            "dive_mode": cfg.get("dive_mode", "OC"),
            "depth": segs[0].get("depth", 0),
            "time_min": segs[0].get("time_min", 0),
            "depth_units": cfg.get("depth_units", "feet"),
            "gf_low": cfg.get("gf_low", 30),
            "gf_high": cfg.get("gf_high", 85),
        })
    return {
        "profiles_file": rel_str,
        "count": len(summary_list),
        "profiles": summary_list,
    }


def save_profile_to_store(
    profile_id: str,
    cfg_dict: Dict[str, Any],
    title: Optional[str] = None,
    scenario_type: str = "User Saved Dive Profile",
    profiles_file: Optional[Path] = None,
    rebuild_dashboard: bool = True,
) -> Dict[str, Any]:
    """Creates or updates a dive profile in the JSON profile store and refreshes dashboard.html."""
    if not isinstance(profile_id, str) or not profile_id.strip():
        raise DivePlannerValidationError("ERR_PROFILE_ID", "profile_id cannot be empty.")
    clean_id = profile_id.strip()
    validated_cfg = config_from_dict(cfg_dict)

    target_path = profiles_file or DEFAULT_PROFILES_PATH
    try:
        raw = _read_json_file(target_path)
        profiles_list = _extract_profiles_list(raw, target_path)
    except FileNotFoundError:
        raw = {
            "dataset_name": "technical_dive_profiles_v2",
            "description": "Technical scuba diving profile library.",
            "profiles": [],
        }
        profiles_list = raw["profiles"]

    d_val = float(validated_cfg.segments[0]["depth"])
    t_val = float(validated_cfg.segments[0]["time_min"])
    d_unit = "ft" if validated_cfg.depth_units == "feet" else "m"
    mode_str = validated_cfg.dive_mode
    gfl = int(validated_cfg.gf_low)
    gfh = int(validated_cfg.gf_high)
    if mode_str == "CCR" and validated_cfg.ccr_diluent is not None:
        primary_gas_name = validated_cfg.ccr_diluent.name or "CCR"
    elif validated_cfg.oc_gases:
        primary_gas_name = validated_cfg.oc_gases[0].name or "Mix"
    else:
        primary_gas_name = "Mix"
    resolved_title = (
        title.strip()
        if isinstance(title, str) and title.strip()
        else f"{mode_str} {primary_gas_name} - {d_val:.0f} {d_unit} for {t_val:.0f} min (GF {gfl}/{gfh})"
    )

    new_entry = {
        "profile_id": clean_id,
        "title": resolved_title,
        "scenario_type": scenario_type,
        "config": cfg_dict,
    }

    existing_idx = next((i for i, p in enumerate(profiles_list) if p.get("profile_id") == clean_id), None)
    updated = existing_idx is not None
    if existing_idx is not None:
        profiles_list[existing_idx] = new_entry
    else:
        profiles_list.append(new_entry)
    raw["profiles"] = profiles_list
    dash_rebuilt = _commit_store(target_path, raw, rebuild_dashboard)

    return {
        "action": "updated" if updated else "created",
        "profile_id": clean_id,
        "title": resolved_title,
        "profiles_file": _to_relative_path_str(target_path),
        "total_profiles": len(profiles_list),
        "dashboard_updated": dash_rebuilt,
    }


def delete_profile_from_store(
    profile_id: str,
    profiles_file: Optional[Path] = None,
    rebuild_dashboard: bool = True,
) -> Dict[str, Any]:
    """Deletes a profile by profile_id from the JSON profile store and refreshes dashboard.html."""
    if not isinstance(profile_id, str) or not profile_id.strip():
        raise DivePlannerValidationError("ERR_PROFILE_ID", "profile_id cannot be empty.")
    clean_id = profile_id.strip()
    target_path = profiles_file or DEFAULT_PROFILES_PATH
    raw, rel_str = _read_required_store(target_path)
    profiles = _extract_profiles_list(raw, target_path)
    before = len(profiles)
    remaining = [p for p in profiles if p.get("profile_id") != clean_id]
    if len(remaining) == before:
        raise DivePlannerValidationError("ERR_PROFILE_ID", f"Profile ID '{clean_id}' not found in {rel_str}.")
    raw["profiles"] = remaining
    dash_rebuilt = _commit_store(target_path, raw, rebuild_dashboard)

    return {
        "action": "deleted",
        "profile_id": clean_id,
        "profiles_file": rel_str,
        "total_profiles": len(remaining),
        "dashboard_updated": dash_rebuilt,
    }


def _parse_custom_cylinders_from_raw(raw: Dict[str, Any], target_path: Path) -> Dict[str, Dict[str, Any]]:
    raw_cyls = raw.get("custom_cylinders")
    if raw_cyls is None:
        return {}
    if not isinstance(raw_cyls, dict):
        raise DivePlannerValidationError(
            "ERR_CYLINDER_SPEC",
            f"'custom_cylinders' in {_to_relative_path_str(target_path)} must be a JSON object.",
        )
    valid_custom: Dict[str, Dict[str, Any]] = {}
    for cid, spec in raw_cyls.items():
        if not isinstance(spec, dict):
            continue
        try:
            clean_id = validate_cylinder_id(cid)
            if clean_id in STANDARD_CYLINDERS:
                continue
            valid_custom[clean_id] = build_cylinder_spec(
                name=str(spec.get("name", clean_id)),
                rated_cuft=spec.get("rated_cuft"),
                rated_psi=spec.get("rated_psi"),
                water_liters=spec.get("water_liters"),
                rated_bar=spec.get("rated_bar"),
            )
        except DivePlannerValidationError:
            continue
    return valid_custom


def load_custom_cylinders(profiles_file: Optional[Path] = None) -> Dict[str, Dict[str, Any]]:
    """Loads and validates custom cylinder definitions from the JSON profile store."""
    target_path = profiles_file or DEFAULT_PROFILES_PATH
    try:
        raw = _read_json_file(target_path)
    except FileNotFoundError:
        return {}
    return _parse_custom_cylinders_from_raw(raw, target_path)


def get_cylinder_catalog(profiles_file: Optional[Path] = None) -> Dict[str, Dict[str, Any]]:
    """Returns the merged cylinder catalog (immutable STANDARD_CYLINDERS + validated custom_cylinders)."""
    catalog: Dict[str, Dict[str, Any]] = {k: v.copy() for k, v in STANDARD_CYLINDERS.items()}
    catalog.update(load_custom_cylinders(profiles_file))
    return catalog


def list_cylinders(profiles_file: Optional[Path] = None) -> Dict[str, Any]:
    """Lists all built-in and custom cylinder types available to CLI and dashboard."""
    target_path = profiles_file or DEFAULT_PROFILES_PATH
    rel_str = _to_relative_path_str(target_path)
    custom_map = load_custom_cylinders(target_path)
    entries: List[Dict[str, Any]] = []
    for cid, spec in STANDARD_CYLINDERS.items():
        entries.append({"cylinder_id": cid, "source": "builtin", **spec})
    for cid, spec in custom_map.items():
        entries.append({"cylinder_id": cid, "source": "custom", **spec})
    return {
        "profiles_file": rel_str,
        "builtin_count": len(STANDARD_CYLINDERS),
        "custom_count": len(custom_map),
        "total_count": len(entries),
        "cylinders": entries,
    }


def save_cylinder_to_store(
    cylinder_id: str,
    name: Optional[str] = None,
    rated_cuft: Optional[float] = None,
    rated_psi: Optional[float] = None,
    water_liters: Optional[float] = None,
    rated_bar: Optional[float] = None,
    profiles_file: Optional[Path] = None,
    rebuild_dashboard: bool = True,
) -> Dict[str, Any]:
    """Creates or updates a custom cylinder in the JSON store and refreshes dashboard.html."""
    clean_id = validate_cylinder_id(cylinder_id)
    if clean_id in STANDARD_CYLINDERS:
        raise DivePlannerValidationError(
            "ERR_CYLINDER_BUILTIN",
            f"Cylinder ID '{clean_id}' is a built-in standard cylinder and cannot be overwritten. Choose a custom ID.",
        )

    display_name = name.strip() if isinstance(name, str) and name.strip() else clean_id
    spec = build_cylinder_spec(
        name=display_name,
        rated_cuft=rated_cuft,
        rated_psi=rated_psi,
        water_liters=water_liters,
        rated_bar=rated_bar,
    )

    target_path = profiles_file or DEFAULT_PROFILES_PATH
    try:
        raw = _read_json_file(target_path)
    except FileNotFoundError:
        raw = {
            "dataset_name": "technical_dive_profiles_v2",
            "description": "Technical scuba diving profile and custom cylinder library.",
            "profiles": [],
            "custom_cylinders": {},
        }

    raw_custom = raw.get("custom_cylinders")
    if raw_custom is None:
        raw_custom = {}
    elif not isinstance(raw_custom, dict):
        raise DivePlannerValidationError(
            "ERR_CYLINDER_SPEC",
            f"'custom_cylinders' in {_to_relative_path_str(target_path)} must be a JSON object.",
        )
    updated = clean_id in raw_custom
    raw_custom[clean_id] = spec
    raw["custom_cylinders"] = raw_custom
    dash_rebuilt = _commit_store(target_path, raw, rebuild_dashboard)

    return {
        "action": "updated" if updated else "created",
        "cylinder_id": clean_id,
        "spec": spec,
        "profiles_file": _to_relative_path_str(target_path),
        "custom_count": len(raw_custom),
        "total_cylinders": len(STANDARD_CYLINDERS) + len(raw_custom),
        "dashboard_updated": dash_rebuilt,
    }


def delete_cylinder_from_store(
    cylinder_id: str,
    profiles_file: Optional[Path] = None,
    rebuild_dashboard: bool = True,
) -> Dict[str, Any]:
    """Deletes a custom cylinder by ID from the JSON store and refreshes dashboard.html."""
    clean_id = validate_cylinder_id(cylinder_id)
    if clean_id in STANDARD_CYLINDERS:
        raise DivePlannerValidationError(
            "ERR_CYLINDER_BUILTIN",
            f"Cylinder ID '{clean_id}' is a built-in standard cylinder and cannot be deleted.",
        )

    target_path = profiles_file or DEFAULT_PROFILES_PATH
    raw, rel_str = _read_required_store(target_path)
    raw_custom = raw.get("custom_cylinders")
    if not isinstance(raw_custom, dict) or clean_id not in raw_custom:
        raise DivePlannerValidationError(
            "ERR_CYLINDER_ID",
            f"Custom cylinder ID '{clean_id}' not found in {rel_str}.",
        )

    del raw_custom[clean_id]
    raw["custom_cylinders"] = raw_custom
    dash_rebuilt = _commit_store(target_path, raw, rebuild_dashboard)

    return {
        "action": "deleted",
        "cylinder_id": clean_id,
        "profiles_file": rel_str,
        "custom_count": len(raw_custom),
        "total_cylinders": len(STANDARD_CYLINDERS) + len(raw_custom),
        "dashboard_updated": dash_rebuilt,
    }


# ---------------------------------------------------------------------------
# CLI Formatting and Entry Point
# ---------------------------------------------------------------------------
def _print_plan_table(result: Dict[str, Any]) -> None:
    plan = result["primary_plan"]
    s = plan["summary"]
    d_u = plan["depth_units"]
    v_u = plan["volume_units"]
    print("=" * 96)
    print(
        f"ZHL-16C ({plan['zhl16c_comp1_variant']}) + GF {int(plan['gf_low'])}/{int(plan['gf_high'])} "
        f"DIVE PLAN | MODE: {plan['schedule_mode']} | ELEVATION: {plan['elevation_ft']:.0f} ft "
        f"({plan['surface_pressure_bar']:.3f} bar)"
    )
    print("=" * 96)
    if result.get("auto_selected_best_gas"):
        bg = result["auto_selected_best_gas"]
        print(
            f"AUTO-SELECTED BEST BOTTOM MIX: {bg['best_mix_name']} "
            f"(O2={bg['f_o2']*100:.0f}%, He={bg['f_he']*100:.0f}%, N2={bg['f_n2']*100:.0f}%)"
        )
    print(
        f"Max Depth: {s['max_depth']} {d_u} | Runtime (TTS): {s['total_runtime_mmss']} | "
        f"Total Deco: {s['total_deco_mmss']} | First Stop: {s['first_stop_depth']} {d_u}"
    )
    print(
        f"Max PO2: {s['max_po2_ata']:.2f} ATA | Max END: {s['max_end']} {d_u} | "
        f"Max Density: {s['max_density_g_l']:.2f} g/L | CNS: {s['final_cns_pct']:.1f}% | OTU: {s['final_otu']:.1f}"
    )
    print("-" * 96)
    print(
        f"{'PHASE':<16} {'DEPTH':>8} {'TIME':>7} {'RUNTIME':>8} {'GAS MIX':<20} "
        f"{'PO2':>5} {'END':>6} {'DENS':>6} {'CNS%':>6} {'VOL':>7}"
    )
    print("-" * 96)
    for st in plan["steps"]:
        print(
            f"{st['phase']:<16} {st['depth']:>6.0f}{d_u[0]} {st['duration_mmss']:>7} "
            f"{st['runtime_mmss']:>8} {st['gas_name']:<20} {st['po2_ata']:>5.2f} "
            f"{st['end']:>6.0f} {st['density_g_l']:>6.2f} {st['cns_pct']:>5.1f}% "
            f"{st['gas_volume_used']:>6.1f}{v_u[0]}"
        )
    print("-" * 96)
    if plan["warnings"]:
        print("ALERTS / WARNINGS:")
        for w in plan["warnings"]:
            print(f"  * {w}")
        print("-" * 96)
    print("=" * 96)
    for notice_line in SAFETY_VERIFICATION_TABLE_LINES:
        print(notice_line)
    print("=" * 96)


def build_arg_parser() -> argparse.ArgumentParser:
    cyl_help = (
        "Cylinder preset ID (run 'cylinders --action list' to view built-in and custom types, "
        "or 'cylinders --action save' to add a new cylinder type for CLI, Dive Planner, and Diver Tools)."
    )
    prof_file_help = (
        "Optional custom JSON store path for profiles and custom_cylinders "
        "(default: assets/synthetic_dive_profiles.json)."
    )
    parser = argparse.ArgumentParser(
        prog="zhl16c_planner",
        description="Deterministic Bühlmann ZH-L16C + Gradient Factors Dive Planner and Diver Utility CLI.",
    )
    parser.add_argument("--json", action="store_true", help="Emit structured JSON output.")
    sub = parser.add_subparsers(dest="subcommand", required=True)

    def _add_dive_plan_arguments(subparser: argparse.ArgumentParser, auto_help: str) -> None:
        subparser.add_argument("--mode", choices=["OC", "CCR"], default="OC")
        subparser.add_argument("--depth", type=float, default=150.0)
        subparser.add_argument("--time", type=float, default=25.0)
        subparser.add_argument("--f-o2", type=float, default=0.21)
        subparser.add_argument("--f-he", type=float, default=0.0)
        subparser.add_argument("--cylinder", type=str, default=None, help=f"Bottom gas cylinder preset ID. {cyl_help}")
        subparser.add_argument("--fill-psi", type=float, default=None, help="Starting bottom cylinder fill pressure in psi (defaults to cylinder rated working pressure).")
        subparser.add_argument("--deco-gases", type=str, default=None, help="Comma-separated name:f_o2:f_he:switch_depth (default: EAN50 + O2 100%% at unit-appropriate switch depths)")
        subparser.add_argument("--gf-low", type=float, default=30.0)
        subparser.add_argument("--gf-high", type=float, default=85.0)
        subparser.add_argument("--comp1", choices=["1b", "1"], default="1b")
        subparser.add_argument("--o2-narcotic", type=str, choices=["true", "false"], default="true")
        subparser.add_argument("--depth-units", choices=["feet", "meters"], default="feet")
        subparser.add_argument("--volume-units", choices=["cuft", "liters"], default="cuft")
        subparser.add_argument("--setpoint-units", choices=["ATA", "BAR"], default="ATA")
        subparser.add_argument("--setpoint-bottom", type=float, default=1.20)
        subparser.add_argument("--setpoint-deco", type=float, default=1.30)
        subparser.add_argument("--stop-size", type=float, default=None)
        subparser.add_argument("--last-oc-stop", type=float, default=None)
        subparser.add_argument("--last-ccr-stop", type=float, default=None)
        subparser.add_argument("--min-stop-sec", type=int, default=60)
        subparser.add_argument("--descent-rate", type=float, default=None)
        subparser.add_argument("--ascent-rate", type=float, default=None)
        subparser.add_argument("--deco-ascent-rate", type=float, default=None)
        subparser.add_argument("--surface-ascent-rate", type=float, default=None)
        subparser.add_argument("--bottom-rmv", type=float, default=None)
        subparser.add_argument("--deco-rmv", type=float, default=None)
        subparser.add_argument("--elevation-ft", type=float, default=0.0)
        subparser.add_argument("--auto-best-gas", action="store_true", help=auto_help)
        subparser.add_argument("--no-helium", action="store_true", help="Restrict --auto-best-gas bottom mix selection to Nitrox / Air only (0%% He).")

    # 1. plan
    p_plan = sub.add_parser("plan", help="Calculate OC, CCR, or CCR+Bailout decompression dive plan.")
    p_plan.add_argument("--input-file", type=str, help="Path to JSON dive configuration file.")
    p_plan.add_argument("--profile-id", type=str, help="Profile ID if loading from synthetic_dive_profiles.json.")
    _add_dive_plan_arguments(p_plan, "Variant 1: Automatically compute best bottom and deco gases.")
    p_plan.add_argument("--save-profile-id", type=str, help="Save or update this planned dive configuration under the given profile ID.")
    p_plan.add_argument("--save-profile-title", type=str, help="Optional display title when saving the profile for the UI dropdown selector.")
    p_plan.add_argument("--profiles-file", type=str, help=prof_file_help)

    # 2. max-depth
    p_md = sub.add_parser("max-depth", help="Variant 2: Given tank size and gas mix, calculate maximum safe depth and time envelope.")
    p_md.add_argument("--cylinder", type=str, default="AL80", help=cyl_help)
    p_md.add_argument("--fill-psi", type=float, default=3000.0)
    p_md.add_argument("--f-o2", type=float, default=0.32)
    p_md.add_argument("--f-he", type=float, default=0.0)
    p_md.add_argument("--max-po2", type=float, default=1.40)
    p_md.add_argument("--max-end", type=float, default=None, help="Max END limit (default: 100 ft / 30 m).")
    p_md.add_argument("--reserve-rule", choices=["thirds", "half", "all"], default="thirds")
    p_md.add_argument("--depth-units", choices=["feet", "meters"], default="feet")
    p_md.add_argument("--volume-units", choices=["cuft", "liters"], default="cuft")
    p_md.add_argument("--profiles-file", type=str, help=prof_file_help)

    # 3. max-time
    p_mt = sub.add_parser("max-time", help="Variant 3A: Solve for NDL, tank-limited bottom time, and CNS limit at depth.")
    p_mt.add_argument("--depth", type=float, required=True)
    p_mt.add_argument("--f-o2", type=float, default=0.32)
    p_mt.add_argument("--f-he", type=float, default=0.0)
    p_mt.add_argument("--cylinder", type=str, default="AL80", help=cyl_help)
    p_mt.add_argument("--fill-psi", type=float, default=3000.0)
    p_mt.add_argument("--depth-units", choices=["feet", "meters"], default="feet")
    p_mt.add_argument("--volume-units", choices=["cuft", "liters"], default="cuft")
    p_mt.add_argument("--profiles-file", type=str, help=prof_file_help)

    # 4. rock-bottom
    p_rb = sub.add_parser("rock-bottom", help="Variant 3B: Calculate minimum reserve gas ('rock bottom') and turn pressure.")
    p_rb.add_argument("--depth", type=float, required=True)
    p_rb.add_argument("--time", type=float, default=25.0)
    p_rb.add_argument("--cylinder", type=str, default="2xLP85", help=cyl_help)
    p_rb.add_argument("--fill-psi", type=float, default=2640.0)
    p_rb.add_argument("--switch-depth", type=float, default=None, help="First deco switch depth (default: 70 ft / 21 m).")
    p_rb.add_argument("--stressed-rmv", type=float, default=None, help="Stressed RMV per diver (default: 1.00 cuft/min / 28.0 L/min).")
    p_rb.add_argument("--divers", type=int, default=2, help="Number of divers sharing gas during emergency ascent (default: 2).")
    p_rb.add_argument("--problem-time", type=float, default=1.0, help="Minutes at max depth to resolve failure before ascending (default: 1.0).")
    p_rb.add_argument("--ascent-rate", type=float, default=None, help="Emergency ascent rate (default: 30 fpm / 9 m/min).")
    p_rb.add_argument("--depth-units", choices=["feet", "meters"], default="feet")
    p_rb.add_argument("--volume-units", choices=["cuft", "liters"], default="cuft")
    p_rb.add_argument("--elevation-ft", type=float, default=0.0)
    p_rb.add_argument("--profiles-file", type=str, help=prof_file_help)

    # 5. what-if
    p_wi = sub.add_parser("what-if", help="Variant 3C: Compare GF pairs and lost-deco-gas scenarios.")
    p_wi.add_argument("--depth", type=float, default=180.0)
    p_wi.add_argument("--time", type=float, default=25.0)
    p_wi.add_argument("--f-o2", type=float, default=0.18)
    p_wi.add_argument("--f-he", type=float, default=0.45)

    # 6. repetitive
    p_rep = sub.add_parser("repetitive", help="Variant 3D: Chain Dive 1 -> Surface Interval -> Dive 2, or compute standalone CNS %% surface interval decay.")
    p_rep.add_argument("--d1-depth", type=float, default=130.0)
    p_rep.add_argument("--d1-time", type=float, default=25.0)
    p_rep.add_argument("--surface-interval", type=float, default=90.0)
    p_rep.add_argument("--d2-depth", type=float, default=100.0)
    p_rep.add_argument("--d2-time", type=float, default=25.0)
    p_rep.add_argument("--f-o2", type=float, default=0.32)
    p_rep.add_argument("--start-cns", type=float, default=None, help="Optional starting CNS %% for standalone NOAA 90-minute half-time surface interval decay.")

    # 6b. bailout-sizing
    p_bs = sub.add_parser("bailout-sizing", help="Variant 3E: Calculate CCR loop failure bailout schedule and stage cylinder sizing.")
    p_bs.add_argument("--depth", type=float, required=True)
    p_bs.add_argument("--time", type=float, required=True)
    p_bs.add_argument("--f-o2", type=float, default=0.13)
    p_bs.add_argument("--f-he", type=float, default=0.54)
    p_bs.add_argument("--setpoint-bottom", type=float, default=1.20)
    p_bs.add_argument("--setpoint-deco", type=float, default=1.30)
    p_bs.add_argument("--bailout-rmv", type=float, default=None, help="Bailout bottom RMV (default: 0.90 cuft/min / 25.0 L/min).")
    p_bs.add_argument("--depth-units", choices=["feet", "meters"], default="feet")
    p_bs.add_argument("--volume-units", choices=["cuft", "liters"], default="cuft")

    # 7. best-mix
    p_bm = sub.add_parser("best-mix", help="Tool 2: Calculate Best Nitrox, Best Trimix, and Agency Match for depth.")
    p_bm.add_argument("--depth", type=float, required=True)
    p_bm.add_argument("--max-po2", type=float, default=1.40)
    p_bm.add_argument("--max-end", type=float, default=None, help="Max END limit (default: 100 ft / 30 m).")
    p_bm.add_argument("--max-density", type=float, default=5.20)
    p_bm.add_argument("--o2-narcotic", choices=["true", "false"], default="true")
    p_bm.add_argument("--elevation-ft", type=float, default=0.0)
    p_bm.add_argument("--depth-units", choices=["feet", "meters"], default="feet")
    p_bm.add_argument("--no-helium", action="store_true", help="Restrict recommendation to Nitrox / Air only (0%% He).")

    # 8. gas-tools
    p_gt = sub.add_parser("gas-tools", help="Tool 1 & Tool 4: Calculate EAD, END, MOD, MinOD, MND, Gas Density, and MDD.")
    p_gt.add_argument("--depth", type=float, required=True)
    p_gt.add_argument("--f-o2", type=float, required=True)
    p_gt.add_argument("--f-he", type=float, default=0.0)
    p_gt.add_argument("--o2-narcotic", choices=["true", "false"], default="true")
    p_gt.add_argument("--max-po2", type=float, default=1.40)
    p_gt.add_argument("--max-end", type=float, default=None, help="Max END limit (default: 100 ft / 30 m).")
    p_gt.add_argument("--elevation-ft", type=float, default=0.0)
    p_gt.add_argument("--depth-units", choices=["feet", "meters"], default="feet")

    # 9. blend
    p_bl = sub.add_parser("blend", help="Tool 3: Calculate Nitrox/Trimix partial-pressure blending, top-up, and fill capacity.")
    p_bl.add_argument("--mode", choices=["partial_pressure", "topup_result"], default="partial_pressure")
    p_bl.add_argument("--start-pressure", type=float, default=0.0)
    p_bl.add_argument("--start-f-o2", type=float, default=0.21)
    p_bl.add_argument("--start-f-he", type=float, default=0.0)
    p_bl.add_argument("--target-pressure", type=float, default=3000.0)
    p_bl.add_argument("--target-f-o2", type=float, default=0.18)
    p_bl.add_argument("--target-f-he", type=float, default=0.45)
    p_bl.add_argument("--topup-f-o2", type=float, default=0.21)
    p_bl.add_argument("--topup-f-he", type=float, default=0.0)
    p_bl.add_argument("--pressure-units", choices=["psi", "bar"], default="psi")
    p_bl.add_argument("--cylinder", type=str, default="2xLP85", help=cyl_help)
    p_bl.add_argument("--profiles-file", type=str, help=prof_file_help)

    # 10. profiles (Manage UI Dropdown Profiles via CLI)
    p_prof = sub.add_parser("profiles", help="List, save, or delete saved dive profiles for the UI dropdown selector.")
    p_prof.add_argument("--action", choices=["list", "save", "delete"], default="list")
    p_prof.add_argument("--profile-id", type=str, help="Unique profile identifier (required for save and delete).")
    p_prof.add_argument("--title", type=str, help="Display title in the UI dropdown selector.")
    p_prof.add_argument("--profiles-file", type=str, help=prof_file_help)
    _add_dive_plan_arguments(p_prof, "Automatically select optimal bottom and deco gases before saving.")

    # 11. cylinders (Manage Custom Cylinder Types for CLI, Dive Planner, and Diver Tools)
    p_cyl = sub.add_parser(
        "cylinders",
        help="List, save, or delete custom cylinder types for CLI commands, Dive Planner, and Diver Tools dropdowns.",
        description=(
            "Manage the cylinder catalog used across CLI subcommands and dashboard.html "
            "(Dive Planner Gas Mixes and Diver Tools). Saving or deleting a custom cylinder in the default "
            "store (assets/synthetic_dive_profiles.json) automatically rebuilds dashboard.html. "
            "Provide either Imperial specs (--rated-cuft and --rated-psi) or Metric specs "
            "(--water-liters and --rated-bar); the counterpart units are derived automatically for 1:1 "
            "deliverable gas volume, or provide all four flags explicitly."
        ),
    )
    p_cyl.add_argument("--action", choices=["list", "save", "delete"], default="list", help="Action: list all built-in and custom cylinders, save a custom cylinder, or delete a custom cylinder.")
    p_cyl.add_argument("--cylinder-id", type=str, help="Unique cylinder preset ID (1-32 chars, e.g., HP130, AL30, D15_232; required for save/delete).")
    p_cyl.add_argument("--name", type=str, help="Human-readable cylinder name (e.g., 'High Pressure Steel 130').")
    p_cyl.add_argument("--rated-cuft", type=float, default=None, help="Imperial rated capacity in cuft (pair with --rated-psi; Metric water_liters auto-derived if omitted).")
    p_cyl.add_argument("--rated-psi", type=float, default=None, help="Imperial rated working pressure in psi (100-6000; Metric rated_bar auto-derived if omitted).")
    p_cyl.add_argument("--water-liters", type=float, default=None, help="Metric internal water volume in liters (pair with --rated-bar; Imperial rated_cuft auto-derived if omitted).")
    p_cyl.add_argument("--rated-bar", type=float, default=None, help="Metric rated working pressure in bar (10-420; Imperial rated_psi auto-derived if omitted).")
    p_cyl.add_argument("--profiles-file", type=str, help=prof_file_help)

    return parser


def _configure_stdio_utf8() -> None:
    """Configures stdout/stderr for UTF-8 with replacement fallback to avoid Windows cp1252 crashes."""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass


def _resolve_optional_path_arg(
    raw_val: Optional[str], flag_name: str, default_path: Optional[Path] = None
) -> Optional[Path]:
    """Resolves an optional CLI path flag, rejecting explicit empty or whitespace-only values."""
    cleaned = _require_nonempty_optional_str(raw_val, flag_name)
    return Path(cleaned) if cleaned is not None else default_path


def _require_nonempty_optional_str(
    raw_val: Optional[str], flag_name: str, code: str = "ERR_CLI_ARG"
) -> Optional[str]:
    """Returns stripped CLI string when provided, rejecting explicit empty or whitespace-only values."""
    if raw_val is None:
        return None
    cleaned = raw_val.strip()
    if not cleaned:
        raise DivePlannerValidationError(code, f"{flag_name} cannot be empty or whitespace.")
    return cleaned


def _parse_deco_gases_arg(raw_spec: str) -> List[GasMix]:
    """Parses comma-separated 'name:f_o2:f_he:switch_depth' entries from --deco-gases."""
    if not raw_spec:
        return []
    parsed: List[GasMix] = []
    for item in raw_spec.split(","):
        token = item.strip()
        if not token:
            raise DivePlannerValidationError("ERR_GAS_FRACTIONS", "Empty gas entry in --deco-gases.")
        parts = token.split(":")
        if len(parts) != 4:
            raise DivePlannerValidationError(
                "ERR_GAS_FRACTIONS",
                f"Invalid --deco-gases entry '{token}'; expected 'name:f_o2:f_he:switch_depth'.",
            )
        g_name = parts[0].strip()
        if not g_name:
            raise DivePlannerValidationError(
                "ERR_GAS_FRACTIONS",
                f"Empty gas name in --deco-gases entry '{token}'.",
            )
        try:
            g_fo2 = float(parts[1])
            g_fhe = float(parts[2])
            g_sw = float(parts[3])
        except ValueError as exc:
            raise DivePlannerValidationError(
                "ERR_GAS_FRACTIONS",
                f"Non-numeric value in --deco-gases entry '{token}'.",
            ) from exc
        parsed.append(
            GasMix(
                name=g_name,
                f_o2=g_fo2,
                f_he=g_fhe,
                role="deco",
                max_po2=1.60,
                switch_depth=g_sw,
                cylinder_preset="AL80" if g_fo2 < 0.99 else "AL40",
            )
        )
    return parsed


def _build_dive_config_from_cli_args(
    args: argparse.Namespace,
    profiles_file: Optional[Path] = None,
    catalog: Optional[Dict[str, Dict[str, Any]]] = None,
    cyl_arg: Optional[str] = None,
) -> DiveConfig:
    """Constructs a DiveConfig from CLI flags shared by 'plan' and 'profiles --action save'."""
    if catalog is None:
        catalog = get_cylinder_catalog(profiles_file)
    bottom_cyl = cyl_arg if cyl_arg is not None else "2xLP85"
    if bottom_cyl not in catalog:
        raise DivePlannerValidationError(
            "ERR_CYLINDER_ID",
            f"Unknown cylinder preset '{bottom_cyl}'. Run 'cylinders --action list' to view available types or 'cylinders --action save' to add a custom cylinder.",
        )
    validate_gas_fractions(args.f_o2, args.f_he, "Bottom Gas")
    bottom_fill_psi = float(args.fill_psi) if args.fill_psi is not None else float(catalog[bottom_cyl]["rated_psi"])

    gas_list: List[GasMix] = [
        GasMix(
            name=format_gas_name(args.f_o2, args.f_he),
            f_o2=args.f_o2,
            f_he=args.f_he,
            role="bottom",
            max_po2=1.40,
            cylinder_preset=bottom_cyl,
            start_pressure_psi=bottom_fill_psi,
        )
    ]
    if args.deco_gases is None:
        gas_list.extend(_standard_deco_gases(args.depth_units))
    else:
        gas_list.extend(_parse_deco_gases_arg(args.deco_gases))

    return DiveConfig(
        dive_mode=args.mode,
        zhl16c_comp1_variant=args.comp1,
        gf_low=args.gf_low,
        gf_high=args.gf_high,
        o2_narcotic=(args.o2_narcotic == "true"),
        depth_units=args.depth_units,
        volume_units=args.volume_units,
        setpoint_units=args.setpoint_units,
        ccr_setpoint_bottom=args.setpoint_bottom,
        ccr_setpoint_deco=args.setpoint_deco,
        stop_size=args.stop_size,
        last_oc_stop=args.last_oc_stop,
        last_ccr_stop=args.last_ccr_stop,
        min_stop_time_sec=args.min_stop_sec,
        descent_rate=args.descent_rate,
        ascent_rate=args.ascent_rate,
        deco_ascent_rate=args.deco_ascent_rate,
        surface_ascent_rate=args.surface_ascent_rate,
        bottom_rmv=args.bottom_rmv,
        deco_rmv=args.deco_rmv,
        elevation_ft=args.elevation_ft,
        segments=[{"depth": args.depth, "time_min": args.time}],
        oc_gases=gas_list,
        ccr_diluent=GasMix(name=format_gas_name(args.f_o2, args.f_he), f_o2=args.f_o2, f_he=args.f_he, role="diluent"),
        bailout_gases=gas_list,
    )


def _prepare_cli_dive_config(
    args: argparse.Namespace, prof_store_path: Path
) -> Tuple[DiveConfig, Dict[str, Dict[str, Any]], Optional[Dict[str, Any]]]:
    """Builds and validates a CLI dive config, applying --auto-best-gas and explicit --cylinder once."""
    cyl_arg = _require_nonempty_optional_str(args.cylinder, "--cylinder", "ERR_CYLINDER_ID")
    catalog = get_cylinder_catalog(prof_store_path)
    cfg = _build_dive_config_from_cli_args(args, catalog=catalog, cyl_arg=cyl_arg)
    cfg.validate()
    auto_info: Optional[Dict[str, Any]] = None
    if args.auto_best_gas:
        if args.fill_psi is not None:
            chosen_fill: Optional[float] = float(args.fill_psi)
        elif cyl_arg is not None:
            chosen_fill = float(catalog[cyl_arg]["rated_psi"])
        else:
            chosen_fill = None
        auto_info = _apply_auto_best_gas(
            cfg, allow_helium=(not args.no_helium), bottom_cylinder=cyl_arg, bottom_fill_psi=chosen_fill
        )
        cfg.validate()
    return cfg, catalog, auto_info


def main(argv: Optional[Sequence[str]] = None) -> int:
    _configure_stdio_utf8()
    parser = build_arg_parser()
    args = parser.parse_args(argv)

    try:
        if args.subcommand == "plan":
            prof_store_path = _resolve_optional_path_arg(args.profiles_file, "--profiles-file", DEFAULT_PROFILES_PATH)
            assert prof_store_path is not None
            in_file_path = _resolve_optional_path_arg(args.input_file, "--input-file", None)
            profile_id_arg = _require_nonempty_optional_str(args.profile_id, "--profile-id", "ERR_PROFILE_ID")
            save_profile_id_arg = _require_nonempty_optional_str(
                args.save_profile_id, "--save-profile-id", "ERR_PROFILE_ID"
            )
            if in_file_path is not None or profile_id_arg is not None:
                _require_nonempty_optional_str(args.cylinder, "--cylinder", "ERR_CYLINDER_ID")
                in_path = in_file_path if in_file_path is not None else prof_store_path
                try:
                    raw = _read_json_file(in_path)
                except FileNotFoundError as exc:
                    raise DivePlannerValidationError(
                        "ERR_FILE_NOT_FOUND",
                        f"Input file not found: {_to_relative_path_str(in_path)}",
                    ) from exc
                if profile_id_arg is not None:
                    profiles = _extract_profiles_list(raw, in_path)
                    matched = [p for p in profiles if p.get("profile_id") == profile_id_arg]
                    if not matched:
                        raise DivePlannerValidationError("ERR_PROFILE_ID", f"Profile ID '{profile_id_arg}' not found.")
                    matched_cfg = matched[0].get("config")
                    if not isinstance(matched_cfg, dict):
                        raise DivePlannerValidationError(
                            "ERR_MALFORMED_JSON",
                            f"Profile '{profile_id_arg}' in {_to_relative_path_str(in_path)} has invalid 'config'.",
                        )
                    cfg = config_from_dict(matched_cfg)
                elif "config" in raw:
                    cfg = config_from_dict(raw["config"])
                else:
                    cfg = config_from_dict(raw)
                res = plan_dive(
                    cfg,
                    auto_best_gas=args.auto_best_gas,
                    allow_helium=(not args.no_helium),
                    profiles_file=prof_store_path,
                )
            else:
                cfg, catalog, auto_info = _prepare_cli_dive_config(args, prof_store_path)
                res = _plan_dive_with_catalog(cfg, catalog=catalog, auto_selected_info=auto_info)

            if save_profile_id_arg is not None:
                saved_meta = save_profile_to_store(
                    profile_id=save_profile_id_arg,
                    cfg_dict=res["config"],
                    title=args.save_profile_title,
                    profiles_file=prof_store_path,
                )
                res["saved_profile"] = saved_meta

            res.pop("_final_n2_raw", None)
            res.pop("_final_he_raw", None)
            if args.json:
                print(json.dumps(res, indent=2))
            else:
                _print_plan_table(res)
                if save_profile_id_arg is not None:
                    sp = res["saved_profile"]
                    print(f"SAVED PROFILE [{sp['profile_id']}]: '{sp['title']}' -> {sp['profiles_file']}")
            return 0

        if args.subcommand == "profiles":
            prof_store_path = _resolve_optional_path_arg(args.profiles_file, "--profiles-file", DEFAULT_PROFILES_PATH)
            assert prof_store_path is not None
            if args.action == "list":
                out = list_saved_profiles(prof_store_path)
                print(json.dumps(out, indent=2))
                return 0
            if args.action == "save":
                profile_id_arg = _require_nonempty_optional_str(args.profile_id, "--profile-id", "ERR_PROFILE_ID")
                if profile_id_arg is None:
                    raise DivePlannerValidationError("ERR_PROFILE_ID", "--profile-id is required for 'profiles --action save'.")
                cfg, _, _ = _prepare_cli_dive_config(args, prof_store_path)
                out = save_profile_to_store(
                    profile_id=profile_id_arg,
                    cfg_dict=asdict(cfg),
                    title=args.title,
                    profiles_file=prof_store_path,
                )
                print(json.dumps(out, indent=2))
                return 0
            if args.action == "delete":
                profile_id_arg = _require_nonempty_optional_str(args.profile_id, "--profile-id", "ERR_PROFILE_ID")
                if profile_id_arg is None:
                    raise DivePlannerValidationError("ERR_PROFILE_ID", "--profile-id is required for 'profiles --action delete'.")
                out = delete_profile_from_store(
                    profile_id=profile_id_arg,
                    profiles_file=prof_store_path,
                )
                print(json.dumps(out, indent=2))
                return 0

        if args.subcommand == "cylinders":
            prof_store_path = _resolve_optional_path_arg(args.profiles_file, "--profiles-file", DEFAULT_PROFILES_PATH)
            assert prof_store_path is not None
            if args.action == "list":
                out = list_cylinders(prof_store_path)
                print(json.dumps(out, indent=2))
                return 0
            if args.action == "save":
                cyl_id_arg = _require_nonempty_optional_str(args.cylinder_id, "--cylinder-id", "ERR_CYLINDER_ID")
                if cyl_id_arg is None:
                    raise DivePlannerValidationError("ERR_CYLINDER_ID", "--cylinder-id is required for 'cylinders --action save'.")
                out = save_cylinder_to_store(
                    cylinder_id=cyl_id_arg,
                    name=args.name,
                    rated_cuft=args.rated_cuft,
                    rated_psi=args.rated_psi,
                    water_liters=args.water_liters,
                    rated_bar=args.rated_bar,
                    profiles_file=prof_store_path,
                )
                print(json.dumps(out, indent=2))
                return 0
            if args.action == "delete":
                cyl_id_arg = _require_nonempty_optional_str(args.cylinder_id, "--cylinder-id", "ERR_CYLINDER_ID")
                if cyl_id_arg is None:
                    raise DivePlannerValidationError("ERR_CYLINDER_ID", "--cylinder-id is required for 'cylinders --action delete'.")
                out = delete_cylinder_from_store(
                    cylinder_id=cyl_id_arg,
                    profiles_file=prof_store_path,
                )
                print(json.dumps(out, indent=2))
                return 0

        if args.subcommand == "max-depth":
            prof_store_path = _resolve_optional_path_arg(args.profiles_file, "--profiles-file", DEFAULT_PROFILES_PATH)
            cyl_arg = _require_nonempty_optional_str(args.cylinder, "--cylinder", "ERR_CYLINDER_ID")
            assert cyl_arg is not None
            out = solve_max_depth_envelope(
                cylinder_preset=cyl_arg,
                fill_pressure_psi=args.fill_psi,
                f_o2=args.f_o2,
                f_he=args.f_he,
                max_po2_ata=args.max_po2,
                max_end=args.max_end,
                reserve_rule=args.reserve_rule,
                depth_units=args.depth_units,
                volume_units=args.volume_units,
                profiles_file=prof_store_path,
            )
            print(json.dumps(out, indent=2))
            return 0

        if args.subcommand == "max-time":
            prof_store_path = _resolve_optional_path_arg(args.profiles_file, "--profiles-file", DEFAULT_PROFILES_PATH)
            cyl_arg = _require_nonempty_optional_str(args.cylinder, "--cylinder", "ERR_CYLINDER_ID")
            assert cyl_arg is not None
            out = solve_max_time_at_depth(
                depth=args.depth,
                f_o2=args.f_o2,
                f_he=args.f_he,
                cylinder_preset=cyl_arg,
                fill_pressure_psi=args.fill_psi,
                depth_units=args.depth_units,
                volume_units=args.volume_units,
                profiles_file=prof_store_path,
            )
            print(json.dumps(out, indent=2))
            return 0

        if args.subcommand == "rock-bottom":
            prof_store_path = _resolve_optional_path_arg(args.profiles_file, "--profiles-file", DEFAULT_PROFILES_PATH)
            cyl_arg = _require_nonempty_optional_str(args.cylinder, "--cylinder", "ERR_CYLINDER_ID")
            assert cyl_arg is not None
            out = solve_rock_bottom(
                depth=args.depth,
                bottom_time_min=args.time,
                cylinder_preset=cyl_arg,
                fill_pressure_psi=args.fill_psi,
                first_switch_depth=args.switch_depth,
                stressed_rmv_per_diver=args.stressed_rmv,
                num_divers_sharing=args.divers,
                problem_solving_time_min=args.problem_time,
                ascent_rate=args.ascent_rate,
                elevation_ft=args.elevation_ft,
                depth_units=args.depth_units,
                volume_units=args.volume_units,
                profiles_file=prof_store_path,
            )
            print(json.dumps(out, indent=2))
            return 0

        if args.subcommand == "what-if":
            validate_gas_fractions(args.f_o2, args.f_he, "Bottom Gas")
            cfg = DiveConfig(
                segments=[{"depth": args.depth, "time_min": args.time}],
                oc_gases=[
                    GasMix(name=format_gas_name(args.f_o2, args.f_he), f_o2=args.f_o2, f_he=args.f_he, role="bottom"),
                    *_standard_deco_gases("feet"),
                ],
            )
            out = solve_what_if_comparison(cfg)
            print(json.dumps(out, indent=2))
            return 0

        if args.subcommand == "repetitive":
            if args.start_cns is not None:
                start_cns = _require_finite("start_cns", args.start_cns, "ERR_NUMERIC")
                si_min = _require_finite("surface_interval", args.surface_interval, "ERR_SI")
                if start_cns < 0.0:
                    raise DivePlannerValidationError("ERR_NUMERIC", f"start_cns must be >= 0, got {start_cns}.")
                if si_min < 0.0:
                    raise DivePlannerValidationError("ERR_SI", f"Surface interval must be >= 0, got {si_min}.")
                after_cns = decay_cns_surface_interval(start_cns, si_min)
                out = {
                    "mode": "cns_surface_interval_decay",
                    "surface_interval_min": round(si_min, 1),
                    "half_times_elapsed": round(si_min / 90.0, 2),
                    "cns_before_si_pct": round(start_cns, 1),
                    "cns_after_si_pct": round(after_cns, 1),
                    "cns_recovered_pct": round(max(0.0, start_cns - after_cns), 1),
                    "remaining_margin_to_80_pct": round(max(0.0, 80.0 - after_cns), 1),
                    "remaining_margin_to_100_pct": round(max(0.0, 100.0 - after_cns), 1),
                    "safety_notice": SAFETY_VERIFICATION_NOTICE,
                }
                print(json.dumps(out, indent=2))
                return 0
            validate_gas_fractions(args.f_o2, 0.0, "Bottom Gas")
            d1 = DiveConfig(
                segments=[{"depth": args.d1_depth, "time_min": args.d1_time}],
                oc_gases=[GasMix(name=format_gas_name(args.f_o2, 0.0), f_o2=args.f_o2, f_he=0.0, role="bottom")],
            )
            d2 = DiveConfig(
                segments=[{"depth": args.d2_depth, "time_min": args.d2_time}],
                oc_gases=[GasMix(name=format_gas_name(args.f_o2, 0.0), f_o2=args.f_o2, f_he=0.0, role="bottom")],
            )
            out = solve_repetitive_dive(d1, args.surface_interval, d2)
            print(json.dumps(out, indent=2))
            return 0

        if args.subcommand == "bailout-sizing":
            out = solve_ccr_bailout_sizing(
                depth=args.depth,
                bottom_time_min=args.time,
                diluent_f_o2=args.f_o2,
                diluent_f_he=args.f_he,
                setpoint_bottom_ata=args.setpoint_bottom,
                setpoint_deco_ata=args.setpoint_deco,
                bailout_bottom_rmv=args.bailout_rmv,
                depth_units=args.depth_units,
                volume_units=args.volume_units,
            )
            print(json.dumps(out, indent=2))
            return 0

        if args.subcommand == "best-mix":
            out = calculate_best_mix_for_depth(
                depth=args.depth,
                max_po2_ata=args.max_po2,
                max_end=args.max_end,
                max_density_g_l=args.max_density,
                o2_narcotic=(args.o2_narcotic == "true"),
                elevation_ft=args.elevation_ft,
                depth_units=args.depth_units,
                allow_helium=(not args.no_helium),
            )
            print(json.dumps(out, indent=2))
            return 0

        if args.subcommand == "gas-tools":
            out = calculate_ead_end_mod_density(
                depth=args.depth,
                f_o2=args.f_o2,
                f_he=args.f_he,
                o2_narcotic=(args.o2_narcotic == "true"),
                max_po2_ata=args.max_po2,
                max_end=args.max_end,
                elevation_ft=args.elevation_ft,
                depth_units=args.depth_units,
            )
            print(json.dumps(out, indent=2))
            return 0

        if args.subcommand == "blend":
            prof_store_path = _resolve_optional_path_arg(args.profiles_file, "--profiles-file", DEFAULT_PROFILES_PATH)
            cyl_arg = _require_nonempty_optional_str(args.cylinder, "--cylinder", "ERR_CYLINDER_ID")
            assert cyl_arg is not None
            out = calculate_gas_blender(
                mode=args.mode,
                start_pressure=args.start_pressure,
                start_f_o2=args.start_f_o2,
                start_f_he=args.start_f_he,
                target_pressure=args.target_pressure,
                target_f_o2=args.target_f_o2,
                target_f_he=args.target_f_he,
                topup_f_o2=args.topup_f_o2,
                topup_f_he=args.topup_f_he,
                pressure_units=args.pressure_units,
                cylinder_preset=cyl_arg,
                profiles_file=prof_store_path,
            )
            print(json.dumps(out, indent=2))
            return 0

    except DivePlannerValidationError as exc:
        if exc.code == "ERR_MALFORMED_JSON":
            print(f"{exc}", file=sys.stderr)
            return 3
        print(f"VALIDATION ERROR: {exc}", file=sys.stderr)
        return 2
    except Exception as exc:
        print(f"UNEXPECTED ERROR: {exc}", file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    sys.exit(main())

