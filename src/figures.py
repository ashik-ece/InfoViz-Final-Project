"""Plotly figure builders for the four linked views (A map, B calendar, C small multiples, D ECDF)."""
from __future__ import annotations

import numpy as np
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots

from src import palette as P
from src.config import COMPLAINT_TYPES
from src.data import EPOCH, TYPES, LayerResult
from src.groups import GROUPINGS

FONT = dict(family="Inter, 'Helvetica Neue', Arial, sans-serif", size=13, color=P.INK)
DIMMED = 0.28                             # opacity of tracts outside the selection
GEOJSON_URL = "/assets/tracts_simplified.geojson"


def _hover(t: pd.DataFrame, what: str) -> pd.Series:
    inc = t.income.map(lambda v: f"${v:,.0f}" if pd.notna(v) else "n/a")
    cert = t.cert.map({0: "too little data to judge", 1: "medium certainty", 2: "high certainty"})
    numbers = ""
    if what:
        numbers = (what + ": <b>" + t.obs.map("{:,.0f}".format) + "</b> observed, <b>" + t.exp.map("{:,.0f}".format)
                   + "</b> expected<br>")
    return ("<b>" + t.nta + "</b> (" + t.boro + ")<br>Population " + t["pop"].map("{:,.0f}".format)
            + " · median income " + inc + "<br>" + numbers + t.detail + "<br>" + cert)


def map_figure(res: LayerResult, selected_idx: list[int] | None, tracts: pd.DataFrame, uirev: str) -> go.Figure:
    t = res.table.copy()
    t["hover"] = _hover(t, res.what) if len(t) and res.colorbar_title else ""
    fig = go.Figure()
    # base layer under the dimmed tracts outside a selection
    fig.add_trace(go.Choropleth(geojson=GEOJSON_URL, locations=t.geoid, z=np.zeros(len(t)), showscale=False,
                                colorscale=[[0, "#E6E6E6"], [1, "#E6E6E6"]], marker_line_color="white", marker_line_width=0.3,
                                hoverinfo="skip", name="base"))
    scale = P.DIVERGING if res.diverging else P.SEQUENTIAL
    selset = set(selected_idx) if selected_idx else set()
    available = bool(res.colorbar_title)
    thin = t.z.isna() | (res.withhold_thin & (t.cert == 0))
    groups = ((True, False) if selset else (None,))
    first = True
    for is_thin in (False, True):
        for in_sel in groups:
            sub = t[(thin == is_thin) & available]
            if in_sel is not None:
                sub = sub[sub.idx.isin(selset) == in_sel]
            if not len(sub):
                continue
            op = DIMMED if in_sel is False else 1.0      # focus on the selection, dim the rest
            common = dict(geojson=GEOJSON_URL, locations=sub.geoid, marker_opacity=op, marker_line_color="white", marker_line_width=0.3,
                          selected=dict(marker=dict(opacity=op)), unselected=dict(marker=dict(opacity=op)),     # plotly must not re-dim
                          text=sub.hover, hovertemplate="%{text}<extra></extra>")
            if is_thin:
                fig.add_trace(go.Choropleth(z=np.zeros(len(sub)), colorscale=[[0, P.NO_DATA], [1, P.NO_DATA]], showscale=False,
                                            name="too few", **common))
                continue
            fig.add_trace(go.Choropleth(
                z=sub.z, zmin=res.zmin, zmax=res.zmax, colorscale=scale, showscale=first,
                colorbar=dict(title=dict(text=res.colorbar_title.replace("<br>", " "), font=dict(size=12), side="top"),
                              tickvals=res.tickvals, ticktext=res.ticktext, orientation="h", thickness=12, len=0.6, x=0.5, y=1.0,
                              xanchor="center", yanchor="bottom", tickfont=dict(size=12), outlinewidth=0),
                name="values", **common))
            first = False
    if available and thin.any():       # a cross on every tract with too little data
        cross = tracts.loc[t.idx[thin]]
        fig.add_trace(go.Scattergeo(lon=cross.lon, lat=cross.lat, mode="markers", name="crosses", hoverinfo="skip", showlegend=False,
                                    marker=dict(symbol="x-thin", size=5, line=dict(width=1, color=P.THIN_MARK))))
    # selection outline (enclosure): selected tracts get a dark border
    if selected_idx:
        geo = tracts.loc[list(selected_idx), "geoid"]
        geo = geo[geo.isin(t.geoid)]
        fig.add_trace(go.Choropleth(geojson=GEOJSON_URL, locations=geo, z=np.ones(len(geo)), showscale=False,
                                    colorscale=[[0, "rgba(0,0,0,0)"], [1, "rgba(0,0,0,0)"]], marker_line_color=P.SELECTION,
                                    marker_line_width=1.6, hoverinfo="skip", name="selection"))
    # invisible centroid points: they provide box/lasso/click selection (choropleth traces cannot be brushed everywhere)
    cen = tracts.loc[t.idx]
    fig.add_trace(go.Scattergeo(lon=cen.lon, lat=cen.lat, customdata=t.idx, mode="markers", name="select",
                                marker=dict(size=9, color="rgba(0,0,0,0.0)"), hoverinfo="skip", showlegend=False,
                                selected=dict(marker=dict(color=P.SELECTION, size=4, opacity=0.9)),
                                unselected=dict(marker=dict(opacity=0.0))))
    if not res.colorbar_title:          # layer not available for this complaint type: say so on the map itself
        fig.add_annotation(text=f"<b>Not available for this complaint type</b><br>{res.note}", xref="paper", yref="paper", x=0.5, y=0.5,
                           showarrow=False, align="center", bgcolor="rgba(255,255,255,0.92)", bordercolor="#8C8C8C", borderwidth=1,
                           borderpad=8, font=dict(size=13, color=P.INK))
    pad = 0.01
    fig.update_geos(visible=False, projection_type="mercator", bgcolor="rgba(0,0,0,0)",
                    lonaxis_range=[cen.lon.min() - pad, cen.lon.max() + pad], lataxis_range=[cen.lat.min() - pad, cen.lat.max() + pad])
    fig.update_layout(margin=dict(l=0, r=0, t=56, b=0), font=FONT, paper_bgcolor="white", showlegend=False,
                      dragmode="select", clickmode="event+select", uirevision=uirev, hoverlabel=dict(font_size=12, align="left"))
    return fig


def calendar_figure(daily: np.ndarray, y0: int, y1: int, title_type: str) -> go.Figure:
    years = list(range(y0, y1 + 1))
    zmax = max(float(np.percentile(daily[daily > 0], 97)) if (daily > 0).any() else 1.0, 1.0)
    fig = make_subplots(rows=len(years), cols=1, shared_xaxes=False, vertical_spacing=0.035 if len(years) > 3 else 0.06)
    for r, y in enumerate(years, 1):
        dates = pd.date_range(f"{y}-01-01", f"{y}-12-31")
        jan1_wd = dates[0].day_of_week
        wk = (dates.day_of_year - 1 + jan1_wd) // 7
        z = np.full((7, 54), np.nan)
        txt = np.full((7, 54), "", dtype=object)
        vals = daily[(dates - EPOCH).days]
        z[dates.day_of_week, wk] = vals
        txt[dates.day_of_week, wk] = [f"{d:%a %d %b %Y}: {int(v):,} requests" for d, v in zip(dates, vals)]
        fig.add_trace(go.Heatmap(z=z, text=txt, hovertemplate="%{text}<extra></extra>", zmin=0, zmax=zmax,
                                 colorscale=P.SEQUENTIAL, xgap=1, ygap=1, showscale=(r == 1),
                                 colorbar=dict(title=dict(text="Requests<br>per day", font=dict(size=11)), thickness=10, len=0.9,
                                               tickfont=dict(size=11), outlinewidth=0)), row=r, col=1)
        month_starts = [(pd.Timestamp(f"{y}-{m:02d}-01").day_of_year - 1 + jan1_wd) // 7 for m in range(1, 13)]
        fig.update_xaxes(tickvals=month_starts if r == len(years) else [], ticktext=list("JFMAMJJASOND") if r == len(years) else [],
                         showgrid=False, zeroline=False, row=r, col=1, tickfont=dict(size=11))
        fig.update_yaxes(autorange="reversed", tickvals=[0, 2, 4], ticktext=["Mon", "Wed", "Fri"], showgrid=False, zeroline=False,
                         row=r, col=1, tickfont=dict(size=10))
        fig.add_annotation(xref="paper", yref=f"y{'' if r == 1 else r} domain", x=-0.075, y=0.5, text=f"<b>{y}</b>",
                           showarrow=False, xanchor="right", font=dict(size=11))
    fig.update_layout(margin=dict(l=78, r=10, t=4, b=22), font=FONT, paper_bgcolor="white", plot_bgcolor="white",
                      height=max(260, 62 * len(years) + 40))
    return fig


def small_multiples(sel_rates: dict[str, np.ndarray], city_rates: dict[str, np.ndarray], y0: int, y1: int,
                    active: str, differs: bool) -> go.Figure:
    m0, m1 = (y0 - 2019) * 12, (y1 - 2019 + 1) * 12
    months = pd.date_range("2019-01-01", periods=72, freq="MS")[m0:m1]
    ymax = max(max(v[m0:m1].max() for v in city_rates.values()), max(v[m0:m1].max() for v in sel_rates.values())) * 1.08
    titles = [f"<b>{COMPLAINT_TYPES[c]['short']}</b>" if c == active else COMPLAINT_TYPES[c]["short"] for c in TYPES]
    fig = make_subplots(rows=2, cols=3, subplot_titles=titles, shared_yaxes=True, shared_xaxes=True,
                        horizontal_spacing=0.03, vertical_spacing=0.14)
    for i, c in enumerate(TYPES):
        r, col = divmod(i, 3)
        r, col = r + 1, col + 1
        show = i == 0
        fig.add_trace(go.Scatter(x=months, y=city_rates[c][m0:m1], mode="lines", name="City overall", showlegend=show,
                                 line=dict(color=P.CITY_GREY, width=1.6, dash="dot" if differs else "solid"),
                                 hovertemplate="%{x|%b %Y}: %{y:.0f} per 100k<extra>City</extra>"), row=r, col=col)
        if differs:
            fig.add_trace(go.Scatter(x=months, y=sel_rates[c][m0:m1], mode="lines", name="Selected tracts", showlegend=show,
                                     line=dict(color=P.SELECTION, width=2.2),
                                     hovertemplate="%{x|%b %Y}: %{y:.0f} per 100k<extra>Selected</extra>"), row=r, col=col)
    fig.update_yaxes(range=[0, ymax], showgrid=True, gridcolor="#EAEAEA", tickfont=dict(size=11), zeroline=False)
    fig.update_xaxes(showgrid=False, tickfont=dict(size=11), tickformat="%b" if y0 == y1 else "%Y", dtick="M6" if y0 == y1 else "M12")
    for i, a in enumerate(fig.layout.annotations):     # left-align panel titles (direct labels)
        axis = fig.layout["xaxis" if i == 0 else f"xaxis{i + 1}"]
        a.update(xanchor="left", x=axis.domain[0], font=dict(size=12))
    fig.update_layout(margin=dict(l=40, r=10, t=26, b=24), font=FONT, paper_bgcolor="white", plot_bgcolor="white", height=330,
                      legend=dict(orientation="h", y=1.18, x=0.0, font=dict(size=11)))
    return fig


TIME_TICKS = dict(type="log", tickvals=[1 / 24, 0.25, 1, 3, 7, 30, 90, 365], ticktext=["1 h", "6 h", "1 d", "3 d", "1 wk", "30 d", "90 d", "1 yr"],
                  showgrid=True, gridcolor="#EFEFEF", range=[np.log10(1 / 144), np.log10(365)])
GAP_FLOOR = 10          # smallest half-range of the gap chart, in points, so that a small gap looks small


def _time_grid() -> np.ndarray:
    return np.logspace(np.log10(1 / 144), np.log10(365), 260)


def _share_closed(v: np.ndarray) -> np.ndarray:
    return np.searchsorted(v, _time_grid(), side="right") / len(v)


def gap_figure(curves: dict, has_selection: bool) -> go.Figure:
    """Share of requests closed by each time, as a difference from the highest-income third (percentage points)."""
    fig = go.Figure()
    if len(curves[2]) < 5:
        fig.add_annotation(text="Too few closed requests to compare", xref="paper", yref="paper", x=0.5, y=0.5, showarrow=False)
        return fig.update_layout(font=FONT, height=290, paper_bgcolor="white", plot_bgcolor="white")
    grid, ref = _time_grid(), _share_closed(curves[2])
    series = [(curves[k], P.TIER[k]["label"], P.TIER[k]["color"], P.TIER[k]["dash"], 2.6) for k in (0, 1)]
    if has_selection:
        series.append((curves["sel"], "Selected tracts", P.SELECTION, "solid", 3.2))
    span, biggest = GAP_FLOOR, None
    for v, label, colour, dash, width in series:
        if len(v) < 5:
            continue
        diff = 100 * (_share_closed(v) - ref)
        span = max(span, 5 * np.ceil(np.abs(diff).max() / 5))
        if biggest is None:                      # the lowest-income third is drawn first and is the one annotated
            i = int(np.abs(diff).argmax())
            biggest = (grid[i], diff[i])
        fig.add_trace(go.Scatter(x=grid, y=diff, mode="lines", name=label, line=dict(color=colour, width=width, dash=dash),
                                 customdata=100 * _share_closed(v),
                                 hovertemplate="after %{x:.2f} days: %{customdata:.0f}% closed (%{y:+.1f} points)<extra>" + label + "</extra>"))
    fig.add_hline(y=0, line=dict(color=P.TIER[2]["color"], width=2))
    fig.add_annotation(x=1, xref="paper", y=0, text="highest-income third = 0", showarrow=False, xanchor="right", yanchor="bottom",
                       font=dict(size=12, color=P.TIER[2]["color"]))
    for y, text, anchor in ((0.98, "▲ closed sooner", "top"), (0.02, "▼ closed later", "bottom")):
        fig.add_annotation(xref="paper", yref="paper", x=0.01, y=y, text=text, showarrow=False, xanchor="left", yanchor=anchor,
                           font=dict(size=12, color=P.MUTED))
    if biggest:
        x, y = biggest
        fig.add_annotation(x=np.log10(x), y=y, text=f"largest gap: {abs(y):.0f} in 100 requests", showarrow=True, arrowhead=2,
                           ax=24 if x < 3 else -24, xanchor="left" if x < 3 else "right", ay=-36 if y >= 0 else 36, font=dict(size=12), bgcolor="rgba(255,255,255,0.9)")
    fig.update_xaxes(title="Time since the request (log scale)", **TIME_TICKS)
    fig.update_yaxes(title="Closed by then, points", range=[-span, span], showgrid=True, gridcolor="#EFEFEF", zeroline=False, tickformat="+d")
    fig.update_layout(margin=dict(l=60, r=12, t=28, b=44), font=FONT, paper_bgcolor="white", plot_bgcolor="white", height=290,
                      legend=dict(orientation="h", x=0, y=1.02, yanchor="bottom", font=dict(size=12)))
    return fig


def ecdf_figure(curves: dict, has_selection: bool) -> go.Figure:
    grid = _time_grid()
    fig = go.Figure()
    for k in (0, 1, 2):
        v = curves[k]
        if len(v) < 5:
            continue
        spec = P.TIER[k]
        fig.add_trace(go.Scatter(x=grid, y=np.searchsorted(v, grid, side="right") / len(v), mode="lines", name=spec["label"],
                                 line=dict(color=spec["color"], width=2.4, dash=spec["dash"]),
                                 hovertemplate="%{y:.0%} closed within %{x:.2f} days<extra>" + spec["label"] + "</extra>"))
    v = curves["sel"]
    if has_selection and len(v) >= 5:
        fig.add_trace(go.Scatter(x=grid, y=np.searchsorted(v, grid, side="right") / len(v), mode="lines", name="Selected tracts",
                                 line=dict(color=P.SELECTION, width=3.2),
                                 hovertemplate="%{y:.0%} closed within %{x:.2f} days<extra>Selected tracts</extra>"))
    for q, lab in ((0.5, "median"), (0.9, "90th percentile")):
        fig.add_hline(y=q, line=dict(color="#BDBDBD", width=1, dash="dot"), annotation_text=lab, annotation_position="bottom right",
                      annotation_font=dict(size=10, color=P.MUTED))
    fig.update_xaxes(title="Days to close (log scale)", **TIME_TICKS)
    fig.update_yaxes(title="Share of requests closed", tickformat=".0%", range=[0, 1.02], showgrid=True, gridcolor="#EFEFEF")
    fig.update_layout(margin=dict(l=60, r=12, t=6, b=44), font=FONT, paper_bgcolor="white", plot_bgcolor="white", height=290,
                      legend=dict(orientation="v", x=0.99, y=0.03, xanchor="right", yanchor="bottom", bgcolor="rgba(255,255,255,0.9)",
                                  bordercolor="#D0D0D0", borderwidth=1, font=dict(size=11)))
    return fig


WHO_MARKERS = {0: "circle", 1: "diamond", 2: "square"}
WHO_OFFSET = {0: 0.24, 1: 0.0, 2: -0.24}


def who_figure(rows: list[dict], grouping: str, ctype: str, ctypes: dict) -> go.Figure:
    """Median tract in each third relative to the typical tract, for every problem; the chosen problem is highlighted.

    x is a ratio on a log axis (so 0.5x and 2x are equally far from 1x); bars are the 95% interval of the median.
    """
    g = GROUPINGS[grouping]
    order = list(ctypes)
    y_of = {c: len(order) - 1 - i for i, c in enumerate(order)}
    fig = go.Figure()
    fig.add_shape(type="rect", xref="paper", x0=0, x1=1, yref="y", y0=y_of[ctype] - 0.5, y1=y_of[ctype] + 0.5,
                  fillcolor="#EEF0F2", line_width=0, layer="below")
    fig.add_vline(x=1, line=dict(color=P.CITY_GREY, width=1.6, dash="dot"))
    for k in (0, 1, 2):
        rs = [r for r in rows if r["tier"] == k]
        spec = P.TIER[k]
        label = g["low"] if k == 0 else g["mid"] if k == 1 else g["high"]
        fig.add_trace(go.Scatter(
            x=[r["ratio"] for r in rs], y=[y_of[r["ctype"]] + WHO_OFFSET[k] for r in rs], mode="markers", name=label,
            marker=dict(symbol=WHO_MARKERS[k], size=9, color=spec["color"], line=dict(color="white", width=1)),
            error_x=dict(type="data", symmetric=False, array=[r["hi"] - r["ratio"] for r in rs], arrayminus=[r["ratio"] - r["lo"] for r in rs],
                         color=spec["color"], thickness=1.8, width=3),
            customdata=[[ctypes[r["ctype"]]["short"], r["tracts"], r["lo"], r["hi"], r["median"], r["typical"]] for r in rs],
            hovertemplate="%{customdata[0]}: %{x:.2f}× the typical tract (likely range %{customdata[2]:.2f}–%{customdata[3]:.2f}×)<br>"
                          "median tract %{customdata[4]:,.0f} vs typical %{customdata[5]:,.0f} requests per 100k a year; "
                          "%{customdata[1]} tracts<extra>" + label + "</extra>"))
    ticks = [0.25, 0.5, 1, 2, 4]
    lo = min(min(r["lo"] for r in rows), 0.5)
    hi = max(max(r["hi"] for r in rows), 2)
    fig.update_xaxes(type="log", range=[np.log10(lo / 1.15), np.log10(hi * 1.15)], tickvals=ticks, ticktext=[f"{t:g}×" for t in ticks],
                     title="Requests per resident, relative to the typical tract (log scale)", showgrid=True, gridcolor="#EFEFEF", zeroline=False)
    fig.update_yaxes(tickvals=[y_of[c] for c in order], ticktext=[("<b>" + ctypes[c]["short"] + "</b>") if c == ctype else ctypes[c]["short"] for c in order],
                     range=[-0.6, len(order) - 0.4], showgrid=False, zeroline=False)
    fig.add_annotation(x=0, xref="x", y=1.0, yref="paper", text="◀ fewer than typical", showarrow=False, xanchor="right", yanchor="bottom",
                       xshift=-2, font=dict(size=12, color=P.MUTED))
    fig.add_annotation(x=1, xref="paper", y=1.0, yref="paper", text="more than typical ▶", showarrow=False, xanchor="right", yanchor="bottom",
                       font=dict(size=12, color=P.MUTED))
    fig.update_layout(margin=dict(l=120, r=12, t=34, b=48), font=FONT, paper_bgcolor="white", plot_bgcolor="white", height=330,
                      legend=dict(orientation="h", x=0, y=1.13, yanchor="bottom", font=dict(size=12)))
    return fig
