"""Static figures of the results, drawn from the processed data: docs/figures/*.png.

Colours follow the dashboard (src/palette.py).   Usage: python -m src.report_figures
"""
import json

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.collections import PatchCollection
from matplotlib.colors import LinearSegmentedColormap
from matplotlib.patches import Polygon
from matplotlib.ticker import FixedLocator, NullLocator

from src import palette as P
from src.config import BOROUGHS, PROCESSED, ROOT
from src.data import get_store

OUT = ROOT / "docs" / "figures"
GRID = "#E4E4E4"
TIER_MARKERS = {0: "o", 1: "s", 2: "D"}
MARK = P.TIER[1]["color"]

plt.rcParams.update({"font.size": 8, "axes.titlesize": 9, "axes.edgecolor": "#BBBBBB", "axes.linewidth": 0.6,
                     "xtick.color": P.MUTED, "ytick.color": P.INK, "text.color": P.INK, "savefig.dpi": 300,
                     "font.family": "sans-serif", "font.sans-serif": ["Helvetica", "Arial", "DejaVu Sans"]})


def _clean(ax):
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.tick_params(axis="y", length=0)
    ax.grid(axis="x", color=GRID, linewidth=0.6)
    ax.set_axisbelow(True)


def _rings(geometry):
    polys = geometry["coordinates"] if geometry["type"] == "MultiPolygon" else [geometry["coordinates"]]
    return [np.array(p[0]) for p in polys]


def encodings_maps(store) -> None:
    """The same street-condition requests as a count, a rate and a surprise map."""
    gj = json.loads((ROOT / "assets" / "tracts_simplified.geojson").read_text())
    shapes = {f["properties"]["geoid"]: _rings(f["geometry"]) for f in gj["features"]}
    fig, axes = plt.subplots(1, 3, figsize=(7.0, 2.7))
    names = {"count": "(a) Raw count", "rate": "(b) Rate per 100k", "surprise": "(c) Bayesian surprise"}
    for ax, (encoding, name) in zip(axes, names.items()):
        res = store.layer("Street Condition", 2019, 2024, "propensity", encoding, None)
        scale = P.DIVERGING if res.diverging else P.SEQUENTIAL
        cmap = LinearSegmentedColormap.from_list(encoding, [(stop, colour) for stop, colour in scale])
        patches, colours = [], []
        for row in res.table.itertuples():
            thin = res.withhold_thin and row.cert == 0
            colour = P.NO_DATA if thin else cmap(np.clip((row.z - res.zmin) / (res.zmax - res.zmin), 0, 1))[:3]
            for ring in shapes[row.geoid]:
                patches.append(Polygon(ring, closed=True))
                colours.append(colour)
        ax.add_collection(PatchCollection(patches, facecolors=colours, edgecolors="white", linewidths=0.05))
        ax.autoscale_view()
        ax.set_aspect(1 / np.cos(np.radians(40.7)))
        ax.axis("off")
        ax.set_title(name, loc="left")
        bar = ax.inset_axes([0.02, 0.93, 0.5, 0.035])
        bar.imshow(np.linspace(0, 1, 256)[None, :], aspect="auto", cmap=cmap)
        bar.set_yticks([])
        bar.set_xticks([0, 255] if not res.diverging else [0, 128, 255])
        labels = res.ticktext if not res.diverging else ["fewer", "expected", "more"]
        bar.set_xticklabels(labels, fontsize=6)
        bar.tick_params(length=0, pad=1)
        bar.spines[:].set_visible(False)
    fig.subplots_adjust(left=0, right=1, top=0.9, bottom=0, wspace=0.02)
    fig.savefig(OUT / "results_encodings.png", bbox_inches="tight", pad_inches=0.02)
    plt.close(fig)


def denominator(findings: dict) -> None:
    """Highest- over lowest-income third for street conditions, per resident and per street-km."""
    data = findings["street_condition_robustness"]
    scopes = ["New York City"] + [BOROUGHS[k] for k in sorted(BOROUGHS)]
    resident = [data["per_100k_residents_per_year"][s]["highest"] / data["per_100k_residents_per_year"][s]["lowest"]
                for s in scopes]
    street = [data["per_street_km_per_year"][s]["highest"] / data["per_street_km_per_year"][s]["lowest"]
              for s in scopes]
    y = np.arange(len(scopes))[::-1]
    fig, ax = plt.subplots(figsize=(3.4, 2.4))
    ax.hlines(y, np.minimum(resident, street), np.maximum(resident, street), color="#BBBBBB", linewidth=1.2, zorder=1)
    ax.axvline(1, color=P.MUTED, linewidth=0.8, linestyle=(0, (3, 2)))
    ax.scatter(resident, y, s=34, color=MARK, label="per resident", zorder=3)
    ax.scatter(street, y, s=34, facecolor="white", edgecolor=MARK, linewidth=1.4, label="per km of street", zorder=3)
    for yy, a, b in zip(y, resident, street):
        for value, other in ((a, b), (b, a)):
            right = value >= other
            ax.annotate(f"{value:.2f}", (value, yy), xytext=(5 if right else -5, 0), textcoords="offset points",
                        va="center", ha="left" if right else "right", fontsize=6.5,
                        bbox=dict(facecolor="white", edgecolor="none", pad=0.6), zorder=4)
    ax.set_yticks(y, scopes)
    ax.set_xlim(0.5, 2.85)
    ax.set_xlabel("highest-income third ÷ lowest-income third")
    _clean(ax)
    ax.legend(frameon=False, loc="lower center", bbox_to_anchor=(0.4, 1.0), ncols=2, fontsize=7, handletextpad=0.3)
    fig.tight_layout()
    fig.savefig(OUT / "results_denominator.png")
    plt.close(fig)


def income_by_type(findings: dict) -> None:
    data = findings["requests_per_100k_by_income"]
    rows = sorted(data.items(), key=lambda kv: kv[1]["highest"] / kv[1]["lowest"])
    ratios = [v["highest"] / v["lowest"] for _, v in rows]
    y = np.arange(len(rows))
    fig, ax = plt.subplots(figsize=(3.4, 2.2))
    ax.set_xscale("log")
    ax.hlines(y, 1, ratios, color="#BBBBBB", linewidth=1.2)
    ax.axvline(1, color=P.MUTED, linewidth=0.8, linestyle=(0, (3, 2)))
    ax.scatter(ratios, y, s=34, color=MARK, zorder=3)
    for yy, r in zip(y, ratios):
        ax.annotate(f"{r:.2f}×", (r, yy), xytext=(6 if r >= 1 else -6, 0), textcoords="offset points", va="center",
                    ha="left" if r >= 1 else "right", fontsize=7)
    ax.set_yticks(y, [name for name, _ in rows])
    ax.set_xlim(0.22, 3.2)
    ax.xaxis.set_major_locator(FixedLocator([0.25, 0.5, 1, 2]))
    ax.xaxis.set_minor_locator(NullLocator())
    ax.set_xticklabels(["¼×", "½×", "1×", "2×"])
    ax.set_xlabel("highest ÷ lowest income third, per resident", x=0.35)
    _clean(ax)
    fig.tight_layout()
    fig.savefig(OUT / "results_income_by_type.png")
    plt.close(fig)


def groups_against_median(findings: dict) -> None:
    """Median tract in each third of income and of limited-English households, relative to the typical tract."""
    data = findings["groups_against_the_median"]
    order = sorted(data["income"]["types"], key=lambda t: max(data["income"]["types"][t]["ratio_to_typical_tract"].values())
                   / min(data["income"]["types"][t]["ratio_to_typical_tract"].values()))
    y = np.arange(len(order))
    fig, axes = plt.subplots(1, 2, figsize=(7.0, 2.35), sharey=True)
    titles = {"income": "(a) Thirds of tracts by median income", "language": "(b) Thirds by households with limited English"}
    names = {"income": ("lowest-income", "middle", "highest-income"), "language": ("fewest limited-English", "middle", "most limited-English")}
    for ax, grouping in zip(axes, ("income", "language")):
        ax.set_xscale("log")
        ax.axvline(1, color=P.MUTED, linewidth=0.8, linestyle=(0, (3, 2)))
        for k, tier in enumerate(("lowest", "middle", "highest")):
            r = np.array([data[grouping]["types"][t]["ratio_to_typical_tract"][tier] for t in order])
            lo = np.array([data[grouping]["types"][t]["interval_95"][tier][0] for t in order])
            hi = np.array([data[grouping]["types"][t]["interval_95"][tier][1] for t in order])
            ax.errorbar(r, y + (1 - k) * 0.24, xerr=[r - lo, hi - r], fmt=TIER_MARKERS[k], ms=4.2, color=P.TIER[k]["color"],
                        elinewidth=1.1, capsize=1.6, label=names[grouping][k], zorder=3)
        ax.set_title(titles[grouping], loc="left")
        ax.set_yticks(y, order)
        ax.set_xlim(0.4, 2.7)
        ax.xaxis.set_major_locator(FixedLocator([0.5, 1, 2]))
        ax.xaxis.set_minor_locator(NullLocator())
        ax.set_xticklabels(["0.5×", "1×", "2×"])
        ax.set_xlabel("median tract in the third ÷ typical tract (bars: 95% interval)", fontsize=7)
        ax.legend(frameon=False, fontsize=6.5, loc="upper center", bbox_to_anchor=(0.5, -0.30), ncols=3, handletextpad=0.2, columnspacing=1.0)
        _clean(ax)
    fig.tight_layout()
    fig.savefig(OUT / "results_groups.png", bbox_inches="tight", pad_inches=0.03)
    plt.close(fig)


def response(findings: dict) -> None:
    data = findings["response_times"]
    types = list(data)
    y = np.arange(len(types))[::-1]
    fig, axes = plt.subplots(1, 2, figsize=(7.0, 2.3), sharey=True)
    for ax, key, title in zip(axes, ("median_days", "p90_days"), ("Median", "90th percentile")):
        ax.set_xscale("log")
        for k, name in enumerate(("lowest", "middle", "highest")):
            ax.scatter([data[t][name][key] for t in types], y + (1 - k) * 0.22, s=18, marker=TIER_MARKERS[k],
                       color=P.TIER[k]["color"], label=P.TIER[k]["label"], zorder=3)
        ax.set_title(title, loc="left")
        ax.set_yticks(y, types)
        _clean(ax)
        ax.xaxis.set_minor_locator(NullLocator())
    for ax, ticks, labels in ((axes[0], [1 / 1440, 1 / 24, 1, 7], ["1 min", "1 h", "1 day", "1 week"]),
                              (axes[1], [0.25, 1, 7, 30], ["6 h", "1 day", "1 week", "30 days"])):
        ax.xaxis.set_major_locator(FixedLocator(ticks))
        ax.set_xticklabels(labels)
    handles, labels = axes[0].get_legend_handles_labels()
    fig.legend(handles, labels, frameon=False, ncols=3, loc="upper center", fontsize=7)
    fig.tight_layout(rect=(0, 0, 1, 0.9))
    fig.savefig(OUT / "results_response.png")
    plt.close(fig)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    findings = json.loads((PROCESSED / "findings.json").read_text())
    encodings_maps(get_store())
    denominator(findings)
    income_by_type(findings)
    groups_against_median(findings)
    response(findings)
    print("wrote", ", ".join(sorted(p.name for p in OUT.glob("results_*.png"))))


if __name__ == "__main__":
    main()
