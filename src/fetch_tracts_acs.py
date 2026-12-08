"""Download 2020 NYC census-tract boundaries and ACS 5-year tract demographics.

Boundaries: NYC Open Data "2020 Census Tracts" (63ge-mke6), GeoJSON, WGS84 (EPSG:4326).
Demographics: ACS 5-year estimates via the keyless Census Reporter API (same Census Bureau tables).
  B01003 total population, B19013 median household income (+ margin of error),
  B02001 race (white alone), B03002 Hispanic or Latino.
Writes data/raw/tracts.geojson and data/raw/acs_tracts.csv.
"""
import json

import pandas as pd
import requests

from src.config import BOROUGHS, RAW

TABLES = "B01003,B19013,B02001,B03002"


def fetch_tracts():
    r = requests.get("https://data.cityofnewyork.us/resource/63ge-mke6.geojson",
                     params={"$limit": 5000}, timeout=180)
    r.raise_for_status()
    gj = r.json()
    (RAW / "tracts.geojson").write_text(json.dumps(gj))
    print("tracts:", len(gj["features"]))


def fetch_acs():
    rows = []
    release = None
    for county in BOROUGHS:
        r = requests.get("https://api.censusreporter.org/1.0/data/show/latest",
                         params={"table_ids": TABLES, "geo_ids": f"140|05000US36{county}"}, timeout=180,
                         headers={"User-Agent": "Mozilla/5.0 (compatible; course-project)"})
        r.raise_for_status()
        js = r.json()
        release = js.get("release", {}).get("name", release)
        for gid, t in js["data"].items():
            est = lambda tb, col: t[tb]["estimate"][col]
            rows.append({
                "geoid": gid.split("US")[1],
                "population": est("B01003", "B01003001"),
                "median_income": est("B19013", "B19013001"),
                "income_moe": t["B19013"]["error"]["B19013001"],
                "white_alone": est("B02001", "B02001002"),
                "hispanic": est("B03002", "B03002012"),
            })
    df = pd.DataFrame(rows)
    df.to_csv(RAW / "acs_tracts.csv", index=False)
    print("acs rows:", len(df), "release:", release)
    (RAW / "acs_release.txt").write_text(str(release))


if __name__ == "__main__":
    RAW.mkdir(parents=True, exist_ok=True)
    fetch_tracts()
    fetch_acs()
