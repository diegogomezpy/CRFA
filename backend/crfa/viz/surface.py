"""Build 3D "curve over time" surface payloads for the frontend.

Supports three curves (axes: tenor x as-of date x value):

* ``sovereign_pyg`` — PYG sovereign zero yields (from the DB table).
* ``fx_forward``    — PYG/USD forward price (from the DB table).
* ``usd_sovereign`` — the CIP-implied USD sovereign zero curve, derived on the
  fly from PYG zero + FX forward for each sovereign date (the DB stores only the
  latest USD snapshot; see sovereign_usd.py). Derived from a >=90-day tenor to
  avoid the ultra-short annualization blowup; genuinely negative local-USD rates
  in low-rate periods (2020-21) are kept, numerical blowups are excluded. This
  view is illustrative — it visualises the instability discussed in Step 4.

Each snapshot is evaluated on a shared tenor grid via linear interpolation, with
genuine coverage holes left as ``None``. Read-only; returns JSON-serializable
dicts. The payload carries ``z_label`` so the frontend labels the axis/colorbar.
"""

from __future__ import annotations

import sqlite3
from datetime import date

import numpy as np

from crfa.data_quality import suspect_sovereign_dates
from crfa.ingestion.sovereign_usd import (
    _aligned_fx_date,
    _fx_snapshot,
    _pyg_snapshot,
    derive_curve,
)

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
        "kind": "derived_usd",
        "label": "USD Sovereign Zero (CIP-implied)",
        "z_label": "Yield (%)",
        "max_tenor_days": 1095,
        "min_tenor_days": 90,       # avoid the ultra-short CIP blowup
    },
}

# A derived USD snapshot is discarded if any grid value falls outside this band —
# those are numerical blowups, not the (kept) economic negatives of 2020-21.
_USD_PLAUSIBLE = (-15.0, 20.0)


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
    flagged_list = [{"date": d, "reason": r} for d, r in sorted(flagged.items())]
    if not dates:
        return _empty(curve, cfg)

    grid = np.arange(tenor_step_days, cfg["max_tenor_days"] + 1, tenor_step_days, dtype=float)
    z: list[list[float | None]] = []
    all_values: list[float] = []
    for as_of in dates:
        tenors, values = by_date[as_of]
        ta, va = np.asarray(tenors), np.asarray(values)
        max_cov = ta.max()
        interp = np.interp(grid, ta, va)
        row: list[float | None] = []
        for tg, v in zip(grid, interp):
            if tg <= max_cov:
                row.append(round(float(v), 4)); all_values.append(round(float(v), 4))
            else:
                row.append(None)
        z.append(row)
    return _finish(curve, cfg, grid, dates, z, all_values, flagged_list)


def _build_usd_surface(conn, curve, cfg, tenor_step_days) -> dict:
    sov_dates = [r[0] for r in conn.execute(
        "SELECT DISTINCT as_of_date FROM sovereign_pyg_zero ORDER BY as_of_date")]
    if not sov_dates:
        return _empty(curve, cfg)

    grid = np.arange(cfg["min_tenor_days"], cfg["max_tenor_days"] + 1,
                     tenor_step_days, dtype=float)
    lo, hi = _USD_PLAUSIBLE
    dates: list[str] = []
    z: list[list[float | None]] = []
    all_values: list[float] = []
    flagged_list: list[dict] = []

    for sd in sov_dates:
        fx_date = _aligned_fx_date(conn, sd)
        if not fx_date:
            continue
        usd = derive_curve(_pyg_snapshot(conn, sd), _fx_snapshot(conn, fx_date))
        pts = sorted((d, v) for d, v in usd.items() if d >= cfg["min_tenor_days"])
        if len(pts) < 5:
            continue
        days = np.asarray([d for d, _ in pts], dtype=float)
        vals = np.asarray([v for _, v in pts])
        max_cov = days.max()
        interp = np.interp(grid, days, vals)
        row = [round(float(v), 4) if tg <= max_cov else None for tg, v in zip(grid, interp)]
        present = [v for v in row if v is not None]
        if present and (min(present) < lo or max(present) > hi):
            flagged_list.append({"date": sd, "reason": "CIP numerical blowup — excluded"})
            continue
        dates.append(sd)
        z.append(row)
        all_values.extend(present)

    if not dates:
        return _empty(curve, cfg)
    return _finish(curve, cfg, grid, dates, z, all_values, flagged_list)


def build_surface(conn: sqlite3.Connection, curve: str = "sovereign_pyg", *,
                  tenor_step_days: int = 30) -> dict:
    if curve not in CURVE_CONFIGS:
        raise ValueError(f"unknown curve {curve!r}; known: {sorted(CURVE_CONFIGS)}")
    cfg = CURVE_CONFIGS[curve]
    if cfg["kind"] == "derived_usd":
        return _build_usd_surface(conn, curve, cfg, tenor_step_days)
    return _build_table_surface(conn, curve, cfg, tenor_step_days)
