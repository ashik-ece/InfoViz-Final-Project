# User study protocol

## Question
On "per resident" questions about 311 requests, how do the three map encodings of the dashboard (raw count, rate per
100k residents, Bayesian surprise) compare in error rate and time? Separately: how usable is the dashboard (SUS)?

**Expectations written before data collection**
1. Rate and surprise maps give fewer errors than the raw count map, mostly on questions where raw counts mislead.
2. No firm prediction between rate and surprise. Surprise weighs a difference by how much evidence there is, so the
   ordering of two areas by surprise need not match their ordering by rate.

## Design
* Within subjects: every participant uses all three encodings, each with a different set of questions
  (A street condition, B illegal parking, C water system; 2019 to 2024).
* Six questions per set: four two-area comparisons, one "more or fewer than the city", one "highest of four".
  In every set, raw counts point to the right answer in three questions and mislead in three.
* Encoding order and the pairing of encoding with question set are counterbalanced by participant number.
  Use **6 or 12 participants** so that every order occurs equally often.
* Areas are neighbourhoods drawn by a seeded random choice among all that satisfy a rule on the data alone
  (see `study/build.py`). Names are hidden. Maps have no tooltips, because the tooltip states the numbers and would
  make the three encodings equivalent.
* Measures: error rate ("Can't tell" counts as an error and is also reported alone), time from the map appearing to the
  answer, success and time on three dashboard tasks, and the System Usability Scale.

## Running it
1. Study page: <https://ashik-ece.github.io/InfoViz-Final-Project/study/?p=1> (change the number for each person).
   Locally: `make serve-site`, then <http://127.0.0.1:8765/study/?p=1>.
2. **Pilot first** with one person who will not be counted. Check that the instructions are clear, then discard that file.
3. Give each participant their own number (1, 2, 3, …). Do not take part yourself, and do not explain the maps
   beyond what the page says.
4. Laptop or desktop only. About 15 minutes.
5. At the end the participant downloads `pNN.csv` and sends it to you. Put the files in `study/results/`
   (git ignores that folder; raw responses are not published).
6. Run `python -m study.analyze` (or `make study-results`). It writes `summary.md` and `study_results.png` there. Add `--tex FILE` to also get the tables and figure as a LaTeX fragment.

## Invitation message
> I'm testing maps for a course project and would value 15 minutes of your time on a laptop. It is anonymous and you can
> stop whenever you like. Link: (your link with their number). At the end, please send me the small file it gives you.

## Limits to state in the report
Small convenience sample, so tests are exploratory. Unsupervised if done remotely. Static maps isolate the encoding and
do not measure the benefit of tooltips or linked views. The dashboard tasks and SUS come after the map questions, so
participants are already familiar with the colour scales.
