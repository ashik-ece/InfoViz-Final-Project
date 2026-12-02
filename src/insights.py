"""Auto-generated insight text: every sentence is computed from the data currently in view (no hard-coded findings)."""
from __future__ import annotations

import numpy as np

from src.config import COMPLAINT_TYPES, BOROUGHS
from src.palette import TIER


def _q(v: np.ndarray, q: float) -> float:
    return float(np.quantile(v, q)) if len(v) else float("nan")


def _fmt_days(d: float) -> str:
    if np.isnan(d):
        return "n/a"
    if d < 1:
        return f"{d * 24:.1f} h"
    return f"{d:.1f} days"


def build(store, ctype, y0, y1, borough, sel_mask, has_sel, layer_res, curves, rates_per_100k) -> list[str]:
    short = COMPLAINT_TYPES[ctype]["short"].lower()
    years = y1 - y0 + 1
    span = f"{y0}" if y0 == y1 else f"{y0}–{y1}"
    where = BOROUGHS.get(borough, "New York City") if borough else "New York City"
    agg = store.tract_agg(ctype, y0, y1)
    n_tr = int(sel_mask.sum())
    pop = store.pop[sel_mask].sum()
    n = agg.n.to_numpy()[sel_mask].sum()
    city = store.mapped
    city_rate = agg.n.to_numpy()[city].sum() / store.pop[city].sum() / years * 1e5
    rate = n / pop / years * 1e5 if pop else float("nan")
    lines = []
    scope = f"The {n_tr} selected tracts" if has_sel else f"All {n_tr} mapped tracts in {where}"
    lines.append(f"{scope} ({pop:,.0f} residents) filed {n:,} {short} requests in {span}: "
                 f"{rate:,.0f} per 100k residents per year, {rate / city_rate:.2f}× the citywide rate ({city_rate:,.0f}).")

    lo, hi = curves[0], curves[2]
    if len(lo) >= 30 and len(hi) >= 30:
        m_lo, m_hi, p_lo, p_hi = _q(lo, .5), _q(hi, .5), _q(lo, .9), _q(hi, .9)
        faster = "longer" if m_lo > m_hi else "shorter"
        lines.append(f"Median time to close: {_fmt_days(m_lo)} in the lowest-income third of tracts vs {_fmt_days(m_hi)} in the highest "
                     f"({_fmt_days(abs(m_lo - m_hi))} {faster} for lower income). 90th percentile: {_fmt_days(p_lo)} vs {_fmt_days(p_hi)} "
                     f"(gap {_fmt_days(abs(p_lo - p_hi))}, {'longer' if p_lo > p_hi else 'shorter'} for lower income).")
    else:
        lines.append("Too few closed requests in the lowest- or highest-income tiers to compare response times.")
    if has_sel and len(curves["sel"]) >= 30:
        s = curves["sel"]
        lines.append(f"Selected tracts: median {_fmt_days(_q(s, .5))}, 90th percentile {_fmt_days(_q(s, .9))} "
                     f"(n = {len(s):,} closed requests).")
    by_year = store.quality.get(ctype, {}).get("requests_and_geocoded_by_year", {})
    tot = sum(by_year.get(str(y), [0, 0])[0] for y in range(y0, y1 + 1))
    geo = sum(by_year.get(str(y), [0, 0])[1] for y in range(y0, y1 + 1))
    if tot and geo / tot < 0.93:
        first, last = by_year.get(str(y0), [0, 0]), by_year.get(str(y1), [0, 0])
        lines.append(f"Data caveat: {1 - geo / tot:.0%} of {short} requests in {span} have no coordinates and cannot be mapped "
                     f"({1 - first[1] / max(first[0], 1):.0%} missing in {y0}, {1 - last[1] / max(last[0], 1):.0%} in {y1}), so counts and trends are understated.")
    if layer_res.note:
        lines.append("Map note: " + layer_res.note)
    return lines
