# Performance

Measured on 8 December 2026 on a laptop (Apple M5 Pro, 48 GB, macOS 26.6), Python 3.12, Dash 4.5, Chrome 155.
A slower machine will give slower numbers. The data is 6.1 million requests in 2,325 census tracts.

## Python dashboard (server side)

`python -m src.benchmark` times the update callback itself, without network transfer or drawing in the browser.

| Measurement | Median | 95th percentile |
|---|---|---|
| Start-up, including reading all requests | 0.4 s | |
| One update, whole city | 154 ms | 198 ms |
| One update, one borough | 118 ms | 154 ms |
| One update, 200 tracts brushed | 130 ms | 164 ms |

Each update sends about 1.0 MB of figure and table data (1.6 MB at most). The largest single cost is the
response-time curves (about 60 ms for the biggest complaint type), followed by the map statistics (30 ms) and the
monthly rates for all six types (25 ms). An update stays well under half a second, so no further caching was added.

## Web version (static, in the browser)

| Measurement | Value |
|---|---|
| Data and code for the first view, compressed | about 2.8 MB (1.5 MB of it is the plotting library) |
| Switching encoding or layer | 170 to 610 ms |
| Switching complaint type, first time (downloads that type) | 660 to 820 ms |
| Switching borough | 90 to 610 ms |

Interaction times run from the change of a control until the page has been rewritten, on the deployed site, six or
fewer repetitions each. They are indicative rather than a controlled benchmark.

## What the design does to keep it responsive

* Requests are stored as four small columns sorted by type and day, so a year range is found by binary search.
* The web version cannot hold 6.1 million rows, so `src/export_static.py` pre-aggregates them into compressed arrays
  and loads the day and response-time arrays only for the complaint type in view.
* The price of that is precision: response-time quantiles in the web version are interpolated from log-spaced bins.
