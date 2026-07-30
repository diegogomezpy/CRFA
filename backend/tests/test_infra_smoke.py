"""Smoke tests: the package imports cleanly and the DB layer is wired up.

These prove the project scaffolding (packaging, imports, schema) works before
the data-scraping steps begin. Table-level schema/roundtrip coverage lives in
scripts/test_roundtrip.py (the Step 1 deliverable).
"""

import importlib

import pytest

from crfa import config
from crfa.db import TABLES
from crfa.ingestion.pipeline import ALL_SOURCES


def test_core_packages_import():
    for name in ["crfa", "crfa.db", "crfa.config",
                 "crfa.ingestion", "crfa.pricing", "crfa.api"]:
        assert importlib.import_module(name) is not None


@pytest.mark.parametrize("dep", ["pandas", "numpy", "scipy", "openpyxl",
                                 "playwright", "fastapi"])
def test_runtime_dependencies_importable(dep):
    assert importlib.import_module(dep) is not None


def test_config_matches_schema_tables():
    # Every ingestion curve_type maps to a real concept; the six storage tables
    # from the schema are all present.
    expected_tables = {
        "sovereign_pyg_zero", "fx_forward", "sovereign_usd_zero",
        "corporate_curves", "cda_rates", "irm_auctions", "curve_metadata",
    }
    assert set(TABLES) == expected_tables
    assert config.STALENESS_THRESHOLD_DAYS == 45


def test_pipeline_derives_usd_after_its_inputs():
    """The USD sovereign curve is derived via CIP, so it must run after the PYG
    zero and FX forward curves it is built from."""
    order = list(ALL_SOURCES)
    assert order.index("sovereign_usd_zero") > order.index("sovereign_pyg_zero")
    assert order.index("sovereign_usd_zero") > order.index("fx_forward")


def test_fresh_db_has_all_tables(db_conn):
    rows = db_conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' "
        "AND name NOT LIKE 'sqlite_%'"
    ).fetchall()
    names = {r["name"] for r in rows}
    assert set(TABLES).issubset(names)
