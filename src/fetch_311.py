"""Download NYC 311 Service Requests (2019-2024) for the six study complaint types.

Source: NYC Open Data, datasets erm2-nwe9 (2020-present) and 76ig-c548 (2010-2019), Socrata SODA API.
One CSV per (complaint type, month) is written to data/raw/311/ so the download is resumable:
re-running the script skips files that already exist.  Only the columns the analysis needs are requested.

Usage:  python -m src.fetch_311            (about 5.5 million rows, roughly 15-30 minutes)
"""
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

import requests

from src.config import COMPLAINT_TYPES, RAW, YEARS

# NYC split the 311 data in 2024: 2020-present lives in erm2-nwe9, 2010-2019 in 76ig-c548 (same columns).
URL_CURRENT = "https://data.cityofnewyork.us/resource/erm2-nwe9.csv"
URL_LEGACY = "https://data.cityofnewyork.us/resource/76ig-c548.csv"
COLUMNS = "unique_key,created_date,closed_date,complaint_type,latitude,longitude"
OUT = RAW / "311"


def slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")


def month_ranges():
    for y in YEARS:
        for m in range(1, 13):
            ny, nm = (y + 1, 1) if m == 12 else (y, m + 1)
            yield y, m, f"{y}-{m:02d}-01T00:00:00", f"{ny}-{nm:02d}-01T00:00:00"


def fetch_one(ctype: str, y: int, m: int, start: str, end: str, retries: int = 6) -> str:
    path = OUT / f"{slug(ctype)}_{y}_{m:02d}.csv"
    if path.exists():
        return f"skip {path.name}"
    params = {
        "$select": COLUMNS,
        "$where": f"complaint_type='{ctype}' AND created_date >= '{start}' AND created_date < '{end}'",
        "$order": "unique_key",
        "$limit": 200000,
    }
    for attempt in range(retries):
        try:
            r = requests.get(URL_LEGACY if y < 2020 else URL_CURRENT, params=params, timeout=240)
            r.raise_for_status()
            tmp = path.with_suffix(".tmp")
            tmp.write_bytes(r.content)
            tmp.rename(path)
            return f"ok   {path.name} ({len(r.content) // 1024} KB)"
        except requests.RequestException as exc:
            time.sleep(5 * (attempt + 1))
            last = exc
    return f"FAIL {path.name}: {last}"


def main(workers: int = 4) -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    jobs = [(c, y, m, s, e) for c in COMPLAINT_TYPES for (y, m, s, e) in month_ranges()]
    failures = 0
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(fetch_one, *j) for j in jobs]
        for i, fut in enumerate(as_completed(futures), 1):
            msg = fut.result()
            failures += msg.startswith("FAIL")
            print(f"[{i}/{len(jobs)}] {msg}", flush=True)
    print(f"done, {failures} failures", flush=True)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
