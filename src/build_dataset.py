"""Clean, geocode and aggregate the raw downloads into the files the dashboard reads.

Pipeline (every step prints its row counts so joins can be checked):
  1. Tract boundaries (WGS84) + ACS demographics -> data/processed/tracts.parquet, tracts_simplified.geojson
  2. 311 requests: parse dates, drop rows without coordinates or outside NYC, assign each point to a census tract
     (point-in-polygon, nearest tract within ~60 m as fallback for shoreline points), compute response time.
  3. HPD heat/hot-water violations: lot centroid (PLUTO) -> tract, counts per tract-year (compared with complaints; see check_need_proxy.py).
Outputs (data/processed/):
  tracts.parquet     one row per tract: geoid, borough, population, median income, income tier, ...
  requests.parquet   one row per 311 request: tract index, complaint type code, day index, response days (NaN if invalid)
  hpd_tract_year.parquet
  ../../assets/tracts_simplified.geojson   (generalised boundaries served to the browser for the map)
  quality_report.json         row counts at every cleaning step (used in the report)

Usage: python -m src.build_dataset
"""
import json

import numpy as np
import pandas as pd
import shapely
from shapely.geometry import mapping, shape

from src.config import COMPLAINT_TYPES, MAX_RESPONSE_DAYS, MIN_POPULATION, PROCESSED, RAW, ROOT
from src.fetch_311 import slug

EPOCH = pd.Timestamp("2019-01-01")
SCALE = 1e5   # coordinates are rounded to 1e-5 degrees (~1 m) before the spatial join (deduplicates points)


def load_tracts():
    gj = json.loads((RAW / "tracts.geojson").read_text())
    rows, geoms = [], []
    for f in gj["features"]:
        p = f["properties"]
        rows.append({"geoid": p["geoid"], "boro": p["boroname"], "nta": p["ntaname"], "tract": p["ct2020"]})
        geoms.append(shape(f["geometry"]))
    tr = pd.DataFrame(rows)
    acs = pd.read_csv(RAW / "acs_tracts.csv", dtype={"geoid": str})
    n0 = len(tr)
    tr = tr.merge(acs, on="geoid", how="left", validate="1:1")
    assert len(tr) == n0, "ACS join changed the number of tracts"
    print(f"tracts: {n0}; with ACS population: {tr.population.notna().sum()}; with income: {tr.median_income.notna().sum()}")
    tr["population"] = tr.population.fillna(0)
    tr["pct_white"] = 100 * tr.white_alone / tr.population.where(tr.population > 0)
    tr["pct_hispanic"] = 100 * tr.hispanic / tr.population.where(tr.population > 0)
    tr["mapped"] = tr.population >= MIN_POPULATION
    # Share of households in which nobody over 13 speaks English well (ACS "limited English speaking household").
    tr["pct_lep"] = 100 * tr.lep_households / tr.households.where(tr.households > 0)
    tr["pct_lep_moe"] = 100 * tr.lep_moe / tr.households.where(tr.households > 0)
    # Income tiers: terciles of tract median income among mapped tracts that report an income.
    ok = tr.mapped & tr.median_income.notna()
    q = tr.loc[ok, "median_income"].quantile([1 / 3, 2 / 3]).values
    tr["income_tier"] = -1
    tr.loc[ok, "income_tier"] = np.digitize(tr.loc[ok, "median_income"], q)
    print("income tercile cut-points ($):", q.round(0), " tier sizes:", tr.income_tier.value_counts().sort_index().to_dict())
    # Language tiers: terciles of the limited-English share among mapped tracts with households.
    ok = tr.mapped & tr.pct_lep.notna()
    q = tr.loc[ok, "pct_lep"].quantile([1 / 3, 2 / 3]).values
    tr["lang_tier"] = -1
    tr.loc[ok, "lang_tier"] = np.digitize(tr.loc[ok, "pct_lep"], q)
    print("limited-English tercile cut-points (%):", q.round(1), " tier sizes:", tr.lang_tier.value_counts().sort_index().to_dict())
    return tr, geoms


def build_tree(geoms):
    return shapely.STRtree(geoms)


def assign_tracts(lon, lat, tree, geoms):
    """Vectorised point-in-polygon on unique rounded coordinates; nearest tract within ~60 m as fallback."""
    key = np.round(lat * SCALE).astype(np.int64) * 10_000_000 + np.round(-lon * SCALE).astype(np.int64)
    uniq, first, inv = np.unique(key, return_index=True, return_inverse=True)
    pts = shapely.points(lon[first], lat[first])
    out = np.full(len(uniq), -1, dtype=np.int32)
    hit_p, hit_t = tree.query(pts, predicate="within")
    out[hit_p] = hit_t                      # a point lies in exactly one tract; ties (boundary) keep the last
    miss = np.where(out < 0)[0]
    if len(miss):
        near_p, near_t = tree.query_nearest(pts[miss], max_distance=0.0006, all_matches=False)
        out[miss[near_p]] = near_t
    return out[inv], (out >= 0).mean()


HOTSPOT_PER_YEAR = 5000    # one address cannot plausibly generate >5,000 requests of one type in a year
HOTSPOT_RADIUS = 0.0015    # ~150 m (degrees)


def drop_default_location_hotspots(df: pd.DataFrame, ctype: str, report: dict) -> pd.DataFrame:
    """Remove the 311 'default location' artifact.

    Some requests with no resolvable address are pinned to one fixed coordinate (for residential noise, a point in the
    north Bronx that carries ~13% of all requests).  Left in, it would make one tract look like the noisiest in the city.
    Rule: a rounded coordinate with more than HOTSPOT_PER_YEAR requests of one type in a single year is a hotspot;
    every request of that type within HOTSPOT_RADIUS of a hotspot is dropped.  The rule never triggers for the other
    five types (their busiest single address has < 4,000 requests per year); the removed counts are reported.
    """
    key = [df.latitude.round(5), df.longitude.round(5), df.created.dt.year]
    counts = df.groupby(key).size()
    hot = counts[counts > HOTSPOT_PER_YEAR].reset_index()
    if hot.empty:
        return df
    centres = hot[["latitude", "longitude"]].drop_duplicates().to_numpy()
    drop = np.zeros(len(df), bool)
    lat, lon = df.latitude.to_numpy(), df.longitude.to_numpy()
    for la, lo in centres:
        drop |= (np.abs(lat - la) < HOTSPOT_RADIUS) & (np.abs(lon - lo) < HOTSPOT_RADIUS)
    report.setdefault("default_location_hotspots", {})[ctype] = {
        "centres": [[round(float(a), 5), round(float(b), 5)] for a, b in centres], "requests_dropped": int(drop.sum()),
        "share_of_type": round(float(drop.mean()), 4)}
    print(f"  hotspot filter: dropped {drop.sum():,} requests ({drop.mean():.1%}) near {len(centres)} default-location point(s)")
    return df[~drop]


def load_311(tr, geoms, report):
    tree = build_tree(geoms)
    frames = []
    for code, ctype in enumerate(COMPLAINT_TYPES):
        files = sorted((RAW / "311").glob(f"{slug(ctype)}_*.csv"))
        if not files:
            print(f"WARNING: no raw files for {ctype}; run python -m src.fetch_311", flush=True)
            continue
        df = pd.concat([pd.read_csv(f, dtype={"unique_key": "int64"}) for f in files], ignore_index=True)
        n_raw = len(df)
        df = df.drop_duplicates("unique_key")
        n_dedup = len(df)
        df["created"] = pd.to_datetime(df.created_date, errors="coerce")
        has_xy = df.latitude.notna() & df.longitude.notna()
        yearly = pd.DataFrame({"y": df.created.dt.year, "xy": has_xy}).groupby("y").xy.agg(["size", "sum"])
        by_year = {int(y): [int(r["size"]), int(r["sum"])] for y, r in yearly.iterrows()}
        df = df[df.created.notna() & has_xy]
        n_geo = len(df)
        in_box = df.latitude.between(40.45, 40.95) & df.longitude.between(-74.30, -73.65)
        df = df[in_box]
        n_box = len(df)
        df = drop_default_location_hotspots(df, ctype, report)
        n_clean = len(df)
        t_idx, matched = assign_tracts(df.longitude.to_numpy(), df.latitude.to_numpy(), tree, geoms)
        df = df.assign(tract=t_idx)
        df = df[df.tract >= 0]
        closed = pd.to_datetime(df.closed_date, errors="coerce")
        resp = (closed - df.created).dt.total_seconds() / 86400.0
        # Response time is valid only if closed after creation and within MAX_RESPONSE_DAYS; a 1-minute floor avoids log(0).
        valid = resp.notna() & (resp >= 0) & (resp <= MAX_RESPONSE_DAYS)
        resp = resp.where(valid).clip(lower=1 / 1440)
        out = pd.DataFrame({
            "tract": df.tract.astype(np.int16).to_numpy(),
            "ctype": np.int8(code),
            "day": (df.created.dt.normalize() - EPOCH).dt.days.astype(np.int16).to_numpy(),
            "resp": resp.astype(np.float32).to_numpy(),
        })
        report[ctype] = {"requests_and_geocoded_by_year": {str(k): v for k, v in by_year.items()},
                         "raw_rows": n_raw, "after_dedup": n_dedup, "with_date_and_coords": n_geo, "inside_nyc_box": n_box,
                         "after_hotspot_filter": n_clean, "assigned_to_tract": len(out), "valid_response_time": int(out.resp.notna().sum()),
                         "share_points_matched_exactly": round(float(matched), 4)}
        print(f"{ctype:22s} raw {n_raw:>9,}  dedup {n_dedup:>9,}  coords {n_geo:>9,}  in-box {n_box:>9,}  tract {len(out):>9,}  "
              f"valid response {out.resp.notna().mean():.1%}", flush=True)
        frames.append(out)
    return pd.concat(frames, ignore_index=True)


def build_hpd(tr, geoms, report):
    pl = pd.read_csv(RAW / "pluto_lots.csv").dropna(subset=["latitude", "longitude"])
    pl = pl.drop_duplicates(["borocode", "block", "lot"])
    tree = build_tree(geoms)
    idx, _ = assign_tracts(pl.longitude.to_numpy(), pl.latitude.to_numpy(), tree, geoms)
    pl["tract"] = idx
    hv = pd.read_csv(RAW / "hpd_heat_by_lot.csv").rename(columns={"boroid": "borocode"})
    n_v = int(hv.violations.sum())
    hv = hv.merge(pl[["borocode", "block", "lot", "tract"]], on=["borocode", "block", "lot"], how="left")
    matched = hv.tract.notna() & (hv.tract >= 0)
    report["hpd_heat_hot_water_violations"] = {"violations_total": n_v, "violations_placed_in_tract": int(hv.loc[matched, "violations"].sum())}
    print(f"HPD violations {n_v:,}; placed in a tract {hv.loc[matched, 'violations'].sum():,} ({hv.loc[matched, 'violations'].sum() / n_v:.1%})")
    out = hv[matched].groupby(["tract", "year"], as_index=False).violations.sum()
    out["tract"] = out.tract.astype(np.int16)
    return out


def write_geojson(tr, geoms):
    feats = []
    for i, (row, g) in enumerate(zip(tr.itertuples(), geoms)):
        if not row.mapped:
            continue
        s = shapely.simplify(g, 0.00012, preserve_topology=True)
        s = shapely.set_precision(s, 1e-5)
        feats.append({"type": "Feature", "id": row.geoid,
                      "properties": {"geoid": row.geoid, "idx": i}, "geometry": mapping(s)})
    (ROOT / "assets" / "tracts_simplified.geojson").write_text(json.dumps({"type": "FeatureCollection", "features": feats}, separators=(",", ":")))
    print("simplified geojson features:", len(feats))


def centroids(tr, geoms):
    c = shapely.centroid(np.array(geoms, dtype=object))
    tr["lon"] = shapely.get_x(c)
    tr["lat"] = shapely.get_y(c)
    tr["boro_code"] = tr.geoid.str[2:5]
    return tr


def main():
    PROCESSED.mkdir(parents=True, exist_ok=True)
    (ROOT / "assets").mkdir(exist_ok=True)
    report = {}
    tr, geoms = load_tracts()
    tr = centroids(tr, geoms)
    req = load_311(tr, geoms, report)
    hpd = build_hpd(tr, geoms, report)
    tr.to_parquet(PROCESSED / "tracts.parquet")
    req.to_parquet(PROCESSED / "requests.parquet", compression="zstd")
    hpd.to_parquet(PROCESSED / "hpd_tract_year.parquet")
    write_geojson(tr, geoms)
    report["acs_release"] = (RAW / "acs_release.txt").read_text()
    (PROCESSED / "quality_report.json").write_text(json.dumps(report, indent=2))
    print("requests:", len(req), " tracts:", len(tr))


if __name__ == "__main__":
    main()
