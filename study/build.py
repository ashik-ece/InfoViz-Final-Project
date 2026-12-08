"""Build the user-study stimuli (site/study/stimuli.json) and the answer key (study/answer_key.json).

Run: python -m study.build

The study compares the three map encodings (raw count, rate per 100k, Bayesian surprise) on "per resident" questions.
Areas are neighbourhoods (NTAs) drawn by a seeded random choice among all those that satisfy a rule on the data alone,
never on how any encoding happens to look. Colours, scales and certainty fading come from the dashboard's data layer.
"""
from __future__ import annotations

import itertools
import json
import math
import random

import numpy as np
from shapely.geometry import shape
from shapely.ops import unary_union

from src import palette as P
from src.config import ROOT
from src.data import HEAT, get_store

SEED = 6313
ENCODINGS = ["count", "rate", "surprise"]
SETS = {"A": ("Street Condition", "street-condition"), "B": ("Illegal Parking", "illegal-parking"), "C": ("Water System", "water-system")}
Y0, Y1 = 2019, 2024
N_PARTICIPANTS = 12
MIN_TRACTS, MIN_POP = 8, 30_000           # areas large enough to see on a city map
PAIR_RATIO = (1.4, 2.5)                   # true per-resident ratio between the two areas of a comparison
COUNT_AGREES, COUNT_MISLEADS = 1.15, 0.87  # ratio of mean tract counts (higher-rate area / lower-rate area)
CITY_HIGH, CITY_LOW = 1.3, 0.77           # area rate / city rate
TOP_MARGIN = 1.3                          # best of four / second best
MIN_SEPARATION = 0.04                     # degrees between areas shown together, so outlines do not touch
BASE_GREY = "#E6E6E6"
OPACITY = {0: 0.35, 1: 0.65, 2: 1.0}
MAP_WIDTH = 1000

STIMULI = ROOT / "site" / "study" / "stimuli.json"
ANSWER_KEY = ROOT / "study" / "answer_key.json"


# ---- colours -------------------------------------------------------------------------------------------------
def _rgb(hexcolor: str) -> np.ndarray:
    return np.array([int(hexcolor[i:i + 2], 16) for i in (1, 3, 5)], dtype=float)


def fill_colour(z: float, cert: int, zmin: float, zmax: float, scale: list) -> str:
    """Colour of one tract as the dashboard paints it: scale colour, certainty opacity, over a grey base."""
    if not np.isfinite(z):
        return BASE_GREY
    u = min(max((z - zmin) / (zmax - zmin), 0.0), 1.0)
    stops = [s for s, _ in scale]
    colour = np.array([np.interp(u, stops, [_rgb(c)[k] for _, c in scale]) for k in range(3)])
    mixed = OPACITY[cert] * colour + (1 - OPACITY[cert]) * _rgb(BASE_GREY)
    return "#" + "".join(f"{int(round(v)):02X}" for v in mixed)


# ---- geometry ------------------------------------------------------------------------------------------------
class Projection:
    """Equirectangular projection to SVG pixels (accurate enough at city scale)."""

    def __init__(self, bounds):
        self.minx, self.miny, self.maxx, self.maxy = bounds
        self.kx = math.cos(math.radians((self.miny + self.maxy) / 2))
        self.k = MAP_WIDTH / ((self.maxx - self.minx) * self.kx)
        self.height = (self.maxy - self.miny) * self.k

    def xy(self, lon, lat):
        return (lon - self.minx) * self.kx * self.k, (self.maxy - lat) * self.k

    def path(self, geom) -> str:
        parts = []
        for poly in getattr(geom, "geoms", [geom]):
            for ring in [poly.exterior, *poly.interiors]:
                pts = [self.xy(x, y) for x, y in ring.coords]
                parts.append("M" + "L".join(f"{x:.1f},{y:.1f}" for x, y in pts) + "Z")
        return "".join(parts)


# ---- areas ---------------------------------------------------------------------------------------------------
def area_table(store, ctype: str) -> dict[str, dict]:
    """Per neighbourhood: true rate relative to the city and the mean tract count (what a count map shows)."""
    agg = store.tract_agg(ctype, Y0, Y1)
    mapped, pop, n = store.mapped, store.pop, agg.n.to_numpy()
    nta = store.tracts.nta.to_numpy()
    city_rate = n[mapped].sum() / pop[mapped].sum()
    city_mean_n = n[mapped].mean()
    out = {}
    for name in sorted(set(nta[mapped])):
        m = mapped & (nta == name)
        if m.sum() < MIN_TRACTS or pop[m].sum() < MIN_POP:
            continue
        out[name] = {"ratio": float(n[m].sum() / pop[m].sum() / city_rate),
                     "mean_n": float(n[m].mean()), "city_mean_n": float(city_mean_n)}
    return out


class Picker:
    def __init__(self, shapes: dict, rng: random.Random):
        self.shapes, self.rng, self.used = shapes, rng, set()

    def apart(self, names) -> bool:
        return all(self.shapes[a].distance(self.shapes[b]) >= MIN_SEPARATION for a, b in itertools.combinations(names, 2))

    def take(self, candidates: list[tuple], what: str) -> list[str]:
        ok = [c for c in candidates if not self.used & set(c) and self.apart(c)]
        if not ok:
            raise RuntimeError(f"no areas satisfy the rule for {what}")
        chosen = list(self.rng.choice(sorted(ok)))
        self.used |= set(chosen)
        self.rng.shuffle(chosen)
        return chosen


def pairs(areas: dict, cue: str) -> list[tuple]:
    out = []
    for a, b in itertools.combinations(areas, 2):
        hi, lo = (a, b) if areas[a]["ratio"] > areas[b]["ratio"] else (b, a)
        if not PAIR_RATIO[0] <= areas[hi]["ratio"] / areas[lo]["ratio"] <= PAIR_RATIO[1]:
            continue
        count_ratio = areas[hi]["mean_n"] / areas[lo]["mean_n"]
        if (cue == "agrees" and count_ratio >= COUNT_AGREES) or (cue == "misleads" and count_ratio <= COUNT_MISLEADS):
            out.append((a, b))
    return out


def place_winner(areas: dict, names: list[str], position: int) -> list[str]:
    """Reorder areas so that the one with the highest true rate gets the letter at `position`."""
    best = max(names, key=lambda n: areas[n]["ratio"])
    rest = [n for n in names if n != best]
    return rest[:position] + [best] + rest[position:]


# ---- trials --------------------------------------------------------------------------------------------------
def compare_trial(areas, names, noun, trial_id, cue):
    letters = "AB"[:len(names)]
    best = letters[int(np.argmax([areas[n]["ratio"] for n in names]))]
    shown = {"id": trial_id, "areas": names,
             "question": f"Which area has more {noun} requests per resident?",
             "options": [f"Area {x}" for x in letters]}
    key = {"answer": f"Area {best}", "kind": "compare", "count_cue": cue}
    return shown, key


def city_cue(area) -> str:
    """Does the area's typical tract count lie on the same side of the city average as its true rate?"""
    return "agrees" if (area["mean_n"] > area["city_mean_n"]) == (area["ratio"] > 1) else "misleads"


def four_cue(areas, names) -> str:
    """Is the area with the highest true rate also the one with the highest typical tract count?"""
    same = max(names, key=lambda n: areas[n]["ratio"]) == max(names, key=lambda n: areas[n]["mean_n"])
    return "agrees" if same else "misleads"


def city_trial(areas, names, noun, trial_id):
    area = areas[names[0]]
    above = area["ratio"] > 1
    cue = city_cue(area)
    shown = {"id": trial_id, "areas": names,
             "question": f"Compared with the city as a whole, does area A have more or fewer {noun} requests per resident?",
             "options": ["More than the city", "Fewer than the city"]}
    key = {"answer": shown["options"][0 if above else 1], "kind": "vs_city", "count_cue": cue}
    return shown, key


def four_trial(areas, names, noun, trial_id):
    ratios = [areas[n]["ratio"] for n in names]
    best = int(np.argmax(ratios))
    cue = four_cue(areas, names)
    shown = {"id": trial_id, "areas": names, "question": f"Which area has the most {noun} requests per resident?",
             "options": [f"Area {x}" for x in "ABCD"]}
    key = {"answer": f"Area {'ABCD'[best]}", "kind": "best_of_four", "count_cue": cue}
    return shown, key


def build_trials(store, picker: Picker) -> tuple[dict, dict]:
    sets, key = {}, {}
    rng = picker.rng
    four_letters = rng.sample(range(4), len(SETS))       # a different winning letter for each best-of-four question
    # the "versus city" rule has the fewest candidates, so those areas are drawn for every set first
    city_areas = {}
    more_than_city = rng.sample([True, True, False], len(SETS))      # so the answer is not the same in every set
    for (set_id, (ctype, _)), more in zip(SETS.items(), more_than_city):
        far = [(n,) for n, a in area_table(store, ctype).items()
               if (a["ratio"] >= CITY_HIGH if more else a["ratio"] <= CITY_LOW) and city_cue(a) == "misleads"]
        city_areas[set_id] = picker.take(far, f"{set_id} city")
    for set_id, (ctype, noun) in SETS.items():
        areas = area_table(store, ctype)
        practice, _ = compare_trial(areas, picker.take(pairs(areas, "agrees"), "practice"), noun, f"{set_id}-practice", "agrees")
        trials = []
        winners = rng.sample([0, 0, 1, 1], 4)             # per set, "Area A" and "Area B" are each right twice
        for i, cue in enumerate(["agrees", "agrees", "misleads", "misleads"], 1):
            names = place_winner(areas, picker.take(pairs(areas, cue), f"{set_id} {cue}"), winners[i - 1])
            trials.append(compare_trial(areas, names, noun, f"{set_id}-{i}", cue))
        trials.append(city_trial(areas, city_areas[set_id], noun, f"{set_id}-5"))
        free = [n for n in areas if n not in picker.used]
        quads = []
        for _ in range(20_000):
            q = tuple(sorted(rng.sample(free, 4)))
            top = sorted((areas[n]["ratio"] for n in q), reverse=True)
            if top[0] / top[1] >= TOP_MARGIN and four_cue(areas, q) == "agrees" and picker.apart(q):
                quads.append(q)
            if len(quads) >= 200:
                break
        names = place_winner(areas, picker.take(quads, f"{set_id} four"), four_letters["ABC".index(set_id)])
        trials.append(four_trial(areas, names, noun, f"{set_id}-6"))
        sets[set_id] = {"complaint": ctype, "noun": noun, "practice": practice, "trials": [t for t, _ in trials]}
        key.update({t["id"]: k for t, k in trials})
    return sets, key


# ---- dashboard tasks -----------------------------------------------------------------------------------------
def dashboard_tasks(store) -> tuple[list, dict]:
    """Three tasks on the live dashboard; each answer is recomputed from the data and must be clear-cut."""
    city = store.scope_mask(None)
    daily = store.daily_counts(HEAT, Y0, Y1, city)
    days = np.datetime64("2019-01-01") + np.arange(len(daily))
    month = days.astype("datetime64[M]").astype(int) % 12 + 1
    monthly = {name: daily[month == m].mean() for name, m in [("January", 1), ("April", 4), ("August", 8), ("October", 10)]}

    rates = store.monthly_rates(store.scope_mask("081"), Y0, Y1)
    queens = {label: rates[c].mean() for label, c in [("Residential noise", "Noise - Residential"), ("Heat / hot water", HEAT),
                                                     ("Illegal parking", "Illegal Parking"), ("Rodents", "Rodent")]}

    res = store.layer(HEAT, Y0, Y1, "burden", "surprise", None).table
    share = res.assign(up=res.z > 0).groupby("boro").up.mean()
    burden = {b: float(share[b]) for b in ["Bronx", "Queens", "Staten Island", "Brooklyn"]}

    tasks = [
        ("D1", "Set the complaint type to Heat / hot water. Using the calendar (view B), in which month are requests "
               "usually highest?", monthly),
        ("D2", "Set the borough to Queens. Using the small panels (view C), which of these complaint types has the highest "
               "request rate on average?", queens),
        ("D3", "Set the borough back to All, the complaint type to Heat / hot water and the layer to Burden. Which of these "
               "boroughs has the largest share of orange areas (more violations than expected)?", burden),
    ]
    shown, key = [], {}
    for task_id, question, values in tasks:
        ranked = sorted(values.values(), reverse=True)
        if ranked[0] < 1.1 * ranked[1]:
            raise RuntimeError(f"{task_id}: answer is not clear-cut ({values})")
        shown.append({"id": task_id, "question": question, "options": list(values)})
        key[task_id] = {"answer": max(values, key=values.get), "kind": "dashboard"}
    return shown, key


def schedule() -> list[list[dict]]:
    """Counterbalancing: every encoding order and every encoding/question-set pairing occurs equally often."""
    orders = list(itertools.permutations(range(3)))
    out = []
    for p in range(N_PARTICIPANTS):
        shift = (p % 3 + p // 6) % 3
        out.append([{"encoding": ENCODINGS[e], "set": "ABC"[(e + shift) % 3]} for e in orders[p % 6]])
    return out


def main() -> None:
    store = get_store()
    geo = json.loads((ROOT / "assets" / "tracts_simplified.geojson").read_text())
    by_id = {f["properties"].get("geoid", f.get("id")): shape(f["geometry"]) for f in geo["features"]}
    mapped = store.tracts[store.mapped]
    geoms = [by_id[g] for g in mapped.geoid]
    proj = Projection(unary_union(geoms).bounds)

    names = mapped.nta.to_numpy()
    shapes = {n: unary_union([g for g, m in zip(geoms, names) if m == n]).buffer(0.0006).buffer(-0.0006) for n in set(names)}

    picker = Picker(shapes, random.Random(SEED))
    sets, key = build_trials(store, picker)

    outlines = {}
    for n in sorted(picker.used):
        parts = list(getattr(shapes[n], "geoms", [shapes[n]]))
        big = [p for p in parts if p.area >= 0.1 * max(q.area for q in parts)]     # drop slivers and tiny islands
        main_part = max(big, key=lambda p: p.area)
        top_x, top_y = max(main_part.exterior.coords, key=lambda c: c[1])
        x, y = proj.xy(top_x, top_y)
        outlines[n] = {"d": proj.path(unary_union(big)), "x": round(x, 1), "y": round(y, 1)}

    maps = {}
    for set_id, info in sets.items():
        for enc in ENCODINGS:
            res = store.layer(info["complaint"], Y0, Y1, "propensity", enc, None)
            scale = P.DIVERGING if res.diverging else P.SEQUENTIAL
            table = res.table.set_index("geoid").loc[mapped.geoid]
            maps[f"{set_id}-{enc}"] = {
                "fills": [fill_colour(z, c, res.zmin, res.zmax, scale) for z, c in zip(table.z, table.cert)],
                "title": res.colorbar_title.replace("<br>", " "),
                "ticks": res.ticktext,
                "gradient": [c for _, c in scale],
            }

    # area names are replaced by opaque ids so that participants cannot rely on neighbourhood knowledge
    ids = {n: f"n{i}" for i, n in enumerate(sorted(outlines))}
    for info in sets.values():
        for t in [info["practice"], *info["trials"]]:
            t["areas"] = [ids[n] for n in t["areas"]]

    tasks, task_key = dashboard_tasks(store)
    key.update(task_key)

    stimuli = {"width": MAP_WIDTH, "height": round(proj.height), "tracts": [proj.path(g) for g in geoms],
               "outlines": {ids[n]: o for n, o in outlines.items()}, "maps": maps, "sets": sets,
               "dashboard": tasks, "schedule": schedule()}
    STIMULI.parent.mkdir(parents=True, exist_ok=True)
    STIMULI.write_text(json.dumps(stimuli, separators=(",", ":")))
    ANSWER_KEY.write_text(json.dumps(key, indent=1, sort_keys=True) + "\n")
    print(f"wrote {STIMULI} ({STIMULI.stat().st_size / 1e6:.2f} MB), {ANSWER_KEY} ({len(key)} items)")


if __name__ == "__main__":
    main()
