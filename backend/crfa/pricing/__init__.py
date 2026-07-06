"""Pricing engine layer.

Cash flow generation, YTM solver, discount curve construction, spread
calculations, and the bilingual explanation engine (build_order.md Steps 8-12).
Read-only with respect to the database.
"""

from crfa.pricing.calendar import ParaguayCalendar, easter_sunday
from crfa.pricing.cashflows import (
    CashFlow,
    accrual_periods,
    accrued_interest,
    add_months,
    bond_cashflows,
    cda_cashflows,
    dirty_price,
)
from crfa.pricing.daycount import (
    MONTHS_PER_PERIOD,
    PERIODS_PER_YEAR,
    year_fraction,
)

__all__ = [
    "ParaguayCalendar", "easter_sunday",
    "CashFlow", "accrual_periods", "accrued_interest", "add_months",
    "bond_cashflows", "cda_cashflows", "dirty_price",
    "MONTHS_PER_PERIOD", "PERIODS_PER_YEAR", "year_fraction",
]
