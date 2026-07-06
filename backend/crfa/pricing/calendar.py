"""Paraguayan business-day calendar (build_order.md Step 8).

Holidays are the statutory national feriados (Paraguay Ley 5723/2016 and the
Constitution's fixed civic dates) plus the two Easter-derived days of Semana
Santa. These are the days on which BCP and the banks do not settle:

    1 Jan   Año Nuevo
    1 Mar   Día de los Héroes (Cerro Corá)
    Thu/Fri Semana Santa — Jueves Santo & Viernes Santo (Easter − 3 / − 2)
    1 May   Día del Trabajador
    14 May  Independencia Nacional (día 1)
    15 May  Independencia Nacional (día 2)
    12 Jun  Paz del Chaco
    15 Aug  Fundación de Asunción
    29 Sep  Victoria de Boquerón
    8 Dec   Virgen de Caacupé
    25 Dec  Navidad

Scope note: year-specific *traslados* (holidays moved to a Monday by annual
decree) and one-off government-declared non-working days are **not** modelled —
only the recurring statutory dates. That is sufficient for Phase 1 coupon-date
adjustment; a decree overlay can be layered on later without refactoring.
"""

from __future__ import annotations

import calendar as _cal
from datetime import date, timedelta

# (month, day) of the fixed national holidays.
_FIXED = [(1, 1), (3, 1), (5, 1), (5, 14), (5, 15), (6, 12),
          (8, 15), (9, 29), (12, 8), (12, 25)]


def easter_sunday(year: int) -> date:
    """Gregorian Easter Sunday (Anonymous/Meeus–Jones–Butcher algorithm)."""
    a = year % 19
    b, c = divmod(year, 100)
    d, e = divmod(b, 4)
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    ll = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * ll) // 451
    month, day = divmod(h + ll - 7 * m + 114, 31)
    return date(year, month, day + 1)


def holidays(year: int) -> set[date]:
    """The set of Paraguayan national holidays in ``year``."""
    days = {date(year, m, d) for m, d in _FIXED}
    easter = easter_sunday(year)
    days.add(easter - timedelta(days=3))   # Jueves Santo
    days.add(easter - timedelta(days=2))   # Viernes Santo
    return days


class ParaguayCalendar:
    """Business-day calendar: weekends + national holidays are non-working."""

    def __init__(self) -> None:
        self._cache: dict[int, set[date]] = {}

    def holidays(self, year: int) -> set[date]:
        if year not in self._cache:
            self._cache[year] = holidays(year)
        return self._cache[year]

    def is_holiday(self, d: date) -> bool:
        return d in self.holidays(d.year)

    def is_business_day(self, d: date) -> bool:
        return d.weekday() < 5 and not self.is_holiday(d)

    def adjust(self, d: date, convention: str = "next") -> date:
        """Roll ``d`` to a business day. ``convention`` is 'next' or 'previous'."""
        if convention not in ("next", "previous"):
            raise ValueError(f"business_day_convention must be 'next' or "
                             f"'previous', got {convention!r}")
        step = timedelta(days=1 if convention == "next" else -1)
        while not self.is_business_day(d):
            d += step
        return d

    def next_business_day(self, d: date) -> date:
        return self.adjust(d + timedelta(days=1), "next")

    def previous_business_day(self, d: date) -> date:
        return self.adjust(d - timedelta(days=1), "previous")


def days_in_month(year: int, month: int) -> int:
    return _cal.monthrange(year, month)[1]
