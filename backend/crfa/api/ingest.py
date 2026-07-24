"""Admin ingestion endpoint (build_order.md Step 7).

`POST /api/ingest/trigger` — manually kick off the monthly ingestion pipeline,
returning the full per-source report once the whole run finishes.

`POST /api/ingest/stream` — same run, but streams NDJSON progress events as each
step and each per-date scrape completes, so an admin UI can show a live progress
bar instead of a blind spinner. The scrapers already emit progress messages (a
``progress`` callback that normally prints to stdout); this endpoint routes those
messages to the client.

Internal admin use only; not exposed to traders. The scrapers drive headless
Chromium and can take minutes, which is acceptable for a hand-triggered action.
"""

from __future__ import annotations

import asyncio
import json
import queue
import threading

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from crfa import config
from crfa.db import get_connection, init_db
from crfa.ingestion.pipeline import (
    ALL_SOURCES,
    _overall_status,
    plan_steps,
    run_ingestion,
)

router = APIRouter()


class IngestRequest(BaseModel):
    # Omit to run the full pipeline in order; include names to re-run a subset.
    sources: list[str] | None = None


class SourceResult(BaseModel):
    source: str
    status: str
    rows_ingested: int
    detail: str | None = None


class IngestResponse(BaseModel):
    status: str
    results: list[SourceResult]


@router.post("/ingest/trigger", response_model=IngestResponse)
def trigger_ingestion(req: IngestRequest) -> dict:
    init_db(config.DB_PATH)
    try:
        with get_connection(config.DB_PATH) as conn:
            return run_ingestion(conn, sources=req.sources)
    except ValueError as exc:  # unknown source name(s)
        raise HTTPException(status_code=400, detail={
            "error_en": str(exc),
            "error_es": "Fuente de datos desconocida en la solicitud.",
        })


@router.post("/ingest/stream")
def stream_ingestion(req: IngestRequest) -> StreamingResponse:
    """Run the pipeline step-by-step, streaming NDJSON progress events.

    Each line is one JSON object with a ``type``:
      * ``start``     — ``{total_steps, steps: [name, ...]}`` (before any work)
      * ``step_start``— ``{index, step, sources}``
      * ``log``       — ``{index, step, message}`` (a scraper progress line)
      * ``step_done`` — ``{index, step, results: [...]}``
      * ``done``      — ``{status, results: [...]}`` (terminal, success/partial)
      * ``error``     — ``{error_en, error_es}`` (terminal, setup failure)

    The blocking pipeline runs in a worker thread; its progress messages are
    handed to the async response generator through a thread-safe queue.
    """
    init_db(config.DB_PATH)

    # Validate up front so an unknown source is a clean 400, not a mid-stream error.
    try:
        plan = plan_steps(req.sources)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail={
            "error_en": str(exc),
            "error_es": "Fuente de datos desconocida en la solicitud.",
        })

    events: queue.Queue = queue.Queue()

    def worker() -> None:
        try:
            events.put({"type": "start", "total_steps": len(plan),
                        "steps": [step.name for step, _ in plan]})
            all_results: list[dict] = []
            with get_connection(config.DB_PATH) as conn:
                for index, (step, step_sources) in enumerate(plan):
                    events.put({"type": "step_start", "index": index,
                                "step": step.name, "sources": step_sources})

                    def progress(msg, _i=index, _n=step.name) -> None:
                        text = str(msg).strip()
                        if text:  # scrapers emit blank "=== banner" spacers
                            events.put({"type": "log", "index": _i,
                                        "step": _n, "message": text})

                    report = run_ingestion(conn, sources=step_sources,
                                           progress=progress)
                    all_results.extend(report["results"])
                    events.put({"type": "step_done", "index": index,
                                "step": step.name, "results": report["results"]})
            events.put({"type": "done", "status": _overall_status(all_results),
                        "results": all_results})
        except Exception as exc:  # pragma: no cover - defensive
            events.put({"type": "error",
                        "error_en": f"Ingestion run failed: {exc}",
                        "error_es": f"La ejecución de la ingesta falló: {exc}"})
        finally:
            events.put(None)  # sentinel: stream complete

    async def generate():
        loop = asyncio.get_running_loop()
        thread = threading.Thread(target=worker, name="ingest-stream", daemon=True)
        thread.start()
        while True:
            event = await loop.run_in_executor(None, events.get)
            if event is None:
                break
            yield json.dumps(event) + "\n"

    return StreamingResponse(
        generate(),
        media_type="application/x-ndjson",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


# Exposed for discoverability (e.g. an admin UI listing runnable sources).
VALID_SOURCES = ALL_SOURCES
