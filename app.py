"""311 Equity Lens: linked-view dashboard (Plotly Dash).

Run:  python app.py          then open http://127.0.0.1:8050
Needs data/processed/ (python -m src.fetch_311 ... python -m src.build_dataset; see README).

Views (Shneiderman: overview -> zoom/filter -> details-on-demand):
  A  choropleth map of census tracts (layer x encoding; opacity = certainty)   <- brush / lasso / click to select tracts
  B  calendar heatmap of daily requests in the selected tracts
  C  small multiples: monthly requests per 100k, one panel per complaint type (identical axes)
  D  ECDF of response time stratified by tract income tercile (+ the selection)
Everything except the map is driven by the filter bar and the tract selection made on the map.
"""
from __future__ import annotations

import os

import numpy as np
import pandas as pd
from dash import Dash, Input, Output, State, ctx, dash_table, dcc, html

from src import figures, insights
from src.config import BOROUGHS, COMPLAINT_TYPES, YEARS
from src.data import get_store

store = get_store()
app = Dash(__name__, title="311 Equity Lens")
server = app.server

LAYERS = [("propensity", "Propensity (what residents report)"), ("burden", "Burden (HPD violations, heat only)"),
          ("response", "Response (time to close)"), ("gap", "Complaints vs violations (heat only)")]
ENCODINGS = [("surprise", "Bayesian surprise"), ("rate", "Rate per 100k"), ("count", "Raw count")]
RESPONSE_VIEWS = [("gap", "Gap between income groups"), ("curves", "Full curves")]
RESPONSE_HELP = {"gap": "How many more (above 0) or fewer (below 0) of every 100 requests are closed by a given time than in the "
                        "highest-income third. A line on 0 means no gap.",
                 "curves": "Share of requests closed by a given time. Curves further left are faster."}

app.layout = html.Div(className="app", children=[
    html.Header([
        html.H1("311 Equity Lens: who reports, who needs, who waits"),
        html.P("NYC 311 requests 2019–2024 joined to census-tract demographics. Choose a complaint type and a layer, then drag a box "
               "or lasso on the map, click tracts or find a neighbourhood by name to see the same neighbourhoods in the calendar, the six complaint types and the "
               "response-time curves. Colour is never the only cue: every claim is also stated in words and in the data table."),
    ]),
    html.Section(className="filters", **{"aria-label": "Filters"}, children=[
        html.Div([html.Label("Complaint type", htmlFor="f-type"),
                  dcc.Dropdown(id="f-type", clearable=False, value="Street Condition",
                               options=[{"label": f"{v['short']} ({v['agency']})", "value": k} for k, v in COMPLAINT_TYPES.items()])]),
        html.Div([html.Label("Years"), dcc.RangeSlider(id="f-years", min=YEARS[0], max=YEARS[-1], step=1, value=[YEARS[0], YEARS[-1]],
                                                       marks={y: str(y) for y in YEARS}, allowCross=False)]),
        html.Div([html.Label("Borough", htmlFor="f-boro"),
                  dcc.Dropdown(id="f-boro", clearable=False, value="all",
                               options=[{"label": "All boroughs", "value": "all"}] + [{"label": n, "value": c} for c, n in BOROUGHS.items()])]),
        html.Div(className="row2", children=[
            html.Div([html.Span("Layer", className="ctl-label"),
                      dcc.RadioItems(id="f-layer", className="radio", value="propensity",
                                     options=[{"label": label, "value": v} for v, label in LAYERS], inline=True)]),
            html.Div([html.Span("Map encoding (propensity and burden)", className="ctl-label"),
                      dcc.RadioItems(id="f-enc", className="radio", value="surprise",
                                     options=[{"label": label, "value": v} for v, label in ENCODINGS], inline=True)]),
            html.Div([html.Span("Selection", className="ctl-label"), html.Span(id="chips"), html.Button("Clear selection", id="clear", className="btn", n_clicks=0)]),
            html.Div(className="finder", children=[html.Label("Find a neighbourhood", htmlFor="f-nta"),
                      dcc.Dropdown(id="f-nta", options=store.neighbourhoods(None), placeholder="Type a name to select it")]),
        ]),
    ]),
    dcc.Store(id="sel"),
    html.Main(className="grid", children=[
        html.Section(className="panel map-panel", children=[
            html.H2([html.Span("A", className="tag"), html.Span(id="map-title")]),
            html.P("Grey with × = too little data to judge. Use the box / lasso tool in the plot toolbar, or click.", className="sub"),
            dcc.Graph(id="map", # no base map is drawn: an empty local file replaces the one Plotly would fetch from its CDN
                      config={"displaylogo": False, "modeBarButtonsToRemove": ["pan2d", "toImage"], "scrollZoom": True,
                              "topojsonURL": "/assets/topojson/"},
                      style={"height": "640px"}),
        ]),
        html.Section(className="panel", children=[
            html.H2([html.Span("B", className="tag"), html.Span(id="cal-title")]),
            html.P("Each cell is one day; darker = more requests. Weeks run left to right, weekdays top to bottom.", className="sub"),
            dcc.Graph(id="cal", config={"displaylogo": False, "displayModeBar": False}),
        ]),
        html.Section(className="panel", children=[
            html.H2([html.Span("C", className="tag"), "Same selection, all six complaint types"]),
            html.P("Requests per 100k residents per month, identical axes in every panel.", className="sub"),
            dcc.Graph(id="sm", config={"displaylogo": False, "displayModeBar": False}),
        ]),
    ]),
    html.Div(className="bottom", children=[
        html.Section(className="panel", children=[
            html.H2([html.Span("D", className="tag"), html.Span(id="ecdf-title")]),
            html.Ul(id="waits", className="answer"),
            dcc.RadioItems(id="f-resp", className="radio", value="gap", inline=True,
                           options=[{"label": label, "value": v} for v, label in RESPONSE_VIEWS]),
            html.P(id="resp-help", className="sub"),
            dcc.Graph(id="ecdf", config={"displaylogo": False, "displayModeBar": False}),
        ]),
        html.Section(className="panel insight", children=[html.H2("In plain words"), html.Ul(id="insight"),
            html.P("Descriptive, not causal: income is correlated with building age, tenure, language and policing patterns.", className="foot")]),
    ]),
    html.Details(className="tbl", children=[
        html.Summary("Data table (same numbers as the map; export as CSV)"),
        dash_table.DataTable(id="table", page_size=12, sort_action="native", export_format="csv", style_table={"overflowX": "auto"},
                             style_header={"fontWeight": "600", "backgroundColor": "#EEF0F2"}, style_cell={"fontSize": 12, "padding": "4px 8px", "textAlign": "left"},
                             columns=[{"name": n, "id": i} for i, n in [("nta", "Neighbourhood"), ("boro", "Borough"), ("geoid", "Tract"), ("pop", "Population"),
                                                                        ("income", "Median income ($)"), ("obs", "Observed"), ("exp", "Expected"),
                                                                        ("detail", "Value"), ("certainty", "Certainty")]]),
    ]),
    html.Details(className="how", children=[
        html.Summary("How to read this dashboard"),
        html.Ul([
            html.Li("Raw counts ignore how many people live in each tract (the choropleth trap). Census tracts are drawn to similar sizes, so the "
                    "distortion is milder than on county maps, but counts and rates still pick different hot spots. Rate per 100k divides by population; "
                    "Bayesian surprise also shrinks small-tract noise and shows how far each tract departs from what its population predicts."),
            html.Li("The surprise map is a Bayesian surprise map: how far the data move our belief away from “this tract is like the city”, "
                    "measured in bits and given a sign. It grows with both the size of a difference and the amount of data behind it, "
                    "so a deep colour is not simply a high rate. Colours stop deepening at the most extreme 5% of tracts."),
            html.Li("Purple = fewer than expected (or faster), light grey = as expected, orange = more than expected (or slower). "
                    "Expected means in proportion to residents, so a colour alone cannot say whether a tract has more problems or reports more of them."),
            html.Li("Burden uses HPD heat / hot-water violations, which an inspector has confirmed. Inspections usually start with a complaint, though: about 9 in 10 of these "
                    "violations follow a 311 heat request at the same lot within 14 days. Violations are therefore not an independent measure of need, and the "
                    "complaints-vs-violations layer shows where complaints lead to a violation more or less often than average."),
            html.Li("Response time is closed minus created date, closures within one year only. Agencies close requests differently "
                    "(police arrival, work order, auto-close), so compare tracts within one complaint type."),
        ]),
    ]),
    html.Footer("Data: NYC Open Data 311 Service Requests and HPD Housing Maintenance Code Violations; ACS 5-year estimates (Census Bureau). "
                "Method: empirical-Bayes Poisson-Gamma surprise after Correll & Heer (2017)."),
])


def resolve_selection(trigger, selected, neighbourhood):
    """The selected tracts and the neighbourhood box, after the control named `trigger` changed."""
    if trigger == "f-nta":
        return (store.neighbourhood_tracts(neighbourhood) or None, neighbourhood) if neighbourhood else (None, None)
    if trigger in ("clear", "f-boro") or not selected:
        return None, None
    idx = [int(p["customdata"]) for p in selected.get("points", []) if p.get("customdata") is not None]
    return sorted(set(idx)) or None, None


@app.callback(Output("sel", "data"), Output("f-nta", "value"), Input("map", "selectedData"), Input("clear", "n_clicks"),
              Input("f-boro", "value"), Input("f-nta", "value"), prevent_initial_call=True)
def store_selection(selected, _clicks, _boro, neighbourhood):
    return resolve_selection(ctx.triggered_id, selected, neighbourhood)


@app.callback(Output("f-nta", "options"), Input("f-boro", "value"))
def neighbourhood_options(boro):
    return store.neighbourhoods(None if boro == "all" else boro)


@app.callback(
    Output("map", "figure"), Output("cal", "figure"), Output("sm", "figure"), Output("ecdf", "figure"),
    Output("map-title", "children"), Output("cal-title", "children"), Output("ecdf-title", "children"),
    Output("insight", "children"), Output("chips", "children"), Output("table", "data"), Output("waits", "children"), Output("resp-help", "children"),
    Input("f-type", "value"), Input("f-years", "value"), Input("f-boro", "value"), Input("f-layer", "value"), Input("f-enc", "value"),
    Input("sel", "data"), Input("f-resp", "value"), State("clear", "n_clicks"), State("f-nta", "value"),
)
def update(ctype, years, boro, layer, enc, selected, resp_view, clears, neighbourhood=None):
    y0, y1 = years
    borough = None if boro == "all" else boro
    short = COMPLAINT_TYPES[ctype]["short"]
    res = store.layer(ctype, y0, y1, layer, enc, borough)
    scope = store.scope_mask(borough)
    sel_mask = store.selection_mask(selected, borough)
    has_sel = bool(selected) and bool(scope[selected].any())
    fig_map = figures.map_figure(res, list(np.where(sel_mask)[0]) if has_sel else None, store.tracts, uirev=f"{boro}-{clears}-{neighbourhood}")

    daily = store.daily_counts(ctype, y0, y1, sel_mask)
    fig_cal = figures.calendar_figure(daily, y0, y1, short)
    sel_rates = store.monthly_rates(sel_mask, y0, y1)
    city_rates = store.monthly_rates(store.mapped, y0, y1)
    fig_sm = figures.small_multiples(sel_rates, city_rates, y0, y1, ctype, differs=has_sel or borough is not None)
    curves = store.ecdf_inputs(ctype, y0, y1, sel_mask, scope)
    fig_ecdf = figures.gap_figure(curves, has_sel) if resp_view == "gap" else figures.ecdf_figure(curves, has_sel)

    peak = int(daily.argmax()) if daily.any() else 0
    cal_title = f"{short}: daily requests" + (f", busiest day {(pd.Timestamp('2019-01-01') + pd.Timedelta(days=peak)):%d %b %Y} ({int(daily.max()):,})" if daily.any() else "")
    ecdf_title = f"{short}: how fast requests close, by tract income"
    bullets = [html.Li(t) for t in insights.build(store, ctype, y0, y1, borough, sel_mask, has_sel, res)]
    waits = [html.Li(t) for t in insights.response_lines(curves, has_sel)]
    chips = [html.Span(f"{int(sel_mask.sum())} tracts selected", className="chip")] if has_sel else [html.Span("none (whole view)", className="chip")]

    t = res.table
    t = t[t.idx.isin(np.where(sel_mask)[0])].copy()
    t["certainty"] = t.cert.map({0: "low", 1: "medium", 2: "high"})
    t["income"] = t.income.round(0)
    t["pop"] = t["pop"].round(0)
    t["obs"] = t.obs.round(0) if res.what else None         # no observed / expected counts on the response layer
    t["exp"] = t.exp.round(1) if res.what else None
    t = t.reindex(t.z.abs().sort_values(ascending=False, na_position="last").index)
    return fig_map, fig_cal, fig_sm, fig_ecdf, res.headline, cal_title, ecdf_title, bullets, chips, t[["nta", "boro", "geoid", "pop", "income", "obs", "exp", "detail", "certainty"]].to_dict("records"), waits, RESPONSE_HELP[resp_view] + " Income thirds are computed over the mapped tracts in the borough filter."


if __name__ == "__main__":
    app.run(debug=False, host="127.0.0.1", port=int(os.environ.get("PORT", 8050)))
