# Convenience targets (plain python also works; see README)
PY ?= .venv/bin/python

.PHONY: setup data run test check
setup:
	uv venv --python 3.12 .venv && uv pip install --python $(PY) -r requirements-dev.txt

data:            # download (about 35 min, ~800 MB raw) and rebuild data/processed
	$(PY) -m src.fetch_tracts_acs
	$(PY) -m src.fetch_hpd
	$(PY) -m src.fetch_311
	$(PY) -m src.build_dataset

run:
	$(PY) app.py

test:
	$(PY) -m pytest -q

check:           # palette accessibility numbers + figure
	$(PY) check_accessibility.py
