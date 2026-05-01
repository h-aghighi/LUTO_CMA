# LUTO CMA/NRM Decision-Support Dashboard (v3 rebuild)

Offline, stakeholder-facing decision-support dashboard for LUTO scenario analysis,
built around the Run_G feasibility/sensitivity experiment for the CMA workshop.

The dashboard is **map-first, decision-first, visual-first**. Tables are audit
material only and live behind an Analysis-mode accordion.

## Folder layout

```
C:\LUTO_CMA
├── outputs
│   ├── Run_G0001 .. Run_G0010              raw LUTO outputs (out_YYYY/*.csv)
│   └── Regions
│       └── ASGS_2011\NRM_regions.shp       NRM/CMA boundaries (pyshp-readable)
├── cma_workshop_reports_v3                 dashboard-ready summary CSVs
│   ├── 00_metadata
│   ├── 02_landuse_composition
│   ├── 03_non_ag_land_uses
│   ├── 04_environmental_mixed_locations
│   ├── 05_transitions
│   ├── 06_major_commodity_switches
│   ├── 07_production_hotspots
│   ├── 08_ag_management_ghg
│   ├── 09_biodiversity
│   ├── 10_water
│   └── 11_economics
├── Gorubi
│   └── NECMA_GBCMA_feasibility_pack        12-run feasibility diagnostics
├── cma_workshop_interactive
│   ├── cma_dashboard_final_with_log_analytics.html   final offline dashboard
│   └── dashboard_data_quality_report.txt             audit report
├── prepare_luto_feasibility_pack.py
├── build_cma_workshop_reports_from_Run_G_folders.py
├── make_cma_dashboard_final.py
├── run_all_cma_dashboard.ps1
├── requirements.txt
└── README.md
```

## Run order

```powershell
cd C:\LUTO_CMA
pip install -r requirements.txt
.\run_all_cma_dashboard.ps1
```

The PowerShell runner executes:

1. `prepare_luto_feasibility_pack.py` — Run_G log parsing → feasibility CSVs + brief.
2. `build_cma_workshop_reports_from_Run_G_folders.py` — raw Run_G outputs → summary CSVs.
3. `make_cma_dashboard_final.py` — CSVs + shapefile → single offline HTML.
4. Opens the dashboard in your default browser.

All output paths stay inside `C:\LUTO_CMA`. The pipeline never writes to
`C:\luto_analysis_package`.

## Run_G scenario system

The dashboard uses **only** these paired comparisons. Run_G0001 is the
reference/control and is never shown as a difference scenario.

| Comparison              | Short name                                        | Water region        | Bio scope        | Targets        |
|-------------------------|---------------------------------------------------|---------------------|------------------|----------------|
| Run_G0002 − Run_G0001   | Australia-scope ECNES effect                      | Drainage Division   | Australia        | NVIS + ECNES   |
| Run_G0004 − Run_G0001   | Regional NVIS scope effect                        | Drainage Division   | NECMA + GBCMA    | NVIS           |
| Run_G0008 − Run_G0002   | Water-region effect under Australia-scope ECNES   | River Region        | Australia        | NVIS + ECNES   |
| Run_G0010 − Run_G0004   | Water-region effect under regional NVIS           | River Region        | NECMA + GBCMA    | NVIS           |

The dashboard never says "Run_G0002 compared with Run_0003" — that
interpretation belonged to the earlier workshop scenarios (Run_0003 / Run_0010
/ Run_0017) and is not used for the Run_G dashboard.

## 12-run feasibility experiment

ECNES at NECMA/GBCMA regional scope is the binding issue: regional ECNES runs
(G0005, G0006, G0011, G0012) are infeasible at 2050. Water-region choice does
not appear to drive feasibility. SNES does not add separate infeasibility
beyond ECNES. Australia-scope biodiversity constraints are feasible. **Infeasible
runs are never shown as valid 2050 mapped outcomes.**

## Dashboard architecture

Body layout (per brief §9):

```html
<body class="mode-decision">
  <header id="dashboardHeader"></header>
  <section id="topToolbar"></section>
  <section id="workshopFocusStrip"></section>
  <div id="mainDecisionGrid">
    <section id="mapSection"></section>
    <aside id="selectedRegionPanel"></aside>
  </div>
  <section id="visualAnalysisPanel"></section>
  <section id="decisionSummaryPanel"></section>
  <section id="evidenceTablesPanel" class="analysis-only"></section>
  <section id="technicalAppendixPanel" class="technical-only"></section>
</body>
```

Modes (single selector, not separate checkboxes):

- **Decision** (default) — focus cards, map, selected-region decision panel,
  decision flags, auto narrative, question-specific charts, short caveats.
- **Presentation** — map, focus cards, selected-region summary, top messages,
  one or two charts. No tables, CSV links, technical caveats, or appendix.
- **Analysis** — everything: charts, evidence tables, CSV links, technical
  appendix, feasibility diagnostics, audit notes.

CSS hides analysis-only and technical-only sections in non-Analysis modes:

```css
body.mode-decision .analysis-only,
body.mode-decision .technical-only,
body.mode-decision .long-table,
body.mode-decision .csv-link { display: none !important; }
body.mode-presentation .analysis-only,
body.mode-presentation .technical-only,
body.mode-presentation .long-table,
body.mode-presentation .csv-link,
body.mode-presentation .compact-warning { display: none !important; }
```

## Default state on open

- Mode: **Decision**
- Question: CMA-focused QA
- Paired comparison: **Run_G0002 − Run_G0001** (Australia-scope ECNES effect)
- Indicator: **Non-ag Carbon & Environmental change**
- Selected region: **Goulburn Broken**
- Focus regions: **National, North East, Goulburn Broken**

The first screen shows header, toolbar, focus strip, map, and the
selected-region decision panel. **No large evidence tables visible on load.**

## Data interpretation rules

- **Paired difference** values are `comparison_value − reference_value`.
  Columns: `reference_value`, `comparison_value`, `absolute_change`,
  `relative_change_percent`. The dashboard reader also accepts the legacy
  `core_value` / `scenario_value` names so the dashboard can be re-rendered on
  pre-existing CSVs without re-running the converter.
- **Trajectories** show raw scenario values through time, **not** paired
  differences, and are labelled "Raw scenario values, not paired differences."
- **National rows** (`NATIONAL`, `AUSTRALIA`) are excluded from regional map
  scaling, ranking, top-region lists, and outlier detection, but retained as
  benchmarks and as national-context reference for classification.
- **Colour logic**: ordinary differences green for positive / orange-brown for
  negative. GHG/abatement colour is **reversed** (negative = stronger
  abatement = green, positive = weaker abatement = orange-brown). Magnitudes
  use a sequential pale-to-dark scale. No-data is light grey.
- **Resolution caveat**: NRM/CMA-level summaries can identify between-region
  differences, regional concentration, hotspot changes, and trade-offs. They
  cannot prove within-CMA clustering, north/south movement inside Goulburn
  Broken, patch-level relocation, or pixel-level hotspots.

## National-context classification

For every substantial change in North East or Goulburn Broken the dashboard
classifies the regional value `R` against the national value `N` as:

- **National/system-wide** — same sign, `N` materially large, `R` not
  disproportionately large vs. national pattern.
- **Regional amplification** — same sign, `N` material, `R` unusually large
  vs. other regions or its own baseline/share.
- **Region-specific** — `R` materially large but `N` small, opposite-sign,
  or weak.
- **Ambiguous** — data missing, indicator definition unclear, regional totals
  unavailable, feasibility uncertain.

Materiality thresholds are tunable in `make_cma_dashboard_final.py`
(`MATERIALITY_HA`, `MATERIALITY_WATER_ML`, `MATERIALITY_PROFIT_DOLLARS`,
`MATERIALITY_GHG_TCO2E`).

## Indicator metadata

Every indicator carries the schema (brief §13):

```python
{
  "id": "nonag_carbon_env_change",
  "label": "Non-ag Carbon & Environmental change",
  "unit": "ha",
  "value_type": "paired_difference",
  "source_csv": "03_non_ag_land_uses/non_ag_landuse_2050_difference_from_core.csv",
  "scale_type": "diverging",
  "favourable_direction": "positive",
  "interpretation": "Aggregated change across non-ag land uses mapped to Carbon & Environmental.",
  "national_benchmark": True,
  "default_question": "cma_qa",
}
```

## Quality checks

`make_cma_dashboard_final.py` writes
`cma_workshop_interactive\dashboard_data_quality_report.txt` listing pass/fail
for every brief acceptance criterion (no `MISSING_SCENARIO`, no `Run_G compared
with Run_0003`, GHG reversed colour applied, evidence tables hidden in Decision
mode, focus strip contains the three required regions, infeasible runs not
mapped at 2050, etc.). Failures print warnings during build.

## Acceptance criteria (brief §20)

The dashboard is acceptable only if all of:

1. Opens in Decision mode, not Analysis mode.
2. No large tables visible on load.
3. Paired comparison dropdown uses full labels.
4. Focus strip shows National, North East, and Goulburn Broken.
5. Map occupies the main visual space.
6. Selected-region panel starts with decision flags and auto narrative.
7. Question-specific visual panel is visible before any tables.
8. Non-ag question shows driver bars.
9. Environmental/mixed question shows regional shift bars or matrix.
10. Ag-switch question shows Sankey/flow visual and pathway bars.
11. Production question shows production change bars/heatmap.
12. GHG question shows total GHG card and diverging solution bars.
13. Trade-off question shows traffic-light card and scatterplot.
14. Feasibility question shows solver matrix and logic diagram.
15. Tables are collapsed and analysis-only.
16. No text says Run_G scenarios are compared with Run_0003.
17. No section claims within-CMA clustering or north/south relocation from
    CMA-level data.
18. Infeasible runs are never shown as valid 2050 mapped outcomes.

## Stack constraints

Python: pandas, numpy, pyshp (= `shapefile`), openpyxl. **No GeoPandas, no
pyogrio, no PROJ-dependent geospatial stack.** The dashboard HTML is a single
self-contained file: inline SVG, inline CSS, vanilla JavaScript. No external
JS/CSS libraries, no online tiles, no PNG map images.
