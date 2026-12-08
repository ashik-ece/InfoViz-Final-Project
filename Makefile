# Convenience targets (plain python also works; see README)
PY ?= .venv/bin/python

.PHONY: setup data analysis run test check site serve-site study study-results
setup:
	uv venv --python 3.12 .venv && uv pip install --python $(PY) -r requirements-dev.txt

data:            # download (about 35 min, ~800 MB raw) and rebuild data/processed
	$(PY) -m src.fetch_tracts_acs
	$(PY) -m src.fetch_hpd
	$(PY) -m src.fetch_311
	$(PY) -m src.fetch_streets
	$(PY) -m src.build_dataset
	$(PY) -m src.export_static

analysis:        # violation-matching check (downloads once), quoted findings, result figures
	$(PY) -m src.check_need_proxy
	$(PY) -m src.findings
	$(PY) -m src.report_figures

run:
	$(PY) app.py

test:
	$(PY) -m pytest -q

check:           # palette accessibility numbers + figure
	$(PY) check_accessibility.py

site:            # re-export the aggregates behind the static GitHub Pages version (site/data/)
	$(PY) -m src.export_static

serve-site:      # preview the static version at http://127.0.0.1:8765
	$(PY) -m http.server 8765 --bind 127.0.0.1 --directory site

study:           # rebuild the user-study stimuli and answer key
	$(PY) -m study.build

study-results:   # score the result files in study/results/
	$(PY) -m study.analyze
