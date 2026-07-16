"""Ingest the full historical corporate NSS curves from the exported CSV.

Source: the Superintendency dashboard "Tablas descargables" → Datos (csv) export
(columns: Periodo, Moneda, Calificación de Riesgo, Plazo (años), Tasa cupon cero,
Factor de descuento, Tasa Par, beta0-3, lambda1-2). Full precision, all periods
back to Nov 2010, both currencies. This backfills the history the live Oracle DV
API could not reliably paginate (the monthly job in corporate.py handles the
latest period going forward).

Only the zero-coupon rate is stored (corporate_curves.zero_rate_pct); par yields
and NSS params are present in the CSV but not in the Phase 1 schema. Sub-BBB
(BB/B) rows are dropped — out of Phase 1 scope.
"""

from __future__ import annotations

import csv
import sqlite3
from datetime import datetime

from dataplatform.ingestion.common import log_metadata, write_snapshot

TABLE = "corporate_curves"
COLUMNS = ["as_of_date", "currency", "rating", "tenor_years", "zero_rate_pct"]
CURVE_TYPE = {"PYG": "corporate_pyg", "USD": "corporate_usd"}
IN_SCOPE_RATINGS = {"AAA", "AA", "A", "BBB"}
_MAX_RATE_PCT = 30.0


def _period_to_iso(s: str) -> str | None:
    """'11/01/2010 12:00:00 AM' (MM/DD/YYYY) -> '2010-11-01' (first of month)."""
    s = s.strip()
    for fmt in ("%m/%d/%Y %I:%M:%S %p", "%m/%d/%Y"):
        try:
            d = datetime.strptime(s, fmt)
            return f"{d.year}-{d.month:02d}-01"
        except ValueError:
            continue
    return None


def parse_csv(path: str) -> list[tuple]:
    """Parse the export into (as_of_date, currency, rating, tenor_years, zero_rate_pct)."""
    rows: list[tuple] = []
    with open(path, encoding="utf-8-sig", newline="") as fh:
        for r in csv.DictReader(fh):
            rating = (r.get("Calificación de Riesgo") or "").strip()
            currency = (r.get("Moneda") or "").strip()
            if rating not in IN_SCOPE_RATINGS or currency not in CURVE_TYPE:
                continue
            as_of = _period_to_iso(r.get("Periodo", ""))
            if not as_of:
                continue
            try:
                tenor = float(r["Plazo (años)"])
                rate = float(r["Tasa cupon cero"]) * 100.0
            except (KeyError, ValueError, TypeError):
                continue
            if not (0 < rate < _MAX_RATE_PCT):
                continue
            rows.append((as_of, currency, rating, round(tenor, 4), round(rate, 6)))
    return rows


def ingest_csv(conn: sqlite3.Connection, path: str, progress=print) -> dict:
    rows = parse_csv(path)
    inserted = write_snapshot(conn, TABLE, COLUMNS, rows)

    # Per (currency, period-count) summary + audit rows.
    by_cur: dict[str, set[str]] = {}
    for as_of, cur, *_ in rows:
        by_cur.setdefault(cur, set()).add(as_of)
    for cur, periods in by_cur.items():
        log_metadata(conn, as_of_date=max(periods), curve_type=CURVE_TYPE[cur],
                     source_url="CSV export (Tablas descargables)",
                     row_count=sum(1 for r in rows if r[1] == cur), status="SUCCESS",
                     notes=f"CSV backfill: {len(periods)} periods "
                           f"({min(periods)}..{max(periods)})")
    summary = {"rows_parsed": len(rows), "rows_inserted": inserted,
               "currencies": {c: len(p) for c, p in by_cur.items()}}
    progress(f"parsed {len(rows)} rows, inserted {inserted} new; "
             f"periods per currency: {summary['currencies']}")
    return summary
