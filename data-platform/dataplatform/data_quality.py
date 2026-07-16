"""Data-quality flags for stored curves.

Computed on read — raw ingested rows are never mutated (preserving the
append-only "mirror the source" design). Downstream consumers (the surface
viz, the future curve explorer, analytics) call these to hide or mark
snapshots that are almost certainly source-side artifacts.
"""

from __future__ import annotations

import sqlite3

# Sovereign PYG zero yields above this are economically implausible given
# Paraguay's policy-rate regime (BCP TPM peaked ~8.5%; 10y guaraní bonds price
# ~8.5%). Values above it flag a likely BCP curve-fit artifact — e.g. the
# 2023-01-25 long end reaching 17.1% for a single month before reverting to
# ~8.5%, confirmed against the LRM auction (364d = 9.38% = that month's 1y).
SOVEREIGN_MAX_PLAUSIBLE_YIELD_PCT = 14.0


def suspect_sovereign_dates(
    conn: sqlite3.Connection,
    ceiling: float = SOVEREIGN_MAX_PLAUSIBLE_YIELD_PCT,
) -> dict[str, str]:
    """Sovereign PYG snapshots whose max yield exceeds the plausibility ceiling.

    Returns {as_of_date: reason}. General rule (not a hardcoded date), so future
    anomalous months are caught automatically.
    """
    rows = conn.execute(
        "SELECT as_of_date, MAX(yield_pct) FROM sovereign_pyg_zero "
        "GROUP BY as_of_date HAVING MAX(yield_pct) > ?",
        (ceiling,),
    ).fetchall()
    return {
        r[0]: (f"max yield {r[1]:.2f}% exceeds plausible ceiling "
               f"{ceiling:.0f}% — likely curve-fit artifact")
        for r in rows
    }
