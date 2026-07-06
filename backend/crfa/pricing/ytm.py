"""Yield-to-maturity solver (build_order.md Step 9).

Solves for the yield ``y`` that equates the present value of an instrument's
future cash flows to its dirty (invoice) price:

    dirty_price = Σ  CF_i / (1 + y) ** t_i

``y`` is an **Effective Annual Yield (EAY)** and ``t_i`` is the time from
settlement to cash flow ``i`` in years on an **Actual/365** basis — the discount
base is Actual/365 regardless of the instrument's accrual day-count convention
(decisions.md). All internal work is in EAY; a nominal-rate view (compounded at
the coupon frequency) is provided for display only.

The present value is strictly decreasing in ``y``, so a sign-bracketed Brent
root-find converges to the unique yield. Failures (non-positive price, no future
cash flows, or no convergence) raise ``YtmError`` carrying English + Spanish
messages for the API error contract (api/endpoints.md).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from scipy.optimize import brentq

from crfa.pricing.cashflows import (
    CashFlow,
    accrued_interest,
    bond_cashflows,
    cda_cashflows,
    dirty_price,
)
from crfa.pricing.daycount import PERIODS_PER_YEAR

DISCOUNT_BASIS_DAYS = 365.0     # Actual/365 compounding base (decisions.md)
_Y_LOW = -0.9999                # ~ -100% yield (PV -> +inf)
_Y_HIGH = 100.0                 # 10,000% yield (PV -> 0)
_XTOL = 1e-12                   # << 0.01 bps (1e-6) tolerance target


class YtmError(Exception):
    """Bilingual pricing error mapped to the API's error_en/error_es contract."""

    def __init__(self, error_en: str, error_es: str, code: str = "ytm_no_convergence"):
        super().__init__(error_en)
        self.error_en = error_en
        self.error_es = error_es
        self.code = code


@dataclass(frozen=True)
class YtmResult:
    ytm_eay: float            # effective annual yield (decimal)
    ytm_nominal: float        # nominal annual rate at the coupon frequency (decimal)
    periods_per_year: float
    dirty_price: float
    accrued_interest: float


def _years(settlement: date, when: date) -> float:
    return (when - settlement).days / DISCOUNT_BASIS_DAYS


def present_value(cashflows: list[CashFlow], settlement: date, y: float) -> float:
    """PV of the cash flows strictly after settlement, discounted at EAY ``y``."""
    pv = 0.0
    for cf in cashflows:
        t = _years(settlement, cf.date)
        if t > 0:
            pv += cf.amount / (1.0 + y) ** t
    return pv


def solve_ytm(cashflows: list[CashFlow], settlement: date, dirty: float) -> float:
    """EAY that prices ``cashflows`` to ``dirty``. Raises YtmError on failure."""
    if dirty <= 0:
        raise YtmError(
            "Dirty price must be positive to solve for YTM.",
            "El precio sucio debe ser positivo para calcular la YTM.",
            code="ytm_invalid_price")
    if not any(_years(settlement, cf.date) > 0 for cf in cashflows):
        raise YtmError(
            "No cash flows fall after the settlement date.",
            "No hay flujos de caja posteriores a la fecha de liquidación.",
            code="ytm_no_cashflows")

    def f(y: float) -> float:
        return present_value(cashflows, settlement, y) - dirty

    try:
        return brentq(f, _Y_LOW, _Y_HIGH, xtol=_XTOL, maxiter=200)
    except (ValueError, RuntimeError) as exc:
        raise YtmError(
            "YTM solver did not converge — check instrument inputs.",
            "El solver de YTM no convergió — verifique los datos del instrumento.",
        ) from exc


def eay_to_nominal(eay: float, periods_per_year: float) -> float:
    """Nominal annual rate compounded ``periods_per_year`` times, equivalent to EAY."""
    m = periods_per_year
    return m * ((1.0 + eay) ** (1.0 / m) - 1.0)


def nominal_to_eay(nominal: float, periods_per_year: float) -> float:
    """Inverse of ``eay_to_nominal``."""
    m = periods_per_year
    return (1.0 + nominal / m) ** m - 1.0


def bond_ytm(face: float, coupon_rate_pct: float, issue: date, maturity: date,
             frequency: str, convention: str, settlement: date, clean_price: float,
             *, calendar=None, business_day_convention: str = "next") -> YtmResult:
    """Solve a bullet bond's YTM from its clean price."""
    flows = bond_cashflows(face, coupon_rate_pct, issue, maturity, frequency,
                           convention, calendar=calendar,
                           business_day_convention=business_day_convention)
    accrued = accrued_interest(settlement, issue, maturity, coupon_rate_pct, face,
                               frequency, convention)
    dirty = dirty_price(clean_price, accrued)
    eay = solve_ytm(flows, settlement, dirty)
    ppy = PERIODS_PER_YEAR[frequency]
    return YtmResult(eay, eay_to_nominal(eay, ppy), ppy, dirty, accrued)


def cda_ytm(principal: float, rate_pct: float, issue: date, maturity: date,
            frequency: str, convention: str, settlement: date, price: float,
            *, calendar=None, business_day_convention: str = "next") -> YtmResult:
    """Solve a CDA's YTM from its price (accrued handled as for a coupon instrument)."""
    flows = cda_cashflows(principal, rate_pct, issue, maturity, frequency,
                          convention, calendar=calendar,
                          business_day_convention=business_day_convention)
    accrued = accrued_interest(settlement, issue, maturity, rate_pct, principal,
                               frequency, convention)
    dirty = dirty_price(price, accrued)
    eay = solve_ytm(flows, settlement, dirty)
    ppy = PERIODS_PER_YEAR[frequency]
    return YtmResult(eay, eay_to_nominal(eay, ppy), ppy, dirty, accrued)
