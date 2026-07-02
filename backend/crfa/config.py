"""Central configuration for the CRFA backend.

Single source of truth for data-source URLs, expected row counts, the ingestion
order, and shared thresholds. Values here are drawn directly from the docs
(data/sources.md, data/ingestion.md, decisions.md) so the scrapers and
validators in later steps reference constants instead of hardcoding literals.
"""

from __future__ import annotations

import os
from pathlib import Path

from crfa.db.database import DEFAULT_DB_PATH

# --- Paths ------------------------------------------------------------------

# Override with CRFA_DB_PATH for tests or alternate deployments.
DB_PATH: Path = Path(os.environ.get("CRFA_DB_PATH", str(DEFAULT_DB_PATH)))

# --- API --------------------------------------------------------------------

API_BASE_PATH = "/api"
API_HOST = os.environ.get("CRFA_API_HOST", "127.0.0.1")
API_PORT = int(os.environ.get("CRFA_API_PORT", "8000"))

# --- Data source URLs (data/sources.md) -------------------------------------

SOURCE_URLS: dict[str, str] = {
    "sovereign_pyg_zero": "https://www.bcp.gov.py/webapps/web/cupon/curva/semanal",
    "fx_forward": "https://www.bcp.gov.py/webapps/web/forward/curva/diaria",
    # PYG and USD corporate NSS curves share one page, separate download buttons.
    "corporate": "https://www.bcp.gov.py/web/institucional/curvas-siv-bonos-corporativos",
    "cda": "https://www.bcp.gov.py/web/institucional/curva-de-dep%C3%B3sitos-cda",
}

# --- Ingestion order (data/ingestion.md) ------------------------------------
# USD sovereign is derived and must run after PYG zero + FX forward.
INGESTION_ORDER: tuple[str, ...] = (
    "sovereign_pyg_zero",
    "fx_forward",
    "sovereign_usd_zero",
    "corporate_pyg",
    "corporate_usd",
    "cda",
)

# curve_type values written to curve_metadata.status audit rows.
CURVE_TYPES: tuple[str, ...] = INGESTION_ORDER

# --- Curve coverage / validation constants (data/ingestion.md) --------------

EXPECTED_ROWS = {
    "sovereign_pyg_zero": 3650,   # 1..3650 days
    "fx_forward": 1095,           # 1..1095 days
    "sovereign_usd_zero": 1095,   # derived, bounded by FX forward
    "corporate_per_rating": 39,   # 0.5..10.0y quarterly, per rating per currency
}

# Ratings actually priced in Phase 1 (sub-BBB/unrated deferred — see decisions.md).
RATINGS_IN_SCOPE: tuple[str, ...] = ("AAA", "AA", "A", "BBB")
# USD corporate curves exclude AAA (sparse USD AAA transaction data).
USD_RATINGS_EXPECTED: tuple[str, ...] = ("AA", "A", "BBB")

CURRENCIES: tuple[str, ...] = ("PYG", "USD")
INSTITUTION_TYPES: tuple[str, ...] = ("banco", "financiera")

# --- Thresholds -------------------------------------------------------------

# Curves older than this trigger the staleness warning badge (decisions.md).
STALENESS_THRESHOLD_DAYS = 45

# Covered-interest-parity USD sovereign derivation is bounded to 3y by the FX
# forward curve; beyond this, proxy from the USD AA corporate curve.
USD_CIP_MAX_TENOR_YEARS = 3.0
