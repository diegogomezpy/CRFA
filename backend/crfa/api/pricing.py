"""POST /api/price — the RFQ pricing endpoint (build_order.md Step 13).

Assembles the full pricing engine for one request: cash flows (Step 8) → discount
curve (Step 10) → YTM (Step 9) → spreads (Step 11) → bilingual explanation
(Step 12), plus chart data for the UI. Fair-value mode when no price is given;
market mode (with Z-spread + richness) when a clean price is supplied.
"""

from __future__ import annotations

import sqlite3
from datetime import date
from typing import Literal, Optional

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from crfa import config
from crfa.api.deps import get_conn
from crfa.pricing.cashflows import (
    accrued_interest,
    bond_cashflows,
    cda_cashflows,
)
from crfa.pricing.daycount import PERIODS_PER_YEAR
from crfa.pricing.discount import (
    USD_SOVEREIGN_MAX_YEARS,
    bond_discount_curve,
    cda_discount_curve,
    sovereign_discount_curve,
)
from crfa.pricing.errors import PricingError
from crfa.pricing.explain import build_explanation
from crfa.pricing.spreads import bond_spreads, price_on_curve
from crfa.pricing.ytm import eay_to_nominal, solve_ytm

router = APIRouter()

_CHART_TENORS = [0.25, 0.5, 1.0, 2.0, 3.0, 5.0, 7.0, 10.0]


# --- schema ------------------------------------------------------------------

class PriceRequest(BaseModel):
    instrument_type: Literal["bond", "treasury", "cda"]
    issuer_name: Optional[str] = None
    currency: Literal["PYG", "USD"]
    rating: Optional[str] = None
    issuer_type: Optional[Literal["banco", "financiera"]] = None
    face_value: float = Field(gt=0)
    coupon_rate_pct: float = Field(ge=0)
    coupon_frequency: Literal["annual", "semi_annual", "quarterly", "monthly",
                              "bi_monthly", "bi_annual"]
    day_count_convention: Literal["Actual/365", "Actual/360", "30/360"]
    business_day_convention: Literal["next", "previous"] = "next"
    issue_date: date
    maturity_date: date
    settlement_date: date
    clean_price: Optional[float] = None


class CurveRef(BaseModel):
    name: str
    as_of_date: str
    source_url: Optional[str] = None


class ChartPoint(BaseModel):
    tenor_years: float
    rate_pct: float


class BondPosition(BaseModel):
    tenor_years: float
    ytm_pct: float


class ChartData(BaseModel):
    sovereign: list[ChartPoint]
    corporate: list[ChartPoint]
    bond_position: BondPosition


class PriceResponse(BaseModel):
    ytm_eay_pct: float
    ytm_nominal_pct: float
    clean_price_per_100: float          # per 100 of face; curve-implied fair value if no price given
    dirty_price_per_100: float
    accrued_interest_per_100: float
    price_is_fair_value: bool           # True when no market price was supplied
    g_spread_bps: Optional[float]
    z_spread_bps: Optional[float]
    credit_spread_bps: Optional[float]
    pricing_method: str
    confidence: str
    curves_used: list[CurveRef]
    explanation_en: str
    explanation_es: str
    chart_data: ChartData


# --- validation --------------------------------------------------------------

def _validate(req: PriceRequest) -> None:
    if req.instrument_type == "bond":
        if not req.rating:
            raise PricingError("A rating is required to price a bond.",
                               "Se requiere una calificación para cotizar un bono.",
                               code="rating_required")
        # Sub-BBB / unrated are rejected here (also enforced in the curve builder).
        if req.rating not in config.RATINGS_IN_SCOPE:
            raise PricingError(
                f"Rating {req.rating!r} is out of scope — only "
                f"{', '.join(config.RATINGS_IN_SCOPE)} are priced in Phase 1.",
                f"La calificación {req.rating!r} está fuera de alcance — en la Fase 1 "
                f"solo se cotizan {', '.join(config.RATINGS_IN_SCOPE)}.",
                code="unsupported_rating")
    elif req.instrument_type == "cda":
        if not req.issuer_type:
            raise PricingError(
                "An issuer type (banco/financiera) is required to price a CDA.",
                "Se requiere un tipo de emisor (banco/financiera) para cotizar un CDA.",
                code="issuer_type_required")
    # treasury: neither rating nor issuer type — priced off the sovereign curve.

    if req.maturity_date <= req.settlement_date:
        raise PricingError("Maturity date must be after the settlement date.",
                           "La fecha de vencimiento debe ser posterior a la de "
                           "liquidación.", code="maturity_before_settlement")
    if req.maturity_date <= req.issue_date:
        raise PricingError("Maturity date must be after the issue date.",
                           "La fecha de vencimiento debe ser posterior a la de "
                           "emisión.", code="maturity_before_issue")
    if req.clean_price is not None and req.clean_price <= 0:
        raise PricingError("Clean price must be positive.",
                           "El precio limpio debe ser positivo.", code="invalid_price")


# --- assembly ----------------------------------------------------------------

def _round(x: float | None, ndigits: int = 0) -> float | None:
    return None if x is None else round(x, ndigits)


def _chart_data(dc, mat_years: float, ytm: float, instrument_type: str) -> ChartData:
    tenors = sorted(set(_CHART_TENORS) | {round(mat_years, 4)})
    pts = lambda fn: [ChartPoint(tenor_years=t, rate_pct=round(fn(t) * 100, 4))
                      for t in tenors]
    if instrument_type == "cda":
        sovereign, corporate = [], pts(dc.zero_rate)      # deposit curve only
    elif instrument_type == "treasury":
        sovereign, corporate = pts(dc.zero_rate), []      # pure sovereign, no credit line
    else:  # corporate bond: sovereign base + full (corporate) curve
        sovereign, corporate = pts(dc.base.zero_rate), pts(dc.zero_rate)
    return ChartData(sovereign=sovereign, corporate=corporate,
                     bond_position=BondPosition(tenor_years=round(mat_years, 4),
                                                ytm_pct=round(ytm * 100, 2)))


@router.post("/price", response_model=PriceResponse)
def price(req: PriceRequest, conn: sqlite3.Connection = Depends(get_conn)) -> PriceResponse:
    _validate(req)
    mat_years = (req.maturity_date - req.settlement_date).days / 365.0
    dcc = req.day_count_convention

    if req.instrument_type == "cda":
        flows = cda_cashflows(req.face_value, req.coupon_rate_pct, req.issue_date,
                              req.maturity_date, req.coupon_frequency, dcc,
                              business_day_convention=req.business_day_convention)
        dc = cda_discount_curve(conn, req.currency, req.issuer_type)
    else:  # bond or treasury: same cash flows, different discount curve
        flows = bond_cashflows(req.face_value, req.coupon_rate_pct, req.issue_date,
                               req.maturity_date, req.coupon_frequency, dcc,
                               business_day_convention=req.business_day_convention)
        dc = (sovereign_discount_curve(conn, req.currency)
              if req.instrument_type == "treasury"
              else bond_discount_curve(conn, req.currency, req.rating))

    accrued = accrued_interest(req.settlement_date, req.issue_date, req.maturity_date,
                               req.coupon_rate_pct, req.face_value,
                               req.coupon_frequency, dcc)
    # Prices are quoted per 100 of face (clean_price validation is 1..200), while
    # the cash flows and accrued are in face-value units. Normalise between them.
    scale = req.face_value / 100.0
    accrued_100 = accrued / scale
    has_price = req.clean_price is not None
    if has_price:
        clean_100 = req.clean_price
        dirty_100 = clean_100 + accrued_100
        dirty = dirty_100 * scale                                   # face units, for the solver
    else:
        dirty = price_on_curve(dc, flows, req.settlement_date)      # face units
        dirty_100 = dirty / scale
        clean_100 = dirty_100 - accrued_100

    ytm = solve_ytm(flows, req.settlement_date, dirty)
    nominal = eay_to_nominal(ytm, PERIODS_PER_YEAR[req.coupon_frequency])
    spreads = bond_spreads(dc, flows, req.settlement_date, mat_years, ytm,
                           market_dirty=dirty if has_price else None)

    proxy_applies = (req.instrument_type in ("bond", "treasury")
                     and req.currency == "USD" and mat_years > USD_SOVEREIGN_MAX_YEARS)
    tier = {"bond": "FULL_MODEL", "treasury": "TREASURY", "cda": "CDA"}[req.instrument_type]
    expl = build_explanation(
        tier=tier, currency=req.currency, ytm_eay=ytm, ytm_nominal=nominal,
        as_of_dates=dc.as_of_dates, valuation_date=req.settlement_date,
        rating=req.rating, institution_type=req.issuer_type, spreads=spreads,
        has_market_price=has_price, proxy_applies=proxy_applies)

    return PriceResponse(
        ytm_eay_pct=round(ytm * 100, 2),
        ytm_nominal_pct=round(nominal * 100, 2),
        clean_price_per_100=round(clean_100, 4),
        dirty_price_per_100=round(dirty_100, 4),
        accrued_interest_per_100=round(accrued_100, 4),
        price_is_fair_value=not has_price,
        g_spread_bps=_round(spreads.g_spread_bps),
        z_spread_bps=_round(spreads.z_spread_bps),
        credit_spread_bps=_round(spreads.credit_spread_bps),
        pricing_method=expl.pricing_method, confidence=expl.confidence,
        curves_used=[CurveRef(**c) for c in expl.curves_used],
        explanation_en=expl.explanation_en, explanation_es=expl.explanation_es,
        chart_data=_chart_data(dc, mat_years, ytm, req.instrument_type))
