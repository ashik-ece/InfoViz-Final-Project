"""Colour-accessibility check for the dashboard palettes.

Run:  python check_accessibility.py      (needs numpy, matplotlib)
Writes docs/accessibility.md (numbers), docs/figures/accessibility_palettes.png (original, greyscale and three
colour-vision-deficiency simulations of every palette) and, when data/processed exists,
docs/figures/accessibility_map.png (the same simulations of a real map with many thin tracts).

* CVD simulation: Machado, Oliveira & Fernandes (2009) matrices at full severity, in linear RGB.
* Lightness: CIE L*.  Contrast: WCAG 2.x relative-luminance ratio (text needs 4.5:1, graphics 3:1).
"""
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from src import palette as P

ROOT = Path(__file__).resolve().parent
OUT_MD, OUT_PNG = ROOT / "docs" / "accessibility.md", ROOT / "docs" / "figures" / "accessibility_palettes.png"
OUT_MAP = ROOT / "docs" / "figures" / "accessibility_map.png"
VIEWS = ("Normal", "Greyscale", "Deuteranopia", "Protanopia", "Tritanopia")

MACHADO = {
    "Deuteranopia": np.array([[0.367322, 0.860646, -0.227968], [0.280085, 0.672501, 0.047413], [-0.011820, 0.042940, 0.968881]]),
    "Protanopia": np.array([[0.152286, 1.052583, -0.204868], [0.114503, 0.786281, 0.099216], [-0.003882, -0.048116, 1.051998]]),
    "Tritanopia": np.array([[1.255528, -0.076749, -0.178779], [-0.078411, 0.930809, 0.147602], [0.004733, 0.691367, 0.303900]]),
}


def rgb(h):
    h = h.lstrip("#")
    return np.array([int(h[i:i + 2], 16) for i in (0, 2, 4)]) / 255.0


def lin(c):
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def srgb(c):
    c = np.clip(c, 0, 1)
    return np.where(c <= 0.0031308, c * 12.92, 1.055 * c ** (1 / 2.4) - 0.055)


def luminance(c):
    return float(lin(c) @ np.array([0.2126, 0.7152, 0.0722]))


def lstar(c):
    y = luminance(c)
    return 116 * y ** (1 / 3) - 16 if y > 0.008856 else 903.3 * y


def contrast(a, b):
    la, lb = sorted([luminance(rgb(a)), luminance(rgb(b))], reverse=True)
    return (la + 0.05) / (lb + 0.05)


def cvd(c, m):
    return srgb(m @ lin(c))


def lab(c):
    xyz = lin(c) @ np.array([[0.4124, 0.2126, 0.0193], [0.3576, 0.7152, 0.1192], [0.1805, 0.0722, 0.9505]])
    xyz = xyz / np.array([0.95047, 1.0, 1.08883])
    f = np.where(xyz > 0.008856, np.cbrt(xyz), 7.787 * xyz + 16 / 116)
    return np.array([116 * f[1] - 16, 500 * (f[0] - f[1]), 200 * (f[1] - f[2])])


def delta_e(a, b):
    return float(np.linalg.norm(lab(a) - lab(b)))


def seen(c, view):
    """Colour `c` (RGB 0-1) as it appears under one of VIEWS."""
    if view == "Normal":
        return c
    if view == "Greyscale":
        return srgb(np.repeat(luminance(c), 3))
    return cvd(c, MACHADO[view])


def thin_data_section():
    """Can a tract with too little data be mistaken for a measured value? Old opacity fading against grey plus cross."""
    values = ramp(P.DIVERGING, 201)
    grey = rgb("#E6E6E6")
    faded = [0.35 * c + 0.65 * grey for c in values]        # the earlier design: low certainty = 35% opacity
    flat = rgb(P.NO_DATA)
    lines = ["## Tracts with too little data", "",
             "An earlier version faded these tracts (35% opacity). They are now flat grey **with a cross**. The table gives the CIE76 "
             "Delta-E between such a tract and the closest colour on the diverging scale (below about 10 two patches this small are hard to tell apart).", "",
             "| Vision | Faded tract to closest scale colour (median over the scale) | Grey fill to closest scale colour |", "|---|---|---|"]
    for view in VIEWS:
        full = [seen(c, view) for c in values]
        old = np.median([min(delta_e(seen(f, view), v) for v in full) for f in faded])
        new = min(delta_e(seen(flat, view), v) for v in full)
        lines.append(f"| {view} | {old:.1f} | {new:.1f} |")
    lines += ["", f"Fading therefore produced colours that were also on the scale. Grey is not enough by itself either, which is why every such "
              f"tract also carries a cross (`{P.THIN_MARK}` on `{P.NO_DATA}`, contrast {contrast(P.THIN_MARK, P.NO_DATA):.1f}:1): a shape cue that "
              "needs no colour vision.", ""]
    return lines


def map_simulation():
    """Draw one real map with many thin tracts, old design and current design, under every simulated vision."""
    from matplotlib.collections import PolyCollection

    from src.config import PROCESSED
    if not (PROCESSED / "requests.parquet").exists():
        return
    from src.data import get_store
    store = get_store()
    res = store.layer("Rodent", 2024, 2024, "propensity", "surprise", None)
    t = res.table
    geo = json.loads((ROOT / "assets" / "tracts_simplified.geojson").read_text())
    rings = {}
    for f in geo["features"]:
        g = f["geometry"]
        polys = [g["coordinates"]] if g["type"] == "Polygon" else g["coordinates"]
        rings[f["properties"].get("geoid", f.get("id"))] = [np.array(poly[0]) for poly in polys]
    scale = ramp(P.DIVERGING, 201)
    colour = [scale[int(round(200 * (z - res.zmin) / (res.zmax - res.zmin)))] for z in t.z]
    thin = (t.cert == 0).to_numpy()
    opacity = t.cert.map({0: 0.35, 1: 0.65, 2: 1.0}).to_numpy()
    designs = {"Before: faded": [o * c + (1 - o) * rgb("#E6E6E6") for c, o in zip(colour, opacity)],
               "Now: grey + cross": [rgb(P.NO_DATA) if th else c for c, th in zip(colour, thin)]}
    centre = store.tracts.loc[t.idx]
    fig, axes = plt.subplots(len(designs), len(VIEWS), figsize=(13, 5.2))
    for i, (name, fills) in enumerate(designs.items()):
        for j, view in enumerate(VIEWS):
            ax = axes[i, j]
            polys, cols = [], []
            for geoid, fill in zip(t.geoid, fills):
                for ring in rings[geoid]:
                    polys.append(ring)
                    cols.append(np.clip(seen(fill, view), 0, 1))
            ax.add_collection(PolyCollection(polys, facecolors=cols, edgecolors="white", linewidths=0.1))
            if i == 1:
                ax.plot(centre.lon[thin], centre.lat[thin], "x", color=P.THIN_MARK, ms=1.8, mew=0.5)
            ax.autoscale_view()
            ax.set_aspect(1 / np.cos(np.radians(40.7)))
            ax.set_xticks([])
            ax.set_yticks([])
            ax.set_frame_on(False)
            if i == 0:
                ax.set_title(view, fontsize=11)
            if j == 0:
                ax.set_ylabel(name, fontsize=11)
    plt.tight_layout()
    fig.savefig(OUT_MAP, dpi=170)
    plt.close(fig)
    print("wrote", OUT_MAP, f"({thin.mean():.0%} of tracts have too little data here)")


def ramp(stops, n=64):
    xs = [s[0] for s in stops]
    cols = np.array([rgb(s[1]) for s in stops])
    t = np.linspace(0, 1, n)
    return np.stack([np.interp(t, xs, cols[:, i]) for i in range(3)], axis=1)


def main():
    OUT_MD.parent.mkdir(parents=True, exist_ok=True)
    div, seq = ramp(P.DIVERGING), ramp(P.SEQUENTIAL)
    tiers = {P.TIER[k]["label"]: rgb(P.TIER[k]["color"]) for k in P.TIER}
    lines = ["# Colour accessibility check", "", "Generated by `python check_accessibility.py`. Do not edit by hand.", ""]

    lines += ["## Diverging palette (PuOr): fewer / faster  to  more / slower", "",
              "| Stop | Hex | L* |", "|---|---|---|"]
    for name, hx in [("under (darkest purple)", P.PU_UNDER), ("under (light)", P.PU_UNDER_LIGHT), ("as expected", P.NEUTRAL),
                     ("over (light)", P.OR_OVER_LIGHT), ("over (darkest orange)", P.OR_OVER)]:
        lines.append(f"| {name} | `{hx}` | {lstar(rgb(hx)):.1f} |")
    lines += ["", "Colour-vision-deficiency separation between the two extremes (CIE76 Delta-E, >= 20 means clearly different):", "",
              "| Vision | Delta-E purple vs orange | L* purple | L* orange |", "|---|---|---|---|"]
    a, b = rgb(P.PU_UNDER), rgb(P.OR_OVER)
    lines.append(f"| Normal | {delta_e(a, b):.0f} | {lstar(a):.0f} | {lstar(b):.0f} |")
    for n, m in MACHADO.items():
        lines.append(f"| {n} | {delta_e(cvd(a, m), cvd(b, m)):.0f} | {lstar(cvd(a, m)):.0f} | {lstar(cvd(b, m)):.0f} |")
    gray = [lstar(c) for c in div[::8]]
    lines += ["", f"Greyscale: the diverging ramp is *not* monotonic in lightness (L* runs {gray[0]:.0f} -> {min(gray):.0f}..{max(gray):.0f} -> {gray[-1]:.0f}), "
              "so direction is carried by hue **and** by the text labels on the colour bar (fewer / as expected / more) "
              "and in the hover text and data table.", ""]

    lines += thin_data_section()

    lines += ["## Sequential palette (Greens: counts, rates, calendar)", "",
              f"L* from {lstar(seq[0]):.0f} (low) to {lstar(seq[-1]):.0f} (high); monotonic = {bool(np.all(np.diff([lstar(c) for c in seq]) <= 0.5))}. "
              "Ordered data is carried by lightness, so the ramp survives greyscale and every CVD type. It shares no hue with the "
              "diverging scale, so purple and orange keep one meaning each.", ""]

    lines += ["## Income tiers (ECDF lines): lightness-ordered blues plus dash style", "", "| Tier | Hex | L* | Contrast vs white (graphics need 3:1) | Dash |", "|---|---|---|---|---|"]
    for v in P.TIER.values():
        lines.append(f"| {v['label']} | `{v['color']}` | {lstar(rgb(v['color'])):.0f} | {contrast(v['color'], '#FFFFFF'):.1f}:1 | {v['dash']} |")

    lines += ["", "## Text contrast", "", "| Text | Colour on | Ratio | WCAG AA (4.5:1) |", "|---|---|---|---|"]
    for name, fg, bg in [("Body text", P.INK, "#FFFFFF"), ("Muted/caption text", P.MUTED, "#FFFFFF"), ("Muted on page grey", P.MUTED, "#F4F4F6"),
                         ("Chip text", P.INK, "#EEF0F2"), ("Panel tag", "#FFFFFF", "#1F1F1F"), ("Focus ring vs white", "#111111", "#FFFFFF")]:
        r = contrast(fg, bg)
        lines.append(f"| {name} | `{fg}` on `{bg}` | {r:.1f}:1 | {'pass' if r >= 4.5 else 'graphics only (>= 3:1)' if r >= 3 else 'FAIL'} |")
    OUT_MD.write_text("\n".join(lines) + "\n")

    # figure: each palette under normal vision, greyscale and CVD
    views = [("Normal", lambda c: c), ("Greyscale", lambda c: np.repeat(lstar(c) / 100, 3)),
             *[(n, (lambda m: lambda c: cvd(c, m))(m)) for n, m in MACHADO.items()]]
    pal = [("Diverging (propensity, surprise, response)", div), ("Sequential (count, rate, calendar)", seq),
           ("Income tiers", np.array(list(tiers.values())))]
    fig, axes = plt.subplots(len(pal), len(views), figsize=(15, 4.2))
    for i, (pn, arr) in enumerate(pal):
        for j, (vn, f) in enumerate(views):
            img = np.array([f(c) for c in arr])[None, :, :]
            axes[i, j].imshow(np.clip(img, 0, 1), aspect="auto", interpolation="nearest")
            axes[i, j].set_xticks([])
            axes[i, j].set_yticks([])
            if i == 0:
                axes[i, j].set_title(vn)
            if j == 0:
                axes[i, j].set_ylabel(pn, rotation=0, ha="right", va="center", fontsize=9)
    plt.tight_layout()
    fig.savefig(OUT_PNG, dpi=150)
    print("wrote", OUT_MD, OUT_PNG)
    map_simulation()


if __name__ == "__main__":
    main()
