import numpy as np
import pandas as pd
import pytest
import shapely

from src.build_dataset import assign_tracts, drop_default_location_hotspots
from src.check_need_proxy import share_preceded


def _squares():
    return [shapely.box(0, 0, 1, 1), shapely.box(1, 0, 2, 1)]


def test_assign_tracts_point_in_polygon_and_nearest_fallback():
    geoms = _squares()
    tree = shapely.STRtree(geoms)
    lon = np.array([0.5, 1.5, 1.00001, 5.0])
    lat = np.array([0.5, 0.5, 0.5, 5.0])
    idx, share = assign_tracts(lon, lat, tree, geoms)
    assert list(idx[:2]) == [0, 1]
    assert idx[2] in (0, 1)           # boundary point still gets a tract
    assert idx[3] == -1               # far away -> unassigned
    assert 0 < share < 1


def test_hotspot_filter_drops_default_location_cluster_only():
    n = 6000
    hot = pd.DataFrame({"latitude": 40.89238, "longitude": -73.85922, "created": pd.Timestamp("2022-05-01")}, index=range(n))
    rng = np.random.default_rng(0)
    normal = pd.DataFrame({"latitude": rng.uniform(40.6, 40.8, 500), "longitude": rng.uniform(-74.0, -73.8, 500),
                           "created": pd.Timestamp("2022-05-01")})
    report = {}
    out = drop_default_location_hotspots(pd.concat([hot, normal], ignore_index=True), "Noise - Residential", report)
    assert len(out) == len(normal)
    assert report["default_location_hotspots"]["Noise - Residential"]["requests_dropped"] == n


def test_hotspot_filter_keeps_data_without_hotspots():
    rng = np.random.default_rng(2)
    df = pd.DataFrame({"latitude": rng.uniform(40.6, 40.8, 800), "longitude": rng.uniform(-74.0, -73.8, 800),
                       "created": pd.Timestamp("2021-01-01")})
    assert len(drop_default_location_hotspots(df, "Rodent", {})) == 800


def test_need_proxy_match_counts_only_earlier_requests_at_the_same_lot():
    violations = pd.DataFrame({"bbl": ["1", "1", "2"],
                               "inspectiondate": ["2020-01-10", "2020-06-01", "2020-01-10"]})
    requests_ = pd.DataFrame({"bbl": ["1", "2", "3"],
                              "created_date": ["2020-01-08T23:00:00", "2020-01-11T08:00:00", "2020-01-09T00:00:00"]})
    # only the first violation has a request at its own lot in the 3 days up to the inspection
    assert share_preceded(violations, requests_, window=3) == pytest.approx(1 / 3)
