"""Statistics behind the map: empirical-Bayes Poisson-Gamma smoothing and signed Bayesian surprise.

Model (per tract i, one complaint type, selected years):
    O_i ~ Poisson(theta_i * E_i),   theta_i ~ Gamma(alpha, alpha)     (prior mean 1 = "exactly as expected")
E_i is the expected count under the null model (population share for propensity/burden, verified-need share
for the heat/hot-water "gap" layer).  The posterior is Gamma(alpha + O_i, alpha + E_i).
* theta_hat  = posterior mean of the rate ratio (shrunk toward 1 for small tracts)
* surprise   = KL(posterior || prior) in bits, i.e. Bayesian surprise (Itti & Baldi 2009) as used for thematic maps
               by Correll & Heer (2017); signed by the direction of theta_hat so it can use a diverging scale.
alpha is estimated from the data by the method of moments (overdispersion of O_i around E_i).
"""
import numpy as np
from scipy.special import digamma, gammaln


def estimate_alpha(obs: np.ndarray, exp: np.ndarray, lo: float = 0.5, hi: float = 200.0) -> float:
    """Method-of-moments estimate of the Gamma shape (small alpha = strong overdispersion)."""
    ok = exp > 0
    o, e = obs[ok], exp[ok]
    excess = np.sum((o - e) ** 2 - e)          # Var(O) = E + E^2 / alpha
    denom = np.sum(e ** 2)
    if excess <= 0:
        return hi
    return float(np.clip(denom / excess, lo, hi))


def gamma_kl_bits(a1, b1, a0, b0):
    """KL( Gamma(a1, rate b1) || Gamma(a0, rate b0) ) in bits (vectorised)."""
    nats = ((a1 - a0) * digamma(a1) - gammaln(a1) + gammaln(a0)
            + a0 * (np.log(b1) - np.log(b0)) + a1 * (b0 - b1) / b1)
    return nats / np.log(2)


def poisson_gamma(obs: np.ndarray, exp: np.ndarray, alpha: float | None = None):
    """Return dict(theta, lo, hi, surprise, alpha) for arrays of observed and expected counts."""
    from scipy.stats import gamma as gamma_dist
    obs = np.asarray(obs, dtype=float)
    exp = np.maximum(np.asarray(exp, dtype=float), 1e-9)
    if alpha is None:
        alpha = estimate_alpha(obs, exp)
    a1, b1 = alpha + obs, alpha + exp
    theta = a1 / b1
    lo = gamma_dist.ppf(0.025, a1, scale=1 / b1)
    hi = gamma_dist.ppf(0.975, a1, scale=1 / b1)
    kl = gamma_kl_bits(a1, b1, alpha, alpha)
    surprise = np.sign(np.log(theta)) * kl
    return {"theta": theta, "lo": lo, "hi": hi, "surprise": surprise, "alpha": alpha}


def weighted_quantile(values: np.ndarray, q: float) -> float:
    return float(np.quantile(values, q)) if len(values) else float("nan")
