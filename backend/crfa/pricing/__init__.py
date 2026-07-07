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
from crfa.pricing.discount import (
    Curve,
    CurveError,
    DiscountCurve,
    bond_discount_curve,
    cda_discount_curve,
    continuous_to_eay,
    sovereign_discount_curve,
)
from crfa.pricing.errors import PricingError
from crfa.pricing.risk import (
    cashflow_attribution,
    par_yield_eay,
    price_yield_profile,
    risk_metrics,
)
from crfa.pricing.explain import ExplanationResult, build_explanation
from crfa.pricing.spreads import (
    SpreadResult,
    bond_spreads,
    credit_spread_bps,
    fair_ytm,
    g_spread_bps,
    price_on_curve,
    richness,
    z_spread_bps,
)
from crfa.pricing.ytm import (
    YtmError,
    YtmResult,
    bond_ytm,
    cda_ytm,
    eay_to_nominal,
    nominal_to_eay,
    present_value,
    solve_ytm,
)

__all__ = [
    "ParaguayCalendar", "easter_sunday",
    "CashFlow", "accrual_periods", "accrued_interest", "add_months",
    "bond_cashflows", "cda_cashflows", "dirty_price",
    "MONTHS_PER_PERIOD", "PERIODS_PER_YEAR", "year_fraction",
    "PricingError",
    "cashflow_attribution", "par_yield_eay", "price_yield_profile", "risk_metrics",
    "Curve", "CurveError", "DiscountCurve", "bond_discount_curve",
    "cda_discount_curve", "continuous_to_eay", "sovereign_discount_curve",
    "SpreadResult", "bond_spreads", "credit_spread_bps", "fair_ytm",
    "g_spread_bps", "price_on_curve", "richness", "z_spread_bps",
    "ExplanationResult", "build_explanation",
    "YtmError", "YtmResult", "bond_ytm", "cda_ytm", "eay_to_nominal",
    "nominal_to_eay", "present_value", "solve_ytm",
]
