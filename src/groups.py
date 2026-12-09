"""Compare groups of tracts with the typical (median) tract: the numbers behind the "Who files?" tab.

A grouping splits mapped tracts into thirds by an area characteristic (median household income, or the share of
households with limited English).  For one problem and one set of years, each tract has a request rate per 100,000
residents a year.  A group's value is the median tract rate in the group divided by the median tract rate of all
tracts in scope, so 1 means "the same as the typical tract".  The interval is the distribution-free 95% interval of a
median from order statistics, which needs no model and is simple to repeat in the browser.

The groups themselves are estimates.  `grouping_uncertainty` redraws every tract's income or language share within
its published ACS margin of error, rebuilds the thirds, and reports how many tracts change third and how far the
high-to-low ratio moves.  That is the disclosure of how far the grouping can be trusted.
"""
from __future__ import annotations

import math

import numpy as np

from src.data import TYPES

GROUPINGS = {
    "income": {"tier": "tier", "name": "By income", "low": "Lowest-income third", "mid": "Middle-income third",
               "high": "Highest-income third", "low_who": "tracts in the lowest-income third",
               "high_who": "tracts in the highest-income third", "estimate": "A tract's median income"},
    "language": {"tier": "lang_tier", "name": "By language at home", "low": "Fewest limited-English households",
                 "mid": "Middle third", "high": "Most limited-English households",
                 "low_who": "tracts with the fewest limited-English households",
                 "high_who": "tracts with the most limited-English households",
                 "estimate": "A tract's share of limited-English households"},
}
Z95 = 1.96


def median_ci(values: np.ndarray) -> tuple[float, float, float]:
    """Median and its 95% interval from order statistics (1-based ranks n/2 -/+ 1.96*sqrt(n)/2)."""
    x = np.sort(np.asarray(values, dtype=float))
    n = len(x)
    if n == 0:
        return math.nan, math.nan, math.nan
    half = Z95 * math.sqrt(n) / 2
    lo = max(1, math.floor(n / 2 - half))
    hi = min(n, math.ceil(1 + n / 2 + half))
    return float(np.median(x)), float(x[lo - 1]), float(x[hi - 1])


def tract_rates(store, ctype: str, y0: int, y1: int) -> np.ndarray:
    """Requests per 100,000 residents per year for every tract (NaN where there is no population)."""
    n = store.tract_agg(ctype, y0, y1).n.to_numpy()
    pop = store.pop
    return np.where(pop > 0, n / np.where(pop > 0, pop, 1) / (y1 - y0 + 1) * 1e5, np.nan)


def group_ratios(rate: np.ndarray, tier: np.ndarray, scope: np.ndarray) -> list[dict]:
    """Median tract rate of each third relative to the median tract in scope, with 95% intervals (tracts in scope only)."""
    scope = scope & (tier >= 0) & np.isfinite(rate)
    typical = float(np.median(rate[scope]))
    rows = []
    for k in range(3):
        m, lo, hi = median_ci(rate[scope & (tier == k)])
        rows.append({"tier": k, "tracts": int((scope & (tier == k)).sum()), "typical": typical, "median": m,
                     "ratio": m / typical if typical > 0 else math.nan, "lo": lo / typical if typical > 0 else math.nan,
                     "hi": hi / typical if typical > 0 else math.nan})
    return rows


def group_table(store, grouping: str, y0: int, y1: int, borough: str | None) -> list[dict]:
    """One row per (problem type, third): median tract rate relative to the typical tract, with a 95% interval."""
    tier = getattr(store, "tier" if grouping == "income" else "lang_tier")
    scope = store.scope_mask(borough)
    return [{"ctype": ctype, **row} for ctype in TYPES for row in group_ratios(tract_rates(store, ctype, y0, y1), tier, scope)]


def thirds(values: np.ndarray, ok: np.ndarray) -> np.ndarray:
    """Third (0, 1, 2) of each tract among those with ok=True; -1 elsewhere."""
    out = np.full(len(values), -1)
    q = np.quantile(values[ok], [1 / 3, 2 / 3])
    out[ok] = np.digitize(values[ok], q)
    return out


def grouping_uncertainty(store, grouping: str, y0: int = 2019, y1: int = 2024, draws: int = 300, seed: int = 7) -> dict:
    """How far the thirds can move within the ACS margins of error (90% margins, so sd = moe / 1.645)."""
    tr = store.tracts
    if grouping == "income":
        value, sd = tr.median_income.to_numpy(float), tr.income_moe.to_numpy(float) / 1.645
    else:
        value, sd = tr.pct_lep.to_numpy(float), tr.pct_lep_moe.to_numpy(float) / 1.645
    ok = store.mapped & np.isfinite(value)
    sd = np.where(np.isfinite(sd), sd, 0.0)
    base = thirds(value, ok)
    rng = np.random.default_rng(seed)
    moved, ratios = [], {c: [] for c in TYPES}
    rates = {c: tract_rates(store, c, y0, y1) for c in TYPES}
    for _ in range(draws):
        draw = np.clip(value + rng.normal(0, 1, len(value)) * sd, 0, None)
        t = thirds(draw, ok)
        moved.append(float(((t != base) & ok).sum() / ok.sum()))
        for c in TYPES:
            hi, lo = rates[c][ok & (t == 2)], rates[c][ok & (t == 0)]
            ratios[c].append(np.median(hi) / np.median(lo))
    if grouping == "income":
        rel = (tr.income_moe.to_numpy(float) / value)[ok]
        margin = float(np.median(rel[np.isfinite(rel)]))
        text = f"{margin:.0%} of the estimate"
    else:
        pts = tr.pct_lep_moe.to_numpy(float)[ok]
        margin = float(np.median(pts[np.isfinite(pts)]))
        text = f"{margin:.1f} percentage points"
    out = {"tracts": int(ok.sum()), "draws": draws, "share_changing_third_mean": float(np.mean(moved)), "types": {},
           "typical_margin_of_error": margin, "typical_margin_text": text}
    for c in TYPES:
        hi, lo = rates[c][ok & (base == 2)], rates[c][ok & (base == 0)]
        r = np.array(ratios[c])
        out["types"][c] = {"high_over_low": float(np.median(hi) / np.median(lo)),
                           "range_low": float(np.percentile(r, 2.5)), "range_high": float(np.percentile(r, 97.5))}
    return out
