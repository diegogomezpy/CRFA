"""FastAPI application factory.

Mounts the API routers under the ``/api`` base path (see api/endpoints.md). Only
the admin ingestion trigger is wired in at Step 7; the pricing and curve-data
endpoints are added in Step 13.
"""

from __future__ import annotations

from fastapi import FastAPI

from crfa.api.ingest import router as ingest_router


def create_app() -> FastAPI:
    app = FastAPI(title="CRFA API", version="0.1.0")
    app.include_router(ingest_router, prefix="/api")

    @app.get("/api/health")
    def health() -> dict:
        return {"status": "ok"}

    return app


app = create_app()
