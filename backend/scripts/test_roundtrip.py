"""Step 1 validation: schema shape + insert/read roundtrip for every table.

Runs against a throwaway temp database so it never touches crfa.db. Exits 0 on
success, 1 on the first failure, printing a per-check report.

Usage:
    python scripts/test_roundtrip.py
"""

import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from crfa.db import TABLES, get_connection, init_db  # noqa: E402

# Expected (column_name, declared_type) in definition order, per data/schema.md.
EXPECTED_COLUMNS: dict[str, list[tuple[str, str]]] = {
    "sovereign_pyg_zero": [
        ("as_of_date", "DATE"), ("plazo_days", "INTEGER"), ("yield_pct", "REAL"),
    ],
    "fx_forward": [
        ("as_of_date", "DATE"), ("plazo_days", "INTEGER"),
        ("cotizacion_pygusd", "REAL"),
    ],
    "sovereign_usd_zero": [
        ("as_of_date", "DATE"), ("plazo_days", "INTEGER"), ("yield_pct", "REAL"),
    ],
    "corporate_curves": [
        ("as_of_date", "DATE"), ("currency", "TEXT"), ("rating", "TEXT"),
        ("tenor_years", "REAL"), ("zero_rate_pct", "REAL"),
    ],
    "cda_rates": [
        ("as_of_date", "DATE"), ("currency", "TEXT"),
        ("institution_type", "TEXT"), ("tenor_days", "INTEGER"),
        ("rate_nominal_pct", "REAL"),
    ],
    "irm_auctions": [
        ("auction_date", "DATE"), ("plazo_days", "INTEGER"),
        ("monto_maximo", "INTEGER"), ("monto_ofertado", "INTEGER"),
        ("monto_asignado", "INTEGER"), ("tasa_adjudicacion_pct", "REAL"),
    ],
    "curve_metadata": [
        ("id", "INTEGER"), ("as_of_date", "DATE"), ("curve_type", "TEXT"),
        ("source_url", "TEXT"), ("ingestion_timestamp", "DATETIME"),
        ("row_count", "INTEGER"), ("status", "TEXT"), ("notes", "TEXT"),
    ],
}

# One sample row per table. curve_metadata omits id (autoincrement).
SAMPLE_ROWS: dict[str, dict] = {
    "sovereign_pyg_zero": {
        "as_of_date": "2026-06-26", "plazo_days": 365, "yield_pct": 5.36,
    },
    "fx_forward": {
        "as_of_date": "2026-06-26", "plazo_days": 365,
        "cotizacion_pygusd": 6082.35,
    },
    "sovereign_usd_zero": {
        "as_of_date": "2026-06-26", "plazo_days": 365, "yield_pct": 6.42,
    },
    "corporate_curves": {
        "as_of_date": "2026-06-01", "currency": "PYG", "rating": "AAA",
        "tenor_years": 3.0, "zero_rate_pct": 8.87,
    },
    "cda_rates": {
        "as_of_date": "2026-06-01", "currency": "PYG",
        "institution_type": "banco", "tenor_days": 180, "rate_nominal_pct": 8.66,
    },
    "irm_auctions": {
        "auction_date": "2023-01-25", "plazo_days": 364, "monto_maximo": None,
        "monto_ofertado": 400000000000, "monto_asignado": 400000000000,
        "tasa_adjudicacion_pct": 9.38,
    },
    "curve_metadata": {
        "as_of_date": "2026-06-26", "curve_type": "sovereign_pyg_zero",
        "source_url": "https://www.bcp.gov.py/webapps/web/cupon/curva/semanal",
        "ingestion_timestamp": "2026-07-01T09:23:11", "row_count": 3650,
        "status": "SUCCESS", "notes": None,
    },
}


class CheckFailure(Exception):
    pass


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise CheckFailure(message)


def check_schema(conn) -> None:
    """Verify every table exists with the exact columns, types, and PK."""
    for table, expected in EXPECTED_COLUMNS.items():
        info = conn.execute(f"PRAGMA table_info({table});").fetchall()
        _require(bool(info), f"{table}: table not created")

        actual = [(r["name"], r["type"]) for r in info]
        _require(
            actual == expected,
            f"{table}: columns/types mismatch\n    expected {expected}\n    got      {actual}",
        )

        # pk field is 1-based position within the primary key, 0 if not part of it.
        pk_cols = tuple(r["name"] for r in sorted(info, key=lambda r: r["pk"]) if r["pk"])
        _require(
            pk_cols == TABLES[table],
            f"{table}: primary key mismatch — expected {TABLES[table]}, got {pk_cols}",
        )
        print(f"  [ok] {table}: {len(expected)} columns, PK {TABLES[table]}")


def _insert(conn, table: str, row: dict):
    cols = ", ".join(row)
    placeholders = ", ".join(f":{c}" for c in row)
    return conn.execute(
        f"INSERT INTO {table} ({cols}) VALUES ({placeholders})", row
    )


def check_roundtrip(conn) -> None:
    """Insert one row per table, read it back, and assert field-for-field equality."""
    for table, row in SAMPLE_ROWS.items():
        cur = _insert(conn, table, row)

        if table == "curve_metadata":
            new_id = cur.lastrowid
            _require(new_id is not None and new_id > 0,
                     "curve_metadata: AUTOINCREMENT id was not assigned")
            fetched = conn.execute(
                "SELECT * FROM curve_metadata WHERE id = ?", (new_id,)
            ).fetchone()
        else:
            pk = TABLES[table]
            where = " AND ".join(f"{c} = :{c}" for c in pk)
            fetched = conn.execute(
                f"SELECT * FROM {table} WHERE {where}", row
            ).fetchone()

        _require(fetched is not None, f"{table}: inserted row could not be read back")
        for col, expected_val in row.items():
            _require(
                fetched[col] == expected_val,
                f"{table}.{col}: read back {fetched[col]!r}, expected {expected_val!r}",
            )
        print(f"  [ok] {table}: insert + read roundtrip matches")


def check_nullable_and_idempotency(conn) -> None:
    """cda_rates.rate_nominal_pct accepts NULL; init_db is safe to re-run."""
    null_row = {
        "as_of_date": "2026-06-01", "currency": "USD",
        "institution_type": "financiera", "tenor_days": 90,
        "rate_nominal_pct": None,
    }
    _insert(conn, "cda_rates", null_row)
    fetched = conn.execute(
        "SELECT rate_nominal_pct FROM cda_rates WHERE as_of_date=:as_of_date "
        "AND currency=:currency AND institution_type=:institution_type "
        "AND tenor_days=:tenor_days",
        null_row,
    ).fetchone()
    _require(fetched["rate_nominal_pct"] is None,
             "cda_rates: NULL rate_nominal_pct not stored/read as NULL")
    print("  [ok] cda_rates: NULL rate_nominal_pct handled")


def main() -> int:
    with tempfile.TemporaryDirectory() as tmp:
        db_path = Path(tmp) / "crfa_test.db"
        init_db(db_path)
        init_db(db_path)  # second call must not error (idempotent)

        with get_connection(db_path) as conn:
            try:
                print("Schema checks:")
                check_schema(conn)
                print("Roundtrip checks:")
                check_roundtrip(conn)
                print("Edge-case checks:")
                check_nullable_and_idempotency(conn)
            except CheckFailure as exc:
                print(f"\nFAIL: {exc}", file=sys.stderr)
                return 1

    print("\nAll Step 1 checks passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
