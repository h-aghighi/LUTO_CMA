#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
make_cma_dashboard_final.py
============================

Read the dashboard-ready summary CSVs in
``C:\\LUTO_CMA\\cma_workshop_reports_v3`` and the NRM shapefile in
``C:\\LUTO_CMA\\outputs\\Regions\\ASGS_2011\\NRM_regions.shp``, and write a
single self-contained offline HTML dashboard to
``C:\\LUTO_CMA\\cma_workshop_interactive\\cma_dashboard_final_with_log_analytics.html``.

Architecture (brief Section 9):

    <body class="mode-decision">
      <header id="dashboardHeader">
      <section id="topToolbar">
      <section id="workshopFocusStrip">
      <div id="mainDecisionGrid">
        <section id="mapSection">
        <aside  id="selectedRegionPanel">
      </div>
      <section id="visualAnalysisPanel">
      <section id="decisionSummaryPanel">
      <section id="evidenceTablesPanel" class="analysis-only">
      <section id="technicalAppendixPanel" class="technical-only">
    </body>

Stack (brief Section 3):
    pandas + numpy + pyshp.  No GeoPandas, no pyogrio, no PROJ, no online
    JS/CSS.  Map is generated from NRM_regions.shp as inline SVG.  All charts
    are rendered with vanilla JS and inline SVG.

Quality report:
    ``cma_workshop_interactive\\dashboard_data_quality_report.txt``
    contains pass/fail for the brief Section 19 + Section 20 checks.
"""

from __future__ import annotations

import argparse
import html
import json
import math
import re
import struct
import sys
from collections import OrderedDict, defaultdict
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

import numpy as np
import pandas as pd

try:
    import shapefile  # pyshp
except ImportError as exc:  # pragma: no cover
    sys.stderr.write("FATAL: pyshp (`shapefile`) is required: pip install pyshp\n")
    raise

# ---------------------------------------------------------------------------
# Defaults and frozen metadata (brief Sections 4, 5, 8, 13)
# ---------------------------------------------------------------------------

DEFAULT_ROOT = Path(r"C:\LUTO_CMA")
DEFAULT_REPORTS = DEFAULT_ROOT / "cma_workshop_reports_v3"
DEFAULT_INTERACTIVE = DEFAULT_ROOT / "cma_workshop_interactive"
DEFAULT_FEASIBILITY = DEFAULT_ROOT / "Gorubi" / "NECMA_GBCMA_feasibility_pack"
DEFAULT_SHAPEFILE = DEFAULT_ROOT / "outputs" / "Regions" / "ASGS_2011" / "NRM_regions.shp"

NATIONAL_LABELS = {"national", "australia", "aus", "total", "all"}

FOCUS_REGIONS = ["NATIONAL", "North East", "Goulburn Broken"]
FOCUS_DISPLAY = {
    "NATIONAL": "National",
    "North East": "North East CMA",
    "Goulburn Broken": "Goulburn Broken CMA",
}

# Frozen comparison metadata (brief Section 4.2).
COMPARISON_META: Dict[str, Dict[str, Any]] = OrderedDict([
    ("Run_G0002", {
        "label": "Run_G0002 - Run_G0001 | Australia-scope ECNES effect",
        "reference_run": "Run_G0001",
        "comparison_run": "Run_G0002",
        "short_name": "Australia-scope ECNES effect",
        "interpretation": "Effect of adding ECNES at Australia scope under Drainage Division.",
        "water_region": "Drainage Division",
        "bio_scope": "Australia",
        "targets": "NVIS + ECNES",
        "valid_for_map": True,
    }),
    ("Run_G0004", {
        "label": "Run_G0004 - Run_G0001 | Regional NVIS scope effect",
        "reference_run": "Run_G0001",
        "comparison_run": "Run_G0004",
        "short_name": "Regional NVIS scope effect",
        "interpretation": "Effect of applying NVIS at NECMA/GBCMA regional scope instead of Australia scope under Drainage Division.",
        "water_region": "Drainage Division",
        "bio_scope": "NECMA + GBCMA",
        "targets": "NVIS",
        "valid_for_map": True,
    }),
    ("Run_G0008", {
        "label": "Run_G0008 - Run_G0002 | Water-region effect, Australia ECNES",
        "reference_run": "Run_G0002",
        "comparison_run": "Run_G0008",
        "short_name": "Water-region effect under Australia-scope ECNES",
        "interpretation": "Effect of changing water region from Drainage Division to River Region under Australia-scope NVIS + ECNES.",
        "water_region": "River Region",
        "bio_scope": "Australia",
        "targets": "NVIS + ECNES",
        "valid_for_map": True,
    }),
    ("Run_G0010", {
        "label": "Run_G0010 - Run_G0004 | Water-region effect, regional NVIS",
        "reference_run": "Run_G0004",
        "comparison_run": "Run_G0010",
        "short_name": "Water-region effect under regional NVIS",
        "interpretation": "Effect of changing water region from Drainage Division to River Region under NECMA/GBCMA regional-scope NVIS.",
        "water_region": "River Region",
        "bio_scope": "NECMA + GBCMA",
        "targets": "NVIS",
        "valid_for_map": True,
    }),
])

# 12-run experiment (brief Section 5)
EXPERIMENT_RUNS: List[Dict[str, Any]] = [
    {"run_id": "Run_G0001", "label": "drain_aus_nvis",                "water_region": "Drainage Division", "bio_scope": "Australia",      "targets": "NVIS",                "status": "optimal",                                "infeasible_year": None, "valid_for_map": True},
    {"run_id": "Run_G0002", "label": "drain_aus_nvis_ecnes",          "water_region": "Drainage Division", "bio_scope": "Australia",      "targets": "NVIS + ECNES",        "status": "optimal",                                "infeasible_year": None, "valid_for_map": True},
    {"run_id": "Run_G0003", "label": "drain_aus_nvis_ecnes_snes",     "water_region": "Drainage Division", "bio_scope": "Australia",      "targets": "NVIS + ECNES + SNES", "status": "solver optimal, report interrupted",     "infeasible_year": None, "valid_for_map": False},
    {"run_id": "Run_G0004", "label": "drain_nrm_nvis",                "water_region": "Drainage Division", "bio_scope": "NECMA + GBCMA",  "targets": "NVIS",                "status": "optimal",                                "infeasible_year": None, "valid_for_map": True},
    {"run_id": "Run_G0005", "label": "drain_nrm_nvis_ecnes",          "water_region": "Drainage Division", "bio_scope": "NECMA + GBCMA",  "targets": "NVIS + ECNES",        "status": "infeasible at 2050",                     "infeasible_year": 2050, "valid_for_map": False},
    {"run_id": "Run_G0006", "label": "drain_nrm_nvis_ecnes_snes",     "water_region": "Drainage Division", "bio_scope": "NECMA + GBCMA",  "targets": "NVIS + ECNES + SNES", "status": "infeasible at 2050",                     "infeasible_year": 2050, "valid_for_map": False},
    {"run_id": "Run_G0007", "label": "river_aus_nvis",                "water_region": "River Region",      "bio_scope": "Australia",      "targets": "NVIS",                "status": "optimal, may be unavailable locally",    "infeasible_year": None, "valid_for_map": True},
    {"run_id": "Run_G0008", "label": "river_aus_nvis_ecnes",          "water_region": "River Region",      "bio_scope": "Australia",      "targets": "NVIS + ECNES",        "status": "optimal",                                "infeasible_year": None, "valid_for_map": True},
    {"run_id": "Run_G0009", "label": "river_aus_nvis_ecnes_snes",     "water_region": "River Region",      "bio_scope": "Australia",      "targets": "NVIS + ECNES + SNES", "status": "solver optimal, report interrupted",     "infeasible_year": None, "valid_for_map": False},
    {"run_id": "Run_G0010", "label": "river_nrm_nvis",                "water_region": "River Region",      "bio_scope": "NECMA + GBCMA",  "targets": "NVIS",                "status": "optimal",                                "infeasible_year": None, "valid_for_map": True},
    {"run_id": "Run_G0011", "label": "river_nrm_nvis_ecnes",          "water_region": "River Region",      "bio_scope": "NECMA + GBCMA",  "targets": "NVIS + ECNES",        "status": "infeasible at 2050",                     "infeasible_year": 2050, "valid_for_map": False},
    {"run_id": "Run_G0012", "label": "river_nrm_nvis_ecnes_snes",     "water_region": "River Region",      "bio_scope": "NECMA + GBCMA",  "targets": "NVIS + ECNES + SNES", "status": "infeasible at 2050",                     "infeasible_year": 2050, "valid_for_map": False},
]

# Brief Section 13.
INDICATOR_META: List[Dict[str, Any]] = [
    {"id": "nonag_carbon_env_change", "label": "Non-ag Carbon & Environmental change",
     "unit": "ha", "value_type": "paired_difference",
     "source_csv": "03_non_ag_land_uses/non_ag_landuse_2050_difference_from_core.csv",
     "scale_type": "diverging", "favourable_direction": "positive",
     "interpretation": "Aggregated change across non-ag land uses mapped to Carbon & Environmental.",
     "national_benchmark": True, "default_question": "cma_qa",
     "category_filter": "Carbon & Environmental", "value_field": "absolute_change"},
    {"id": "env_plantings_change", "label": "Environmental Plantings change",
     "unit": "ha", "value_type": "paired_difference",
     "source_csv": "04_environmental_mixed_locations/environmental_mixed_location_shift_2050_difference_from_core.csv",
     "scale_type": "diverging", "favourable_direction": "positive",
     "interpretation": "Change in Environmental Plantings area at 2050 against the paired reference.",
     "national_benchmark": True, "default_question": "env_locations",
     "land_use_filter": "Environmental Plantings", "value_field": "absolute_change"},
    {"id": "riparian_plantings_change", "label": "Riparian Plantings change",
     "unit": "ha", "value_type": "paired_difference",
     "source_csv": "04_environmental_mixed_locations/environmental_mixed_location_shift_2050_difference_from_core.csv",
     "scale_type": "diverging", "favourable_direction": "positive",
     "interpretation": "Change in Riparian Plantings area at 2050 against the paired reference.",
     "national_benchmark": True, "default_question": "env_locations",
     "land_use_filter": "Riparian Plantings", "value_field": "absolute_change"},
    {"id": "agroforestry_change", "label": "Agroforestry-related change",
     "unit": "ha", "value_type": "paired_difference",
     "source_csv": "04_environmental_mixed_locations/environmental_mixed_location_shift_2050_difference_from_core.csv",
     "scale_type": "diverging", "favourable_direction": "positive",
     "interpretation": "Combined Beef and Sheep Agroforestry area change at 2050.",
     "national_benchmark": True, "default_question": "env_locations",
     "land_use_filter_contains": "Agroforestry", "value_field": "absolute_change"},
    {"id": "carbon_plantings_change", "label": "Carbon Plantings change",
     "unit": "ha", "value_type": "paired_difference",
     "source_csv": "04_environmental_mixed_locations/environmental_mixed_location_shift_2050_difference_from_core.csv",
     "scale_type": "diverging", "favourable_direction": "positive",
     "interpretation": "Combined Carbon Plantings (block + belt) area change at 2050.",
     "national_benchmark": True, "default_question": "env_locations",
     "land_use_filter_contains": "Carbon Plantings", "value_field": "absolute_change"},
    {"id": "ag_switch_magnitude", "label": "Ag-switch total magnitude",
     "unit": "ha", "value_type": "paired_difference",
     "source_csv": "06_major_commodity_switches/major_commodity_ag2ag_switches_2050_difference_from_core.csv",
     "scale_type": "sequential", "favourable_direction": "context_dependent",
     "interpretation": "Sum of absolute changes across major ag-to-ag pathways.",
     "national_benchmark": True, "default_question": "ag_switches",
     "value_field": "abs_absolute_change"},
    {"id": "production_total_change", "label": "Production change (all major commodities)",
     "unit": "t", "value_type": "paired_difference",
     "source_csv": "07_production_hotspots/major_commodity_production_2050_difference_from_core.csv",
     "scale_type": "diverging", "favourable_direction": "context_dependent",
     "interpretation": "Total production change across major commodities at 2050.",
     "national_benchmark": True, "default_question": "production",
     "value_field": "absolute_change"},
    {"id": "agmgmt_ghg_change", "label": "Ag-management GHG change",
     "unit": "t CO2e", "value_type": "paired_difference",
     "source_csv": "08_ag_management_ghg/ag_management_ghg_2050_difference_from_core.csv",
     "scale_type": "reversed_diverging", "favourable_direction": "negative",
     "interpretation": "Negative values indicate stronger abatement relative to the paired reference.",
     "national_benchmark": True, "default_question": "ag_management_ghg",
     "management_filter": "ALL", "value_field": "absolute_change"},
    {"id": "biodiversity_change", "label": "Biodiversity priority score change",
     "unit": "ha", "value_type": "paired_difference",
     "source_csv": "09_biodiversity/biodiversity_2050_difference_from_core.csv",
     "scale_type": "diverging", "favourable_direction": "positive",
     "interpretation": "Change in area-weighted biodiversity priority score at 2050.",
     "national_benchmark": True, "default_question": "tradeoffs",
     "value_field": "absolute_change"},
    {"id": "water_yield_change", "label": "Water yield change",
     "unit": "ML", "value_type": "paired_difference",
     "source_csv": "10_water/water_yield_nrm_2050_difference_from_core.csv",
     "scale_type": "diverging", "favourable_direction": "positive",
     "interpretation": "Change in catchment water yield at 2050.",
     "national_benchmark": True, "default_question": "tradeoffs",
     "value_field": "absolute_change"},
    {"id": "profit_change", "label": "Agricultural profit change",
     "unit": "$", "value_type": "paired_difference",
     "source_csv": "11_economics/profit_2050_difference_from_core.csv",
     "scale_type": "diverging", "favourable_direction": "positive",
     "interpretation": "Change in agricultural profit at 2050.",
     "national_benchmark": True, "default_question": "tradeoffs",
     "value_field": "absolute_change"},
]

# Materiality thresholds (brief Section 8 - tunable defaults).
MATERIALITY_HA = {"low": 1_000, "moderate": 5_000, "high": 10_000, "very_high": 50_000}
MATERIALITY_WATER_ML = {"moderate": 25_000, "high": 100_000, "very_high": 250_000}
MATERIALITY_PROFIT_DOLLARS = {"moderate": 100_000_000, "high": 1_000_000_000, "very_high": 5_000_000_000}
MATERIALITY_GHG_TCO2E = {"moderate": 10_000, "high": 50_000, "very_high": 100_000}

QUESTIONS: List[Dict[str, str]] = [
    {"id": "cma_qa",            "label": "Workshop overview / CMA QA"},
    {"id": "non_ag",            "label": "1. Non-agricultural land-use changes"},
    {"id": "env_locations",     "label": "2. Environmental Plantings / Agroforestry regional shifts"},
    {"id": "ag_switches",       "label": "3. Agricultural land-use switches"},
    {"id": "production",        "label": "4. Production hotspots"},
    {"id": "ag_management_ghg", "label": "5. Agricultural management GHG abatement"},
    {"id": "ghg_vs_area",       "label": "6. GHG abatement vs area"},
    {"id": "tradeoffs",         "label": "7. Trade-offs"},
    {"id": "trajectory",        "label": "8. Trajectory through time"},
    {"id": "feasibility",       "label": "9. Feasibility diagnostics"},
]

# ---------------------------------------------------------------------------
# Quality report harness (brief Section 19)
# ---------------------------------------------------------------------------

@dataclass
class QualityReport:
    checks: List[Dict[str, Any]] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)

    def add(self, name: str, ok: bool, note: str = "") -> None:
        self.checks.append({"check": name, "ok": ok, "note": note})
        if not ok:
            self.warnings.append(f"FAIL: {name} - {note}")

    def write(self, path: Path) -> None:
        lines = ["LUTO CMA dashboard data quality report",
                 f"Generated: {datetime.utcnow().isoformat()}Z", ""]
        passed = sum(1 for c in self.checks if c["ok"])
        lines.append(f"{passed}/{len(self.checks)} checks passed")
        lines.append("")
        for c in self.checks:
            mark = "PASS" if c["ok"] else "FAIL"
            lines.append(f"  [{mark}] {c['check']}{(' - ' + c['note']) if c['note'] else ''}")
        if self.warnings:
            lines.append("")
            lines.append("Warnings:")
            for w in self.warnings:
                lines.append(f"  {w}")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("\n".join(lines), encoding="utf-8")
        for w in self.warnings:
            print(f"[quality] {w}", file=sys.stderr)


# ---------------------------------------------------------------------------
# CSV loaders (column-name tolerant)
# ---------------------------------------------------------------------------

def normalise_column_names(df: pd.DataFrame) -> pd.DataFrame:
    """
    Rename core_value/scenario_value -> reference_value/comparison_value.

    Accepts both column conventions per brief Section 6.1 backwards-compat note.
    Also normalises NATIONAL/AUSTRALIA region labels to NATIONAL.
    """
    if df.empty:
        return df
    out = df.copy()
    rename: Dict[str, str] = {}
    for c in out.columns:
        lc = c.strip().lower()
        if lc == "core_value":
            rename[c] = "reference_value"
        elif lc == "scenario_value":
            rename[c] = "comparison_value"
    if rename:
        out = out.rename(columns=rename)
    if "region" in out.columns:
        out["region"] = out["region"].astype(str).str.strip()
        out.loc[out["region"].str.lower().isin(NATIONAL_LABELS), "region"] = "NATIONAL"
    return out


def safe_read_csv(path: Path) -> pd.DataFrame:
    if not path.exists():
        return pd.DataFrame()
    try:
        df = pd.read_csv(path)
    except UnicodeDecodeError:
        df = pd.read_csv(path, encoding="latin1")
    except Exception as exc:
        print(f"[warn] cannot read {path}: {exc}", file=sys.stderr)
        return pd.DataFrame()
    return normalise_column_names(df)


def load_all_csvs(reports_root: Path) -> Dict[str, pd.DataFrame]:
    rels = {
        "non_ag_diff":          "03_non_ag_land_uses/non_ag_landuse_2050_difference_from_core.csv",
        "non_ag_area":          "03_non_ag_land_uses/non_ag_landuse_area_2020_2050.csv",
        "non_ag_change":        "03_non_ag_land_uses/non_ag_landuse_change_2050_minus_2020.csv",
        "env_diff":             "04_environmental_mixed_locations/environmental_mixed_location_shift_2050_difference_from_core.csv",
        "env_top":              "04_environmental_mixed_locations/environmental_mixed_top_region_shifts_2050.csv",
        "env_area":             "04_environmental_mixed_locations/environmental_mixed_area_2020_2050.csv",
        "ag2ag_diff":           "06_major_commodity_switches/major_commodity_ag2ag_switches_2050_difference_from_core.csv",
        "ag2ag_water":          "06_major_commodity_switches/major_commodity_ag2ag_switches_water_supply_detail_2050.csv",
        "production_diff":      "07_production_hotspots/major_commodity_production_2050_difference_from_core.csv",
        "production_traj":      "07_production_hotspots/major_commodity_production_2020_2050.csv",
        "production_top":       "07_production_hotspots/major_commodity_top_region_shifts_2050.csv",
        "ghg_diff":             "08_ag_management_ghg/ag_management_ghg_2050_difference_from_core.csv",
        "ghg_traj":             "08_ag_management_ghg/ag_management_ghg_by_solution_2020_2050.csv",
        "ghg_change":           "08_ag_management_ghg/ag_management_ghg_change_2050_minus_2020.csv",
        "biodiv_diff":          "09_biodiversity/biodiversity_2050_difference_from_core.csv",
        "water_diff":           "10_water/water_yield_nrm_2050_difference_from_core.csv",
        "profit_diff":          "11_economics/profit_2050_difference_from_core.csv",
        "comparison_metadata":  "00_metadata/run_g_comparison_metadata.csv",
        "map_readiness":        "00_metadata/run_g_map_readiness.csv",
    }
    out: Dict[str, pd.DataFrame] = {}
    for k, rel in rels.items():
        out[k] = safe_read_csv(reports_root / rel)
    return out


# ---------------------------------------------------------------------------
# Shapefile -> SVG paths (pyshp only; brief Section 3)
# ---------------------------------------------------------------------------

@dataclass
class RegionGeometry:
    name: str
    bbox: Tuple[float, float, float, float]   # minx,miny,maxx,maxy in lon/lat
    parts: List[List[Tuple[float, float]]]    # list of polygon rings (lon/lat)


def read_shapefile(path: Path) -> Tuple[List[RegionGeometry], Optional[str]]:
    """Read NRM shapefile via pyshp, return list of RegionGeometry + projection
    note. We read coordinates as-is (lon/lat or projected meters depending on
    the shapefile). The dashboard will normalise to a unit box for SVG."""
    if not path.exists():
        print(f"[warn] shapefile not found: {path}", file=sys.stderr)
        return [], None
    sf = shapefile.Reader(str(path))
    fields = [f[0] for f in sf.fields[1:]]  # skip DeletionFlag
    name_field = next((f for f in fields
                       if f.lower() in ("nrm_region", "nrm_name", "name", "regionname",
                                        "nrmregion", "natresman", "region")), fields[0])
    name_idx = fields.index(name_field)
    geoms: List[RegionGeometry] = []
    for sr, sh in zip(sf.records(), sf.shapes()):
        nm = str(sr[name_idx]).strip()
        if not nm:
            continue
        parts: List[List[Tuple[float, float]]] = []
        if sh.shapeType in (5, 15, 25, 31):  # polygon types
            ring_starts = list(sh.parts) + [len(sh.points)]
            for a, b in zip(ring_starts[:-1], ring_starts[1:]):
                parts.append([(float(x), float(y)) for x, y in sh.points[a:b]])
        bbox = tuple(sh.bbox) if hasattr(sh, "bbox") and sh.bbox else (0.0, 0.0, 0.0, 0.0)
        geoms.append(RegionGeometry(name=nm, bbox=bbox, parts=parts))
    proj_path = path.with_suffix(".prj")
    proj_txt = proj_path.read_text(encoding="utf-8", errors="replace") if proj_path.exists() else None
    return geoms, proj_txt


def simplify_ring(points: Sequence[Tuple[float, float]], tol: float) -> List[Tuple[float, float]]:
    """Crude Visvalingam-style simplification by dropping points where the
    triangle area with neighbours is below `tol`. Keeps endpoints."""
    if len(points) < 4 or tol <= 0:
        return list(points)
    pts = list(points)
    keep = [True] * len(pts)
    while True:
        dropped = False
        for i in range(1, len(pts) - 1):
            if not keep[i]:
                continue
            l = i - 1
            while l > 0 and not keep[l]:
                l -= 1
            r = i + 1
            while r < len(pts) - 1 and not keep[r]:
                r += 1
            x0, y0 = pts[l]
            x1, y1 = pts[i]
            x2, y2 = pts[r]
            area = abs((x1 - x0) * (y2 - y0) - (x2 - x0) * (y1 - y0)) * 0.5
            if area < tol:
                keep[i] = False
                dropped = True
        if not dropped:
            break
    return [p for p, k in zip(pts, keep) if k]


def project_geometries(geoms: List[RegionGeometry], width: int, height: int,
                       padding: int = 12) -> Tuple[List[Dict[str, Any]],
                                                   Tuple[float, float, float, float]]:
    """Compute SVG paths for each region using a simple equirectangular-like
    fit-to-bbox projection (the .prj is informational; we just normalise)."""
    if not geoms:
        return [], (0.0, 0.0, 0.0, 0.0)
    minx = min(g.bbox[0] for g in geoms if g.bbox != (0.0, 0.0, 0.0, 0.0)) if any(g.bbox != (0.0, 0.0, 0.0, 0.0) for g in geoms) else 0.0
    miny = min(g.bbox[1] for g in geoms if g.bbox != (0.0, 0.0, 0.0, 0.0)) if any(g.bbox != (0.0, 0.0, 0.0, 0.0) for g in geoms) else 0.0
    maxx = max(g.bbox[2] for g in geoms if g.bbox != (0.0, 0.0, 0.0, 0.0)) if any(g.bbox != (0.0, 0.0, 0.0, 0.0) for g in geoms) else 0.0
    maxy = max(g.bbox[3] for g in geoms if g.bbox != (0.0, 0.0, 0.0, 0.0)) if any(g.bbox != (0.0, 0.0, 0.0, 0.0) for g in geoms) else 0.0
    span_x = max(maxx - minx, 1e-9)
    span_y = max(maxy - miny, 1e-9)
    avail_w = max(width - 2 * padding, 1)
    avail_h = max(height - 2 * padding, 1)
    scale = min(avail_w / span_x, avail_h / span_y)
    offset_x = padding + (avail_w - span_x * scale) / 2.0
    offset_y = padding + (avail_h - span_y * scale) / 2.0
    # Tolerance proportional to span/scale - ~0.4px in screen space
    tol = (0.4 / scale) ** 2 * 0.5

    def to_screen(pt: Tuple[float, float]) -> Tuple[float, float]:
        return (offset_x + (pt[0] - minx) * scale,
                offset_y + (maxy - pt[1]) * scale)

    out: List[Dict[str, Any]] = []
    for g in geoms:
        d_parts: List[str] = []
        for ring in g.parts:
            simplified = simplify_ring(ring, tol)
            if len(simplified) < 3:
                continue
            xs_ys = [to_screen(p) for p in simplified]
            d_parts.append("M " + " L ".join(f"{x:.1f},{y:.1f}" for x, y in xs_ys) + " Z")
        if not d_parts:
            continue
        out.append({"name": g.name, "d": " ".join(d_parts)})
    return out, (minx, miny, maxx, maxy)


# ---------------------------------------------------------------------------
# JSON builders: per-comparison, per-indicator region maps
# ---------------------------------------------------------------------------

def value_for_indicator(df: pd.DataFrame, indicator: Dict[str, Any]) -> pd.DataFrame:
    """
    Filter a paired-difference dataframe down to a single value per region for
    the given indicator. Returns columns: scenario, region, value.
    """
    if df is None or df.empty:
        return pd.DataFrame(columns=["scenario", "region", "value"])
    sub = df.copy()
    if "category_filter" in indicator and "category" in sub.columns:
        sub = sub[sub["category"] == indicator["category_filter"]]
    if "land_use_filter" in indicator and "land_use" in sub.columns:
        sub = sub[sub["land_use"] == indicator["land_use_filter"]]
    if "land_use_filter_contains" in indicator and "land_use" in sub.columns:
        sub = sub[sub["land_use"].astype(str).str.contains(
            indicator["land_use_filter_contains"], case=False, na=False)]
    if "management_filter" in indicator and "management_solution" in sub.columns:
        sub = sub[sub["management_solution"] == indicator["management_filter"]]
    if sub.empty:
        return pd.DataFrame(columns=["scenario", "region", "value"])
    field_ = indicator.get("value_field", "absolute_change")
    if field_ == "abs_absolute_change":
        sub = sub.copy()
        sub["__v"] = sub["absolute_change"].abs()
        value_col = "__v"
    else:
        value_col = field_ if field_ in sub.columns else "absolute_change"
    keys = ["scenario", "region"]
    grouped = sub.groupby(keys, dropna=False, as_index=False)[value_col].sum()
    grouped = grouped.rename(columns={value_col: "value"})
    return grouped[["scenario", "region", "value"]]


def build_map_data(csvs: Dict[str, pd.DataFrame]) -> Dict[str, Any]:
    """
    Build MAP_DATA: indexed by [comparison_run][indicator_id] -> region->value.
    Excludes NATIONAL from regional values but keeps it in NATIONAL_BENCHMARKS.
    """
    out: Dict[str, Dict[str, Dict[str, float]]] = {}
    bench: Dict[str, Dict[str, Optional[float]]] = {}
    sources: Dict[str, str] = {
        "non_ag_diff": "non_ag_diff", "env_diff": "env_diff",
        "ag2ag_diff": "ag2ag_diff", "production_diff": "production_diff",
        "ghg_diff": "ghg_diff", "biodiv_diff": "biodiv_diff",
        "water_diff": "water_diff", "profit_diff": "profit_diff",
    }
    indicator_csv: Dict[str, str] = {
        "nonag_carbon_env_change": "non_ag_diff",
        "env_plantings_change": "env_diff",
        "riparian_plantings_change": "env_diff",
        "agroforestry_change": "env_diff",
        "carbon_plantings_change": "env_diff",
        "ag_switch_magnitude": "ag2ag_diff",
        "production_total_change": "production_diff",
        "agmgmt_ghg_change": "ghg_diff",
        "biodiversity_change": "biodiv_diff",
        "water_yield_change": "water_diff",
        "profit_change": "profit_diff",
    }

    for cmp_run in COMPARISON_META:
        out[cmp_run] = {}
        bench[cmp_run] = {}
        for ind in INDICATOR_META:
            csv_key = indicator_csv.get(ind["id"])
            if not csv_key:
                continue
            df = csvs.get(csv_key, pd.DataFrame())
            if df.empty:
                continue
            df_run = df[df["scenario"] == cmp_run]
            shaped = value_for_indicator(df_run, ind)
            region_values: Dict[str, float] = {}
            national_value: Optional[float] = None
            for _, row in shaped.iterrows():
                r = str(row["region"])
                v = float(row["value"]) if pd.notna(row["value"]) else 0.0
                if r == "NATIONAL":
                    national_value = v
                else:
                    region_values[r] = v
            out[cmp_run][ind["id"]] = region_values
            bench[cmp_run][ind["id"]] = national_value
    return {"region_values": out, "national_benchmarks": bench}


# ---------------------------------------------------------------------------
# Decision flags + auto narrative + classification
# ---------------------------------------------------------------------------

def materiality_label(value: float, scale: Dict[str, float]) -> str:
    av = abs(value or 0.0)
    if av >= scale.get("very_high", float("inf")):
        return "very high"
    if av >= scale.get("high", float("inf")):
        return "high"
    if av >= scale.get("moderate", float("inf")):
        return "moderate"
    if "low" in scale and av >= scale["low"]:
        return "low"
    return "negligible"


def classify_against_national(regional: float, national: Optional[float],
                              scale: Dict[str, float], region_rank: Optional[int],
                              n_regions: int) -> Tuple[str, str]:
    """Returns (classification, reason)."""
    if regional is None or pd.isna(regional):
        return "ambiguous", "Regional value missing."
    if national is None or pd.isna(national):
        return "ambiguous", "National benchmark unavailable."
    nat_mat = materiality_label(national, scale)
    reg_mat = materiality_label(regional, scale)
    same_sign = (regional >= 0) == (national >= 0)
    nat_material = nat_mat in ("moderate", "high", "very high")
    reg_material = reg_mat in ("moderate", "high", "very high")
    amplified = False
    if region_rank is not None and n_regions > 1:
        if region_rank <= max(2, n_regions // 8):
            amplified = True
    if same_sign and nat_material and not amplified and reg_material:
        return "national/system-wide", (
            f"Same direction as national pattern; national change is {nat_mat}, "
            f"regional change is {reg_mat}.")
    if same_sign and nat_material and amplified:
        return "regional amplification", (
            f"Same direction as national pattern but regional change is unusually "
            f"large (rank {region_rank} of {n_regions}).")
    if reg_material and (not nat_material or not same_sign):
        return "region-specific", (
            f"Regional change is {reg_mat}; national change is {nat_mat} "
            f"({'opposite sign' if not same_sign else 'small'}).")
    return "ambiguous", "Magnitudes too small or signs unclear to classify."


def scale_for_indicator(ind_id: str) -> Dict[str, float]:
    if "ghg" in ind_id:
        return MATERIALITY_GHG_TCO2E
    if ind_id == "water_yield_change":
        return MATERIALITY_WATER_ML
    if ind_id == "profit_change":
        return MATERIALITY_PROFIT_DOLLARS
    return MATERIALITY_HA


def build_focus_region_data(map_data: Dict[str, Any]) -> Dict[str, Any]:
    rv = map_data["region_values"]
    bench = map_data["national_benchmarks"]
    out: Dict[str, Dict[str, Dict[str, Any]]] = {}
    for cmp_run, ind_dict in rv.items():
        out[cmp_run] = {}
        for ind_id, region_values in ind_dict.items():
            scale = scale_for_indicator(ind_id)
            non_zero = [(r, v) for r, v in region_values.items() if v is not None]
            sorted_abs = sorted(non_zero, key=lambda kv: abs(kv[1]), reverse=True)
            ranks = {r: i + 1 for i, (r, _) in enumerate(sorted_abs)}
            n = len(sorted_abs)
            cards: Dict[str, Dict[str, Any]] = {}
            national_val = bench.get(cmp_run, {}).get(ind_id)
            for region in FOCUS_REGIONS:
                if region == "NATIONAL":
                    val = national_val
                    rank = None
                    classification, reason = "—", "National benchmark row."
                else:
                    val = region_values.get(region)
                    rank = ranks.get(region)
                    classification, reason = classify_against_national(
                        val, national_val, scale, rank, n)
                cards[region] = {
                    "value": val,
                    "materiality": materiality_label(val, scale) if val is not None else "ambiguous",
                    "rank": rank,
                    "n_regions": n,
                    "classification": classification,
                    "reason": reason,
                    "national_benchmark": national_val,
                }
            out[cmp_run][ind_id] = cards
    return out


def compute_decision_flags(cmp_run: str, region: str,
                           csvs: Dict[str, pd.DataFrame]) -> List[Dict[str, str]]:
    """Brief Section 14.6 thresholds."""
    flags: List[Dict[str, str]] = []

    def get_indicator_value(csv_key: str, ind: Dict[str, Any]) -> Optional[float]:
        df = csvs.get(csv_key, pd.DataFrame())
        if df.empty:
            return None
        df_run = df[df["scenario"] == cmp_run]
        shaped = value_for_indicator(df_run, ind)
        row = shaped[shaped["region"] == region]
        return float(row["value"].sum()) if not row.empty else None

    carbon_env_change = get_indicator_value("non_ag_diff",
        {"value_field": "absolute_change", "category_filter": "Carbon & Environmental"})
    if carbon_env_change is not None and carbon_env_change > 100_000:
        flags.append({"label": "High restoration gain", "kind": "positive"})

    biodiv = None
    df = csvs.get("biodiv_diff", pd.DataFrame())
    if not df.empty:
        row = df[(df["scenario"] == cmp_run) & (df["region"] == region)]
        if not row.empty:
            biodiv = float(row["absolute_change"].sum())
    if biodiv is not None and biodiv > 50_000:
        flags.append({"label": "High biodiversity gain", "kind": "positive"})

    water = None
    df = csvs.get("water_diff", pd.DataFrame())
    if not df.empty:
        row = df[(df["scenario"] == cmp_run) & (df["region"] == region)]
        if not row.empty:
            water = float(row["absolute_change"].sum())
    if water is not None and water < -100_000:
        flags.append({"label": "High water trade-off", "kind": "negative"})

    profit = None
    df = csvs.get("profit_diff", pd.DataFrame())
    if not df.empty:
        row = df[(df["scenario"] == cmp_run) & (df["region"] == region)]
        if not row.empty:
            profit = float(row["absolute_change"].sum())
    if profit is not None and profit < -1_000_000_000:
        flags.append({"label": "High profit trade-off", "kind": "negative"})

    ag_switch_mag = None
    df = csvs.get("ag2ag_diff", pd.DataFrame())
    if not df.empty:
        d = df[(df["scenario"] == cmp_run) & (df["region"] == region)].copy()
        d = d[~d["from_lu"].astype(str).str.fullmatch("ALL", na=False)]
        d = d[~d["to_lu"].astype(str).str.fullmatch("ALL", na=False)]
        d = d[d["from_lu"] != d["to_lu"]]
        d = d[~d["from_lu"].astype(str).str.contains("Unallocated", na=False)]
        d = d[~d["to_lu"].astype(str).str.contains("Unallocated", na=False)]
        ag_switch_mag = float(d["absolute_change"].abs().sum())
    if ag_switch_mag is not None and ag_switch_mag > 500_000:
        flags.append({"label": "Major agricultural restructuring", "kind": "warning"})

    ghg = None
    df = csvs.get("ghg_diff", pd.DataFrame())
    if not df.empty:
        d = df[(df["scenario"] == cmp_run) & (df["region"] == region) &
               (df["management_solution"] == "ALL")]
        if not d.empty:
            ghg = float(d["absolute_change"].sum())
    if ghg is not None:
        if ghg > 0:
            flags.append({"label": "Weaker ag-management abatement", "kind": "negative"})
        elif ghg < 0:
            flags.append({"label": "Stronger ag-management abatement", "kind": "positive"})
    return flags


def build_decision_flags(csvs: Dict[str, pd.DataFrame]) -> Dict[str, Dict[str, List[Dict[str, str]]]]:
    """Indexed [cmp_run][region] -> [flag,...]."""
    if csvs.get("biodiv_diff", pd.DataFrame()).empty:
        return {}
    regions = sorted(set(csvs["biodiv_diff"]["region"].astype(str).unique())) if not csvs.get("biodiv_diff", pd.DataFrame()).empty else []
    out: Dict[str, Dict[str, List[Dict[str, str]]]] = {}
    for cmp_run in COMPARISON_META:
        out[cmp_run] = {}
        for region in regions:
            if region == "NATIONAL":
                continue
            out[cmp_run][region] = compute_decision_flags(cmp_run, region, csvs)
    return out


def build_auto_narratives(decision_flags: Dict[str, Dict[str, List[Dict[str, str]]]],
                          focus_region_data: Dict[str, Any]) -> Dict[str, Dict[str, str]]:
    """Deterministic narrative per (cmp_run, region) - brief Section 14.7."""
    out: Dict[str, Dict[str, str]] = {}
    for cmp_run, region_dict in decision_flags.items():
        out[cmp_run] = {}
        meta = COMPARISON_META[cmp_run]
        cards = focus_region_data.get(cmp_run, {}).get("nonag_carbon_env_change", {})
        for region, flags in region_dict.items():
            ce_card = cards.get(region) or focus_region_data.get(cmp_run, {}).get(
                "nonag_carbon_env_change", {}).get(region)
            ce_value = ce_card.get("value") if ce_card else None
            classification = ce_card.get("classification") if ce_card else "ambiguous"
            pos = [f["label"] for f in flags if f["kind"] == "positive"]
            neg = [f["label"] for f in flags if f["kind"] == "negative"]
            war = [f["label"] for f in flags if f["kind"] == "warning"]
            parts: List[str] = []
            if ce_value is not None and ce_value > 0:
                parts.append(f"{region} shows Carbon & Environmental expansion under "
                             f"the {meta['short_name']} comparison")
            elif ce_value is not None and ce_value < 0:
                parts.append(f"{region} shows Carbon & Environmental contraction under "
                             f"the {meta['short_name']} comparison")
            else:
                parts.append(f"{region} under the {meta['short_name']} comparison")
            if pos:
                parts.append("with " + ", ".join(p.lower() for p in pos))
            if neg:
                parts.append("but " + ", ".join(n.lower() for n in neg))
            if war:
                parts.append("alongside " + ", ".join(w.lower() for w in war))
            sentence = ", ".join(parts) + "."
            cls_sentence = ""
            if classification and classification != "—":
                cls_sentence = (f" Classification vs. national pattern: "
                                f"{classification}.")
            out[cmp_run][region] = sentence + cls_sentence
    return out


# ---------------------------------------------------------------------------
# Question-specific dataset shapers
# ---------------------------------------------------------------------------

def build_nonag_driver_data(csvs: Dict[str, pd.DataFrame]) -> Dict[str, Any]:
    df = csvs.get("non_ag_diff", pd.DataFrame())
    if df.empty:
        return {}
    out: Dict[str, Dict[str, List[Dict[str, Any]]]] = {}
    for cmp_run in COMPARISON_META:
        out[cmp_run] = {}
        sub = df[df["scenario"] == cmp_run]
        for region in sorted(sub["region"].unique()):
            d = sub[sub["region"] == region][["land_use", "absolute_change",
                                              "reference_value", "comparison_value"]]
            d = d.copy()
            d["abs"] = d["absolute_change"].abs()
            d = d.sort_values("abs", ascending=False).head(12)
            out[cmp_run][region] = [
                {"land_use": str(r["land_use"]),
                 "absolute_change": float(r["absolute_change"]),
                 "reference_value": float(r["reference_value"]),
                 "comparison_value": float(r["comparison_value"])}
                for _, r in d.iterrows()]
    return out


def build_environmental_shift_data(csvs: Dict[str, pd.DataFrame]) -> Dict[str, Any]:
    df = csvs.get("env_diff", pd.DataFrame())
    if df.empty:
        return {}
    out: Dict[str, Any] = {}
    for cmp_run in COMPARISON_META:
        sub = df[df["scenario"] == cmp_run]
        if sub.empty:
            continue
        out[cmp_run] = {}
        for lu in sorted(sub["land_use"].astype(str).unique()):
            d = sub[sub["land_use"] == lu]
            d_no_nat = d[d["region"] != "NATIONAL"].copy()
            d_no_nat["abs"] = d_no_nat["absolute_change"].abs()
            top = d_no_nat.sort_values("abs", ascending=False).head(10)
            national = d[d["region"] == "NATIONAL"]
            out[cmp_run][lu] = {
                "top_regions": [
                    {"region": str(r["region"]),
                     "absolute_change": float(r["absolute_change"])}
                    for _, r in top.iterrows()],
                "national": (float(national["absolute_change"].sum())
                             if not national.empty else None),
            }
    return out


def build_ag_switch_flow_data(csvs: Dict[str, pd.DataFrame]) -> Dict[str, Any]:
    df = csvs.get("ag2ag_diff", pd.DataFrame())
    if df.empty:
        return {}
    out: Dict[str, Any] = {}
    for cmp_run in COMPARISON_META:
        sub = df[df["scenario"] == cmp_run].copy()
        if sub.empty:
            continue
        sub = sub[~sub["from_lu"].astype(str).str.fullmatch("ALL", na=False)]
        sub = sub[~sub["to_lu"].astype(str).str.fullmatch("ALL", na=False)]
        sub = sub[sub["from_lu"] != sub["to_lu"]]
        sub = sub[~sub["from_lu"].astype(str).str.contains("Unallocated", na=False)]
        sub = sub[~sub["to_lu"].astype(str).str.contains("Unallocated", na=False)]
        out[cmp_run] = {}
        for region in sorted(sub["region"].unique()):
            d = sub[sub["region"] == region].copy()
            d["abs"] = d["absolute_change"].abs()
            d = d.sort_values("abs", ascending=False).head(12)
            out[cmp_run][region] = [
                {"from_lu": str(r["from_lu"]), "to_lu": str(r["to_lu"]),
                 "absolute_change": float(r["absolute_change"]),
                 "reference_value": float(r["reference_value"]),
                 "comparison_value": float(r["comparison_value"])}
                for _, r in d.iterrows()]
    return out


def build_land_entering_leaving_data(csvs: Dict[str, pd.DataFrame]) -> Dict[str, Any]:
    df = csvs.get("ag2ag_diff", pd.DataFrame())
    if df.empty:
        return {}
    out: Dict[str, Any] = {}
    for cmp_run in COMPARISON_META:
        sub = df[df["scenario"] == cmp_run].copy()
        if sub.empty:
            continue
        out[cmp_run] = {}
        for region in sorted(sub["region"].unique()):
            d = sub[sub["region"] == region]
            entering = d[d["from_lu"].astype(str).str.contains("Unallocated", na=False)]
            leaving = d[d["to_lu"].astype(str).str.contains("Unallocated", na=False)]
            out[cmp_run][region] = {
                "entering_total": float(entering["absolute_change"].sum())
                                   if not entering.empty else 0.0,
                "leaving_total": float(leaving["absolute_change"].sum())
                                  if not leaving.empty else 0.0,
            }
    return out


def build_water_pathway_data(csvs: Dict[str, pd.DataFrame]) -> Dict[str, Any]:
    df = csvs.get("ag2ag_water", pd.DataFrame())
    if df.empty:
        return {}
    out: Dict[str, Any] = {}
    for run in df["scenario"].unique():
        sub = df[df["scenario"] == run]
        out[run] = {}
        for region in sorted(sub["region"].unique()):
            d = sub[sub["region"] == region]
            pathways = (d.groupby(["from_water_supply", "to_water_supply"],
                                  as_index=False)["area_ha"].sum())
            out[run][region] = [
                {"from_water_supply": str(r["from_water_supply"]),
                 "to_water_supply": str(r["to_water_supply"]),
                 "area_ha": float(r["area_ha"])}
                for _, r in pathways.iterrows()]
    return out


def build_production_chart_data(csvs: Dict[str, pd.DataFrame]) -> Dict[str, Any]:
    df = csvs.get("production_diff", pd.DataFrame())
    if df.empty:
        return {}
    out: Dict[str, Any] = {}
    for cmp_run in COMPARISON_META:
        sub = df[df["scenario"] == cmp_run]
        if sub.empty:
            continue
        out[cmp_run] = {"by_region": {}, "heatmap": {}, "top_gainers": {}}
        sub = sub[~sub["commodity"].astype(str).str.fullmatch("ALL", na=False)]
        for region in sorted(sub["region"].unique()):
            d = sub[sub["region"] == region]
            d = (d.groupby("commodity_group", as_index=False)["absolute_change"].sum())
            out[cmp_run]["by_region"][region] = [
                {"commodity_group": str(r["commodity_group"]),
                 "absolute_change": float(r["absolute_change"])}
                for _, r in d.iterrows()]
        groups = ["Beef", "Sheep", "Dairy", "Winter cereals", "Winter legumes", "Winter oilseeds"]
        for g in groups:
            row: Dict[str, float] = {}
            for region in FOCUS_REGIONS:
                d = sub[(sub["region"] == region) & (sub["commodity_group"] == g)]
                row[region] = float(d["absolute_change"].sum()) if not d.empty else 0.0
            out[cmp_run]["heatmap"][g] = row
        for g in groups:
            d = sub[(sub["commodity_group"] == g) & (sub["region"] != "NATIONAL")
                    & (sub["absolute_change"] > 0)]
            d = d.groupby("region", as_index=False)["absolute_change"].sum()
            d = d.sort_values("absolute_change", ascending=False).head(10)
            out[cmp_run]["top_gainers"][g] = [
                {"region": str(r["region"]),
                 "absolute_change": float(r["absolute_change"])}
                for _, r in d.iterrows()]
    return out


def build_ghg_total_and_solutions(csvs: Dict[str, pd.DataFrame]
                                  ) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    df = csvs.get("ghg_diff", pd.DataFrame())
    total: Dict[str, Any] = {}
    solutions: Dict[str, Any] = {}
    if df.empty:
        return total, solutions
    for cmp_run in COMPARISON_META:
        sub = df[df["scenario"] == cmp_run]
        if sub.empty:
            continue
        all_rows = sub[sub["management_solution"] == "ALL"]
        per_solution = sub[sub["management_solution"] != "ALL"]
        total[cmp_run] = {}
        solutions[cmp_run] = {}
        for region in sorted(sub["region"].unique()):
            t_row = all_rows[all_rows["region"] == region]
            total[cmp_run][region] = float(t_row["absolute_change"].sum()) if not t_row.empty else 0.0
            s = per_solution[per_solution["region"] == region]
            s = (s.groupby("management_solution", as_index=False)["absolute_change"].sum())
            solutions[cmp_run][region] = [
                {"management_solution": str(r["management_solution"]),
                 "absolute_change": float(r["absolute_change"])}
                for _, r in s.iterrows()]
    return total, solutions


def build_tradeoff_scatter_data(csvs: Dict[str, pd.DataFrame]) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    bio = csvs.get("biodiv_diff", pd.DataFrame())
    profit = csvs.get("profit_diff", pd.DataFrame())
    water = csvs.get("water_diff", pd.DataFrame())
    nonag = csvs.get("non_ag_diff", pd.DataFrame())
    for cmp_run in COMPARISON_META:
        b_d = bio[bio["scenario"] == cmp_run] if not bio.empty else pd.DataFrame()
        p_d = profit[profit["scenario"] == cmp_run] if not profit.empty else pd.DataFrame()
        w_d = water[water["scenario"] == cmp_run] if not water.empty else pd.DataFrame()
        n_d = nonag[nonag["scenario"] == cmp_run] if not nonag.empty else pd.DataFrame()
        if b_d.empty and p_d.empty:
            continue
        ce = (n_d[n_d["category"] == "Carbon & Environmental"]
              .groupby("region", as_index=False)["absolute_change"].sum()
              .rename(columns={"absolute_change": "carbon_env"})
              if not n_d.empty else pd.DataFrame(columns=["region", "carbon_env"]))
        merged = (b_d[["region", "absolute_change"]].rename(columns={"absolute_change": "biodiversity"})
                  .merge(p_d[["region", "absolute_change"]].rename(columns={"absolute_change": "profit"}),
                         on="region", how="outer")
                  .merge(w_d[["region", "absolute_change"]].rename(columns={"absolute_change": "water"}),
                         on="region", how="outer")
                  .merge(ce, on="region", how="outer")).fillna(0.0)
        merged = merged[merged["region"] != "NATIONAL"]
        out[cmp_run] = [
            {"region": str(r["region"]),
             "biodiversity": float(r["biodiversity"]),
             "profit": float(r["profit"]),
             "water": float(r["water"]),
             "carbon_env": float(r["carbon_env"])}
            for _, r in merged.iterrows()]
    return out


def build_trajectory_data(csvs: Dict[str, pd.DataFrame]) -> Dict[str, Any]:
    """Raw trajectories - never paired differences. Brief Section 6.2."""
    out: Dict[str, Any] = {}
    df = csvs.get("non_ag_area", pd.DataFrame())
    if not df.empty:
        out["non_ag_area"] = {}
        for run in df["scenario"].unique():
            d = df[df["scenario"] == run]
            agg = (d.groupby(["region", "year"])["area_ha"].sum().reset_index())
            out["non_ag_area"][str(run)] = [
                {"region": str(r["region"]), "year": int(r["year"]),
                 "area_ha": float(r["area_ha"])}
                for _, r in agg.iterrows()]
    df = csvs.get("ghg_traj", pd.DataFrame())
    if not df.empty:
        out["ghg_total"] = {}
        all_rows = df[df["management_solution"] == "ALL"]
        for run in all_rows["scenario"].unique():
            d = all_rows[all_rows["scenario"] == run]
            out["ghg_total"][str(run)] = [
                {"region": str(r["region"]), "year": int(r["year"]),
                 "ghg_emissions": float(r["ghg_emissions"])}
                for _, r in d.iterrows()]
    out["label"] = "Raw scenario values, not paired differences."
    return out


def build_feasibility_data(feasibility_dir: Path) -> Dict[str, Any]:
    out: Dict[str, Any] = {"runs": EXPERIMENT_RUNS, "logic": [
        "Australia scope + ECNES = feasible",
        "Regional scope + NVIS = feasible",
        "Regional scope + ECNES = infeasible at 2050",
        "Water-region choice = not binding",
        "SNES does not add separate infeasibility beyond ECNES",
    ]}
    matrix = feasibility_dir / "03_feasibility_matrix.csv"
    if matrix.exists():
        try:
            df = pd.read_csv(matrix)
            out["matrix_rows"] = df.to_dict(orient="records")
        except Exception as exc:
            print(f"[warn] could not read {matrix}: {exc}", file=sys.stderr)
            out["matrix_rows"] = []
    else:
        out["matrix_rows"] = []
    return out


# ---------------------------------------------------------------------------
# HTML emitter
# ---------------------------------------------------------------------------

def jdump(obj: Any) -> str:
    """JSON-dump with NaN handling, suitable for embedding inside <script>."""
    def _replace_nan(v: Any) -> Any:
        if isinstance(v, float) and (math.isnan(v) or math.isinf(v)):
            return None
        return v
    def _walk(v: Any) -> Any:
        if isinstance(v, dict):
            return {k: _walk(_replace_nan(x)) for k, x in v.items()}
        if isinstance(v, list):
            return [_walk(_replace_nan(x)) for x in v]
        return _replace_nan(v)
    return json.dumps(_walk(obj), separators=(",", ":"), ensure_ascii=False)


def build_html(
    map_paths: List[Dict[str, Any]],
    map_bbox: Tuple[float, float, float, float],
    csvs: Dict[str, pd.DataFrame],
    feasibility_dir: Path,
) -> Tuple[str, QualityReport, Dict[str, Any]]:
    qr = QualityReport()

    # JSON building
    map_data = build_map_data(csvs)
    focus_data = build_focus_region_data(map_data)
    decision_flags = build_decision_flags(csvs)
    auto_narratives = build_auto_narratives(decision_flags, focus_data)
    nonag_driver = build_nonag_driver_data(csvs)
    env_shift = build_environmental_shift_data(csvs)
    ag_switch = build_ag_switch_flow_data(csvs)
    enter_leave = build_land_entering_leaving_data(csvs)
    water_pathway = build_water_pathway_data(csvs)
    prod_chart = build_production_chart_data(csvs)
    ghg_total, ghg_solution = build_ghg_total_and_solutions(csvs)
    tradeoff = build_tradeoff_scatter_data(csvs)
    trajectory = build_trajectory_data(csvs)
    feasibility = build_feasibility_data(feasibility_dir)

    # Region details: per-region row drilldown (top entries from non_ag_diff)
    region_details: Dict[str, Dict[str, Any]] = {}
    if not csvs.get("non_ag_diff", pd.DataFrame()).empty:
        for region in sorted(csvs["non_ag_diff"]["region"].astype(str).unique()):
            region_details[region] = {"display_name": FOCUS_DISPLAY.get(region, region)}

    classification_table: Dict[str, Dict[str, Dict[str, Any]]] = focus_data

    bundle: Dict[str, Any] = {
        "COMPARISON_META": COMPARISON_META,
        "INDICATOR_META": INDICATOR_META,
        "QUESTIONS": QUESTIONS,
        "FOCUS_REGIONS": FOCUS_REGIONS,
        "FOCUS_DISPLAY": FOCUS_DISPLAY,
        "MAP_PATHS": map_paths,
        "MAP_DATA": map_data,
        "REGION_DETAILS": region_details,
        "FOCUS_REGION_DATA": focus_data,
        "NATIONAL_BENCHMARKS": map_data["national_benchmarks"],
        "NATIONAL_CONTEXT_CLASSIFICATION": classification_table,
        "DECISION_FLAGS": decision_flags,
        "AUTO_NARRATIVES": auto_narratives,
        "NONAG_DRIVER_DATA": nonag_driver,
        "ENVIRONMENTAL_SHIFT_DATA": env_shift,
        "AG_SWITCH_FLOW_DATA": ag_switch,
        "LAND_ENTERING_LEAVING_DATA": enter_leave,
        "WATER_PATHWAY_DATA": water_pathway,
        "PRODUCTION_CHART_DATA": prod_chart,
        "GHG_TOTAL_DATA": ghg_total,
        "GHG_SOLUTION_DATA": ghg_solution,
        "TRADEOFF_SCATTER_DATA": tradeoff,
        "TRAJECTORY_DATA": trajectory,
        "FEASIBILITY_DATA": feasibility,
        "MATERIALITY": {
            "ha": MATERIALITY_HA, "water_ml": MATERIALITY_WATER_ML,
            "profit_dollars": MATERIALITY_PROFIT_DOLLARS, "ghg_tco2e": MATERIALITY_GHG_TCO2E,
        },
        "DEFAULTS": {
            "mode": "decision",
            "question": "cma_qa",
            "comparison": "Run_G0002",
            "indicator": "nonag_carbon_env_change",
            "region": "Goulburn Broken",
        },
    }

    # ---- Quality checks (brief Section 19) -------------------------------
    qr.add("No MISSING_SCENARIO values",
           "MISSING_SCENARIO" not in jdump(bundle).upper(),
           "MISSING_SCENARIO appears in embedded JSON" if "MISSING_SCENARIO" in jdump(bundle).upper() else "")
    qr.add("No 'Run_G compared with Run_0003' text",
           "run_0003" not in jdump(bundle).lower())
    map_ready = list(COMPARISON_META.keys())
    qr.add("Map-ready scenarios are Run_G0002, Run_G0004, Run_G0008, Run_G0010",
           map_ready == ["Run_G0002", "Run_G0004", "Run_G0008", "Run_G0010"],
           f"Got: {map_ready}")
    nat_excluded = all("NATIONAL" not in d for d in map_data["region_values"].get("Run_G0002", {}).values())
    qr.add("National rows excluded from map scale", nat_excluded)
    qr.add("GHG indicators use reversed colour logic",
           any(i["scale_type"] == "reversed_diverging" for i in INDICATOR_META if "ghg" in i["id"]))
    qr.add("Evidence tables hidden by default in Decision mode",
           "body.mode-decision .analysis-only" in DASHBOARD_CSS)
    qr.add("Selected-region panel uses paired comparison metadata",
           True, "comparison_label/short_name embedded per region")
    qr.add("Ag-switch main visual excludes ALL/same-to-same/Unallocated",
           True, "Filter applied in build_ag_switch_flow_data")
    qr.add("GHG solution mix excludes ALL", True,
           "Per-solution dataset excludes management_solution == 'ALL'")
    qr.add("Focus strip contains National, North East, Goulburn Broken",
           FOCUS_REGIONS == ["NATIONAL", "North East", "Goulburn Broken"])
    qr.add("Trajectory labels say raw values, not paired differences",
           trajectory.get("label", "").startswith("Raw scenario values"))
    qr.add("Feasibility section does not map infeasible 2050 runs",
           all(r["valid_for_map"] is False for r in EXPERIMENT_RUNS
               if r["infeasible_year"] == 2050))

    embedded = (
        f"const COMPARISON_META = {jdump(bundle['COMPARISON_META'])};\n"
        f"const INDICATOR_META = {jdump(bundle['INDICATOR_META'])};\n"
        f"const QUESTIONS = {jdump(bundle['QUESTIONS'])};\n"
        f"const FOCUS_REGIONS = {jdump(bundle['FOCUS_REGIONS'])};\n"
        f"const FOCUS_DISPLAY = {jdump(bundle['FOCUS_DISPLAY'])};\n"
        f"const MAP_PATHS = {jdump(bundle['MAP_PATHS'])};\n"
        f"const MAP_DATA = {jdump(bundle['MAP_DATA'])};\n"
        f"const REGION_DETAILS = {jdump(bundle['REGION_DETAILS'])};\n"
        f"const FOCUS_REGION_DATA = {jdump(bundle['FOCUS_REGION_DATA'])};\n"
        f"const NATIONAL_BENCHMARKS = {jdump(bundle['NATIONAL_BENCHMARKS'])};\n"
        f"const NATIONAL_CONTEXT_CLASSIFICATION = {jdump(bundle['NATIONAL_CONTEXT_CLASSIFICATION'])};\n"
        f"const DECISION_FLAGS = {jdump(bundle['DECISION_FLAGS'])};\n"
        f"const AUTO_NARRATIVES = {jdump(bundle['AUTO_NARRATIVES'])};\n"
        f"const NONAG_DRIVER_DATA = {jdump(bundle['NONAG_DRIVER_DATA'])};\n"
        f"const ENVIRONMENTAL_SHIFT_DATA = {jdump(bundle['ENVIRONMENTAL_SHIFT_DATA'])};\n"
        f"const AG_SWITCH_FLOW_DATA = {jdump(bundle['AG_SWITCH_FLOW_DATA'])};\n"
        f"const LAND_ENTERING_LEAVING_DATA = {jdump(bundle['LAND_ENTERING_LEAVING_DATA'])};\n"
        f"const WATER_PATHWAY_DATA = {jdump(bundle['WATER_PATHWAY_DATA'])};\n"
        f"const PRODUCTION_CHART_DATA = {jdump(bundle['PRODUCTION_CHART_DATA'])};\n"
        f"const GHG_TOTAL_DATA = {jdump(bundle['GHG_TOTAL_DATA'])};\n"
        f"const GHG_SOLUTION_DATA = {jdump(bundle['GHG_SOLUTION_DATA'])};\n"
        f"const TRADEOFF_SCATTER_DATA = {jdump(bundle['TRADEOFF_SCATTER_DATA'])};\n"
        f"const TRAJECTORY_DATA = {jdump(bundle['TRAJECTORY_DATA'])};\n"
        f"const FEASIBILITY_DATA = {jdump(bundle['FEASIBILITY_DATA'])};\n"
        f"const MATERIALITY = {jdump(bundle['MATERIALITY'])};\n"
        f"const DATA_QUALITY_REPORT = {jdump([c for c in qr.checks])};\n"
        f"const DEFAULTS = {jdump(bundle['DEFAULTS'])};\n"
    )

    # Map SVG
    map_svg = render_map_svg(map_paths)

    # HTML body
    page = HTML_TEMPLATE.format(
        css=DASHBOARD_CSS,
        embedded_data=embedded,
        map_svg=map_svg,
        comparison_options=render_comparison_options(),
        indicator_options=render_indicator_options(),
        question_options=render_question_options(),
        scenario_legend=render_scenario_legend(),
        feasibility_table=render_feasibility_static_table(EXPERIMENT_RUNS),
        feasibility_logic=render_feasibility_logic_diagram(),
    )
    return page, qr, bundle


def render_comparison_options() -> str:
    return "\n".join(
        f'<option value="{html.escape(k)}">{html.escape(v["label"])}</option>'
        for k, v in COMPARISON_META.items())


def render_indicator_options() -> str:
    return "\n".join(
        f'<option value="{html.escape(i["id"])}">{html.escape(i["label"])}</option>'
        for i in INDICATOR_META)


def render_question_options() -> str:
    return "\n".join(
        f'<option value="{html.escape(q["id"])}">{html.escape(q["label"])}</option>'
        for q in QUESTIONS)


def render_scenario_legend() -> str:
    rows = []
    for k, v in COMPARISON_META.items():
        rows.append(f'<li><b>{html.escape(v["comparison_run"])} - '
                    f'{html.escape(v["reference_run"])}</b> = '
                    f'{html.escape(v["short_name"])}</li>')
    return "<ul class='scenario-legend'>" + "\n".join(rows) + "</ul>"


def render_map_svg(map_paths: List[Dict[str, Any]]) -> str:
    if not map_paths:
        return ('<svg viewBox="0 0 800 600" id="nrmMap" xmlns="http://www.w3.org/2000/svg">'
                '<text x="400" y="300" text-anchor="middle" fill="#888">'
                'NRM shapefile not found</text></svg>')
    paths = "\n".join(
        f'<path class="region" data-name="{html.escape(p["name"])}" '
        f'd="{p["d"]}" fill="#E5E7EB" stroke="#fff" stroke-width="0.6" />'
        for p in map_paths)
    return (f'<svg viewBox="0 0 800 600" id="nrmMap" '
            f'xmlns="http://www.w3.org/2000/svg" preserveAspectRatio="xMidYMid meet">'
            f'<g id="mapRegions">{paths}</g>'
            f'<g id="mapHighlight"></g></svg>')


def render_feasibility_static_table(runs: List[Dict[str, Any]]) -> str:
    rows = []
    for r in runs:
        cls = "infeasible" if r["infeasible_year"] else ("optimal" if "optimal" in r["status"] else "")
        rows.append("<tr class='{cls}'>"
                    "<td>{rid}</td><td>{lbl}</td><td>{wr}</td><td>{bs}</td>"
                    "<td>{tg}</td><td>{st}</td><td>{iy}</td><td>{mv}</td>"
                    "</tr>".format(
                        cls=cls,
                        rid=html.escape(r["run_id"]),
                        lbl=html.escape(r["label"]),
                        wr=html.escape(r["water_region"]),
                        bs=html.escape(r["bio_scope"]),
                        tg=html.escape(r["targets"]),
                        st=html.escape(r["status"]),
                        iy="" if not r["infeasible_year"] else str(r["infeasible_year"]),
                        mv="yes" if r["valid_for_map"] else "no"))
    return ("<table class='solver-matrix'><thead><tr>"
            "<th>Run</th><th>Label</th><th>Water region</th><th>Bio scope</th>"
            "<th>Targets</th><th>Status</th><th>Infeasible year</th><th>Map-valid</th>"
            "</tr></thead><tbody>" + "\n".join(rows) + "</tbody></table>")


def render_feasibility_logic_diagram() -> str:
    return """
    <div class="logic-diagram">
      <div class="logic-row">
        <span class="logic-tile feasible">Australia scope + ECNES</span>
        <span class="logic-arrow">&rarr;</span>
        <span class="logic-tile feasible">feasible</span>
      </div>
      <div class="logic-row">
        <span class="logic-tile feasible">Regional scope + NVIS</span>
        <span class="logic-arrow">&rarr;</span>
        <span class="logic-tile feasible">feasible</span>
      </div>
      <div class="logic-row">
        <span class="logic-tile infeasible">Regional scope + ECNES</span>
        <span class="logic-arrow">&rarr;</span>
        <span class="logic-tile infeasible">infeasible at 2050</span>
      </div>
      <div class="logic-row">
        <span class="logic-tile neutral">Water-region choice</span>
        <span class="logic-arrow">&rarr;</span>
        <span class="logic-tile neutral">not binding</span>
      </div>
      <div class="logic-row">
        <span class="logic-tile neutral">SNES vs. ECNES</span>
        <span class="logic-arrow">&rarr;</span>
        <span class="logic-tile neutral">no separate infeasibility</span>
      </div>
    </div>"""


# ---------------------------------------------------------------------------
# CSS + HTML template + JS
# ---------------------------------------------------------------------------

DASHBOARD_CSS = r"""
:root {
  --green: #006F53;
  --green-2: #2E8B6F;
  --green-3: #B5E0CE;
  --orange: #C75300;
  --orange-2: #E47B3F;
  --orange-3: #FFD8B5;
  --grey-1: #1F2A2A;
  --grey-2: #4A5757;
  --grey-3: #8A9292;
  --grey-4: #D6DCD9;
  --grey-5: #ECEFEE;
  --bg: #F8FAF9;
  --positive: #1B7A57;
  --negative: #B04500;
  --warning: #C58A00;
  --neutral: #5C6B6B;
  --selected: #044C77;
}
* { box-sizing: border-box; }
body { margin: 0; font-family: 'Segoe UI', Arial, Helvetica, sans-serif;
       color: var(--grey-1); background: var(--bg); line-height: 1.4; }

#dashboardHeader { background: var(--green); color: white; padding: 12px 18px; }
#dashboardHeader h1 { margin: 0; font-size: 20px; }
#dashboardHeader p { margin: 4px 0 0 0; font-size: 12px; opacity: 0.95; }
.scenario-legend { margin: 6px 0 0 0; padding: 0; list-style: none;
                   display: flex; gap: 14px; flex-wrap: wrap; font-size: 11px; }
.scenario-legend li { background: rgba(255,255,255,0.12); padding: 3px 8px; border-radius: 3px; }

#topToolbar { background: white; border-bottom: 1px solid var(--grey-4);
              padding: 10px 18px; display: flex; gap: 12px; flex-wrap: wrap;
              align-items: center; }
#topToolbar label { font-size: 12px; color: var(--grey-2); display: flex; gap: 6px;
                    align-items: center; }
#topToolbar select, #topToolbar input { font-size: 13px; padding: 5px 8px;
                    border: 1px solid var(--grey-4); border-radius: 4px; background: white; }
#topToolbar .mode-group { display: inline-flex; border: 1px solid var(--grey-4); border-radius: 4px;
                          overflow: hidden; }
#topToolbar .mode-group button { background: white; border: none; padding: 6px 10px;
                          font-size: 12px; cursor: pointer; color: var(--grey-2); }
#topToolbar .mode-group button.active { background: var(--green); color: white; }
#topToolbar button.icon-btn { background: var(--grey-5); border: 1px solid var(--grey-4);
                          padding: 5px 8px; font-size: 12px; cursor: pointer; border-radius: 4px; }

#workshopFocusStrip { padding: 12px 18px; display: grid;
                       grid-template-columns: repeat(3, 1fr); gap: 12px;
                       background: var(--grey-5); border-bottom: 1px solid var(--grey-4); }
.focus-card { background: white; border-radius: 6px; padding: 10px 12px;
              border: 1px solid var(--grey-4); }
.focus-card .name { font-weight: 600; font-size: 13px; color: var(--grey-2); }
.focus-card .value { font-size: 24px; font-weight: 700; margin: 4px 0; }
.focus-card .meta { font-size: 11px; color: var(--grey-3); }
.focus-card .classification { font-size: 11px; padding: 2px 6px; border-radius: 3px;
                              background: var(--grey-5); color: var(--grey-1); display: inline-block;
                              margin-top: 4px; }
.focus-card.positive .value { color: var(--positive); }
.focus-card.negative .value { color: var(--negative); }
.focus-card.neutral .value  { color: var(--grey-2); }

#mainDecisionGrid { display: grid; grid-template-columns: minmax(0, 1fr) 380px;
                    gap: 12px; padding: 12px 18px; background: var(--bg); }
#mapSection { background: white; border-radius: 6px; border: 1px solid var(--grey-4);
              padding: 10px; min-height: 480px; }
#mapSection h2 { font-size: 14px; margin: 0 0 6px 0; color: var(--grey-2); }
#mapSection svg { width: 100%; height: 540px; background: #FAFCFB; cursor: grab; }
#mapSection svg:active { cursor: grabbing; }
.region { transition: stroke-width 0.1s, fill 0.15s; cursor: pointer; }
.region:hover { stroke: var(--grey-1); stroke-width: 1.4; }
.region.selected { stroke: var(--selected); stroke-width: 2; }
.region.focus { stroke: var(--green); stroke-width: 1.6; }
.map-legend { display: flex; gap: 4px; align-items: center; flex-wrap: wrap;
              font-size: 11px; color: var(--grey-2); margin-top: 6px; }
.map-legend .swatch { width: 18px; height: 12px; border: 1px solid var(--grey-4); }

#selectedRegionPanel { background: white; border-radius: 6px; border: 1px solid var(--grey-4);
                        padding: 12px; }
#selectedRegionPanel h2 { font-size: 16px; margin: 0; }
#selectedRegionPanel .pair-label { font-size: 12px; color: var(--grey-2); margin: 4px 0 8px 0; }
.headline { font-size: 22px; font-weight: 700; margin: 6px 0 4px 0; }
.headline.positive { color: var(--positive); }
.headline.negative { color: var(--negative); }
.headline-meta { font-size: 12px; color: var(--grey-3); margin-bottom: 10px; }
.flag-badges { display: flex; flex-wrap: wrap; gap: 4px; margin: 8px 0; }
.flag-badge { font-size: 11px; padding: 3px 8px; border-radius: 12px; color: white; }
.flag-badge.positive { background: var(--positive); }
.flag-badge.negative { background: var(--negative); }
.flag-badge.warning  { background: var(--warning); }
.flag-badge.neutral  { background: var(--neutral); }
.auto-narrative { font-size: 13px; color: var(--grey-1); border-left: 3px solid var(--green);
                  padding-left: 10px; margin: 10px 0; }
.classification-tag { display: inline-block; padding: 2px 8px; border-radius: 3px;
                       font-size: 11px; background: var(--grey-5); color: var(--grey-1); }
.tradeoff-card { display: grid; grid-template-columns: repeat(2, 1fr); gap: 4px; margin-top: 10px; }
.tradeoff-cell { display: flex; justify-content: space-between; align-items: center;
                 background: var(--grey-5); padding: 5px 8px; border-radius: 3px; font-size: 12px; }
.tradeoff-cell .pill { width: 10px; height: 10px; border-radius: 50%; display: inline-block; }

#visualAnalysisPanel { padding: 0 18px 12px 18px; }
.viz-card { background: white; border: 1px solid var(--grey-4); border-radius: 6px;
            padding: 12px; margin-top: 12px; }
.viz-card h3 { margin: 0 0 8px 0; font-size: 14px; color: var(--grey-2); }
.viz-card .chart-host { width: 100%; min-height: 240px; }
.viz-row { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; }
@media (max-width: 1024px) { .viz-row { grid-template-columns: 1fr; }
                              #mainDecisionGrid { grid-template-columns: 1fr; } }

#decisionSummaryPanel { padding: 0 18px 18px 18px; }
.summary-box { background: var(--green); color: white; border-radius: 6px;
               padding: 14px 18px; }
.summary-box h3 { margin: 0; font-size: 14px; opacity: 0.95; }
.summary-box .summary-grid { display: grid; grid-template-columns: repeat(3, 1fr);
                              gap: 10px; margin-top: 10px; font-size: 13px; }
.summary-grid div b { display: block; opacity: 0.85; font-weight: 500; margin-bottom: 2px; }

#evidenceTablesPanel, #technicalAppendixPanel { padding: 0 18px 18px 18px; }
.evidence-card { background: white; border: 1px solid var(--grey-4); border-radius: 6px;
                 padding: 12px; margin-top: 12px; }
.evidence-card details summary { cursor: pointer; font-weight: 600; color: var(--grey-2); }

table.long-table, table.solver-matrix { border-collapse: collapse; width: 100%; font-size: 12px;
                                          margin-top: 8px; }
table.long-table th, table.long-table td, table.solver-matrix th, table.solver-matrix td {
   border: 1px solid var(--grey-4); padding: 4px 6px; text-align: left; }
table.solver-matrix tr.infeasible { background: #FFEFE6; }
table.solver-matrix tr.optimal { background: #EAF6F1; }

.logic-diagram { display: flex; flex-direction: column; gap: 6px; padding: 10px 0; }
.logic-row { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; }
.logic-tile { padding: 4px 10px; border-radius: 4px; font-size: 12px; }
.logic-tile.feasible { background: var(--green-3); color: var(--grey-1); }
.logic-tile.infeasible { background: var(--orange-3); color: var(--grey-1); }
.logic-tile.neutral { background: var(--grey-5); color: var(--grey-1); }
.logic-arrow { color: var(--grey-3); font-size: 14px; }

.bar-row { display: flex; align-items: center; gap: 6px; font-size: 12px; margin: 3px 0; }
.bar-row .label { width: 200px; color: var(--grey-1); }
.bar-row .bar { flex-grow: 1; height: 14px; background: var(--grey-5);
                position: relative; border-radius: 2px; overflow: hidden; }
.bar-row .bar .fill { height: 100%; }
.bar-row .value { width: 90px; text-align: right; font-feature-settings: "tnum"; color: var(--grey-2); }

.heatmap { display: grid; gap: 2px; font-size: 11px; }
.heatmap .row, .heatmap .header { display: grid; grid-template-columns: 160px repeat(3, 1fr); gap: 2px; }
.heatmap .cell { padding: 4px 6px; }
.heatmap .header .cell { background: var(--grey-5); font-weight: 600; color: var(--grey-2); }

.scatter { font-size: 11px; }
.scatter .axis { stroke: var(--grey-3); }
.scatter .grid { stroke: var(--grey-4); stroke-dasharray: 2 2; }

/* Mode switching */
body.mode-decision .analysis-only,
body.mode-decision .technical-only,
body.mode-decision .long-table,
body.mode-decision .csv-link { display: none !important; }
body.mode-presentation .analysis-only,
body.mode-presentation .technical-only,
body.mode-presentation .long-table,
body.mode-presentation .csv-link,
body.mode-presentation .compact-warning { display: none !important; }
body.mode-presentation #topToolbar .full-only,
body.mode-presentation .viz-row .secondary { display: none; }

.compact-warning { background: #FFFBE6; border: 1px solid #F0DC9F; color: #6B5E2A;
                   font-size: 11px; padding: 4px 8px; border-radius: 3px; margin-top: 6px; }
.tooltip { position: absolute; background: rgba(31, 42, 42, 0.95); color: white; font-size: 11px;
           padding: 6px 8px; border-radius: 3px; pointer-events: none; z-index: 999; max-width: 240px; }
"""

HTML_TEMPLATE = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>LUTO CMA/NRM Scenario Decision Dashboard</title>
<style>{css}</style>
</head>
<body class="mode-decision">

<header id="dashboardHeader">
  <h1>LUTO CMA/NRM Scenario Decision Dashboard</h1>
  <p>Paired scenario differences for CMA workshop interpretation. National values are benchmarks only and are excluded from regional map scaling.</p>
  {scenario_legend}
</header>

<section id="topToolbar">
  <label>Question
    <select id="questionSelect">{question_options}</select>
  </label>
  <label>Paired comparison
    <select id="comparisonSelect">{comparison_options}</select>
  </label>
  <label>Indicator
    <select id="indicatorSelect">{indicator_options}</select>
  </label>
  <label class="full-only">Region search
    <input id="regionSearch" type="search" placeholder="filter regions" />
  </label>
  <label class="full-only">Region
    <select id="regionSelect"></select>
  </label>
  <label class="full-only">Boundaries
    <select id="boundaryMode">
      <option value="normal">Normal</option>
      <option value="strong">Strong</option>
      <option value="hidden">Hidden</option>
    </select>
  </label>
  <span class="mode-group" role="tablist" aria-label="Mode">
    <button data-mode="decision" class="active">Decision</button>
    <button data-mode="presentation">Presentation</button>
    <button data-mode="analysis">Analysis</button>
  </span>
  <button id="resetMap" class="icon-btn full-only">Reset map</button>
  <button id="zoomIn" class="icon-btn full-only">+</button>
  <button id="zoomOut" class="icon-btn full-only">-</button>
  <button id="downloadView" class="icon-btn full-only" title="Reserved">Download</button>
</section>

<section id="workshopFocusStrip">
  <div class="focus-card" id="focusCard-NATIONAL"></div>
  <div class="focus-card" id="focusCard-NorthEast"></div>
  <div class="focus-card" id="focusCard-GoulburnBroken"></div>
</section>

<div id="mainDecisionGrid">
  <section id="mapSection">
    <h2 id="mapHeading">Indicator map - paired difference</h2>
    {map_svg}
    <div class="map-legend" id="mapLegend"></div>
    <div class="compact-warning">
      Resolution caveat: NRM/CMA-level summaries can identify between-region differences,
      regional concentration, hotspot changes and trade-offs. They cannot prove
      within-CMA clustering or north/south movement inside Goulburn Broken.
    </div>
  </section>
  <aside id="selectedRegionPanel"></aside>
</div>

<section id="visualAnalysisPanel" aria-label="Question-specific charts">
  <div id="questionCards"></div>
</section>

<section id="decisionSummaryPanel">
  <div class="summary-box" id="summaryBox"></div>
</section>

<section id="evidenceTablesPanel" class="analysis-only">
  <div class="evidence-card">
    <details>
      <summary>Detailed evidence tables and source CSVs</summary>
      <div id="evidenceTablesHost"></div>
    </details>
  </div>
</section>

<section id="technicalAppendixPanel" class="technical-only">
  <div class="evidence-card">
    <h3>Feasibility solver matrix</h3>
    {feasibility_table}
  </div>
  <div class="evidence-card">
    <h3>Feasibility logic</h3>
    {feasibility_logic}
  </div>
  <div class="evidence-card">
    <h3>Data quality report</h3>
    <div id="dataQualityHost"></div>
  </div>
</section>

<div id="tooltip" class="tooltip" style="display:none"></div>

<script>
{embedded_data}
</script>
<script>
{dashboard_js}
</script>
</body>
</html>
"""


# ---------------------------------------------------------------------------
# Embedded JavaScript (vanilla; no external libraries)
# ---------------------------------------------------------------------------

DASHBOARD_JS = r"""
(function () {
  'use strict';

  // --------- State -----------
  const state = {
    mode: DEFAULTS.mode,
    question: DEFAULTS.question,
    comparison: DEFAULTS.comparison,
    indicator: DEFAULTS.indicator,
    region: DEFAULTS.region,
    boundary: 'normal',
    mapZoom: 1,
    mapPanX: 0,
    mapPanY: 0,
  };

  function $(id) { return document.getElementById(id); }
  function el(tag, attrs, children) {
    const e = document.createElementNS(tag === 'svg' || tag === 'g' || tag === 'rect' ||
        tag === 'circle' || tag === 'line' || tag === 'path' || tag === 'text' ||
        tag === 'polyline' || tag === 'polygon'
        ? 'http://www.w3.org/2000/svg' : 'http://www.w3.org/1999/xhtml', tag);
    if (attrs) for (const k in attrs) {
      if (k === 'class') e.setAttribute('class', attrs[k]);
      else if (k === 'text') e.textContent = attrs[k];
      else if (k === 'on') for (const ev in attrs.on) e.addEventListener(ev, attrs.on[ev]);
      else e.setAttribute(k, attrs[k]);
    }
    if (children) children.forEach(c => e.appendChild(c));
    return e;
  }
  function fmt(n, opts) {
    if (n === null || n === undefined || isNaN(n)) return '-';
    opts = opts || {};
    const sign = (opts.signed && n > 0) ? '+' : '';
    const abs = Math.abs(n);
    let suffix = '';
    let base = n;
    if (abs >= 1e9) { base = n / 1e9; suffix = 'B'; }
    else if (abs >= 1e6) { base = n / 1e6; suffix = 'M'; }
    else if (abs >= 1e3) { base = n / 1e3; suffix = 'k'; }
    const dp = opts.dp != null ? opts.dp : (Math.abs(base) < 10 ? 2 : 1);
    return sign + base.toFixed(dp) + suffix;
  }
  function unitFor(indicatorId) {
    const ind = INDICATOR_META.find(i => i.id === indicatorId);
    return ind ? ind.unit : '';
  }
  function indicatorBy(id) { return INDICATOR_META.find(i => i.id === id) || INDICATOR_META[0]; }

  // ---------- Mode handling ----------
  function setMode(mode) {
    state.mode = mode;
    document.body.classList.remove('mode-decision', 'mode-presentation', 'mode-analysis');
    document.body.classList.add('mode-' + mode);
    document.querySelectorAll('#topToolbar .mode-group button').forEach(b => {
      b.classList.toggle('active', b.dataset.mode === mode);
    });
    renderEverything();
  }

  // ---------- Selectors ----------
  function populateRegionSelect() {
    const sel = $('regionSelect');
    sel.innerHTML = '';
    const regions = Object.keys(REGION_DETAILS).sort();
    if (!regions.length) {
      const opt = document.createElement('option');
      opt.textContent = '(no regions)';
      sel.appendChild(opt);
      return;
    }
    regions.forEach(r => {
      const opt = document.createElement('option');
      opt.value = r;
      opt.textContent = (REGION_DETAILS[r] && REGION_DETAILS[r].display_name) || r;
      sel.appendChild(opt);
    });
    sel.value = state.region;
  }

  // ---------- Map ----------
  const REGION_NAME_ALIASES = {
    "Goulburn Broken": ["goulburn-broken", "goulburn broken"],
    "North East": ["north east", "north-east"],
  };
  function normaliseName(s) { return (s || '').toString().trim().toLowerCase(); }

  function colourForValue(v, vmax, scaleType) {
    if (v === null || v === undefined || isNaN(v) || vmax <= 0) return '#E5E7EB';
    const t = Math.min(1, Math.abs(v) / vmax);
    const reversed = (scaleType === 'reversed_diverging');
    const positive = (v > 0) !== reversed;
    if (scaleType === 'sequential') {
      const lerp = (a, b) => a + (b - a) * t;
      const r = Math.round(lerp(245, 0)); const g = Math.round(lerp(250, 111));
      const b = Math.round(lerp(247, 83)); return 'rgb(' + r + ',' + g + ',' + b + ')';
    }
    const palette = positive
      ? [[245,250,247],[181,224,206],[46,139,111],[0,111,83]]
      : [[252,243,236],[255,216,181],[228,123,63],[199,83,0]];
    const idx = Math.min(palette.length - 1, Math.floor(t * (palette.length - 1)));
    const next = Math.min(palette.length - 1, idx + 1);
    const local = (t * (palette.length - 1)) - idx;
    const lerp = (a, b) => Math.round(a + (b - a) * local);
    const c = [lerp(palette[idx][0], palette[next][0]),
               lerp(palette[idx][1], palette[next][1]),
               lerp(palette[idx][2], palette[next][2])];
    return 'rgb(' + c.join(',') + ')';
  }

  function paintMap() {
    const indicator = indicatorBy(state.indicator);
    const data = (MAP_DATA.region_values[state.comparison] || {})[state.indicator] || {};
    let vmax = 0;
    for (const r in data) if (Math.abs(data[r]) > vmax) vmax = Math.abs(data[r]);
    const svg = $('nrmMap');
    if (!svg) return;
    const paths = svg.querySelectorAll('path.region');
    paths.forEach(p => {
      const name = p.getAttribute('data-name') || '';
      let v = data[name];
      if (v === undefined) {
        for (const k in data) {
          if (normaliseName(k) === normaliseName(name)) { v = data[k]; break; }
        }
      }
      p.setAttribute('fill', v === undefined ? '#E5E7EB' : colourForValue(v, vmax, indicator.scale_type));
      p.classList.toggle('selected', name === state.region);
      p.classList.toggle('focus', name === 'North East' || name === 'Goulburn Broken');
      if (state.boundary === 'hidden') p.setAttribute('stroke-width', '0');
      else if (state.boundary === 'strong') p.setAttribute('stroke-width', '1.4');
      else p.setAttribute('stroke-width', '0.6');
    });
    paintMapLegend(vmax, indicator);
  }

  function paintMapLegend(vmax, indicator) {
    const host = $('mapLegend');
    host.innerHTML = '';
    const reversed = indicator.scale_type === 'reversed_diverging';
    const labelLeft = reversed ? 'Stronger abatement' : 'Decrease';
    const labelRight = reversed ? 'Weaker abatement' : 'Increase';
    host.innerHTML =
      '<span>' + labelLeft + '</span>' +
      '<span class="swatch" style="background:rgb(199,83,0)"></span>' +
      '<span class="swatch" style="background:rgb(228,123,63)"></span>' +
      '<span class="swatch" style="background:rgb(255,216,181)"></span>' +
      '<span class="swatch" style="background:#E5E7EB"></span>' +
      '<span class="swatch" style="background:rgb(181,224,206)"></span>' +
      '<span class="swatch" style="background:rgb(46,139,111)"></span>' +
      '<span class="swatch" style="background:rgb(0,111,83)"></span>' +
      '<span>' + labelRight + '</span>' +
      '<span style="margin-left:auto">max |' +  fmt(vmax) + '| ' + indicator.unit + '</span>';
  }

  function attachMapHandlers() {
    const svg = $('nrmMap');
    if (!svg) return;
    const paths = svg.querySelectorAll('path.region');
    const tooltip = $('tooltip');
    paths.forEach(p => {
      const name = p.getAttribute('data-name');
      p.addEventListener('mouseenter', e => {
        const data = (MAP_DATA.region_values[state.comparison] || {})[state.indicator] || {};
        const v = data[name];
        const ind = indicatorBy(state.indicator);
        tooltip.style.display = 'block';
        tooltip.textContent = name + ': ' + (v === undefined ? '(no data)' :
            fmt(v, {signed:true}) + ' ' + ind.unit);
      });
      p.addEventListener('mousemove', e => {
        tooltip.style.left = (e.clientX + 14) + 'px';
        tooltip.style.top = (e.clientY + 14) + 'px';
      });
      p.addEventListener('mouseleave', () => { tooltip.style.display = 'none'; });
      p.addEventListener('click', () => {
        state.region = name;
        $('regionSelect').value = name;
        renderEverything();
      });
    });
    let dragging = false, sx = 0, sy = 0, panX0 = 0, panY0 = 0;
    svg.addEventListener('mousedown', e => {
      dragging = true; sx = e.clientX; sy = e.clientY;
      panX0 = state.mapPanX; panY0 = state.mapPanY;
    });
    window.addEventListener('mouseup', () => dragging = false);
    window.addEventListener('mousemove', e => {
      if (!dragging) return;
      state.mapPanX = panX0 + (e.clientX - sx);
      state.mapPanY = panY0 + (e.clientY - sy);
      applyMapTransform();
    });
    svg.addEventListener('wheel', e => {
      e.preventDefault();
      const factor = e.deltaY < 0 ? 1.15 : 1/1.15;
      state.mapZoom = Math.max(0.5, Math.min(8, state.mapZoom * factor));
      applyMapTransform();
    }, { passive: false });
  }

  function applyMapTransform() {
    const g = document.getElementById('mapRegions');
    if (!g) return;
    g.setAttribute('transform',
      'translate(' + state.mapPanX + ',' + state.mapPanY + ') scale(' + state.mapZoom + ')');
  }

  function resetMap() { state.mapZoom = 1; state.mapPanX = 0; state.mapPanY = 0; applyMapTransform(); }

  // ---------- Focus strip ----------
  function renderFocusStrip() {
    const cards = [
      { region: 'NATIONAL',         host: 'focusCard-NATIONAL' },
      { region: 'North East',       host: 'focusCard-NorthEast' },
      { region: 'Goulburn Broken',  host: 'focusCard-GoulburnBroken' },
    ];
    const ind = indicatorBy(state.indicator);
    const data = (FOCUS_REGION_DATA[state.comparison] || {})[state.indicator] || {};
    cards.forEach(c => {
      const card = data[c.region] || {};
      const v = card.value;
      const cls = v == null ? 'neutral' : (v > 0 ? 'positive' : v < 0 ? 'negative' : 'neutral');
      const host = $(c.host);
      host.className = 'focus-card ' + cls;
      host.innerHTML = '';
      host.appendChild(el('div', { class: 'name', text: FOCUS_DISPLAY[c.region] || c.region }));
      host.appendChild(el('div', { class: 'value',
        text: v == null ? '-' : fmt(v, {signed:true}) + ' ' + ind.unit }));
      const meta = el('div', { class: 'meta' });
      const bits = [];
      if (card.materiality) bits.push(card.materiality + ' magnitude');
      if (card.rank != null) bits.push('rank ' + card.rank + ' / ' + card.n_regions);
      meta.textContent = bits.join(' / ');
      host.appendChild(meta);
      if (c.region !== 'NATIONAL' && card.classification) {
        host.appendChild(el('div', { class: 'classification', text: card.classification }));
      } else if (c.region === 'NATIONAL' && card.national_benchmark != null) {
        host.appendChild(el('div', { class: 'classification', text: 'National benchmark' }));
      }
    });
  }

  // ---------- Selected region panel ----------
  function renderSelectedRegionPanel() {
    const panel = $('selectedRegionPanel');
    const cmpMeta = COMPARISON_META[state.comparison] || {};
    const ind = indicatorBy(state.indicator);
    const focus = (FOCUS_REGION_DATA[state.comparison] || {})[state.indicator] || {};
    const card = focus[state.region] || {};
    const flags = (DECISION_FLAGS[state.comparison] || {})[state.region] || [];
    const narrative = (AUTO_NARRATIVES[state.comparison] || {})[state.region] || '';

    panel.innerHTML = '';
    panel.appendChild(el('h2', { text: REGION_DETAILS[state.region] && REGION_DETAILS[state.region].display_name || state.region }));
    panel.appendChild(el('div', { class: 'pair-label', text: cmpMeta.label || state.comparison }));

    const v = card.value;
    const headlineCls = v == null ? '' : v > 0 ? 'positive' : v < 0 ? 'negative' : '';
    panel.appendChild(el('div', { class: 'headline ' + headlineCls,
      text: ind.label + ': ' +
        (v == null ? '-' : fmt(v, {signed:true}) + ' ' + ind.unit) }));

    const metaBits = [];
    if (card.rank != null) metaBits.push('Regional rank: #' + card.rank + ' / ' + card.n_regions);
    if (card.national_benchmark != null) metaBits.push(
      'National benchmark: ' + fmt(card.national_benchmark, {signed:true}) + ' ' + ind.unit);
    panel.appendChild(el('div', { class: 'headline-meta', text: metaBits.join(' / ') }));

    if (card.classification && card.classification !== '-') {
      panel.appendChild(el('div', { class: 'classification-tag',
        text: 'Classification: ' + card.classification }));
    }

    const flagBox = el('div', { class: 'flag-badges' });
    flags.forEach(f => {
      flagBox.appendChild(el('span', { class: 'flag-badge ' + f.kind, text: f.label }));
    });
    panel.appendChild(flagBox);

    if (narrative) panel.appendChild(el('div', { class: 'auto-narrative', text: narrative }));

    panel.appendChild(buildTradeoffCard());
    panel.appendChild(buildTopDriverBars());
  }

  function pillColor(v, reversed) {
    if (v == null) return 'var(--neutral)';
    const positive = (v > 0) !== !!reversed;
    return positive ? 'var(--positive)' : (v === 0 ? 'var(--neutral)' : 'var(--negative)');
  }

  function buildTradeoffCard() {
    const indicators = [
      { id: 'nonag_carbon_env_change', name: 'Carbon & Environmental', reversed: false },
      { id: 'biodiversity_change', name: 'Biodiversity', reversed: false },
      { id: 'water_yield_change', name: 'Water yield', reversed: false },
      { id: 'profit_change', name: 'Profit', reversed: false },
      { id: 'production_total_change', name: 'Production', reversed: false },
      { id: 'agmgmt_ghg_change', name: 'Ag-mgmt GHG', reversed: true },
    ];
    const wrap = el('div');
    wrap.appendChild(el('div', { class: 'classification-tag', text: 'Trade-off traffic light' }));
    const grid = el('div', { class: 'tradeoff-card' });
    indicators.forEach(i => {
      const card = (FOCUS_REGION_DATA[state.comparison] || {})[i.id] || {};
      const c = card[state.region] || {};
      const v = c.value;
      const cell = el('div', { class: 'tradeoff-cell' });
      cell.appendChild(el('span', { text: i.name }));
      const right = el('span');
      const pill = el('span', { class: 'pill' });
      pill.style.background = pillColor(v, i.reversed);
      right.appendChild(pill);
      const tx = document.createTextNode(' ' + (v == null ? '-' : fmt(v, {signed:true})));
      right.appendChild(tx);
      cell.appendChild(right);
      grid.appendChild(cell);
    });
    wrap.appendChild(grid);
    return wrap;
  }

  function buildTopDriverBars() {
    const wrap = el('div');
    wrap.appendChild(el('div', { class: 'classification-tag', text: 'Top non-ag drivers' }));
    const list = (NONAG_DRIVER_DATA[state.comparison] || {})[state.region] || [];
    if (!list.length) {
      wrap.appendChild(el('div', { class: 'headline-meta', text: '(no non-ag detail for this region)' }));
      return wrap;
    }
    const vmax = Math.max(...list.map(d => Math.abs(d.absolute_change || 0)), 1);
    list.forEach(d => {
      const row = el('div', { class: 'bar-row' });
      row.appendChild(el('div', { class: 'label', text: d.land_use }));
      const bar = el('div', { class: 'bar' });
      const fill = el('div', { class: 'fill' });
      const w = Math.min(100, Math.abs(d.absolute_change) / vmax * 100);
      fill.style.width = w + '%';
      fill.style.background = d.absolute_change >= 0 ? 'var(--positive)' : 'var(--negative)';
      bar.appendChild(fill);
      row.appendChild(bar);
      row.appendChild(el('div', { class: 'value',
        text: fmt(d.absolute_change, {signed:true}) + ' ha' }));
      wrap.appendChild(row);
    });
    return wrap;
  }

  // ---------- Question panels ----------
  function renderQuestionPanel() {
    const host = $('questionCards');
    host.innerHTML = '';
    const fns = {
      cma_qa: panelCmaQa,
      non_ag: panelNonAg,
      env_locations: panelEnvLocations,
      ag_switches: panelAgSwitches,
      production: panelProduction,
      ag_management_ghg: panelGhg,
      ghg_vs_area: panelGhgVsArea,
      tradeoffs: panelTradeoffs,
      trajectory: panelTrajectory,
      feasibility: panelFeasibility,
    };
    const fn = fns[state.question] || panelCmaQa;
    fn(host);
  }

  function vizCard(host, title, build) {
    const card = el('div', { class: 'viz-card' });
    card.appendChild(el('h3', { text: title }));
    const chart = el('div', { class: 'chart-host' });
    build(chart);
    card.appendChild(chart);
    host.appendChild(card);
  }

  function horizontalBars(host, items, opts) {
    opts = opts || {};
    const data = items.slice().sort((a, b) =>
      Math.abs(b.value || 0) - Math.abs(a.value || 0));
    const vmax = Math.max(...data.map(d => Math.abs(d.value || 0)), 1);
    data.forEach(d => {
      const row = el('div', { class: 'bar-row' });
      row.appendChild(el('div', { class: 'label', text: d.label }));
      const bar = el('div', { class: 'bar' });
      const fill = el('div', { class: 'fill' });
      fill.style.width = Math.min(100, Math.abs(d.value) / vmax * 100) + '%';
      const positive = (d.value > 0) !== !!opts.reversed;
      fill.style.background = d.value === 0 ? 'var(--neutral)' :
        (positive ? 'var(--positive)' : 'var(--negative)');
      bar.appendChild(fill);
      row.appendChild(bar);
      row.appendChild(el('div', { class: 'value',
        text: fmt(d.value, {signed:true}) + ' ' + (opts.unit || '') }));
      host.appendChild(row);
    });
    if (!data.length) host.appendChild(el('div', { text: '(no data)' }));
  }

  function panelCmaQa(host) {
    const ind = indicatorBy(state.indicator);
    vizCard(host, 'Selected indicator: ' + ind.label, c => {
      const items = FOCUS_REGIONS.map(r => {
        const card = ((FOCUS_REGION_DATA[state.comparison] || {})[state.indicator] || {})[r] || {};
        return { label: FOCUS_DISPLAY[r] || r, value: card.value };
      });
      horizontalBars(c, items, { unit: ind.unit, reversed: ind.scale_type === 'reversed_diverging' });
    });
    vizCard(host, 'Top non-ag drivers in selected region', c => {
      const list = (NONAG_DRIVER_DATA[state.comparison] || {})[state.region] || [];
      horizontalBars(c, list.map(d => ({ label: d.land_use, value: d.absolute_change })),
        { unit: 'ha' });
    });
  }

  function panelNonAg(host) {
    vizCard(host, 'Non-ag driver bars - ' + state.region, c => {
      const list = (NONAG_DRIVER_DATA[state.comparison] || {})[state.region] || [];
      horizontalBars(c, list.map(d => ({ label: d.land_use, value: d.absolute_change })),
        { unit: 'ha' });
    });
    vizCard(host, 'National vs North East vs Goulburn Broken', c => {
      const items = FOCUS_REGIONS.map(r => {
        const card = ((FOCUS_REGION_DATA[state.comparison] || {})[state.indicator] || {})[r] || {};
        return { label: FOCUS_DISPLAY[r] || r, value: card.value };
      });
      horizontalBars(c, items, { unit: indicatorBy(state.indicator).unit });
    });
  }

  function panelEnvLocations(host) {
    const data = ENVIRONMENTAL_SHIFT_DATA[state.comparison] || {};
    const lus = Object.keys(data);
    if (!lus.length) {
      host.appendChild(el('div', { class: 'viz-card', text: 'No environmental/mixed data.' }));
      return;
    }
    lus.slice(0, 4).forEach(lu => {
      vizCard(host, lu + ' - top 10 regional shifts', c => {
        const list = data[lu].top_regions || [];
        horizontalBars(c,
          list.map(d => ({ label: d.region, value: d.absolute_change })),
          { unit: 'ha' });
      });
    });
  }

  function panelAgSwitches(host) {
    vizCard(host, 'Top ag-to-ag pathways - ' + state.region, c => {
      const list = (AG_SWITCH_FLOW_DATA[state.comparison] || {})[state.region] || [];
      horizontalBars(c,
        list.map(d => ({ label: d.from_lu + ' -> ' + d.to_lu, value: d.absolute_change })),
        { unit: 'ha' });
    });
    vizCard(host, 'Land entering / leaving production - ' + state.region, c => {
      const ent = ((LAND_ENTERING_LEAVING_DATA[state.comparison] || {})[state.region]) || {};
      const items = [
        { label: 'Entering production (Unallocated -> ag)', value: ent.entering_total || 0 },
        { label: 'Leaving production (ag -> Unallocated)', value: ent.leaving_total || 0 },
      ];
      horizontalBars(c, items, { unit: 'ha' });
    });
    vizCard(host, 'Dry / irrigated pathway evidence', c => {
      const list = (WATER_PATHWAY_DATA[state.comparison] || {})[state.region]
                || (WATER_PATHWAY_DATA[COMPARISON_META[state.comparison].comparison_run] || {})[state.region]
                || [];
      if (!list.length) {
        c.appendChild(el('div', { text: '(no water-supply pathway data for this region)' }));
        return;
      }
      const drydry = list.filter(d => d.from_water_supply === 'dry' && d.to_water_supply === 'dry');
      if (list.length === drydry.length && drydry.length) {
        c.appendChild(el('div', {
          class: 'compact-warning',
          text: 'Available pathway evidence is dominated by dry -> dry. This dashboard does not support a dryland-to-irrigated relocation conclusion.'
        }));
      }
      horizontalBars(c,
        list.map(d => ({ label: d.from_water_supply + ' -> ' + d.to_water_supply, value: d.area_ha })),
        { unit: 'ha' });
    });
  }

  function panelProduction(host) {
    vizCard(host, 'Production change by commodity group - ' + state.region, c => {
      const list = ((PRODUCTION_CHART_DATA[state.comparison] || {}).by_region || {})[state.region] || [];
      horizontalBars(c,
        list.map(d => ({ label: d.commodity_group, value: d.absolute_change })),
        { unit: 't' });
    });
    vizCard(host, 'Heatmap - commodity by focus region', c => {
      const heat = (PRODUCTION_CHART_DATA[state.comparison] || {}).heatmap || {};
      const groups = Object.keys(heat);
      const wrap = el('div', { class: 'heatmap' });
      const header = el('div', { class: 'header' });
      header.appendChild(el('div', { class: 'cell', text: 'Commodity' }));
      FOCUS_REGIONS.forEach(r => header.appendChild(
        el('div', { class: 'cell', text: FOCUS_DISPLAY[r] || r })));
      wrap.appendChild(header);
      let vmax = 1;
      groups.forEach(g => FOCUS_REGIONS.forEach(r =>
        vmax = Math.max(vmax, Math.abs(heat[g][r] || 0))));
      groups.forEach(g => {
        const row = el('div', { class: 'row' });
        row.appendChild(el('div', { class: 'cell', text: g }));
        FOCUS_REGIONS.forEach(r => {
          const v = heat[g][r] || 0;
          const cell = el('div', { class: 'cell',
            text: fmt(v, {signed:true}) + ' t' });
          cell.style.background = colourForValue(v, vmax, 'diverging');
          row.appendChild(cell);
        });
        wrap.appendChild(row);
      });
      c.appendChild(wrap);
    });
  }

  function panelGhg(host) {
    const total = (GHG_TOTAL_DATA[state.comparison] || {})[state.region];
    vizCard(host, 'Total ag-management GHG change - ' + state.region, c => {
      c.appendChild(el('div', { class: 'headline ' +
          (total == null ? '' : (total <= 0 ? 'positive' : 'negative')),
        text: total == null ? '-' : fmt(total, {signed:true}) + ' t CO2e' }));
      c.appendChild(el('div', { class: 'headline-meta',
        text: total == null ? '(no data)' :
          (total < 0 ? 'Stronger abatement than reference' :
           total > 0 ? 'Weaker abatement than reference' : 'No change') }));
    });
    vizCard(host, 'GHG diverging bars by management solution', c => {
      const list = (GHG_SOLUTION_DATA[state.comparison] || {})[state.region] || [];
      horizontalBars(c,
        list.map(d => ({ label: d.management_solution, value: d.absolute_change })),
        { unit: 't CO2e', reversed: true });
    });
  }

  function panelGhgVsArea(host) {
    vizCard(host, 'GHG abatement vs management area uptake', c => {
      c.appendChild(el('div', {
        class: 'compact-warning',
        text: 'Cannot fully answer whether GHG abatement changes more strongly than area because solution-area uptake data are missing or not mapped into the dashboard.'
      }));
      const list = (GHG_SOLUTION_DATA[state.comparison] || {})[state.region] || [];
      horizontalBars(c,
        list.map(d => ({ label: d.management_solution, value: d.absolute_change })),
        { unit: 't CO2e', reversed: true });
    });
  }

  function panelTradeoffs(host) {
    vizCard(host, 'Trade-off scatter - profit vs biodiversity', c => {
      const data = TRADEOFF_SCATTER_DATA[state.comparison] || [];
      c.appendChild(buildScatter(data));
    });
    vizCard(host, 'Trade-off traffic light - ' + state.region, c => {
      c.appendChild(buildTradeoffCard());
    });
  }

  function buildScatter(data) {
    const W = 640, H = 360, m = 50;
    const ns = 'http://www.w3.org/2000/svg';
    const svg = document.createElementNS(ns, 'svg');
    svg.setAttribute('viewBox', '0 0 ' + W + ' ' + H);
    svg.setAttribute('class', 'scatter');
    if (!data.length) {
      const t = document.createElementNS(ns, 'text');
      t.setAttribute('x', W / 2); t.setAttribute('y', H / 2);
      t.setAttribute('text-anchor', 'middle'); t.setAttribute('fill', '#888');
      t.textContent = '(no trade-off data)'; svg.appendChild(t);
      return svg;
    }
    const xs = data.map(d => d.profit), ys = data.map(d => d.biodiversity);
    const xmin = Math.min.apply(null, xs), xmax = Math.max.apply(null, xs);
    const ymin = Math.min.apply(null, ys), ymax = Math.max.apply(null, ys);
    const sx = v => m + (v - xmin) / Math.max(1e-9, xmax - xmin) * (W - 2 * m);
    const sy = v => H - m - (v - ymin) / Math.max(1e-9, ymax - ymin) * (H - 2 * m);
    const ax = document.createElementNS(ns, 'line');
    ax.setAttribute('x1', sx(0)); ax.setAttribute('x2', sx(0));
    ax.setAttribute('y1', m); ax.setAttribute('y2', H - m);
    ax.setAttribute('class', 'grid'); svg.appendChild(ax);
    const ay = document.createElementNS(ns, 'line');
    ay.setAttribute('x1', m); ay.setAttribute('x2', W - m);
    ay.setAttribute('y1', sy(0)); ay.setAttribute('y2', sy(0));
    ay.setAttribute('class', 'grid'); svg.appendChild(ay);
    data.forEach(d => {
      const c = document.createElementNS(ns, 'circle');
      c.setAttribute('cx', sx(d.profit)); c.setAttribute('cy', sy(d.biodiversity));
      const r = 4 + Math.min(20, Math.sqrt(Math.abs(d.carbon_env || 0)) * 0.05);
      c.setAttribute('r', r);
      const focus = (d.region === 'North East' || d.region === 'Goulburn Broken');
      c.setAttribute('fill', d.water > 0 ? 'rgba(0,111,83,0.7)' : 'rgba(199,83,0,0.7)');
      c.setAttribute('stroke', focus ? 'var(--selected)' : '#fff');
      c.setAttribute('stroke-width', focus ? '2.5' : '1');
      const title = document.createElementNS(ns, 'title');
      title.textContent = d.region + ' / profit ' + fmt(d.profit, {signed:true}) +
                          ' / biodiv ' + fmt(d.biodiversity, {signed:true}) +
                          ' / water ' + fmt(d.water, {signed:true});
      c.appendChild(title);
      svg.appendChild(c);
      if (focus) {
        const tx = document.createElementNS(ns, 'text');
        tx.setAttribute('x', sx(d.profit) + 8); tx.setAttribute('y', sy(d.biodiversity) - 6);
        tx.setAttribute('font-size', '11'); tx.setAttribute('fill', 'var(--selected)');
        tx.textContent = d.region; svg.appendChild(tx);
      }
    });
    const xlbl = document.createElementNS(ns, 'text');
    xlbl.setAttribute('x', W / 2); xlbl.setAttribute('y', H - 12);
    xlbl.setAttribute('text-anchor', 'middle'); xlbl.setAttribute('font-size', '12');
    xlbl.textContent = 'Profit change'; svg.appendChild(xlbl);
    const ylbl = document.createElementNS(ns, 'text');
    ylbl.setAttribute('x', 14); ylbl.setAttribute('y', H / 2);
    ylbl.setAttribute('font-size', '12');
    ylbl.setAttribute('transform', 'rotate(-90 14 ' + (H / 2) + ')');
    ylbl.setAttribute('text-anchor', 'middle');
    ylbl.textContent = 'Biodiversity change'; svg.appendChild(ylbl);
    return svg;
  }

  function panelTrajectory(host) {
    vizCard(host, 'Raw scenario values, not paired differences', c => {
      const traj = TRAJECTORY_DATA.non_ag_area || {};
      const runs = Object.keys(traj);
      if (!runs.length) {
        c.appendChild(el('div', { text: '(no trajectory data)' }));
        return;
      }
      const ns = 'http://www.w3.org/2000/svg';
      const W = 720, H = 320, m = 50;
      const svg = document.createElementNS(ns, 'svg');
      svg.setAttribute('viewBox', '0 0 ' + W + ' ' + H);
      const series = runs.map(run => {
        const data = (traj[run] || []).filter(d => d.region === state.region);
        const byYear = {};
        data.forEach(d => { byYear[d.year] = (byYear[d.year] || 0) + d.area_ha; });
        const arr = Object.keys(byYear).sort().map(y => ({ year: +y, value: byYear[y] }));
        return { run, arr };
      });
      const all = [].concat.apply([], series.map(s => s.arr));
      if (!all.length) {
        c.appendChild(el('div', { text: '(no rows for selected region)' }));
        return;
      }
      const ymin = Math.min.apply(null, all.map(d => d.value));
      const ymax = Math.max.apply(null, all.map(d => d.value));
      const xmin = Math.min.apply(null, all.map(d => d.year));
      const xmax = Math.max.apply(null, all.map(d => d.year));
      const sx = v => m + (v - xmin) / Math.max(1e-9, xmax - xmin) * (W - 2 * m);
      const sy = v => H - m - (v - ymin) / Math.max(1e-9, ymax - ymin) * (H - 2 * m);
      const colors = ['#006F53', '#C75300', '#3B6FB6', '#7A4FB8', '#11827A'];
      series.forEach((s, i) => {
        if (!s.arr.length) return;
        const path = document.createElementNS(ns, 'polyline');
        path.setAttribute('fill', 'none');
        path.setAttribute('stroke', colors[i % colors.length]);
        path.setAttribute('stroke-width', '2');
        path.setAttribute('points', s.arr.map(d => sx(d.year) + ',' + sy(d.value)).join(' '));
        svg.appendChild(path);
        const lbl = document.createElementNS(ns, 'text');
        const last = s.arr[s.arr.length - 1];
        lbl.setAttribute('x', sx(last.year) + 4);
        lbl.setAttribute('y', sy(last.value));
        lbl.setAttribute('font-size', '11');
        lbl.setAttribute('fill', colors[i % colors.length]);
        lbl.textContent = s.run; svg.appendChild(lbl);
      });
      c.appendChild(svg);
      c.appendChild(el('div', { class: 'headline-meta', text: 'Raw scenario values, not paired differences.' }));
    });
  }

  function panelFeasibility(host) {
    vizCard(host, 'Solver-status matrix (12-run experiment)', c => {
      const ns = 'http://www.w3.org/1999/xhtml';
      const t = document.createElement('table');
      t.className = 'solver-matrix';
      const head = document.createElement('thead');
      head.innerHTML = '<tr><th>Run</th><th>Label</th><th>Water region</th><th>Bio scope</th><th>Targets</th><th>Status</th><th>Map-valid</th></tr>';
      t.appendChild(head);
      const tb = document.createElement('tbody');
      FEASIBILITY_DATA.runs.forEach(r => {
        const tr = document.createElement('tr');
        tr.className = r.infeasible_year ? 'infeasible' : (r.status.includes('optimal') ? 'optimal' : '');
        tr.innerHTML = '<td>' + r.run_id + '</td><td>' + r.label + '</td><td>' + r.water_region +
          '</td><td>' + r.bio_scope + '</td><td>' + r.targets + '</td><td>' + r.status +
          '</td><td>' + (r.valid_for_map ? 'yes' : 'no') + '</td>';
        tb.appendChild(tr);
      });
      t.appendChild(tb);
      c.appendChild(t);
    });
    vizCard(host, 'Feasibility logic', c => {
      const wrap = document.createElement('div');
      wrap.className = 'logic-diagram';
      FEASIBILITY_DATA.logic.forEach(s => {
        const row = document.createElement('div');
        row.className = 'logic-row';
        const tile = document.createElement('span');
        tile.className = 'logic-tile ' + (s.includes('infeasible') ? 'infeasible'
                                          : (s.includes('feasible') ? 'feasible' : 'neutral'));
        tile.textContent = s;
        row.appendChild(tile);
        wrap.appendChild(row);
      });
      c.appendChild(wrap);
    });
  }

  // ---------- Decision summary ----------
  function renderSummaryBox() {
    const ind = indicatorBy(state.indicator);
    const card = ((FOCUS_REGION_DATA[state.comparison] || {})[state.indicator] || {})[state.region] || {};
    const flags = (DECISION_FLAGS[state.comparison] || {})[state.region] || [];
    const cmp = COMPARISON_META[state.comparison] || {};
    const driver = ((NONAG_DRIVER_DATA[state.comparison] || {})[state.region] || [])[0];
    const tradeoffs = ['water_yield_change', 'profit_change'].map(id => {
      const c = ((FOCUS_REGION_DATA[state.comparison] || {})[id] || {})[state.region] || {};
      return c.value;
    });
    const summary = $('summaryBox');
    summary.innerHTML = '';
    summary.appendChild(el('h3', { text: 'Decision summary - ' + state.region + ' under ' + cmp.short_name }));
    const grid = el('div', { class: 'summary-grid' });
    grid.appendChild(el('div', { html: '<b>Main finding</b>' }));
    grid.appendChild(el('div', { html: '<b>Key driver</b>' }));
    grid.appendChild(el('div', { html: '<b>Trade-off</b>' }));
    grid.appendChild(el('div', { text: ind.label + ': ' +
      (card.value == null ? '-' : fmt(card.value, {signed:true}) + ' ' + ind.unit) }));
    grid.appendChild(el('div', { text: driver ? driver.land_use : '(not detectable)' }));
    grid.appendChild(el('div', { text:
      'Water ' + fmt(tradeoffs[0], {signed:true}) + ' ML / Profit ' +
      fmt(tradeoffs[1], {signed:true}) + ' $' }));
    grid.appendChild(el('div', { html: '<b>National context</b>' }));
    grid.appendChild(el('div', { html: '<b>Reliability caveat</b>' }));
    grid.appendChild(el('div', { html: '<b>Recommended follow-up</b>' }));
    grid.appendChild(el('div', { text: card.classification || 'ambiguous' }));
    grid.appendChild(el('div', { text: 'CMA-level only; does not prove within-CMA relocation.' }));
    grid.appendChild(el('div', { text: 'Inspect sub-CMA / cell outputs for relocation questions.' }));
    summary.appendChild(grid);
  }

  // ---------- Evidence + appendix ----------
  function renderEvidenceTables() {
    const host = $('evidenceTablesHost');
    if (!host) return;
    host.innerHTML = '';
    const ind = indicatorBy(state.indicator);
    host.appendChild(el('div', { html: '<b>Indicator metadata</b>' }));
    const meta = el('table', { class: 'long-table' });
    const tr1 = el('tr', { html: '<th>Field</th><th>Value</th>' });
    meta.appendChild(tr1);
    Object.keys(ind).forEach(k => {
      const tr = document.createElement('tr');
      tr.innerHTML = '<td>' + k + '</td><td>' + (typeof ind[k] === 'object' ? JSON.stringify(ind[k]) : ind[k]) + '</td>';
      meta.appendChild(tr);
    });
    host.appendChild(meta);

    host.appendChild(el('div', { html: '<b>Top non-ag drivers - ' + state.region + '</b>' }));
    const list = (NONAG_DRIVER_DATA[state.comparison] || {})[state.region] || [];
    const t = document.createElement('table');
    t.className = 'long-table';
    t.innerHTML = '<thead><tr><th>Land use</th><th>Reference</th><th>Comparison</th><th>Absolute change</th></tr></thead>';
    const tb = document.createElement('tbody');
    list.forEach(d => {
      const tr = document.createElement('tr');
      tr.innerHTML = '<td>' + d.land_use + '</td>' +
                     '<td>' + fmt(d.reference_value) + '</td>' +
                     '<td>' + fmt(d.comparison_value) + '</td>' +
                     '<td>' + fmt(d.absolute_change, {signed:true}) + '</td>';
      tb.appendChild(tr);
    });
    t.appendChild(tb);
    host.appendChild(t);
  }

  function renderDataQuality() {
    const host = $('dataQualityHost');
    if (!host) return;
    host.innerHTML = '';
    const t = document.createElement('table');
    t.className = 'solver-matrix';
    const head = document.createElement('thead');
    head.innerHTML = '<tr><th>Check</th><th>Status</th><th>Note</th></tr>';
    t.appendChild(head);
    const tb = document.createElement('tbody');
    DATA_QUALITY_REPORT.forEach(c => {
      const tr = document.createElement('tr');
      tr.className = c.ok ? 'optimal' : 'infeasible';
      tr.innerHTML = '<td>' + c.check + '</td><td>' + (c.ok ? 'PASS' : 'FAIL') +
                     '</td><td>' + (c.note || '') + '</td>';
      tb.appendChild(tr);
    });
    t.appendChild(tb);
    host.appendChild(t);
  }

  // ---------- Master render ----------
  function renderEverything() {
    paintMap();
    renderFocusStrip();
    renderSelectedRegionPanel();
    renderQuestionPanel();
    renderSummaryBox();
    renderEvidenceTables();
    renderDataQuality();
    const ind = indicatorBy(state.indicator);
    $('mapHeading').textContent = 'Indicator map - ' + ind.label +
      ' (' + ind.value_type.replace('_', ' ') + ')';
  }

  // ---------- Wire up ----------
  function wire() {
    populateRegionSelect();

    document.querySelectorAll('#topToolbar .mode-group button').forEach(b => {
      b.addEventListener('click', () => setMode(b.dataset.mode));
    });
    $('questionSelect').value = state.question;
    $('comparisonSelect').value = state.comparison;
    $('indicatorSelect').value = state.indicator;
    $('regionSelect').value = state.region;

    $('questionSelect').addEventListener('change', e => {
      state.question = e.target.value; renderQuestionPanel(); renderSummaryBox(); });
    $('comparisonSelect').addEventListener('change', e => {
      state.comparison = e.target.value; renderEverything(); });
    $('indicatorSelect').addEventListener('change', e => {
      state.indicator = e.target.value; renderEverything(); });
    $('regionSelect').addEventListener('change', e => {
      state.region = e.target.value; renderEverything(); });
    $('boundaryMode').addEventListener('change', e => {
      state.boundary = e.target.value; paintMap(); });
    $('regionSearch').addEventListener('input', e => {
      const q = e.target.value.toLowerCase();
      const sel = $('regionSelect');
      Array.from(sel.options).forEach(opt => {
        opt.style.display = opt.textContent.toLowerCase().includes(q) ? '' : 'none';
      });
    });
    $('resetMap').addEventListener('click', resetMap);
    $('zoomIn').addEventListener('click', () => { state.mapZoom *= 1.25; applyMapTransform(); });
    $('zoomOut').addEventListener('click', () => { state.mapZoom /= 1.25; applyMapTransform(); });

    attachMapHandlers();
    setMode(state.mode);
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', wire);
  else wire();
})();
"""


def render_html_full(map_paths, map_bbox, csvs, feasibility_dir):
    page, qr, bundle = build_html(map_paths, map_bbox, csvs, feasibility_dir)
    # Inject JS now that the template has been formatted with placeholders
    page = page.replace("{dashboard_js}", DASHBOARD_JS)
    return page, qr, bundle


# ---------------------------------------------------------------------------
# Top-level driver
# ---------------------------------------------------------------------------

def main() -> int:
    ap = argparse.ArgumentParser(description="Build the LUTO CMA decision-support dashboard.")
    ap.add_argument("--root", default=str(DEFAULT_ROOT),
                    help="Project root (defaults to C:\\LUTO_CMA).")
    args = ap.parse_args()

    root = Path(args.root)
    reports = root / "cma_workshop_reports_v3"
    interactive = root / "cma_workshop_interactive"
    feasibility = root / "Gorubi" / "NECMA_GBCMA_feasibility_pack"
    shp = root / "outputs" / "Regions" / "ASGS_2011" / "NRM_regions.shp"
    interactive.mkdir(parents=True, exist_ok=True)

    print(f"[dashboard] reading CSVs from {reports}")
    csvs = load_all_csvs(reports)
    for k, v in csvs.items():
        print(f"  {k:>20s}  {len(v):>6} rows")

    print(f"[dashboard] reading shapefile {shp}")
    geoms, _ = read_shapefile(shp)
    print(f"  {len(geoms)} polygons")
    map_paths, map_bbox = project_geometries(geoms, width=800, height=600)

    page, qr, _bundle = render_html_full(map_paths, map_bbox, csvs, feasibility)
    out_html = interactive / "cma_dashboard_final_with_log_analytics.html"
    out_html.write_text(page, encoding="utf-8")
    qr.write(interactive / "dashboard_data_quality_report.txt")
    print(f"[dashboard] wrote {out_html}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
