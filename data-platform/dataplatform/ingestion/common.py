"""Shared helpers for the ingestion layer: dates, idempotent writes, metadata."""

from __future__ import annotations

import sqlite3
from datetime import datetime


# --- Date conversions -------------------------------------------------------

def yyyymmdd_to_iso(s: str) -> str:
    """'20260626' -> '2026-06-26' (DATE storage format)."""
    return f"{s[0:4]}-{s[4:6]}-{s[6:8]}"


def dmy_to_iso(dmy: str) -> str:
    """'26/06/2026' -> '2026-06-26'."""
    d, m, y = dmy.split("/")
    return f"{y}-{m.zfill(2)}-{d.zfill(2)}"


# --- Idempotency helpers ----------------------------------------------------

def existing_as_of_dates(conn: sqlite3.Connection, table: str) -> set[str]:
    """Distinct as_of_date values already stored in ``table``."""
    rows = conn.execute(f"SELECT DISTINCT as_of_date FROM {table}").fetchall()
    return {r[0] for r in rows}


def count_rows_for_date(conn: sqlite3.Connection, table: str, as_of_date: str) -> int:
    return conn.execute(
        f"SELECT COUNT(*) FROM {table} WHERE as_of_date = ?", (as_of_date,)
    ).fetchone()[0]


def successful_as_of_dates(conn: sqlite3.Connection, curve_type: str) -> set[str]:
    """as_of_date values with a SUCCESS metadata row for ``curve_type``.

    Used for idempotency: completion is tracked by ingestion status rather than
    row count, because valid historical curves legitimately vary in length.
    """
    rows = conn.execute(
        "SELECT DISTINCT as_of_date FROM curve_metadata "
        "WHERE curve_type = ? AND status = 'SUCCESS'",
        (curve_type,),
    ).fetchall()
    return {r[0] for r in rows}


def write_snapshot(
    conn: sqlite3.Connection,
    table: str,
    columns: list[str],
    rows: list[tuple],
) -> int:
    """Insert a snapshot's rows idempotently and return the number newly written.

    Uses ``INSERT OR IGNORE`` against the table's primary key so re-running for a
    date that is already present creates no duplicates. Snapshots are only ever
    appended — existing rows are never overwritten (see decisions.md).
    """
    placeholders = ", ".join("?" * len(columns))
    col_list = ", ".join(columns)
    before = conn.total_changes
    conn.executemany(
        f"INSERT OR IGNORE INTO {table} ({col_list}) VALUES ({placeholders})", rows
    )
    conn.commit()
    return conn.total_changes - before


# --- Metadata audit log -----------------------------------------------------

def log_metadata(
    conn: sqlite3.Connection,
    *,
    as_of_date: str,
    curve_type: str,
    source_url: str | None,
    row_count: int | None,
    status: str,
    notes: str | None = None,
) -> None:
    """Append an audit row to curve_metadata. Status is SUCCESS/FAILED/VALIDATION_ERROR."""
    conn.execute(
        "INSERT INTO curve_metadata "
        "(as_of_date, curve_type, source_url, ingestion_timestamp, row_count, status, notes) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (
            as_of_date,
            curve_type,
            source_url,
            datetime.now().isoformat(timespec="seconds"),
            row_count,
            status,
            notes,
        ),
    )
    conn.commit()
