// 311 Equity Lens, static version: the same four linked views as app.py, computed in the browser from the
// pre-aggregated arrays written by src/export_static.py. Mirrors src/data.py, src/figures.py and src/insights.py.
import { estimateAlpha, groupRatios, histQuantile, percentile, poissonGamma } from "./stats.js";

const Plotly = window.Plotly;
const D = "data/";

// ---- palette (src/palette.py) ------------------------------------------------------------------------------------
const DIVERGING = [[0, "#5E3C99"], [0.25, "#B2ABD2"], [0.5, "#F7F7F7"], [0.75, "#FDB863"], [1, "#E66101"]];
const SEQUENTIAL = [[0, "#EDF8E9"], [0.25, "#BAE4B3"], [0.5, "#74C476"], [0.75, "#31A354"], [1, "#006D2C"]];
const NO_DATA = "#BDBDBD", THIN_MARK = "#333333";
const TIER = [
  { label: "Lowest-income third", color: "#4292C6", dash: "dot" },
  { label: "Middle-income third", color: "#2171B5", dash: "dash" },
  { label: "Highest-income third", color: "#08306B", dash: "solid" },
];
const SELECTION = "#111111", CITY_GREY = "#8C8C8C", INK = "#1F1F1F", MUTED = "#595959";
const FONT = { family: "Inter, 'Helvetica Neue', Arial, sans-serif", size: 13, color: INK };
const DIMMED = 0.28;
const HEAT = "HEAT/HOT WATER";
const MIN_EXPECTED_FADED = 10, MIN_EXPECTED_FULL = 30, MIN_RESP_FADED = 20, MIN_RESP_FULL = 60;
const LAYERS = [["propensity", "Complaints filed"], ["response", "Time to close"], ["burden", "Violations (heat)"],
  ["gap", "Complaints vs violations (heat)"]];
const ENCODINGS = [["surprise", "Compared with expected"], ["rate", "Per 100k residents"], ["count", "Raw count"]];
const ONE_COLOURING = ["response", "gap"];          // layers on which the colouring cannot be changed
const QUESTIONS = [["wait", "How long?"], ["when", "When?"], ["other", "What else?"], ["who", "Who files more?"]];
const GROUPINGS = {          // src/groups.py
  income: { name: "By income", tier: "tier", low: "Lowest-income third", mid: "Middle-income third", high: "Highest-income third",
    lowWho: "tracts in the lowest-income third", highWho: "tracts in the highest-income third", estimate: "A tract's median income" },
  language: { name: "By language at home", tier: "lang_tier", low: "Fewest limited-English households", mid: "Middle third",
    high: "Most limited-English households", lowWho: "tracts with the fewest limited-English households",
    highWho: "tracts with the most limited-English households", estimate: "A tract's share of limited-English households" },
};
const GROUP_VIEWS = Object.entries(GROUPINGS).map(([k, g]) => [k, g.name]);
const RESPONSE_VIEWS = [["gap", "Gap between income groups"], ["curves", "Full curves"]];
const RESPONSE_HELP = { gap: "Of every 100 requests, how many more (above 0) or fewer (below 0) are closed by each time than in the highest-income third.",
  curves: "Share of requests closed by a given time. Curves further left are faster." };
const GAP_FLOOR = 10;          // smallest half-range of the gap chart, in points, so that a small gap looks small
const PLOT_CFG = { displaylogo: false, responsive: true };
// Plotly fetches a world base map for any geo plot, by default from its CDN. None is drawn here, so an empty local
// file stands in and the map has no outside dependency.
const TOPOJSON_URL = new URL("vendor/topojson/", document.baseURI).href;

// ---- DOM helpers (no innerHTML: all text goes through textContent) ----------------------------------------------
const $ = (id) => document.getElementById(id);
function el(tag, attrs = {}, ...children) {
  const n = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v === false || v == null) continue;
    if (k === "text") n.textContent = v; else n.setAttribute(k, v === true ? "" : v);
  }
  n.append(...children);
  return n;
}

// ---- data loading ------------------------------------------------------------------------------------------------
async function fetchOk(url) {
  const r = await fetch(url);
  if (!r.ok) throw new Error(`${url}: HTTP ${r.status}`);
  return r;
}
async function loadBin(name, Type) {
  let bytes = new Uint8Array(await (await fetchOk(D + name)).arrayBuffer());
  if (bytes[0] === 0x1f && bytes[1] === 0x8b) {        // gzip (unless the server already decoded it)
    const stream = new Blob([bytes]).stream().pipeThrough(new DecompressionStream("gzip"));
    bytes = new Uint8Array(await new Response(stream).arrayBuffer());
  }
  return new Type(bytes.buffer, bytes.byteOffset, bytes.byteLength / Type.BYTES_PER_ELEMENT);
}
const loadJson = async (name) => (await fetchOk(D + name)).json();

const S = {};          // the store
const lazy = { hist: {}, daily: {} };
const getHist = (k) => (lazy.hist[k] ??= loadBin(`hist_${k}.bin.gz`, Uint16Array));
const getDaily = (k) => (lazy.daily[k] ??= loadBin(`daily_${k}.bin.gz`, Uint8Array));

async function init() {
  const [meta, tracts, geo, monthly, hpd] = await Promise.all([loadJson("meta.json"), loadJson("tracts.json"),
    loadJson("tracts_simplified.geojson"), loadBin("monthly.bin.gz", Uint16Array), loadBin("hpd.bin.gz", Uint16Array)]);
  Object.assign(S, { meta, tracts, geo, monthly, hpd });
  S.T = meta.n_tracts;
  S.B = meta.bins;
  S.edges = meta.edges;
  S.types = meta.types.map((t) => t.key);
  S.short = Object.fromEntries(meta.types.map((t) => [t.key, t.short]));
  S.years = meta.years;
  S.pop = Float64Array.from(tracts.pop);
  S.streetKm = Float64Array.from(tracts.street_km ?? tracts.pop.map(() => 0));   // a cached older file has no lengths
  S.mapped = Uint8Array.from(tracts.mapped);
  S.tier = Int8Array.from(tracts.tier);
  S.langTier = Int8Array.from(tracts.lang_tier ?? tracts.tier.map(() => -1));
  S.idxOfGeoid = new Map(tracts.geoid.map((g, i) => [g, i]));
  const epoch = Date.UTC(2019, 0, 1);
  S.yearStart = Object.fromEntries([...S.years, S.years.at(-1) + 1].map((y) => [y, (Date.UTC(y, 0, 1) - epoch) / 864e5]));
}

// ---- query layer (src/data.py) -----------------------------------------------------------------------------------
const aggCache = new Map();
async function tractAgg(ctype, y0, y1) {
  const key = `${ctype}|${y0}|${y1}`;
  if (aggCache.has(key)) return aggCache.get(key);
  const k = S.types.indexOf(ctype), T = S.T, B = S.B;
  const hist = await getHist(k);
  const m0 = (y0 - 2019) * 12, m1 = (y1 - 2019 + 1) * 12;
  const n = new Float64Array(T), nValid = new Float64Array(T), med = new Float64Array(T), viol = new Float64Array(T);
  const th = new Float64Array(T * B);           // per-tract histogram over the selected years
  for (let i = 0; i < T; i++) {
    const base = (k * T + i) * 72;
    let s = 0;
    for (let m = m0; m < m1; m++) s += S.monthly[base + m];
    n[i] = s;
    for (let y = y0; y <= y1; y++) viol[i] += S.hpd[(y - 2019) * T + i];
  }
  for (let y = y0; y <= y1; y++) {
    const off = (y - 2019) * T * B;
    for (let j = 0; j < T * B; j++) th[j] += hist[off + j];
  }
  const cityHist = new Float64Array(B);
  for (let i = 0; i < T; i++) {
    const h = th.subarray(i * B, (i + 1) * B);
    let s = 0;
    for (let b = 0; b < B; b++) { s += h[b]; cityHist[b] += h[b]; }
    nValid[i] = s;
    med[i] = s ? histQuantile(h, S.edges, 0.5) : NaN;
  }
  const res = { n, nValid, med, viol, th, cityMed: histQuantile(cityHist, S.edges, 0.5) };
  aggCache.set(key, res);
  return res;
}

const scopeMask = (boro) => Uint8Array.from(S.mapped, (m, i) => (m && (!boro || S.tracts.boro_code[i] === boro) ? 1 : 0));
const fmt = (v, d = 0) => (Number.isFinite(v) ? v.toLocaleString("en-US", { minimumFractionDigits: d, maximumFractionDigits: d }) : "n/a");
const fx = (v, d) => (Number.isFinite(v) ? v.toFixed(d) : "n/a");
const sum = (a, mask) => { let s = 0; for (let i = 0; i < a.length; i++) if (!mask || mask[i]) s += a[i]; return s; };
const pick = (a, mask) => Array.from(a).filter((_, i) => mask[i]);

async function layer(ctype, y0, y1, lay, enc, boro) {
  const agg = await tractAgg(ctype, y0, y1), T = S.T, years = y1 - y0 + 1, pop = S.pop, city = S.mapped;
  const N = sum(agg.n, city), P = sum(pop, city);
  const title = S.short[ctype];
  const z = new Float64Array(T).fill(NaN), cert = new Int8Array(T), detail = new Array(T).fill("");
  let res;
  const unavailable = (msg) => ({ z, cert, detail, zmin: -1, zmax: 1, diverging: true, colorbarTitle: "", tickvals: [], ticktext: [],
    headline: `${title}: layer unavailable`, note: msg });

  if (lay === "response") {
    const cm = agg.cityMed;
    for (let i = 0; i < T; i++) {
      const nv = agg.nValid[i];
      if (nv >= MIN_RESP_FADED) z[i] = Math.max(-1, Math.min(1, Math.log2(agg.med[i] / cm)));
      cert[i] = nv >= MIN_RESP_FULL ? 2 : nv >= MIN_RESP_FADED ? 1 : 0;
      detail[i] = `Median ${fx(agg.med[i], 1)} days to close (${nv} requests); city median ${cm.toFixed(1)} days`;
    }
    res = { zmin: -1, zmax: 1, diverging: true, colorbarTitle: "Median days to close vs city median", tickvals: [-1, 0, 1],
      ticktext: ["faster (≤½×)", "city median", "slower (≥2×)"], headline: `${title}: where do requests take longer to close?`,
      note: "Tracts with fewer than 20 closed requests are grey with a cross." };
  } else {
    let obs, exp, rate, what;
    if (lay === "burden") {
      if (ctype !== HEAT) return unavailable("There is no violation record for this complaint type. Burden is available for heat / hot water (HPD violations).");
      const V = sum(agg.viol, city);
      obs = agg.viol; exp = Float64Array.from(pop, (p) => V * p / P); what = "HPD violations";
      rate = Float64Array.from(agg.viol, (v, i) => (pop[i] > 0 ? v / pop[i] / years * 1e5 : NaN));
    } else if (lay === "gap") {
      if (ctype !== HEAT) return unavailable("Complaints can be compared with violations for heat / hot water only.");
      const V = sum(agg.viol, city), M = sum(city);
      obs = agg.n; exp = Float64Array.from(agg.viol, (v) => N * (v + 0.5) / (V + 0.5 * M)); what = "311 complaints";
      rate = Float64Array.from(agg.n, (n, i) => n / (agg.viol[i] + 0.5));
      enc = "surprise";
    } else {
      obs = agg.n; exp = Float64Array.from(pop, (p) => N * p / P); what = "311 requests";
      rate = Float64Array.from(agg.n, (n, i) => (pop[i] > 0 ? n / pop[i] / years * 1e5 : NaN));
    }
    const alpha = estimateAlpha(pick(obs, city), pick(exp, city).map((e) => Math.max(e, 1e-9)));
    const pg = poissonGamma(obs, exp, alpha);
    for (let i = 0; i < T; i++) {
      cert[i] = exp[i] >= MIN_EXPECTED_FULL ? 2 : exp[i] >= MIN_EXPECTED_FADED ? 1 : 0;
      detail[i] = `${pg.theta[i].toFixed(2)}× expected (likely range ${pg.lo[i].toFixed(2)}–${pg.hi[i].toFixed(2)})`;
    }
    if (enc === "count") {
      const zmax = percentile(pick(obs, city), 97);
      z.set(obs);
      res = { zmin: 0, zmax, diverging: false, colorbarTitle: `${what} (total)`, tickvals: [0, zmax], ticktext: ["0", `${fmt(zmax)}+`],
        headline: `${title}: total requests (not adjusted for population)`, withholdThin: false, note: "Raw counts ignore how many people live in each tract; compare with rate or surprise." };
    } else if (enc === "rate") {
      const zmax = percentile(pick(rate, city), 97);
      z.set(rate);
      const unit = lay === "gap" ? "complaints per violation" : "per 100k residents per year";
      res = { zmin: 0, zmax, diverging: false, colorbarTitle: `${what} ${unit}`, tickvals: [0, zmax], ticktext: ["0", `${fmt(zmax)}+`],
        headline: `${title}: ${unit}`, note: "" };
    } else {
      let c = percentile(pick(pg.surprise, city).map(Math.abs), 95);
      c = Math.max(Math.round(c * 10) / 10, 0.5);
      for (let i = 0; i < T; i++) z[i] = Math.max(-c, Math.min(c, pg.surprise[i]));
      res = { zmin: -c, zmax: c, diverging: true, tickvals: [-c, 0, c], ticktext: ["clearly fewer", "as expected", "clearly more"],
        colorbarTitle: { propensity: "Requests compared with expected", burden: "Violations compared with expected",
          gap: "Complaints per violation, compared with average" }[lay],
        headline: { propensity: `${title}: where are requests unusual?`, burden: "Heat / hot water: where are violations unusual?",
          gap: "Heat / hot water: where do complaints and violations part ways?" }[lay],
        note: "A deeper colour means clearer evidence that the tract differs from expected."
          + (lay === "propensity" ? "" : " Most violations follow a 311 complaint, so tenants who never call are largely missing here too.") };
    }
    Object.assign(res, { what, obs, exp });
  }
  return { z, cert, detail, ...res };
}

function selectionMask(sel, scope) {
  if (!sel || ![...sel].some((i) => scope[i])) return scope;      // nothing selected in view means the whole view
  return Uint8Array.from(scope, (s, i) => (s && sel.has(i) ? 1 : 0));
}

function monthlyRates(mask) {
  const P = sum(S.pop, mask), T = S.T, out = {};
  S.types.forEach((c, k) => {
    const v = new Float64Array(72);
    for (let i = 0; i < T; i++) {
      if (!mask[i]) continue;
      const base = (k * T + i) * 72;
      for (let m = 0; m < 72; m++) v[m] += S.monthly[base + m];
    }
    out[c] = P ? v.map((x) => x / P * 1e5) : v;
  });
  return out;
}

async function dailyCounts(ctype, mask, y0, y1) {
  const daily = await getDaily(S.types.indexOf(ctype)), nd = S.meta.n_days, out = new Float64Array(nd);
  for (let i = 0; i < S.T; i++) {
    if (!mask[i]) continue;
    const off = i * nd;
    for (let d = S.yearStart[y0]; d < S.yearStart[y1 + 1]; d++) out[d] += daily[off + d];
  }
  return out;
}

function ecdfHists(agg, selMask, scope) {
  const B = S.B, out = { 0: new Float64Array(B), 1: new Float64Array(B), 2: new Float64Array(B), sel: new Float64Array(B) };
  for (let i = 0; i < S.T; i++) {
    const t = S.tier[i], inScope = scope[i] && t >= 0, inSel = selMask[i];
    if (!inScope && !inSel) continue;
    for (let b = 0; b < B; b++) {
      const v = agg.th[i * B + b];
      if (!v) continue;
      if (inScope) out[t][b] += v;
      if (inSel) out.sel[b] += v;
    }
  }
  return out;
}

// ---- figures (src/figures.py) ------------------------------------------------------------------------------------
// Plotly renders hover text as its own restricted HTML subset; escape data values so names render literally.
const escPlotly = (s) => String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");

function hoverText(i, res, cert) {
  const t = S.tracts, inc = t.income[i] == null ? "n/a" : `$${fmt(t.income[i])}`;
  return `<b>${escPlotly(t.nta[i])}</b> (${escPlotly(t.boro[i])})<br>Population ${fmt(t.pop[i])} · median income ${inc}<br>` +
    (res.what ? `${res.what}: <b>${fmt(res.obs[i])}</b> observed, <b>${fmt(res.exp[i])}</b> expected<br>` : "") + `${res.detail[i]}<br>` +
    ["too little data to judge", "medium certainty", "high certainty"][cert];
}

function mapFigure(res, scope, selSet, uirev, selRev) {
  const ids = [], geoid = S.tracts.geoid;
  for (let i = 0; i < S.T; i++) if (scope[i]) ids.push(i);
  const g = (xs) => xs.map((i) => geoid[i]);
  const data = [{ type: "choropleth", geojson: S.geo, locations: g(ids), z: ids.map(() => 0), showscale: false,
    colorscale: [[0, "#E6E6E6"], [1, "#E6E6E6"]], marker: { line: { color: "white", width: 0.3 } }, hoverinfo: "skip", name: "base" }];
  const scale = res.diverging ? DIVERGING : SEQUENTIAL;
  const available = !!res.colorbarTitle;
  const isThin = (i) => !Number.isFinite(res.z[i]) || (res.withholdThin !== false && res.cert[i] === 0);
  let first = true;
  for (const thin of [false, true]) {
    for (const inSel of selSet ? [true, false] : [null]) {
      const sub = available ? ids.filter((i) => isThin(i) === thin && (inSel === null || selSet.has(i) === inSel)) : [];
      if (!sub.length) continue;
      const op = inSel === false ? DIMMED : 1;
      const common = { type: "choropleth", geojson: S.geo, locations: g(sub), marker: { opacity: op, line: { color: "white", width: 0.3 } },
        selected: { marker: { opacity: op } }, unselected: { marker: { opacity: op } },
        text: sub.map((i) => hoverText(i, res, res.cert[i])), hovertemplate: "%{text}<extra></extra>" };
      if (thin) {
        data.push({ ...common, z: sub.map(() => 0), colorscale: [[0, NO_DATA], [1, NO_DATA]], showscale: false, name: "too few" });
        continue;
      }
      data.push({ ...common, z: sub.map((i) => res.z[i]), zmin: res.zmin, zmax: res.zmax, colorscale: scale, showscale: first, name: "values",
        colorbar: { title: { text: res.colorbarTitle, font: { size: 12 }, side: "top" }, tickvals: res.tickvals, ticktext: res.ticktext,
          orientation: "h", thickness: 12, len: 0.6, x: 0.5, y: 1.0, xanchor: "center", yanchor: "bottom", tickfont: { size: 12 }, outlinewidth: 0 } });
      first = false;
    }
  }
  const crosses = available ? ids.filter(isThin) : [];            // a cross on every tract with too little data
  if (crosses.length) data.push({ type: "scattergeo", lon: crosses.map((i) => S.tracts.lon[i]), lat: crosses.map((i) => S.tracts.lat[i]),
    mode: "markers", name: "crosses", hoverinfo: "skip", showlegend: false,
    marker: { symbol: "x-thin", size: 5, line: { width: 1, color: THIN_MARK } } });
  if (selSet) {
    const sel = ids.filter((i) => selSet.has(i));
    data.push({ type: "choropleth", geojson: S.geo, locations: g(sel), z: sel.map(() => 1), showscale: false,
      colorscale: [[0, "rgba(0,0,0,0)"], [1, "rgba(0,0,0,0)"]], marker: { line: { color: SELECTION, width: 1.6 } }, hoverinfo: "skip", name: "selection" });
  }
  // invisible centroid points carry box / lasso selection
  data.push({ type: "scattergeo", lon: ids.map((i) => S.tracts.lon[i]), lat: ids.map((i) => S.tracts.lat[i]), customdata: ids, mode: "markers",
    name: "select", marker: { size: 9, color: "rgba(0,0,0,0)" }, hoverinfo: "skip", showlegend: false,
    selected: { marker: { opacity: 0 } }, unselected: { marker: { opacity: 0 } } });
  const lon = ids.map((i) => S.tracts.lon[i]), lat = ids.map((i) => S.tracts.lat[i]), pad = 0.01;
  const annotations = res.colorbarTitle ? [] : [{ text: `<b>Not available for this complaint type</b><br>${res.note}`, xref: "paper", yref: "paper",
    x: 0.5, y: 0.5, showarrow: false, align: "center", bgcolor: "rgba(255,255,255,0.92)", bordercolor: "#8C8C8C", borderwidth: 1, borderpad: 8,
    font: { size: 13, color: INK } }];
  const layout = { margin: { l: 0, r: 0, t: 56, b: 0 }, font: FONT, paper_bgcolor: "white", showlegend: false, dragmode: "select",
    clickmode: "event", uirevision: uirev, selectionrevision: selRev, selections: [], hoverlabel: { font: { size: 12 }, align: "left" }, annotations,
    geo: { visible: false, projection: { type: "mercator" }, bgcolor: "rgba(0,0,0,0)",
      lonaxis: { range: [Math.min(...lon) - pad, Math.max(...lon) + pad] }, lataxis: { range: [Math.min(...lat) - pad, Math.max(...lat) + pad] } } };
  return { data, layout };
}

function calendarFigure(daily, y0, y1) {
  const years = []; for (let y = y0; y <= y1; y++) years.push(y);
  const pos = Array.from(daily).filter((v) => v > 0);
  const zmax = Math.max(pos.length ? percentile(pos, 97) : 1, 1);
  const n = years.length, gap = n > 3 ? 0.035 : 0.06, h = (1 - gap * (n - 1)) / n;
  const data = [], layout = { margin: { l: 78, r: 10, t: 4, b: 22 }, font: FONT, paper_bgcolor: "white", plot_bgcolor: "white",
    height: Math.max(260, 62 * n + 40), annotations: [] };
  const DOW = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"], MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  years.forEach((y, r) => {
    const z = Array.from({ length: 7 }, () => new Array(54).fill(null)), txt = Array.from({ length: 7 }, () => new Array(54).fill(""));
    const jan1 = Date.UTC(y, 0, 1), jan1wd = (new Date(jan1).getUTCDay() + 6) % 7, start = S.yearStart[y];
    const len = S.yearStart[y + 1] - start;
    for (let d = 0; d < len; d++) {
      const dt = new Date(Date.UTC(y, 0, 1 + d)), wd = (dt.getUTCDay() + 6) % 7, wk = Math.floor((d + jan1wd) / 7), v = daily[start + d];
      z[wd][wk] = v;
      txt[wd][wk] = `${DOW[wd]} ${String(dt.getUTCDate()).padStart(2, "0")} ${MON[dt.getUTCMonth()]} ${y}: ${fmt(v)} requests`;
    }
    const sfx = r === 0 ? "" : String(r + 1), top = 1 - r * (h + gap);
    data.push({ type: "heatmap", z, text: txt, hovertemplate: "%{text}<extra></extra>", zmin: 0, zmax, colorscale: SEQUENTIAL, xgap: 1, ygap: 1,
      xaxis: `x${sfx}`, yaxis: `y${sfx}`, showscale: r === 0,
      colorbar: { title: { text: "Requests<br>per day", font: { size: 11 } }, thickness: 10, len: 0.9, tickfont: { size: 11 }, outlinewidth: 0 } });
    const last = r === n - 1;
    const monthStarts = Array.from({ length: 12 }, (_, m) => Math.floor(((Date.UTC(y, m, 1) - jan1) / 864e5 + jan1wd) / 7));
    layout[`xaxis${sfx}`] = { domain: [0, 1], anchor: `y${sfx}`, tickvals: last ? monthStarts : [], ticktext: last ? [..."JFMAMJJASOND"] : [],
      showgrid: false, zeroline: false, tickfont: { size: 11 }, fixedrange: true };
    layout[`yaxis${sfx}`] = { domain: [Math.max(0, top - h), top], anchor: `x${sfx}`, autorange: "reversed", tickvals: [0, 2, 4],
      ticktext: ["Mon", "Wed", "Fri"], showgrid: false, zeroline: false, tickfont: { size: 10 }, fixedrange: true };
    layout.annotations.push({ xref: "paper", yref: `y${sfx} domain`, x: -0.075, y: 0.5, text: `<b>${y}</b>`, showarrow: false, xanchor: "right", font: { size: 11 } });
  });
  return { data, layout };
}

function smallMultiples(selRates, cityRates, y0, y1, active, differs) {
  const m0 = (y0 - 2019) * 12, m1 = (y1 - 2019 + 1) * 12;
  const months = []; for (let m = m0; m < m1; m++) months.push(`${2019 + Math.floor(m / 12)}-${String((m % 12) + 1).padStart(2, "0")}-01`);
  let ymax = 0;
  for (const c of S.types) for (let m = m0; m < m1; m++) ymax = Math.max(ymax, cityRates[c][m], differs ? selRates[c][m] : 0);
  ymax *= 1.08;
  const hs = 0.03, vs = 0.14, w = (1 - 2 * hs) / 3, h = (1 - vs) / 2;
  const data = [], layout = { margin: { l: 40, r: 10, t: 26, b: 24 }, font: FONT, paper_bgcolor: "white", plot_bgcolor: "white", height: 330,
    legend: { orientation: "h", y: 1.18, x: 0, font: { size: 11 } }, annotations: [] };
  S.types.forEach((c, i) => {
    const r = Math.floor(i / 3), col = i % 3, sfx = i === 0 ? "" : String(i + 1);
    const x0 = col * (w + hs), yTop = 1 - r * (h + vs);
    const slice = (a) => Array.from(a.slice(m0, m1));
    data.push({ type: "scatter", x: months, y: slice(cityRates[c]), mode: "lines", name: "City overall", showlegend: i === 0, legendgroup: "city",
      line: { color: CITY_GREY, width: 1.6, dash: differs ? "dot" : "solid" }, xaxis: `x${sfx}`, yaxis: `y${sfx}`,
      hovertemplate: "%{x|%b %Y}: %{y:.0f} per 100k<extra>City</extra>" });
    if (differs) data.push({ type: "scatter", x: months, y: slice(selRates[c]), mode: "lines", name: "Selected tracts", showlegend: i === 0,
      legendgroup: "sel", line: { color: SELECTION, width: 2.2 }, xaxis: `x${sfx}`, yaxis: `y${sfx}`,
      hovertemplate: "%{x|%b %Y}: %{y:.0f} per 100k<extra>Selected</extra>" });
    layout[`xaxis${sfx}`] = { domain: [x0, x0 + w], anchor: `y${sfx}`, showgrid: false, tickfont: { size: 11 }, tickformat: y0 === y1 ? "%b" : "%Y", dtick: y0 === y1 ? "M6" : "M12",
      showticklabels: r === 1, ...(i ? { matches: "x" } : {}) };
    layout[`yaxis${sfx}`] = { domain: [yTop - h, yTop], anchor: `x${sfx}`, range: [0, ymax], showgrid: true, gridcolor: "#EAEAEA",
      tickfont: { size: 11 }, zeroline: false, showticklabels: col === 0, ...(i ? { matches: "y" } : {}) };
    layout.annotations.push({ text: c === active ? `<b>${S.short[c]}</b>` : S.short[c], xref: "paper", yref: "paper", x: x0, y: yTop,
      xanchor: "left", yanchor: "bottom", showarrow: false, font: { size: 12 } });
  });
  return { data, layout };
}

const shareClosed = (h) => { const t = sum(h); let c = 0; return Array.from(h, (v) => (c += v) / t); };
const timeAxis = (title) => ({ type: "log", title: { text: title }, tickvals: [1 / 24, 0.25, 1, 3, 7, 30, 90, 365],
  ticktext: ["1 h", "6 h", "1 d", "3 d", "1 wk", "30 d", "90 d", "1 yr"], showgrid: true, gridcolor: "#EFEFEF",
  range: [Math.log10(1 / 144), Math.log10(365)] });

// Share of requests closed by each time, as a difference from the highest-income third (percentage points).
function gapFigure(hists, hasSel) {
  const base = { font: FONT, height: 290, paper_bgcolor: "white", plot_bgcolor: "white" };
  if (sum(hists[2]) < 5) return { data: [], layout: { ...base, annotations: [{ text: "Too few closed requests to compare",
    xref: "paper", yref: "paper", x: 0.5, y: 0.5, showarrow: false }] } };
  const xs = S.edges.slice(1, S.B + 1), ref = shareClosed(hists[2]);
  const series = [0, 1].map((k) => [hists[k], TIER[k].label, TIER[k].color, TIER[k].dash, 2.6]);
  if (hasSel) series.push([hists.sel, "Selected tracts", SELECTION, "solid", 3.2]);
  const data = [];
  let span = GAP_FLOOR, biggest = null;
  for (const [h, label, color, dash, width] of series) {
    if (sum(h) < 5) continue;
    const share = shareClosed(h), diff = share.map((v, i) => 100 * (v - ref[i]));
    span = Math.max(span, 5 * Math.ceil(Math.max(...diff.map(Math.abs)) / 5));
    if (!biggest) {                              // the lowest-income third is drawn first and is the one annotated
      let j = 0; diff.forEach((v, i) => { if (Math.abs(v) > Math.abs(diff[j])) j = i; });
      biggest = [xs[j], diff[j]];
    }
    data.push({ type: "scatter", x: xs, y: diff, mode: "lines", name: label, line: { color, width, dash }, customdata: share.map((v) => 100 * v),
      hovertemplate: `after %{x:.2f} days: %{customdata:.0f}% closed (%{y:+.1f} points)<extra>${label}</extra>` });
  }
  const annotations = [{ xref: "paper", x: 1, y: 0, text: "highest-income third = 0", showarrow: false, xanchor: "right", yanchor: "bottom",
    font: { size: 12, color: TIER[2].color } }];
  for (const [y, text, yanchor] of [[0.98, "▲ closed sooner", "top"], [0.02, "▼ closed later", "bottom"]]) {
    annotations.push({ xref: "paper", yref: "paper", x: 0.01, y, text, showarrow: false, xanchor: "left", yanchor, font: { size: 12, color: MUTED } });
  }
  if (biggest) {
    const [x, y] = biggest;
    annotations.push({ x: Math.log10(x), y, text: `largest gap: ${Math.abs(y).toFixed(0)} in 100 requests`, showarrow: true, arrowhead: 2,
      ax: x < 3 ? 24 : -24, xanchor: x < 3 ? "left" : "right", ay: y >= 0 ? -36 : 36, font: { size: 12 }, bgcolor: "rgba(255,255,255,0.9)" });
  }
  return { data, layout: { ...base, margin: { l: 60, r: 12, t: 28, b: 44 }, annotations,
    shapes: [{ type: "line", xref: "paper", x0: 0, x1: 1, y0: 0, y1: 0, line: { color: TIER[2].color, width: 2 } }],
    xaxis: timeAxis("Time since the request (log scale)"),
    yaxis: { title: { text: "Closed by then, points" }, range: [-span, span], showgrid: true, gridcolor: "#EFEFEF", zeroline: false, tickformat: "+d" },
    legend: { orientation: "h", x: 0, y: 1.02, yanchor: "bottom", font: { size: 12 } } } };
}

function ecdfFigure(hists, hasSel) {
  const xs = S.edges.slice(1, S.B + 1), curve = shareClosed;
  const data = [];
  [0, 1, 2].forEach((k) => {
    if (sum(hists[k]) < 5) return;
    const sp = TIER[k];
    data.push({ type: "scatter", x: xs, y: curve(hists[k]), mode: "lines", name: sp.label, line: { color: sp.color, width: 2.4, dash: sp.dash },
      hovertemplate: `%{y:.0%} closed within %{x:.2f} days<extra>${sp.label}</extra>` });
  });
  if (hasSel && sum(hists.sel) >= 5) data.push({ type: "scatter", x: xs, y: curve(hists.sel), mode: "lines", name: "Selected tracts",
    line: { color: SELECTION, width: 3.2 }, hovertemplate: "%{y:.0%} closed within %{x:.2f} days<extra>Selected tracts</extra>" });
  const shapes = [], annotations = [];
  for (const [q, lab] of [[0.5, "median"], [0.9, "90th percentile"]]) {
    shapes.push({ type: "line", xref: "paper", x0: 0, x1: 1, y0: q, y1: q, line: { color: "#BDBDBD", width: 1, dash: "dot" } });
    annotations.push({ xref: "paper", x: 1, y: q, text: lab, showarrow: false, xanchor: "right", yanchor: "top", font: { size: 10, color: MUTED } });
  }
  const layout = { margin: { l: 60, r: 12, t: 6, b: 44 }, font: FONT, paper_bgcolor: "white", plot_bgcolor: "white", height: 290, shapes, annotations,
    xaxis: timeAxis("Days to close (log scale)"),
    yaxis: { title: { text: "Share of requests closed" }, tickformat: ".0%", range: [0, 1.02], showgrid: true, gridcolor: "#EFEFEF" },
    legend: { orientation: "v", x: 0.99, y: 0.03, xanchor: "right", yanchor: "bottom", bgcolor: "rgba(255,255,255,0.9)", bordercolor: "#D0D0D0",
      borderwidth: 1, font: { size: 11 } } };
  return { data, layout };
}

// ---- insights (src/insights.py) ----------------------------------------------------------------------------------
function duration(days) {
  if (!Number.isFinite(days)) return "n/a";
  if (days < 1 / 24) return "an hour";
  if (days < 1) {
    const h = days * 24, text = h >= 10 ? h.toFixed(0) : h.toFixed(1).replace(/\.0$/, "");
    return `${text} ${text === "1" ? "hour" : "hours"}`;
  }
  return `${days.toFixed(1)} days`;
}
const gapWords = (a, b) => (Math.abs(a - b) < 1 / 24 ? "less than an hour apart" : `${duration(Math.abs(a - b))} apart`);

function compareWords(observed, expected) {
  const r = observed / expected;
  if (!Number.isFinite(r)) return "nothing to compare";
  if (r >= 2) return `${r.toFixed(1)} times as many as expected`;
  if (r >= 1.05) return `${Math.round((r - 1) * 100)}% more than expected`;
  if (r > 0.95) return "about as expected";
  return `${Math.round((1 - r) * 100)}% fewer than expected`;
}

// The neighbourhoods furthest above and below expectation, with both numbers.
function furthest(res, mask) {
  const g = new Map(), t = S.tracts;
  for (let i = 0; i < S.T; i++) {
    if (!mask[i]) continue;
    const key = `${t.boro[i]}|${t.nta[i]}`, v = g.get(key) ?? { name: t.nta[i], obs: 0, exp: 0, pop: 0 };
    v.obs += res.obs[i]; v.exp += res.exp[i]; v.pop += S.pop[i];
    g.set(key, v);
  }
  const list = [...g.values()].filter((v) => v.exp >= 30 && v.pop >= 10000).sort((a, b) => a.obs / a.exp - b.obs / b.exp);
  if (list.length < 2) return "";
  const say = (v) => `${v.name} (${fmt(v.obs)} observed, ${fmt(v.exp)} expected)`;
  return `Neighbourhoods furthest above expected: ${say(list.at(-1))}. Furthest below: ${say(list[0])}.`;
}

// Street conditions scale with streets as much as with people, so compare income thirds on both denominators.
function denominatorCheck(n, scope, where) {
  const total = (k) => {
    const m = scope.map((v, i) => (v && S.tier[i] === k ? 1 : 0));
    return [sum(n, m), sum(S.pop, m), sum(S.streetKm, m)];
  };
  const [nLo, popLo, kmLo] = total(0), [nHi, popHi, kmHi] = total(2);
  if ([nLo, popLo, kmLo, nHi, popHi, kmHi].some((v) => v <= 0)) return "";
  return `Streets matter too (${where}): the highest-income third of tracts files ${fx((nHi / popHi) / (nLo / popLo), 2)}× ` +
    `as many requests per resident as the lowest third, and ${fx((nHi / kmHi) / (nLo / kmLo), 2)}× per km of street. ` +
    `It has ${fx((kmHi / popHi) / (kmLo / popLo), 2)}× as much street per resident.`;
}

function insights(ctype, y0, y1, boro, agg, selMask, hasSel, res) {
  const short = S.short[ctype].toLowerCase().replace("rodents", "rodent"), years = y1 - y0 + 1, span = y0 === y1 ? `${y0}` : `${y0}–${y1}`;
  const where = boro ? S.meta.boroughs[boro] : "New York City";
  const nTr = sum(selMask), pop = sum(S.pop, selMask), n = sum(agg.n, selMask);
  const cityRate = sum(agg.n, S.mapped) / sum(S.pop, S.mapped) / years * 1e5;
  const rate = pop ? n / pop / years * 1e5 : NaN;
  const area = hasSel ? (nTr === 1 ? "The selected tract" : `The ${nTr} selected tracts`) : where;
  const narrowed = hasSel || !!boro, lines = [], notes = [];
  if (res.what && narrowed) {
    const obs = sum(res.obs, selMask), exp = sum(res.exp, selMask);
    const owner = hasSel && nTr !== 1 ? "their" : "its";
    const basis = res.what === "311 complaints" ? `${owner} number of violations` : `${owner} population`;
    const noun = { "311 requests": `${short} requests`, "311 complaints": "heat complaints" }[res.what] ?? res.what;
    lines.push(`${area} (${fmt(pop)} residents): ${fmt(obs)} ${noun} in ${span}, where ${basis} predicts ${fmt(exp)}. That is ${compareWords(obs, exp)}.`);
  } else {
    lines.push(`${area} (${fmt(pop)} residents) filed ${fmt(n)} ${short} requests in ${span}: ${fmt(rate)} per 100k residents a year` +
      (narrowed ? `, against ${fmt(cityRate)} citywide.` : "."));
    if (res.what) notes.push(`On the map, a tract’s expected number is the citywide total divided up by ${res.what === "311 complaints" ? "its share of violations" : "its share of residents"}.`);
  }
  if (res.what && !hasSel) {
    const line = furthest(res, selMask);
    if (line) lines.push(line);
  }
  if (ctype === "Street Condition") {
    const scope = S.mapped.map((v, i) => (v && (!boro || S.tracts.boro_code[i] === boro) ? 1 : 0));
    const line = denominatorCheck(agg.n, scope, where);
    if (line) lines.push(line);
  }
  const byYear = S.meta.quality[ctype]?.requests_and_geocoded_by_year ?? {};
  let tot = 0, geo = 0;
  for (let y = y0; y <= y1; y++) { tot += (byYear[y] ?? [0, 0])[0]; geo += (byYear[y] ?? [0, 0])[1]; }
  if (tot && geo / tot < 0.93) {
    const a = byYear[y0] ?? [0, 0], b = byYear[y1] ?? [0, 0], pct = (v) => `${Math.round(v * 100)}%`;
    notes.push(`Data caveat: ${pct(1 - geo / tot)} of ${short} requests in ${span} have no coordinates and cannot be mapped ` +
      `(${pct(1 - a[1] / Math.max(a[0], 1))} missing in ${y0}, ${pct(1 - b[1] / Math.max(b[0], 1))} in ${y1}), so counts and trends are understated.`);
  }
  if (res.note) notes.push(res.note);
  notes.push(standInNote(ctype));
  return { lines, notes };
}

// One-paragraph answer to "how long do requests take?", for the response view.
function responseLines(hists, hasSel) {
  if (sum(hists[0]) < 30 || sum(hists[2]) < 30) return ["Too few closed requests in the lowest- or highest-income third to compare response times."];
  const q = (h, p) => histQuantile(h, S.edges, p);
  const lines = [[0.5, "Half of requests are closed within"], [0.9, "Nine in ten are closed within"]].map(([p, lead]) => {
    const a = q(hists[0], p), b = q(hists[2], p);
    return `${lead} ${duration(a)} in the lowest-income third of tracts and ${duration(b)} in the highest (${gapWords(a, b)}).`;
  });
  if (hasSel && sum(hists.sel) >= 30) {
    lines.push(`Selected tracts: half within ${duration(q(hists.sel, 0.5))}, nine in ten within ${duration(q(hists.sel, 0.9))} (${fmt(sum(hists.sel))} closed requests).`);
  }
  return lines;
}

// ---- data table --------------------------------------------------------------------------------------------------
const COLS = [["nta", "Neighbourhood"], ["boro", "Borough"], ["geoid", "Tract"], ["pop", "Population"], ["income", "Median income ($)"],
  ["obs", "Observed"], ["exp", "Expected"], ["detail", "Value"], ["certainty", "Certainty"]];
const tbl = { rows: [], page: 0, size: 12, sort: null, dir: 1 };

function setTable(res, selMask) {
  const t = S.tracts, rows = [];
  for (let i = 0; i < S.T; i++) {
    if (!selMask[i]) continue;
    rows.push({ nta: t.nta[i], boro: t.boro[i], geoid: t.geoid[i], pop: t.pop[i], income: t.income[i], detail: res.detail[i],
      obs: res.what ? Math.round(res.obs[i]) : null, exp: res.what ? Math.round(res.exp[i] * 10) / 10 : null,
      certainty: ["low", "medium", "high"][res.cert[i]], _z: Math.abs(res.z[i]) });
  }
  rows.sort((a, b) => (Number.isFinite(b._z) ? b._z : -1) - (Number.isFinite(a._z) ? a._z : -1));
  Object.assign(tbl, { rows, page: 0, sort: null, dir: 1 });
  renderTable();
}

function renderTable() {
  const head = el("tr", {}, ...COLS.map(([k, n]) => el("th", { scope: "col", tabindex: "0", "data-k": k, text: n,
    "aria-sort": tbl.sort === k ? (tbl.dir > 0 ? "ascending" : "descending") : null })));
  document.querySelector("#table thead").replaceChildren(head);
  const pages = Math.max(1, Math.ceil(tbl.rows.length / tbl.size));
  tbl.page = Math.max(0, Math.min(tbl.page, pages - 1));
  const cell = (r, k) => (["pop", "income", "obs"].includes(k) ? (r[k] == null ? "" : fmt(r[k])) : String(r[k] ?? ""));
  document.querySelector("#table tbody").replaceChildren(...tbl.rows.slice(tbl.page * tbl.size, (tbl.page + 1) * tbl.size)
    .map((r) => el("tr", {}, ...COLS.map(([k]) => el("td", { text: cell(r, k) })))));
  $("page").textContent = `page ${tbl.page + 1} of ${pages}`;
  $("tbl-count").textContent = `${tbl.rows.length.toLocaleString()} tracts`;
  $("prev").disabled = tbl.page === 0;
  $("next").disabled = tbl.page >= pages - 1;
}

function sortTable(k) {
  tbl.dir = tbl.sort === k ? -tbl.dir : 1;
  tbl.sort = k;
  tbl.rows.sort((a, b) => {
    const x = a[k], y = b[k];
    if (x == null) return 1;
    if (y == null) return -1;
    return (typeof x === "number" ? x - y : String(x).localeCompare(String(y))) * tbl.dir;
  });
  tbl.page = 0;
  renderTable();
}

function exportCsv() {
  const q = (v) => (v == null ? "" : /[",\n]/.test(String(v)) ? `"${String(v).replace(/"/g, '""')}"` : String(v));
  const csv = [COLS.map(([k]) => k).join(","), ...tbl.rows.map((r) => COLS.map(([k]) => q(r[k])).join(","))].join("\n");
  const a = el("a", { href: URL.createObjectURL(new Blob([csv], { type: "text/csv" })), download: "311_equity_lens_table.csv" });
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}

// ---- controller --------------------------------------------------------------------------------------------------
// ---- who files more? (src/groups.py, src/figures.py::who_figure, src/insights.py::who_lines) ---------------------------
function tractRates(ctype, y0, y1) {
  const k = S.types.indexOf(ctype), T = S.T, m0 = (y0 - 2019) * 12, m1 = (y1 - 2019 + 1) * 12, years = y1 - y0 + 1, out = new Float64Array(T);
  for (let i = 0; i < T; i++) {
    let n = 0;
    const base = (k * T + i) * 72;
    for (let m = m0; m < m1; m++) n += S.monthly[base + m];
    out[i] = S.pop[i] > 0 ? n / S.pop[i] / years * 1e5 : NaN;
  }
  return out;
}

function groupTable(grouping, y0, y1, boro) {
  const tier = grouping === "income" ? S.tier : S.langTier, scope = scopeMask(boro), rows = [];
  for (const ctype of S.types) for (const r of groupRatios(tractRates(ctype, y0, y1), tier, scope)) rows.push({ ctype, ...r });
  return rows;
}

const WHO_MARKERS = ["circle", "diamond", "square"], WHO_OFFSET = [0.24, 0, -0.24];

function whoFigure(rows, grouping, ctype) {
  const g = GROUPINGS[grouping], order = S.types, yOf = Object.fromEntries(order.map((c, i) => [c, order.length - 1 - i]));
  const data = [0, 1, 2].map((k) => {
    const rs = rows.filter((r) => r.tier === k), label = [g.low, g.mid, g.high][k];
    return { type: "scatter", mode: "markers", name: label, x: rs.map((r) => r.ratio), y: rs.map((r) => yOf[r.ctype] + WHO_OFFSET[k]),
      marker: { symbol: WHO_MARKERS[k], size: 9, color: TIER[k].color, line: { color: "white", width: 1 } },
      error_x: { type: "data", symmetric: false, array: rs.map((r) => r.hi - r.ratio), arrayminus: rs.map((r) => r.ratio - r.lo),
        color: TIER[k].color, thickness: 1.8, width: 3 },
      customdata: rs.map((r) => [S.short[r.ctype], r.tracts, r.lo, r.hi, r.median, r.typical]),
      hovertemplate: "%{customdata[0]}: %{x:.2f}× the typical tract (likely range %{customdata[2]:.2f}–%{customdata[3]:.2f}×)<br>" +
        "median tract %{customdata[4]:,.0f} vs typical %{customdata[5]:,.0f} requests per 100k a year; %{customdata[1]} tracts<extra>" + escPlotly(label) + "</extra>" };
  });
  const ticks = [0.25, 0.5, 1, 2, 4];
  const lo = Math.min(...rows.map((r) => r.lo), 0.5), hi = Math.max(...rows.map((r) => r.hi), 2);
  return { data, layout: {
    font: FONT, height: 330, paper_bgcolor: "white", plot_bgcolor: "white", margin: { l: 120, r: 12, t: 34, b: 48 },
    legend: { orientation: "h", x: 0, y: 1.13, yanchor: "bottom", font: { size: 12 } },
    shapes: [{ type: "rect", xref: "paper", x0: 0, x1: 1, yref: "y", y0: yOf[ctype] - 0.5, y1: yOf[ctype] + 0.5, fillcolor: "#EEF0F2", line: { width: 0 }, layer: "below" },
      { type: "line", xref: "x", x0: 1, x1: 1, yref: "paper", y0: 0, y1: 1, line: { color: CITY_GREY, width: 1.6, dash: "dot" } }],
    xaxis: { type: "log", range: [Math.log10(lo / 1.15), Math.log10(hi * 1.15)], tickvals: ticks, ticktext: ticks.map((t) => `${t}×`),
      title: { text: "Requests per resident, relative to the typical tract (log scale)" }, showgrid: true, gridcolor: "#EFEFEF", zeroline: false },
    yaxis: { tickvals: order.map((c) => yOf[c]), ticktext: order.map((c) => (c === ctype ? `<b>${S.short[c]}</b>` : S.short[c])),
      range: [-0.6, order.length - 0.4], showgrid: false, zeroline: false },
    annotations: [
      { x: 0, xref: "x", y: 1, yref: "paper", text: "◀ fewer than typical", showarrow: false, xanchor: "right", yanchor: "bottom", xshift: -2, font: { size: 12, color: MUTED } },
      { x: 1, xref: "paper", y: 1, yref: "paper", text: "more than typical ▶", showarrow: false, xanchor: "right", yanchor: "bottom", font: { size: 12, color: MUTED } }],
  } };
}

const times = (x) => `${x.toFixed(2)}×`;

function whoLines(rows, grouping, ctype) {
  const g = GROUPINGS[grouping], mine = rows.filter((r) => r.ctype === ctype);
  const short = S.short[ctype].toLowerCase().replace("rodents", "rodent");
  const r2 = (x) => Math.round(x * 100) / 100;
  const part = (r, who) => `${who} file ${times(r.ratio)} (${times(r.lo)}–${times(r.hi)}${r2(r.lo) <= 1 && 1 <= r2(r.hi) ? ", not clearly different from the typical tract" : ""})`;
  const lines = [`Requests per resident for ${short}, compared with the typical tract: ${part(mine[2], g.highWho)}; ${part(mine[0], g.lowWho)}.`];
  const width = Object.fromEntries(S.types.map((c) => { const v = rows.filter((r) => r.ctype === c).map((r) => r.ratio); return [c, Math.max(...v) / Math.min(...v)]; }));
  const big = S.types.reduce((a, b) => (width[b] > width[a] ? b : a)), small = S.types.reduce((a, b) => (width[b] < width[a] ? b : a));
  const name = (c) => S.short[c].toLowerCase();
  lines.push(`Across the six problems, the gap between the thirds is widest for ${name(big)} (${width[big].toFixed(1)}×) and narrowest for ${name(small)} (${width[small].toFixed(1)}×).`);
  const trust = S.meta.grouping_trust[grouping], u = trust.types[S.short[ctype]];
  const share = Math.round(trust.share_changing_third * 100);
  const trustLine = `${g.estimate} is a survey estimate; its margin of error is typically ${trust.margin_text}. Redrawing every tract within it moves about ${share}% of tracts to a neighbouring third. ` +
    `For ${short} requests (2019–2024, whole city) the top third's rate over the bottom third's is ${times(u.high_over_low)} as published and between ${times(u.range[0])} and ${times(u.range[1])} across the redraws.`;
  return { lines, trustLine };
}

function standInNote(ctype) {
  const c = S.meta.need_check, pct = (v) => `${(v * 100).toFixed(1)}%`;
  if (ctype === HEAT) return `Stand-in for need: HPD violations. ${pct(c.near)} follow a 311 heat request at the same lot within 14 days, against ${pct(c.before)} in the same window a year earlier, so they mostly confirm complaints and are not an independent measure.`;
  if (ctype === "Street Condition") return "No independent measure of need exists for street conditions. Street length stands in as a second denominator, because streets matter as much as residents (see the street line above).";
  return "No independent measure of need exists for this problem. The map compares requests with residents only, so it cannot say whether a difference comes from conditions or from reporting.";
}

const state = { type: "Street Condition", y0: 2019, y1: 2024, boro: "", layer: "propensity", enc: "surprise", pin: "count", resp: "gap", group: "income", sel: null, clears: 0, selRev: 0 };
let renderToken = 0;

function buildControls() {
  $("f-type").replaceChildren(...S.meta.types.map((t) => el("option", { value: t.key, text: `${t.short} (${t.agency})` })));
  $("f-type").value = state.type;
  for (const id of ["f-y0", "f-y1"]) $(id).replaceChildren(...S.years.map((y) => el("option", { value: y, text: y })));
  $("f-y0").value = state.y0; $("f-y1").value = state.y1;
  $("f-boro").replaceChildren(el("option", { value: "", text: "All boroughs" }),
    ...Object.entries(S.meta.boroughs).map(([c, n]) => el("option", { value: c, text: n })));
  const radios = (id, name, opts, val) => $(id).replaceChildren(...opts.map(([v, l]) =>
    el("label", {}, el("input", { type: "radio", name, value: v, checked: v === val }), l)));
  radios("f-layer", "layer", LAYERS, state.layer);
  radios("f-enc", "enc", ENCODINGS, state.enc);
  radios("f-resp", "resp", RESPONSE_VIEWS, state.resp);
  $("f-resp").onchange = (e) => { state.resp = e.target.value; render(); };
  radios("f-group", "group", GROUP_VIEWS, state.group);
  $("f-group").onchange = (e) => { state.group = e.target.value; render(); };

  $("f-type").onchange = (e) => { state.type = e.target.value; render(); };
  $("f-y0").onchange = (e) => { state.y0 = +e.target.value; if (state.y1 < state.y0) { state.y1 = state.y0; $("f-y1").value = state.y1; } render(); };
  $("f-y1").onchange = (e) => { state.y1 = +e.target.value; if (state.y0 > state.y1) { state.y0 = state.y1; $("f-y0").value = state.y0; } render(); };
  $("f-boro").onchange = (e) => { state.boro = e.target.value; buildNeighbourhoods(); setSel(null, false); render(); };
  $("f-nta").onchange = (e) => selectNeighbourhood(e.target.value);
  buildNeighbourhoods();
  radios("f-q", "question", QUESTIONS, "wait");
  $("f-q").onchange = (e) => { for (const [key] of QUESTIONS) $(`q-${key}`).classList.toggle("off", key !== e.target.value); };
  $("f-layer").onchange = (e) => { state.layer = e.target.value; compareButtons(); render(); };
  $("f-enc").onchange = (e) => { state.enc = e.target.value; compareButtons(); render(); };
  $("pin-btn").onclick = () => { state.pin = state.enc; compareButtons(); };
  $("flick").onclick = () => {
    [state.enc, state.pin] = [state.pin, state.enc];
    $("f-enc").querySelector(`input[value="${state.enc}"]`).checked = true;
    compareButtons();
    render();
  };
  document.addEventListener("keydown", (e) => {           // F swaps the shown and the pinned colouring
    if (e.key.toLowerCase() !== "f" || e.metaKey || e.ctrlKey || e.altKey || e.target.closest("input:not([type=radio]), textarea, select")) return;
    $("flick").click();
  });
  compareButtons();
  $("clear").onclick = () => { state.clears++; setSel(null); };
  $("csv").onclick = exportCsv;
  $("prev").onclick = () => { tbl.page--; renderTable(); };
  $("next").onclick = () => { tbl.page++; renderTable(); };
  const thead = document.querySelector("#table thead");
  thead.onclick = (e) => e.target.dataset.k && sortTable(e.target.dataset.k);
  thead.onkeydown = (e) => { if ((e.key === "Enter" || e.key === " ") && e.target.dataset.k) { e.preventDefault(); sortTable(e.target.dataset.k); } };
}

function compareButtons() {
  const fixed = ONE_COLOURING.includes(state.layer), same = state.pin === state.enc;
  const names = Object.fromEntries(ENCODINGS);
  $("flick").textContent = same ? "Pinned: now pick another" : `⇄ Flick to ${names[state.pin].toLowerCase()}`;
  $("flick").disabled = $("pin-btn").disabled = fixed || same;
  for (const input of $("f-enc").querySelectorAll("input")) input.disabled = fixed;
}

// Neighbourhood (NTA) menu, grouped by borough and limited to the borough filter; some names occur in two boroughs.
function buildNeighbourhoods() {
  const t = S.tracts, groups = new Map();
  S.mapped.forEach((m, i) => {
    if (!m || (state.boro && t.boro_code[i] !== state.boro)) return;
    if (!groups.has(t.boro[i])) groups.set(t.boro[i], new Set());
    groups.get(t.boro[i]).add(t.nta[i]);
  });
  $("f-nta").replaceChildren(el("option", { value: "", text: "Choose a name" }), ...[...groups].sort().map(([boro, names]) =>
    el("optgroup", { label: boro }, ...[...names].sort().map((n) => el("option", { value: `${boro}|${n}`, text: n })))));
}

function selectNeighbourhood(key) {
  if (!key) return setSel(null);
  const t = S.tracts, set = new Set();
  S.mapped.forEach((m, i) => { if (m && `${t.boro[i]}|${t.nta[i]}` === key) set.add(i); });
  state.clears++;                                   // drops an old brush box from the map
  setSel(set);
  $("f-nta").value = key;
}

function setSel(set, rerender = true) {
  state.sel = set && set.size ? set : null;
  $("f-nta").value = "";
  state.selRev++;
  if (rerender) render();
}

const idxOfPoint = (p) => (p.customdata != null ? +p.customdata : p.location != null ? S.idxOfGeoid.get(p.location) : undefined);

function wireMapEvents() {
  const gd = $("map");
  gd.on("plotly_selected", (ev) => {
    if (!ev || !(ev.range || ev.lassoPoints)) return;
    const s = new Set();
    for (const p of ev.points) { const i = idxOfPoint(p); if (i != null) s.add(i); }
    setSel(s);
  });
  gd.on("plotly_click", (ev) => {
    const p = ev?.points?.[0], i = p && idxOfPoint(p);
    if (i == null) return;
    const shift = ev.event?.shiftKey;
    const s = shift && state.sel ? new Set(state.sel) : new Set();
    if (shift && s.has(i)) s.delete(i); else s.add(i);
    setSel(s);
  });
  gd.on("plotly_deselect", () => { if (state.sel) setSel(null); });
}

async function render() {
  const token = ++renderToken;
  const { type: ctype, y0, y1, boro, layer: lay, enc } = state;
  const [res, agg] = await Promise.all([layer(ctype, y0, y1, lay, enc, boro), tractAgg(ctype, y0, y1), getDaily(S.types.indexOf(ctype))]);
  if (token !== renderToken) return;           // a newer render started while data was loading
  const scope = scopeMask(boro);
  const selMask = selectionMask(state.sel, scope);
  const hasSel = !!state.sel && [...state.sel].some((i) => scope[i]);
  const selSet = hasSel ? new Set(state.sel) : null;
  const short = S.short[ctype];

  const m = mapFigure(res, scope, selSet, `${boro}-${state.clears}`, state.selRev);
  const daily = await dailyCounts(ctype, selMask, y0, y1);
  const cal = calendarFigure(daily, y0, y1);
  const sm = smallMultiples(monthlyRates(selMask), monthlyRates(S.mapped), y0, y1, ctype, hasSel || !!boro);
  const hists = ecdfHists(agg, selMask, scope);
  const ec = state.resp === "gap" ? gapFigure(hists, hasSel) : ecdfFigure(hists, hasSel);
  const whoRows = groupTable(state.group, y0, y1, boro), who = whoFigure(whoRows, state.group, ctype);
  if (token !== renderToken) return;

  await Promise.all([
    Plotly.react("map", m.data, m.layout, { ...PLOT_CFG, scrollZoom: true, modeBarButtonsToRemove: ["pan2d", "toImage"], topojsonURL: TOPOJSON_URL }),
    Plotly.react("cal", cal.data, cal.layout, { ...PLOT_CFG, displayModeBar: false }),
    Plotly.react("sm", sm.data, sm.layout, { ...PLOT_CFG, displayModeBar: false }),
    Plotly.react("ecdf", ec.data, ec.layout, { ...PLOT_CFG, displayModeBar: false }),
    Plotly.react("who", who.data, who.layout, { ...PLOT_CFG, displayModeBar: false }),
  ]);
  $("map-title").textContent = res.headline;
  let peak = S.yearStart[y0]; for (let d = peak + 1; d < daily.length; d++) if (daily[d] > daily[peak]) peak = d;
  const peakDate = new Date(Date.UTC(2019, 0, 1 + peak)).toLocaleDateString("en-GB", { day: "2-digit", month: "short", year: "numeric", timeZone: "UTC" });
  $("cal-title").textContent = `${short}: daily requests` + (daily[peak] > 0 ? `, busiest day ${peakDate} (${fmt(daily[peak])})` : "");
  $("ecdf-title").textContent = `${short}: time to close, by tract income`;
  const summary = insights(ctype, y0, y1, boro, agg, selMask, hasSel, res);
  $("insight").replaceChildren(...summary.lines.map((t) => el("li", { text: t })));
  $("notes").replaceChildren(...summary.notes.map((t) => el("li", { text: t })));
  $("waits").replaceChildren(...responseLines(hists, hasSel).map((t) => el("li", { text: t })));
  $("chips").replaceChildren(el("span", { class: "chip", text: hasSel ? `${sum(selMask)} ${sum(selMask) === 1 ? "tract" : "tracts"} selected` : "Nothing selected" }));
  $("resp-help").textContent = RESPONSE_HELP[state.resp];
  const wl = whoLines(whoRows, state.group, ctype);
  $("who-title").textContent = `${short}: who files more than the typical tract?`;
  $("who-lines").replaceChildren(...wl.lines.map((t) => el("li", { text: t })));
  $("who-trust").replaceChildren(el("b", { text: "How far to trust the thirds. " }), wl.trustLine);
  setTable(res, selMask);
}

(async () => {
  try {
    await init();
    buildControls();
    await render();
    wireMapEvents();
    $("loading").hidden = true;
  } catch (err) {
    console.error(err);
    $("loading").classList.add("error");
    $("loading").textContent = `Could not load the dashboard data: ${err.message}`;
  }
})();
