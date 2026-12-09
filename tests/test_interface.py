"""Behaviour of the dashboard controls and wording (skipped when data/processed has not been built)."""
import numpy as np
import pytest

from src import figures, insights
from src import palette as P
from src.config import PROCESSED

pytestmark = pytest.mark.skipif(not (PROCESSED / "requests.parquet").exists(), reason="run python -m src.build_dataset first")


@pytest.fixture(scope="module")
def store():
    from src.data import get_store
    return get_store()


def test_flick_swaps_the_shown_and_pinned_colourings():
    from app import swap

    assert swap("flick", "surprise", "count") == ("count", "surprise")
    assert swap("flick", *swap("flick", "surprise", "count")) == ("surprise", "count")
    assert swap("pin-btn", "rate", "count")[1] == "rate"


def test_comparisons_and_durations_read_as_words():
    assert insights.compare_words(150, 100) == "50% more than expected"
    assert insights.compare_words(60, 100) == "40% fewer than expected"
    assert insights.compare_words(230, 100) == "2.3 times as many as expected"
    assert insights.compare_words(102, 100) == "about as expected"
    assert [insights.duration(d) for d in (0.001, 1 / 24, 0.5, 1.5)] == ["an hour", "1 hour", "12 hours", "1.5 days"]


def test_summary_gives_observed_and_expected_for_a_selection(store):
    res = store.layer("HEAT/HOT WATER", 2019, 2024, "propensity", "surprise", None)
    sel = np.zeros(store.T, dtype=bool)
    sel[res.table.idx.to_numpy()[:20]] = True
    lines, notes = insights.build(store, "HEAT/HOT WATER", 2019, 2024, None, sel, True, res)
    rows = res.table[res.table.idx.isin(np.flatnonzero(sel))]
    assert f"{rows.obs.sum():,.0f} heat / hot water requests" in lines[0]
    assert f"predicts {rows.exp.sum():,.0f}" in lines[0]
    assert not any("bits" in text for text in lines + notes)


def test_tracts_with_too_little_data_are_grey_and_crossed(store):
    res = store.layer("Rodent", 2024, 2024, "propensity", "surprise", None)
    thin = int((res.table.cert == 0).sum())
    assert thin > 100
    traces = {t.name: t for t in figures.map_figure(res, None, store.tracts, "x").data}
    assert len(traces["crosses"].lon) == len(traces["too few"].locations) == thin
    assert traces["too few"].colorscale[0][1] == P.NO_DATA
    assert len(traces["values"].locations) == len(res.table) - thin


def test_raw_counts_are_never_withheld(store):
    res = store.layer("Rodent", 2024, 2024, "propensity", "count", None)
    names = {t.name for t in figures.map_figure(res, None, store.tracts, "x").data}
    assert "crosses" not in names and "too few" not in names


def test_gap_chart_keeps_small_gaps_small():
    rng = np.random.default_rng(0)
    base = np.sort(rng.lognormal(0, 1, 4000))
    curves = {0: base * 1.02, 1: base, 2: base, "sel": base}
    fig = figures.gap_figure(curves, False)
    assert tuple(fig.layout.yaxis.range) == (-figures.GAP_FLOOR, figures.GAP_FLOOR)
    assert [t.name for t in fig.data] == [P.TIER[0]["label"], P.TIER[1]["label"]]


def test_who_files_tab_names_the_typical_tract_and_the_limits_of_the_groups(store):
    from src import groups
    from src.config import COMPLAINT_TYPES
    for grouping in groups.GROUPINGS:
        rows = groups.group_table(store, grouping, 2019, 2024, None)
        fig = figures.who_figure(rows, grouping, "Street Condition", COMPLAINT_TYPES)
        assert [t.name for t in fig.data] == [groups.GROUPINGS[grouping][k] for k in ("low", "mid", "high")]
        assert all(len(t.x) == len(COMPLAINT_TYPES) for t in fig.data)
        lines = insights.who_lines(rows, grouping, "Street Condition", groups.grouping_uncertainty(store, grouping, draws=20), COMPLAINT_TYPES)
        assert "typical tract" in lines[0] and "×" in lines[0]
        assert "survey estimate" in lines[2] and "margin of error is typically" in lines[2]


def test_every_problem_says_what_stands_in_for_need(store):
    heat = insights.stand_in_note("HEAT/HOT WATER", store.need_check)
    assert "HPD violations" in heat and "not an independent measure" in heat
    assert "90.5%" in heat and "25.5%" in heat
    for ctype in ("Noise - Residential", "Illegal Parking", "Rodent", "Water System"):
        assert "No independent measure of need" in insights.stand_in_note(ctype, store.need_check)
    assert "Street length stands in" in insights.stand_in_note("Street Condition", store.need_check)
