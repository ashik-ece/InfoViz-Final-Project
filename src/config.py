"""Shared constants for the 311 Equity Lens pipeline and dashboard."""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw"
PROCESSED = ROOT / "data" / "processed"

YEARS = list(range(2019, 2025))          # 2019-2024 inclusive

# Six complaint types handled by five agencies (key = exact 311 `complaint_type`).
# Names are identical in the 2010-2019 and 2020-present datasets (DSNY types were renamed in 2020, so they are excluded).
COMPLAINT_TYPES = {
    "Noise - Residential": {"short": "Residential noise", "agency": "NYPD"},
    "HEAT/HOT WATER":      {"short": "Heat / hot water",  "agency": "HPD"},
    "Illegal Parking":     {"short": "Illegal parking",   "agency": "NYPD"},
    "Street Condition":    {"short": "Street condition",  "agency": "DOT"},
    "Rodent":              {"short": "Rodents",           "agency": "DOHMH"},
    "Water System":        {"short": "Water system",      "agency": "DEP"},
}

BOROUGHS = {"005": "Bronx", "047": "Brooklyn", "061": "Manhattan", "081": "Queens", "085": "Staten Island"}

# Quality filters applied when computing response times (documented in the report).
MAX_RESPONSE_DAYS = 365      # drop obviously stale closures
MIN_POPULATION = 500         # tracts below this are not mapped (parks, airports, institutions)
