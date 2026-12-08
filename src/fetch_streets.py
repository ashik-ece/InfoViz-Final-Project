"""Street length per census tract, used to check per-resident street-condition rates against per-street-km rates.

Source: NYC Open Data "Centerline" (inkn-q76z).  Only roadway type 1 (street) is kept.  Each segment's length is
computed from its geometry and credited to the tract containing its midpoint.

Writes data/processed/tract_streets.csv (geoid, street_km).   Usage: python -m src.fetch_streets
"""
import json

import numpy as np
import pandas as pd
from shapely.geometry import shape

from src.build_dataset import assign_tracts, build_tree
from src.config import PROCESSED, RAW
from src.fetch_hpd import get

URL = "https://data.cityofnewyork.us/resource/inkn-q76z.json"
CACHE = RAW / "streets"
OUT = PROCESSED / "tract_streets.csv"
M_PER_DEG = 111_195.0                       # metres per degree of latitude


def download(page: int = 10000) -> list[dict]:
    """All street segments, one cached file per page so an interrupted download resumes."""
    CACHE.mkdir(parents=True, exist_ok=True)
    rows, number = [], 0
    while True:
        path = CACHE / f"page_{number:02d}.json"
        if not path.exists():
            text = get(URL, {"$select": "the_geom", "$where": "rw_type='1'", "$order": "objectid",
                             "$limit": page, "$offset": number * page}, retries=10)
            path.write_text(text)
        batch = json.loads(path.read_text())
        rows += batch
        print("streets", len(rows), flush=True)
        if len(batch) < page:
            return rows
        number += 1


def length_and_midpoint(geometry: dict) -> tuple[float, float, float]:
    """Length in km and the lon/lat halfway along a (Multi)LineString in geographic coordinates."""
    parts = geometry["coordinates"] if geometry["type"] == "MultiLineString" else [geometry["coordinates"]]
    pts = np.array([p for part in parts for p in part], dtype=float)
    breaks = np.cumsum([len(part) for part in parts])[:-1]          # no distance is counted between parts
    step = np.diff(pts, axis=0)
    step[:, 0] *= np.cos(np.radians(pts[:, 1].mean()))
    d = np.hypot(step[:, 0], step[:, 1]) * M_PER_DEG
    d[breaks - 1] = 0.0
    total = d.sum()
    run = np.concatenate([[0.0], np.cumsum(d)])
    mid_lon = np.interp(total / 2, run, pts[:, 0])
    mid_lat = np.interp(total / 2, run, pts[:, 1])
    return total / 1000, float(mid_lon), float(mid_lat)


def main() -> None:
    gj = json.loads((RAW / "tracts.geojson").read_text())
    geoms = [shape(f["geometry"]) for f in gj["features"]]
    geoid = [f["properties"]["geoid"] for f in gj["features"]]
    seg = np.array([length_and_midpoint(r["the_geom"]) for r in download() if r.get("the_geom")])
    idx, matched = assign_tracts(seg[:, 1], seg[:, 2], build_tree(geoms), geoms)
    km = np.bincount(idx[idx >= 0], weights=seg[idx >= 0, 0], minlength=len(geoms))
    pd.DataFrame({"geoid": geoid, "street_km": km.round(3)}).to_csv(OUT, index=False)
    print(f"{len(seg):,} segments, {seg[:, 0].sum():,.0f} km, {matched:.1%} of midpoints matched to a tract")


if __name__ == "__main__":
    main()
