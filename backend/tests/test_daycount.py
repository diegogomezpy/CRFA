"""Unit tests for day-count conventions and frequency maps."""

import pytest

from crfa.pricing.daycount import (
    MONTHS_PER_PERIOD,
    PERIODS_PER_YEAR,
    year_fraction,
)
from datetime import date


def test_actual_365_and_360():
    start, end = date(2023, 1, 1), date(2023, 1, 31)  # 30 days
    assert year_fraction(start, end, "Actual/365") == pytest.approx(30 / 365)
    assert year_fraction(start, end, "Actual/360") == pytest.approx(30 / 360)


def test_actual_365_full_leap_year_span():
    # 2024 is a leap year: Jan 1 2024 -> Jan 1 2025 is 366 days.
    assert year_fraction(date(2024, 1, 1), date(2025, 1, 1), "Actual/365") == \
        pytest.approx(366 / 365)


def test_30_360_regular_and_month_ends():
    # Two full 30/360 months.
    assert year_fraction(date(2023, 1, 30), date(2023, 3, 30), "30/360") == \
        pytest.approx(60 / 360)
    # Jan 31 -> Feb 28: d1 31->30, d2 28 -> 28 days.
    assert year_fraction(date(2023, 1, 31), date(2023, 2, 28), "30/360") == \
        pytest.approx(28 / 360)
    # Jan 31 -> Mar 31: both 31 -> 30 -> exactly two months.
    assert year_fraction(date(2023, 1, 31), date(2023, 3, 31), "30/360") == \
        pytest.approx(60 / 360)


def test_year_fraction_rejects_reversed_and_unknown():
    with pytest.raises(ValueError):
        year_fraction(date(2023, 2, 1), date(2023, 1, 1), "Actual/365")
    with pytest.raises(ValueError):
        year_fraction(date(2023, 1, 1), date(2023, 2, 1), "Actual/Actual")


def test_frequency_maps():
    assert MONTHS_PER_PERIOD["bi_monthly"] == 2       # every 2 months
    assert MONTHS_PER_PERIOD["bi_annual"] == 24        # every 2 years
    assert PERIODS_PER_YEAR["quarterly"] == 4
    assert PERIODS_PER_YEAR["bi_annual"] == 0.5
    assert PERIODS_PER_YEAR["monthly"] == 12
