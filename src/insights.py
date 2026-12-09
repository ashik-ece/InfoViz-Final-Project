"""Auto-generated insight text: every sentence is computed from the data currently in view (no hard-coded findings)."""
from __future__ import annotations

import numpy as np

from src.config import BOROUGHS, COMPLAINT_TYPES
from src.data import HEAT
from src.groups import GROUPINGS


def _q(v: np.ndarray, q: float) -> float:
    return float(np.quantile(v, q)) if len(v) else float("nan")


def denominator_check(store, n: np.ndarray, scope: np.ndarray, where: str) -> str:
    """Street conditions scale with streets as much as with people, so compare income thirds on both denominators."""
    low, high = scope & (store.tier == 0), scope & (store.tier == 2)
    totals = [(n[m].sum(), store.pop[m].sum(), store.street_km[m].sum()) for m in (low, high)]
    if any(min(t) <= 0 for t in totals):
        return ""
    (n_lo, pop_lo, km_lo), (n_hi, pop_hi, km_hi) = totals
    return (f"Streets matter too ({where}): the highest-income third of tracts files {(n_hi / pop_hi) / (n_lo / pop_lo):.2f}× "
            f"as many requests per resident as the lowest third, and {(n_hi / km_hi) / (n_lo / km_lo):.2f}× per km of street. "
            f"It has {(km_hi / pop_hi) / (km_lo / pop_lo):.2f}× as much street per resident.")


def stand_in_note(ctype: str, check: dict) -> str:
    """What stands in for "need" for this problem, and how far it can be trusted."""
    if ctype == HEAT:
        near, before = check["share_preceded_by_request"]["14"], check["placebo_one_year_earlier"]["14"]
        return (f"Stand-in for need: HPD violations. {near:.1%} follow a 311 heat request at the same lot within 14 days, against "
                f"{before:.1%} in the same window a year earlier, so they mostly confirm complaints and are not an independent measure.")
    if ctype == "Street Condition":
        return ("No independent measure of need exists for street conditions. Street length stands in as a second denominator, "
                "because streets matter as much as residents (see the street line above).")
    return ("No independent measure of need exists for this problem. The map compares requests with residents only, so it cannot say "
            "whether a difference comes from conditions or from reporting.")


def compare_words(observed: float, expected: float) -> str:
    """How an observed count compares with the expected one, in words."""
    ratio = observed / expected if expected else float("nan")
    if np.isnan(ratio):
        return "nothing to compare"
    if ratio >= 2:
        return f"{ratio:.1f} times as many as expected"
    if ratio >= 1.05:
        return f"{ratio - 1:.0%} more than expected"
    if ratio > 0.95:
        return "about as expected"
    return f"{1 - ratio:.0%} fewer than expected"


def furthest(table, scope: np.ndarray, what: str) -> str:
    """The neighbourhoods furthest above and below expectation, with both numbers."""
    t = table[table.idx.isin(np.flatnonzero(scope))]
    g = t.groupby(["nta", "boro"])[["obs", "exp", "pop"]].sum()
    g = g[(g.exp >= 30) & (g["pop"] >= 10_000)]
    if len(g) < 2:
        return ""
    ratio = (g.obs / g.exp).sort_values()
    def say(key):
        return f"{key[0]} ({g.obs[key]:,.0f} observed, {g.exp[key]:,.0f} expected)"
    return f"{what} furthest above expected: {say(ratio.index[-1])}. Furthest below: {say(ratio.index[0])}."


def build(store, ctype, y0, y1, borough, sel_mask, has_sel, layer_res) -> tuple[list[str], list[str]]:
    """(main points, notes and caveats) for the summary panel."""
    short = COMPLAINT_TYPES[ctype]["short"].lower().replace("rodents", "rodent")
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
    area = (f"The {n_tr} selected tracts" if n_tr != 1 else "The selected tract") if has_sel else where
    lines, notes = [], []

    what = layer_res.what
    narrowed = has_sel or borough is not None
    if what and narrowed:
        t = layer_res.table[layer_res.table.idx.isin(np.flatnonzero(sel_mask))]
        obs, exp = t.obs.sum(), t.exp.sum()
        owner = "their" if has_sel and n_tr != 1 else "its"
        basis = f"{owner} number of violations" if what == "311 complaints" else f"{owner} population"
        noun = {"311 requests": f"{short} requests", "311 complaints": "heat complaints"}.get(what, what)
        lines.append(f"{area} ({pop:,.0f} residents): {obs:,.0f} {noun} in {span}, where {basis} predicts {exp:,.0f}. "
                     f"That is {compare_words(obs, exp)}.")
    else:
        lines.append(f"{area} ({pop:,.0f} residents) filed {n:,} {short} requests in {span}: {rate:,.0f} per 100k residents "
                     f"a year" + ("." if not narrowed else f", against {city_rate:,.0f} citywide."))
        if what:
            basis = "its share of violations" if what == "311 complaints" else "its share of residents"
            notes.append(f"On the map, a tract’s expected number is the citywide total divided up by {basis}.")
    if what and not has_sel:
        line = furthest(layer_res.table, sel_mask, "Neighbourhoods")
        if line:
            lines.append(line)

    if ctype == "Street Condition":
        line = denominator_check(store, agg.n.to_numpy(), store.scope_mask(borough), where)
        if line:
            lines.append(line)

    by_year = store.quality.get(ctype, {}).get("requests_and_geocoded_by_year", {})
    tot = sum(by_year.get(str(y), [0, 0])[0] for y in range(y0, y1 + 1))
    geo = sum(by_year.get(str(y), [0, 0])[1] for y in range(y0, y1 + 1))
    if tot and geo / tot < 0.93:
        first, last = by_year.get(str(y0), [0, 0]), by_year.get(str(y1), [0, 0])
        notes.append(f"Data caveat: {1 - geo / tot:.0%} of {short} requests in {span} have no coordinates and cannot be mapped "
                     f"({1 - first[1] / max(first[0], 1):.0%} missing in {y0}, {1 - last[1] / max(last[0], 1):.0%} in {y1}), so counts and trends are understated.")
    if layer_res.note:
        notes.append(layer_res.note)
    notes.append(stand_in_note(ctype, store.need_check))
    return lines, notes


def duration(days: float) -> str:
    if np.isnan(days):
        return "n/a"
    if days < 1 / 24:
        return "an hour"
    if days < 1:
        hours = days * 24
        text = f"{hours:.0f}" if hours >= 10 else f"{hours:.1f}".removesuffix(".0")
        return f"{text} {'hour' if text == '1' else 'hours'}"
    return f"{days:.1f} days"


def _gap(a: float, b: float) -> str:
    return "less than an hour apart" if abs(a - b) < 1 / 24 else f"{duration(abs(a - b))} apart"


def response_lines(curves: dict, has_sel: bool) -> list[str]:
    """One-paragraph answer to "how long do requests take?", for the response view."""
    lo, hi = curves[0], curves[2]
    if len(lo) < 30 or len(hi) < 30:
        return ["Too few closed requests in the lowest- or highest-income third to compare response times."]
    lines = []
    for q, lead in ((.5, "Half of requests are closed within"), (.9, "Nine in ten are closed within")):
        a, b = _q(lo, q), _q(hi, q)
        lines.append(f"{lead} {duration(a)} in the lowest-income third of tracts and {duration(b)} in the highest ({_gap(a, b)}).")
    if has_sel and len(curves["sel"]) >= 30:
        s = curves["sel"]
        lines.append(f"Selected tracts: half within {duration(_q(s, .5))}, nine in ten within {duration(_q(s, .9))} "
                     f"({len(s):,} closed requests).")
    return lines


def _times(x: float) -> str:
    return f"{x:.2f}×"


def who_lines(rows: list[dict], grouping: str, ctype: str, unc: dict, ctypes: dict) -> list[str]:
    """Plain-words answer to "who files more?" for one problem, then the spread across all six problems."""
    g = GROUPINGS[grouping]
    mine = {r["tier"]: r for r in rows if r["ctype"] == ctype}
    short = ctypes[ctype]["short"].lower().replace("rodents", "rodent")

    def part(r, who):
        verdict = ", not clearly different from the typical tract" if round(r["lo"], 2) <= 1 <= round(r["hi"], 2) else ""
        return f"{who} file {_times(r['ratio'])} ({_times(r['lo'])}–{_times(r['hi'])}{verdict})"

    lines = [f"Requests per resident for {short}, compared with the typical tract: {part(mine[2], g['high_who'])}; "
             f"{part(mine[0], g['low_who'])}."]
    spread = {}
    for r in rows:
        spread.setdefault(r["ctype"], []).append(r["ratio"])
    width = {c: max(v) / min(v) for c, v in spread.items()}
    big, small = max(width, key=width.get), min(width, key=width.get)
    name = lambda c: ctypes[c]["short"].lower()
    lines.append(f"Across the six problems, the gap between the thirds is widest for {name(big)} ({width[big]:.1f}×) "
                 f"and narrowest for {name(small)} ({width[small]:.1f}×).")
    u = unc["types"][ctype]
    low, high = min(u["high_over_low"], u["range_low"]), max(u["high_over_low"], u["range_high"])
    lines.append(f"{g['estimate']} is a survey estimate; its margin of error is typically {unc['typical_margin_text']}. Redrawing every tract within it moves about "
                 f"{unc['share_changing_third_mean']:.0%} of tracts to a neighbouring third. For {short} requests (2019–2024, whole city) "
                 f"the top third's rate over the bottom third's is {u['high_over_low']:.2f}× as published and between "
                 f"{low:.2f}× and {high:.2f}× across the redraws.")
    return lines
