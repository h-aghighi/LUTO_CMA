#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
prepare_luto_feasibility_pack.py
================================

Build the NECMA / GBCMA 12-run feasibility diagnostic pack for the CMA workshop
dashboard. Reads any available run.log / gurobi.log / out_YYYY/ folders under
``C:\\LUTO_CMA`` and writes the standard feasibility pack to
``C:\\LUTO_CMA\\Gorubi\\NECMA_GBCMA_feasibility_pack``.

This script is deliberately tolerant: if logs are missing for a run it falls
back to the documented expected-status registry (the 12-run experiment metadata
agreed with Jinzhu Wang) and marks the source as "registry" so downstream
consumers know which rows came from logs vs. from registry.

Outputs (per brief §2):
    01_solver_status_by_year.csv
    02_parsed_run_log_summary.csv
    03_feasibility_matrix.csv
    04_valid_output_register.csv
    05_feasible_control_comparisons.csv
    06_missing_failed_run_diagnostics_request.csv
    07_gurobi_log_summary.csv
    08_summary_for_jo.txt
    NECMA_GBCMA_feasibility_brief.xlsx

Usage::

    python prepare_luto_feasibility_pack.py \
        --input  C:\\LUTO_CMA \
        --output C:\\LUTO_CMA\\Gorubi\\NECMA_GBCMA_feasibility_pack
"""

from __future__ import annotations

import argparse
import csv
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

try:
    import pandas as pd  # noqa: F401  (only used for the .xlsx brief)
except Exception:  # pragma: no cover
    pd = None  # type: ignore

# ---------------------------------------------------------------------------
# 12-run experiment metadata (frozen per brief §5).
# Keep this dict synchronised with COMPARISON_META in make_cma_dashboard_final.
# ---------------------------------------------------------------------------

EXPECTED_RUNS: List[Dict[str, Any]] = [
    {"run_id": "Run_G0001", "label": "drain_aus_nvis",                  "water_region": "Drainage Division", "bio_scope": "Australia",      "targets": "NVIS",                "expected_status": "optimal"},
    {"run_id": "Run_G0002", "label": "drain_aus_nvis_ecnes",            "water_region": "Drainage Division", "bio_scope": "Australia",      "targets": "NVIS + ECNES",        "expected_status": "optimal"},
    {"run_id": "Run_G0003", "label": "drain_aus_nvis_ecnes_snes",       "water_region": "Drainage Division", "bio_scope": "Australia",      "targets": "NVIS + ECNES + SNES", "expected_status": "solver optimal, report interrupted"},
    {"run_id": "Run_G0004", "label": "drain_nrm_nvis",                  "water_region": "Drainage Division", "bio_scope": "NECMA + GBCMA",  "targets": "NVIS",                "expected_status": "optimal"},
    {"run_id": "Run_G0005", "label": "drain_nrm_nvis_ecnes",            "water_region": "Drainage Division", "bio_scope": "NECMA + GBCMA",  "targets": "NVIS + ECNES",        "expected_status": "infeasible at 2050"},
    {"run_id": "Run_G0006", "label": "drain_nrm_nvis_ecnes_snes",       "water_region": "Drainage Division", "bio_scope": "NECMA + GBCMA",  "targets": "NVIS + ECNES + SNES", "expected_status": "infeasible at 2050"},
    {"run_id": "Run_G0007", "label": "river_aus_nvis",                  "water_region": "River Region",      "bio_scope": "Australia",      "targets": "NVIS",                "expected_status": "optimal, but may be unavailable locally"},
    {"run_id": "Run_G0008", "label": "river_aus_nvis_ecnes",            "water_region": "River Region",      "bio_scope": "Australia",      "targets": "NVIS + ECNES",        "expected_status": "optimal"},
    {"run_id": "Run_G0009", "label": "river_aus_nvis_ecnes_snes",       "water_region": "River Region",      "bio_scope": "Australia",      "targets": "NVIS + ECNES + SNES", "expected_status": "solver optimal, report interrupted"},
    {"run_id": "Run_G0010", "label": "river_nrm_nvis",                  "water_region": "River Region",      "bio_scope": "NECMA + GBCMA",  "targets": "NVIS",                "expected_status": "optimal"},
    {"run_id": "Run_G0011", "label": "river_nrm_nvis_ecnes",            "water_region": "River Region",      "bio_scope": "NECMA + GBCMA",  "targets": "NVIS + ECNES",        "expected_status": "infeasible at 2050"},
    {"run_id": "Run_G0012", "label": "river_nrm_nvis_ecnes_snes",       "water_region": "River Region",      "bio_scope": "NECMA + GBCMA",  "targets": "NVIS + ECNES + SNES", "expected_status": "infeasible at 2050"},
]

# Map-ready paired comparisons (brief §4.2).
PAIRED_COMPARISONS: List[Dict[str, str]] = [
    {"comparison_run": "Run_G0002", "reference_run": "Run_G0001",
     "label": "Run_G0002 - Run_G0001 | Australia-scope ECNES effect"},
    {"comparison_run": "Run_G0004", "reference_run": "Run_G0001",
     "label": "Run_G0004 - Run_G0001 | Regional NVIS scope effect"},
    {"comparison_run": "Run_G0008", "reference_run": "Run_G0002",
     "label": "Run_G0008 - Run_G0002 | Water-region effect under Australia-scope ECNES"},
    {"comparison_run": "Run_G0010", "reference_run": "Run_G0004",
     "label": "Run_G0010 - Run_G0004 | Water-region effect under regional NVIS"},
]

# ---------------------------------------------------------------------------
# Log parsing
# ---------------------------------------------------------------------------

GUROBI_OPTIMAL_RE = re.compile(r"Optimal\s+solution\s+found", re.IGNORECASE)
GUROBI_INFEASIBLE_RE = re.compile(r"Model\s+is\s+infeasible", re.IGNORECASE)
GUROBI_OBJ_RE = re.compile(r"Best\s+objective\s+([\-0-9.eE+]+)", re.IGNORECASE)
GUROBI_GAP_RE = re.compile(r"gap\s+([0-9.]+)%", re.IGNORECASE)
GUROBI_TIME_RE = re.compile(r"Solving\s+time\s*=\s*([\-0-9.eE+]+)\s*s", re.IGNORECASE)
GUROBI_PRESOLVE_RE = re.compile(r"Presolve.*?(\d+)\s+rows.*?(\d+)\s+columns", re.IGNORECASE)
GUROBI_BARRIER_RE = re.compile(r"Barrier\s+performed\s+(\d+)\s+iterations", re.IGNORECASE)
YEAR_HEADER_RE = re.compile(r"(?:Solving|Year|Step)\s*[=:]?\s*(20\d{2})")
RUN_ID_RE = re.compile(r"(Run_G\d{4})")


@dataclass
class RunLogSummary:
    run_id: str
    log_path: str = ""
    optimal_years: List[int] = field(default_factory=list)
    infeasible_years: List[int] = field(default_factory=list)
    last_objective: Optional[float] = None
    total_solve_time_s: Optional[float] = None
    barrier_iterations: int = 0
    raw_lines: int = 0
    notes: str = ""


def find_run_logs(input_root: Path, run_id: str) -> List[Path]:
    """Find any run.log / gurobi.log / *.log files associated with a run."""
    if not input_root.exists():
        return []
    candidates: List[Path] = []
    # outputs/Run_Gxxxx/*.log
    run_dir = input_root / "outputs" / run_id
    if run_dir.exists():
        for p in run_dir.rglob("*.log"):
            candidates.append(p)
        for p in run_dir.rglob("*stdout*"):
            candidates.append(p)
        for p in run_dir.rglob("*stderr*"):
            candidates.append(p)
    # input_root/run_id_*.log or run_id/*.log
    for p in input_root.glob(f"{run_id}*.log"):
        candidates.append(p)
    for p in input_root.glob(f"**/{run_id}*.log"):
        if p not in candidates:
            candidates.append(p)
    # de-duplicate, preserve order
    seen: set = set()
    out: List[Path] = []
    for p in candidates:
        if p in seen:
            continue
        seen.add(p)
        out.append(p)
    return out


def parse_log(run_id: str, log_path: Path) -> RunLogSummary:
    s = RunLogSummary(run_id=run_id, log_path=str(log_path))
    try:
        text = log_path.read_text(encoding="utf-8", errors="replace")
    except Exception as exc:
        s.notes = f"unreadable: {exc}"
        return s
    lines = text.splitlines()
    s.raw_lines = len(lines)
    current_year: Optional[int] = None
    for ln in lines:
        m = YEAR_HEADER_RE.search(ln)
        if m:
            try:
                current_year = int(m.group(1))
            except ValueError:
                current_year = None
        if GUROBI_OPTIMAL_RE.search(ln) and current_year:
            if current_year not in s.optimal_years:
                s.optimal_years.append(current_year)
        if GUROBI_INFEASIBLE_RE.search(ln) and current_year:
            if current_year not in s.infeasible_years:
                s.infeasible_years.append(current_year)
        m_obj = GUROBI_OBJ_RE.search(ln)
        if m_obj:
            try:
                s.last_objective = float(m_obj.group(1))
            except ValueError:
                pass
        m_t = GUROBI_TIME_RE.search(ln)
        if m_t:
            try:
                s.total_solve_time_s = (s.total_solve_time_s or 0.0) + float(m_t.group(1))
            except ValueError:
                pass
        if GUROBI_BARRIER_RE.search(ln):
            try:
                s.barrier_iterations += int(GUROBI_BARRIER_RE.search(ln).group(1))
            except (AttributeError, ValueError):
                pass
    return s


def has_2050_outputs(input_root: Path, run_id: str) -> bool:
    p = input_root / "outputs" / run_id / "out_2050"
    return p.exists() and any(p.iterdir())


# ---------------------------------------------------------------------------
# CSV writers
# ---------------------------------------------------------------------------

def write_csv(path: Path, header: Iterable[str], rows: Iterable[Iterable[Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(list(header))
        for r in rows:
            w.writerow(list(r))


def merge_status(parsed: Optional[RunLogSummary], expected: Dict[str, Any]) -> Tuple[str, str, str]:
    """
    Return (resolved_status, source, notes).
    Priority:
      - if logs say infeasible at 2050 -> "infeasible at 2050" (source: log)
      - if logs say all optimal up to 2050 -> "optimal" (source: log)
      - else fall back to registry expected_status (source: registry)
    """
    if parsed and (parsed.optimal_years or parsed.infeasible_years):
        if 2050 in parsed.infeasible_years:
            return "infeasible at 2050", "log", "Gurobi log records 2050 infeasibility."
        if 2050 in parsed.optimal_years:
            return "optimal", "log", "Gurobi log records 2050 optimal."
        if parsed.optimal_years:
            return "partial-optimal", "log", f"Optimal years observed: {parsed.optimal_years}; no 2050 marker."
    return expected["expected_status"], "registry", "No log evidence; falling back to expected registry status."


# ---------------------------------------------------------------------------
# Output builders
# ---------------------------------------------------------------------------

def build_outputs(input_root: Path, output_dir: Path) -> Dict[str, Path]:
    output_dir.mkdir(parents=True, exist_ok=True)

    parsed: Dict[str, RunLogSummary] = {}
    for run in EXPECTED_RUNS:
        rid = run["run_id"]
        logs = find_run_logs(input_root, rid)
        if not logs:
            continue
        # parse the first log we find that matches that run
        parsed[rid] = parse_log(rid, logs[0])

    # 02_parsed_run_log_summary.csv
    p2 = output_dir / "02_parsed_run_log_summary.csv"
    rows2: List[List[Any]] = []
    for run in EXPECTED_RUNS:
        rid = run["run_id"]
        s = parsed.get(rid)
        rows2.append([
            rid,
            run["label"],
            s.log_path if s else "",
            ";".join(str(y) for y in (s.optimal_years if s else [])),
            ";".join(str(y) for y in (s.infeasible_years if s else [])),
            s.last_objective if s else "",
            s.total_solve_time_s if s else "",
            s.barrier_iterations if s else 0,
            s.raw_lines if s else 0,
            s.notes if s else "no log file found",
        ])
    write_csv(p2,
              ["run_id", "label", "log_path", "optimal_years", "infeasible_years",
               "last_objective", "total_solve_time_s", "barrier_iterations",
               "raw_lines", "notes"],
              rows2)

    # 01_solver_status_by_year.csv (long form)
    p1 = output_dir / "01_solver_status_by_year.csv"
    rows1: List[List[Any]] = []
    years_to_check = [2020, 2025, 2030, 2035, 2040, 2045, 2050]
    for run in EXPECTED_RUNS:
        rid = run["run_id"]
        s = parsed.get(rid)
        for y in years_to_check:
            status = "unknown"
            source = "registry"
            if s:
                if y in s.infeasible_years:
                    status, source = "infeasible", "log"
                elif y in s.optimal_years:
                    status, source = "optimal", "log"
            else:
                if y == 2050 and "infeasible" in run["expected_status"]:
                    status = "infeasible"
                elif "optimal" in run["expected_status"]:
                    status = "optimal"
            rows1.append([rid, run["label"], y, status, source])
    write_csv(p1, ["run_id", "label", "year", "status", "source"], rows1)

    # 03_feasibility_matrix.csv (one row per run)
    p3 = output_dir / "03_feasibility_matrix.csv"
    rows3: List[List[Any]] = []
    for run in EXPECTED_RUNS:
        rid = run["run_id"]
        s = parsed.get(rid)
        resolved, src, note = merge_status(s, run)
        valid_2050 = "infeasible" not in resolved
        out_2050 = has_2050_outputs(input_root, rid)
        map_valid = valid_2050 and out_2050
        rows3.append([
            rid, run["label"], run["water_region"], run["bio_scope"], run["targets"],
            run["expected_status"], resolved, src,
            "yes" if out_2050 else "no",
            "yes" if map_valid else "no",
            note,
        ])
    write_csv(p3,
              ["run_id", "label", "water_region", "bio_scope", "targets",
               "expected_status", "resolved_status", "source",
               "has_out_2050", "valid_for_2050_mapping", "notes"],
              rows3)

    # 04_valid_output_register.csv
    p4 = output_dir / "04_valid_output_register.csv"
    rows4: List[List[Any]] = []
    for run in EXPECTED_RUNS:
        rid = run["run_id"]
        out_2050 = has_2050_outputs(input_root, rid)
        s = parsed.get(rid)
        resolved, src, note = merge_status(s, run)
        rows4.append([
            rid,
            run["label"],
            run["water_region"],
            run["bio_scope"],
            run["targets"],
            "yes" if out_2050 else "no",
            resolved,
            "yes" if (out_2050 and "infeasible" not in resolved) else "no",
            "Use only when valid_for_2050_mapping=yes" if "infeasible" in resolved else "Use freely",
        ])
    write_csv(p4,
              ["run_id", "label", "water_region", "bio_scope", "targets",
               "has_out_2050", "resolved_status", "valid_for_2050_mapping", "dashboard_use"],
              rows4)

    # 05_feasible_control_comparisons.csv (paired comparisons used for maps)
    p5 = output_dir / "05_feasible_control_comparisons.csv"
    rows5: List[List[Any]] = []
    by_id = {r["run_id"]: r for r in EXPECTED_RUNS}
    for c in PAIRED_COMPARISONS:
        ref = by_id[c["reference_run"]]
        cmp = by_id[c["comparison_run"]]
        ref_status, _, _ = merge_status(parsed.get(ref["run_id"]), ref)
        cmp_status, _, _ = merge_status(parsed.get(cmp["run_id"]), cmp)
        valid = ("infeasible" not in ref_status) and ("infeasible" not in cmp_status)
        rows5.append([
            c["comparison_run"], c["reference_run"], c["label"],
            ref["water_region"], ref["bio_scope"], ref["targets"],
            cmp["water_region"], cmp["bio_scope"], cmp["targets"],
            ref_status, cmp_status,
            "yes" if valid else "no",
        ])
    write_csv(p5,
              ["comparison_run", "reference_run", "comparison_label",
               "ref_water_region", "ref_bio_scope", "ref_targets",
               "cmp_water_region", "cmp_bio_scope", "cmp_targets",
               "ref_status", "cmp_status", "valid_for_map"],
              rows5)

    # 06_missing_failed_run_diagnostics_request.csv
    p6 = output_dir / "06_missing_failed_run_diagnostics_request.csv"
    rows6: List[List[Any]] = []
    for run in EXPECTED_RUNS:
        rid = run["run_id"]
        s = parsed.get(rid)
        resolved, src, _ = merge_status(s, run)
        if ("infeasible" in resolved) or (src == "registry"):
            asks: List[str] = []
            if "infeasible" in resolved:
                asks.append("Provide gurobi.log up to first infeasible year.")
                asks.append("Provide IIS / unbounded ray output if available.")
                asks.append("Provide last feasible year output snapshot.")
            if src == "registry":
                asks.append("No log file located locally; share run.log + gurobi.log to confirm status.")
            rows6.append([rid, run["label"], run["water_region"], run["bio_scope"],
                          run["targets"], resolved, src, " | ".join(asks)])
    write_csv(p6,
              ["run_id", "label", "water_region", "bio_scope", "targets",
               "resolved_status", "source", "diagnostics_requested"],
              rows6)

    # 07_gurobi_log_summary.csv (compact summary of any parsed gurobi-style logs)
    p7 = output_dir / "07_gurobi_log_summary.csv"
    rows7: List[List[Any]] = []
    for run in EXPECTED_RUNS:
        rid = run["run_id"]
        s = parsed.get(rid)
        if not s:
            continue
        rows7.append([
            rid, s.log_path, len(s.optimal_years), len(s.infeasible_years),
            s.last_objective if s.last_objective is not None else "",
            s.total_solve_time_s if s.total_solve_time_s is not None else "",
            s.barrier_iterations,
        ])
    write_csv(p7,
              ["run_id", "log_path", "n_optimal_years", "n_infeasible_years",
               "last_objective", "total_solve_time_s", "barrier_iterations"],
              rows7)

    # 08_summary_for_jo.txt
    p8 = output_dir / "08_summary_for_jo.txt"
    lines = []
    lines.append("LUTO 12-run feasibility summary — NECMA / GBCMA workshop")
    lines.append("=" * 70)
    lines.append("")
    lines.append("Map-ready paired comparisons (Run_G0001 is reference/control, never a")
    lines.append("difference scenario):")
    for c in PAIRED_COMPARISONS:
        lines.append(f"  - {c['label']}")
    lines.append("")
    lines.append("Resolved status by run (log if available, otherwise registry):")
    for run in EXPECTED_RUNS:
        s = parsed.get(run["run_id"])
        resolved, src, _ = merge_status(s, run)
        lines.append(f"  {run['run_id']:9s}  {run['label']:32s}  {resolved:38s} [{src}]")
    lines.append("")
    lines.append("Scientific interpretation (brief §5):")
    lines.append("  - ECNES at NECMA/GBCMA regional scope is the binding issue.")
    lines.append("  - Water-region choice does not appear to affect feasibility.")
    lines.append("  - SNES does not create a separate feasibility problem beyond ECNES.")
    lines.append("  - Australia-scope biodiversity constraints are feasible.")
    lines.append("  - Infeasibility appears at 2050: late-horizon binding pattern.")
    lines.append("")
    lines.append("Dashboard rule: infeasible runs are never shown as valid 2050 mapped outcomes.")
    p8.write_text("\n".join(lines), encoding="utf-8")

    # Excel brief — combines the above into one workbook for sharing
    pxlsx = output_dir / "NECMA_GBCMA_feasibility_brief.xlsx"
    if pd is not None:
        try:
            with pd.ExcelWriter(pxlsx, engine="openpyxl") as xw:
                pd.read_csv(p3).to_excel(xw, sheet_name="feasibility_matrix", index=False)
                pd.read_csv(p1).to_excel(xw, sheet_name="solver_status_by_year", index=False)
                pd.read_csv(p2).to_excel(xw, sheet_name="parsed_run_log_summary", index=False)
                pd.read_csv(p4).to_excel(xw, sheet_name="valid_output_register", index=False)
                pd.read_csv(p5).to_excel(xw, sheet_name="paired_comparisons", index=False)
                if p6.exists() and p6.stat().st_size > 0:
                    pd.read_csv(p6).to_excel(xw, sheet_name="diagnostics_request", index=False)
                if p7.exists() and p7.stat().st_size > 0:
                    pd.read_csv(p7).to_excel(xw, sheet_name="gurobi_log_summary", index=False)
        except Exception as exc:
            print(f"[warn] could not write {pxlsx}: {exc}", file=sys.stderr)
    else:
        print("[info] pandas not importable; skipping NECMA_GBCMA_feasibility_brief.xlsx",
              file=sys.stderr)

    return {
        "01": p1, "02": p2, "03": p3, "04": p4, "05": p5,
        "06": p6, "07": p7, "08": p8, "xlsx": pxlsx,
    }


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main() -> int:
    ap = argparse.ArgumentParser(description="Build NECMA/GBCMA feasibility pack.")
    ap.add_argument("--input", default=r"C:\LUTO_CMA",
                    help="Folder containing logs and outputs/Run_Gxxxx subfolders.")
    ap.add_argument("--output", default=r"C:\LUTO_CMA\Gorubi\NECMA_GBCMA_feasibility_pack",
                    help="Folder to write the feasibility pack into.")
    args = ap.parse_args()

    in_root = Path(args.input)
    out_dir = Path(args.output)
    print(f"[feasibility] input root  = {in_root}")
    print(f"[feasibility] output root = {out_dir}")
    paths = build_outputs(in_root, out_dir)
    for k, v in paths.items():
        print(f"  {k:>4s}  {v}")
    print("[feasibility] done.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
