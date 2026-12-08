"""The numbers quoted in the documentation come from src/findings.py, so keep them in step with the data."""
import json

import numpy as np
import pytest

from src.data import get_store
from src.fetch_streets import length_and_midpoint
from src.findings import OUT, compute
from src.insights import denominator_check


def test_committed_findings_match_a_recompute():
    assert json.loads(OUT.read_text()) == json.loads(json.dumps(compute(get_store())))


def test_street_length_and_midpoint_ignore_the_gap_between_parts():
    # two 0.01-degree north-south pieces with a large gap between them
    geometry = {"type": "MultiLineString", "coordinates": [[[-74.0, 40.00], [-74.0, 40.01]],
                                                          [[-74.0, 40.50], [-74.0, 40.51]]]}
    km, lon, lat = length_and_midpoint(geometry)
    assert km == pytest.approx(2.224, abs=0.001)
    assert lon == pytest.approx(-74.0)
    assert lat == pytest.approx(40.01, abs=1e-6) or lat == pytest.approx(40.50, abs=1e-6)


def test_denominator_check_reports_both_rates():
    class Fake:
        tier = np.array([0, 2])
        pop = np.array([1000.0, 1000.0])
        street_km = np.array([1.0, 2.0])

    line = denominator_check(Fake(), np.array([10, 30]), np.array([True, True]), "Testville")
    assert "3.00× as many requests per resident" in line
    assert "1.50× per km of street" in line
    assert "2.00× as much street per resident" in line
