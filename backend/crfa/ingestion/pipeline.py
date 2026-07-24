"""Full ingestion pipeline orchestrator (build_order.md Step 7).

Wires the per-source scrapers built in Steps 2-6 into a single ordered run that
can be triggered programmatically (``run_ingestion``) or over HTTP
(``POST /api/ingest/trigger``).

Ordering matters: the USD sovereign curve is *derived* from the PYG zero curve
and FX forward curve, so those must be ingested first. Each step is independent
otherwise — a failure in one source is logged (status FAILED in ``curve_metadata``)
and never aborts the rest of the pipeline nor overwrites prior good data, per
data/ingestion.md ("retain the prior month's snapshot as the active curve").

Idempotency is inherited from the individual scrapers: snapshots already present
(SUCCESS metadata) are skipped and all writes go through ``INSERT OR IGNORE``, so
re-running on a populated database creates no duplicates.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from typing import Callable

from crfa.ingestion import (
    cda,
    corporate,
    fx_forward,
    irm_auctions,
    sovereign_pyg,
    sovereign_usd,
)
from crfa.ingestion.common import log_metadata

# --- per-source accounting metadata -----------------------------------------
# Maps each canonical source name (as used by /api/ingest/trigger) to the table
# its rows land in and, where a table is shared, how to attribute a scraper's
# summary ids and count rows for that source.


@dataclass(frozen=True)
class _Src:
    table: str
    currency: str | None = None      # filter for tables shared across currencies
    id_suffix: str | None = None     # summary ids look like "2026-05-01/PYG"


SOURCES: dict[str, _Src] = {
    "sovereign_pyg_zero": _Src("sovereign_pyg_zero"),
    "fx_forward": _Src("fx_forward"),
    "sovereign_usd_zero": _Src("sovereign_usd_zero"),
    "corporate_pyg": _Src("corporate_curves", currency="PYG", id_suffix="/PYG"),
    "corporate_usd": _Src("corporate_curves", currency="USD", id_suffix="/USD"),
    "cda": _Src("cda_rates"),
    "irm_auction": _Src("irm_auctions"),
}


# --- pipeline steps ----------------------------------------------------------
# A step is one scraper invocation. Some steps serve two sources: the corporate
# scraper captures the PYG and USD curves in a single browser session, so both
# corporate_pyg and corporate_usd are satisfied by the one `corporate` step.


@dataclass(frozen=True)
class Step:
    name: str
    sources: tuple[str, ...]
    run: Callable[..., dict]


def _run_sovereign_pyg(conn, *, headless, full_history, progress):
    return sovereign_pyg.ingest(conn, full_history=full_history,
                                headless=headless, progress=progress)


def _run_fx_forward(conn, *, headless, full_history, progress):
    return fx_forward.ingest(conn, full_history=full_history,
                             headless=headless, progress=progress)


def _run_sovereign_usd(conn, *, headless, full_history, progress):
    # Derived from data already in the DB — no browser, no headless flag.
    return sovereign_usd.derive(conn, full_history=full_history, progress=progress)


def _run_corporate(conn, *, headless, full_history, progress):
    # Latest published period only (Phase 1 scope); historical backfill is the
    # one-off CSV path, not part of the monthly pipeline.
    return corporate.scrape(conn, headless=headless, progress=progress)


def _run_cda(conn, *, headless, full_history, progress):
    # One XLSX download carries the full monthly history for both currencies.
    return cda.ingest(conn, headless=headless, progress=progress)


def _run_irm_auctions(conn, *, headless, full_history, progress):
    # Reference auction data, independent of the curve steps: the monthly run
    # grabs the latest auction; a backfill pulls the full modern-era history.
    return irm_auctions.ingest(conn, full_history=full_history,
                               headless=headless, progress=progress)


STEPS: tuple[Step, ...] = (
    Step("sovereign_pyg", ("sovereign_pyg_zero",), _run_sovereign_pyg),
    Step("fx_forward", ("fx_forward",), _run_fx_forward),
    Step("sovereign_usd", ("sovereign_usd_zero",), _run_sovereign_usd),
    Step("corporate", ("corporate_pyg", "corporate_usd"), _run_corporate),
    Step("cda", ("cda",), _run_cda),
    Step("irm_auctions", ("irm_auction",), _run_irm_auctions),
)

# Canonical source order, as surfaced to callers of the API.
ALL_SOURCES: tuple[str, ...] = tuple(s for step in STEPS for s in step.sources)


def plan_steps(sources: list[str] | None = None) -> list[tuple[Step, list[str]]]:
    """The ordered steps ``run_ingestion(sources=...)`` would execute.

    Returns ``[(step, sources_to_run), ...]`` in canonical order — the same
    filtering ``run_ingestion`` applies internally, exposed so a caller can know
    the step count and names *before* the (minutes-long) run starts, e.g. to
    drive a progress bar over a streamed run. Raises ``ValueError`` on unknown
    source names, matching ``run_ingestion``.
    """
    requested = _validate_sources(sources)
    plan: list[tuple[Step, list[str]]] = []
    for step in STEPS:
        step_sources = [s for s in step.sources
                        if requested is None or s in requested]
        if step_sources:
            plan.append((step, step_sources))
    return plan


# --- orchestration -----------------------------------------------------------


def _validate_sources(sources: list[str] | None) -> set[str] | None:
    if sources is None:
        return None
    unknown = [s for s in sources if s not in SOURCES]
    if unknown:
        raise ValueError(
            f"unknown source(s): {unknown}; valid: {sorted(SOURCES)}")
    return set(sources)


def _match(ids: list[str], suffix: str | None) -> list[str]:
    """Ids attributable to a source.

    For a currency-filtered source (``suffix`` set), an id carries the currency
    (``"2026-05-01/USD"``) and matches only that currency — *unless* it is a bare
    id with no ``/`` (a whole-scrape outcome, e.g. the corporate scraper failing
    to read the period), which applies to every currency it serves.
    """
    if suffix is None:
        return list(ids)
    return [i for i in ids if i.endswith(suffix) or "/" not in i]


def _row_count(conn: sqlite3.Connection, spec: _Src) -> int:
    """Current row count for a source's table (currency-filtered if shared)."""
    sql = f"SELECT COUNT(*) FROM {spec.table}"
    params: list = []
    if spec.currency:
        sql += " WHERE currency = ?"
        params.append(spec.currency)
    return conn.execute(sql, params).fetchone()[0]


def _latest_failure_note(conn: sqlite3.Connection, curve_type: str) -> str | None:
    """The reason the scraper logged for its most recent FAILED/VALIDATION_ERROR."""
    row = conn.execute(
        "SELECT status, notes FROM curve_metadata WHERE curve_type = ? AND status IN "
        "('FAILED', 'VALIDATION_ERROR') ORDER BY ingestion_timestamp DESC, id DESC "
        "LIMIT 1", (curve_type,)).fetchone()
    if not row:
        return None
    return row[1] or row[0]


def _source_result(conn: sqlite3.Connection, src: str, summary: dict, delta: int) -> dict:
    """Collapse a scraper summary + measured row delta into one per-source result.

    ``rows_ingested`` is the *actual* number of rows the step added to the table
    (a DB delta), so an idempotent re-run — where the scraper re-writes existing
    snapshots via INSERT OR IGNORE — honestly reports SKIPPED with 0 rows, while a
    genuinely new snapshot reports its true insert count. ``detail`` explains the
    status in plain language.
    """
    spec = SOURCES[src]
    if (_match(summary.get("failed", []), spec.id_suffix)
            or _match(summary.get("validation_error", []), spec.id_suffix)):
        # Prior good data is untouched; the scraper already logged the reason.
        note = _latest_failure_note(conn, src)
        detail = (f"Validation/fetch failed — prior snapshot kept."
                  + (f" Reason: {note}" if note else ""))
        return {"source": src, "status": "FAILED", "rows_ingested": 0, "detail": detail}
    if delta > 0:
        written = _match(summary.get("written", []), spec.id_suffix)
        as_of = max((w.split("/")[0] for w in written), default=None)
        result = {"source": src, "status": "SUCCESS", "rows_ingested": delta,
                  "detail": f"Ingested snapshot {as_of} ({delta} rows)." if as_of
                  else f"Ingested {delta} rows."}
        if as_of:
            result["as_of_date"] = as_of
        return result
    # No net-new rows and nothing failed -> already up to date (idempotent).
    return {"source": src, "status": "SKIPPED", "rows_ingested": 0,
            "detail": "Latest published snapshot is already in the database — "
                      "nothing new to fetch."}


def _overall_status(results: list[dict]) -> str:
    if not results:
        return "SUCCESS"
    statuses = {r["status"] for r in results}
    if statuses == {"FAILED"}:
        return "FAILED"
    if "FAILED" in statuses:
        return "PARTIAL"
    return "SUCCESS"


def run_ingestion(
    conn: sqlite3.Connection,
    sources: list[str] | None = None,
    *,
    headless: bool = True,
    full_history: bool = False,
    runners: dict[str, Callable[..., dict]] | None = None,
    progress=print,
) -> dict:
    """Run the ingestion pipeline and return a per-source report.

    * ``sources=None`` runs every source in dependency order. A subset re-runs
      only those scrapers (still in canonical order); the USD derivation reads
      whatever PYG/FX data is already in the DB.
    * ``full_history=True`` pulls all available history for the sources that
      support it (first-run backfill); the default monthly run is latest-only.
    * ``runners`` overrides a step's callable by step name — used by tests to
      exercise the orchestration without hitting the network. Each runner takes
      ``(conn, *, headless, full_history, progress)`` and returns a scraper
      summary (``written``/``skipped``/``validation_error``/``failed`` lists).

    Returns ``{"status", "sources", "results"}`` matching the /api/ingest/trigger
    response schema. A scraper raising is caught, logged FAILED, and does not
    abort the remaining steps.
    """
    requested = _validate_sources(sources)
    runners = runners or {}
    results: list[dict] = []

    for step in STEPS:
        step_sources = [s for s in step.sources
                        if requested is None or s in requested]
        if not step_sources:
            continue

        runner = runners.get(step.name, step.run)
        progress(f"\n=== {step.name} ===")
        before = {src: _row_count(conn, SOURCES[src]) for src in step_sources}
        try:
            summary = runner(conn, headless=headless,
                             full_history=full_history, progress=progress)
        except Exception as exc:  # one scraper must never sink the pipeline
            progress(f"{step.name} EXCEPTION: {exc}")
            for src in step_sources:
                log_metadata(conn, as_of_date="unknown", curve_type=src,
                             source_url=None, row_count=None, status="FAILED",
                             notes=f"pipeline exception: {exc}")
                results.append({"source": src, "status": "FAILED",
                                "rows_ingested": 0, "error": str(exc),
                                "detail": f"Scraper raised an exception: {exc}"})
            continue

        for src in step_sources:
            delta = _row_count(conn, SOURCES[src]) - before[src]
            results.append(_source_result(conn, src, summary, delta))

    return {"status": _overall_status(results),
            "sources": sources, "results": results}
