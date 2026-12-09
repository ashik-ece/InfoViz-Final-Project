"""Every number quoted about the data, computed in one place (2019-2024, mapped tracts).

Writes data/processed/findings.json.   Usage: python -m src.findings
"""
import json

import numpy as np
import pandas as pd

from src.config import BOROUGHS, COMPLAINT_TYPES, PROCESSED, YEARS
from src.data import HEAT, TYPES, Store, get_store
from src.groups import GROUPINGS, group_table, grouping_uncertainty

OUT = PROCESSED / "findings.json"
Y0, Y1 = YEARS[0], YEARS[-1]
N_YEARS = len(YEARS)
STREET = "Street Condition"
TIERS = ("lowest", "middle", "highest")
TOP = 100                     # size of the "hot spot" list used to compare encodings
COMPOSITION = {"white_alone": "pct_white", "hispanic_or_latino": "pct_hispanic"}      # ACS B02001 and B03002 shares


def _by_tier(store: Store, values: np.ndarray, per: np.ndarray, mask: np.ndarray, scale: float) -> dict:
    """Pooled ratio sum(values) / sum(per) for each income third inside `mask`."""
    out = {}
    for k, name in enumerate(TIERS):
        m = mask & (store.tier == k)
        out[name] = round(float(values[m].sum() / per[m].sum() * scale), 3) if per[m].sum() else None
    return out


def overview(store: Store) -> dict:
    return {"mapped_tracts": int(store.mapped.sum()), "all_tracts": int(store.T),
            "residents_in_mapped_tracts": int(store.pop[store.mapped].sum()),
            "requests_on_the_map": {COMPLAINT_TYPES[c]["short"]: int(store.tract_agg(c, Y0, Y1).n[store.mapped].sum())
                                    for c in TYPES}}


def count_versus_population(store: Store) -> dict:
    """How far a raw-count map is a population map, and how much the three encodings disagree on hot spots."""
    out = {}
    for c in TYPES:
        table = {e: store.layer(c, Y0, Y1, "propensity", e, None).table for e in ("count", "rate", "surprise")}
        count, pop = table["count"].z, table["count"]["pop"]
        top = {e: set(t.nlargest(TOP, "z").idx) for e, t in table.items()}
        # the surprise map is clipped for colour, so rank hot spots by the unclipped value
        top["surprise"] = set(table["surprise"].nlargest(TOP, "surprise").idx)
        full = table["surprise"]
        rate, expected = table["rate"].z, full.set_index("idx").exp
        out[COMPLAINT_TYPES[c]["short"]] = {
            "rank_correlation_count_population": round(float(count.corr(pop, method="spearman")), 2),
            "rank_correlation_count_rate": round(float(count.corr(table["rate"].z, method="spearman")), 2),
            "top100_shared_count_rate": len(top["count"] & top["rate"]),
            "top100_shared_count_surprise": len(top["count"] & top["surprise"]),
            "top100_shared_rate_surprise": len(top["rate"] & top["surprise"]),
            "rank_correlation_surprise_rate": round(float(full.surprise.corr(rate, method="spearman")), 2),
            "rank_correlation_surprise_strength_expected": round(float(full.surprise.abs().corr(full.exp, method="spearman")), 2),
            # median expected count (a stand-in for population) of the hot spots, relative to the median tract
            "top100_expected_vs_median": {e: round(float(expected.loc[list(top[e])].median() / expected.median()), 2)
                                          for e in ("rate", "surprise")},
        }
    return out


def requests_by_income(store: Store) -> dict:
    """Requests per 100k residents per year in each income third of tracts."""
    return {COMPLAINT_TYPES[c]["short"]:
            _by_tier(store, store.tract_agg(c, Y0, Y1).n.to_numpy(), store.pop, store.mapped, 1e5 / N_YEARS)
            for c in TYPES}


def street_condition_robustness(store: Store) -> dict:
    """Is the income gradient just more street per resident?  Compare per-resident with per-street-km rates."""
    km = pd.read_csv(PROCESSED / "tract_streets.csv", dtype={"geoid": str}).set_index("geoid")
    km = km.street_km.reindex(store.tracts.geoid).to_numpy()
    n = store.tract_agg(STREET, Y0, Y1).n.to_numpy()
    scopes = {"New York City": store.mapped}
    scopes.update({name: store.scope_mask(code) for code, name in BOROUGHS.items()})
    return {
        "street_km_per_1000_residents": _by_tier(store, km, store.pop, store.mapped, 1000),
        "per_100k_residents_per_year": {s: _by_tier(store, n, store.pop, m, 1e5 / N_YEARS) for s, m in scopes.items()},
        "per_street_km_per_year": {s: _by_tier(store, n, km, m, 1 / N_YEARS) for s, m in scopes.items()},
    }


def heat(store: Store) -> dict:
    agg = store.tract_agg(HEAT, Y0, Y1)
    n, viol = agg.n.to_numpy(), agg.viol.to_numpy()
    return {"complaints_per_100k_per_year": _by_tier(store, n, store.pop, store.mapped, 1e5 / N_YEARS),
            "violations_per_100k_per_year": _by_tier(store, viol, store.pop, store.mapped, 1e5 / N_YEARS),
            "complaints_per_violation": _by_tier(store, n, viol, store.mapped, 1.0)}


def response_times(store: Store) -> dict:
    """Median and 90th-percentile days to close for each income third, plus the whole mapped city."""
    out = {}
    for c in TYPES:
        curves = store.ecdf_inputs(c, Y0, Y1, store.mapped, store.mapped)
        named = {"all": curves["sel"], **{name: curves[k] for k, name in enumerate(TIERS)}}
        out[COMPLAINT_TYPES[c]["short"]] = {
            name: {"median_days": round(float(np.median(v)), 3), "p90_days": round(float(np.quantile(v, .9)), 2),
                   "closed_requests": int(len(v))} for name, v in named.items()}
    return out


def by_race_and_ethnicity(store: Store) -> dict:
    """Requests and waits by thirds of tracts ordered by a resident share, overall and among tracts of similar income.

    Descriptive only: both shares are strongly correlated with income, hence the within-income-third ratios.
    """
    out = {}
    for group, column in COMPOSITION.items():
        share = store.tracts[column].to_numpy()
        cuts = np.quantile(share[store.mapped], [1 / 3, 2 / 3])
        third = np.searchsorted(cuts, share, side="right")
        masks = [store.mapped & (third == k) for k in range(3)]
        types = {}
        for c in TYPES:
            n = store.tract_agg(c, Y0, Y1).n.to_numpy()
            lo, hi = store._slice(c, Y0, Y1)
            tract, resp = store.tract[lo:hi], store.resp[lo:hi]

            def rate(m):
                return float(n[m].sum() / store.pop[m].sum() * 1e5 / N_YEARS)

            types[COMPLAINT_TYPES[c]["short"]] = {
                "per_100k_per_year": {name: round(rate(m), 1) for name, m in zip(TIERS, masks)},
                "median_days": {name: round(float(np.nanmedian(resp[m[tract]])), 3) for name, m in zip(TIERS, masks)},
                "rate_ratio_highest_to_lowest_share": round(rate(masks[2]) / rate(masks[0]), 2),
                "same_ratio_within_income_third": {
                    name: round(rate(masks[2] & (store.tier == k)) / rate(masks[0] & (store.tier == k)), 2)
                    for k, name in enumerate(TIERS)},
            }
        out[group] = {
            "share_cuts_percent": [round(float(x), 1) for x in cuts],
            "rank_correlation_with_income": round(float(store.tracts[column][store.mapped].corr(
                store.tracts.median_income[store.mapped], method="spearman")), 2),
            "tracts_by_share_and_income_third": [[int((m & (store.tier == k)).sum()) for k in range(3)] for m in masks],
            "types": types,
        }
    return out


def groups_against_the_median(store: Store) -> dict:
    """Median tract in each third of income or of limited-English households, relative to the typical tract.

    Also how far the thirds themselves can be trusted: the share of tracts that change third when every income or
    language share is redrawn within its ACS margin of error, and the resulting range of the high-to-low ratio.
    """
    out = {}
    for name in GROUPINGS:
        rows = group_table(store, name, Y0, Y1, None)
        unc = grouping_uncertainty(store, name, Y0, Y1)
        types = {}
        for c in TYPES:
            r = [x for x in rows if x["ctype"] == c]
            u = unc["types"][c]
            types[COMPLAINT_TYPES[c]["short"]] = {
                "ratio_to_typical_tract": {t: round(x["ratio"], 2) for t, x in zip(TIERS, r)},
                "interval_95": {t: [round(x["lo"], 2), round(x["hi"], 2)] for t, x in zip(TIERS, r)},
                "highest_over_lowest": round(u["high_over_low"], 2),
                "highest_over_lowest_within_survey_error": [round(min(u["high_over_low"], u["range_low"]), 2),
                                                            round(max(u["high_over_low"], u["range_high"]), 2)],
            }
        out[name] = {"tracts_in_thirds": unc["tracts"], "typical_margin_of_error": round(unc["typical_margin_of_error"], 3),
                     "typical_margin_text": unc["typical_margin_text"], "share_changing_third_in_a_redraw": round(unc["share_changing_third_mean"], 3),
                     "types": types}
    out["rank_correlation_income_vs_limited_english"] = round(float(
        store.tracts.median_income[store.mapped].corr(store.tracts.pct_lep[store.mapped], method="spearman")), 2)
    return out


def compute(store: Store) -> dict:
    return {"years": [Y0, Y1], "overview": overview(store), "count_versus_population": count_versus_population(store),
            "requests_per_100k_by_income": requests_by_income(store),
            "street_condition_robustness": street_condition_robustness(store), "heat": heat(store),
            "response_times": response_times(store),
            "by_race_and_ethnicity": by_race_and_ethnicity(store),
            "groups_against_the_median": groups_against_the_median(store)}


def main() -> None:
    OUT.write_text(json.dumps(compute(get_store()), indent=1) + "\n")
    print(OUT.read_text())


if __name__ == "__main__":
    main()
