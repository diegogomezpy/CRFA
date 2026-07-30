# Cotizador Automatizado de Renta Fija

Internal fixed income RFQ pricing system for CADIEM Casa de Bolsa (Paraguay).

## What it does

The system generates fair value yield estimates for any fixed-income instrument
submitted via RFQ — Paraguayan corporate/bank bonds, treasury bonds, and
Certificates of Deposit (CDAs) — in both PYG and USD denominations. Traders input
instrument details manually and receive a YTM output (EAY and nominal) alongside
relevant spread metrics, risk analytics, and an interactive yield curve, then
apply their own reservation price and bid/ask spread before quoting to clients.

The system does not generate prices, execute trades, or send quotes. It is a
pricing **reference** tool only.

## Phase structure

**Phase 1 (current):** BCP data only. Sovereign zero curve, FX forward curve,
Superintendency NSS corporate curves, and CDA weighted average rates. All data is
monthly.

**Phase 2 (planned):** C-Bonds transaction data and bank CDA quotes as a
real-time override layer. Richness/cheapness monitor.

## Features

**Pricing** (`POST /api/price`)
- Instruments: corporate/bank bonds (rating AAA/AA/A/BBB), treasury bonds
  (priced off the sovereign curve), and CDAs (banco/financiera) — PYG and USD.
- Coupon frequencies: annual, semi-annual, quarterly, monthly, bi-monthly,
  bi-annual. Day counts: Actual/365, Actual/360, 30/360. Next/previous
  business-day adjustment on the Paraguayan holiday calendar.
- YTM in EAY and nominal; clean, dirty, and accrued interest per 100 of face.
- Fair-value mode (no price → curve-implied fair value) and market mode (clean
  price supplied → Z-spread and richness/cheapness).
- Spreads: G-spread, Z-spread, credit spread (bps; N/A where not applicable).
- Risk analytics: Macaulay and modified duration, convexity, DV01 per 100,
  sovereign par-yield curve, cash-flow attribution (DF/PV/weight per flow), and a
  price/yield profile with a duration line.
- Interactive yield curve chart (sovereign + corporate/CDA + par) with the bond
  position marked at its tenor and YTM.
- Bilingual EN/ES explanation text, pricing method, confidence, and the exact
  curves used with as-of dates and BCP source links. Staleness (>45d) and USD
  >3y proxy caveats surfaced automatically.
- Sub-BBB / unrated bonds are rejected as out of scope for Phase 1.

**Curve Explorer** (`GET /api/curves/latest|history|metadata`)
- Latest and historical published snapshots for every curve type, plus an
  ingestion-status / data-freshness summary. JSON for the UI, CSV for export.
- Pin any snapshot as an overlay to compare curves across dates, and export the
  chart itself as a **PNG** (rendered client-side, theme-matched, legend included)
  alongside the raw-data CSV.

**Analytics query engine** (`GET /api/analytics/*`)
- On-demand derived series computed at every snapshot date: level at a tenor,
  slope, curvature, cross-curve spread, and implied forward.
- Percentile bands (p5…p95 + latest "where are we now"), tenor × time heatmap,
  month-over-month change correlation matrix, and two-snapshot curve-diff.
- Named saved queries (persisted in `localStorage`) and CSV export of any series.

**3D surfaces** — yield-surface views (tenor × time) rendered with Plotly.

**Admin / ingestion** (`POST /api/ingest/trigger`, `POST /api/ingest/stream`)
- Unlinked admin panel: ingestion-status table plus full-pipeline and per-source
  manual triggers (idempotent; failed sources isolated).
- Runs stream **live progress** (`/ingest/stream`, NDJSON): a determinate progress
  bar over the pipeline's steps and an auto-scrolling log of the scrapers' own
  output, so a multi-minute scrape is never a blind spinner.
- Sources: `sovereign_pyg_zero`, `fx_forward`, `sovereign_usd_zero`,
  `corporate_pyg`, `corporate_usd`, `cda`, `irm_auction`.

Bilingual EN/ES throughout (react-i18next, English default, selection persisted).

## Quickstart

Prerequisites: Python 3.11+ and Node. See [`backend/README.md`](backend/README.md)
for backend setup (venv, `pip install`, `playwright install chromium`, DB init).

**Backend** — FastAPI on `:8000`:

```bash
cd backend
source .venv/bin/activate
uvicorn crfa.api.app:app --port 8000     # health: GET /api/health
```

**Frontend** — Vite dev server on `:5173`:

```bash
cd frontend
npm install
npm run dev
```

The frontend proxies `/api` to `http://localhost:8000`, so the backend is never
exposed to the network directly (see `frontend/vite.config.ts`). Open
`http://localhost:5173`. Override the dev server's port with the `PORT` env var
(the proxy target `:8000` is fixed in `vite.config.ts`).

## Tech stack

- **Backend:** Python 3.11+, FastAPI + Uvicorn, SQLite. Pricing on NumPy/SciPy
  (`brentq` YTM and Z-spread solvers). Ingestion via Playwright (headless
  Chromium for the Cloudflare-gated BCP pages), pandas, and openpyxl.
- **Frontend:** React 19 + TypeScript + Vite, react-router-dom, react-i18next,
  Recharts (2D curves), Plotly (3D surfaces).

## Repository layout

```
backend/       Python: ingestion, pricing engine, FastAPI API  (backend/README.md)
frontend/      React + TypeScript SPA                           (frontend/README.md)
data-platform/ standalone BCP acquire/clean/serve service       (data-platform/README.md)
architecture/  system overview and tech stack
data/          data sources, ingestion procedures, DB schema
pricing/       pricing engine logic, curves, spread calculations
api/           endpoint specification
ui/            frontend specification
```

`data-platform/` is a **self-contained copy** of the BCP data-acquisition layer
(scrapers + cleaning + storage + a serving API), packaged to be lifted into its own
repository as the seed of a general market-data platform. It serves *observed*
source data only and deliberately does **not** derive curves — the USD-sovereign
CIP derivation and credit spreads stay in CRFA's pricing backend. It is additive:
CRFA still runs its own `backend/crfa/ingestion`, and rewiring CRFA to consume the
platform over HTTP is a planned follow-up.

Root docs:

- [`decisions.md`](decisions.md) — key architectural and product decisions
- [`build_order.md`](build_order.md) — step-by-step implementation guide and status
- [`architecture/overview.md`](architecture/overview.md) — system overview
- [`data/sources.md`](data/sources.md), [`data/ingestion.md`](data/ingestion.md),
  [`data/schema.md`](data/schema.md) — data sources, ingestion, DB schema
- [`pricing/engine.md`](pricing/engine.md), [`pricing/spreads.md`](pricing/spreads.md) — pricing logic
- [`api/endpoints.md`](api/endpoints.md) — endpoint specification
- [`ui/specification.md`](ui/specification.md) — frontend specification
- [`data-platform/README.md`](data-platform/README.md) — the standalone data platform
</content>
</invoke>
