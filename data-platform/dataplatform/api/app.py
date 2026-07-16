"""FastAPI application factory (BCP data platform).

Mounts the data-serving routers under the ``/api`` base path and installs
bilingual error handlers so every failure returns the
``{"error_en", "error_es"}`` contract with the right HTTP status:

* ``DataError`` → status from its code (400 for malformed/invalid input,
  422 for well-formed-but-unservable), body carries the error's own messages.
* Pydantic request validation (bad enum, missing/typed field) → 400 with a
  generic bilingual message.
* Any uncaught exception → 500 with a generic bilingual message (no internals
  leaked).
"""

from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from dataplatform.api.curves import router as curves_router
from dataplatform.api.deps import DEFAULT_ERROR_STATUS, HTTP_STATUS_BY_CODE
from dataplatform.api.ingest import router as ingest_router
from dataplatform.errors import DataError


def create_app() -> FastAPI:
    app = FastAPI(title="BCP Data Platform API", version="0.1.0")
    app.include_router(ingest_router, prefix="/api")
    app.include_router(curves_router, prefix="/api")

    @app.exception_handler(DataError)
    async def _data_error(_: Request, exc: DataError) -> JSONResponse:
        status = HTTP_STATUS_BY_CODE.get(exc.code, DEFAULT_ERROR_STATUS)
        return JSONResponse(status_code=status,
                            content={"error_en": exc.error_en, "error_es": exc.error_es})

    @app.exception_handler(RequestValidationError)
    async def _validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
        return JSONResponse(status_code=400, content={
            "error_en": "Invalid request — check field names, types, and values.",
            "error_es": "Solicitud inválida — verifique nombres, tipos y valores de "
                        "los campos."})

    @app.exception_handler(Exception)
    async def _unhandled(_: Request, exc: Exception) -> JSONResponse:
        return JSONResponse(status_code=500, content={
            "error_en": "Internal server error.",
            "error_es": "Error interno del servidor."})

    @app.get("/api/health")
    def health() -> dict:
        return {"status": "ok"}

    return app


app = create_app()
