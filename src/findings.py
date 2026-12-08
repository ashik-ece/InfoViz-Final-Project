"""Every number quoted about the data, computed in one place (2019-2024, mapped tracts).

Writes data/processed/findings.json.   Usage: python -m src.findings
"""
import json

import numpy as np
import pandas as pd

from src.config import BOROUGHS, COMPLAINT_TYPES, PROCESSED, YEARS
from src.data import HEAT, TYPES, Store, get_store

OUT = PROCESSED / "findings.json"
Y0, Y1 = YEARS[0], YEARS[-1]
N_YEARS = len(YEARS)
STREET = "Street Condition"
TIERS = ("lowest", "middle", "highest")
TOP = 100                     # size of the "hot spot" list used to compare encodings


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
        out[COMPLAINT_TYPES[c]["short"]] = {
            "rank_correlation_count_population": round(float(count.corr(pop, method="spearman")), 2),
            "rank_correlation_count_rate": round(float(count.corr(table["rate"].z, method="spearman")), 2),
            "top100_shared_count_rate": len(top["count"] & top["rate"]),
            "top100_shared_count_surprise": len(top["count"] & top["surprise"]),
            "top100_shared_rate_surprise": len(top["rate"] & top["surprise"]),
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


def compute(store: Store) -> dict:
    return {"years": [Y0, Y1], "overview": overview(store), "count_versus_population": count_versus_population(store),
            "requests_per_100k_by_income": requests_by_income(store),
            "street_condition_robustness": street_condition_robustness(store), "heat": heat(store),
            "response_times": response_times(store)}


def main() -> None:
    OUT.write_text(json.dumps(compute(get_store()), indent=1) + "\n")
    print(OUT.read_text())


if __name__ == "__main__":
    main()
