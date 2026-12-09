# Related work

Four bodies of work shape this project: what 311 requests measure, how fairly cities answer them, how to map rates
without being fooled by sample size, and how to design linked views. Numbers in brackets refer to the list at the end.

## 1. What a 311 request measures

311 data is attractive because it is large, continuous and geocoded. O'Brien, Sampson and Winship [1] built measures of
physical disorder from Boston's 311 records and validated them against neighbourhood audits, which shows that the data
can carry a real signal about conditions. The difficulty is that a request needs both a problem and a person who
reports it. Minkoff [2] models New York tract-level contact volume as a joint product of neighbourhood condition and
residents' propensity to contact government. White and Trump [3] show that 311 call rates do not behave like other
measures of civic engagement, and recommend reading them as demand for services rather than as engagement.

Two studies try to separate reporting from need. Kontokosta, Hong and Korsberg [4] predict heating and hot-water
violations from building and census data, compare the prediction with complaint volume, and find that
under-reporting neighbourhoods tend to have more limited-English speakers, higher unemployment and larger minority
populations. Liu, Bhandaram and Garg [5] avoid external ground truth: they use repeated reports of the same incident
to estimate how quickly an incident gets reported, and find that reporting rates in New York rise with density,
education, income and the share of White residents.

**What we take, and what we do not.** These papers are why this tool never treats a request count as a measure of
need. They also set a bar that the dashboard does not reach: it does not estimate reporting propensity. It shows
requests relative to residents, and for heat and hot water it shows requests relative to HPD violations. We tested
whether violations could stand in for need and found that they cannot be treated as independent: 90.5% of heat and
hot-water violations in 2019-2024 followed a 311 heat request at the same tax lot within 14 days (25.5% in the same
window one year earlier; `src/check_need_proxy.py`). Kontokosta et al. face a related issue, since their model learns
from recorded violations. The duplicate-report method of [5] is the stronger route and is left as future work.

We also found that the choice of denominator can create an apparent reporting gap. Street-condition requests per
resident are 2.04 times higher in the highest-income third of tracts than in the lowest, but only 1.15 times higher
per kilometre of street (`src/findings.py`).

## 2. Response equity

Hamel and Holliday [6] study about 42 million requests from 13 large cities. Whiter and richer neighbourhoods are
answered faster on average, but the authors find no evidence that cities answer the same type of request faster there,
and suggest that the mix of request types may explain the average gap. This argues for comparing response times only
within one complaint type, which is how the dashboard is built. Our New York results agree: within each of the six
types, median time to close differs by at most about four hours between income thirds. The comparison is limited because agencies define
"closed" differently.

## 3. Mapping rates without being fooled

Gelman and Price [7] show that maps of regional estimates produce spurious spatial patterns driven by sample size:
areas with little data are the most likely to look extreme. Disease mapping answers this with shrinkage. Clayton and
Kaldor [8] model observed counts as Poisson with a Gamma-distributed relative risk and estimate the prior from the
data, pulling unstable areas toward the overall mean.

Bayesian surprise, introduced by Itti and Baldi [9] as the change from prior to posterior belief, was brought to
thematic maps by Correll and Heer [10]. Their surprise maps weigh each region by how much it changes belief across a
set of competing models, including a base-rate model and one that accounts for sampling variance, so that large
populations and small samples no longer dominate the picture.

**Our variant is simpler.** We compute the Kullback-Leibler divergence between the posterior and prior of each tract's
rate ratio under the model of [8], signed by direction. It is not the model-space formulation of [10]: it has one null
model (requests in proportion to residents) and no model comparison. It buys a value that can be computed per tract, in
the browser, for any filter, and reported next to a rate ratio and a 95% interval.

Evidence that surprise maps help readers is mixed. Ndlovu, Shrestha and Harrison [11] tested choropleths, surprise
maps and value-suppressing palettes with 300 crowd participants. Surprise maps led people to significantly more
populous areas, and value-suppressing palettes did as well as or better than choropleths when people had to pick high
rates. That result is the reason our user study measures error on rate questions across raw, rate and surprise maps
instead of assuming that surprise is better. In our data the two normalised maps largely agree on hot spots: the 100
highest tracts by rate and by surprise share 84 to 94 tracts depending on the complaint type, while the 100 highest by
raw count share only 35 to 58 with the rate list.

### Alternatives to surprise maps, and what each gives up

| Approach | What it shows | Main limitation for this task |
|---|---|---|
| Rate choropleth | events per resident | small areas swing to the extremes [7] |
| Shrunken rate or relative-risk map [8, 22] | a stabilised rate in familiar units | hides real extremes in small areas; evidence is invisible without a second encoding |
| Probability map [23] | how unlikely a count is if the area were average | says nothing about the size of a difference; large populations dominate |
| Funnel plot [24] | each rate against its population, with control limits | the clearest view of evidence, but loses geography |
| Value-suppressing palette [13] | value and uncertainty in one colour | fewer readable values and a two-dimensional legend to learn |
| Cartogram [25] | areas resized by population | distorts the shapes readers use to find their neighbourhood |
| Local clustering, e.g. LISA [26] | clusters of similar neighbouring areas | depends on how neighbours are defined; many tests at once |
| Spatial Bayesian model [27] | rates smoothed over neighbours | can blur real boundaries; too slow to refit on every filter in a browser |

The surprise map has limits of its own, and our data show them. Surprise mixes the size of a difference with the
amount of evidence for it, so it is not a rate: across the six types the rank correlation between surprise and rate is
0.56 to 0.93, and the strength of surprise rises with a tract's expected count (rank correlation 0.39 to 0.72;
`count_versus_population` in `data/processed/findings.json`). Two tracts with the same colour can therefore have quite
different rates; and in all six types the 100 tracts with the highest surprise are more populous than the 100 with the
highest rate, the pull that [11] observed in readers. It also depends on the chosen expectation (residents, not streets or buildings), ignores neighbouring
tracts, and is measured in bits, which mean nothing to most readers. The dashboard answers only the last of these: it
labels the scale in words, prints observed and expected counts, and keeps the rate and raw-count maps one click away.

## 4. Showing uncertainty

MacEachren et al. [12] found that visual variables differ in how intuitively people read them as uncertainty, so the
choice of channel matters. Correll, Moritz and Heer [13] propose value-suppressing uncertainty palettes, which give
the colour scale fewer distinct values as uncertainty grows. We use the bluntest version of that idea: a tract with too
little data gets no value colour at all, only grey with a cross. An earlier version faded such tracts instead, but a
simulation of colour-vision deficiencies showed that faded colours land on other colours of the scale
(`docs/accessibility.md`). Above the threshold the exact interval is given in the tooltip and data table.

## 5. Design foundations

Position is read more accurately than colour [14], so quantities that need comparison (monthly rates, response-time
distributions) are drawn as positions and colour is kept for the map and calendar. The diverging and sequential schemes
come from ColorBrewer [15]. The page follows Shneiderman's overview, filter, details-on-demand order [16], and the
views are coordinated through brushing, as surveyed by Roberts [17]. The calendar layout follows the cluster and
calendar view of van Wijk and van Selow [18], without the clustering. Usability is measured with the System Usability
Scale [19].

## 6. Existing 311 tools

| Tool | Map shows | Adjusts for population | Flags small samples | Response time | Linked brushing | Income context |
|---|---|---|---|---|---|---|
| NYC311 Service Request Map [20] | individual requests by place, category and date | not stated | not stated | not stated | not stated | not stated |
| NYS Comptroller, NYC311 Monitoring Tool [21] | total requests per neighbourhood, with monthly trend and top-five table | no (map of totals) | none seen | none seen | none seen | none seen |
| This project | surprise, rate or count per census tract | yes | grey and cross; 95% interval | gap and curves by income third | yes | yes |

The entries for [20] come from its help page. Those for [21] describe the public neighbourhood view as seen on
8 December 2026. The official tools answer "what is being requested, where, lately". They are not designed to ask
whether the comparison between two places is fair.

## 7. The gap this project addresses

The research above explains why counts mislead, but mostly delivers its results as models and papers. The public
tools are interactive but show volume. This project combines the two in one linked view: population-adjusted and
shrunken maps with visible uncertainty, response-time distributions within a complaint type, and plain statements of
what each layer cannot show. It contributes no new statistical method.

## References

1. D. T. O'Brien, R. J. Sampson and C. Winship, "Ecometrics in the age of big data: Measuring and assessing 'broken windows' using large-scale administrative records," *Sociological Methodology*, vol. 45, pp. 101-147, 2015.
2. S. L. Minkoff, "NYC 311: A tract-level analysis of citizen-government contacting in New York City," *Urban Affairs Review*, vol. 52, no. 2, pp. 211-246, 2016.
3. A. White and K.-S. Trump, "The promises and pitfalls of 311 data," *Urban Affairs Review*, vol. 54, no. 4, pp. 794-823, 2018.
4. C. E. Kontokosta, B. Hong and K. Korsberg, "Equity in 311 reporting: Understanding socio-spatial differentials in the propensity to complain," arXiv:1710.02452, 2017.
5. Z. Liu, U. Bhandaram and N. Garg, "Quantifying spatial under-reporting disparities in resident crowdsourcing," *Nature Computational Science*, vol. 4, pp. 57-65, 2024.
6. B. T. Hamel and D. E. Holliday, "Unequal responsiveness in city service delivery: Evidence from 42 million 311 calls," *Quarterly Journal of Political Science*, vol. 19, no. 3, pp. 243-274, 2024.
7. A. Gelman and P. N. Price, "All maps of parameter estimates are misleading," *Statistics in Medicine*, vol. 18, pp. 3221-3234, 1999.
8. D. Clayton and J. Kaldor, "Empirical Bayes estimates of age-standardized relative risks for use in disease mapping," *Biometrics*, vol. 43, no. 3, pp. 671-681, 1987.
9. L. Itti and P. Baldi, "Bayesian surprise attracts human attention," *Vision Research*, vol. 49, no. 10, pp. 1295-1306, 2009.
10. M. Correll and J. Heer, "Surprise! Bayesian weighting for de-biasing thematic maps," *IEEE TVCG*, vol. 23, no. 1, pp. 651-660, 2017.
11. A. Ndlovu, H. Shrestha and L. Harrison, "Taken by surprise? Evaluating how Bayesian surprise and suppression influences peoples' takeaways in map visualizations," in *Proc. IEEE VIS*, 2023.
12. A. M. MacEachren, R. E. Roth, J. O'Brien, B. Li, D. Swingley and M. Gahegan, "Visual semiotics and uncertainty visualization: An empirical study," *IEEE TVCG*, vol. 18, no. 12, pp. 2496-2505, 2012.
13. M. Correll, D. Moritz and J. Heer, "Value-suppressing uncertainty palettes," in *Proc. ACM CHI*, 2018.
14. W. S. Cleveland and R. McGill, "Graphical perception: Theory, experimentation, and application to the development of graphical methods," *Journal of the American Statistical Association*, vol. 79, no. 387, pp. 531-554, 1984.
15. M. Harrower and C. A. Brewer, "ColorBrewer.org: An online tool for selecting colour schemes for maps," *The Cartographic Journal*, vol. 40, no. 1, pp. 27-37, 2003.
16. B. Shneiderman, "The eyes have it: A task by data type taxonomy for information visualizations," in *Proc. IEEE Symposium on Visual Languages*, pp. 336-343, 1996.
17. J. C. Roberts, "State of the art: Coordinated and multiple views in exploratory visualization," in *Proc. Coordinated and Multiple Views in Exploratory Visualization*, pp. 61-71, 2007.
18. J. J. van Wijk and E. R. van Selow, "Cluster and calendar based visualization of time series data," in *Proc. IEEE InfoVis*, pp. 4-9, 1999.
19. J. Brooke, "SUS: A 'quick and dirty' usability scale," in *Usability Evaluation in Industry*, P. W. Jordan et al., Eds. London: Taylor and Francis, 1996.
20. City of New York, "NYC311 Service Request Map" (help article KA-01361). https://portal.311.nyc.gov/article/?kanumber=KA-01361
21. Office of the New York State Comptroller, "NYC311 Monitoring Tool." https://www.osc.ny.gov/reports/osdc/nyc311-monitoring-tool
22. R. J. Marshall, "Mapping disease and mortality rates using empirical Bayes estimators," *Applied Statistics*, vol. 40, no. 2, pp. 283-294, 1991.
23. M. Choynowski, "Maps based on probabilities," *Journal of the American Statistical Association*, vol. 54, pp. 385-388, 1959.
24. D. J. Spiegelhalter, "Funnel plots for comparing institutional performance," *Statistics in Medicine*, vol. 24, no. 8, pp. 1185-1202, 2005.
25. M. T. Gastner and M. E. J. Newman, "Diffusion-based method for producing density-equalizing maps," *PNAS*, vol. 101, no. 20, pp. 7499-7504, 2004.
26. L. Anselin, "Local indicators of spatial association: LISA," *Geographical Analysis*, vol. 27, no. 2, pp. 93-115, 1995.
27. J. Besag, J. York and A. Mollié, "Bayesian image restoration, with two applications in spatial statistics," *Annals of the Institute of Statistical Mathematics*, vol. 43, pp. 1-20, 1991.
