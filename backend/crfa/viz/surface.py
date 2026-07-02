"""Build a 3D yield-curve-over-time surface payload for the frontend.

Produces the data for an interactive Plotly surface with axes
tenor (X) x as-of date (Y) x yield % (Z):

* Each stored snapshot is evaluated on a shared tenor grid via linear
  interpolation, but only within that snapshot's own tenor coverage — beyond it
  the cell is ``None`` (a genuine hole). Older BCP curves are shorter, so the
  long-tenor/old-date corner is legitimately empty.
* Surface rows are the real as-of dates. Plotly draws linear quads between
  adjacent rows, which *is* the linear interpolation between periods. The
  frontend also overlays each row as an emphasized "rib" line so the actual
  observation dates stand out.

Read-only. Returns a JSON-serializable dict.
"""

from __future__ import annotations

import sqlite3
from datetime import date

import numpy as np

from crfa.data_quality import suspect_sovereign_dates

# Config for the curves we can currently surface. Extensible: add USD sovereign,
# corporate (by rating), and CDA here once those tables are populated.
CURVE_CONFIGS = {
    "sovereign_pyg": {
        "table": "sovereign_pyg_zero",
        "tenor_col": "plazo_days",
        "value_col": "yield_pct",
        "tenor_unit_days": 1,          # tenor stored in days
        "label": "PYG Sovereign Zero",
    },
}


def _decimal_year(iso: str) -> float:
    y, m, d = (int(x) for x in iso.split("-"))
    day_of_year = date(y, m, d).timetuple().tm_yday
    return y + (day_of_year - 1) / 365.25


def build_surface(
    conn: sqlite3.Connection,
    curve: str = "sovereign_pyg",
    *,
    tenor_step_days: int = 30,
    max_tenor_days: int = 3650,
) -> dict:
    """Assemble the surface payload for ``curve``.

    ``tenor_step_days`` sets the shared tenor grid resolution (default: monthly
    steps, ~121 columns to 10y). ``max_tenor_days`` caps the long end.
    """
    if curve not in CURVE_CONFIGS:
        raise ValueError(f"unknown curve {curve!r}; known: {sorted(CURVE_CONFIGS)}")
    cfg = CURVE_CONFIGS[curve]

    rows = conn.execute(
        f"SELECT as_of_date, {cfg['tenor_col']}, {cfg['value_col']} "
        f"FROM {cfg['table']} "
        f"WHERE {cfg['value_col']} IS NOT NULL "
        f"ORDER BY as_of_date, {cfg['tenor_col']}"
    ).fetchall()

    # Group tenor/value arrays per snapshot date.
    by_date: dict[str, tuple[list[float], list[float]]] = {}
    for as_of, tenor_raw, value in rows:
        t_days = float(tenor_raw) * cfg["tenor_unit_days"]
        tv = by_date.setdefault(as_of, ([], []))
        tv[0].append(t_days)
        tv[1].append(float(value))

    # Data-quality flag: exclude suspect snapshots (source-side fit artifacts)
    # from the surface, but report them so the UI can note what was hidden.
    flagged = suspect_sovereign_dates(conn) if curve == "sovereign_pyg" else {}
    dates = [d for d in sorted(by_date) if d not in flagged]
    flagged_list = [{"date": d, "reason": r} for d, r in sorted(flagged.items())]

    if not dates:
        return {
            "curve": curve, "label": cfg["label"],
            "tenor_years": [], "dates": [], "time_years": [], "z": [],
            "z_min": None, "z_max": None, "flagged": flagged_list,
        }

    tenor_grid_days = np.arange(tenor_step_days, max_tenor_days + 1, tenor_step_days,
                                dtype=float)
    tenor_years = (tenor_grid_days / 365.0).round(4).tolist()

    z: list[list[float | None]] = []
    all_values: list[float] = []
    for as_of in dates:
        tenors, values = by_date[as_of]
        tenors_arr = np.asarray(tenors)
        values_arr = np.asarray(values)
        max_cov = tenors_arr.max()
        interp = np.interp(tenor_grid_days, tenors_arr, values_arr)
        # Blank out cells beyond this snapshot's actual coverage.
        row: list[float | None] = []
        for tg, val in zip(tenor_grid_days, interp):
            if tg <= max_cov:
                v = round(float(val), 4)
                row.append(v)
                all_values.append(v)
            else:
                row.append(None)
        z.append(row)

    vals = np.asarray(all_values) if all_values else np.asarray([0.0])
    # Robust color range (2nd-98th pct) so a single extreme snapshot (e.g. the
    # 2023-01 long end near 17%) doesn't flatten the gradient. z_min/z_max keep
    # the true range for reference.
    color_min = round(float(np.percentile(vals, 2)), 4)
    color_max = round(float(np.percentile(vals, 98)), 4)

    return {
        "curve": curve,
        "label": cfg["label"],
        "tenor_years": tenor_years,
        "dates": dates,
        "time_years": [round(_decimal_year(d), 4) for d in dates],
        "z": z,
        "z_min": round(float(vals.min()), 4),
        "z_max": round(float(vals.max()), 4),
        "color_min": color_min,
        "color_max": color_max,
        "flagged": flagged_list,
    }
