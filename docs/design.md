# Design notes: encodings, decisions, and deviations from the abstract sketch

## Channel table (what is on screen)

| Variable | Type | Mark | Channel | Why |
|---|---|---|---|---|
| Tract rate / surprise / response ratio | quantitative, with a meaningful midpoint | filled polygon | **diverging PuOr** hue + lightness (purple < expected < orange) | midpoint = "as expected" / city median; colour bar carries text labels |
| Tract count or rate (absolute) | quantitative, no midpoint | polygon | **sequential Purples** lightness | no false midpoint; order survives greyscale |
| Certainty (expected events / closed requests) | derived | polygon | **opacity** (3 classes: 0.35 / 0.65 / 1.0) | uncertainty is quiet, not loud; noisy tracts do not look authoritative |
| Selection | state | outline + dimming | dark outline on selected, others at 28% opacity | enclosure; no extra hue |
| Daily requests | quantitative | heatmap cell (year x week x weekday) | sequential lightness, shared scale across years | calendar pattern (heat season, COVID dip) |
| Monthly rate per 100k, six types | quantitative over time | line | position, **identical y axis in all six panels** | fair comparison between types; selection (black) vs city (grey dotted) |
| Response time | quantitative, heavy-tailed | ECDF line | position on log x; income tercile by line dash + lightness | ECDFs show the whole distribution, so gaps in median **and** 90th percentile are visible |
| Complaint type, years, borough, layer, encoding | controls | dropdown, slider, radio | text | filter bar on top (Shneiderman: filter first) |

## Decisions that differ from the abstract sketch
1. **Income tiers in view D use blues, not PuOr.** The map's purple/orange already means "fewer/more than expected"; reusing it for "lower/higher income" would mix two meanings on one hue. Tiers are lightness-ordered blues with dash style (all >= 3:1 contrast on white).
2. **Five agencies, not six.** Illegal parking and residential noise are both NYPD. DSNY types were dropped because 311 renamed them in 2020 (see `src/config.py`), which would create a false break in 2019-2024.
3. **Burden and the complaints-vs-violations layer exist for heat and hot water only.** HPD violations are the only inspection record available for these six types; the other types show a clear "not available" message on the map instead of an empty layer.
4. **Fourth layer "Complaints vs violations"** was added next to Propensity / Burden / Response. It shows where complaints lead to a confirmed violation more or less often than average.
   The violations are **not an independent measure of need**: 90.5% of heat and hot-water violations (2019-2024) had a 311 heat request at the same tax lot in the 14 days up to the inspection, against 25.5% in the same window a year earlier (`python -m src.check_need_proxy`). A building whose tenants never call is unlikely to be inspected, so no layer here can measure silent under-reporting.
5. **Selection by centroid points.** Plotly cannot box-select filled polygons reliably, so invisible centroid markers carry the box / lasso / click selection; selected tracts are outlined and the rest dimmed.
6. **Default view is Street condition**, the type with the strongest per-resident rise with income. It is also the clearest lesson about denominators (decision 7).
7. **Street conditions get a second denominator.** Per resident, the highest-income third of tracts files 2.04x as many street-condition requests as the lowest third; per km of street the figure is 1.15x, because those tracts have 1.77x as much street per resident. The insight panel states both for the borough in view (`data/processed/findings.json` has each borough). The map itself keeps the per-resident encoding so the six types stay comparable.
8. **Neighbourhoods can be selected by name.** The map has no street or place labels, so a searchable list of neighbourhoods (NTAs, filtered by the borough control) selects their tracts exactly like a brush. It is also the way to select without a pointer.

## Statistics
Empirical-Bayes Poisson-Gamma model per tract; surprise = KL(posterior || prior) in bits signed by direction (`src/stats.py`, unit-tested). Expected counts come from population share (propensity, burden) or from the share of violations (complaints vs violations). The Gamma shape is estimated by method of moments.

## Data cleaning (all counted in `data/processed/quality_report.json`)
* 2019 lives in a different NYC Open Data dataset (76ig-c548) than 2020+ (erm2-nwe9); both are downloaded.
* **Default-location artifact:** about 13% of residential-noise requests (266k) are pinned to four adjacent coordinates in the north Bronx (>5,000 requests per year at one point). They are removed (rule in `drop_default_location_hotspots`, tested); no other type triggers it.
* Street-condition requests without coordinates rise from 6% (2019) to 29% (2024); the dashboard states this in the insight panel because it understates trends.
* Response time = closed - created, kept if 0 <= t <= 365 days, floored at 1 minute. Agencies close requests differently (rodent median response is ~0 days: many requests carry a closed date at or near creation), so comparisons are within one complaint type.
* Tracts below 500 residents (parks, airports) are not mapped; 20 mapped tracts without a reported median income are excluded from income terciles only.
