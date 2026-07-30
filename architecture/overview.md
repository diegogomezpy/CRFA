# System Architecture Overview

## Summary

Cotizador Automatizado de Renta Fija (CRFA) is an internal web application that
generates fair-value yield estimates for fixed-income RFQs. It is layered:
**ingestion** (scrapers) → **append-only SQLite curve snapshots** → **pricing
engine** → **FastAPI (`/api`)** → **React/Vite frontend**. A separate offline
**viz** layer generates 3D surface data and standalone HTML exports from the same
database.

## Layers

**Data ingestion** — `backend/crfa/ingestion/`
Per-source scrapers pull curve data from BCP and the Superintendency of
Securities, then write append-only snapshots. The BCP sovereign zero and FX
forward pages sit behind a Cloudflare challenge and expose their data in a hidden
`<table id="datatable">`, so they are driven with headless Chromium via a shared
Playwright session (`bcp_browser.py`). The corporate NSS curves come from an
embedded Oracle Analytics dashboard whose `executeQuery` responses are captured
directly (`corporate.py`); CDA rates are one Cloudflare-gated `Curva_CDA.xlsx`
download carrying the full monthly history (`cda.py`). The USD sovereign curve is
**derived, not scraped** — covered interest parity from the PYG zero and FX
forward curves (`sovereign_usd.py`). IRM/LRM auction results (`irm_auctions.py`) are
reference data rather than a pricing curve, but run as the pipeline's final step.
`pipeline.py` wires the scrapers into one ordered run (USD sovereign must follow its
inputs); it is triggered via `POST /api/ingest/trigger`, the streaming
`POST /api/ingest/stream`, or the `backend/scripts/` CLIs. Runs are idempotent
(`INSERT OR IGNORE`, existing snapshots skipped) and fault-isolated: a failing
source is logged `FAILED`/`VALIDATION_ERROR` in `curve_metadata` and never aborts
the rest or overwrites prior good data. Every scraper takes a `progress` callback,
which is what the streaming endpoint forwards to the admin UI. See
[data/ingestion.md](../data/ingestion.md) and [data/sources.md](../data/sources.md).

**Storage** — `backend/crfa/db/`
A single local SQLite file (`backend/crfa.db`, overridable via `CRFA_DB_PATH`).
`schema.sql` is applied idempotently (`CREATE TABLE IF NOT EXISTS`). Snapshots are
**append-only**, keyed by `as_of_date`; rows are never updated or deleted. All
rates are stored as nominal annual percentage. `curve_metadata` is the ingestion
audit log (one row per run: `as_of_date`, `curve_type`, `status`, `row_count`,
timestamp, notes). See [data/schema.md](../data/schema.md).

**Pricing engine** — `backend/crfa/pricing/`
Pure Python (numpy/scipy). Takes an instrument spec plus the current curve
environment and returns YTM, spreads, risk analytics, and chart data. Everything
works in **effective annual yield (EAY) on an Actual/365 basis**; the day-count
convention drives accrued interest and short first-stub coupon proration only.
Modules: `cashflows` (bullet
bond / CDA flows, backward-generated coupon dates + stub proration),
`daycount`, `calendar` (Paraguay statutory holidays), `discount` (builds the
sovereign / bond / CDA zero curve; converts continuously-compounded corporate NSS
rates to EAY losslessly), `ytm` (Brent root-find), `spreads` (G-spread, credit
spread, Z-spread + richness), `risk` (duration, convexity, DV01, par yields,
price/yield profile, cash-flow attribution), and `explain` (deterministic
bilingual prose — a template engine, not an LLM). See
[pricing/engine.md](../pricing/engine.md) and [pricing/spreads.md](../pricing/spreads.md).

**API** — `backend/crfa/api/`
`create_app()` mounts four routers under `/api`: `ingest`, `pricing`, `curves`,
and `analytics`, plus a `GET /api/health` probe. Every failure returns the
bilingual `{"error_en", "error_es"}` contract: a `PricingError` maps its `code`
to 400 (malformed/invalid input) or 422 (well-formed but unpriceable), Pydantic
validation errors return 400, and any uncaught exception returns a generic 500
with no internals leaked. A per-request SQLite connection is provided by
`get_conn` (`deps.py`) — opened with `check_same_thread=False`, since FastAPI may
run a sync endpoint and its dependency on different anyio threadpool threads within
one request (each request still gets its own connection, closed when it ends).
Most endpoints return a single JSON body; `POST /api/ingest/stream` is the one
streaming route (NDJSON progress events from a worker thread). Served by uvicorn on
`127.0.0.1:8000`. See [api/endpoints.md](../api/endpoints.md).

**Web UI** — `frontend/src/`
React 19 + Vite + react-router. Five routes: pricing (`/`), curve explorer
(`/explorer`), analytics (`/analytics`), 3D surfaces (`/surfaces`), and an
unlinked admin/ingestion panel (`/admin`). Recharts renders the 2D charts;
Plotly renders the 3D surfaces. `react-i18next` provides the EN/ES toggle
(English is the primary catalog; the choice is persisted in localStorage). All
backend calls go through the typed client in `src/api/client.ts`. See
[ui/specification.md](../ui/specification.md).

**Viz (offline)** — `backend/crfa/viz/`
Read-only generators for the 3D "curve over time" surfaces and standalone Plotly
HTML exports (`viz_html/`). These are **not** mounted under `/api`: the
`SurfacesView` fetches static JSON produced by `backend/scripts/gen_surface_json.py`,
and the HTML exports are generated by the `export_*` scripts.

## Module map

```
backend/crfa/
  api/         app, deps, pricing, curves, analytics, ingest   (FastAPI /api)
  db/          database, schema.sql                            (SQLite)
  ingestion/   bcp_browser, sovereign_pyg, fx_forward,         (scrapers +
               sovereign_usd, corporate, corporate_csv, cda,    orchestration)
               irm_auctions, pipeline, common
  pricing/     cashflows, daycount, calendar, discount, ytm,   (pricing engine)
               spreads, risk, explain, errors
  viz/         surface, credit_curves, credit_spreads, plotting (offline exports)
  config.py, data_quality.py
  scripts/     init_db, run_ingestion, ingest_*, export_*, gen_surface_json

frontend/src/
  views/       PricingView, CurveExplorerView, AnalyticsView,
               SurfacesView, AdminView
  components/  InstrumentForm, OutputPanel, CurveChart, PriceYieldChart,
               PercentileBandChart, HeatmapGrid, YieldSurface3D,
               FreshnessIndicator, InfoTip, Header
  utils/       exportChart                                       (SVG → PNG export)
  api/client.ts, i18n.ts, main.tsx, App.tsx
```

A sibling `data-platform/` folder holds a **self-contained copy** of the ingestion
layer (scrapers + storage + its own serving API, package `dataplatform`), packaged
to be lifted into its own repository. It serves observed source data only — no
derived curves — so the CIP derivation and credit spreads stay here in CRFA. It is
additive: CRFA still runs `backend/crfa/ingestion` today. See
[data-platform/README.md](../data-platform/README.md).

## Curve types

| Curve | Table | Coverage | Source |
|---|---|---|---|
| PYG sovereign zero | `sovereign_pyg_zero` | 1–3,650 days (daily) | BCP weekly curve page |
| FX forward PYG/USD | `fx_forward` | 1–1,095 days | BCP daily forward page |
| USD sovereign zero | `sovereign_usd_zero` | ≤3 years, **derived via CIP** | PYG zero + FX forward |
| Corporate NSS (by rating) | `corporate_curves` | 0.5–10 years, PYG & USD | Superintendency (SIV) dashboard |
| CDA deposit rates | `cda_rates` | tenor buckets, PYG & USD | BCP `Curva_CDA.xlsx` |
| IRM/LRM auctions (reference) | `irm_auctions` | per auction | BCP — not a pricing curve; last pipeline step |

Ratings in scope for Phase 1 are `AAA`, `AA`, `A`, `BBB` (sub-BBB/unrated
deferred; the USD corporate `AAA` curve is only intermittently published). Corporate NSS zero rates are
**continuously compounded**; sovereign and CDA rates are treated as effective
annual. **Credit spreads** are derived on read (corporate zero − same-currency
sovereign zero), not stored. Beyond 3 years a USD bond proxies off the USD AA
corporate curve, since CIP coverage ends there.

## Data flow — a pricing request

1. Frontend `POST /api/price` with the instrument spec (type, currency, rating or
   issuer type, dates, coupon, day-count, optional `clean_price`).
2. `pricing.py` validates the request (rating required for bonds, issuer type for
   CDAs, date sanity, in-scope rating).
3. **Cash flows** are generated (`bond_cashflows` / `cda_cashflows`) and accrued
   interest computed at settlement.
4. A **discount curve** is built for the instrument: sovereign (`treasury`),
   sovereign + credit-spread layer (`bond`), or the deposit curve (`cda`).
5. **Price**: fair value is `price_on_curve(...)` when no `clean_price` is given;
   otherwise the supplied clean price feeds the solver (market mode).
6. **YTM** is solved by Brent root-find (EAY), then `spreads` (G / credit / Z +
   richness), `risk` (duration, convexity, DV01, par yields, price/yield profile,
   cash-flow attribution), and a deterministic bilingual `explanation`.
7. The response carries yields, clean/dirty/accrued prices, the three spreads,
   risk metrics, `curves_used` (with as-of dates), the bilingual explanation, and
   `chart_data` / `cashflow_breakdown` / `price_yield_curve` for the UI.

The frontend proxies `/api` to the backend (`vite.config.ts` →
`http://localhost:8000`), so uvicorn is never exposed to the network — only the
Vite dev server binds the LAN interface.

## Tech stack

| Layer | Technology | Rationale |
|---|---|---|
| Data ingestion | Python (Playwright/headless Chromium, pandas, openpyxl) | BCP sources sit behind Cloudflare and render data client-side; a real browser clears the challenge. Data is captured from the DOM, a dashboard query API, or an XLSX download. |
| Database | SQLite | Sufficient for 1–2 concurrent users; low ops overhead. Append-only snapshots. |
| Pricing engine | Python (numpy, scipy) | YTM/Z-spread need numerical root-finding; `scipy.optimize` Brent solver is the natural fit. |
| API | FastAPI | Lightweight, async, auto-generated OpenAPI; typed Pydantic request/response schemas. |
| Frontend | React 19 + Vite + Recharts + Plotly | Recharts for 2D yield curves and analytics; Plotly for 3D surfaces. |
| Language toggle | react-i18next | EN/ES across all UI text, persisted in localStorage. |

## Deployment

Single server or local machine. The Vite dev server proxies `/api` to uvicorn on
`:8000`; the backend stays on localhost. OS-agnostic — no platform-specific
dependencies beyond a headless Chromium for ingestion.

## Concurrency

Designed for 1–2 simultaneous users. SQLite is sufficient at this scale. If usage
grows, migrate to PostgreSQL with minimal schema changes (append-only snapshots
and the metadata audit log port directly). See [decisions.md](../decisions.md).

Even at this scale the app is genuinely concurrent — a single page load fires
several `/api` calls at once, and uvicorn dispatches sync endpoints across an anyio
threadpool. Connections are therefore opened with `check_same_thread=False`: one
connection per request, never shared between concurrent requests, but not
guaranteed to stay on one pool thread. (Without this the app intermittently 500s
with *"SQLite objects created in a thread can only be used in that same thread"* —
invisible under sequential testing, reproducible under a concurrent page load.)

## Extensibility

Phase 1 implements bullet fixed-rate bonds, treasuries, and CDAs. The
cash-flow generator emits principal as its own flow so amortizing schedules can be
layered in without touching coupon/accrual logic; the discount-curve builder
isolates each curve's compounding convention; and ingestion sources are pluggable
steps in the pipeline. New instrument types, curve sources, and pricing tiers can
be added without refactoring existing code.
