"""Unit tests for spread calculations."""

from datetime import date

import numpy as np
import pytest

from crfa.pricing.cashflows import bond_cashflows
from crfa.pricing.discount import Curve, DiscountCurve
from crfa.pricing.errors import PricingError
from crfa.pricing.spreads import (
    bond_spreads,
    credit_spread_bps,
    fair_ytm,
    g_spread_bps,
    price_on_curve,
    richness,
    z_spread_bps,
)
from crfa.pricing.ytm import solve_ytm

_SETTLE = date(2020, 1, 15)
_MATURITY = date(2025, 1, 15)
_MAT_YEARS = (_MATURITY - _SETTLE).days / 365.0


def _flat_curve(rate, label="c", lo=0.1, hi=10.0):
    return Curve(np.array([lo, hi]), np.array([rate, rate]), label)


def _bond_curve(sov_rate=0.05, spread_rate=0.03):
    base = _flat_curve(sov_rate, "sovereign")
    spread = Curve(np.array([0.5, 10.0]), np.array([spread_rate, spread_rate]), "spread")
    return DiscountCurve(base=base, spread=spread, currency="PYG",
                         label="PYG A bond", kind="bond",
                         as_of_dates={"sovereign": "2020-01-10", "corporate": "2020-01-01"})


def _flows():
    return bond_cashflows(100, 9.0, _SETTLE, _MATURITY, "semi_annual", "Actual/365")


# --- G-spread ----------------------------------------------------------------

def test_g_spread_manual():
    base = _flat_curve(0.05)
    assert g_spread_bps(0.09, base, _MAT_YEARS) == pytest.approx(400.0)   # (9%-5%)*1e4


# --- credit spread -----------------------------------------------------------

def test_credit_spread_equals_curve_spread_at_maturity():
    dc = _bond_curve(spread_rate=0.028)
    assert credit_spread_bps(dc, _MAT_YEARS) == pytest.approx(280.0)      # 2.8% -> 280bps


def test_credit_spread_na_for_cda():
    dc = DiscountCurve(base=_flat_curve(0.07), spread=None, currency="PYG",
                       label="CDA", kind="cda")
    assert credit_spread_bps(dc, _MAT_YEARS) is None


# --- Z-spread ----------------------------------------------------------------

def test_z_spread_recovers_known_spread():
    # Price the bond at sovereign + a known 400bps constant spread, recover it.
    base = _flat_curve(0.05)
    flows = _flows()
    target = 0.04
    market = sum(cf.amount / (1 + base.zero_rate((cf.date - _SETTLE).days / 365) + target)
                 ** ((cf.date - _SETTLE).days / 365)
                 for cf in flows if cf.date > _SETTLE)
    z = z_spread_bps(flows, _SETTLE, market, base)
    assert z == pytest.approx(400.0, abs=1e-4)


def test_z_spread_requires_positive_price():
    with pytest.raises(PricingError) as ei:
        z_spread_bps(_flows(), _SETTLE, 0.0, _flat_curve(0.05))
    assert ei.value.code == "zspread_invalid_price"
    assert ei.value.error_en and ei.value.error_es


# --- richness / cheapness ----------------------------------------------------

def test_richness_directions():
    assert richness(450.0, 300.0)[1] == "cheap"     # market wider than fair
    assert richness(200.0, 300.0)[1] == "rich"      # market tighter than fair
    assert richness(300.4, 300.0)[1] == "fair"      # within tolerance
    assert richness(None, 300.0) == (None, None)    # N/A propagates


# --- orchestrator ------------------------------------------------------------

def test_bond_spreads_without_price_z_is_na():
    dc = _bond_curve()
    flows = _flows()
    ytm = fair_ytm(dc, flows, _SETTLE)
    res = bond_spreads(dc, flows, _SETTLE, _MAT_YEARS, ytm)
    assert res.z_spread_bps is None and res.richness_cheapness_bps is None
    assert res.assessment is None
    # Fair mode: G-spread ~ credit spread (both ~300bps on flat curves).
    assert res.credit_spread_bps == pytest.approx(300.0)
    assert res.g_spread_bps == pytest.approx(300.0, abs=5.0)


def test_bond_spreads_with_price_cheap_and_rich():
    dc = _bond_curve(sov_rate=0.05, spread_rate=0.03)
    flows = _flows()
    ytm = fair_ytm(dc, flows, _SETTLE)
    fair = price_on_curve(dc, flows, _SETTLE)

    # A market price below fair -> wider Z-spread -> cheap.
    cheap = bond_spreads(dc, flows, _SETTLE, _MAT_YEARS, ytm, market_dirty=fair * 0.97)
    assert cheap.z_spread_bps > cheap.credit_spread_bps
    assert cheap.richness_cheapness_bps > 0 and cheap.assessment == "cheap"

    # A market price above fair -> tighter Z-spread -> rich.
    rich = bond_spreads(dc, flows, _SETTLE, _MAT_YEARS, ytm, market_dirty=fair * 1.03)
    assert rich.z_spread_bps < rich.credit_spread_bps
    assert rich.richness_cheapness_bps < 0 and rich.assessment == "rich"

    # At exactly fair price, Z-spread ~ credit spread.
    at_fair = bond_spreads(dc, flows, _SETTLE, _MAT_YEARS, ytm, market_dirty=fair)
    assert at_fair.z_spread_bps == pytest.approx(at_fair.credit_spread_bps, abs=1.0)


def test_cda_has_no_spreads():
    dc = DiscountCurve(base=_flat_curve(0.08), spread=None, currency="PYG",
                       label="CDA", kind="cda")
    res = bond_spreads(dc, _flows(), _SETTLE, _MAT_YEARS, 0.085, market_dirty=99.0)
    assert res == res.__class__(None, None, None, None, None)


def test_fair_ytm_consistent_with_price_on_curve():
    dc = _bond_curve()
    flows = _flows()
    fair = price_on_curve(dc, flows, _SETTLE)
    ytm = fair_ytm(dc, flows, _SETTLE)
    # Re-pricing at the fair YTM (flat discount) recovers the fair dirty price.
    assert solve_ytm(flows, _SETTLE, fair) == pytest.approx(ytm, abs=1e-9)
