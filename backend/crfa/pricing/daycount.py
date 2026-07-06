"""Day-count conventions and coupon-frequency maps (build_order.md Step 8).

Per decisions.md the day-count convention drives **accrued-interest** accrual
factors only; the YTM compounding base is Actual/365 regardless (Step 9). Three
conventions are supported: ``Actual/365``, ``Actual/360`` and ``30/360`` (US /
NASD variant).

Coupon frequencies (api/endpoints.md) map to a fixed number of months per
period. ``bi_monthly`` is read as *every two months* (6×/yr, distinct from the
listed ``monthly``) and ``bi_annual`` as *every two years* (biennial, distinct
from ``semi_annual`` = twice a year).
"""

from __future__ import annotations

from datetime import date

DAY_COUNTS = ("Actual/365", "Actual/360", "30/360")

MONTHS_PER_PERIOD = {
    "annual": 12,
    "semi_annual": 6,
    "quarterly": 3,
    "monthly": 1,
    "bi_monthly": 2,
    "bi_annual": 24,
}

# Coupon periods per year (12 / months-per-period); bi_annual is 0.5.
PERIODS_PER_YEAR = {f: 12 / m for f, m in MONTHS_PER_PERIOD.items()}


def _thirty_360_days(start: date, end: date) -> int:
    """Day count between two dates under the US (NASD) 30/360 convention."""
    d1, d2 = start.day, end.day
    if d1 == 31:
        d1 = 30
    if d2 == 31 and d1 == 30:
        d2 = 30
    return 360 * (end.year - start.year) + 30 * (end.month - start.month) + (d2 - d1)


def year_fraction(start: date, end: date, convention: str) -> float:
    """Accrual factor (in years) between ``start`` and ``end`` for a convention."""
    if end < start:
        raise ValueError(f"end {end} precedes start {start}")
    if convention == "Actual/365":
        return (end - start).days / 365.0
    if convention == "Actual/360":
        return (end - start).days / 360.0
    if convention == "30/360":
        return _thirty_360_days(start, end) / 360.0
    raise ValueError(f"unknown day_count_convention {convention!r}; "
                     f"expected one of {DAY_COUNTS}")
