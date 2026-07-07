"""Build 3D "curve over time" surface payloads for the frontend.

Supports three curves (axes: tenor x as-of date x value):

* ``sovereign_pyg`` — PYG sovereign zero yields (from the DB table).
* ``fx_forward``    — PYG/USD forward price (from the DB table).
* ``usd_sovereign`` — the CIP-implied USD sovereign zero curve. Now read straight
  from the ``sovereign_usd_zero`` table, which holds the full basis-smoothed
  history (see sovereign_usd.py). Genuinely negative local-USD rates in low-rate
  periods (2017-22) are shown as-is; the short-end sawtooth is gone.

Each snapshot is evaluated on a shared tenor grid via linear interpolation, with
genuine coverage holes left as ``None``. Read-only; returns JSON-serializable
dicts. The payload carries ``z_label`` so the frontend labels the axis/colorbar.
"""

from __future__ import annotations

import sqlite3
from datetime import date

import numpy as np

from crfa.data_quality import suspect_sovereign_dates

CURVE_CONFIGS = {
    "sovereign_pyg": {
        "kind": "table",
        "table": "sovereign_pyg_zero",
        "tenor_col": "plazo_days",
        "value_col": "yield_pct",
        "label": "PYG Sovereign Zero",
        "z_label": "Yield (%)",
        "max_tenor_days": 3650,
    },
    "fx_forward": {
        "kind": "table",
        "table": "fx_forward",
        "tenor_col": "plazo_days",
        "value_col": "cotizacion_pygusd",
        "label": "PYG/USD FX Forward",
        "z_label": "Forward price (PYG/USD)",
        "max_tenor_days": 1095,
    },
    "usd_sovereign": {
        "kind": "table",
        "table": "sovereign_usd_zero",
        "tenor_col": "plazo_days",
        "value_col": "yield_pct",
        "label": "USD Sovereign Zero (CIP-implied)",
        "z_label": "Yield (%)",
        "max_tenor_days": 1095,
    },
}


def _decimal_year(iso: str) -> float:
    y, m, d = (int(x) for x in iso.split("-"))
    return y + (date(y, m, d).timetuple().tm_yday - 1) / 365.25


def _empty(curve: str, cfg: dict) -> dict:
    return {"curve": curve, "label": cfg["label"], "z_label": cfg["z_label"],
            "tenor_years": [], "dates": [], "time_years": [], "z": [],
            "z_min": None, "z_max": None, "color_min": None, "color_max": None,
            "flagged": []}


def _finish(curve, cfg, tenor_grid_days, dates, z, all_values, flagged_list) -> dict:
    vals = np.asarray(all_values) if all_values else np.asarray([0.0])
    return {
        "curve": curve,
        "label": cfg["label"],
        "z_label": cfg["z_label"],
        "tenor_years": (tenor_grid_days / 365.0).round(4).tolist(),
        "dates": dates,
        "time_years": [round(_decimal_year(d), 4) for d in dates],
        "z": z,
        "z_min": round(float(vals.min()), 4),
        "z_max": round(float(vals.max()), 4),
        "color_min": round(float(np.percentile(vals, 2)), 4),
        "color_max": round(float(np.percentile(vals, 98)), 4),
        "flagged": flagged_list,
    }


def _interp_row(by_date, as_of, grid) -> list[float | None]:
    """Interpolate one snapshot onto the shared tenor grid; None past its coverage."""
    tenors, values = by_date[as_of]
    ta, va = np.asarray(tenors), np.asarray(values)
    max_cov = ta.max()
    interp = np.interp(grid, ta, va)
    return [round(float(v), 4) if tg <= max_cov else None for tg, v in zip(grid, interp)]


def _build_table_surface(conn, curve, cfg, tenor_step_days) -> dict:
    rows = conn.execute(
        f"SELECT as_of_date, {cfg['tenor_col']}, {cfg['value_col']} "
        f"FROM {cfg['table']} WHERE {cfg['value_col']} IS NOT NULL "
        f"ORDER BY as_of_date, {cfg['tenor_col']}"
    ).fetchall()
    by_date: dict[str, tuple[list[float], list[float]]] = {}
    for as_of, tenor, value in rows:
        tv = by_date.setdefault(as_of, ([], []))
        tv[0].append(float(tenor))
        tv[1].append(float(value))
    if not by_date:
        return _empty(curve, cfg)

    flagged = suspect_sovereign_dates(conn) if curve == "sovereign_pyg" else {}
    dates = [d for d in sorted(by_date) if d not in flagged]
    if not dates:
        return _empty(curve, cfg)

    grid = np.arange(tenor_step_days, cfg["max_tenor_days"] + 1, tenor_step_days, dtype=float)
    z: list[list[float | None]] = []
    all_values: list[float] = []
    for as_of in dates:
        row = _interp_row(by_date, as_of, grid)
        z.append(row)
        all_values.extend(v for v in row if v is not None)

    # Flagged snapshots carry their data too (with the reason) so the viewer can
    # toggle them on. Color range is computed from the clean data only, so the
    # flagged outliers read as visibly off-scale when shown.
    flagged_list = [{"date": d, "reason": flagged[d],
                     "time_years": round(_decimal_year(d), 4),
                     "z": _interp_row(by_date, d, grid)}
                    for d in sorted(flagged) if d in by_date]
    return _finish(curve, cfg, grid, dates, z, all_values, flagged_list)


def build_corporate_surface(conn: sqlite3.Connection, currency: str,
                            rating: str) -> dict:
    """3D corporate NSS surface for one (currency, rating), on the native 39-tenor
    grid (years). Months where the rating was not published are simply absent."""
    curve = f"corporate_{currency.lower()}_{rating.lower()}"
    cfg = {"label": f"{currency} {rating} Corporate NSS", "z_label": "Zero rate (%)"}
    rows = conn.execute(
        "SELECT as_of_date, tenor_years, zero_rate_pct FROM corporate_curves "
        "WHERE currency = ? AND rating = ? ORDER BY as_of_date, tenor_years",
        (currency, rating)).fetchall()
    if not rows:
        return _empty(curve, cfg)

    by_date: dict[str, dict[float, float]] = {}
    for as_of, tenor, val in rows:
        by_date.setdefault(as_of, {})[tenor] = val
    dates = sorted(by_date)
    tenors = sorted({t for d in by_date.values() for t in d})
    tidx = {t: j for j, t in enumerate(tenors)}

    z: list[list[float | None]] = []
    all_values: list[float] = []
    for d in dates:
        row: list[float | None] = [None] * len(tenors)
        for t, v in by_date[d].items():
            row[tidx[t]] = round(v, 4)
            all_values.append(v)
        z.append(row)

    vals = np.asarray(all_values)
    return {
        "curve": curve, "label": cfg["label"], "z_label": cfg["z_label"],
        "tenor_years": [round(t, 4) for t in tenors],
        "dates": dates, "time_years": [round(_decimal_year(d), 4) for d in dates],
        "z": z,
        "z_min": round(float(vals.min()), 4), "z_max": round(float(vals.max()), 4),
        "color_min": round(float(np.percentile(vals, 2)), 4),
        "color_max": round(float(np.percentile(vals, 98)), 4),
        "flagged": [],
    }


def build_surface(conn: sqlite3.Connection, curve: str = "sovereign_pyg", *,
                  tenor_step_days: int = 30) -> dict:
    if curve not in CURVE_CONFIGS:
        raise ValueError(f"unknown curve {curve!r}; known: {sorted(CURVE_CONFIGS)}")
    cfg = CURVE_CONFIGS[curve]
    return _build_table_surface(conn, curve, cfg, tenor_step_days)
