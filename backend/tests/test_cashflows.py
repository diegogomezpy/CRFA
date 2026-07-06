"""Unit tests for the cash-flow generator (bonds + CDAs)."""

from datetime import date

import pytest

from crfa.pricing.calendar import ParaguayCalendar
from crfa.pricing.cashflows import (
    accrual_periods,
    accrued_interest,
    add_months,
    bond_cashflows,
    cda_cashflows,
    dirty_price,
)


# --- add_months --------------------------------------------------------------

def test_add_months_clamps_month_end():
    assert add_months(date(2023, 1, 31), 1) == date(2023, 2, 28)
    assert add_months(date(2024, 1, 31), 1) == date(2024, 2, 29)   # leap
    assert add_months(date(2023, 3, 31), -1) == date(2023, 2, 28)
    assert add_months(date(2023, 12, 15), 1) == date(2024, 1, 15)


# --- schedule generation -----------------------------------------------------

def test_semiannual_schedule_dates_match():
    periods = accrual_periods(date(2020, 1, 15), date(2023, 1, 15), "semi_annual")
    ends = [e for _, e in periods]
    assert ends == [date(2020, 7, 15), date(2021, 1, 15), date(2021, 7, 15),
                    date(2022, 1, 15), date(2022, 7, 15), date(2023, 1, 15)]
    assert periods[0][0] == date(2020, 1, 15)          # first period starts at issue


def test_quarterly_schedule_count():
    periods = accrual_periods(date(2024, 3, 20), date(2025, 3, 20), "quarterly")
    assert [e for _, e in periods] == [date(2024, 6, 20), date(2024, 9, 20),
                                       date(2024, 12, 20), date(2025, 3, 20)]


def test_stub_first_period_detected():
    # Issue mid-period -> first accrual period is a short stub.
    periods = accrual_periods(date(2020, 2, 10), date(2023, 1, 15), "semi_annual")
    assert periods[0] == (date(2020, 2, 10), date(2020, 7, 15))


# --- bond cash flows ---------------------------------------------------------

def test_bullet_bond_regular_coupons_and_redemption():
    flows = bond_cashflows(100, 8.0, date(2020, 1, 15), date(2023, 1, 15),
                           "semi_annual", "30/360")
    coupons = [f for f in flows if f.kind == "coupon"]
    principal = [f for f in flows if f.kind == "principal"]
    assert len(coupons) == 6 and all(c.amount == pytest.approx(4.0) for c in coupons)
    assert len(principal) == 1
    assert principal[0].date == date(2023, 1, 15) and principal[0].amount == 100
    # Coupon and principal coincide at maturity.
    assert coupons[-1].date == date(2023, 1, 15)


def test_quarterly_annual_coupon_totals():
    flows = bond_cashflows(1000, 10.0, date(2022, 6, 30), date(2025, 6, 30),
                           "quarterly", "Actual/365")
    coupons = [f for f in flows if f.kind == "coupon"]
    assert len(coupons) == 12
    assert all(c.amount == pytest.approx(25.0) for c in coupons)   # 1000*10%/4
    assert sum(c.amount for c in coupons) == pytest.approx(300.0)  # 3yrs * 100


def test_stub_first_coupon_is_prorated():
    flows = bond_cashflows(100, 6.0, date(2020, 2, 10), date(2023, 1, 15),
                           "semi_annual", "Actual/365")
    coupons = [f for f in flows if f.kind == "coupon"]
    # First coupon is a stub (Feb 10 -> Jul 15), prorated by Actual/365.
    from crfa.pricing.daycount import year_fraction
    expected = 100 * 0.06 * year_fraction(date(2020, 2, 10), date(2020, 7, 15),
                                          "Actual/365")
    assert coupons[0].amount == pytest.approx(expected)
    assert coupons[0].amount < 3.0                    # less than a full 3.0 coupon
    assert coupons[1].amount == pytest.approx(3.0)    # subsequent are regular


def test_business_day_adjustment_applied():
    cal = ParaguayCalendar()
    # 2023-01-15 is a Sunday -> payment rolls to Mon 2023-01-16.
    flows = bond_cashflows(100, 8.0, date(2020, 1, 15), date(2023, 1, 15),
                           "semi_annual", "30/360", calendar=cal,
                           business_day_convention="next")
    assert flows[-1].date == date(2023, 1, 16)
    # Without a calendar the raw maturity date is kept.
    raw = bond_cashflows(100, 8.0, date(2020, 1, 15), date(2023, 1, 15),
                         "semi_annual", "30/360")
    assert raw[-1].date == date(2023, 1, 15)


# --- accrued interest & dirty price ------------------------------------------

def test_accrued_interest_actual_365():
    # Settlement 91 days after the dated date, before the first coupon.
    ai = accrued_interest(date(2020, 4, 15), date(2020, 1, 15), date(2023, 1, 15),
                          8.0, 100, "semi_annual", "Actual/365")
    assert ai == pytest.approx(100 * 0.08 * 91 / 365, abs=1e-6)


def test_accrued_interest_varies_by_convention():
    args = (date(2020, 4, 15), date(2020, 1, 15), date(2023, 1, 15), 8.0, 100,
            "semi_annual")
    a365 = accrued_interest(*args, "Actual/365")
    a360 = accrued_interest(*args, "Actual/360")
    a30 = accrued_interest(*args, "30/360")
    assert a360 > a365           # same days, smaller denominator
    assert a365 != a30 and a30 > 0


def test_accrued_zero_outside_life():
    assert accrued_interest(date(2019, 1, 1), date(2020, 1, 15), date(2023, 1, 15),
                            8.0, 100, "semi_annual", "Actual/365") == 0.0
    assert accrued_interest(date(2023, 1, 15), date(2020, 1, 15), date(2023, 1, 15),
                            8.0, 100, "semi_annual", "Actual/365") == 0.0


def test_dirty_price():
    assert dirty_price(98.5, 1.9945) == pytest.approx(100.4945)


# --- CDA cash flows ----------------------------------------------------------

def test_cda_periodic_interest_and_bullet_principal():
    flows = cda_cashflows(1_000_000, 6.0, date(2024, 1, 10), date(2024, 7, 10),
                          "quarterly", "Actual/365")
    interest = [f for f in flows if f.kind == "interest"]
    principal = [f for f in flows if f.kind == "principal"]
    assert len(interest) == 2 and all(i.amount == pytest.approx(15_000) for i in interest)
    assert len(principal) == 1
    assert principal[0].amount == 1_000_000 and principal[0].date == date(2024, 7, 10)


def test_cda_short_tenor_single_interest_at_maturity():
    # ~1 month CDA under a quarterly frequency -> one (stub) interest payment.
    flows = cda_cashflows(1_000_000, 5.0, date(2024, 1, 10), date(2024, 2, 10),
                          "quarterly", "Actual/365")
    interest = [f for f in flows if f.kind == "interest"]
    assert len(interest) == 1 and interest[0].date == date(2024, 2, 10)
    expected = 1_000_000 * 0.05 * (31 / 365)          # stub, prorated
    assert interest[0].amount == pytest.approx(expected)
    assert any(f.kind == "principal" and f.amount == 1_000_000 for f in flows)
