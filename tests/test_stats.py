import numpy as np
import pytest

from src.stats import estimate_alpha, gamma_kl_bits, poisson_gamma


def test_kl_zero_when_posterior_equals_prior():
    assert gamma_kl_bits(4.0, 4.0, 4.0, 4.0) == pytest.approx(0.0, abs=1e-12)


def test_kl_nonnegative_and_grows_with_departure():
    a = 5.0
    near = gamma_kl_bits(a + 5, a + 5, a, a)       # O = E = 5  -> ratio 1
    far = gamma_kl_bits(a + 30, a + 5, a, a)       # O = 30, E = 5 -> ratio 6
    assert near >= 0 and far > near


def test_surprise_sign_follows_direction():
    out = poisson_gamma(np.array([40.0, 10.0, 25.0]), np.array([20.0, 20.0, 25.0]), alpha=5.0)
    assert out["surprise"][0] > 0 > out["surprise"][1]
    assert abs(out["surprise"][2]) < 0.05


def test_small_tracts_are_shrunk_and_less_surprising():
    # the same observed/expected ratio (2x) is far more surprising with large counts than with tiny ones
    small = poisson_gamma(np.array([2.0]), np.array([1.0]), alpha=5.0)
    large = poisson_gamma(np.array([200.0]), np.array([100.0]), alpha=5.0)
    assert 1.0 < small["theta"][0] < large["theta"][0] <= 2.0
    assert large["surprise"][0] > small["surprise"][0]
    assert (large["hi"][0] - large["lo"][0]) < (small["hi"][0] - small["lo"][0])


def test_estimate_alpha_recovers_overdispersion():
    rng = np.random.default_rng(0)
    alpha = 4.0
    exp = rng.uniform(20, 200, 4000)
    theta = rng.gamma(alpha, 1 / alpha, exp.size)
    obs = rng.poisson(theta * exp)
    assert estimate_alpha(obs, exp) == pytest.approx(alpha, rel=0.25)


def test_estimate_alpha_poisson_data_is_large():
    rng = np.random.default_rng(1)
    exp = rng.uniform(20, 200, 4000)
    assert estimate_alpha(rng.poisson(exp), exp) > 50
