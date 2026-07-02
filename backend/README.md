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
python3 -m venv .venv
source .venv/bin/activate

pip install -r requirements-dev.txt   # runtime + test deps
pip install -e .                       # register the `crfa` package
playwright install chromium            # browser for the Superintendency scraper
```

## Database

The database is a local SQLite file at `backend/crfa.db` (git-ignored,
regenerable). Create it and verify the schema:

```bash
python scripts/init_db.py            # create/verify tables (idempotent)
python scripts/test_roundtrip.py     # Step 1: schema + insert/read validation
```

Override the location with the `CRFA_DB_PATH` environment variable.

## Tests

```bash
pytest                               # from the backend/ directory
```

## Layout

```
crfa/
  config.py         # source URLs, expected row counts, thresholds
  db/               # schema.sql, connection + init helpers
  ingestion/        # scrapers + pipeline (Steps 2-7)
  pricing/          # cash flows, YTM, curves, spreads, explanations (Steps 8-12)
  api/              # FastAPI app (Step 13)
scripts/            # operational CLI scripts
tests/              # pytest suite
```
