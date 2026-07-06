"""Unit tests for the Paraguayan business-day calendar."""

from datetime import date

from crfa.pricing.calendar import ParaguayCalendar, easter_sunday, holidays


def test_easter_known_years():
    assert easter_sunday(2024) == date(2024, 3, 31)
    assert easter_sunday(2025) == date(2025, 4, 20)
    assert easter_sunday(2026) == date(2026, 4, 5)


def test_holidays_fixed_and_semana_santa():
    h = holidays(2024)
    for fixed in [date(2024, 1, 1), date(2024, 3, 1), date(2024, 5, 1),
                  date(2024, 5, 14), date(2024, 5, 15), date(2024, 6, 12),
                  date(2024, 8, 15), date(2024, 9, 29), date(2024, 12, 8),
                  date(2024, 12, 25)]:
        assert fixed in h
    # Easter 2024 = Mar 31 -> Jueves Santo Mar 28, Viernes Santo Mar 29.
    assert date(2024, 3, 28) in h and date(2024, 3, 29) in h


def test_is_business_day():
    cal = ParaguayCalendar()
    assert cal.is_business_day(date(2025, 1, 2))       # Thu, normal
    assert not cal.is_business_day(date(2025, 1, 1))   # New Year holiday
    assert not cal.is_business_day(date(2025, 5, 17))  # Saturday
    assert not cal.is_business_day(date(2025, 5, 18))  # Sunday
    assert not cal.is_business_day(date(2025, 5, 1))   # Labour Day


def test_adjust_next_and_previous():
    cal = ParaguayCalendar()
    # New Year 2025-01-01 (Wed, holiday) -> next business day Thu Jan 2.
    assert cal.adjust(date(2025, 1, 1), "next") == date(2025, 1, 2)
    # ... previous business day is Tue Dec 31, 2024 (not a holiday).
    assert cal.adjust(date(2025, 1, 1), "previous") == date(2024, 12, 31)
    # Saturday -> next Monday / previous Friday.
    assert cal.adjust(date(2025, 5, 17), "next") == date(2025, 5, 19)
    assert cal.adjust(date(2025, 5, 17), "previous") == date(2025, 5, 16)


def test_adjust_rolls_over_holiday_and_weekend():
    cal = ParaguayCalendar()
    # Christmas 2027-12-25 is a Saturday; next business day is Mon Dec 27.
    assert cal.adjust(date(2027, 12, 25), "next") == date(2027, 12, 27)


def test_adjust_rejects_bad_convention():
    cal = ParaguayCalendar()
    try:
        cal.adjust(date(2025, 1, 1), "modified")
        assert False
    except ValueError:
        pass
