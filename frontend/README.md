# CRFA Frontend

Trader-facing web UI for **CRFA** — the internal fixed-income RFQ pricing tool for
CADIEM Casa de Bolsa (Paraguay). See the [project README](../README.md) for the
overall system and its data/pricing methodology.

The app is a single-page React application that talks to the FastAPI backend over
`/api`. In development, Vite proxies `/api` to the backend so the two run as one
origin (no CORS).

## Stack

- **React 19** + **TypeScript** (type-checked via `tsc -b`)
- **Vite 8** — dev server, build, `/api` proxy
- **react-router-dom 7** — client-side routing
- **Recharts** — 2D charts (yield curves, time series, heatmap, cashflows)
- **plotly.js** (`react-plotly.js` + `plotly.js-dist-min`) — interactive 3D yield surfaces
- **react-i18next** / **i18next** — bilingual EN/ES UI
- **oxlint** — linting

## Setup & run

```bash
npm install          # install dependencies
npm run dev          # Vite dev server on http://localhost:5173
npm run build        # tsc -b && vite build  -> dist/
npm run preview      # serve the production build locally
npm run lint         # oxlint
```

The dev server expects the backend running separately at
`http://localhost:8000` (`uvicorn crfa.api.app:app`). See the
[backend](../backend) for how to start it.

### Dev server, proxy, and networking

Configured in [`vite.config.ts`](./vite.config.ts):

- **Port** — defaults to `5173`; honors the `PORT` env var if set.
- **`/api` proxy** — requests to `/api/*` are proxied to
  `http://localhost:8000` with `changeOrigin`. Because the proxy runs
  server-side, FastAPI is never exposed to the network directly.
- **`server.host`** — defaults to `true` (binds all interfaces), so the dev
  server is reachable over the LAN at `http://<this-machine-ip>:5173` — handy
  for a trader on another machine. Set `HOST=127.0.0.1` to keep it
  localhost-only:

  ```bash
  HOST=127.0.0.1 npm run dev
  ```

## App structure

Routing lives in [`src/App.tsx`](./src/App.tsx). The header
([`src/components/Header.tsx`](./src/components/Header.tsx)) holds the nav, the
data-freshness indicator, and the language toggle.

| Route        | View                  | Purpose |
|--------------|-----------------------|---------|
| `/`          | `PricingView`         | RFQ pricing: instrument form → `POST /api/price` → YTM (EAY + nominal), clean/dirty price, accrued interest, g/z/credit spreads, risk metrics (duration, convexity, DV01), curves used, bilingual explanation, cashflow breakdown, and a price/yield curve. |
| `/explorer`  | `CurveExplorerView`   | Overlay and compare curve snapshots (sovereign / corporate / CDA) from `/api/curves/latest` and `/api/curves/history`. Daily sovereign series are thinned for readability. Exports the underlying data as CSV and the chart itself as PNG. |
| `/analytics` | `AnalyticsView`       | On-demand curve query engine grouped into time series (level, slope, curvature, spread, forward), distribution (percentile bands), and visual (heatmap, correlation matrix, curve diff). |
| `/surfaces`  | `SurfacesView`        | Interactive 3D yield surfaces (Plotly): base curves (sovereign PYG, FX forward, USD sovereign) and corporate NSS surfaces (PYG/USD) by rating. |
| `/admin`     | `AdminView`           | Curve metadata table and ingestion triggers, with a live progress bar and log streamed from `/api/ingest/stream`. Intentionally **not** linked from the trader nav. |

### Key components

- `InstrumentForm` / `OutputPanel` — the pricing input form and result panel.
- `CurveChart`, `PriceYieldChart`, `HeatmapGrid`, `PercentileBandChart` —
  Recharts-based visualizations.
- `YieldSurface3D` — Plotly 3D surface used by `SurfacesView`.
- `FreshnessIndicator` — shows how current the ingested curve data is.
- `InfoTip` — inline tooltips explaining metrics and fields.

### Utilities

- [`src/utils/exportChart.ts`](./src/utils/exportChart.ts) — `downloadChartPng()`,
  which rasterizes a rendered Recharts SVG to a PNG download. It inlines computed
  styles onto a clone first (an SVG loaded as an `<img>` gets no external CSS or
  CSS variables), picks the largest SVG in the container (Recharts labels legend
  icons with the same class as the chart), draws onto a canvas at 2× over the
  resolved page background, and re-draws the legend from the series data. No
  extra dependency and no server round-trip.

### API client

[`src/api/client.ts`](./src/api/client.ts) is a small typed wrapper over
`fetch`. All calls target `/api/*` (proxied to FastAPI). Errors are surfaced as
`ApiError` carrying the backend's bilingual `{ error_en, error_es }`, with
`.localized(lang)` picking the right message for the active language.

One call is not request/response: `api.ingestStream(sources?)` is an **async
generator** over `POST /api/ingest/stream`, reading the NDJSON body line by line
and yielding each `IngestEvent` (`start` → `step_start` → `log` → `step_done` →
`done`) as it arrives, so the Admin panel can drive its progress bar while the
scrapers are still running.

## Internationalization

Configured in [`src/i18n.ts`](./src/i18n.ts):

- **English is the primary catalog** (`fallbackLng: "en"`); Spanish
  (`supportedLngs: ["en", "es"]`) falls back to English for any missing key.
- Catalogs live in [`src/locales/en.json`](./src/locales/en.json) and
  [`src/locales/es.json`](./src/locales/es.json).
- Language is auto-detected via `i18next-browser-languagedetector`
  (order: `localStorage` → `navigator`) and **persisted in `localStorage`
  under the key `crfa_lang`**.
- The header language toggle calls `i18n.changeLanguage("en" | "es")`.
