#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
build_cma_workshop_reports_from_Run_G_folders.py
=================================================

Convert raw LUTO Run_Gxxxx outputs into dashboard-ready summary CSVs for the
CMA workshop interactive dashboard.

Input
-----
    C:\\LUTO_CMA\\outputs\\Run_G0001
    C:\\LUTO_CMA\\outputs\\Run_G0002
    C:\\LUTO_CMA\\outputs\\Run_G0004
    C:\\LUTO_CMA\\outputs\\Run_G0008
    C:\\LUTO_CMA\\outputs\\Run_G0010

Each folder is expected to contain ``out_2020/``, ``out_2025/`` ... ``out_2050/``
sub-folders with the standard LUTO csv outputs.

Output
------
    C:\\LUTO_CMA\\cma_workshop_reports_v3\\
        00_metadata\\run_g_comparison_metadata.csv
        00_metadata\\run_g_conversion_audit.csv
        00_metadata\\run_g_map_readiness.csv
        02_landuse_composition\\regional_landuse_difference_from_core_2050.csv
        03_non_ag_land_uses\\non_ag_landuse_2050_difference_from_core.csv
        03_non_ag_land_uses\\non_ag_landuse_area_2020_2050.csv
        03_non_ag_land_uses\\non_ag_landuse_change_2050_minus_2020.csv
        04_environmental_mixed_locations\\environmental_mixed_location_shift_2050_difference_from_core.csv
        04_environmental_mixed_locations\\environmental_mixed_top_region_shifts_2050.csv
        04_environmental_mixed_locations\\environmental_mixed_area_2020_2050.csv
        06_major_commodity_switches\\major_commodity_ag2ag_switches_2050_difference_from_core.csv
        06_major_commodity_switches\\major_commodity_ag2ag_switches_water_supply_detail_2050.csv
        07_production_hotspots\\major_commodity_production_2050_difference_from_core.csv
        07_production_hotspots\\major_commodity_production_2020_2050.csv
        07_production_hotspots\\major_commodity_top_region_shifts_2050.csv
        08_ag_management_ghg\\ag_management_ghg_2050_difference_from_core.csv
        08_ag_management_ghg\\ag_management_ghg_by_solution_2020_2050.csv
        08_ag_management_ghg\\ag_management_ghg_change_2050_minus_2020.csv
        09_biodiversity\\biodiversity_2050_difference_from_core.csv
        10_water\\water_yield_nrm_2050_difference_from_core.csv
        11_economics\\profit_2050_difference_from_core.csv

Column convention (brief Section 6.1)
-------------------------------------
Paired-difference CSVs use:

    scenario, comparison_reference, comparison_label, region, ...,
    reference_value, comparison_value, absolute_change, relative_change_percent

The dashboard reader also accepts the legacy ``core_value`` / ``scenario_value``
names so pre-existing CSVs continue to work without re-running this script.

Paired comparisons (brief Section 4.2)
--------------------------------------
    Run_G0002 - Run_G0001    Australia-scope ECNES effect
    Run_G0004 - Run_G0001    Regional NVIS scope effect
    Run_G0008 - Run_G0002    Water-region effect under Australia-scope ECNES
    Run_G0010 - Run_G0004    Water-region effect under regional NVIS

Run_G0001 is the reference/control and is never a difference scenario.
"""

from __future__ import annotations

import argparse
import re
import sys
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import pandas as pd

YEARS = [2020, 2025, 2030, 2035, 2040, 2045, 2050]

NATIONAL_RAW = {"australia", "aus", "national", "total"}
NATIONAL_OUT = "NATIONAL"

RUN_LABELS: Dict[str, str] = {
    "Run_G0001": "drain_aus_nvis",
    "Run_G0002": "drain_aus_nvis_ecnes",
    "Run_G0004": "drain_nrm_nvis",
    "Run_G0008": "river_aus_nvis_ecnes",
    "Run_G0010": "river_nrm_nvis",
}

PAIRS: List[Tuple[str, str, str]] = [
    ("Run_G0002", "Run_G0001", "Run_G0002 minus Run_G0001"),
    ("Run_G0004", "Run_G0001", "Run_G0004 minus Run_G0001"),
    ("Run_G0008", "Run_G0002", "Run_G0008 minus Run_G0002"),
    ("Run_G0010", "Run_G0004", "Run_G0010 minus Run_G0004"),
]

CARBON_ENV_USES = {
    "Environmental Plantings", "Riparian Plantings",
    "Agroforestry", "Beef Agroforestry", "Sheep Agroforestry",
    "Carbon Plantings (Block)", "Beef Carbon Plantings (Belt)",
    "Sheep Carbon Plantings (Belt)", "BECCS",
}
CONSERVATION_USES = {"Destocked - natural land", "Destocked natural land"}

COMMODITY_GROUPS_MAP: Dict[str, str] = {
    "beef meat": "Beef",
    "sheep meat": "Sheep",
    "wool": "Sheep",
    "dairy": "Dairy",
    "milk": "Dairy",
    "winter cereals": "Winter cereals",
    "winter legumes": "Winter legumes",
    "winter oilseeds": "Winter oilseeds",
}

AUDIT_ROWS: List[Dict[str, Any]] = []


def audit(status: str, action: str, **extra: Any) -> None:
    AUDIT_ROWS.append({"status": status, "action": action, **extra})


def normalise_region(x: Any) -> str:
    s = "" if x is None else str(x).strip()
    if s.lower() in NATIONAL_RAW:
        return NATIONAL_OUT
    return re.sub(r"\s+", " ", s)


def safe_div(a: float, b: float) -> Optional[float]:
    if b is None or pd.isna(b) or b == 0:
        return None
    try:
        return float(a) / float(b)
    except (TypeError, ValueError):
        return None


def relative_percent(absolute: float, reference: float) -> Optional[float]:
    """Returns percent or None when reference is zero/NaN (per brief Section 15 Q1)."""
    r = safe_div(absolute, reference)
    return None if r is None else r * 100.0


def carbon_env_category(land_use: str) -> str:
    if land_use in CARBON_ENV_USES:
        return "Carbon & Environmental"
    if land_use in CONSERVATION_USES:
        return "Conservation / Unallocated"
    return "Other / Unmapped"


def commodity_group_for(commodity: str) -> str:
    s = str(commodity or "").strip().lower()
    for k, g in COMMODITY_GROUPS_MAP.items():
        if k in s:
            return g
    return "Other"


def safe_read_csv(path: Path) -> pd.DataFrame:
    try:
        return pd.read_csv(path)
    except UnicodeDecodeError:
        return pd.read_csv(path, encoding="latin1")
    except Exception as exc:
        audit("error", "read_csv", path=str(path), error=str(exc))
        return pd.DataFrame()


def file_in(run_root: Path, run: str, year: int, name: str) -> Optional[Path]:
    p = run_root / run / f"out_{year}" / name
    return p if p.exists() else None


# ---------------------------------------------------------------------------
# Per-domain readers (raw out_2050/* csvs -> tidy dataframes)
# ---------------------------------------------------------------------------

def read_non_ag_area(run_root: Path, run: str, year: int) -> pd.DataFrame:
    p = file_in(run_root, run, year, f"area_non_agricultural_landuse_{year}.csv")
    if p is None:
        return pd.DataFrame()
    df = safe_read_csv(p)
    if df.empty:
        return df
    df = df.rename(columns={"Land-use": "land_use", "Area (ha)": "area_ha"})
    df["region"] = df.get("region", "").map(normalise_region)
    df["scenario"] = run
    df["year"] = year
    df["category"] = df["land_use"].map(carbon_env_category)
    return df[["scenario", "year", "region", "land_use", "category", "area_ha"]]


def read_ag_area(run_root: Path, run: str, year: int) -> pd.DataFrame:
    p = file_in(run_root, run, year, f"area_agricultural_landuse_{year}.csv")
    if p is None:
        return pd.DataFrame()
    df = safe_read_csv(p)
    if df.empty:
        return df
    df = df.rename(columns={"Land-use": "land_use", "Water_supply": "water_supply",
                            "Area (ha)": "area_ha"})
    df["region"] = df.get("region", "").map(normalise_region)
    df["scenario"] = run
    df["year"] = year
    return df[["scenario", "year", "region", "water_supply", "land_use", "area_ha"]]


def read_production(run_root: Path, run: str, year: int) -> pd.DataFrame:
    p = file_in(run_root, run, year, f"quantity_production_t_separate_{year}.csv")
    if p is None:
        return pd.DataFrame()
    df = safe_read_csv(p)
    if df.empty:
        return df
    rename: Dict[str, str] = {}
    for c in df.columns:
        lc = c.lower()
        if "commodity" in lc:
            rename[c] = "commodity"
        elif lc.startswith("production") or lc.startswith("value") or "tonn" in lc or lc == "value (t)":
            rename[c] = "production_t"
    df = df.rename(columns=rename)
    df["region"] = df.get("region", "").map(normalise_region)
    df["scenario"] = run
    df["year"] = year
    if "commodity" not in df.columns:
        return pd.DataFrame()
    df["commodity_group"] = df["commodity"].map(commodity_group_for)
    return df[["scenario", "year", "region", "commodity_group", "commodity", "production_t"]]


def read_ag_management_ghg(run_root: Path, run: str, year: int) -> pd.DataFrame:
    p = file_in(run_root, run, year, f"GHG_emissions_separate_agricultural_management_{year}.csv")
    if p is None:
        return pd.DataFrame()
    df = safe_read_csv(p)
    if df.empty:
        return df
    df = df.rename(columns={
        "Agricultural Management Type": "management_solution",
        "Water_supply": "water_supply",
        "Land-use": "land_use",
        "Value (t CO2e)": "ghg_emissions",
    })
    df["region"] = df.get("region", "").map(normalise_region)
    df["scenario"] = run
    df["year"] = year
    return (df.groupby(["scenario", "year", "region", "management_solution"],
                        dropna=False, as_index=False)["ghg_emissions"].sum())


def read_biodiversity(run_root: Path, run: str, year: int) -> pd.DataFrame:
    p = file_in(run_root, run, year, f"biodiversity_overall_priority_scores_{year}.csv")
    if p is None:
        return pd.DataFrame()
    df = safe_read_csv(p)
    if df.empty:
        return df
    score_col = next((c for c in df.columns if "weighted" in c.lower()
                      and "score" in c.lower()), None)
    if score_col is None:
        return pd.DataFrame()
    df = df.rename(columns={score_col: "biodiversity_score"})
    df["region"] = df.get("region", "").map(normalise_region)
    df["scenario"] = run
    df["year"] = year
    return (df.groupby(["scenario", "year", "region"], dropna=False, as_index=False)
              ["biodiversity_score"].sum())


def read_water_yield(run_root: Path, run: str, year: int) -> pd.DataFrame:
    p = file_in(run_root, run, year, f"water_yield_separate_NRM_{year}.csv")
    if p is None:
        return pd.DataFrame()
    df = safe_read_csv(p)
    if df.empty:
        return df
    val_col = next((c for c in df.columns if "yield" in c.lower() or "value" in c.lower()), None)
    region_col = next((c for c in df.columns if c.lower() in ("region", "nrm", "nrm_region")), None)
    if val_col is None or region_col is None:
        return pd.DataFrame()
    out = pd.DataFrame({
        "scenario": run,
        "year": year,
        "region": df[region_col].map(normalise_region),
        "water_yield": pd.to_numeric(df[val_col], errors="coerce").fillna(0.0),
    })
    return out.groupby(["scenario", "year", "region"], dropna=False, as_index=False).sum()


def read_profit(run_root: Path, run: str, year: int) -> pd.DataFrame:
    p = file_in(run_root, run, year, f"economics_ag_profit_{year}.csv")
    if p is None:
        return pd.DataFrame()
    df = safe_read_csv(p)
    if df.empty:
        return df
    val_col = next((c for c in df.columns if c.lower().startswith("value")), None)
    if val_col is None:
        return pd.DataFrame()
    df = df.rename(columns={val_col: "profit"})
    df["region"] = df.get("region", "").map(normalise_region)
    df["scenario"] = run
    df["year"] = year
    return (df.groupby(["scenario", "year", "region"], dropna=False, as_index=False)
              ["profit"].sum())


def read_ag2ag_transitions(run_root: Path, run: str, year: int) -> pd.DataFrame:
    p = file_in(run_root, run, year, f"transition_ag2ag_area_{year}.csv")
    if p is None:
        return pd.DataFrame()
    df = safe_read_csv(p)
    if df.empty:
        return df
    rename: Dict[str, str] = {}
    for c in df.columns:
        lc = c.lower()
        if lc in ("from_land-use", "from_landuse", "from"):
            rename[c] = "from_lu"
        if lc in ("to_land-use", "to_landuse", "to"):
            rename[c] = "to_lu"
        if "from_water" in lc:
            rename[c] = "from_water_supply"
        if "to_water" in lc:
            rename[c] = "to_water_supply"
        if lc.startswith("area") or lc == "value (ha)" or "ha" in lc:
            rename[c] = "area_ha"
    df = df.rename(columns=rename)
    df["region"] = df.get("region", "").map(normalise_region)
    df["scenario"] = run
    df["year"] = year
    keep = [c for c in ["scenario", "year", "region", "from_lu", "to_lu",
                        "from_water_supply", "to_water_supply", "area_ha"]
            if c in df.columns]
    return df[keep]


# ---------------------------------------------------------------------------
# Paired-difference builder
# ---------------------------------------------------------------------------

def paired_difference(
    df_ref: pd.DataFrame,
    df_cmp: pd.DataFrame,
    cmp_run: str,
    ref_run: str,
    label: str,
    on: List[str],
    value_col: str,
) -> pd.DataFrame:
    if df_ref.empty or df_cmp.empty:
        return pd.DataFrame()
    ref = df_ref[df_ref["scenario"] == ref_run].copy()
    cmp = df_cmp[df_cmp["scenario"] == cmp_run].copy()
    if ref.empty or cmp.empty:
        return pd.DataFrame()
    keys = [k for k in on if k in ref.columns and k in cmp.columns]
    ref_keep = ref[keys + [value_col]].rename(columns={value_col: "reference_value"})
    cmp_keep = cmp[keys + [value_col]].rename(columns={value_col: "comparison_value"})
    merged = pd.merge(ref_keep, cmp_keep, on=keys, how="outer")
    merged["reference_value"] = merged["reference_value"].fillna(0.0)
    merged["comparison_value"] = merged["comparison_value"].fillna(0.0)
    merged["absolute_change"] = merged["comparison_value"] - merged["reference_value"]
    merged["relative_change_percent"] = merged.apply(
        lambda r: relative_percent(r["absolute_change"], r["reference_value"]),
        axis=1,
    )
    merged.insert(0, "scenario", cmp_run)
    merged.insert(1, "comparison_reference", ref_run)
    merged.insert(2, "comparison_label", label)
    return merged


def write_csv(path: Path, df: pd.DataFrame, name: str) -> None:
    if df is None or df.empty:
        audit("warn", "skipped_empty", path=str(path), name=name)
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(path, index=False)
    audit("ok", "wrote_csv", path=str(path), rows=len(df))


# ---------------------------------------------------------------------------
# Main pipeline
# ---------------------------------------------------------------------------

@dataclass
class Inputs:
    outputs_root: Path
    report_root: Path


def collect_all(inputs: Inputs) -> Dict[str, pd.DataFrame]:
    frames: Dict[str, List[pd.DataFrame]] = {
        "non_ag_area": [], "ag_area": [], "production": [],
        "ag_mgmt_ghg": [], "biodiversity": [], "water": [], "profit": [],
        "ag2ag": [],
    }
    for run in RUN_LABELS:
        if not (inputs.outputs_root / run).exists():
            audit("warn", "missing_run_folder", run=run)
            continue
        for y in YEARS:
            frames["non_ag_area"].append(read_non_ag_area(inputs.outputs_root, run, y))
            frames["ag_area"].append(read_ag_area(inputs.outputs_root, run, y))
            frames["production"].append(read_production(inputs.outputs_root, run, y))
            frames["ag_mgmt_ghg"].append(read_ag_management_ghg(inputs.outputs_root, run, y))
            frames["biodiversity"].append(read_biodiversity(inputs.outputs_root, run, y))
            frames["water"].append(read_water_yield(inputs.outputs_root, run, y))
            frames["profit"].append(read_profit(inputs.outputs_root, run, y))
        frames["ag2ag"].append(read_ag2ag_transitions(inputs.outputs_root, run, 2050))
    out: Dict[str, pd.DataFrame] = {}
    for k, v in frames.items():
        out[k] = (pd.concat([f for f in v if not f.empty], ignore_index=True)
                  if any(not f.empty for f in v) else pd.DataFrame())
    return out


def build_metadata(inputs: Inputs) -> None:
    rows = [{
        "scenario": cmp_,
        "comparison_reference": ref_,
        "comparison_label": label_,
        "scenario_label": RUN_LABELS.get(cmp_, ""),
        "reference_label": RUN_LABELS.get(ref_, ""),
    } for cmp_, ref_, label_ in PAIRS]
    write_csv(inputs.report_root / "00_metadata" / "run_g_comparison_metadata.csv",
              pd.DataFrame(rows), "comparison_metadata")


def build_non_ag_outputs(inputs: Inputs, frames: Dict[str, pd.DataFrame]) -> None:
    df = frames.get("non_ag_area", pd.DataFrame())
    if df.empty:
        audit("warn", "no_non_ag_area")
        return
    write_csv(inputs.report_root / "03_non_ag_land_uses" / "non_ag_landuse_area_2020_2050.csv",
              df.copy(), "non_ag_area_2020_2050")
    pivot = (df.pivot_table(index=["scenario", "region", "land_use", "category"],
                            columns="year", values="area_ha", aggfunc="sum")
               .reset_index())
    if 2020 in pivot.columns and 2050 in pivot.columns:
        pivot["area_2020"] = pivot.get(2020, 0.0)
        pivot["area_2050"] = pivot.get(2050, 0.0)
        pivot["change_2050_minus_2020"] = pivot["area_2050"] - pivot["area_2020"]
        out = pivot[["scenario", "region", "land_use", "category",
                     "area_2020", "area_2050", "change_2050_minus_2020"]]
        write_csv(inputs.report_root / "03_non_ag_land_uses" / "non_ag_landuse_change_2050_minus_2020.csv",
                  out, "non_ag_change_2050_minus_2020")
    df2050 = df[df["year"] == 2050]
    rows: List[pd.DataFrame] = []
    for cmp_, ref_, label_ in PAIRS:
        rows.append(paired_difference(df2050, df2050, cmp_, ref_, label_,
                                      on=["region", "land_use", "category"],
                                      value_col="area_ha"))
    out = (pd.concat([r for r in rows if not r.empty], ignore_index=True)
           if any(not r.empty for r in rows) else pd.DataFrame())
    write_csv(inputs.report_root / "03_non_ag_land_uses" / "non_ag_landuse_2050_difference_from_core.csv",
              out, "non_ag_2050_diff")


def build_environmental_mixed(inputs: Inputs, frames: Dict[str, pd.DataFrame]) -> None:
    df = frames.get("non_ag_area", pd.DataFrame())
    if df.empty:
        return
    sub = df[df["category"] == "Carbon & Environmental"].copy()
    write_csv(inputs.report_root / "04_environmental_mixed_locations" /
              "environmental_mixed_area_2020_2050.csv", sub.copy(),
              "env_mixed_area_2020_2050")
    sub2050 = sub[sub["year"] == 2050]
    rows: List[pd.DataFrame] = []
    for cmp_, ref_, label_ in PAIRS:
        rows.append(paired_difference(sub2050, sub2050, cmp_, ref_, label_,
                                      on=["region", "land_use", "category"],
                                      value_col="area_ha"))
    out = (pd.concat([r for r in rows if not r.empty], ignore_index=True)
           if any(not r.empty for r in rows) else pd.DataFrame())
    write_csv(inputs.report_root / "04_environmental_mixed_locations" /
              "environmental_mixed_location_shift_2050_difference_from_core.csv",
              out, "env_mixed_2050_diff")
    if not out.empty:
        out_no_nat = out[out["region"] != NATIONAL_OUT].copy()
        out_no_nat["abs_change"] = out_no_nat["absolute_change"].abs()
        top = (out_no_nat.sort_values("abs_change", ascending=False)
                          .groupby(["scenario", "comparison_reference",
                                    "comparison_label", "land_use"], as_index=False)
                          .head(10)
                          .drop(columns=["abs_change"]))
        write_csv(inputs.report_root / "04_environmental_mixed_locations" /
                  "environmental_mixed_top_region_shifts_2050.csv", top,
                  "env_mixed_top_shifts")


def build_landuse_composition(inputs: Inputs, frames: Dict[str, pd.DataFrame]) -> None:
    nonag = frames.get("non_ag_area", pd.DataFrame())
    ag = frames.get("ag_area", pd.DataFrame())
    if nonag.empty and ag.empty:
        return
    parts: List[pd.DataFrame] = []
    if not nonag.empty:
        parts.append(nonag[nonag["year"] == 2050][["scenario", "region", "category", "area_ha"]])
    if not ag.empty:
        d = ag[ag["year"] == 2050].copy()
        d["category"] = d["land_use"].apply(
            lambda lu: "Conservation / Unallocated"
            if "Unallocated" in str(lu) or "Destocked" in str(lu)
            else "Agricultural")
        parts.append(d[["scenario", "region", "category", "area_ha"]])
    combined = pd.concat(parts, ignore_index=True)
    grouped = (combined.groupby(["scenario", "region", "category"],
                                dropna=False, as_index=False)["area_ha"].sum())
    rows = []
    for cmp_, ref_, label_ in PAIRS:
        rows.append(paired_difference(grouped, grouped, cmp_, ref_, label_,
                                      on=["region", "category"], value_col="area_ha"))
    out = (pd.concat([r for r in rows if not r.empty], ignore_index=True)
           if any(not r.empty for r in rows) else pd.DataFrame())
    write_csv(inputs.report_root / "02_landuse_composition" /
              "regional_landuse_difference_from_core_2050.csv", out, "landuse_composition_2050")


def build_ag_switches(inputs: Inputs, frames: Dict[str, pd.DataFrame]) -> None:
    df = frames.get("ag2ag", pd.DataFrame())
    if df.empty:
        return
    agg_lu = (df.groupby(["scenario", "region", "from_lu", "to_lu"],
                         dropna=False, as_index=False)["area_ha"].sum())
    rows = []
    for cmp_, ref_, label_ in PAIRS:
        rows.append(paired_difference(agg_lu, agg_lu, cmp_, ref_, label_,
                                      on=["region", "from_lu", "to_lu"],
                                      value_col="area_ha"))
    out = (pd.concat([r for r in rows if not r.empty], ignore_index=True)
           if any(not r.empty for r in rows) else pd.DataFrame())
    write_csv(inputs.report_root / "06_major_commodity_switches" /
              "major_commodity_ag2ag_switches_2050_difference_from_core.csv",
              out, "ag2ag_2050_diff")
    if {"from_water_supply", "to_water_supply"}.issubset(df.columns):
        agg_w = (df.groupby(["scenario", "region", "from_water_supply", "to_water_supply"],
                            dropna=False, as_index=False)["area_ha"].sum())
        write_csv(inputs.report_root / "06_major_commodity_switches" /
                  "major_commodity_ag2ag_switches_water_supply_detail_2050.csv",
                  agg_w, "ag2ag_water_detail_2050")


def build_production(inputs: Inputs, frames: Dict[str, pd.DataFrame]) -> None:
    df = frames.get("production", pd.DataFrame())
    if df.empty:
        return
    write_csv(inputs.report_root / "07_production_hotspots" /
              "major_commodity_production_2020_2050.csv", df.copy(),
              "production_2020_2050")
    df2050 = df[df["year"] == 2050]
    rows = []
    for cmp_, ref_, label_ in PAIRS:
        rows.append(paired_difference(df2050, df2050, cmp_, ref_, label_,
                                      on=["region", "commodity_group", "commodity"],
                                      value_col="production_t"))
    out = (pd.concat([r for r in rows if not r.empty], ignore_index=True)
           if any(not r.empty for r in rows) else pd.DataFrame())
    write_csv(inputs.report_root / "07_production_hotspots" /
              "major_commodity_production_2050_difference_from_core.csv", out,
              "production_2050_diff")
    if not out.empty:
        out_no_nat = out[out["region"] != NATIONAL_OUT].copy()
        out_no_nat["abs_change"] = out_no_nat["absolute_change"].abs()
        top = (out_no_nat.sort_values("abs_change", ascending=False)
                          .groupby(["scenario", "comparison_reference",
                                    "comparison_label", "commodity_group"],
                                   as_index=False).head(10)
                          .drop(columns=["abs_change"]))
        write_csv(inputs.report_root / "07_production_hotspots" /
                  "major_commodity_top_region_shifts_2050.csv", top,
                  "production_top_shifts")


def build_ag_management_ghg(inputs: Inputs, frames: Dict[str, pd.DataFrame]) -> None:
    df = frames.get("ag_mgmt_ghg", pd.DataFrame())
    if df.empty:
        return
    write_csv(inputs.report_root / "08_ag_management_ghg" /
              "ag_management_ghg_by_solution_2020_2050.csv", df.copy(),
              "ghg_by_solution_2020_2050")
    df2050 = df[df["year"] == 2050]
    rows = []
    for cmp_, ref_, label_ in PAIRS:
        rows.append(paired_difference(df2050, df2050, cmp_, ref_, label_,
                                      on=["region", "management_solution"],
                                      value_col="ghg_emissions"))
    out = (pd.concat([r for r in rows if not r.empty], ignore_index=True)
           if any(not r.empty for r in rows) else pd.DataFrame())
    write_csv(inputs.report_root / "08_ag_management_ghg" /
              "ag_management_ghg_2050_difference_from_core.csv", out,
              "ghg_2050_diff")
    pivot = (df.pivot_table(index=["scenario", "region", "management_solution"],
                            columns="year", values="ghg_emissions", aggfunc="sum")
               .reset_index())
    if 2020 in pivot.columns and 2050 in pivot.columns:
        pivot["ghg_2020"] = pivot.get(2020, 0.0)
        pivot["ghg_2050"] = pivot.get(2050, 0.0)
        pivot["change_2050_minus_2020"] = pivot["ghg_2050"] - pivot["ghg_2020"]
        out2 = pivot[["scenario", "region", "management_solution",
                      "ghg_2020", "ghg_2050", "change_2050_minus_2020"]]
        write_csv(inputs.report_root / "08_ag_management_ghg" /
                  "ag_management_ghg_change_2050_minus_2020.csv", out2,
                  "ghg_change_2050_minus_2020")


def build_biodiversity(inputs: Inputs, frames: Dict[str, pd.DataFrame]) -> None:
    df = frames.get("biodiversity", pd.DataFrame())
    if df.empty:
        return
    df2050 = df[df["year"] == 2050]
    rows = []
    for cmp_, ref_, label_ in PAIRS:
        rows.append(paired_difference(df2050, df2050, cmp_, ref_, label_,
                                      on=["region"], value_col="biodiversity_score"))
    out = (pd.concat([r for r in rows if not r.empty], ignore_index=True)
           if any(not r.empty for r in rows) else pd.DataFrame())
    write_csv(inputs.report_root / "09_biodiversity" /
              "biodiversity_2050_difference_from_core.csv", out, "biodiversity_2050_diff")


def build_water(inputs: Inputs, frames: Dict[str, pd.DataFrame]) -> None:
    df = frames.get("water", pd.DataFrame())
    if df.empty:
        return
    df2050 = df[df["year"] == 2050]
    rows = []
    for cmp_, ref_, label_ in PAIRS:
        rows.append(paired_difference(df2050, df2050, cmp_, ref_, label_,
                                      on=["region"], value_col="water_yield"))
    out = (pd.concat([r for r in rows if not r.empty], ignore_index=True)
           if any(not r.empty for r in rows) else pd.DataFrame())
    write_csv(inputs.report_root / "10_water" /
              "water_yield_nrm_2050_difference_from_core.csv", out, "water_2050_diff")


def build_profit(inputs: Inputs, frames: Dict[str, pd.DataFrame]) -> None:
    df = frames.get("profit", pd.DataFrame())
    if df.empty:
        return
    df2050 = df[df["year"] == 2050]
    rows = []
    for cmp_, ref_, label_ in PAIRS:
        rows.append(paired_difference(df2050, df2050, cmp_, ref_, label_,
                                      on=["region"], value_col="profit"))
    out = (pd.concat([r for r in rows if not r.empty], ignore_index=True)
           if any(not r.empty for r in rows) else pd.DataFrame())
    write_csv(inputs.report_root / "11_economics" /
              "profit_2050_difference_from_core.csv", out, "profit_2050_diff")


def write_audit(inputs: Inputs) -> None:
    df = pd.DataFrame(AUDIT_ROWS)
    if not df.empty:
        df.insert(0, "timestamp", datetime.utcnow().isoformat())
    write_csv(inputs.report_root / "00_metadata" / "run_g_conversion_audit.csv",
              df, "audit")


def write_map_readiness(inputs: Inputs) -> None:
    summaries = [
        inputs.report_root / "03_non_ag_land_uses" /
        "non_ag_landuse_2050_difference_from_core.csv",
        inputs.report_root / "06_major_commodity_switches" /
        "major_commodity_ag2ag_switches_2050_difference_from_core.csv",
        inputs.report_root / "07_production_hotspots" /
        "major_commodity_production_2050_difference_from_core.csv",
        inputs.report_root / "08_ag_management_ghg" /
        "ag_management_ghg_2050_difference_from_core.csv",
    ]
    rows = []
    for run in RUN_LABELS:
        folder_exists = (inputs.outputs_root / run).exists()
        found_in: List[str] = []
        for sp in summaries:
            if not sp.exists():
                continue
            try:
                df = pd.read_csv(sp, usecols=["scenario"])
                if (df["scenario"] == run).any():
                    found_in.append(str(sp))
            except Exception:
                pass
        map_ready = bool(found_in) and run != "Run_G0001"
        note = ("Map-ready" if map_ready else
                "Reference run, never a difference scenario" if run == "Run_G0001"
                else "Folder exists but no dashboard-ready summary rows generated")
        rows.append({
            "run": run,
            "folder_exists": folder_exists,
            "map_ready": map_ready,
            "found_in_summary_files": ";".join(found_in),
            "note": note,
        })
    write_csv(inputs.report_root / "00_metadata" / "run_g_map_readiness.csv",
              pd.DataFrame(rows), "map_readiness")


def main() -> int:
    ap = argparse.ArgumentParser(description="Build CMA workshop dashboard CSVs from Run_G outputs.")
    ap.add_argument("--outputs", default=r"C:\LUTO_CMA\outputs",
                    help="Folder containing Run_Gxxxx subfolders.")
    ap.add_argument("--report-dir", default=r"C:\LUTO_CMA\cma_workshop_reports_v3",
                    help="Folder to write summary CSVs into.")
    args = ap.parse_args()

    inputs = Inputs(outputs_root=Path(args.outputs), report_root=Path(args.report_dir))
    inputs.report_root.mkdir(parents=True, exist_ok=True)
    print(f"[build] outputs root = {inputs.outputs_root}")
    print(f"[build] report root  = {inputs.report_root}")

    build_metadata(inputs)

    if not inputs.outputs_root.exists():
        print(f"[build] outputs root not found: {inputs.outputs_root}", file=sys.stderr)
        write_audit(inputs)
        write_map_readiness(inputs)
        return 1

    print("[build] reading raw CSVs across all runs/years (this can take a moment)...")
    frames = collect_all(inputs)
    for k, v in frames.items():
        audit("info", "frame_size", name=k, rows=len(v))

    build_landuse_composition(inputs, frames)
    build_non_ag_outputs(inputs, frames)
    build_environmental_mixed(inputs, frames)
    build_ag_switches(inputs, frames)
    build_production(inputs, frames)
    build_ag_management_ghg(inputs, frames)
    build_biodiversity(inputs, frames)
    build_water(inputs, frames)
    build_profit(inputs, frames)
    write_audit(inputs)
    write_map_readiness(inputs)
    print("[build] done.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
