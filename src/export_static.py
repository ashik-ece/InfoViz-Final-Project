"""Export compact aggregates for the static (GitHub Pages) version of the dashboard: site/data/.

The Dash app queries 6.1M request rows on a Python server. GitHub Pages can only serve files, so this script
pre-aggregates everything the four views need into small typed arrays that the browser sums on the fly:

  monthly.bin.gz   uint16 [type][tract][72 months]           -> tract counts for any year range, small multiples
  hpd.bin.gz       uint16 [year][tract]                      -> HPD heat / hot-water violations (burden, need gap)
  hist_<k>.bin.gz  uint16 [year][tract][BINS]                -> response-time histograms (log bins) per type:
                                                                tract medians, income-tier ECDFs, insight quantiles
  daily_<k>.bin.gz uint8  [tract][N_DAYS]                    -> calendar heatmap for any tract selection
  meta.json, tracts.json, tracts_simplified.geojson

Response-time quantiles in the static site are interpolated inside log-spaced bins (bin width ~19%), so medians
can differ slightly from the Dash app, which uses exact values. Counts and rates are exact.

Run:  python -m src.export_static
"""
from __future__ import annotations

import gzip
import json
import shutil

import numpy as np
import pandas as pd

from src.config import BOROUGHS, COMPLAINT_TYPES, PROCESSED, ROOT, YEARS
from src.data import MONTH_OF_DAY, N_DAYS, TYPES

SITE = ROOT / "site"
OUT = SITE / "data"
BINS = 64
EDGES = np.concatenate([[0.0], np.logspace(np.log10(1 / 144), np.log10(365.0), BINS)])     # BINS bins; resp <= 365 days


def _write(name: str, arr: np.ndarray, dtype) -> int:
    a = np.asarray(arr)
    info = np.iinfo(dtype)
    assert a.min() >= info.min and a.max() <= info.max, f"{name}: values out of range for {dtype}"
    raw = np.ascontiguousarray(a.astype(dtype)).tobytes()          # little-endian on every platform we target
    path = OUT / name
    path.write_bytes(gzip.compress(raw, compresslevel=9, mtime=0))
    return path.stat().st_size


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    tr = pd.read_parquet(PROCESSED / "tracts.parquet")
    T = len(tr)
    req = pd.read_parquet(PROCESSED / "requests.parquet")
    tract, ctype, day, resp = (req[c].to_numpy() for c in ("tract", "ctype", "day", "resp"))
    sizes = {}

    # monthly counts per type x tract
    monthly = np.zeros((len(TYPES), T, 72), dtype=np.int64)
    np.add.at(monthly, (ctype, tract, MONTH_OF_DAY[day]), 1)
    sizes["monthly.bin.gz"] = _write("monthly.bin.gz", monthly, np.uint16)

    # HPD violations per year x tract
    hpd = pd.read_parquet(PROCESSED / "hpd_tract_year.parquet")
    hv = np.zeros((len(YEARS), T), dtype=np.int64)
    np.add.at(hv, (hpd.year.to_numpy() - YEARS[0], hpd.tract.to_numpy()), hpd.violations.to_numpy())
    sizes["hpd.bin.gz"] = _write("hpd.bin.gz", hv, np.uint16)

    year = (pd.Timestamp("2019-01-01") + pd.to_timedelta(day, "D")).year.to_numpy() - YEARS[0]
    ok = ~np.isnan(resp)
    b = np.clip(np.searchsorted(EDGES, resp[ok], side="right") - 1, 0, BINS - 1)
    for k in range(len(TYPES)):
        m = ctype == k
        h = np.zeros((len(YEARS), T, BINS), dtype=np.int64)
        mk = m[ok]
        np.add.at(h, (year[ok][mk], tract[ok][mk], b[mk]), 1)
        sizes[f"hist_{k}.bin.gz"] = _write(f"hist_{k}.bin.gz", h, np.uint16)
        d = np.zeros((T, N_DAYS), dtype=np.int64)
        np.add.at(d, (tract[m], day[m]), 1)
        sizes[f"daily_{k}.bin.gz"] = _write(f"daily_{k}.bin.gz", d, np.uint8)

    tracts = {
        "geoid": tr.geoid.tolist(), "nta": tr.nta.tolist(), "boro": tr.boro.tolist(), "boro_code": tr.boro_code.tolist(),
        "pop": tr.population.fillna(0).round().astype(int).tolist(),
        "income": [None if pd.isna(v) else int(round(v)) for v in tr.median_income],
        "tier": tr.income_tier.astype(int).tolist(), "lang_tier": tr.lang_tier.astype(int).tolist(),
        "mapped": tr.mapped.astype(int).tolist(),
        "lon": tr.lon.round(5).tolist(), "lat": tr.lat.round(5).tolist(),
        "street_km": pd.read_csv(PROCESSED / "tract_streets.csv", dtype={"geoid": str}).set_index("geoid")
                       .street_km.reindex(tr.geoid).round(3).tolist(),
    }
    (OUT / "tracts.json").write_text(json.dumps(tracts, separators=(",", ":")))
    quality = json.loads((PROCESSED / "quality_report.json").read_text())
    found = json.loads((PROCESSED / "findings.json").read_text())["groups_against_the_median"]
    check = json.loads((PROCESSED / "need_proxy_check.json").read_text())
    meta = {
        "grouping_trust": {g: {"share_changing_third": found[g]["share_changing_third_in_a_redraw"], "margin_text": found[g]["typical_margin_text"],
                               "types": {name: {"high_over_low": v["highest_over_lowest"], "range": v["highest_over_lowest_within_survey_error"]}
                                         for name, v in found[g]["types"].items()}} for g in ("income", "language")},
        "need_check": {"near": check["share_preceded_by_request"]["14"], "before": check["placebo_one_year_earlier"]["14"]},
        "income_language_rank_correlation": found["rank_correlation_income_vs_limited_english"],
        "types": [{"key": k, **v} for k, v in COMPLAINT_TYPES.items()], "years": YEARS, "boroughs": BOROUGHS,
        "n_tracts": T, "n_days": int(N_DAYS), "bins": BINS, "edges": EDGES.tolist(),
        "requests_total": int(len(req)),
        "quality": {k: {"requests_and_geocoded_by_year": quality[k]["requests_and_geocoded_by_year"]} for k in COMPLAINT_TYPES},
        "noise_hotspot_dropped": quality["default_location_hotspots"]["Noise - Residential"]["requests_dropped"],
    }
    (OUT / "meta.json").write_text(json.dumps(meta, separators=(",", ":")))
    shutil.copy(ROOT / "assets" / "tracts_simplified.geojson", OUT / "tracts_simplified.geojson")
    total = sum(sizes.values())
    for k, v in sizes.items():
        print(f"{k:22s} {v / 1e6:6.2f} MB")
    print(f"{'binary total':22s} {total / 1e6:6.2f} MB")


if __name__ == "__main__":
    main()
