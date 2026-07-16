"""Ingest the BCP PYG sovereign zero coupon curve (build_order.md Step 2).

Source: https://www.bcp.gov.py/webapps/web/cupon/curva/semanal — a hidden
``#datatable`` with columns ``Plazo`` (days, 1..3650) and ``Tasa Interes``.

IMPORTANT unit note: the rendered table reports yields **already as nominal
annual percentages** (e.g. day 1 = 5.36, i.e. 5.36%). This contradicts
data/sources.md / data/ingestion.md, which describe the values as basis points
requiring a divide-by-100. The live data does not; values are stored as-is.
Verified 2026-07 against the live site (day 1 = 5.36%, day 3650 ≈ 11%).
"""

from __future__ import annotations

import sqlite3

from dataplatform import config
from dataplatform.ingestion.bcp_browser import BcpDatatableSession, yyyymmdd_to_dmy
from dataplatform.ingestion.common import (
    log_metadata,
    successful_as_of_dates,
    write_snapshot,
    yyyymmdd_to_iso,
)

CURVE_TYPE = "sovereign_pyg_zero"
TABLE = "sovereign_pyg_zero"
URL = config.SOURCE_URLS["sovereign_pyg_zero"]
EXPECTED_ROWS = config.EXPECTED_ROWS["sovereign_pyg_zero"]  # 3650
COLUMNS = ["as_of_date", "plazo_days", "yield_pct"]

_MAX_YIELD_PCT = 30.0
_MIN_TENOR_POINTS = 30  # floor to reject an empty/broken scrape


# --- Pure parsing / validation (no network) ---------------------------------

def parse_rows(raw_rows: list[list[str]]) -> list[tuple[int, float]]:
    """Convert raw [plazo, yield] cell text into sorted, deduped (days, pct)."""
    parsed: dict[int, float] = {}
    for row in raw_rows:
        if len(row) < 2:
            continue
        try:
            plazo = int(row[0])
            value = float(row[1])
        except (ValueError, TypeError):
            continue
        parsed[plazo] = value  # last value wins on duplicate tenor
    return sorted(parsed.items())


def _is_inverted(parsed: list[tuple[int, float]]) -> bool:
    """True if the 5-10yr average yield is <= the 0-1yr average (needs both buckets)."""
    short = [v for d, v in parsed if 1 <= d <= 365]
    long = [v for d, v in parsed if 1825 <= d <= 3650]
    if not short or not long:
        return False
    return (sum(long) / len(long)) <= (sum(short) / len(short))


def describe_shape(parsed: list[tuple[int, float]]) -> str | None:
    """A short audit note when a stored curve deviates from the canonical shape."""
    notes = []
    if len(parsed) != EXPECTED_ROWS:
        notes.append(f"{len(parsed)} tenor points (max tenor {parsed[-1][0]}d)")
    if _is_inverted(parsed):
        notes.append("inverted/flat curve")
    return "; ".join(notes) or None


def validate(parsed: list[tuple[int, float]], *, strict: bool = True) -> tuple[bool, str | None]:
    """Validate a parsed sovereign PYG zero curve.

    Structural checks apply to every snapshot: tenor points contiguous from day 1,
    a minimum count, and all yields in (0, 30%). In ``strict`` mode (the current
    monthly snapshot) the full data/ingestion.md checks also apply — exactly 3650
    points and an upward-sloping curve. Historical snapshots (``strict=False``)
    legitimately vary in length and may be genuinely inverted, so those two checks
    are skipped.
    """
    n = len(parsed)
    if n < _MIN_TENOR_POINTS:
        return False, f"too few tenor points ({n})"

    plazos = [d for d, _ in parsed]
    if plazos != list(range(1, n + 1)):
        return False, f"plazo_days not contiguous from 1 (n={n}, max={plazos[-1]})"

    if not all(0 < v < _MAX_YIELD_PCT for _, v in parsed):
        bad = [(d, v) for d, v in parsed if not (0 < v < _MAX_YIELD_PCT)]
        return False, f"yields out of range (0, {_MAX_YIELD_PCT}): sample {bad[:5]}"

    if strict:
        if n != EXPECTED_ROWS:
            return False, f"expected {EXPECTED_ROWS} tenor points, got {n}"
        if _is_inverted(parsed):
            return False, "curve not upward sloping (5-10yr avg <= 0-1yr avg)"

    return True, None


# --- Orchestration (browser-driven) -----------------------------------------

def _resolve_targets(available: list[str], full_history: bool,
                     dates: list[str] | None) -> list[str]:
    if dates:
        wanted = {d for d in dates}
        return [d for d in available if d in wanted]
    if full_history:
        return list(available)
    return [available[-1]] if available else []


def ingest(
    conn: sqlite3.Connection,
    *,
    full_history: bool = False,
    dates: list[str] | None = None,
    headless: bool = True,
    progress=print,
) -> dict:
    """Scrape and store the sovereign PYG zero curve.

    * ``full_history=True`` pulls every date the BCP site exposes.
    * ``dates`` (list of 'YYYYMMDD') restricts to specific snapshots.
    * default (neither) pulls only the latest snapshot.

    Snapshots already present with the full row count are skipped. Snapshots that
    fail validation are logged as VALIDATION_ERROR and not written, leaving any
    prior good data intact.
    """
    summary = {"written": [], "skipped": [], "validation_error": [], "failed": []}

    with BcpDatatableSession(headless=headless) as session:
        session.open(URL)
        available = session.available_dates()
        current = session.current_fecha()  # latest date, already rendered
        latest = available[-1] if available else None
        targets = _resolve_targets(available, full_history, dates)
        progress(f"{len(available)} dates available; {len(targets)} targeted")

        done = successful_as_of_dates(conn, CURVE_TYPE)

        for i, yyyymmdd in enumerate(targets, 1):
            iso = yyyymmdd_to_iso(yyyymmdd)
            dmy = yyyymmdd_to_dmy(yyyymmdd)
            # The latest published snapshot gets strict validation; historical
            # snapshots vary in length and may be genuinely inverted.
            strict = yyyymmdd == latest

            if iso in done:
                summary["skipped"].append(iso)
                progress(f"[{i}/{len(targets)}] {iso} already ingested — skip")
                continue

            try:
                if dmy != current:
                    session.load_date(dmy)
                    current = session.current_fecha()
                parsed = parse_rows(session.extract_rows())
            except Exception as exc:  # navigation/timeout — retry once
                try:
                    session.load_date(dmy)
                    current = session.current_fecha()
                    parsed = parse_rows(session.extract_rows())
                except Exception as exc2:
                    summary["failed"].append(iso)
                    log_metadata(conn, as_of_date=iso, curve_type=CURVE_TYPE,
                                 source_url=URL, row_count=None, status="FAILED",
                                 notes=f"scrape error: {exc2 or exc}")
                    progress(f"[{i}/{len(targets)}] {iso} FAILED: {exc2 or exc}")
                    continue

            ok, reason = validate(parsed, strict=strict)
            if not ok:
                summary["validation_error"].append(iso)
                log_metadata(conn, as_of_date=iso, curve_type=CURVE_TYPE,
                             source_url=URL, row_count=len(parsed),
                             status="VALIDATION_ERROR", notes=reason)
                progress(f"[{i}/{len(targets)}] {iso} VALIDATION_ERROR: {reason}")
                continue

            rows = [(iso, plazo, value) for plazo, value in parsed]
            inserted = write_snapshot(conn, TABLE, COLUMNS, rows)
            summary["written"].append(iso)
            note = None if strict else describe_shape(parsed)
            log_metadata(conn, as_of_date=iso, curve_type=CURVE_TYPE, source_url=URL,
                         row_count=len(parsed), status="SUCCESS", notes=note)
            progress(f"[{i}/{len(targets)}] {iso} SUCCESS — {inserted} rows inserted"
                     + (f" ({note})" if note else ""))

    return summary
