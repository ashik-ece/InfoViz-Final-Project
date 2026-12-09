"""Server-side timing of the Dash app: start-up, one dashboard update and the size of what it sends.

Usage: python -m src.benchmark            (about a minute; results depend on the machine)
"""
import json
import statistics
import time

import numpy as np
import plotly.io as pio

REPEATS = 5


def _ms(fn) -> tuple[float, object]:
    start = time.perf_counter()
    out = fn()
    return (time.perf_counter() - start) * 1000, out


def _summary(values: list[float]) -> str:
    return f"median {statistics.median(values):6.0f} ms   p95 {np.quantile(values, .95):6.0f} ms   (n = {len(values)})"


def main() -> None:
    load_ms, app = _ms(lambda: __import__("app"))
    from src.data import TYPES          # after the timed import, so that start-up includes it
    store = app.store
    print(f"start-up (import, read {len(store.tract):,} requests): {load_ms / 1000:.1f} s")

    brushed = [int(i) for i in np.where(store.scope_mask("081"))[0][:200]]
    cases = {"whole city": ("all", None), "one borough": ("081", None), "200 tracts brushed": ("all", brushed)}
    sizes = []
    for name, (boro, selected) in cases.items():
        cold, warm = [], []
        for ctype in TYPES:
            for layer in ("propensity", "response"):
                args = (ctype, [2019, 2024], boro, layer, "surprise", selected, "gap", 0)
                store.tract_agg.cache_clear()
                cold.append(_ms(lambda: app.update(*args))[0])
                for _ in range(REPEATS):
                    ms, out = _ms(lambda: app.update(*args))
                    warm.append(ms)
                payload = sum(len(pio.to_json(fig)) for fig in out[:4]) + len(json.dumps(out[10], default=float))
                sizes.append(payload / 1e6)
        print(f"update, {name:20s} first: {_summary(cold)}")
        print(f"update, {name:20s} again: {_summary(warm)}")
    print(f"data sent per update (figures + table, uncompressed): median {statistics.median(sizes):.1f} MB, "
          f"max {max(sizes):.1f} MB")

    parts = {}
    ctype = "Noise - Residential"
    store.tract_agg.cache_clear()
    parts["map layer (aggregate + statistics)"], res = _ms(lambda: store.layer(ctype, 2019, 2024, "propensity", "surprise", None))
    parts["map figure"], _ = _ms(lambda: app.figures.map_figure(res, None, store.tracts, uirev="b"))
    parts["calendar counts"], daily = _ms(lambda: store.daily_counts(ctype, 2019, 2024, store.mapped))
    parts["calendar figure"], _ = _ms(lambda: app.figures.calendar_figure(daily, 2019, 2024, "x"))
    parts["monthly rates, six types"], _ = _ms(lambda: store.monthly_rates(store.mapped, 2019, 2024))
    parts["response-time curves"], _ = _ms(lambda: store.ecdf_inputs(ctype, 2019, 2024, store.mapped, store.mapped))
    print("where the time goes (residential noise, whole city):")
    for name, ms in parts.items():
        print(f"  {name:36s} {ms:6.0f} ms")


if __name__ == "__main__":
    main()
