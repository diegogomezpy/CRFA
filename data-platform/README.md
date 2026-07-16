# BCP Data Platform

A self-contained service that **acquires, cleans, and serves** the Banco Central del Paraguay (BCP)
and Superintendency fixed-income source data. It is the seed of a standalone data platform — this
whole folder is meant to be **copied into its own repository**.

> **Scope:** the platform serves *observed* source data only. It does **not** derive or impute
> curves. The USD sovereign curve (CIP-derived) and credit-spread curves are the consuming
> application's responsibility — this platform serves the PYG sovereign zero, FX forward, and the
> ingredients those derivations need.

## What it serves

| Curve type | Currencies | Source |
|---|---|---|
| Sovereign zero | PYG | BCP weekly curve page |
| FX forward (PYG/USD) | — | BCP forward curve page |
| Corporate NSS zero | PYG, USD | Superintendency corporate curves |
| CDA deposit rates | PYG, USD | BCP CDA page |
| IRM/LRM auctions (reference) | PYG | BCP auction results |

All snapshots are append-only, keyed by `as_of_date`, stored in a local SQLite file.

## Layout

```
dataplatform/
├── config.py           # source URLs, expected rows, dimension constants
├── errors.py           # DataError (bilingual, self-contained)
├── data_quality.py     # cleaning / plausibility flagging
├── db/                 # SQLite connection, schema, init
├── ingestion/          # per-source scrapers + the pipeline orchestrator
└── api/                # FastAPI serving app (curves + ingest + health)
scripts/run_ingest.py   # CLI to run the pipeline once
```

## Setup

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -e .
playwright install chromium          # scrapers drive headless Chromium (BCP is behind Cloudflare)
```

## Run ingestion

The scrapers drive headless Chromium to clear BCP's Cloudflare challenge and read the rendered pages.

```bash
# Full run, latest published snapshots
python scripts/run_ingest.py

# First-run backfill (full available history where supported)
python scripts/run_ingest.py --full-history

# Only specific sources
python scripts/run_ingest.py cda fx_forward
```

Or over HTTP once the API is running: `POST /api/ingest/trigger` with an optional
`{"sources": [...]}` body (omit to run everything).

## Run the serving API

```bash
uvicorn dataplatform.api.app:app --port 8100
```

Endpoints (all under `/api`):

| Method | Path | Purpose |
|---|---|---|
| GET | `/health` | liveness check |
| GET | `/curves/metadata` | one row per curve: latest as-of, status, source URL |
| GET | `/curves/latest?currency=&type=[&rating=&institution_type=&format=json\|csv]` | newest snapshot |
| GET | `/curves/history?...&from_date=&to_date=` | snapshots over a date range |
| POST | `/ingest/trigger` | run the ingestion pipeline (JSON body `{sources?}`) |

`type` is one of `sovereign` (PYG only), `corporate` (needs `rating`), `cda` (needs
`institution_type`). `format=csv` returns full-resolution CSV; JSON is thinned to ~200 points.

## Configuration

- `DATAPLATFORM_DB_PATH` — override the SQLite location (default: `dataplatform.db` in this folder).

## Copying into a new repo

This folder is dependency-clean (no imports outside `dataplatform` + the pinned third-party
packages). To lift it out: copy the folder, `git init`, `pip install -e .`, `playwright install
chromium`. Rename the `dataplatform` package if you like — it's one directory plus the import prefix.
