"""Static (GitHub Pages) site: exported aggregates are consistent with the processed data, and the JavaScript statistics
in site/js/stats.js agree with src/stats.py. The JS checks are skipped when Node.js is not installed."""
import gzip
import json
import shutil
import subprocess

import numpy as np
import pandas as pd
import pytest

from src.config import PROCESSED, ROOT, YEARS
from src.stats import poisson_gamma

DATA = ROOT / "site" / "data"
pytestmark = pytest.mark.skipif(not (DATA / "meta.json").exists(), reason="run python -m src.export_static first")


def _load(name, dtype):
    return np.frombuffer(gzip.decompress((DATA / name).read_bytes()), dtype=dtype)


@pytest.fixture(scope="module")
def meta():
    return json.loads((DATA / "meta.json").read_text())


@pytest.fixture(scope="module")
def req():
    return pd.read_parquet(PROCESSED / "requests.parquet")


def test_monthly_counts_match_requests(meta, req):
    T = meta["n_tracts"]
    monthly = _load("monthly.bin.gz", "<u2").reshape(len(meta["types"]), T, 72)
    assert monthly.sum() == len(req) == meta["requests_total"]
    per_type = req.groupby("ctype").size()
    for k in range(len(meta["types"])):
        assert monthly[k].sum() == per_type[k]
        assert (monthly[k].sum(axis=1) == np.bincount(req.tract[req.ctype == k], minlength=T)).all()


def test_daily_and_hist_totals(meta, req):
    T, B = meta["n_tracts"], meta["bins"]
    for k in range(len(meta["types"])):
        sub = req[req.ctype == k]
        daily = _load(f"daily_{k}.bin.gz", "u1").reshape(T, meta["n_days"])
        assert daily.sum() == len(sub)
        hist = _load(f"hist_{k}.bin.gz", "<u2").reshape(len(YEARS), T, B)
        assert hist.sum() == sub.resp.notna().sum()


def test_binned_median_close_to_exact(meta, req):
    """Quantiles from the log-binned histograms stay within one bin width (~19%) of the exact values."""
    edges = np.array(meta["edges"])
    T, B = meta["n_tracts"], meta["bins"]
    ratio = edges[2] / edges[1]
    for k in range(len(meta["types"])):
        r = req[(req.ctype == k) & req.resp.notna()].resp.to_numpy()
        h = _load(f"hist_{k}.bin.gz", "<u2").reshape(len(YEARS), T, B).sum(axis=(0, 1))
        for q in (0.5, 0.9):
            cum = np.cumsum(h)
            i = int(np.searchsorted(cum, q * cum[-1]))
            exact = np.quantile(r, q)
            assert edges[i] / ratio <= exact <= edges[i + 1] * ratio


NODE = shutil.which("node")


@pytest.mark.skipif(NODE is None, reason="Node.js not installed")
def test_js_stats_match_python():
    rng = np.random.default_rng(3)
    exp = np.concatenate([rng.gamma(2, 20, 300), [0.2, 1.0, 5000.0]])
    obs = rng.poisson(exp * rng.gamma(4, 0.25, len(exp))).astype(float)
    py = poisson_gamma(obs, exp)
    script = ("import {poissonGamma} from '" + (ROOT / "site" / "js" / "stats.js").as_uri() + "';"
              "let s='';process.stdin.on('data',d=>s+=d).on('end',()=>{const {obs,exp}=JSON.parse(s);"
              "const r=poissonGamma(obs,exp);console.log(JSON.stringify({alpha:r.alpha,theta:[...r.theta],lo:[...r.lo],"
              "hi:[...r.hi],surprise:[...r.surprise]}));});")
    out = subprocess.run([NODE, "--input-type=module", "-e", script], input=json.dumps({"obs": obs.tolist(), "exp": exp.tolist()}),
                         capture_output=True, text=True, check=True)
    js = json.loads(out.stdout)
    assert js["alpha"] == pytest.approx(py["alpha"], rel=1e-9)
    for key in ("theta", "surprise"):
        np.testing.assert_allclose(js[key], py[key], rtol=1e-7, atol=1e-9)
    for key in ("lo", "hi"):
        np.testing.assert_allclose(js[key], py[key], rtol=2e-3)
