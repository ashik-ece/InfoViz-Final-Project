"""Group-versus-median numbers behind the "Who files?" tab."""
import numpy as np
import pytest

from src.data import TYPES, get_store
from src.groups import GROUPINGS, group_table, grouping_uncertainty, median_ci, thirds


def test_median_interval_uses_order_statistics():
    x = np.arange(1, 101, dtype=float)             # 1..100
    m, lo, hi = median_ci(x[::-1])                 # order must not matter
    assert m == 50.5
    assert (lo, hi) == (40.0, 61.0)                # ranks floor(50 - 9.8) and ceil(51 + 9.8)
    assert median_ci(np.array([4.0])) == (4.0, 4.0, 4.0)
    assert np.isnan(median_ci(np.array([]))[0])


def test_thirds_are_balanced_and_skip_unusable_tracts():
    v = np.arange(30, dtype=float)
    ok = np.ones(30, bool)
    ok[:3] = False
    t = thirds(v, ok)
    assert (t[:3] == -1).all()
    assert [int((t == k).sum()) for k in range(3)] == [9, 9, 9]


@pytest.mark.parametrize("grouping", list(GROUPINGS))
def test_every_problem_and_third_has_a_ratio_inside_its_interval(grouping):
    rows = group_table(get_store(), grouping, 2019, 2024, None)
    assert len(rows) == len(TYPES) * 3
    for r in rows:
        assert r["tracts"] > 600
        assert r["lo"] <= r["ratio"] <= r["hi"]


def test_borough_filter_changes_the_reference_tract():
    store = get_store()
    city = group_table(store, "income", 2019, 2024, None)[0]
    bronx = group_table(store, "income", 2019, 2024, "2")[0]
    assert bronx["typical"] != city["typical"]
    assert bronx["tracts"] < city["tracts"]


def test_grouping_uncertainty_is_repeatable_and_moves_some_tracts():
    store = get_store()
    a = grouping_uncertainty(store, "income", draws=40)
    b = grouping_uncertainty(store, "income", draws=40)
    assert a == b
    assert 0.05 < a["share_changing_third_mean"] < 0.5
    for t in a["types"].values():
        assert t["range_low"] <= t["range_high"]
