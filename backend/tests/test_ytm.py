"""Unit tests for the YTM solver."""

from datetime import date

import pytest

from crfa.pricing.cashflows import accrued_interest, bond_cashflows, dirty_price
from crfa.pricing.ytm import (
    YtmError,
    bond_ytm,
    eay_to_nominal,
    nominal_to_eay,
    present_value,
    solve_ytm,
)

# (face, coupon%, issue, maturity, freq, convention, target EAY)
_BONDS = [
    (100, 8.0, date(2020, 1, 15), date(2025, 1, 15), "semi_annual", "30/360", 0.09),
    (100, 10.0, date(2022, 3, 20), date(2025, 3, 20), "quarterly", "Actual/365", 0.12),
    (100, 6.0, date(2015, 6, 30), date(2025, 6, 30), "annual", "Actual/365", 0.055),
    (100, 12.0, date(2023, 1, 10), date(2025, 1, 10), "monthly", "Actual/360", 0.15),
    (100, 7.0, date(2020, 2, 28), date(2050, 2, 28), "annual", "30/360", 0.08),   # long
    (100, 9.0, date(2024, 1, 15), date(2024, 2, 14), "monthly", "Actual/365", 0.07),  # short
    (100, 20.0, date(2023, 1, 1), date(2025, 1, 1), "quarterly", "Actual/365", 0.50),  # high
    (100, 5.0, date(2020, 1, 1), date(2025, 1, 1), "annual", "Actual/365", 0.0005),  # ~0
    (100, 4.0, date(2022, 1, 1), date(2025, 1, 1), "annual", "Actual/365", -0.03),  # neg
]


@pytest.mark.parametrize("face,cpn,issue,mat,freq,conv,y", _BONDS)
def test_solver_recovers_known_yield(face, cpn, issue, mat, freq, conv, y):
    # Price the bond at a known EAY, then recover it (0.01bps = 1e-6 tolerance).
    flows = bond_cashflows(face, cpn, issue, mat, freq, conv)
    dirty = present_value(flows, issue, y)
    solved = solve_ytm(flows, issue, dirty)
    assert solved == pytest.approx(y, abs=1e-8)


def test_par_annual_bond_ytm_near_coupon():
    # Face 100, 10% annual, priced at par -> EAY ~ 10% (calendar days nudge it).
    r = bond_ytm(100, 10.0, date(2024, 1, 15), date(2029, 1, 15), "annual",
                 "Actual/365", settlement=date(2024, 1, 15), clean_price=100.0)
    assert r.ytm_eay == pytest.approx(0.10, abs=2e-3)
    assert r.accrued_interest == 0.0 and r.dirty_price == 100.0


def test_bond_ytm_end_to_end_with_accrued():
    # Build a dirty price from a known yield mid-period, back out the clean price,
    # and confirm bond_ytm recovers the yield through the clean->dirty->solve path.
    face, cpn, issue, mat = 100, 8.0, date(2020, 1, 15), date(2025, 1, 15)
    freq, conv, settle, y = "semi_annual", "Actual/365", date(2021, 4, 10), 0.095
    flows = bond_cashflows(face, cpn, issue, mat, freq, conv)
    dirty = present_value(flows, settle, y)
    accrued = accrued_interest(settle, issue, mat, cpn, face, freq, conv)
    clean = dirty - accrued
    r = bond_ytm(face, cpn, issue, mat, freq, conv, settle, clean)
    assert r.ytm_eay == pytest.approx(y, abs=1e-8)
    assert r.dirty_price == pytest.approx(dirty_price(clean, accrued))


def test_eay_nominal_roundtrip_and_relation():
    for m in (1, 2, 4, 12, 6, 0.5):
        for eay in (0.02, 0.08, 0.155):
            nom = eay_to_nominal(eay, m)
            assert nominal_to_eay(nom, m) == pytest.approx(eay, abs=1e-12)
    # Semiannual: nominal = 2*((1+eay)^0.5 - 1). EAY 8.16% -> nominal 8%.
    assert eay_to_nominal(0.0816, 2) == pytest.approx(0.08, abs=1e-4)


def test_nominal_is_below_eay_for_multiperiod():
    r = bond_ytm(100, 8.0, date(2020, 1, 15), date(2025, 1, 15), "semi_annual",
                 "Actual/365", settlement=date(2020, 1, 15), clean_price=95.0)
    # Nominal (compounded 2x/yr) is below the effective annual yield.
    assert r.ytm_nominal < r.ytm_eay
    assert eay_to_nominal(r.ytm_eay, r.periods_per_year) == pytest.approx(r.ytm_nominal)


# --- error paths -------------------------------------------------------------

def test_non_positive_price_raises_bilingual():
    flows = bond_cashflows(100, 8.0, date(2020, 1, 15), date(2025, 1, 15),
                           "annual", "Actual/365")
    with pytest.raises(YtmError) as ei:
        solve_ytm(flows, date(2020, 1, 15), 0.0)
    err = ei.value
    assert err.code == "ytm_invalid_price"
    assert err.error_en and err.error_es and err.error_en != err.error_es


def test_no_future_cashflows_raises():
    flows = bond_cashflows(100, 8.0, date(2020, 1, 15), date(2025, 1, 15),
                           "annual", "Actual/365")
    with pytest.raises(YtmError) as ei:
        solve_ytm(flows, date(2026, 1, 1), 100.0)   # settle after maturity
    assert ei.value.code == "ytm_no_cashflows"


def test_unbracketable_price_reports_no_convergence():
    # A price far above the PV even at ~-100% yield cannot be bracketed.
    flows = bond_cashflows(100, 8.0, date(2020, 1, 15), date(2021, 1, 15),
                           "annual", "Actual/365")
    with pytest.raises(YtmError) as ei:
        solve_ytm(flows, date(2020, 1, 15), 1e12)
    err = ei.value
    assert err.code == "ytm_no_convergence"
    assert err.error_en == "YTM solver did not converge — check instrument inputs."
    assert err.error_es == ("El solver de YTM no convergió — verifique los datos "
                            "del instrumento.")
