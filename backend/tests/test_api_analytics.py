"""Endpoint tests for /api/analytics/* (seeded temp DB)."""

import pytest
from fastapi.testclient import TestClient

from crfa.api.app import create_app
from crfa.db import get_connection, init_db


def _seed(conn):
    # Sovereign PYG snapshots with a known upward shape (rate = 5 + tenor), each
    # month shifted +1% so the series/percentiles have a clear trend.
    for as_of, bump in (("2026-04-24", -1.0), ("2026-05-29", 0.0), ("2026-06-26", 1.0)):
        conn.executemany(
            "INSERT INTO sovereign_pyg_zero (as_of_date, plazo_days, yield_pct) VALUES (?,?,?)",
            [(as_of, d, 5.0 + d / 365.0 + bump) for d in range(1, 3651)])
    # Corporate PYG BBB, one period, flat-ish above sovereign.
    conn.executemany(
        "INSERT INTO corporate_curves (as_of_date, currency, rating, tenor_years, zero_rate_pct) VALUES (?,?,?,?,?)",
        [("2026-06-01", "PYG", "BBB", round(0.5 + 0.25 * i, 2), 9.0 + 0.1 * (0.5 + 0.25 * i))
         for i in range(39)])
    conn.commit()


@pytest.fixture
def client(tmp_path, monkeypatch):
    db = tmp_path / "an.db"
    init_db(db)
    conn = get_connection(db)
    _seed(conn)
    conn.close()
    monkeypatch.setattr("crfa.api.deps.config.DB_PATH", db)
    return TestClient(create_app())


def test_level_series(client):
    r = client.get("/api/analytics/series", params={
        "metric": "level", "currency": "PYG", "type": "sovereign", "tenor": 5})
    assert r.status_code == 200, r.text
    b = r.json()
    assert b["unit"] == "%" and len(b["points"]) == 3
    # 5y rate = 5 + 5 (+1 in June). May ~10, June ~11.
    by = {p["as_of_date"]: p["value"] for p in b["points"]}
    assert by["2026-05-29"] == pytest.approx(10.0, abs=0.05)
    assert by["2026-06-26"] == pytest.approx(11.0, abs=0.05)


def test_slope_series_bps(client):
    r = client.get("/api/analytics/series", params={
        "metric": "slope", "currency": "PYG", "type": "sovereign", "tenor": 2, "tenor2": 10})
    b = r.json()
    assert b["unit"] == "bps"
    # slope = (rate(10) - rate(2)) = 8 percentage points = 800 bps (parallel, both dates).
    assert all(p["value"] == pytest.approx(800.0, abs=1.0) for p in b["points"])


def test_spread_corporate_minus_sovereign(client):
    r = client.get("/api/analytics/series", params={
        "metric": "spread", "currency": "PYG", "type": "corporate", "rating": "BBB",
        "tenor": 5, "type2": "sovereign"})
    assert r.status_code == 200, r.text
    b = r.json()
    assert b["unit"] == "bps" and len(b["points"]) >= 1
    # corp 5y ~9.5, sovereign 5y ~10 (May) -> spread ~ -50bps; just assert it computed.
    assert isinstance(b["points"][0]["value"], (int, float))


def test_forward_series(client):
    r = client.get("/api/analytics/series", params={
        "metric": "forward", "currency": "PYG", "type": "sovereign", "tenor": 1, "tenor2": 2})
    b = r.json()
    assert b["unit"] == "%" and len(b["points"]) == 3
    assert all(p["value"] > 0 for p in b["points"])       # forward rate positive


def test_series_missing_param_400(client):
    r = client.get("/api/analytics/series", params={
        "metric": "slope", "currency": "PYG", "type": "sovereign", "tenor": 2})  # no tenor2
    assert r.status_code == 400
    assert "error_en" in r.json()


def test_series_csv(client):
    r = client.get("/api/analytics/series", params={
        "metric": "level", "currency": "PYG", "type": "sovereign", "tenor": 5, "format": "csv"})
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/csv")
    assert r.text.splitlines()[0] == "as_of_date,value"


def test_heatmap(client):
    r = client.get("/api/analytics/heatmap", params={"currency": "PYG", "type": "sovereign"})
    assert r.status_code == 200, r.text
    b = r.json()
    assert len(b["dates"]) == 3 and len(b["tenors"]) >= 10
    assert len(b["z"]) == 3 and len(b["z"][0]) == len(b["tenors"])
    assert b["min"] is not None and b["max"] > b["min"]


def test_correlation(client):
    # Seed enough sovereign snapshots via the fixture (3) is < 4 -> insufficient.
    r = client.get("/api/analytics/correlation", params={"currency": "PYG", "type": "sovereign"})
    assert r.status_code == 422           # only 3 snapshots -> < 4 changes
    assert "error_en" in r.json()


def test_curve_diff(client):
    r = client.get("/api/analytics/curve-diff", params={
        "currency": "PYG", "type": "sovereign", "date_a": "2026-04-24", "date_b": "2026-06-26"})
    assert r.status_code == 200, r.text
    b = r.json()
    assert b["date_a"] == "2026-04-24" and b["date_b"] == "2026-06-26"
    # June is +2% vs April everywhere in the seed -> delta ~ +200 bps.
    assert all(p["delta_bps"] == pytest.approx(200.0, abs=1.0) for p in b["points"])


def test_percentiles(client):
    r = client.get("/api/analytics/percentiles", params={
        "currency": "PYG", "type": "sovereign"})
    assert r.status_code == 200, r.text
    b = r.json()
    assert b["n_snapshots"] == 3 and b["latest_as_of"] == "2026-06-26"
    band5 = next(x for x in b["bands"] if x["tenor"] == 5.0)
    # latest (June, ~11) sits at/above the median of {~10, ~11}.
    assert band5["latest"] >= band5["p50"]
    assert band5["min"] <= band5["p50"] <= band5["max"]
