# 311 Equity Lens

Visualizing reporting propensity, need, and response-time disparities in NYC 311 service requests (2019-2024).
NYU Tandon, CS-GY 6313 Information Visualization, final project (Ashik M John).

**Live demo: <https://ashik-ece.github.io/InfoViz-Final-Project/>** (static version, runs in the browser; no install).

A Python / Plotly Dash dashboard of linked views, one per question: where, how long, when, and what else. A raw count of 311 requests is a poor guide to where problems are; this tool
shows **what residents report** relative to population, **what inspectors confirmed** (HPD violations) and **how fast agencies respond**.

![dashboard](docs/screenshots/04_heat_complaints_vs_violations_full_dashboard.jpg)

## Run it (about 2 minutes, no download needed)
`data/processed/` is committed, so the app runs straight after installing dependencies.

```bash
python3.12 -m venv .venv && source .venv/bin/activate      # or: make setup (uses uv)
pip install -r requirements.txt
python app.py                                              # open http://127.0.0.1:8050
```
If port 8050 is busy, run `PORT=8051 python app.py`.

## Static web version (GitHub Pages)
`site/` is a browser-only port of the dashboard with the same views, layers, encodings, linked brushing, summary and
CSV table. It does not need a Python server. `python -m src.export_static` (or `make site`) pre-aggregates the 6.1M requests
into about 5 MB of compressed arrays in `site/data/`. `site/js/app.js` recomputes the Poisson-Gamma surprise and every view
from those arrays, using `site/js/stats.js`, a port of `src/stats.py` that `tests/test_static_site.py` checks against the Python results.
Counts, rates, surprise and confidence intervals match the Dash app. Response-time medians, percentiles and ECDFs are
interpolated from log-spaced bins (about 19% wide), so they can differ from the exact values by a few hours.
Preview it locally with `make serve-site`. Each push to `main` that changes `site/` redeploys it through
`.github/workflows/pages.yml`.

## Using it
1. **Pick a problem** (complaint type), and if you like, years or a borough. The map shows where requests are unusual: orange tracts ask more often than their population predicts, purple tracts less often, grey with × means too little data to judge.
2. **Change the map** with the controls on it: *Show* (complaints filed, time to close, violations, complaints vs violations) and *Colour by* (compared with expected, per 100k residents, raw count). **Pin** one colouring and **Flick** (or press F) to swap between two without losing zoom or selection.
3. **Select** by clicking tracts, dragging a box or lasso, or typing a name into **Find a neighbourhood**. *In plain words* then gives the observed and expected counts, and the tabs follow the selection: **how long** requests take (gap between income thirds, or full curves), **when** they come in (calendar), **what else** is reported there (six complaint types) and **who files more**: the median tract in each third of income, or of households with limited English, against the typical tract for all six problems, with likely ranges and a line on how far the thirds themselves can be trusted.
4. The **data table** (export CSV) repeats the map values with observed and expected counts, so nothing depends on colour or hover alone.

Example: *Street condition, compared with expected*: Staten Island and eastern Queens are orange, the Bronx and central Brooklyn purple. Requests per 100k residents rise from 442 in the lowest-income third of tracts to 899 in the highest, but per km of street the difference is only 1.15x, because higher-income tracts have more street per resident. *Heat / hot water* shows the opposite sign, and a further layer compares heat complaints with HPD violations.

## User study
A timed, browser-only study compares the raw-count, rate and surprise maps (error rate and time), then runs three
dashboard tasks and the System Usability Scale: `site/study/`. Design and procedure are in `study/protocol.md`;
`python -m study.analyze` scores the returned files.

## Rebuild the data from scratch (about 40 min, ~800 MB raw)
```bash
python -m src.fetch_tracts_acs     # 2020 tract boundaries (NYC Open Data) + ACS 5-year demographics (Census Reporter API)
python -m src.fetch_hpd            # HPD heat / hot-water violations + MapPLUTO lot centroids (to place violations)
python -m src.fetch_311            # 311 requests, one CSV per type-month, resumable
python -m src.fetch_streets        # street centerlines -> street length per tract
python -m src.build_dataset        # clean, geocode to tracts, write data/processed/ and assets/tracts_simplified.geojson
```
(`make data` runs all five and re-exports the web version. `make analysis` then recomputes the quoted findings and
result figures.) No API keys are needed. `data/raw/` is git-ignored; `data/processed/` is committed.

## Project layout
```
app.py                   Dash layout and callbacks (assets/ holds its stylesheet and the F-key shortcut)
src/config.py            complaint types, years, thresholds
src/fetch_*.py           downloaders (resumable)
src/build_dataset.py     cleaning, tract assignment, aggregation, quality_report.json
src/stats.py             Poisson-Gamma smoothing and Bayesian surprise
src/check_need_proxy.py  how often a heat violation follows a 311 request at the same lot
src/groups.py            group-versus-median ratios, order-statistic intervals, survey-error redraws
src/findings.py          every number quoted about the data -> data/processed/findings.json
src/report_figures.py    static result figures -> docs/figures/
src/data.py              query layer (map layers, selection-driven views)
src/export_static.py     aggregates for the static site -> site/data/
site/                    static GitHub Pages version (index.html, js/app.js, js/stats.js, vendored plotly.js)
src/figures.py           Plotly figures; src/insights.py auto-generated text; src/palette.py colours
study/                   user study: protocol, stimulus builder, answer key, analysis
tests/                   pytest: statistics, cleaning rules, data-layer invariants, study material
check_accessibility.py   colour-vision / contrast report -> docs/accessibility.md
docs/design.md           channel table, design decisions, data-cleaning log
docs/stand-ins.md        what stands in for what (income, language, violations, street length), and how far to trust each
docs/related_work.md     literature and tool survey
docs/performance.md      timings (python -m src.benchmark reruns the server side)
docs/screenshots/        screenshots of the dashboard states
abstract/                Phase A abstract (LaTeX)
```

## Tests and checks
```bash
pip install -r requirements-dev.txt
python -m pytest -q            # 58 tests (the JS checks need Node.js)
python check_accessibility.py  # palette contrast, greyscale and colour-vision simulations
```

## Data sources
* NYC Open Data, *311 Service Requests* 2020-present (`erm2-nwe9`) and 2010-2019 (`76ig-c548`).
* NYC Open Data, *Housing Maintenance Code Violations* (`wvxf-dwi5`), *MapPLUTO* (`64uk-42ks`), *2020 Census Tracts* (`63ge-mke6`), *Centerline* (`inkn-q76z`).
* U.S. Census Bureau ACS 5-year estimates (2020-2024) via Census Reporter: population, median household income (with margins of error), race, Hispanic origin, households with limited English.

## Method and references
Surprise map after M. Correll and J. Heer, "Surprise! Bayesian weighting for de-biasing thematic maps," IEEE TVCG 23(1), 2017.
Reporting-propensity background: C. E. Kontokosta, B. Hong, K. Korsberg, "Equity in 311 reporting," arXiv:1710.02452, 2017.

## Limitations
Descriptive, not causal. Income and language thirds are tract-level (ecological) survey estimates with margins of error; the dashboard says how many tracts could change third. Response time is closed minus created and agencies close requests differently, so compare within a complaint type. Some requests lack coordinates (street conditions: 6% in 2019, 29% in 2024). A default-location artifact in residential noise was removed (see `docs/design.md`). Burden and complaints-vs-violations exist for heat / hot water only, and violations mostly follow complaints, so they are not an independent measure of need.
