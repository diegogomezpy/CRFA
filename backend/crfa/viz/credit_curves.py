"""Build the corporate credit yield curves (2D) for a given period.

Corporate curves currently have a single stored period, so the natural view is
the classic yield curve: tenor x rate, one line per rating, per currency. Returns
a JSON-serializable dict; used by the HTML exporter (and later the API/frontend).
Read-only.
"""

from __future__ import annotations

import sqlite3

RATING_ORDER = ["AAA", "AA", "A", "BBB"]


def build_credit_curves(conn: sqlite3.Connection, as_of: str | None = None) -> dict:
    if as_of is None:
        row = conn.execute("SELECT MAX(as_of_date) FROM corporate_curves").fetchone()
        as_of = row[0] if row else None
    if not as_of:
        return {"as_of": None, "currencies": {}}

    out: dict[str, dict] = {}
    rows = conn.execute(
        "SELECT currency, rating, tenor_years, zero_rate_pct FROM corporate_curves "
        "WHERE as_of_date = ? ORDER BY currency, rating, tenor_years",
        (as_of,),
    ).fetchall()
    for currency, rating, tenor, rate in rows:
        cur = out.setdefault(currency, {})
        r = cur.setdefault(rating, {"tenor_years": [], "rate_pct": []})
        r["tenor_years"].append(tenor)
        r["rate_pct"].append(rate)

    # Order ratings AAA->BBB within each currency.
    ordered = {
        cur: {rt: series[rt] for rt in RATING_ORDER if rt in series}
        for cur, series in out.items()
    }
    return {"as_of": as_of, "currencies": ordered}
