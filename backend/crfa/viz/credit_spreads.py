"""Credit spread curves: corporate zero minus same-currency sovereign zero.

    spread(τ) = corporate_zero(rating, τ) − sovereign_zero(τ)      [basis points]

i.e. the risk premium the market demands over the risk-free curve at each tenor —
the g-spread the pricing engine reports (api/endpoints.md). Two views:

* ``build_credit_spreads(conn, currency, as_of=None)`` — the 2D spread ladder for
  one period (all ratings present that month).
* ``build_credit_spread_surface(conn, currency, rating)`` — the spread over time
  (3D: tenor × as-of date × spread).

Benchmarks per currency:
* PYG → ``sovereign_pyg_zero`` (daily to 10y), interpolated to the corporate
  tenor grid.
* USD → ``sovereign_usd_zero`` (basis-smoothed CIP curve, **only to 3 years**), so
  corporate tenors beyond 3y have *no* USD spread and are returned as ``None``.

Alignment: each corporate period (first-of-month) is matched to the nearest
sovereign snapshot within ``STALENESS_THRESHOLD_DAYS``; corporate months with no
sovereign in range (e.g. pre-2017, before the sovereign history begins) yield no
spread. Missing rating-months — the Superintendency only fits a curve when there
were enough BVA transactions — are left as genuine holes, never interpolated over.

Note: the USD sovereign is the CIP-implied *local* USD funding curve, which is
legitimately negative in low-rate periods (2020-22); a USD spread there therefore
folds the cross-currency basis into the credit premium. Flagged in the payload.
"""

from __future__ import annotations

import sqlite3

import numpy as np

from crfa import config

RATING_ORDER = ["AAA", "AA", "A", "BBB"]
SOV_TABLE = {"PYG": "sovereign_pyg_zero", "USD": "sovereign_usd_zero"}
_DAYS_PER_YEAR = 365.0
_WINDOW_DAYS = config.STALENESS_THRESHOLD_DAYS


def _nearest_sovereign_date(conn, currency: str, target: str) -> str | None:
    """The sovereign snapshot date closest to ``target``, within the staleness window."""
    table = SOV_TABLE[currency]
    row = conn.execute(
        f"SELECT as_of_date, ABS(julianday(as_of_date) - julianday(?)) AS dd "
        f"FROM {table} ORDER BY dd LIMIT 1", (target,)
    ).fetchone()
    if not row or row[1] is None or row[1] > _WINDOW_DAYS:
        return None
    return row[0]


def _sovereign_by_day(conn, currency: str, as_of: str) -> tuple[np.ndarray, np.ndarray]:
    table = SOV_TABLE[currency]
    rows = conn.execute(
        f"SELECT plazo_days, yield_pct FROM {table} WHERE as_of_date = ? "
        f"ORDER BY plazo_days", (as_of,)
    ).fetchall()
    days = np.array([r[0] for r in rows], dtype=float)
    ylds = np.array([r[1] for r in rows], dtype=float)
    return days, ylds


def _interp_sovereign(days: np.ndarray, ylds: np.ndarray, tenor_years: float) -> float | None:
    """Linear-interpolate the sovereign yield (%) at a tenor; None if out of coverage."""
    if days.size == 0:
        return None
    d = tenor_years * _DAYS_PER_YEAR
    if d < days[0] or d > days[-1]:      # no extrapolation beyond stored coverage
        return None
    return float(np.interp(d, days, ylds))


def _spread_bps(corp_pct: float, sov_pct: float | None) -> float | None:
    return None if sov_pct is None else round((corp_pct - sov_pct) * 100.0, 1)


def build_credit_spreads(conn: sqlite3.Connection, currency: str,
                         as_of: str | None = None) -> dict:
    """2D credit-spread ladder for one corporate period (all ratings present)."""
    if as_of is None:
        row = conn.execute(
            "SELECT MAX(as_of_date) FROM corporate_curves WHERE currency = ?",
            (currency,)).fetchone()
        as_of = row[0] if row else None
    if not as_of:
        return {"currency": currency, "as_of": None, "sovereign_as_of": None,
                "ratings": {}, "notes": "no corporate data"}

    sov_date = _nearest_sovereign_date(conn, currency, as_of)
    if sov_date is None:
        return {"currency": currency, "as_of": as_of, "sovereign_as_of": None,
                "ratings": {}, "notes": f"no {currency} sovereign curve within "
                f"{_WINDOW_DAYS}d of {as_of}"}
    days, ylds = _sovereign_by_day(conn, currency, sov_date)

    rows = conn.execute(
        "SELECT rating, tenor_years, zero_rate_pct FROM corporate_curves "
        "WHERE currency = ? AND as_of_date = ? ORDER BY rating, tenor_years",
        (currency, as_of)).fetchall()

    ratings: dict[str, dict] = {}
    for rating, tenor, rate in rows:
        r = ratings.setdefault(rating, {"tenor_years": [], "spread_bps": []})
        r["tenor_years"].append(tenor)
        r["spread_bps"].append(_spread_bps(rate, _interp_sovereign(days, ylds, tenor)))

    ordered = {rt: ratings[rt] for rt in RATING_ORDER if rt in ratings}
    max_sov_years = round(float(days[-1] / _DAYS_PER_YEAR), 2) if days.size else None
    return {
        "currency": currency,
        "as_of": as_of,
        "sovereign_as_of": sov_date,
        "benchmark": f"{currency} sovereign zero",
        "max_benchmark_years": max_sov_years,
        "ratings": ordered,
        "notes": (None if currency == "PYG"
                  else "USD sovereign covers ≤3y and is CIP-implied (may be "
                       "negative in low-rate periods); spreads beyond 3y are null"),
    }


def build_credit_spread_surface(conn: sqlite3.Connection, currency: str,
                                rating: str) -> dict:
    """3D credit-spread-over-time surface for one (currency, rating)."""
    rows = conn.execute(
        "SELECT as_of_date, tenor_years, zero_rate_pct FROM corporate_curves "
        "WHERE currency = ? AND rating = ? ORDER BY as_of_date, tenor_years",
        (currency, rating)).fetchall()
    if not rows:
        return {"currency": currency, "rating": rating, "tenor_years": [],
                "dates": [], "time_years": [], "z": [], "excluded": []}

    tenors = sorted({r[1] for r in rows})
    tidx = {t: j for j, t in enumerate(tenors)}
    by_date: dict[str, dict[float, float]] = {}
    for as_of, tenor, rate in rows:
        by_date.setdefault(as_of, {})[tenor] = rate

    sov_cache: dict[str, tuple] = {}
    dates: list[str] = []
    z: list[list[float | None]] = []
    excluded: list[dict] = []

    for as_of in sorted(by_date):
        sov_date = _nearest_sovereign_date(conn, currency, as_of)
        if sov_date is None:
            excluded.append({"date": as_of, "reason": "no aligned sovereign curve"})
            continue
        if sov_date not in sov_cache:
            sov_cache[sov_date] = _sovereign_by_day(conn, currency, sov_date)
        days, ylds = sov_cache[sov_date]
        row: list[float | None] = [None] * len(tenors)
        for tenor, rate in by_date[as_of].items():
            row[tidx[tenor]] = _spread_bps(rate, _interp_sovereign(days, ylds, tenor))
        dates.append(as_of)
        z.append(row)

    times = [_dec_year(d) for d in dates]
    return {
        "currency": currency,
        "rating": rating,
        "tenor_years": tenors,
        "dates": dates,
        "time_years": times,
        "z": z,
        "excluded": excluded,
    }


def _dec_year(iso: str) -> float:
    from datetime import date
    y, m, d = (int(x) for x in iso.split("-"))
    return round(y + (date(y, m, d).timetuple().tm_yday - 1) / 365.25, 4)
