"""Discount curve constructor (build_order.md Step 10).

Builds the zero curve a pricing request discounts against, in **effective annual
yield (EAY)** on an Actual/365 tenor axis, consistent with the YTM solver
(Step 9). Discount factor: ``DF(t) = (1 + z(t)) ** (-t)``.

Compounding conventions (reconciled against the published data, 2026-07):

* **Corporate NSS zero rates are continuously compounded** — verified from the
  source ``Factor de descuento`` column (``DF = exp(-z·t)`` matches exactly). They
  are converted to EAY via ``exp(z) - 1``, which is *lossless*: it reproduces the
  market discount factors exactly, and avoids the ~10-15 bps error of discounting
  them as if annual (see the NSS methodology paper).
* **Sovereign and CDA rates are treated as effective annual** (the published
  sovereign 1y matches the IRM auction effective rate). This is the documented
  working assumption; if BCP confirms a different sovereign basis it changes only
  the ``_sovereign_curve`` conversion here.

Curve shapes:

* **Bond curve** = sovereign base **+** corporate credit-spread layer
  (decisions.md). Blending on the sovereign base gives the curve a proper short
  end (the corporate NSS grid starts at 0.5y; the sovereign is daily from 1 day).
* **USD bond curve**: the USD sovereign base only reaches 3 years; beyond that the
  USD **AA** corporate curve proxies the sovereign (decisions.md), and a flag is
  raised for any tenor past 3y.
* **CDA curve** = the CDA deposit-rate curve directly, no sovereign/credit layer
  (decisions.md), stratified by institution type.

Interpolation is linear between observed tenor points with flat extrapolation
beyond the ends. Sub-BBB (BB/B) and unrated instruments are rejected with the
insufficient-data error; the constructor is structured so the Phase 2 matrix
fallback can slot in without refactoring.
"""

from __future__ import annotations

import math
import sqlite3
from dataclasses import dataclass, field

import numpy as np

from crfa import config
from crfa.pricing.errors import PricingError

_DAYS_PER_YEAR = 365.0
USD_SOVEREIGN_MAX_YEARS = 3.0        # FX-forward coverage limit -> proxy beyond
USD_PROXY_RATING = "AA"              # USD sovereign proxy beyond 3y (no USD AAA)


class CurveError(PricingError):
    """Curve construction failure (unsupported rating, missing curve data)."""

    def __init__(self, error_en: str, error_es: str, code: str = "insufficient_data"):
        super().__init__(error_en, error_es, code)


def continuous_to_eay(z_cont: float) -> float:
    """Continuously-compounded zero rate -> effective annual yield (lossless DF)."""
    return math.exp(z_cont) - 1.0


# --- curves ------------------------------------------------------------------

@dataclass(frozen=True)
class Curve:
    """Zero rates (EAY) vs tenor (years), linear interp + flat extrapolation."""

    tenors: np.ndarray
    rates: np.ndarray
    label: str
    as_of: str | None = None

    def zero_rate(self, t: float) -> float:
        # np.interp holds the edge values outside [tenors[0], tenors[-1]] -> flat.
        return float(np.interp(t, self.tenors, self.rates))

    def discount_factor(self, t: float) -> float:
        if t <= 0:
            return 1.0
        return (1.0 + self.zero_rate(t)) ** (-t)


@dataclass
class DiscountCurve:
    """A bond or CDA discount curve: a base zero curve plus an optional spread."""

    base: Curve
    spread: Curve | None
    currency: str
    label: str
    kind: str                                   # "bond" | "cda"
    as_of_dates: dict[str, str] = field(default_factory=dict)
    sovereign_cutoff_years: float | None = None  # USD: proxy applies beyond this

    def zero_rate(self, t: float) -> float:
        z = self.base.zero_rate(t)
        if self.spread is not None:
            z += self.spread.zero_rate(t)
        return z

    def discount_factor(self, t: float) -> float:
        if t <= 0:
            return 1.0
        return (1.0 + self.zero_rate(t)) ** (-t)

    def flags_for_tenor(self, t: float) -> list[dict]:
        """Flags triggered when discounting a cash flow at tenor ``t`` (years)."""
        cutoff = self.sovereign_cutoff_years
        if cutoff is not None and t > cutoff:
            return [{
                "code": "usd_sovereign_proxy",
                "en": (f"USD sovereign curve only extends to {cutoff:.0f}y; beyond "
                       f"that the USD {USD_PROXY_RATING} corporate curve proxies the "
                       f"sovereign."),
                "es": (f"La curva soberana USD llega solo a {cutoff:.0f} años; más "
                       f"allá se usa la curva corporativa USD {USD_PROXY_RATING} como "
                       f"proxy soberano."),
            }]
        return []


# --- DB access ---------------------------------------------------------------

def _latest_as_of(conn, sql: str, params: tuple) -> str | None:
    row = conn.execute(sql, params).fetchone()
    return row[0] if row and row[0] else None


def _sovereign_curve(conn, currency: str, as_of: str | None = None) -> Curve:
    table = "sovereign_pyg_zero" if currency == "PYG" else "sovereign_usd_zero"
    if as_of is None:
        as_of = _latest_as_of(conn, f"SELECT MAX(as_of_date) FROM {table}", ())
    if as_of is None:
        raise CurveError(f"No {currency} sovereign curve is available.",
                         f"No hay curva soberana {currency} disponible.",
                         code="missing_sovereign_curve")
    rows = conn.execute(
        f"SELECT plazo_days, yield_pct FROM {table} WHERE as_of_date = ? "
        f"ORDER BY plazo_days", (as_of,)).fetchall()
    tenors = np.array([r[0] / _DAYS_PER_YEAR for r in rows])
    rates = np.array([r[1] / 100.0 for r in rows])           # effective annual
    return Curve(tenors, rates, f"{currency} sovereign zero", as_of)


def _corporate_curve(conn, currency: str, rating: str, as_of: str | None = None) -> Curve:
    """Corporate zero curve for a rating, converted from continuous to EAY."""
    if as_of is None:
        as_of = _latest_as_of(
            conn, "SELECT MAX(as_of_date) FROM corporate_curves "
            "WHERE currency = ? AND rating = ?", (currency, rating))
    if as_of is None:
        raise CurveError(
            f"No {currency} {rating} corporate curve is available.",
            f"No hay curva corporativa {currency} {rating} disponible.",
            code="missing_corporate_curve")
    rows = conn.execute(
        "SELECT tenor_years, zero_rate_pct FROM corporate_curves "
        "WHERE currency = ? AND rating = ? AND as_of_date = ? ORDER BY tenor_years",
        (currency, rating, as_of)).fetchall()
    tenors = np.array([r[0] for r in rows])
    rates = np.array([continuous_to_eay(r[1] / 100.0) for r in rows])
    return Curve(tenors, rates, f"{currency} {rating} corporate zero", as_of)


# --- construction ------------------------------------------------------------

def _require_supported_rating(rating: str) -> None:
    if rating not in config.RATINGS_IN_SCOPE:
        raise CurveError(
            f"Rating {rating!r} is out of scope for Phase 1 — only "
            f"{', '.join(config.RATINGS_IN_SCOPE)} are priced (sub-BBB/unrated "
            f"curves are not published).",
            f"La calificación {rating!r} está fuera del alcance de la Fase 1 — solo "
            f"se cotizan {', '.join(config.RATINGS_IN_SCOPE)} (las curvas sub-BBB/sin "
            f"calificación no se publican).",
            code="unsupported_rating")


def _spread_curve(base: Curve, corp: Curve, label: str) -> Curve:
    """Credit spread = corporate EAY minus the base curve, at the corporate tenors."""
    spread_rates = np.array([corp.rates[i] - base.zero_rate(t)
                             for i, t in enumerate(corp.tenors)])
    return Curve(corp.tenors, spread_rates, label, corp.as_of)


def _pyg_bond_curve(conn, rating: str, as_of: str | None) -> DiscountCurve:
    sov = _sovereign_curve(conn, "PYG", as_of)
    corp = _corporate_curve(conn, "PYG", rating, as_of)
    spread = _spread_curve(sov, corp, f"PYG {rating} credit spread")
    return DiscountCurve(
        base=sov, spread=spread, currency="PYG",
        label=f"PYG {rating} bond discount curve", kind="bond",
        as_of_dates={"sovereign": sov.as_of, "corporate": corp.as_of})


def _usd_sovereign_reference(conn, as_of: str | None) -> tuple[Curve, str, str]:
    """USD sovereign reference: the CIP curve to 3y, then AA corporate as proxy.

    Returns (curve, sovereign_as_of, proxy_as_of). The AA corporate curve stands
    in for the sovereign beyond the FX-forward's 3-year coverage (decisions.md).
    """
    usd_sov = _sovereign_curve(conn, "USD", as_of)          # to ~3y
    aa = _corporate_curve(conn, "USD", USD_PROXY_RATING, as_of)
    keep = usd_sov.tenors <= USD_SOVEREIGN_MAX_YEARS
    ext = aa.tenors > USD_SOVEREIGN_MAX_YEARS
    ref = Curve(np.concatenate([usd_sov.tenors[keep], aa.tenors[ext]]),
                np.concatenate([usd_sov.rates[keep], aa.rates[ext]]),
                "USD sovereign (AA-proxied >3y)", usd_sov.as_of)
    return ref, usd_sov.as_of, aa.as_of


def _usd_bond_curve(conn, rating: str, as_of: str | None) -> DiscountCurve:
    ref, sov_as_of, aa_as_of = _usd_sovereign_reference(conn, as_of)
    corp = _corporate_curve(conn, "USD", rating, as_of)
    spread = _spread_curve(ref, corp, f"USD {rating} credit spread")
    return DiscountCurve(
        base=ref, spread=spread, currency="USD",
        label=f"USD {rating} bond discount curve", kind="bond",
        as_of_dates={"sovereign": sov_as_of, "corporate": corp.as_of,
                     "proxy": aa_as_of},
        sovereign_cutoff_years=USD_SOVEREIGN_MAX_YEARS)


def sovereign_discount_curve(conn: sqlite3.Connection, currency: str,
                             as_of: str | None = None) -> DiscountCurve:
    """Pure sovereign discount curve for a treasury/government bond — no credit
    layer (spread=None), so credit spread is N/A but G/Z-spread over the sovereign
    still apply. USD proxies the sovereign with AA corporate beyond 3 years."""
    if currency == "PYG":
        sov = _sovereign_curve(conn, "PYG", as_of)
        return DiscountCurve(base=sov, spread=None, currency="PYG",
                             label="PYG treasury discount curve", kind="bond",
                             as_of_dates={"sovereign": sov.as_of})
    if currency == "USD":
        ref, sov_as_of, aa_as_of = _usd_sovereign_reference(conn, as_of)
        return DiscountCurve(base=ref, spread=None, currency="USD",
                             label="USD treasury discount curve", kind="bond",
                             as_of_dates={"sovereign": sov_as_of, "proxy": aa_as_of},
                             sovereign_cutoff_years=USD_SOVEREIGN_MAX_YEARS)
    raise CurveError(f"Unsupported currency {currency!r}.",
                     f"Moneda no soportada {currency!r}.", code="unsupported_currency")


def bond_discount_curve(conn: sqlite3.Connection, currency: str, rating: str,
                        as_of: str | None = None) -> DiscountCurve:
    """Blended sovereign + credit-spread discount curve for a rated bullet bond."""
    _require_supported_rating(rating)
    if currency == "PYG":
        return _pyg_bond_curve(conn, rating, as_of)
    if currency == "USD":
        return _usd_bond_curve(conn, rating, as_of)
    raise CurveError(f"Unsupported currency {currency!r}.",
                     f"Moneda no soportada {currency!r}.", code="unsupported_currency")


def cda_discount_curve(conn: sqlite3.Connection, currency: str,
                       institution_type: str, as_of: str | None = None) -> DiscountCurve:
    """CDA deposit-rate curve (no sovereign/credit layer), by institution type."""
    if as_of is None:
        as_of = _latest_as_of(
            conn, "SELECT MAX(as_of_date) FROM cda_rates "
            "WHERE currency = ? AND institution_type = ?", (currency, institution_type))
    if as_of is None:
        raise CurveError(
            f"No {currency} {institution_type} CDA curve is available.",
            f"No hay curva de CDA {currency} {institution_type} disponible.",
            code="missing_cda_curve")
    rows = conn.execute(
        "SELECT tenor_days, rate_nominal_pct FROM cda_rates WHERE currency = ? "
        "AND institution_type = ? AND as_of_date = ? AND rate_nominal_pct IS NOT NULL "
        "ORDER BY tenor_days", (currency, institution_type, as_of)).fetchall()
    if len(rows) < 2:
        raise CurveError(
            f"Insufficient {currency} {institution_type} CDA data to build a curve.",
            f"Datos insuficientes de CDA {currency} {institution_type} para construir "
            f"la curva.", code="insufficient_data")
    tenors = np.array([r[0] / _DAYS_PER_YEAR for r in rows])
    rates = np.array([r[1] / 100.0 for r in rows])           # effective annual
    base = Curve(tenors, rates, f"{currency} {institution_type} CDA rate", as_of)
    return DiscountCurve(base=base, spread=None, currency=currency,
                         label=f"{currency} {institution_type} CDA discount curve",
                         kind="cda", as_of_dates={"cda": as_of})
