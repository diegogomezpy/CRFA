"""Unit tests for the discount curve constructor."""

import math

import numpy as np
import pytest

from crfa.pricing.discount import (
    Curve,
    CurveError,
    bond_discount_curve,
    cda_discount_curve,
    continuous_to_eay,
)

_NSS_TENORS = [round(0.5 + 0.25 * i, 2) for i in range(39)]   # 0.5 .. 10.0


# --- seeding helpers ---------------------------------------------------------

def _seed_sovereign(conn, currency, as_of, rate_pct, max_day):
    table = "sovereign_pyg_zero" if currency == "PYG" else "sovereign_usd_zero"
    conn.executemany(
        f"INSERT INTO {table} (as_of_date, plazo_days, yield_pct) VALUES (?,?,?)",
        [(as_of, d, rate_pct) for d in range(1, max_day + 1)])
    conn.commit()


def _seed_corporate(conn, currency, rating, as_of, z_cont_pct):
    """z_cont_pct: callable(tenor_years) -> continuous zero rate in %."""
    conn.executemany(
        "INSERT INTO corporate_curves "
        "(as_of_date, currency, rating, tenor_years, zero_rate_pct) VALUES (?,?,?,?,?)",
        [(as_of, currency, rating, t, z_cont_pct(t)) for t in _NSS_TENORS])
    conn.commit()


def _seed_cda(conn, currency, inst, as_of, points):
    conn.executemany(
        "INSERT INTO cda_rates "
        "(as_of_date, currency, institution_type, tenor_days, rate_nominal_pct) "
        "VALUES (?,?,?,?,?)",
        [(as_of, currency, inst, d, r) for d, r in points])
    conn.commit()


# --- conversion & Curve ------------------------------------------------------

def test_continuous_to_eay_reproduces_market_df():
    # Converting continuous->EAY then discounting (1+eay)^-t == exp(-z*t) exactly.
    for z, t in [(0.09, 3.0), (0.12, 7.5), (0.05, 0.5)]:
        eay = continuous_to_eay(z)
        assert (1 + eay) ** (-t) == pytest.approx(math.exp(-z * t), rel=1e-12)


def test_curve_linear_interp_and_flat_extrapolation():
    c = Curve(np.array([1.0, 2.0, 3.0]), np.array([0.05, 0.07, 0.08]), "x")
    assert c.zero_rate(1.5) == pytest.approx(0.06)     # linear midpoint
    assert c.zero_rate(0.2) == pytest.approx(0.05)     # flat below first
    assert c.zero_rate(9.0) == pytest.approx(0.08)     # flat above last


# --- PYG bond curve ----------------------------------------------------------

def test_pyg_bond_curve_reproduces_corporate_market_df(db_conn):
    _seed_sovereign(db_conn, "PYG", "2026-06-26", 5.0, 3650)          # flat 5%
    z = lambda t: 8.0 + 0.5 * t                                       # continuous %
    _seed_corporate(db_conn, "PYG", "A", "2026-05-01", z)
    curve = bond_discount_curve(db_conn, "PYG", "A")

    for t in (1.0, 3.0, 7.5, 10.0):
        z_cont = z(t) / 100.0
        assert curve.discount_factor(t) == pytest.approx(math.exp(-z_cont * t), rel=1e-9)
    assert curve.as_of_dates == {"sovereign": "2026-06-26", "corporate": "2026-05-01"}


def test_pyg_bond_curve_has_short_end_below_nss(db_conn):
    _seed_sovereign(db_conn, "PYG", "2026-06-26", 5.0, 3650)
    _seed_corporate(db_conn, "PYG", "A", "2026-05-01", lambda t: 8.0 + 0.5 * t)
    curve = bond_discount_curve(db_conn, "PYG", "A")
    # 0.25y is below the corporate 0.5y floor -> priced off sovereign + flat spread.
    df = curve.discount_factor(0.25)
    assert 0 < df < 1
    # With a flat sovereign, the 0.25y rate equals the 0.5y corporate EAY.
    assert curve.zero_rate(0.25) == pytest.approx(continuous_to_eay(0.0825), rel=1e-9)


def test_flat_extrapolation_beyond_ten_years(db_conn):
    _seed_sovereign(db_conn, "PYG", "2026-06-26", 5.0, 3650)
    _seed_corporate(db_conn, "PYG", "A", "2026-05-01", lambda t: 8.0 + 0.5 * t)
    curve = bond_discount_curve(db_conn, "PYG", "A")
    assert curve.zero_rate(15.0) == pytest.approx(curve.zero_rate(10.0))


# --- USD bond curve + proxy --------------------------------------------------

def _seed_usd_full(conn):
    _seed_sovereign(conn, "USD", "2026-06-26", 3.0, 1095)            # flat 3% to 3y
    _seed_corporate(conn, "USD", "AA", "2026-05-01", lambda t: 5.0 + 0.3 * t)
    _seed_corporate(conn, "USD", "A", "2026-05-01", lambda t: 6.0 + 0.3 * t)


def test_usd_curve_proxy_flag_beyond_3y(db_conn):
    _seed_usd_full(db_conn)
    curve = bond_discount_curve(db_conn, "USD", "A")
    assert curve.sovereign_cutoff_years == 3.0
    assert curve.flags_for_tenor(2.0) == []                          # within sovereign
    flags = curve.flags_for_tenor(5.0)                               # beyond -> proxy
    assert len(flags) == 1 and flags[0]["code"] == "usd_sovereign_proxy"
    assert "AA" in flags[0]["en"] and flags[0]["es"]


def test_usd_curve_reproduces_corp_df_below_and_above_cutoff(db_conn):
    _seed_usd_full(db_conn)
    curve = bond_discount_curve(db_conn, "USD", "A")
    for t in (2.0, 3.0, 5.0, 10.0):        # spans the 3y proxy boundary
        z_cont = (6.0 + 0.3 * t) / 100.0
        assert curve.discount_factor(t) == pytest.approx(math.exp(-z_cont * t), rel=1e-9)


# --- CDA curve ---------------------------------------------------------------

def test_cda_curve_interp_and_extrapolation(db_conn):
    _seed_cda(db_conn, "PYG", "banco", "2026-05-01",
              [(30, 4.0), (90, 5.0), (180, 6.0), (360, 7.0), (720, 8.0)])
    curve = cda_discount_curve(db_conn, "PYG", "banco")
    # 135 days = midpoint of 90d (5%) and 180d (6%) -> 5.5%.
    assert curve.zero_rate(135 / 365) == pytest.approx(0.055, rel=1e-9)
    assert curve.zero_rate(1000 / 365) == pytest.approx(0.08)        # flat beyond 720d
    assert curve.spread is None and curve.kind == "cda"
    assert 0 < curve.discount_factor(1.0) < 1


def test_cda_insufficient_data_raises(db_conn):
    _seed_cda(db_conn, "USD", "financiera", "2026-05-01", [(90, 2.0)])   # 1 point
    with pytest.raises(CurveError) as ei:
        cda_discount_curve(db_conn, "USD", "financiera")
    assert ei.value.code == "insufficient_data"


# --- rejection & missing data ------------------------------------------------

def test_sub_bbb_rejected_bilingual(db_conn):
    with pytest.raises(CurveError) as ei:
        bond_discount_curve(db_conn, "PYG", "BB")
    err = ei.value
    assert err.code == "unsupported_rating"
    assert err.error_en and err.error_es and err.error_en != err.error_es
    assert "BB" in err.error_en


def test_unrated_rejected(db_conn):
    with pytest.raises(CurveError) as ei:
        bond_discount_curve(db_conn, "USD", "unrated")
    assert ei.value.code == "unsupported_rating"


def test_missing_corporate_curve_raises(db_conn):
    _seed_sovereign(db_conn, "PYG", "2026-06-26", 5.0, 3650)         # no corporate
    with pytest.raises(CurveError) as ei:
        bond_discount_curve(db_conn, "PYG", "A")
    assert ei.value.code == "missing_corporate_curve"
