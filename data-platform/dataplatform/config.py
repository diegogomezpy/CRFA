"""Central configuration for the BCP data platform.

Single source of truth for data-source URLs, expected row counts, and the small
set of dimension constants the scrapers and serving API reference. The platform
acquires, cleans, and serves the observed source data only — it does not derive
or impute curves, so no derived-curve constants live here.
"""

from __future__ import annotations

import os
from pathlib import Path

from dataplatform.db.database import DEFAULT_DB_PATH

# --- Paths ------------------------------------------------------------------

# Override with DATAPLATFORM_DB_PATH for tests or alternate deployments.
DB_PATH: Path = Path(os.environ.get("DATAPLATFORM_DB_PATH", str(DEFAULT_DB_PATH)))

# --- Data source URLs -------------------------------------------------------

SOURCE_URLS: dict[str, str] = {
    "sovereign_pyg_zero": "https://www.bcp.gov.py/webapps/web/cupon/curva/semanal",
    "fx_forward": "https://www.bcp.gov.py/webapps/web/forward/curva/diaria",
    # PYG and USD corporate NSS curves share one page, separate download buttons.
    "corporate": "https://www.bcp.gov.py/web/institucional/curvas-siv-bonos-corporativos",
    "cda": "https://www.bcp.gov.py/web/institucional/curva-de-dep%C3%B3sitos-cda",
}

# --- Curve coverage / validation constants ----------------------------------

EXPECTED_ROWS = {
    "sovereign_pyg_zero": 3650,   # 1..3650 days
    "fx_forward": 1095,           # 1..1095 days
    "corporate_per_rating": 39,   # 0.5..10.0y quarterly, per rating per currency
}

# Ratings covered by the corporate curves (sub-BBB / unrated out of scope).
RATINGS_IN_SCOPE: tuple[str, ...] = ("AAA", "AA", "A", "BBB")

CURRENCIES: tuple[str, ...] = ("PYG", "USD")
INSTITUTION_TYPES: tuple[str, ...] = ("banco", "financiera")
