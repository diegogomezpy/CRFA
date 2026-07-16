"""GET /api/curves/* — curve data for the UI explorer (build_order.md Step 13).

Returns the **published** curve snapshots (raw stored rates, as the source
publishes them) for the latest date, a historical range, and an ingestion-status
summary. Distinct from the /price ``chart_data``, which is the pricing view in EAY.
"""

from __future__ import annotations

import csv
import io
import sqlite3
from typing import Literal, Optional

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response

from dataplatform import config
from dataplatform.api.deps import get_conn
from dataplatform.errors import DataError

router = APIRouter()

CurrencyQ = Literal["PYG", "USD"]
TypeQ = Literal["sovereign", "corporate", "cda"]
FormatQ = Literal["json", "csv"]

# BCP source page per curve type, so users can verify the data at the source.
_SOURCE_BY_CURVE = {
    "sovereign_pyg_zero": config.SOURCE_URLS["sovereign_pyg_zero"],
    "fx_forward": config.SOURCE_URLS["fx_forward"],
    "corporate_pyg": config.SOURCE_URLS["corporate"],
    "corporate_usd": config.SOURCE_URLS["corporate"],
    "cda": config.SOURCE_URLS["cda"],
    "irm_auction": config.SOURCE_URLS["sovereign_pyg_zero"],
}


def _csv_response(header: list[str], rows: list[tuple], filename: str) -> Response:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(header)
    w.writerows(rows)
    return Response(content=buf.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="{filename}"'})


def _spec(type_: str, currency: str, rating: Optional[str],
          institution_type: Optional[str]) -> tuple[str, str, list, str, str, str]:
    """(table, extra_where, params, tenor_sql, value_col, null_filter) for a curve."""
    if type_ == "sovereign":
        # Only the observed PYG sovereign zero is served. The USD sovereign curve
        # is derived (CIP) and produced by the consuming app, not this platform.
        if currency != "PYG":
            raise DataError(
                "Only the PYG sovereign zero curve is served; USD sovereign is a "
                "derived (CIP) curve built by the consuming application.",
                "Solo se sirve la curva soberana en PYG; la soberana en USD es una "
                "curva derivada (CIP) que construye la aplicación consumidora.",
                code="invalid_param")
        return "sovereign_pyg_zero", "", [], "plazo_days / 365.0", "yield_pct", ""
    if type_ == "corporate":
        if not rating:
            raise DataError("Query parameter 'rating' is required for corporate curves.",
                               "El parámetro 'rating' es obligatorio para curvas "
                               "corporativas.", code="missing_param")
        if rating not in config.RATINGS_IN_SCOPE:
            raise DataError(f"Rating {rating!r} is out of scope.",
                               f"La calificación {rating!r} está fuera de alcance.",
                               code="invalid_param")
        return ("corporate_curves", "currency = ? AND rating = ?", [currency, rating],
                "tenor_years", "zero_rate_pct", "")
    # cda
    if not institution_type:
        raise DataError(
            "Query parameter 'institution_type' is required for CDA curves.",
            "El parámetro 'institution_type' es obligatorio para curvas de CDA.",
            code="missing_param")
    return ("cda_rates", "currency = ? AND institution_type = ?",
            [currency, institution_type], "tenor_days / 365.0", "rate_nominal_pct",
            " AND rate_nominal_pct IS NOT NULL")


def _rows(conn, spec, as_of: str, *, max_points: int | None = None) -> list[dict]:
    table, where, params, tenor_sql, value_col, null_filter = spec
    clause = (where + " AND " if where else "") + "as_of_date = ?" + null_filter
    rows = conn.execute(
        f"SELECT {tenor_sql}, {value_col} FROM {table} WHERE {clause} "
        f"ORDER BY {tenor_sql}", (*params, as_of)).fetchall()
    # Sovereign curves are daily (up to 3,650 points); thin them for JSON display
    # payloads (the chart needs far fewer). CSV export keeps full resolution.
    if max_points and len(rows) > max_points:
        step = -(-len(rows) // max_points)                    # ceil division
        rows = [r for i, r in enumerate(rows) if i % step == 0 or i == len(rows) - 1]
    return [{"tenor_years": round(t, 4), "rate_pct": v} for t, v in rows]


_JSON_MAX_POINTS = 200


def _max_as_of(conn, spec, upper: str | None = None) -> str | None:
    table, where, params, *_ = spec
    clause = where
    p = list(params)
    if upper:
        clause = (where + " AND " if where else "") + "as_of_date <= ?"
        p.append(upper)
    sql = f"SELECT MAX(as_of_date) FROM {table}" + (f" WHERE {clause}" if clause else "")
    row = conn.execute(sql, p).fetchone()
    return row[0] if row else None


def _slug(currency, type_, rating, institution_type) -> str:
    return "_".join(filter(None, [currency, type_, rating, institution_type])).lower()


@router.get("/curves/latest")
def curves_latest(
    currency: CurrencyQ,
    type: TypeQ,
    rating: Optional[str] = None,
    institution_type: Optional[Literal["banco", "financiera"]] = None,
    format: FormatQ = "json",
    conn: sqlite3.Connection = Depends(get_conn),
):
    spec = _spec(type, currency, rating, institution_type)
    as_of = _max_as_of(conn, spec)
    if as_of is None:
        raise DataError("No curve data available for the requested parameters.",
                           "No hay datos de curva para los parámetros solicitados.",
                           code="not_found")
    if format == "csv":
        rows = [(as_of, p["tenor_years"], p["rate_pct"])
                for p in _rows(conn, spec, as_of)]      # full resolution
        return _csv_response(["as_of_date", "tenor_years", "rate_pct"], rows,
                             f"{_slug(currency, type, rating, institution_type)}_{as_of}.csv")
    data = _rows(conn, spec, as_of, max_points=_JSON_MAX_POINTS)
    out = {"as_of_date": as_of, "currency": currency, "type": type, "data": data}
    if rating:
        out["rating"] = rating
    if institution_type:
        out["institution_type"] = institution_type
    return out


@router.get("/curves/history")
def curves_history(
    currency: CurrencyQ,
    type: TypeQ,
    rating: Optional[str] = None,
    institution_type: Optional[Literal["banco", "financiera"]] = None,
    from_date: Optional[str] = Query(None),
    to_date: Optional[str] = Query(None),
    format: FormatQ = "json",
    conn: sqlite3.Connection = Depends(get_conn),
):
    spec = _spec(type, currency, rating, institution_type)
    table, where, params, *_ = spec
    clause_parts = [where] if where else []
    p = list(params)
    if from_date:
        clause_parts.append("as_of_date >= ?"); p.append(from_date)
    if to_date:
        clause_parts.append("as_of_date <= ?"); p.append(to_date)
    clause = " AND ".join(clause_parts)
    sql = (f"SELECT DISTINCT as_of_date FROM {table}"
           + (f" WHERE {clause}" if clause else "") + " ORDER BY as_of_date")
    dates = [r[0] for r in conn.execute(sql, p).fetchall()]

    if format == "csv":                                  # full resolution
        rows = [(d, pt["tenor_years"], pt["rate_pct"])
                for d in dates for pt in _rows(conn, spec, d)]
        return _csv_response(["as_of_date", "tenor_years", "rate_pct"], rows,
                             f"{_slug(currency, type, rating, institution_type)}_history.csv")
    snapshots = [{"as_of_date": d, "data": _rows(conn, spec, d, max_points=_JSON_MAX_POINTS)}
                 for d in dates]
    out = {"currency": currency, "type": type, "snapshots": snapshots}
    if rating:
        out["rating"] = rating
    if institution_type:
        out["institution_type"] = institution_type
    return out


@router.get("/curves/metadata")
def curves_metadata(conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    # One row per curve_type: the freshest successfully ingested snapshot (this
    # is a data-freshness view, not an audit log — backfills re-log old dates
    # later, so "latest write" ≠ "latest data"). A curve type with no SUCCESS at
    # all surfaces its most recent failure instead.
    rows = conn.execute(
        "SELECT curve_type, as_of_date, ingestion_timestamp, status, notes FROM ("
        "  SELECT curve_type, as_of_date, ingestion_timestamp, status, notes, "
        "         ROW_NUMBER() OVER (PARTITION BY curve_type ORDER BY "
        "         CASE WHEN status = 'SUCCESS' THEN 0 ELSE 1 END, "
        "         as_of_date DESC, ingestion_timestamp DESC, id DESC) AS rn "
        "  FROM curve_metadata) WHERE rn = 1 ORDER BY curve_type").fetchall()
    return {"curves": [
        {"curve_type": r[0], "as_of_date": r[1], "ingestion_timestamp": r[2],
         "status": r[3], "notes": r[4],
         "source_url": _SOURCE_BY_CURVE.get(r[0])} for r in rows]}
