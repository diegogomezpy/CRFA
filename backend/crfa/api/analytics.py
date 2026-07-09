"""Data-analytics query endpoints (on-demand derived series over curve history).

* ``GET /api/analytics/series`` — a scalar computed at every snapshot date and
  returned as a time series: the level at a tenor, the slope/curvature of a
  curve, a spread between two curves, or an implied forward rate.
* ``GET /api/analytics/percentiles`` — the historical distribution of a curve at
  each tenor (p5…p95, min/max) plus the latest values, for "where are we now"
  band charts.

These read the published curves (raw stored rates) and interpolate per snapshot.
Compounding note: forwards use the curve's native basis (corporate NSS is
continuously compounded, sovereign/CDA effective annual); cross-curve spreads are
taken on the published rates (the convention difference largely cancels in a
spread) and are meant for exploration, not pricing.
"""

from __future__ import annotations

import sqlite3
from datetime import date
from typing import Literal, Optional

import numpy as np
from fastapi import APIRouter, Depends
from fastapi.responses import Response

from crfa.api.curves import FormatQ, _csv_response, _spec
from crfa.api.deps import get_conn
from crfa.pricing.errors import PricingError

router = APIRouter()

MetricQ = Literal["level", "slope", "curvature", "spread", "forward"]
CurrencyQ = Literal["PYG", "USD"]
TypeQ = Literal["sovereign", "corporate", "cda"]
_PCT_GRID = [0.25, 0.5, 1.0, 2.0, 3.0, 5.0, 7.0, 10.0]
_HEAT_GRID = [0.25, 0.5, 0.75, 1.0, 1.5, 2.0, 2.5, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0, 9.0, 10.0]
_CORR_GRID = [0.5, 1.0, 2.0, 3.0, 5.0, 7.0, 10.0]


def _load(conn, currency, type_, rating, institution_type,
          from_date, to_date) -> dict[str, tuple[np.ndarray, np.ndarray]]:
    """{as_of_date: (tenor_years asc, rate_pct)} for a curve over a date range."""
    table, where, params, tenor_sql, value_col, null_filter = _spec(
        type_, currency, rating, institution_type)
    conds, p = ([where] if where else []), list(params)
    if from_date:
        conds.append("as_of_date >= ?"); p.append(from_date)
    if to_date:
        conds.append("as_of_date <= ?"); p.append(to_date)
    if null_filter:
        conds.append(null_filter.replace(" AND ", "", 1))
    where_sql = (" WHERE " + " AND ".join(conds)) if conds else ""
    rows = conn.execute(
        f"SELECT as_of_date, {tenor_sql}, {value_col} FROM {table}{where_sql} "
        f"ORDER BY as_of_date, {tenor_sql}", p).fetchall()
    acc: dict[str, tuple[list, list]] = {}
    for d, t, v in rows:
        tv = acc.setdefault(d, ([], []))
        tv[0].append(float(t)); tv[1].append(float(v))
    return {d: (np.array(t), np.array(v)) for d, (t, v) in acc.items()}


def _interp(snap, tenor: float) -> float | None:
    t, v = snap
    if t.size == 0 or tenor < t[0] - 1e-9 or tenor > t[-1] + 1e-9:
        return None                                     # no extrapolation
    return float(np.interp(tenor, t, v))


def _forward(snap, t1: float, t2: float, continuous: bool) -> float | None:
    z1, z2 = _interp(snap, t1), _interp(snap, t2)
    if z1 is None or z2 is None or t2 <= t1:
        return None
    z1, z2 = z1 / 100.0, z2 / 100.0
    if continuous:
        f = (z2 * t2 - z1 * t1) / (t2 - t1)
    else:
        f = ((1 + z2) ** t2 / (1 + z1) ** t1) ** (1 / (t2 - t1)) - 1
    return f * 100.0


def _nearest(dates: list[str], target: str, window_days: int = 45) -> str | None:
    tt = date.fromisoformat(target)
    best, best_gap = None, window_days + 1
    for d in dates:
        gap = abs((date.fromisoformat(d) - tt).days)
        if gap < best_gap:
            best, best_gap = d, gap
    return best


def _need(value, name: str):
    if value is None:
        raise PricingError(f"Parameter '{name}' is required for this metric.",
                           f"El parámetro '{name}' es obligatorio para esta métrica.",
                           code="missing_param")
    return value


@router.get("/analytics/series")
def series(
    metric: MetricQ,
    currency: CurrencyQ,
    type: TypeQ,
    rating: Optional[str] = None,
    institution_type: Optional[Literal["banco", "financiera"]] = None,
    tenor: Optional[float] = None,
    tenor2: Optional[float] = None,
    tenor_mid: Optional[float] = None,
    currency2: Optional[CurrencyQ] = None,
    type2: Optional[TypeQ] = None,
    rating2: Optional[str] = None,
    institution_type2: Optional[Literal["banco", "financiera"]] = None,
    from_date: Optional[str] = None,
    to_date: Optional[str] = None,
    format: FormatQ = "json",
    conn: sqlite3.Connection = Depends(get_conn),
):
    snaps = _load(conn, currency, type, rating, institution_type, from_date, to_date)
    continuous = type == "corporate"
    unit = "%" if metric in ("level", "forward") else "bps"

    snaps2, dates2 = {}, []
    if metric == "spread":
        snaps2 = _load(conn, currency2 or currency, _need(type2, "type2"),
                       rating2, institution_type2, from_date, to_date)
        dates2 = sorted(snaps2)

    points = []
    for d in sorted(snaps):
        s = snaps[d]
        if metric == "level":
            v = _interp(s, _need(tenor, "tenor"))
        elif metric == "slope":
            a, b = _interp(s, _need(tenor, "tenor")), _interp(s, _need(tenor2, "tenor2"))
            v = (b - a) * 100 if a is not None and b is not None else None
        elif metric == "curvature":
            a = _interp(s, _need(tenor, "tenor"))
            m = _interp(s, _need(tenor_mid, "tenor_mid"))
            b = _interp(s, _need(tenor2, "tenor2"))
            v = (2 * m - a - b) * 100 if None not in (a, m, b) else None
        elif metric == "forward":
            v = _forward(s, _need(tenor, "tenor"), _need(tenor2, "tenor2"), continuous)
        else:  # spread
            d2 = _nearest(dates2, d)
            a = _interp(s, _need(tenor, "tenor"))
            b = _interp(snaps2[d2], tenor) if d2 else None
            v = (a - b) * 100 if a is not None and b is not None else None
        if v is not None:
            points.append({"as_of_date": d, "value": round(v, 4)})

    if format == "csv":
        return _csv_response(["as_of_date", "value"],
                             [(p["as_of_date"], p["value"]) for p in points],
                             f"{metric}_{currency}_{type}.csv")
    return {"metric": metric, "unit": unit, "currency": currency, "type": type,
            "points": points}


@router.get("/analytics/percentiles")
def percentiles(
    currency: CurrencyQ,
    type: TypeQ,
    rating: Optional[str] = None,
    institution_type: Optional[Literal["banco", "financiera"]] = None,
    from_date: Optional[str] = None,
    to_date: Optional[str] = None,
    conn: sqlite3.Connection = Depends(get_conn),
) -> dict:
    snaps = _load(conn, currency, type, rating, institution_type, from_date, to_date)
    if not snaps:
        raise PricingError("No curve history for the requested parameters.",
                           "No hay histórico de curva para los parámetros solicitados.",
                           code="not_found")
    latest = max(snaps)
    bands = []
    for t in _PCT_GRID:
        vals = [x for x in (_interp(s, t) for s in snaps.values()) if x is not None]
        if len(vals) < 3:
            continue
        a = np.array(vals)
        bands.append({
            "tenor": t,
            "p5": round(float(np.percentile(a, 5)), 4),
            "p25": round(float(np.percentile(a, 25)), 4),
            "p50": round(float(np.percentile(a, 50)), 4),
            "p75": round(float(np.percentile(a, 75)), 4),
            "p95": round(float(np.percentile(a, 95)), 4),
            "min": round(float(a.min()), 4),
            "max": round(float(a.max()), 4),
            "latest": round(_interp(snaps[latest], t), 4) if _interp(snaps[latest], t) is not None else None,
        })
    return {"currency": currency, "type": type, "latest_as_of": latest,
            "n_snapshots": len(snaps), "bands": bands}


def _grid_tenors(snaps, grid: list[float]) -> list[float]:
    """The grid tenors that fall within every-ish snapshot's coverage (use the
    max coverage so short-history early curves don't drop useful tenors)."""
    max_cov = max((s[0][-1] for s in snaps.values() if s[0].size), default=0.0)
    return [t for t in grid if t <= max_cov + 1e-9]


@router.get("/analytics/heatmap")
def heatmap(
    currency: CurrencyQ,
    type: TypeQ,
    rating: Optional[str] = None,
    institution_type: Optional[Literal["banco", "financiera"]] = None,
    from_date: Optional[str] = None,
    to_date: Optional[str] = None,
    conn: sqlite3.Connection = Depends(get_conn),
) -> dict:
    """Tenor x time grid of rates — a flat heatmap view of the curve history."""
    snaps = _load(conn, currency, type, rating, institution_type, from_date, to_date)
    if not snaps:
        raise PricingError("No curve history for the requested parameters.",
                           "No hay histórico de curva para los parámetros solicitados.",
                           code="not_found")
    tenors = _grid_tenors(snaps, _HEAT_GRID)
    dates = sorted(snaps)
    z = [[_interp(snaps[d], t) for t in tenors] for d in dates]  # rows=date, cols=tenor
    vals = [v for row in z for v in row if v is not None]
    return {"currency": currency, "type": type, "dates": dates, "tenors": tenors,
            "z": [[round(v, 4) if v is not None else None for v in row] for row in z],
            "min": round(min(vals), 4) if vals else None,
            "max": round(max(vals), 4) if vals else None}


@router.get("/analytics/correlation")
def correlation(
    currency: CurrencyQ,
    type: TypeQ,
    rating: Optional[str] = None,
    institution_type: Optional[Literal["banco", "financiera"]] = None,
    from_date: Optional[str] = None,
    to_date: Optional[str] = None,
    conn: sqlite3.Connection = Depends(get_conn),
) -> dict:
    """Correlation of month-over-month rate *changes* across tenors (co-movement)."""
    snaps = _load(conn, currency, type, rating, institution_type, from_date, to_date)
    tenors = _grid_tenors(snaps, _CORR_GRID)
    dates = sorted(snaps)
    if len(dates) < 4 or len(tenors) < 2:
        raise PricingError("Not enough history to compute correlations.",
                           "No hay suficiente histórico para calcular correlaciones.",
                           code="insufficient_data")
    # levels[date, tenor] -> first differences down the date axis.
    levels = np.array([[_interp(snaps[d], t) for t in tenors] for d in dates], dtype=float)
    diffs = np.diff(levels, axis=0)
    # Pairwise correlation, tolerant of NaNs (missing coverage in a tenor).
    n = len(tenors)
    matrix = [[None] * n for _ in range(n)]
    for i in range(n):
        for j in range(n):
            a, b = diffs[:, i], diffs[:, j]
            mask = ~np.isnan(a) & ~np.isnan(b)
            if mask.sum() >= 3 and a[mask].std() > 0 and b[mask].std() > 0:
                matrix[i][j] = round(float(np.corrcoef(a[mask], b[mask])[0, 1]), 3)
    return {"currency": currency, "type": type, "tenors": tenors,
            "n_changes": len(diffs), "matrix": matrix}


@router.get("/analytics/curve-diff")
def curve_diff(
    currency: CurrencyQ,
    type: TypeQ,
    date_a: str,
    date_b: str,
    rating: Optional[str] = None,
    institution_type: Optional[Literal["banco", "financiera"]] = None,
    conn: sqlite3.Connection = Depends(get_conn),
) -> dict:
    """Two snapshots (nearest to the requested dates) and their per-tenor delta (bps)."""
    snaps = _load(conn, currency, type, rating, institution_type, None, None)
    if not snaps:
        raise PricingError("No curve history for the requested parameters.",
                           "No hay histórico de curva para los parámetros solicitados.",
                           code="not_found")
    all_dates = sorted(snaps)
    da = _nearest(all_dates, date_a, window_days=10_000)
    db = _nearest(all_dates, date_b, window_days=10_000)
    tenors = _grid_tenors(snaps, _HEAT_GRID)
    points = []
    for t in tenors:
        a, b = _interp(snaps[da], t), _interp(snaps[db], t)
        if a is None or b is None:
            continue
        points.append({"tenor": t, "a": round(a, 4), "b": round(b, 4),
                       "delta_bps": round((b - a) * 100, 1)})
    return {"currency": currency, "type": type, "date_a": da, "date_b": db,
            "points": points}
