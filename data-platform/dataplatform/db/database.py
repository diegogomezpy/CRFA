"""SQLite connection and schema initialization for the data platform database.

A single local SQLite file holds the observed source snapshots; migrate to a
server database (e.g. PostgreSQL) if usage grows.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

# Layout: <project>/dataplatform/db/database.py -> three parents up is the project
# folder. The DB lives at <project>/dataplatform.db by default.
_DB_DIR = Path(__file__).resolve().parent.parent.parent
DEFAULT_DB_PATH = _DB_DIR / "dataplatform.db"

_SCHEMA_PATH = Path(__file__).resolve().parent / "schema.sql"


def get_connection(db_path: str | Path = DEFAULT_DB_PATH) -> sqlite3.Connection:
    """Open a connection to the data platform database.

    Returns rows as ``sqlite3.Row`` so callers can access columns by name.
    Foreign keys are enabled for forward compatibility.

    ``check_same_thread=False``: under a threaded ASGI server (uvicorn), FastAPI
    may run a sync endpoint and its ``get_conn`` dependency on different anyio
    threadpool threads for the same request. Each request still gets its own
    connection (never shared across concurrent requests), so relaxing the thread
    check is safe and avoids intermittent "SQLite objects created in a thread can
    only be used in that same thread".
    """
    conn = sqlite3.connect(str(db_path), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def init_db(db_path: str | Path = DEFAULT_DB_PATH) -> Path:
    """Create the database file and all tables from schema.sql.

    Idempotent: schema.sql uses ``CREATE TABLE IF NOT EXISTS`` so re-running
    against an existing database leaves data untouched.
    """
    db_path = Path(db_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    schema_sql = _SCHEMA_PATH.read_text(encoding="utf-8")
    with get_connection(db_path) as conn:
        conn.executescript(schema_sql)
        conn.commit()
    return db_path


# Ordered table -> primary key columns, used by tests and ingestion validation.
TABLES: dict[str, tuple[str, ...]] = {
    "sovereign_pyg_zero": ("as_of_date", "plazo_days"),
    "fx_forward": ("as_of_date", "plazo_days"),
    "corporate_curves": ("as_of_date", "currency", "rating", "tenor_years"),
    "cda_rates": ("as_of_date", "currency", "institution_type", "tenor_days"),
    "irm_auctions": ("auction_date", "plazo_days"),
    "curve_metadata": ("id",),
}
