"""How independent of 311 reporting is the need proxy (HPD heat / hot-water violations)?

An inspector has to see the condition before HPD records a violation, but inspections usually start with a
tenant's complaint.  This check matches every violation to 311 heat requests for the same tax lot (BBL) and asks
what share was preceded by one.  The same match one year earlier is a placebo: it shows how often a request
would be found at those lots by chance, since some buildings complain a lot.

Writes data/processed/need_proxy_check.json.  Usage: python -m src.check_need_proxy   (downloads about 60 MB)
"""
import json

import pandas as pd

from src.config import PROCESSED, RAW, YEARS
from src.fetch_311 import URL_CURRENT, URL_LEGACY
from src.fetch_hpd import HPD, ORDERS, get

OUT = PROCESSED / "need_proxy_check.json"
CACHE = RAW / "need_proxy"
WINDOWS = (3, 14, 30)                 # days between the request and the inspection


def _download(name: str, url: str, params: dict) -> pd.DataFrame:
    path = CACHE / f"{name}.csv"
    if not path.exists():
        path.write_text(get(url, params))
        print("downloaded", path.name, flush=True)
    df = pd.read_csv(path, dtype={"bbl": str})
    if len(df) >= params["$limit"]:
        raise RuntimeError(f"{name}: hit the row limit, the result is truncated")
    return df


def load() -> tuple[pd.DataFrame, pd.DataFrame]:
    CACHE.mkdir(parents=True, exist_ok=True)
    years = [YEARS[0] - 2, YEARS[0] - 1] + YEARS          # earlier years feed the look-back and the placebo
    requests_ = [_download(f"requests_{y}", URL_LEGACY if y < 2020 else URL_CURRENT, {
        "$select": "bbl,created_date", "$limit": 1000000,
        "$where": f"complaint_type='HEAT/HOT WATER' AND created_date >= '{y}-01-01T00:00:00' "
                  f"AND created_date < '{y + 1}-01-01T00:00:00'"}) for y in years]
    violations = [_download(f"violations_{y}", HPD, {
        "$select": "bbl,inspectiondate", "$limit": 500000,
        "$where": f"ordernumber in {ORDERS} AND inspectiondate >= '{y}-01-01T00:00:00' "
                  f"AND inspectiondate < '{y + 1}-01-01T00:00:00'"}) for y in YEARS]
    return pd.concat(requests_, ignore_index=True), pd.concat(violations, ignore_index=True)


def share_preceded(violations: pd.DataFrame, requests_: pd.DataFrame, window: int, shift_days: int = 0) -> float:
    """Share of violations with a request at the same lot in the `window` days up to the inspection day."""
    v = violations.dropna(subset=["bbl"]).copy()
    v["when"] = pd.to_datetime(v.inspectiondate).dt.normalize() - pd.Timedelta(days=shift_days)
    r = requests_.dropna(subset=["bbl"]).copy()
    r["asked"] = pd.to_datetime(r.created_date).dt.normalize()
    hit = pd.merge_asof(v.sort_values("when"), r.sort_values("asked")[["bbl", "asked"]],
                        left_on="when", right_on="asked", by="bbl",
                        direction="backward", tolerance=pd.Timedelta(days=window))
    return float(hit.asked.notna().mean())


def main() -> None:
    requests_, violations = load()
    out = {"violations": int(len(violations)), "violations_without_bbl": int(violations.bbl.isna().sum()),
           "requests_without_bbl_share": round(float(requests_.bbl.isna().mean()), 4),
           "years": [YEARS[0], YEARS[-1]],
           "share_preceded_by_request": {str(w): round(share_preceded(violations, requests_, w), 3) for w in WINDOWS},
           "placebo_one_year_earlier": {str(w): round(share_preceded(violations, requests_, w, 364), 3)
                                        for w in WINDOWS}}
    OUT.write_text(json.dumps(out, indent=2) + "\n")
    print(OUT.read_text())


if __name__ == "__main__":
    main()
