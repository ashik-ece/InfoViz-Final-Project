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
1. **Income tiers in view D use blues, not PuOr.** The map's purple/orange already means "fewer/more than expected"; reusing it for "lower/higher income" would imply under/over-reporting. Tiers are lightness-ordered blues with dash style (all >= 3:1 contrast on white).
2. **Five agencies, not six.** Illegal parking and residential noise are both NYPD. DSNY types were dropped because 311 renamed them in 2020 (see `src/config.py`), which would create a false break in 2019-2024.
3. **Burden / need gap exist for heat and hot water only.** HPD violations are the only independent need proxy available for these six types; the other types show a clear "not available" message on the map instead of an empty layer.
4. **Fourth layer "Need gap"** (complaints vs verified need) was added next to Propensity / Burden / Response because it is where reporting and need disagree directly.
5. **Selection by centroid points.** Plotly cannot box-select filled polygons reliably, so invisible centroid markers carry the box / lasso / click selection; selected tracts are outlined and the rest dimmed.
6. **Default view is Street condition**, the clearest case of reporting propensity diverging from population (reported far more per capita in higher-income tracts).

## Statistics
Empirical-Bayes Poisson-Gamma model per tract; surprise = KL(posterior || prior) in bits signed by direction (`src/stats.py`, unit-tested). Expected counts come from population share (propensity, burden) or from verified-need share (need gap). The Gamma shape is estimated by method of moments.

## Data cleaning (all counted in `data/processed/quality_report.json`)
* 2019 lives in a different NYC Open Data dataset (76ig-c548) than 2020+ (erm2-nwe9); both are downloaded.
* **Default-location artifact:** about 13% of residential-noise requests (266k) are pinned to four adjacent coordinates in the north Bronx (>5,000 requests per year at one point). They are removed (rule in `drop_default_location_hotspots`, tested); no other type triggers it.
* Street-condition requests without coordinates rise from 6% (2019) to 29% (2024); the dashboard states this in the insight panel because it understates trends.
* Response time = closed - created, kept if 0 <= t <= 365 days, floored at 1 minute. Agencies close requests differently (rodent median response is ~0 days: many requests carry a closed date at or near creation), so comparisons are within one complaint type.
* Tracts below 500 residents (parks, airports) are not mapped; 20 mapped tracts without a reported median income are excluded from income terciles only.
