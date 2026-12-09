"""Data layer for the dashboard: loads the processed files once and answers every query the four views need.

All heavy work is vectorised numpy on ~5M request rows and cached per (complaint type, year range).
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from functools import lru_cache

import numpy as np
import pandas as pd

from src.config import COMPLAINT_TYPES, PROCESSED, YEARS
from src.stats import poisson_gamma

TYPES = list(COMPLAINT_TYPES)
EPOCH = pd.Timestamp("2019-01-01")
N_DAYS = (pd.Timestamp("2025-01-01") - EPOCH).days            # 2192 (2020 and 2024 are leap years)
YEAR_START = {y: (pd.Timestamp(f"{y}-01-01") - EPOCH).days for y in YEARS + [YEARS[-1] + 1]}
MONTH_OF_DAY = ((pd.date_range(EPOCH, periods=N_DAYS).year - 2019) * 12 + pd.date_range(EPOCH, periods=N_DAYS).month - 1).to_numpy()
HEAT = "HEAT/HOT WATER"           # the only type with a violation record to compare against
MIN_EXPECTED_FADED, MIN_EXPECTED_FULL = 10, 30       # certainty classes for count-based layers (below the first: too few)
MIN_RESP_FADED, MIN_RESP_FULL = 20, 60               # ... and for the response layer


@dataclass
class LayerResult:
    table: pd.DataFrame          # one row per mapped tract in scope
    zmin: float
    zmax: float
    diverging: bool
    colorbar_title: str
    tickvals: list
    ticktext: list
    headline: str
    note: str
    withhold_thin: bool = True   # grey out tracts with too little data (not needed for raw counts)
    what: str = ""               # what the observed and expected counts are counts of


class Store:
    def __init__(self):
        tr = pd.read_parquet(PROCESSED / "tracts.parquet")
        tr["idx"] = np.arange(len(tr))
        self.tracts = tr
        self.T = len(tr)
        req = pd.read_parquet(PROCESSED / "requests.parquet").sort_values(["ctype", "day"], kind="stable")
        self.tract = req.tract.to_numpy()
        self.ctype = req.ctype.to_numpy()
        self.day = req.day.to_numpy()
        self.resp = req.resp.to_numpy()
        bounds = np.searchsorted(self.ctype, np.arange(len(TYPES) + 1))
        self.type_slice = {i: (bounds[i], bounds[i + 1]) for i in range(len(TYPES))}
        hpd = pd.read_parquet(PROCESSED / "hpd_tract_year.parquet")
        self.hpd = {y: np.bincount(g.tract, weights=g.violations, minlength=self.T) for y, g in hpd.groupby("year")}
        self.mapped = tr.mapped.to_numpy()
        self.pop = tr.population.to_numpy().astype(float)
        self.tier = tr.income_tier.to_numpy()
        self.lang_tier = tr.lang_tier.to_numpy()
        self.boro_code = tr.boro_code.to_numpy()
        self.quality = json.loads((PROCESSED / "quality_report.json").read_text())
        self.need_check = json.loads((PROCESSED / "need_proxy_check.json").read_text())
        streets = pd.read_csv(PROCESSED / "tract_streets.csv", dtype={"geoid": str}).set_index("geoid")
        self.street_km = streets.street_km.reindex(tr.geoid).to_numpy()

    # ---- slicing helpers -------------------------------------------------------------------------------------
    def _slice(self, ctype: str, y0: int, y1: int):
        code = TYPES.index(ctype)
        a, b = self.type_slice[code]
        d = self.day[a:b]
        lo = np.searchsorted(d, YEAR_START[y0], "left") + a
        hi = np.searchsorted(d, YEAR_START[y1 + 1], "left") + a
        return lo, hi

    def scope_mask(self, borough: str | None) -> np.ndarray:
        m = self.mapped.copy()
        if borough:
            m &= self.boro_code == borough
        return m

    # ---- per-tract aggregates --------------------------------------------------------------------------------
    @lru_cache(maxsize=64)
    def tract_agg(self, ctype: str, y0: int, y1: int) -> pd.DataFrame:
        lo, hi = self._slice(ctype, y0, y1)
        tr, rs = self.tract[lo:hi], self.resp[lo:hi]
        n = np.bincount(tr, minlength=self.T)
        ok = ~np.isnan(rs)
        n_valid = np.bincount(tr[ok], minlength=self.T)
        s = pd.Series(rs[ok]).groupby(tr[ok])
        med = s.median().reindex(range(self.T)).to_numpy()
        viol = sum(self.hpd.get(y, np.zeros(self.T)) for y in range(y0, y1 + 1))
        return pd.DataFrame({"n": n, "n_valid": n_valid, "med": med, "viol": viol})

    # ---- map layer -------------------------------------------------------------------------------------------
    def layer(self, ctype: str, y0: int, y1: int, layer: str, encoding: str, borough: str | None) -> LayerResult:
        agg = self.tract_agg(ctype, y0, y1)
        years = y1 - y0 + 1
        m_city = self.mapped
        pop = self.pop
        t = self.tracts
        df = pd.DataFrame({"idx": t.idx, "geoid": t.geoid, "nta": t.nta, "boro": t.boro, "pop": pop,
                           "income": t.median_income, "tier": self.tier, "n": agg.n, "n_valid": agg.n_valid,
                           "med": agg.med, "viol": agg.viol})
        city = df[m_city]
        N, P = city.n.sum(), city["pop"].sum()
        df["rate"] = df.n / df["pop"].where(df["pop"] > 0) / years * 1e5
        df["exp_pop"] = N * df["pop"] / P
        title = COMPLAINT_TYPES[ctype]["short"]

        if layer == "response":
            city_med = float(np.nanmedian(self.resp[slice(*self._slice(ctype, y0, y1))]))
            ratio = np.log2(df.med / city_med)
            df["z"] = ratio.clip(-1, 1)
            df.loc[df.n_valid < MIN_RESP_FADED, "z"] = np.nan
            df["cert"] = np.select([df.n_valid >= MIN_RESP_FULL, df.n_valid >= MIN_RESP_FADED], [2, 1], 0)
            df["detail"] = ("Median " + df.med.round(1).astype(str) + " days to close (" + df.n_valid.astype(str)
                            + " requests); city median " + f"{city_med:.1f}" + " days")
            res = dict(zmin=-1, zmax=1, diverging=True, colorbar_title="Median days to close<br>vs city median",
                       tickvals=[-1, 0, 1], ticktext=["faster (≤½×)", "city median", "slower (≥2×)"],
                       headline=f"{title}: where do requests take longer to close?", note="Tracts with fewer than 20 closed requests are grey with a cross.")
        elif layer in ("propensity", "burden", "gap"):
            if layer == "burden":
                if ctype != HEAT:
                    return self._unavailable(df, ctype, borough, "There is no violation record for this complaint type. "
                                             "Burden is available for heat / hot water (HPD violations).")
                obs = df.viol
                exp = df.viol[m_city].sum() * df["pop"] / P
                what = "HPD violations"
                rate = df.viol / df["pop"].where(df["pop"] > 0) / years * 1e5
            elif layer == "gap":
                if ctype != HEAT:
                    return self._unavailable(df, ctype, borough, "Complaints can be compared with violations "
                                             "for heat / hot water only.")
                obs = df.n
                v = df.viol[m_city]
                exp = N * (df.viol + 0.5) / (v.sum() + 0.5 * m_city.sum())
                what = "311 complaints"
                rate = df.n / (df.viol + 0.5)          # complaints per HPD violation (smoothed)
                encoding = "surprise"
            else:
                obs = df.n
                exp = df.exp_pop
                what = "311 requests"
                rate = df.rate
            obs_m, exp_m = obs.to_numpy()[m_city], exp.to_numpy()[m_city]
            pg = poisson_gamma(obs.to_numpy(), exp.to_numpy(), alpha=poisson_gamma(obs_m, exp_m)["alpha"])
            df["obs"], df["exp"], df["theta"] = obs, exp, pg["theta"]
            df["theta_lo"], df["theta_hi"], df["surprise"] = pg["lo"], pg["hi"], pg["surprise"]
            df["cert"] = np.select([df.exp >= MIN_EXPECTED_FULL, df.exp >= MIN_EXPECTED_FADED], [2, 1], 0)
            if encoding == "count":
                df["z"] = obs
                zmax = float(np.nanpercentile(obs[m_city], 97))
                res = dict(zmin=0, zmax=zmax, diverging=False, colorbar_title=f"{what}<br>(total)",
                           tickvals=[0, zmax], ticktext=["0", f"{zmax:,.0f}+"],
                           headline=f"{title}: total requests (not adjusted for population)", withhold_thin=False,
                           note="Raw counts ignore how many people live in each tract; compare with rate or surprise.")
            elif encoding == "rate":
                df["z"] = rate
                zmax = float(np.nanpercentile(rate[m_city], 97))
                unit = "complaints per violation" if layer == "gap" else "per 100k residents per year"
                res = dict(zmin=0, zmax=zmax, diverging=False, colorbar_title=f"{what}<br>{unit}",
                           tickvals=[0, zmax], ticktext=["0", f"{zmax:,.0f}+"],
                           headline=f"{title}: {unit}", note="")
            else:
                c = float(np.nanpercentile(np.abs(df.surprise[m_city]), 95))
                c = max(round(c, 1), 0.5)
                df["z"] = df.surprise.clip(-c, c)
                res = dict(zmin=-c, zmax=c, diverging=True, tickvals=[-c, 0, c],
                           ticktext=["clearly fewer", "as expected", "clearly more"],
                           colorbar_title={"propensity": "Requests compared with expected",
                                           "burden": "Violations compared with expected",
                                           "gap": "Complaints per violation, compared with average"}[layer],
                           headline={"propensity": f"{title}: where are requests unusual?",
                                     "burden": "Heat / hot water: where are violations unusual?",
                                     "gap": "Heat / hot water: where do complaints and violations part ways?"}[layer],
                           note="A deeper colour means clearer evidence that the tract differs from expected."
                                + ("" if layer == "propensity" else " Most violations follow a 311 complaint, so tenants who never call are largely missing here too."))
            df["detail"] = (df.theta.map("{:.2f}".format) + "× expected (likely range " + df.theta_lo.map("{:.2f}".format)
                            + "–" + df.theta_hi.map("{:.2f}".format) + ")")
            res["what"] = what
        else:
            raise ValueError(layer)

        scope = df[self.scope_mask(borough)].copy()
        scope["z"] = scope["z"].astype(float)
        return LayerResult(table=scope, **res)

    def _unavailable(self, df, ctype, borough, msg) -> LayerResult:
        scope = df[self.scope_mask(borough)].copy()
        scope["z"], scope["cert"], scope["detail"] = np.nan, 0, ""
        return LayerResult(scope, -1, 1, True, "", [], [], f"{COMPLAINT_TYPES[ctype]['short']}: layer unavailable", msg)

    # ---- selection-driven views ------------------------------------------------------------------------------
    def neighbourhoods(self, borough: str | None) -> list[dict]:
        """Dropdown options for the neighbourhoods (NTAs) with mapped tracts, by name; some names occur in two boroughs."""
        t = self.tracts[self.scope_mask(borough)]
        pairs = t[["nta", "boro"]].drop_duplicates().sort_values(["nta", "boro"])
        return [{"label": f"{nta} · {boro}", "value": f"{boro}|{nta}"} for nta, boro in pairs.itertuples(index=False)]

    def neighbourhood_tracts(self, key: str) -> list[int]:
        boro, nta = key.split("|", 1)
        t = self.tracts
        return np.flatnonzero(self.mapped & (t.boro == boro).to_numpy() & (t.nta == nta).to_numpy()).tolist()

    def selection_mask(self, selected: list[int] | None, borough: str | None) -> np.ndarray:
        scope = self.scope_mask(borough)
        if not selected:
            return scope
        sel = np.zeros(self.T, bool)
        sel[np.asarray(selected, dtype=int)] = True
        sel &= scope
        return sel if sel.any() else scope        # a selection with no tract in view means the whole view

    def daily_counts(self, ctype: str, y0: int, y1: int, sel: np.ndarray) -> np.ndarray:
        lo, hi = self._slice(ctype, y0, y1)
        keep = sel[self.tract[lo:hi]]
        return np.bincount(self.day[lo:hi][keep], minlength=N_DAYS)

    def monthly_rates(self, sel: np.ndarray, y0: int, y1: int) -> dict[str, np.ndarray]:
        """Monthly requests per 100k residents of the selected tracts, for every complaint type."""
        pop = self.pop[sel].sum()
        out = {}
        for c in TYPES:
            lo, hi = self._slice(c, y0, y1)
            keep = sel[self.tract[lo:hi]]
            months = MONTH_OF_DAY[self.day[lo:hi][keep]]
            out[c] = np.bincount(months, minlength=72) / pop * 1e5 if pop else np.zeros(72)
        return out

    def ecdf_inputs(self, ctype: str, y0: int, y1: int, sel: np.ndarray, scope: np.ndarray):
        """Sorted response times for each income tier (within scope) and for the explicit selection."""
        lo, hi = self._slice(ctype, y0, y1)
        tr, rs = self.tract[lo:hi], self.resp[lo:hi]
        ok = ~np.isnan(rs)
        tr, rs = tr[ok], rs[ok]
        out = {}
        in_scope = scope[tr]
        for k in (0, 1, 2):
            out[k] = np.sort(rs[in_scope & (self.tier[tr] == k)])
        out["sel"] = np.sort(rs[sel[tr]])
        return out


@lru_cache(maxsize=1)
def get_store() -> Store:
    return Store()
