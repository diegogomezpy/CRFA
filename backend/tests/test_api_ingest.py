"""Contract tests for POST /api/ingest/trigger (no network).

The pipeline itself is unit-tested in test_pipeline.py; here we only verify the
HTTP layer: request parsing, response schema, and error mapping. run_ingestion
is faked so the endpoint never drives a browser.
"""

import pytest
from fastapi.testclient import TestClient

from crfa.api import ingest as ingest_mod
from crfa.api.app import create_app


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(ingest_mod.config, "DB_PATH", tmp_path / "api.db")
    return TestClient(create_app())


def test_health(client):
    r = client.get("/api/health")
    assert r.status_code == 200 and r.json() == {"status": "ok"}


def test_trigger_full_run_returns_schema(client, monkeypatch):
    canned = {
        "status": "SUCCESS",
        "sources": None,
        "results": [
            {"source": "sovereign_pyg_zero", "status": "SUCCESS",
             "rows_ingested": 3650, "as_of_date": "2026-06-26"},
            {"source": "cda", "status": "SUCCESS", "rows_ingested": 84},
        ],
    }
    seen = {}

    def fake(conn, sources=None, **kw):
        seen["sources"] = sources
        return canned

    monkeypatch.setattr(ingest_mod, "run_ingestion", fake)

    r = client.post("/api/ingest/trigger", json={})
    assert r.status_code == 200
    body = r.json()
    assert seen["sources"] is None                       # omitted -> full run
    assert body["status"] == "SUCCESS"
    # response_model strips extras (as_of_date) to the declared schema
    assert body["results"][0] == {
        "source": "sovereign_pyg_zero", "status": "SUCCESS", "rows_ingested": 3650,
        "detail": None}
    assert set(body["results"][1]) == {"source", "status", "rows_ingested", "detail"}


def test_trigger_subset_forwards_sources(client, monkeypatch):
    seen = {}

    def fake(conn, sources=None, **kw):
        seen["sources"] = sources
        return {"status": "SUCCESS", "sources": sources, "results": []}

    monkeypatch.setattr(ingest_mod, "run_ingestion", fake)
    r = client.post("/api/ingest/trigger", json={"sources": ["cda", "corporate_pyg"]})
    assert r.status_code == 200
    assert seen["sources"] == ["cda", "corporate_pyg"]


def test_trigger_unknown_source_returns_400(client):
    # Real run_ingestion validates source names up front (no network hit).
    r = client.post("/api/ingest/trigger", json={"sources": ["bogus"]})
    assert r.status_code == 400
    detail = r.json()["detail"]
    assert "error_en" in detail and "error_es" in detail
    assert "bogus" in detail["error_en"]
