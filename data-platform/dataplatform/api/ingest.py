"""Admin ingestion endpoint (build_order.md Step 7).

`POST /api/ingest/trigger` — manually kick off the monthly ingestion pipeline.
Internal admin use only; not exposed to traders. Runs synchronously: the
scrapers drive headless Chromium and can take minutes, which is acceptable for a
hand-triggered admin action.
"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from dataplatform import config
from dataplatform.db import get_connection, init_db
from dataplatform.ingestion.pipeline import ALL_SOURCES, run_ingestion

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


# Exposed for discoverability (e.g. an admin UI listing runnable sources).
VALID_SOURCES = ALL_SOURCES
