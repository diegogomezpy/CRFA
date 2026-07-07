"""Unit tests for rate-risk analytics."""

from datetime import date

import numpy as np
import pytest

from crfa.pricing.cashflows import bond_cashflows
from crfa.pricing.discount import Curve
from crfa.pricing.risk import (
    cashflow_attribution,
    par_yield_eay,
    price_yield_profile,
    risk_metrics,
)
from crfa.pricing.spreads import price_on_curve
from crfa.pricing.ytm import solve_ytm

_ISSUE = date(2024, 1, 15)
_MAT = date(2029, 1, 15)
_SETTLE = date(2024, 1, 15)


def _flows(coupon=8.0, freq="semi_annual"):
    return bond_cashflows(100, coupon, _ISSUE, _MAT, freq, "Actual/365")


def test_zero_coupon_duration_equals_maturity():
    # A zero-coupon bond's Macaulay duration is its maturity.
    z = bond_cashflows(100, 0.0, _ISSUE, _MAT, "annual", "Actual/365")
    m = risk_metrics(z, _SETTLE, 0.10, 90.0)
    assert m["macaulay_duration"] == pytest.approx((_MAT - _SETTLE).days / 365, abs=1e-3)


def test_coupon_bond_duration_below_maturity():
    m = risk_metrics(_flows(), _SETTLE, 0.10, 92.0)
    assert 0 < m["macaulay_duration"] < 5.0            # < 5y maturity
    assert m["modified_duration"] == pytest.approx(m["macaulay_duration"] / 1.10, abs=1e-4)
    assert m["convexity"] > 0
    assert m["dv01_per_100"] == pytest.approx(m["modified_duration"] * 92.0 * 1e-4, abs=1e-4)


def test_dv01_matches_reprice_bump():
    flows = _flows()
    y = 0.10
    p0 = sum(cf.amount * (1 + y) ** (-((cf.date - _SETTLE).days / 365))
             for cf in flows if cf.date > _SETTLE)
    p_up = sum(cf.amount * (1 + y + 1e-4) ** (-((cf.date - _SETTLE).days / 365))
               for cf in flows if cf.date > _SETTLE)
    m = risk_metrics(flows, _SETTLE, y, p0)
    # DV01 ~ the actual price drop for a +1bp move (first order).
    assert m["dv01_per_100"] == pytest.approx(p0 - p_up, abs=2e-3)


def test_cashflow_attribution_weights_sum_to_100():
    rows = cashflow_attribution(_flows(), _SETTLE, 0.10, scale=1.0)
    assert sum(r["weight_pct"] for r in rows) == pytest.approx(100.0, abs=1e-2)
    assert rows[-1]["kind"] == "principal" or any(r["kind"] == "principal" for r in rows)
    # PV per 100 sums to the dirty price.
    assert sum(r["present_value"] for r in rows) == pytest.approx(
        sum(cf.amount * (1 + 0.10) ** (-((cf.date - _SETTLE).days / 365))
            for cf in _flows() if cf.date > _SETTLE), abs=1e-2)


def test_cashflow_attribution_scales_per_100():
    big = cashflow_attribution(bond_cashflows(1_000_000, 8.0, _ISSUE, _MAT,
                               "semi_annual", "Actual/365"), _SETTLE, 0.10, scale=10_000.0)
    # Per-100 amounts are face-invariant: a semi-annual 8% coupon is 4 per 100.
    coupons = [r for r in big if r["kind"] == "coupon"]
    assert all(r["amount"] == pytest.approx(4.0) for r in coupons)


def test_price_yield_profile_is_convex_above_tangent():
    flows = _flows()
    dirty = 92.0
    y = solve_ytm(flows, _SETTLE, dirty)
    mod = risk_metrics(flows, _SETTLE, y, dirty)["modified_duration"]
    pts = price_yield_profile(flows, _SETTLE, y, dirty, 1.0, mod)
    # At the base yield the actual price ~ dirty and the tangent touches.
    base = min(pts, key=lambda p: abs(p["yield_pct"] - y * 100))
    assert base["price_per_100"] == pytest.approx(dirty, abs=0.2)
    # Convexity: actual price >= linear (duration) approximation everywhere.
    assert all(p["price_per_100"] >= p["duration_line_per_100"] - 1e-6 for p in pts)


def _upward_curve():
    tenors = np.array([0.5, 1, 2, 3, 5, 7, 10])
    rates = np.array([0.06, 0.065, 0.075, 0.085, 0.09, 0.096, 0.108])
    return Curve(tenors, rates, "sov")


def test_par_yield_between_short_and_long_zero():
    base = _upward_curve()
    par10 = par_yield_eay(base, 10.0, 2)
    # On an upward curve the 10y par yield sits below the 10y zero rate...
    assert par10 < base.zero_rate(10.0)
    # ...and above the short end.
    assert par10 > base.zero_rate(1.0)


def test_par_yield_matches_coupon_bond_priced_at_par():
    # A bond whose coupon == the par yield should price ~100 on the curve.
    base = _upward_curve()
    par = par_yield_eay(base, 5.0, 2)                  # EAY
    # convert EAY par back to the nominal semi-annual coupon
    coupon_nom = 2 * ((1 + par) ** 0.5 - 1) * 100
    flows = bond_cashflows(100, coupon_nom, _ISSUE, _MAT, "semi_annual", "Actual/365")
    dc = type("DC", (), {"zero_rate": base.zero_rate,
                         "discount_factor": base.discount_factor})()
    price = sum(cf.amount * base.discount_factor((cf.date - _SETTLE).days / 365)
                for cf in flows if cf.date > _SETTLE)
    assert price == pytest.approx(100.0, abs=0.6)
