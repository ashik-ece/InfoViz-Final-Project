// Statistics for the static dashboard: a JavaScript port of src/stats.py (empirical-Bayes Poisson-Gamma smoothing and
// signed Bayesian surprise in bits), plus quantiles from log-binned response-time histograms.
// Checked against the Python implementation by tests/test_static_site.py.

const LN2 = Math.LN2;

export function lgamma(x) {               // Lanczos approximation (g = 7, n = 9), |rel err| < 1e-13 for x > 0
  const c = [0.99999999999980993, 676.5203681218851, -1259.1392167224028, 771.32342877765313, -176.61502916214059,
    12.507343278686905, -0.13857109526572012, 9.9843695780195716e-6, 1.5056327351493116e-7];
  if (x < 0.5) return Math.log(Math.PI / Math.abs(Math.sin(Math.PI * x))) - lgamma(1 - x);
  x -= 1;
  let a = c[0];
  const t = x + 7.5;
  for (let i = 1; i < 9; i++) a += c[i] / (x + i);
  return 0.5 * Math.log(2 * Math.PI) + (x + 0.5) * Math.log(t) - t + Math.log(a);
}

export function digamma(x) {
  let r = 0;
  while (x < 6) { r -= 1 / x; x += 1; }
  const f = 1 / (x * x);
  return r + Math.log(x) - 0.5 / x - f * (1 / 12 - f * (1 / 120 - f * (1 / 252 - f * (1 / 240 - f / 132))));
}

export function estimateAlpha(obs, exp, lo = 0.5, hi = 200) {
  let excess = 0, denom = 0;
  for (let i = 0; i < obs.length; i++) {
    const e = exp[i];
    if (!(e > 0)) continue;
    excess += (obs[i] - e) ** 2 - e;
    denom += e * e;
  }
  if (excess <= 0) return hi;
  return Math.min(hi, Math.max(lo, denom / excess));
}

export function gammaKlBits(a1, b1, a0, b0) {
  const nats = (a1 - a0) * digamma(a1) - lgamma(a1) + lgamma(a0) + a0 * (Math.log(b1) - Math.log(b0)) + a1 * (b0 - b1) / b1;
  return nats / LN2;
}

// regularized lower incomplete gamma P(a, x)
function gammp(a, x) {
  if (x <= 0) return 0;
  const gln = lgamma(a);
  if (x < a + 1) {                       // series
    let ap = a, sum = 1 / a, del = sum;
    for (let n = 0; n < 100000; n++) {
      ap += 1; del *= x / ap; sum += del;
      if (Math.abs(del) < Math.abs(sum) * 1e-14) break;
    }
    return sum * Math.exp(-x + a * Math.log(x) - gln);
  }
  let b = x + 1 - a, c = 1e300, d = 1 / b, h = d;   // continued fraction (modified Lentz)
  for (let i = 1; i < 100000; i++) {
    const an = -i * (i - a);
    b += 2;
    d = an * d + b; if (Math.abs(d) < 1e-300) d = 1e-300;
    c = b + an / c; if (Math.abs(c) < 1e-300) c = 1e-300;
    d = 1 / d;
    const del = d * c;
    h *= del;
    if (Math.abs(del - 1) < 1e-14) break;
  }
  return 1 - Math.exp(-x + a * Math.log(x) - gln) * h;
}

const Z975 = 1.959963984540054;

// quantile of Gamma(shape a, rate b) for p in {0.025, 0.975}
export function gammaPpf(p, a, b) {
  const z = p < 0.5 ? -Z975 : Z975;
  const wh = (s) => s * Math.max(1 - 1 / (9 * s) + z * Math.sqrt(1 / (9 * s)), 1e-8) ** 3;   // Wilson-Hilferty
  if (a > 50) return wh(a) / b;
  // bisection in log space on the exact CDF (a is small, so this is cheap)
  let lo = Math.log(1e-12), hi = Math.log(Math.max(wh(a) * 8, a + 50));
  for (let i = 0; i < 60; i++) {
    const mid = (lo + hi) / 2;
    if (gammp(a, Math.exp(mid)) < p) lo = mid; else hi = mid;
  }
  return Math.exp((lo + hi) / 2) / b;
}

// arrays in, arrays out; alpha from the mapped tracts if given
export function poissonGamma(obs, exp, alpha) {
  const n = obs.length;
  const E = Float64Array.from(exp, (e) => Math.max(e, 1e-9));
  if (alpha == null) alpha = estimateAlpha(obs, E);
  const theta = new Float64Array(n), lo = new Float64Array(n), hi = new Float64Array(n), surprise = new Float64Array(n);
  for (let i = 0; i < n; i++) {
    const a1 = alpha + obs[i], b1 = alpha + E[i];
    theta[i] = a1 / b1;
    lo[i] = gammaPpf(0.025, a1, b1);
    hi[i] = gammaPpf(0.975, a1, b1);
    surprise[i] = Math.sign(Math.log(theta[i])) * gammaKlBits(a1, b1, alpha, alpha);
  }
  return { theta, lo, hi, surprise, alpha };
}

// numpy.percentile (linear interpolation) over the finite values of xs
export function percentile(xs, q) {
  const v = Array.from(xs).filter(Number.isFinite).sort((a, b) => a - b);
  if (!v.length) return NaN;
  const pos = (v.length - 1) * q / 100, i = Math.floor(pos), f = pos - i;
  return i + 1 < v.length ? v[i] + f * (v[i + 1] - v[i]) : v[i];
}

export function nanMedian(xs) { return percentile(xs, 50); }

// q-quantile of a binned distribution; interpolates linearly in log(days) inside a bin (linearly in the first bin)
export function histQuantile(h, edges, q) {
  let total = 0;
  for (let i = 0; i < h.length; i++) total += h[i];
  if (!total) return NaN;
  const target = q * total;
  let cum = 0;
  for (let i = 0; i < h.length; i++) {
    if (h[i] && cum + h[i] >= target) {
      const f = (target - cum) / h[i];
      const a = edges[i], b = edges[i + 1];
      return i === 0 ? a + f * (b - a) : Math.exp(Math.log(a) + f * (Math.log(b) - Math.log(a)));
    }
    cum += h[i];
  }
  return edges[h.length];
}


// ---- comparing groups of tracts with the typical tract (src/groups.py) --------------------------------------------
// Median and its distribution-free 95% interval from order statistics (1-based ranks n/2 -/+ 1.96*sqrt(n)/2).
export function medianCI(values) {
  const x = Float64Array.from(values).sort();
  const n = x.length;
  if (!n) return [NaN, NaN, NaN];
  const half = 1.96 * Math.sqrt(n) / 2;
  const lo = Math.max(1, Math.floor(n / 2 - half)), hi = Math.min(n, Math.ceil(1 + n / 2 + half));
  const mid = n % 2 ? x[(n - 1) / 2] : (x[n / 2 - 1] + x[n / 2]) / 2;
  return [mid, x[lo - 1], x[hi - 1]];
}

// One entry per third: median tract rate over the median tract in scope. `scope` is 0/1 per tract, `tier` is -1, 0, 1 or 2.
export function groupRatios(rate, tier, scope) {
  const ok = (i) => scope[i] && tier[i] >= 0 && Number.isFinite(rate[i]);
  const all = [];
  for (let i = 0; i < rate.length; i++) if (ok(i)) all.push(rate[i]);
  const typical = medianCI(all)[0];
  return [0, 1, 2].map((k) => {
    const v = [];
    for (let i = 0; i < rate.length; i++) if (ok(i) && tier[i] === k) v.push(rate[i]);
    const [m, lo, hi] = medianCI(v);
    return { tier: k, tracts: v.length, typical, median: m, ratio: m / typical, lo: lo / typical, hi: hi / typical };
  });
}
