"""311 Equity Lens: linked-view dashboard (Plotly Dash).

Run:  python app.py          then open http://127.0.0.1:8050
Needs data/processed/ (python -m src.fetch_311 ... python -m src.build_dataset; see README).

One screen, one view per question (Shneiderman: overview -> zoom/filter -> details-on-demand):
  map      where are requests unusual?  (choropleth of census tracts)   <- brush / lasso / click to select tracts
  summary  the same answer in words, with observed and expected counts
  tabs     how long do they take? (response gap or ECDF by income third)  |  when do they come in? (calendar heatmap)
           |  what else is reported here? (six small multiples)  |  who files more? (income or language thirds vs the typical tract)
The summary and tabs follow the filter bar and the tract selection made on the map.
"""
from __future__ import annotations

import os

import numpy as np
import pandas as pd
from dash import Dash, Input, Output, State, ctx, dash_table, dcc, html, no_update

from functools import lru_cache

from src import figures, groups, insights
from src.config import BOROUGHS, COMPLAINT_TYPES, YEARS
from src.data import get_store

store = get_store()
app = Dash(__name__, title="311 Equity Lens")
server = app.server

LAYERS = [("propensity", "Complaints filed"), ("response", "Time to close"), ("burden", "Violations (heat)"),
          ("gap", "Complaints vs violations (heat)")]
ENCODINGS = [("surprise", "Compared with expected"), ("rate", "Per 100k residents"), ("count", "Raw count")]
ONE_COLOURING = ("response", "gap")          # layers on which the colouring cannot be changed
QUESTIONS = [("wait", "How long?"), ("when", "When?"), ("other", "What else?"), ("who", "Who files more?")]
GROUP_VIEWS = [(k, v["name"]) for k, v in groups.GROUPINGS.items()]
RESPONSE_VIEWS = [("gap", "Gap between income groups"), ("curves", "Full curves")]
RESPONSE_HELP = {"gap": "Of every 100 requests, how many more (above 0) or fewer (below 0) are closed by each time than in the "
                        "highest-income third.",
                 "curves": "Share of requests closed by a given time. Curves further left are faster."}
PLOT = {"displaylogo": False, "displayModeBar": False}


@lru_cache(maxsize=None)
def grouping_trust(grouping: str) -> dict:
    """How far the thirds move within the ACS margins of error (whole city, 2019-2024; independent of the filters)."""
    return groups.grouping_uncertainty(store, grouping)


def radios(rid, options, value, className="radio"):
    return dcc.RadioItems(id=rid, className=className, value=value, inline=True,
                          options=[{"label": label, "value": v} for v, label in options])


app.layout = html.Div(className="app", children=[
    html.Header([
        html.H1("311 Equity Lens: who reports, who needs, who waits"),
        html.P("What New Yorkers ask the city to fix (NYC 311, 2019–2024), compared fairly across neighbourhoods."),
        html.Ol(className="steps", children=[
            html.Li(html.B("Pick a problem.")),
            html.Li([html.B("Read the map. "), html.Span("Orange", className="key or"), " areas ask more often than their population predicts, ",
                     html.Span("purple", className="key pu"), " areas less often."]),
            html.Li([html.B("Click a tract or find your neighbourhood"), " for its numbers."]),
        ]),
    ]),
    html.Section(className="filters", **{"aria-label": "Filters"}, children=[
        html.Div([html.Label("Problem", htmlFor="f-type"),
                  dcc.Dropdown(id="f-type", clearable=False, value="Street Condition",
                               options=[{"label": f"{v['short']} ({v['agency']})", "value": k} for k, v in COMPLAINT_TYPES.items()])]),
        html.Div([html.Label("Years"), dcc.RangeSlider(id="f-years", min=YEARS[0], max=YEARS[-1], step=1, value=[YEARS[0], YEARS[-1]],
                                                       marks={y: str(y) for y in YEARS}, allowCross=False)]),
        html.Div([html.Label("Borough", htmlFor="f-boro"),
                  dcc.Dropdown(id="f-boro", clearable=False, value="all",
                               options=[{"label": "All boroughs", "value": "all"}] + [{"label": n, "value": c} for c, n in BOROUGHS.items()])]),
        html.Div(className="finder", children=[html.Label("Find a neighbourhood", htmlFor="f-nta"),
                  dcc.Dropdown(id="f-nta", options=store.neighbourhoods(None), placeholder="Type a name")]),
    ]),
    dcc.Store(id="sel"),
    dcc.Store(id="pin", data="count"),
    html.Main(className="grid", children=[
        html.Section(className="panel map-panel", children=[
            html.H2(id="map-title"),
            html.Div(className="map-tools", children=[
                html.Div([html.Span("Show", className="ctl-label"), radios("f-layer", LAYERS, "propensity")]),
                html.Div([html.Span("Colour by", className="ctl-label"), radios("f-enc", ENCODINGS, "surprise"),
                          html.Button("Pin this", id="pin-btn", className="btn", n_clicks=0, title="Remember this colouring to compare with"),
                          html.Button(id="flick", className="btn flick", n_clicks=0, title="Swap with the pinned colouring (keyboard: F)")]),
            ]),
            dcc.Graph(id="map", # no base map is drawn: an empty local file replaces the one Plotly would fetch from its CDN
                      config={"displaylogo": False, "modeBarButtonsToRemove": ["pan2d", "toImage"], "scrollZoom": True,
                              "topojsonURL": "/assets/topojson/"},
                      style={"height": "560px"}),
            html.Div(className="map-foot", children=[
                html.Span([html.Span("×", className="swatch"), " too little data to judge"]),
                html.Span([html.Span(id="chips"), html.Button("Clear selection", id="clear", className="btn", n_clicks=0)]),
                html.Span("Click a tract, or drag a box or lasso (plot toolbar).", className="hint"),
            ]),
        ]),
        html.Div(className="side", children=[
            html.Section(className="panel insight", children=[
                html.H2("In plain words"), html.Ul(id="insight"),
                html.Details([html.Summary("Notes and caveats"), html.Ul(id="notes")]),
                html.P("Descriptive, not causal: income is correlated with building age, tenure, language and policing patterns.", className="foot")]),
            html.Section(className="panel questions", children=[
                radios("f-q", QUESTIONS, "wait", className="tabs"),
                html.Div(id="q-wait", className="pane", children=[
                    html.H2(id="ecdf-title"),
                    html.Ul(id="waits", className="answer"),
                    radios("f-resp", RESPONSE_VIEWS, "gap"),
                    html.P(id="resp-help", className="sub"),
                    dcc.Graph(id="ecdf", config=PLOT),
                ]),
                html.Div(id="q-when", className="pane off", children=[
                    html.H2(id="cal-title"),
                    html.P("Each cell is one day; darker green means more requests. Weeks run left to right.", className="sub"),
                    dcc.Graph(id="cal", config=PLOT),
                ]),
                html.Div(id="q-other", className="pane off", children=[
                    html.H2("The same area, all six complaint types"),
                    html.P("Requests per 100k residents per month, identical axes in every panel.", className="sub"),
                    dcc.Graph(id="sm", config=PLOT),
                ]),
                html.Div(id="q-who", className="pane off", children=[
                    html.H2(id="who-title"),
                    html.P("Each mark is the median tract in one third of tracts, divided by the median tract in view (the typical tract). "
                           "Bars are the likely range. Uses the problem, years and borough above.", className="sub"),
                    radios("f-group", GROUP_VIEWS, "income"),
                    html.Ul(id="who-lines", className="answer"),
                    dcc.Graph(id="who", config=PLOT),
                    html.P(id="who-trust", className="trust"),
                ]),
            ]),
        ]),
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
            html.Li("Pin one colouring, choose another and press Flick (or the F key) to swap between them; zoom and selection stay put. "
                    "Raw count and per-resident maps use green because they have no “expected” midpoint."),
            html.Li("Purple = fewer than expected (or faster), light grey = as expected, orange = more than expected (or slower). "
                    "Expected means in proportion to residents, so a colour alone cannot say whether a tract has more problems or reports more of them."),
            html.Li("The “Who files more?” tab splits tracts into thirds by income or by the share of households with limited English, and "
                    "compares the median tract in each third with the typical tract. Bars are the likely range of that median. Both groupings come from survey "
                    "estimates with margins of error, so the tab also says how many tracts could change third. The two groupings overlap (rank correlation "
                    "−0.54), so neither explains a difference on its own."),
            html.Li("Burden uses HPD heat / hot-water violations, which an inspector has confirmed. Inspections usually start with a complaint, though: about 9 in 10 of these "
                    "violations follow a 311 heat request at the same lot within 14 days. Violations are therefore not an independent measure of need, and the "
                    "complaints-vs-violations layer shows where complaints lead to a violation more or less often than average."),
            html.Li("Response time is closed minus created date, closures within one year only. Income thirds are computed over the mapped tracts in the borough filter. Agencies close requests differently "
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


def swap(trigger, shown, pinned):
    """(colouring on the map, pinned colouring) after "Pin this" or "Flick" was pressed."""
    if trigger == "flick":
        return pinned, shown
    return no_update, shown


@app.callback(Output("f-enc", "value"), Output("pin", "data"), Input("flick", "n_clicks"), Input("pin-btn", "n_clicks"),
              State("f-enc", "value"), State("pin", "data"), prevent_initial_call=True)
def compare_colourings(_flick, _pin, shown, pinned):
    return swap(ctx.triggered_id, shown, pinned)


@app.callback(Output("flick", "children"), Output("flick", "disabled"), Output("pin-btn", "disabled"), Output("f-enc", "options"),
              Input("pin", "data"), Input("f-enc", "value"), Input("f-layer", "value"))
def compare_buttons(pinned, shown, layer):
    fixed = layer in ONE_COLOURING
    names = dict(ENCODINGS)
    label = f"⇄ Flick to {names[pinned].lower()}" if pinned != shown else "Pinned: now pick another"
    options = [{"label": text, "value": v, "disabled": fixed} for v, text in ENCODINGS]
    return label, fixed or pinned == shown, fixed or pinned == shown, options


@app.callback(Output("q-wait", "className"), Output("q-when", "className"), Output("q-other", "className"), Output("q-who", "className"),
              Input("f-q", "value"))
def show_question(question):
    return tuple("pane" if key == question else "pane off" for key, _ in QUESTIONS)


@app.callback(Output("f-nta", "options"), Input("f-boro", "value"))
def neighbourhood_options(boro):
    return store.neighbourhoods(None if boro == "all" else boro)


@app.callback(Output("who", "figure"), Output("who-title", "children"), Output("who-lines", "children"), Output("who-trust", "children"),
              Input("f-type", "value"), Input("f-years", "value"), Input("f-boro", "value"), Input("f-group", "value"))
def who_files(ctype, years, boro, grouping):
    y0, y1 = years
    borough = None if boro == "all" else boro
    rows = groups.group_table(store, grouping, y0, y1, borough)
    short = COMPLAINT_TYPES[ctype]["short"]
    lines = insights.who_lines(rows, grouping, ctype, grouping_trust(grouping), COMPLAINT_TYPES)
    return (figures.who_figure(rows, grouping, ctype, COMPLAINT_TYPES), f"{short}: who files more than the typical tract?",
            [html.Li(t) for t in lines[:-1]], [html.B("How far to trust the thirds. "), lines[-1]])


@app.callback(
    Output("map", "figure"), Output("cal", "figure"), Output("sm", "figure"), Output("ecdf", "figure"),
    Output("map-title", "children"), Output("cal-title", "children"), Output("ecdf-title", "children"),
    Output("insight", "children"), Output("notes", "children"), Output("chips", "children"), Output("table", "data"), Output("waits", "children"), Output("resp-help", "children"),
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
    ecdf_title = f"{short}: time to close, by tract income"
    lines, notes = insights.build(store, ctype, y0, y1, borough, sel_mask, has_sel, res)
    bullets, notes = [html.Li(t) for t in lines], [html.Li(t) for t in notes]
    waits = [html.Li(t) for t in insights.response_lines(curves, has_sel)]
    chips = [html.Span(f"{int(sel_mask.sum())} tracts selected", className="chip")] if has_sel else [html.Span("Nothing selected", className="chip")]

    t = res.table
    t = t[t.idx.isin(np.where(sel_mask)[0])].copy()
    t["certainty"] = t.cert.map({0: "low", 1: "medium", 2: "high"})
    t["income"] = t.income.round(0)
    t["pop"] = t["pop"].round(0)
    t["obs"] = t.obs.round(0) if res.what else None         # no observed / expected counts on the response layer
    t["exp"] = t.exp.round(1) if res.what else None
    t = t.reindex(t.z.abs().sort_values(ascending=False, na_position="last").index)
    return fig_map, fig_cal, fig_sm, fig_ecdf, res.headline, cal_title, ecdf_title, bullets, notes, chips, t[["nta", "boro", "geoid", "pop", "income", "obs", "exp", "detail", "certainty"]].to_dict("records"), waits, RESPONSE_HELP[resp_view]


if __name__ == "__main__":
    app.run(debug=False, host="127.0.0.1", port=int(os.environ.get("PORT", 8050)))
