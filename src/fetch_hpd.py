"""HPD housing-maintenance violations for heat / hot water, compared with the 311 complaints.

Source: NYC Open Data "Housing Maintenance Code Violations" (wvxf-dwi5).  A violation exists only when an HPD
inspector verified the condition. Inspections usually start with a complaint, so this is not independent of
311 reporting (measured in src/check_need_proxy.py).
Violation order numbers kept (no heat / no hot water):
  666, 966, 664, 964  adequate supply of heat        670, 970  hot water at all fixtures
  577, 877            adequate supply of hot water
Counts are grouped per (borough, block, lot) and year on the server, then each lot is placed in a census tract
using MapPLUTO lot centroids (dataset 64uk-42ks).

Writes data/raw/hpd_heat_by_lot.csv and data/raw/pluto_lots.csv.   Usage: python -m src.fetch_hpd
"""
import time

import pandas as pd
import requests

from src.config import RAW, YEARS

HPD = "https://data.cityofnewyork.us/resource/wvxf-dwi5.csv"
PLUTO = "https://data.cityofnewyork.us/resource/64uk-42ks.csv"
ORDERS = "('666','966','664','964','670','970','577','877')"


def get(url, params, retries=6):
    for i in range(retries):
        try:
            r = requests.get(url, params=params, timeout=300)
            r.raise_for_status()
            return r.text
        except requests.RequestException as exc:
            print("retry", i, exc, flush=True)
            time.sleep(5 * (i + 1))
    raise RuntimeError(f"failed: {url}")


def fetch_hpd():
    import io
    frames = []
    for y in YEARS:
        txt = get(HPD, {
            "$select": "boroid,block,lot,count(*) as violations",
            "$where": f"ordernumber in {ORDERS} AND inspectiondate >= '{y}-01-01T00:00:00' "
                      f"AND inspectiondate < '{y + 1}-01-01T00:00:00'",
            "$group": "boroid,block,lot", "$limit": 500000})
        df = pd.read_csv(io.StringIO(txt))
        df["year"] = y
        frames.append(df)
        print("hpd", y, len(df), "lots,", int(df.violations.sum()), "violations", flush=True)
    pd.concat(frames).to_csv(RAW / "hpd_heat_by_lot.csv", index=False)


def fetch_pluto():
    import io
    frames, offset, page = [], 0, 100000
    while True:
        txt = get(PLUTO, {"$select": "borocode,block,lot,latitude,longitude", "$order": "bbl",
                          "$limit": page, "$offset": offset})
        df = pd.read_csv(io.StringIO(txt))
        if df.empty:
            break
        frames.append(df)
        offset += page
        print("pluto", offset, flush=True)
        if len(df) < page:
            break
    pd.concat(frames).to_csv(RAW / "pluto_lots.csv", index=False)


if __name__ == "__main__":
    RAW.mkdir(parents=True, exist_ok=True)
    fetch_hpd()
    fetch_pluto()
