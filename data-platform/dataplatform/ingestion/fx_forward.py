"""Ingest the BCP PYG/USD FX forward curve (build_order.md Step 3).

Source: https://www.bcp.gov.py/webapps/web/forward/curva/diaria — same hidden
``#datatable`` / ``#fecha`` / ``availableDates`` structure as the sovereign zero
page, so it reuses BcpDatatableSession. Columns: ``Plazo`` (days, 1..1095) and
``Cotización`` (PYG/USD forward price). No unit conversion (stored as-is).

Publication cadence: the FX forward is published **daily** (~2,081 dates back to
2017-05), not monthly as the original docs stated. Its only Phase 1 consumer is
the CIP derivation of the USD sovereign curve (Step 4), which aligns FX forward
to each *sovereign* zero snapshot date. So the default full-history pull ingests
the **sovereign-aligned** subset (the exact date, or the nearest prior business
day for the ~12 early sovereign dates the FX series lacks). ``--all-daily`` pulls
the entire daily history if ever needed.
"""

from __future__ import annotations

import bisect
import sqlite3

from dataplatform import config
from dataplatform.ingestion.bcp_browser import BcpDatatableSession, yyyymmdd_to_dmy
from dataplatform.ingestion.common import (
    log_metadata,
    successful_as_of_dates,
    write_snapshot,
    yyyymmdd_to_iso,
)

CURVE_TYPE = "fx_forward"
TABLE = "fx_forward"
URL = config.SOURCE_URLS["fx_forward"]
EXPECTED_ROWS = config.EXPECTED_ROWS["fx_forward"]  # 1095
COLUMNS = ["as_of_date", "plazo_days", "cotizacion_pygusd"]

_MIN_TENOR_POINTS = 30
_SPOT_MIN, _SPOT_MAX = 3000.0, 15000.0  # plausible PYG/USD spot band


# --- Pure parsing / validation (no network) ---------------------------------

def parse_rows(raw_rows: list[list[str]]) -> list[tuple[int, float]]:
    """Convert raw [plazo, cotizacion] cell text into sorted, deduped (days, price)."""
    parsed: dict[int, float] = {}
    for row in raw_rows:
        if len(row) < 2:
            continue
        try:
            plazo = int(row[0])
            value = float(row[1])
        except (ValueError, TypeError):
            continue
        parsed[plazo] = value
    return sorted(parsed.items())


def _is_increasing(parsed: list[tuple[int, float]]) -> bool:
    """Forward prices should broadly rise (PYG depreciates vs USD)."""
    short = [v for d, v in parsed if 1 <= d <= 180]
    long = [v for d, v in parsed if 900 <= d <= 1095]
    if not short or not long:
        return True
    return (sum(long) / len(long)) > (sum(short) / len(short))


def describe_shape(parsed: list[tuple[int, float]]) -> str | None:
    notes = []
    if len(parsed) != EXPECTED_ROWS:
        notes.append(f"{len(parsed)} tenor points (max tenor {parsed[-1][0]}d)")
    if not _is_increasing(parsed):
        notes.append("non-increasing forward (PYG not depreciating)")
    return "; ".join(notes) or None


def validate(parsed: list[tuple[int, float]], *, strict: bool = True) -> tuple[bool, str | None]:
    """Validate an FX forward snapshot.

    Structural checks always apply: contiguous tenors from day 1, a minimum
    count, all Cotización values positive. Strict mode (the latest snapshot) also
    requires exactly 1,095 points, a plausible spot, and an increasing curve.
    """
    n = len(parsed)
    if n < _MIN_TENOR_POINTS:
        return False, f"too few tenor points ({n})"

    plazos = [d for d, _ in parsed]
    if plazos != list(range(1, n + 1)):
        return False, f"plazo_days not contiguous from 1 (n={n}, max={plazos[-1]})"

    if not all(v > 0 for _, v in parsed):
        return False, "non-positive Cotización present"

    if strict:
        if n != EXPECTED_ROWS:
            return False, f"expected {EXPECTED_ROWS} tenor points, got {n}"
        spot = parsed[0][1]
        if not (_SPOT_MIN <= spot <= _SPOT_MAX):
            return False, f"spot {spot} outside plausible PYG/USD band"
        if not _is_increasing(parsed):
            return False, "forward curve not broadly increasing"

    return True, None


# --- Target resolution ------------------------------------------------------

def _sovereign_aligned_dates(conn: sqlite3.Connection, available: list[str]) -> list[str]:
    """FX dates aligned to the sovereign zero curve: exact match, else nearest prior.

    Guarantees the CIP derivation (Step 4) has an FX snapshot on-or-before every
    sovereign snapshot date.
    """
    sov = [r[0].replace("-", "") for r in conn.execute(
        "SELECT DISTINCT as_of_date FROM sovereign_pyg_zero ORDER BY as_of_date")]
    avail_sorted = sorted(available)
    avail_set = set(available)
    resolved: set[str] = set()
    for d in sov:
        if d in avail_set:
            resolved.add(d)
        else:
            i = bisect.bisect_right(avail_sorted, d) - 1  # nearest prior
            if i >= 0:
                resolved.add(avail_sorted[i])
    return sorted(resolved)


def _resolve_targets(conn, available, full_history, all_daily, dates):
    if dates:
        wanted = set(dates)
        return [d for d in available if d in wanted]
    if all_daily:
        return list(available)
    if full_history:
        return _sovereign_aligned_dates(conn, available)
    return [available[-1]] if available else []


# --- Orchestration ----------------------------------------------------------

def ingest(
    conn: sqlite3.Connection,
    *,
    full_history: bool = False,
    all_daily: bool = False,
    dates: list[str] | None = None,
    headless: bool = True,
    progress=print,
) -> dict:
    """Scrape and store the FX forward curve.

    * default: latest snapshot only.
    * ``full_history=True``: the sovereign-aligned subset (Phase 1 CIP set).
    * ``all_daily=True``: every daily snapshot the site exposes.
    * ``dates``: specific YYYYMMDD snapshots.
    """
    summary = {"written": [], "skipped": [], "validation_error": [], "failed": []}

    with BcpDatatableSession(headless=headless) as session:
        session.open(URL)
        available = session.available_dates()
        current = session.current_fecha()
        latest = available[-1] if available else None
        targets = _resolve_targets(conn, available, full_history, all_daily, dates)
        progress(f"{len(available)} dates available; {len(targets)} targeted")

        done = successful_as_of_dates(conn, CURVE_TYPE)

        for i, yyyymmdd in enumerate(targets, 1):
            iso = yyyymmdd_to_iso(yyyymmdd)
            dmy = yyyymmdd_to_dmy(yyyymmdd)
            strict = yyyymmdd == latest

            if iso in done:
                summary["skipped"].append(iso)
                continue

            try:
                if dmy != current:
                    session.load_date(dmy)
                    current = session.current_fecha()
                parsed = parse_rows(session.extract_rows())
            except Exception as exc:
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
