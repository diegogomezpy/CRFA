"""Spread calculations (build_order.md Step 11).

Three trader-facing spreads, all in basis points, built on the Step 10 discount
curves and the Step 9 YTM solver (everything EAY / Actual/365):

* **G-spread** — YTM minus the sovereign zero yield at the bond's (remaining)
  maturity tenor. A quick, single-point spread.
* **Credit spread** — the curve-based *fair* spread: the corporate NSS zero minus
  the sovereign zero at the maturity tenor. This is exactly the spread layer of
  the bond discount curve (decisions.md: sovereign + credit-spread layer).
* **Z-spread** — the *constant* spread added to every point of the sovereign zero
  curve that reprices the bond to its **market** dirty price. Requires a market
  price; otherwise N/A.

**Richness / cheapness** = Z-spread − credit spread. The market demands a wider
spread than the curve's fair credit spread (Z > credit) ⇒ the bond is **cheap**
(yields more than fair); Z < credit ⇒ **rich**.

CDAs are priced directly off the deposit-rate curve with no sovereign base or
credit layer, so all three spreads are N/A for them (YTM only).

The Z-spread's sovereign base is the discount curve's ``base`` — for USD past 3y
that is the AA-corporate proxy (Step 10), so the same proxy flag applies.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from scipy.optimize import brentq

from crfa.pricing.cashflows import CashFlow
from crfa.pricing.discount import Curve, DiscountCurve
from crfa.pricing.errors import PricingError
from crfa.pricing.ytm import solve_ytm

_BPS = 10000.0
_DAYS_PER_YEAR = 365.0
_ZS_LOW = -0.9        # -9,000 bps (keeps 1 + base + zs > 0 for positive bases)
_ZS_HIGH = 1.0        # +10,000 bps
_XTOL = 1e-12
_FAIR_TOL_BPS = 1.0   # |Z - credit| under this reads as "fair"


def _pv(cashflows: list[CashFlow], settlement: date, rate_at) -> float:
    """PV of cash flows after settlement, discounting at EAY ``rate_at(t)``."""
    pv = 0.0
    for cf in cashflows:
        t = (cf.date - settlement).days / _DAYS_PER_YEAR
        if t > 0:
            pv += cf.amount / (1.0 + rate_at(t)) ** t
    return pv


def price_on_curve(discount_curve: DiscountCurve, cashflows: list[CashFlow],
                   settlement: date) -> float:
    """Fair dirty price: cash flows discounted on the full bond discount curve."""
    return _pv(cashflows, settlement, discount_curve.zero_rate)


def fair_ytm(discount_curve: DiscountCurve, cashflows: list[CashFlow],
             settlement: date) -> float:
    """Curve-implied fair YTM (EAY): price on the curve, then back out the yield."""
    return solve_ytm(cashflows, settlement, price_on_curve(discount_curve, cashflows,
                                                           settlement))


def g_spread_bps(ytm_eay: float, base_curve: Curve, maturity_years: float) -> float:
    """YTM minus the sovereign zero yield at the maturity tenor (bps)."""
    return (ytm_eay - base_curve.zero_rate(maturity_years)) * _BPS


def credit_spread_bps(discount_curve: DiscountCurve, maturity_years: float) -> float | None:
    """Curve fair credit spread at the maturity tenor (bps); None for CDAs."""
    if discount_curve.spread is None:
        return None
    return discount_curve.spread.zero_rate(maturity_years) * _BPS


def z_spread_bps(cashflows: list[CashFlow], settlement: date, market_dirty: float,
                 base_curve: Curve) -> float:
    """Constant spread over the sovereign base that reprices to ``market_dirty`` (bps)."""
    if market_dirty <= 0:
        raise PricingError(
            "A positive market price is required to solve the Z-spread.",
            "Se requiere un precio de mercado positivo para calcular el Z-spread.",
            code="zspread_invalid_price")
    future = [cf for cf in cashflows
              if (cf.date - settlement).days / _DAYS_PER_YEAR > 0]
    if not future:
        raise PricingError(
            "No cash flows fall after the settlement date.",
            "No hay flujos de caja posteriores a la fecha de liquidación.",
            code="zspread_no_cashflows")

    def f(zs: float) -> float:
        return _pv(future, settlement, lambda t: base_curve.zero_rate(t) + zs) - market_dirty

    try:
        zs = brentq(f, _ZS_LOW, _ZS_HIGH, xtol=_XTOL, maxiter=200)
    except (ValueError, RuntimeError) as exc:
        raise PricingError(
            "Z-spread solver did not converge — check the market price.",
            "El cálculo del Z-spread no convergió — verifique el precio de mercado.",
            code="zspread_no_convergence") from exc
    return zs * _BPS


def richness(z_bps: float | None, credit_bps: float | None,
             *, fair_tol_bps: float = _FAIR_TOL_BPS) -> tuple[float | None, str | None]:
    """(Z − credit, assessment). Positive ⇒ cheap, negative ⇒ rich, ~0 ⇒ fair."""
    if z_bps is None or credit_bps is None:
        return None, None
    rc = z_bps - credit_bps
    if abs(rc) < fair_tol_bps:
        return rc, "fair"
    return rc, ("cheap" if rc > 0 else "rich")


@dataclass(frozen=True)
class SpreadResult:
    g_spread_bps: float | None
    z_spread_bps: float | None
    credit_spread_bps: float | None
    richness_cheapness_bps: float | None    # Z − credit; + cheap, − rich
    assessment: str | None                  # "cheap" | "rich" | "fair" | None


def bond_spreads(discount_curve: DiscountCurve, cashflows: list[CashFlow],
                 settlement: date, maturity_years: float, ytm_eay: float,
                 *, market_dirty: float | None = None) -> SpreadResult:
    """All spreads for a bond. ``market_dirty`` None ⇒ Z-spread (and richness) N/A."""
    if discount_curve.kind == "cda":
        return SpreadResult(None, None, None, None, None)   # CDAs: YTM only

    g = round(g_spread_bps(ytm_eay, discount_curve.base, maturity_years), 1)
    credit = credit_spread_bps(discount_curve, maturity_years)
    credit = round(credit, 1) if credit is not None else None

    if market_dirty is None:
        return SpreadResult(g, None, credit, None, None)

    z = round(z_spread_bps(cashflows, settlement, market_dirty, discount_curve.base), 1)
    rc, assessment = richness(z, credit)
    return SpreadResult(g, z, credit, round(rc, 1) if rc is not None else None,
                        assessment)
