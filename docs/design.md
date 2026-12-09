# Design notes: encodings, decisions, and deviations from the abstract sketch

## Channel table (what is on screen)

| Variable | Type | Mark | Channel | Why |
|---|---|---|---|---|
| Tract surprise / response ratio | quantitative, with a meaningful midpoint | filled polygon | **diverging PuOr** hue + lightness (purple < expected < orange) | midpoint = "as expected" / city median; colour bar carries words |
| Tract count or rate | quantitative, no midpoint | polygon | **sequential Greens** lightness | no false midpoint; shares no hue with the diverging scale |
| Too little data (expected < 10, or < 20 closed requests) | derived, two states | polygon + point | **flat grey and a cross** | a shape cue that survives greyscale and colour-vision deficiency |
| Selection | state | outline + dimming | dark outline on selected, others at 28% opacity | enclosure; no extra hue |
| Daily requests | quantitative | heatmap cell (year x week x weekday) | sequential Greens, shared scale across years | calendar pattern (heat season, COVID dip) |
| Monthly rate per 100k, six types | quantitative over time | line | position, **identical y axis in all six panels** | fair comparison between types; selection (black) vs city (grey dotted) |
| Response-time gap | quantitative, signed | line | position: share closed by each time minus the highest-income third, at least +-10 points | plots the difference itself; a small gap looks small |
| Response time | quantitative, heavy-tailed | ECDF line | position on log x; income third by line dash + lightness | the whole distribution, on request |
| Group against the typical tract | ratio of medians, with 95% interval | dot with bar, one row per problem | position on a log axis; third by lightness **and** marker shape (circle, diamond, square) | the typical tract is the reference (1×); log makes 0.5× and 2× equally far from it |
| Complaint type, years, borough | controls | dropdown, slider | text | filter bar on top (Shneiderman: filter first) |
| Map layer, colouring | controls | radio, pin and flick | text, on the map | next to the only view they change |

## Decisions that differ from the abstract sketch
1. **Income tiers in the response view use blues, not PuOr.** The map's purple/orange already means "fewer/more than expected"; reusing it for "lower/higher income" would mix two meanings on one hue. Tiers are lightness-ordered blues with dash style (all >= 3:1 contrast on white).
2. **Five agencies, not six.** Illegal parking and residential noise are both NYPD. DSNY types were dropped because 311 renamed them in 2020 (see `src/config.py`), which would create a false break in 2019-2024.
3. **Burden and the complaints-vs-violations layer exist for heat and hot water only.** HPD violations are the only inspection record available for these six types; the other types show a clear "not available" message on the map instead of an empty layer.
4. **Fourth layer "Complaints vs violations"** was added next to Propensity / Burden / Response. It shows where complaints lead to a confirmed violation more or less often than average.
   The violations are **not an independent measure of need**: 90.5% of heat and hot-water violations (2019-2024) had a 311 heat request at the same tax lot in the 14 days up to the inspection, against 25.5% in the same window a year earlier (`python -m src.check_need_proxy`). A building whose tenants never call is unlikely to be inspected, so no layer here can measure silent under-reporting.
5. **Selection by centroid points.** Plotly cannot box-select filled polygons reliably, so invisible centroid markers carry the box / lasso / click selection; selected tracts are outlined and the rest dimmed.
6. **Default view is Street condition**, the type with the strongest per-resident rise with income. It is also the clearest lesson about denominators (decision 7).
7. **Street conditions get a second denominator.** Per resident, the highest-income third of tracts files 2.04x as many street-condition requests as the lowest third; per km of street the figure is 1.15x, because those tracts have 1.77x as much street per resident. The summary panel states both for the borough in view (`data/processed/findings.json` has each borough). The map itself keeps the per-resident encoding so the six types stay comparable.
8. **Neighbourhoods can be selected by name.** The map has no street or place labels, so a searchable list of neighbourhoods (NTAs, filtered by the borough control) selects their tracts exactly like a brush. It is also the way to select without a pointer.

## Changes after feedback on the prototype

| Feedback | Change |
|---|---|
| Colouring buttons were far from the map; hard to compare modes | Layer and colouring controls sit on the map; **Pin** one colouring and **Flick** (or press F) to swap, keeping zoom and selection |
| Purple meant "under-reported" on the map and "more" on the calendar | Counts, rates and calendar are green; purple and orange have one meaning each; no data hue in the interface chrome |
| Too many views, small text, no starting point | Three start-here steps; map and a plain-words summary on screen, the other questions as tabs; larger text |
| "Bits of surprise" is not for agencies or residents | Scale reads clearly fewer / as expected / clearly more; observed and expected counts in the summary, tooltip and table; bits only under "How to read" |
| Income curves nearly coincide | The response view plots the gap, labels the largest one and states medians and 90th percentiles in words |
| Faded tracts looked like light orange or purple | Grey with a cross, checked with colour-vision simulations (`docs/accessibility.md`, `docs/figures/accessibility_map.png`) |
| Alternatives to surprise maps | Compared in `docs/related_work.md`, with measured limits of our surprise values |

## Changes after feedback on the abstract

| Question | Change |
|---|---|
| Where proxies do not exist, what is substituted? Is the proxy's representativeness disclosed? | Nothing is substituted silently: each problem's notes say what stands in for need (heat: HPD violations, with the 90.5% vs 25.5% overlap check; street: street length; the rest: none). `docs/stand-ins.md` lists every stand-in with its reliability |
| Effects of language, income and complaint type against a median | New tab **Who files more?**: the median tract in each third (income, or limited-English households) divided by the typical tract, for all six problems, with order-statistic intervals, thirds marked by shape as well as colour |
| A confidence interval on the grouping itself | The tab states the typical ACS margin of error, the share of tracts that change third when estimates are redrawn within it (22% for income, 24% for language) and the range of the highest-to-lowest ratio |

## Statistics
Empirical-Bayes Poisson-Gamma model per tract; surprise = KL(posterior || prior) in bits signed by direction (`src/stats.py`, unit-tested). Expected counts come from population share (propensity, burden) or from the share of violations (complaints vs violations). The Gamma shape is estimated by method of moments.

## Data cleaning (all counted in `data/processed/quality_report.json`)
* 2019 lives in a different NYC Open Data dataset (76ig-c548) than 2020+ (erm2-nwe9); both are downloaded.
* **Default-location artifact:** about 13% of residential-noise requests (266k) are pinned to four adjacent coordinates in the north Bronx (>5,000 requests per year at one point). They are removed (rule in `drop_default_location_hotspots`, tested); no other type triggers it.
* Street-condition requests without coordinates rise from 6% (2019) to 29% (2024); the dashboard states this under Notes and caveats because it understates trends.
* Response time = closed - created, kept if 0 <= t <= 365 days, floored at 1 minute. Agencies close requests differently (rodent median response is ~0 days: many requests carry a closed date at or near creation), so comparisons are within one complaint type.
* Tracts below 500 residents (parks, airports) are not mapped; 20 mapped tracts without a reported median income are excluded from income terciles only.
