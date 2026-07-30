"""Unit tests for the ingestion pipeline orchestrator (no network).

Fake runners stand in for the real scrapers: they write rows into the temp DB
and return the same summary shape the scrapers produce, so the orchestrator's
attribution, row counting, ordering, idempotency and failure handling are all
exercised end-to-end without hitting BCP.
"""

import pytest

from crfa.ingestion import pipeline
from crfa.ingestion.pipeline import ALL_SOURCES, run_ingestion


def _ins(conn, table, cols, rows):
    ph = ",".join("?" * len(cols))
    conn.executemany(
        f"INSERT OR IGNORE INTO {table} ({','.join(cols)}) VALUES ({ph})", rows)
    conn.commit()


def _fake(summary, insert=None, log=None):
    """Build a runner that records its call, optionally inserts rows, returns summary."""
    def runner(conn, *, headless, full_history, progress):
        if log is not None:
            log.append((headless, full_history))
        if insert is not None:
            insert(conn)
        return summary
    return runner


# --- realistic per-source fakes for a clean full run ------------------------

def _full_run_runners():
    return {
        "sovereign_pyg": _fake(
            {"written": ["2026-06-26"], "skipped": [], "validation_error": [], "failed": []},
            lambda c: _ins(c, "sovereign_pyg_zero", ("as_of_date", "plazo_days", "yield_pct"),
                           [("2026-06-26", d, 7.0) for d in (1, 2, 3)])),
        "fx_forward": _fake(
            {"written": ["2026-07-01"], "skipped": [], "validation_error": [], "failed": []},
            lambda c: _ins(c, "fx_forward", ("as_of_date", "plazo_days", "cotizacion_pygusd"),
                           [("2026-07-01", d, 6000.0 + d) for d in (1, 2)])),
        "sovereign_usd": _fake(
            {"written": ["2026-06-26"], "skipped": [], "validation_error": [], "failed": []},
            lambda c: _ins(c, "sovereign_usd_zero", ("as_of_date", "plazo_days", "yield_pct"),
                           [("2026-06-26", d, 4.0) for d in (1, 2)])),
        "corporate": _fake(
            {"written": ["2026-05-01/PYG", "2026-05-01/USD"], "skipped": [],
             "validation_error": [], "failed": []},
            lambda c: _ins(
                c, "corporate_curves",
                ("as_of_date", "currency", "rating", "tenor_years", "zero_rate_pct"),
                [("2026-05-01", "PYG", "AAA", 0.5, 9.0), ("2026-05-01", "PYG", "AA", 0.5, 9.5),
                 ("2026-05-01", "PYG", "A", 0.5, 10.0),  # 3 PYG rows
                 ("2026-05-01", "USD", "AA", 0.5, 5.0), ("2026-05-01", "USD", "A", 0.5, 5.5)])),  # 2 USD
        "cda": _fake(
            {"written": ["2026-05-01/PYG", "2026-05-01/USD"], "skipped": [],
             "validation_error": [], "failed": []},
            lambda c: _ins(
                c, "cda_rates",
                ("as_of_date", "currency", "institution_type", "tenor_days", "rate_nominal_pct"),
                [("2026-05-01", "PYG", "banco", 30, 4.0), ("2026-05-01", "PYG", "financiera", 30, 3.5),
                 ("2026-05-01", "USD", "banco", 30, 1.0)])),  # 3 total
        # Every step needs a fake: an unmocked step falls through to its real
        # runner (`runners.get(step.name, step.run)`), which would drive a live
        # browser against BCP from the test suite.
        "irm_auctions": _fake(
            {"written": ["2026-06-25"], "skipped": [], "validation_error": [], "failed": []},
            lambda c: _ins(
                c, "irm_auctions",
                ("auction_date", "plazo_days", "monto_maximo", "monto_ofertado",
                 "monto_asignado", "tasa_adjudicacion_pct"),
                [("2026-06-25", 91, 10**12, 10**12, 10**12, 6.5),
                 ("2026-06-25", 182, 10**12, 10**12, 10**12, 7.0)])),  # 2 rows
    }


def test_full_run_clean_db(db_conn):
    report = run_ingestion(db_conn, runners=_full_run_runners(), progress=lambda *_: None)

    assert report["status"] == "SUCCESS"
    # One result per canonical source, in order.
    assert [r["source"] for r in report["results"]] == list(ALL_SOURCES)
    assert all(r["status"] == "SUCCESS" for r in report["results"])

    rows = {r["source"]: r["rows_ingested"] for r in report["results"]}
    assert rows["sovereign_pyg_zero"] == 3
    assert rows["fx_forward"] == 2
    assert rows["sovereign_usd_zero"] == 2
    assert rows["corporate_pyg"] == 3   # PYG rows only
    assert rows["corporate_usd"] == 2   # USD rows only
    assert rows["cda"] == 3             # both currencies
    assert rows["irm_auction"] == 2


def test_runs_in_dependency_order(db_conn):
    order = []
    runners = {s.name: _fake({"written": [], "skipped": [], "validation_error": [], "failed": []},
                             insert=(lambda name: (lambda c: order.append(name)))(s.name))
               for s in pipeline.STEPS}
    run_ingestion(db_conn, runners=runners, progress=lambda *_: None)
    # PYG + FX must precede the USD derivation.
    assert order.index("sovereign_pyg") < order.index("sovereign_usd")
    assert order.index("fx_forward") < order.index("sovereign_usd")
    # Every declared step runs, in declaration order. Derived from STEPS rather
    # than hardcoded so adding a step doesn't silently break this test.
    assert order == [s.name for s in pipeline.STEPS]


def test_idempotent_rerun_reports_skipped(db_conn):
    skip = {"written": [], "skipped": ["2026-06-26"], "validation_error": [], "failed": []}
    runners = {s.name: _fake(skip) for s in pipeline.STEPS}
    report = run_ingestion(db_conn, runners=runners, progress=lambda *_: None)
    assert report["status"] == "SUCCESS"
    assert all(r["status"] == "SKIPPED" and r["rows_ingested"] == 0
               for r in report["results"])


def test_rewrite_without_new_rows_reports_skipped(db_conn):
    # Mirrors the real CDA scraper: it re-writes every month each run via
    # INSERT OR IGNORE and reports them all as "written". With the rows already
    # present, no rows are actually added, so the run must report SKIPPED/0 —
    # not SUCCESS with the whole-table count.
    _ins(db_conn, "cda_rates",
         ("as_of_date", "currency", "institution_type", "tenor_days", "rate_nominal_pct"),
         [("2026-05-01", "PYG", "banco", 30, 4.0)])
    rewriter = _fake(
        {"written": ["2026-05-01/PYG"], "skipped": [], "validation_error": [], "failed": []},
        lambda c: _ins(c, "cda_rates",
                       ("as_of_date", "currency", "institution_type", "tenor_days", "rate_nominal_pct"),
                       [("2026-05-01", "PYG", "banco", 30, 4.0)]))  # duplicate -> no-op
    report = run_ingestion(db_conn, sources=["cda"], runners={"cda": rewriter},
                           progress=lambda *_: None)
    cda = report["results"][0]
    assert cda["source"] == "cda" and cda["status"] == "SKIPPED" and cda["rows_ingested"] == 0
    assert "nothing new" in cda["detail"]
    assert db_conn.execute("SELECT COUNT(*) FROM cda_rates").fetchone()[0] == 1


def test_selective_single_source_runs_only_that_step(db_conn):
    calls = []
    runners = {s.name: _fake({"written": [], "skipped": [], "validation_error": [], "failed": []},
                             insert=(lambda name: (lambda c: calls.append(name)))(s.name))
               for s in pipeline.STEPS}
    report = run_ingestion(db_conn, sources=["cda"], runners=runners, progress=lambda *_: None)
    assert calls == ["cda"]
    assert [r["source"] for r in report["results"]] == ["cda"]


def test_selective_corporate_single_currency(db_conn):
    # Requesting only corporate_pyg still runs the shared corporate scraper once,
    # but reports only the requested currency.
    calls = []
    runners = _full_run_runners()
    base = runners["corporate"]
    runners["corporate"] = lambda *a, **k: (calls.append("corporate"), base(*a, **k))[1]
    report = run_ingestion(db_conn, sources=["corporate_pyg"], runners=runners,
                           progress=lambda *_: None)
    assert calls == ["corporate"]
    assert [r["source"] for r in report["results"]] == ["corporate_pyg"]
    assert report["results"][0]["rows_ingested"] == 3


def test_failed_source_does_not_abort_and_marks_partial(db_conn):
    runners = _full_run_runners()
    runners["sovereign_pyg"] = _fake(
        {"written": [], "skipped": [], "validation_error": [], "failed": ["2026-06-26"]})
    report = run_ingestion(db_conn, runners=runners, progress=lambda *_: None)

    by = {r["source"]: r for r in report["results"]}
    assert by["sovereign_pyg_zero"]["status"] == "FAILED"
    assert by["sovereign_pyg_zero"]["rows_ingested"] == 0
    # downstream steps still ran
    assert by["cda"]["status"] == "SUCCESS"
    assert report["status"] == "PARTIAL"


def test_validation_error_reported_failed(db_conn):
    runners = _full_run_runners()
    runners["fx_forward"] = _fake(
        {"written": [], "skipped": [], "validation_error": ["2026-07-01"], "failed": []})
    report = run_ingestion(db_conn, runners=runners, progress=lambda *_: None)
    fx = next(r for r in report["results"] if r["source"] == "fx_forward")
    assert fx["status"] == "FAILED"


def test_scraper_exception_is_caught_logged_and_pipeline_continues(db_conn):
    def boom(conn, *, headless, full_history, progress):
        raise RuntimeError("cloudflare wall")
    runners = _full_run_runners()
    runners["corporate"] = boom
    report = run_ingestion(db_conn, runners=runners, progress=lambda *_: None)

    corp = [r for r in report["results"] if r["source"].startswith("corporate")]
    assert {r["status"] for r in corp} == {"FAILED"}
    assert all("cloudflare wall" in r.get("error", "") for r in corp)
    # cda (after corporate) still ran
    assert next(r for r in report["results"] if r["source"] == "cda")["status"] == "SUCCESS"
    # FAILED logged to the audit trail, one row per affected source
    logged = {tuple(r) for r in db_conn.execute(
        "SELECT curve_type, status FROM curve_metadata WHERE status='FAILED'").fetchall()}
    assert {("corporate_pyg", "FAILED"), ("corporate_usd", "FAILED")} <= logged


def test_all_failed_marks_overall_failed(db_conn):
    fail = {"written": [], "skipped": [], "validation_error": [], "failed": ["x"]}
    runners = {s.name: _fake(fail) for s in pipeline.STEPS}
    report = run_ingestion(db_conn, runners=runners, progress=lambda *_: None)
    assert report["status"] == "FAILED"


def test_unknown_source_raises(db_conn):
    with pytest.raises(ValueError, match="unknown source"):
        run_ingestion(db_conn, sources=["bogus"], progress=lambda *_: None)


def test_full_history_flag_forwarded(db_conn):
    seen = []
    runners = {s.name: _fake({"written": [], "skipped": [], "validation_error": [], "failed": []},
                             log=seen) for s in pipeline.STEPS}
    run_ingestion(db_conn, full_history=True, runners=runners, progress=lambda *_: None)
    assert seen and all(full for _, full in seen)
