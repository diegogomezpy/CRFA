# CRFA Backend

Python backend for the Cotizador Automatizado de Renta Fija — data ingestion,
pricing engine, and FastAPI API. See the docs in the repo root (`../data`,
`../pricing`, `../api`) for specifications and `../build_order.md` for the
implementation sequence.

## Requirements

- Python 3.11+ (developed on 3.12)

## Setup

```bash
cd backend
python3 -m venv .venv                  # venv lives at backend/.venv
source .venv/bin/activate

pip install -r requirements-dev.txt   # runtime + test deps (pulls in requirements.txt)
pip install -e .                       # register the `crfa` package (pyproject.toml)
playwright install chromium            # browser for the BCP scraper (see below)
```

The scrapers pull curve data from the Central Bank of Paraguay (BCP) with
Playwright driving a headless Chromium. The BCP pages sit behind a Cloudflare
challenge that a plain HTTP request can't clear, and the data is then read
straight from the rendered page (a hidden `#datatable` for the sovereign/FX
curves, the dashboard's own data API for the corporate curves, and a
Cloudflare-cleared file download for CDA). So the `playwright install chromium`
step is required before running any ingestion.

## Database

The database is a local SQLite file at `backend/crfa.db` (git-ignored,
regenerable). Create it and verify the schema:

```bash
python scripts/init_db.py            # create/verify tables (idempotent)
python scripts/test_roundtrip.py     # Step 1: schema + insert/read validation
```

Override the location with the `CRFA_DB_PATH` environment variable.

## Run the API

```bash
python -m uvicorn crfa.api.app:app --port 8000     # add --reload for dev
```

`crfa.api.app:app` is the FastAPI instance built by `create_app()`. All routers
(ingest, pricing, curves, analytics) mount under the `/api` prefix, and errors
return the bilingual `{"error_en", "error_es"}` contract. Smoke-test with the
health endpoint:

```bash
curl http://127.0.0.1:8000/api/health   # -> {"status": "ok"}
```

Host and port default to `127.0.0.1:8000`; override with uvicorn's own
`--host` / `--port` flags.

**SQLite note:** `get_connection` opens with `check_same_thread=False`. FastAPI runs
sync endpoints on an anyio threadpool and may use different threads for a request's
dependency and its body, so the default thread check causes intermittent 500s under
concurrent requests. Each request still gets its own connection, closed when it ends.

## Run ingestion

```bash
python scripts/run_ingestion.py                      # full pipeline, latest snapshots
python scripts/run_ingestion.py --full-history       # first-run historical backfill
python scripts/run_ingestion.py --sources cda        # re-run a subset
python scripts/run_ingestion.py --headed             # show the browser (debugging)
```

Sources, in pipeline order: `sovereign_pyg_zero`, `fx_forward`,
`sovereign_usd_zero`, `corporate_pyg`, `corporate_usd`, `cda`, `irm_auction`.
Runs are idempotent (already-ingested snapshots are skipped) and fault-isolated
(one failing source never aborts the rest or overwrites good data).

The same run is available over HTTP for the admin panel: `POST /api/ingest/trigger`
(blocking) or `POST /api/ingest/stream` (NDJSON progress events). See
[`../data/ingestion.md`](../data/ingestion.md).

## Tests

```bash
pytest                               # from the backend/ directory
```

`pyproject.toml` sets `testpaths = ["tests"]`, so a bare `pytest` collects the
whole suite.

## Layout

```
crfa/
  config.py         # source URLs, expected row counts, thresholds
  data_quality.py   # data-quality flags computed on read (never mutates rows)
  db/               # schema.sql, connection + init helpers
  ingestion/        # scrapers (Playwright/BCP) + pipeline (Steps 2-7)
  pricing/          # cash flows, YTM, curves, spreads, risk, explanations (Steps 8-12)
  viz/              # curve/spread/surface data builders + HTML exporters
  api/              # FastAPI app + routers (Step 13)
scripts/            # operational CLI scripts (init_db, ingestion, HTML exports)
tests/              # pytest suite
```
