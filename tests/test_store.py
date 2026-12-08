"""Integration tests on the processed data (skipped when data/processed has not been built)."""
import numpy as np
import pytest

from src.config import PROCESSED

pytestmark = pytest.mark.skipif(not (PROCESSED / "requests.parquet").exists(), reason="run python -m src.build_dataset first")


@pytest.fixture(scope="module")
def store():
    from src.data import get_store
    return get_store()


def test_every_request_has_a_valid_tract(store):
    assert store.tract.min() >= 0 and store.tract.max() < store.T


def test_population_totals_are_plausible(store):
    assert 8.0e6 < store.pop[store.mapped].sum() < 9.0e6        # NYC ~8.5M


@pytest.mark.parametrize("layer,enc", [("propensity", "count"), ("propensity", "rate"), ("propensity", "surprise"),
                                       ("burden", "rate"), ("burden", "surprise"), ("response", "rate"), ("gap", "surprise")])
def test_layer_values_respect_color_scale(store, layer, enc):
    res = store.layer("HEAT/HOT WATER", 2019, 2024, layer, enc, None)
    z = res.table.z.dropna()
    assert len(z) > 1000
    assert set(res.table.cert.unique()) <= {0, 1, 2}
    if res.diverging:                      # diverging scales are symmetric around "as expected" and values are clipped to them
        assert res.zmin == -res.zmax
        assert z.min() >= res.zmin - 1e-9 and z.max() <= res.zmax + 1e-9
    else:                                  # sequential scales start at 0; the top class is open ("718+") and Plotly saturates
        assert res.zmin == 0 and z.min() >= 0


def test_expected_counts_sum_to_observed_for_propensity(store):
    res = store.layer("HEAT/HOT WATER", 2019, 2024, "propensity", "surprise", None)
    t = res.table
    assert t.exp.sum() == pytest.approx(t.obs.sum(), rel=1e-9)


def test_burden_unavailable_outside_heat(store):
    res = store.layer("Illegal Parking", 2019, 2024, "burden", "rate", None)
    assert res.table.z.isna().all() and "no violation record" in res.note


def test_selection_mask_is_subset_of_scope(store):
    sel = store.selection_mask([0, 1, 2, 500, 900], "047")
    assert not (sel & ~store.scope_mask("047")).any()
    assert store.selection_mask(None, None).sum() == store.mapped.sum()


def test_daily_counts_match_tract_totals(store):
    sel = store.selection_mask(None, None)
    daily = store.daily_counts("HEAT/HOT WATER", 2019, 2024, sel)
    assert daily.sum() == store.tract_agg("HEAT/HOT WATER", 2019, 2024).n.to_numpy()[sel].sum()


def test_year_filter_narrows_counts(store):
    full = store.tract_agg("Illegal Parking", 2019, 2024).n.sum()
    one = store.tract_agg("Illegal Parking", 2022, 2022).n.sum()
    assert 0 < one < full


def test_selection_outside_the_view_falls_back_to_the_whole_view(store):
    manhattan = store.scope_mask("061")
    elsewhere = int(np.where(store.scope_mask("047"))[0][0])
    assert (store.selection_mask([elsewhere], "061") == manhattan).all()
    inside = int(np.where(manhattan)[0][0])
    assert store.selection_mask([inside, elsewhere], "061").sum() == 1


def test_neighbourhood_menu_selects_exactly_its_tracts(store):
    options = store.neighbourhoods(None)
    covered = [i for o in options for i in store.neighbourhood_tracts(o["value"])]
    assert sorted(covered) == sorted(store.mapped.nonzero()[0])          # every mapped tract, each exactly once
    boro, name = options[0]["value"].split("|", 1)
    tracts = store.tracts.iloc[store.neighbourhood_tracts(options[0]["value"])]
    assert set(tracts.boro) == {boro} and set(tracts.nta) == {name}
    assert all(o["value"].startswith("Queens|") for o in store.neighbourhoods("081"))


def test_brush_and_neighbourhood_menu_replace_each_other(store):
    from app import resolve_selection

    brush = {"points": [{"customdata": 3}, {"customdata": 1}, {"customdata": 3}, {}]}
    key = store.neighbourhoods(None)[0]["value"]
    assert resolve_selection("f-nta", brush, key) == (store.neighbourhood_tracts(key), key)       # the name wins over an old brush
    assert resolve_selection("map", brush, key) == ([1, 3], None)                                 # a new brush empties the box
    for trigger in ("clear", "f-boro"):
        assert resolve_selection(trigger, brush, key) == (None, None)
    assert resolve_selection("f-nta", brush, None) == (None, None)
