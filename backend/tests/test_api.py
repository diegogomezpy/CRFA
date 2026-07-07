"""Endpoint tests for /api/price and /api/curves/* (seeded temp DB)."""

from datetime import datetime

import pytest
from fastapi.testclient import TestClient

from crfa.api.app import create_app
from crfa.db import get_connection, init_db

_NSS = [round(0.5 + 0.25 * i, 2) for i in range(39)]


def _seed(conn):
    # Sovereign bases.
    conn.executemany(
        "INSERT INTO sovereign_pyg_zero (as_of_date, plazo_days, yield_pct) VALUES (?,?,?)",
        [("2026-06-26", d, 7.0) for d in range(1, 3651)])
    conn.executemany(
        "INSERT INTO sovereign_usd_zero (as_of_date, plazo_days, yield_pct) VALUES (?,?,?)",
        [("2026-06-26", d, 3.0) for d in range(1, 1096)])
    # Corporate (continuous %): PYG BBB, USD A + AA (AA needed for USD >3y proxy).
    corp = ([("PYG", "BBB", 10.0)] + [("USD", "A", 6.0), ("USD", "AA", 5.0)])
    conn.executemany(
        "INSERT INTO corporate_curves (as_of_date, currency, rating, tenor_years, "
        "zero_rate_pct) VALUES (?,?,?,?,?)",
        [("2026-05-01", cur, rt, t, base + 0.2 * t)
         for cur, rt, base in corp for t in _NSS])
    # CDA PYG banco.
    conn.executemany(
        "INSERT INTO cda_rates (as_of_date, currency, institution_type, tenor_days, "
        "rate_nominal_pct) VALUES (?,?,?,?,?)",
        [("2026-05-01", "PYG", "banco", d, r)
         for d, r in [(30, 4.0), (90, 5.0), (180, 6.0), (360, 7.0), (720, 8.0)]])
    ts = datetime.now().isoformat(timespec="seconds")
    conn.executemany(
        "INSERT INTO curve_metadata (as_of_date, curve_type, source_url, "
        "ingestion_timestamp, row_count, status, notes) VALUES (?,?,?,?,?,?,?)",
        [("2026-06-26", "sovereign_pyg_zero", None, ts, 3650, "SUCCESS", None),
         ("2026-05-01", "corporate_pyg", None, ts, 39, "SUCCESS", None),
         ("2026-05-01", "cda", None, ts, 5, "SUCCESS", "PYG: 1 period")])
    conn.commit()


@pytest.fixture
def client(tmp_path, monkeypatch):
    db = tmp_path / "api.db"
    init_db(db)
    conn = get_connection(db)
    _seed(conn)
    conn.close()
    monkeypatch.setattr("crfa.api.deps.config.DB_PATH", db)
    return TestClient(create_app())


def _bond(**over):
    body = {
        "instrument_type": "bond", "issuer_name": "Test SA", "currency": "PYG",
        "rating": "BBB", "face_value": 100, "coupon_rate_pct": 11.0,
        "coupon_frequency": "semi_annual", "day_count_convention": "Actual/365",
        "business_day_convention": "next", "issue_date": "2024-07-10",
        "maturity_date": "2027-07-10", "settlement_date": "2026-07-06",
        "clean_price": None,
    }
    body.update(over)
    return body


# --- /price: happy paths -----------------------------------------------------

def test_price_bond_fair_value(client):
    r = client.post("/api/price", json=_bond())
    assert r.status_code == 200, r.text
    b = r.json()
    assert b["pricing_method"] == "FULL_MODEL" and b["confidence"] == "HIGH"
    assert 7.0 < b["ytm_eay_pct"] < 30.0
    assert b["z_spread_bps"] is None                      # no price -> N/A
    assert b["credit_spread_bps"] is not None and b["g_spread_bps"] is not None
    assert len(b["curves_used"]) == 2
    assert b["explanation_en"] and b["explanation_es"]
    assert b["explanation_en"] != b["explanation_es"]
    assert b["chart_data"]["sovereign"] and b["chart_data"]["corporate"]
    assert b["chart_data"]["bond_position"]["ytm_pct"] == b["ytm_eay_pct"]


def test_price_fair_value_price_output(client):
    r = client.post("/api/price", json=_bond())          # no clean price -> fair value
    b = r.json()
    assert b["price_is_fair_value"] is True
    assert 50 < b["clean_price_per_100"] < 150            # sensible price per 100
    # Dirty = clean + accrued (per 100).
    assert b["dirty_price_per_100"] == pytest.approx(
        b["clean_price_per_100"] + b["accrued_interest_per_100"], abs=1e-3)


def test_price_market_clean_price_echoed(client):
    r = client.post("/api/price", json=_bond(clean_price=96.0))
    b = r.json()
    assert b["price_is_fair_value"] is False
    assert b["clean_price_per_100"] == pytest.approx(96.0)
    assert b["dirty_price_per_100"] == pytest.approx(96.0 + b["accrued_interest_per_100"])


def test_price_per_100_is_face_value_invariant(client):
    small = client.post("/api/price", json=_bond(face_value=100)).json()
    big = client.post("/api/price", json=_bond(face_value=1_000_000)).json()
    # YTM and the per-100 price must not depend on the face value.
    assert big["ytm_eay_pct"] == pytest.approx(small["ytm_eay_pct"], abs=1e-6)
    assert big["clean_price_per_100"] == pytest.approx(small["clean_price_per_100"], abs=1e-3)


def test_price_bond_with_market_price_has_zspread(client):
    r = client.post("/api/price", json=_bond(clean_price=96.0))
    assert r.status_code == 200, r.text
    b = r.json()
    assert b["z_spread_bps"] is not None
    assert "Z-spread" in b["explanation_en"] and "Z-spread" in b["explanation_es"]


def test_price_treasury_uses_sovereign_curve(client):
    r = client.post("/api/price", json=_bond(instrument_type="treasury", rating=None))
    assert r.status_code == 200, r.text
    b = r.json()
    assert b["pricing_method"] == "TREASURY"
    assert b["credit_spread_bps"] is None          # no credit layer
    assert b["g_spread_bps"] is not None           # G/Z still over sovereign
    assert len(b["curves_used"]) == 1              # sovereign only
    assert "sovereign" in b["curves_used"][0]["name"].lower()
    assert "government bond" in b["explanation_en"]
    assert "bono de gobierno" in b["explanation_es"]
    # Chart shows the sovereign line, not a duplicate corporate line.
    assert b["chart_data"]["sovereign"] and not b["chart_data"]["corporate"]


def test_price_treasury_below_corporate(client):
    treas = client.post("/api/price", json=_bond(instrument_type="treasury", rating=None)).json()
    corp = client.post("/api/price", json=_bond(rating="BBB")).json()
    # A government bond yields less than a corporate (no credit spread on top).
    assert treas["ytm_eay_pct"] < corp["ytm_eay_pct"]


def test_price_cda(client):
    body = {
        "instrument_type": "cda", "currency": "PYG", "issuer_type": "banco",
        "face_value": 1_000_000, "coupon_rate_pct": 8.0, "coupon_frequency": "quarterly",
        "day_count_convention": "Actual/365", "business_day_convention": "next",
        "issue_date": "2026-01-10", "maturity_date": "2026-12-10",
        "settlement_date": "2026-07-06", "rating": None,
    }
    r = client.post("/api/price", json=body)
    assert r.status_code == 200, r.text
    b = r.json()
    assert b["pricing_method"] == "CDA"
    assert b["g_spread_bps"] is None and b["credit_spread_bps"] is None
    assert len(b["curves_used"]) == 1
    assert "CDA" in b["explanation_en"]


def test_price_usd_bond_beyond_3y_triggers_proxy(client):
    r = client.post("/api/price", json=_bond(
        currency="USD", rating="A", maturity_date="2031-07-10"))
    assert r.status_code == 200, r.text
    b = r.json()
    assert len(b["curves_used"]) == 3                     # sovereign + corp + AA proxy
    assert "proxies the sovereign" in b["explanation_en"]
    assert "proxy soberano" in b["explanation_es"]


# --- /price: errors ----------------------------------------------------------

def test_price_sub_bbb_rejected_400(client):
    r = client.post("/api/price", json=_bond(rating="BB"))
    assert r.status_code == 400
    body = r.json()
    assert "error_en" in body and "error_es" in body and "BB" in body["error_en"]


def test_price_bond_missing_rating_400(client):
    r = client.post("/api/price", json=_bond(rating=None))
    assert r.status_code == 400
    assert "error_es" in r.json()


def test_price_maturity_before_settlement_422(client):
    r = client.post("/api/price", json=_bond(maturity_date="2026-01-01"))
    assert r.status_code == 422
    assert "error_en" in r.json()


def test_price_bad_enum_400(client):
    r = client.post("/api/price", json=_bond(currency="EUR"))
    assert r.status_code == 400
    assert "error_en" in r.json() and "error_es" in r.json()


def test_price_cda_missing_issuer_type_400(client):
    body = _bond(instrument_type="cda", rating=None)
    body.pop("issuer_type", None)
    r = client.post("/api/price", json=body)
    assert r.status_code == 400


# --- /curves -----------------------------------------------------------------

def test_curves_latest_sovereign(client):
    r = client.get("/api/curves/latest", params={"currency": "PYG", "type": "sovereign"})
    assert r.status_code == 200, r.text
    b = r.json()
    assert b["as_of_date"] == "2026-06-26" and b["type"] == "sovereign"
    # Daily sovereign curve is thinned for JSON display; CSV keeps full resolution.
    assert 0 < len(b["data"]) <= 200 and b["data"][0]["rate_pct"] == 7.0


def test_curves_latest_corporate(client):
    r = client.get("/api/curves/latest",
                   params={"currency": "PYG", "type": "corporate", "rating": "BBB"})
    assert r.status_code == 200, r.text
    b = r.json()
    assert b["rating"] == "BBB" and len(b["data"]) == 39


def test_curves_latest_corporate_requires_rating_400(client):
    r = client.get("/api/curves/latest", params={"currency": "PYG", "type": "corporate"})
    assert r.status_code == 400
    assert "error_en" in r.json()


def test_curves_latest_cda(client):
    r = client.get("/api/curves/latest", params={
        "currency": "PYG", "type": "cda", "institution_type": "banco"})
    assert r.status_code == 200, r.text
    assert len(r.json()["data"]) == 5


def test_curves_history_range(client):
    r = client.get("/api/curves/history", params={
        "currency": "PYG", "type": "corporate", "rating": "BBB",
        "from_date": "2026-01-01", "to_date": "2026-12-31"})
    assert r.status_code == 200, r.text
    snaps = r.json()["snapshots"]
    assert len(snaps) == 1 and snaps[0]["as_of_date"] == "2026-05-01"
    assert len(snaps[0]["data"]) == 39


def test_curves_latest_csv(client):
    r = client.get("/api/curves/latest", params={
        "currency": "PYG", "type": "corporate", "rating": "BBB", "format": "csv"})
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/csv")
    assert "attachment" in r.headers["content-disposition"]
    lines = r.text.strip().splitlines()
    assert lines[0] == "as_of_date,tenor_years,rate_pct"
    assert len(lines) == 40                          # header + 39 tenors


def test_curves_history_csv(client):
    r = client.get("/api/curves/history", params={
        "currency": "PYG", "type": "sovereign", "format": "csv"})
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/csv")
    assert r.text.startswith("as_of_date,tenor_years,rate_pct")


def test_curves_metadata(client):
    r = client.get("/api/curves/metadata")
    assert r.status_code == 200, r.text
    curves = r.json()["curves"]
    types = {c["curve_type"] for c in curves}
    assert {"sovereign_pyg_zero", "corporate_pyg", "cda"} <= types
    assert all(c["status"] == "SUCCESS" for c in curves)
