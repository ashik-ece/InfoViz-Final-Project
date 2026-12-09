# What stands in for what, and how far to trust it

A 311 request is evidence that someone reported a problem. The dashboard compares places with measures that stand in for
things it cannot observe. This page lists each stand-in, what it replaces, how reliable it is (with the numbers the
dashboard itself shows), and what happens where no stand-in exists. Numbers are from `data/processed/findings.json`
and `data/processed/need_proxy_check.json`, 2019–2024.

## When there is no independent measure of need

Only heat and hot water have one candidate (HPD violations). For the other five problems nothing is substituted:

| Problem | Stand-in for need | What the dashboard does |
|---|---|---|
| Heat / hot water | HPD violations, confirmed by an inspector | Shows them as a layer, and says they are not independent: 90.5% follow a 311 heat request at the same lot within 14 days, against 25.5% in the same window a year earlier |
| Street condition | none; street length as a second denominator | Reports requests per resident and per km of street (2.04× against 1.15× between income thirds) |
| Residential noise, illegal parking, rodents, water system | none | The map compares requests with residents only. The notes say it cannot tell conditions from reporting, and the violation layers say they are unavailable for this problem |

The rule is to say so rather than to substitute a weaker measure silently. The same note is the first thing under
*Notes and caveats* for each problem (`src/insights.py::stand_in_note`).

## The stand-ins that are used

| Stand-in | Stands in for | Source | How far to trust it | What the dashboard shows |
|---|---|---|---|---|
| Residents of a tract | the number of people who could report, and the base for "expected" | ACS 2024 5-year population | Counts people at home, not those who work or travel there (weak for street, parking and water) | "Expected" is always labelled as in proportion to residents; limits section of the report |
| Median household income, in thirds of tracts | the advantage of an area | ACS B19013 | Typical margin of error (90%) is 28% of the estimate; about 22% of tracts change third in a redraw within the margins | The "Who files more?" tab states both and gives the highest-to-lowest ratio as published and across 300 redraws |
| Share of households with limited English, in thirds of tracts | language barriers to reporting (Kontokosta et al.) | ACS B16002 | Typical margin of error is 8.4 percentage points on a median share of 10.9%; about 24% of tracts change third | Same line on the tab |
| HPD violations | conditions confirmed by an inspector | HPD | Mostly follow complaints (above); 99.6% could be placed in a tract | A layer, with the caveat in words |
| Street length | the amount of street that can be damaged | NYC Centerline | Ignores traffic and pavement age | Second denominator in the summary |
| Closed date minus created date | how long the city took | 311 | "Closed" is an administrative event; agencies differ | Compared within one problem only; stated on the tab |

## How the intervals are made

* **Group against the median** (`src/groups.py`). Each tract's rate is requests per 100,000 residents a year. A group's
  value is the median tract rate in that third divided by the median tract rate of all tracts in view, so 1× is the
  typical tract. The bar is the distribution-free 95% interval of a median from order statistics (ranks
  n/2 ± 1.96·√n/2), which needs no model and is repeated in JavaScript (`site/js/stats.js`) and tested against Python.
  It reflects which tracts happen to be in the group, not errors in the survey.
* **Survey error in the groups** (`grouping_uncertainty`). Every tract's income (or limited-English share) is redrawn
  from a normal distribution whose spread is its published 90% margin of error divided by 1.645, the thirds are rebuilt,
  and the highest-to-lowest ratio is recomputed, 300 times with a fixed seed. The summary reports the share of tracts
  that change third and the range of the ratio including the published value. Redrawing adds noise to estimates that are
  already noisy, so the redraws pull ratios toward 1; read the range as sensitivity, not as a confidence interval for the
  true value.
* **Overlap between groupings.** Income and limited-English share have a rank correlation of −0.54 across tracts, so
  neither can be read as the reason for a difference.

## Limits that remain

* Margins of error for residents are not used; the population denominator is treated as exact.
* Tracts without an income (20 mapped) or without households (3) are left out of that grouping only.
* The language measure describes households, not the language of the person who calls 311.
* Nothing here measures how representative a stand-in is of the unreported problem itself; that needs data such as
  repeated reports of one incident (Liu et al.), which this project does not have.
