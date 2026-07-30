# UI Specification

## Overview

Single-page React application (Vite + `react-router-dom`) accessible to CADIEM traders via internal server or local machine. Designed for desktop use at 1280px+ viewport; mobile layout is not a priority. API calls are proxied to the FastAPI backend (see `frontend/vite.config.ts`). Client-side routes:

| Route | View |
|---|---|
| `/` | Pricing (default) |
| `/explorer` | Curve Explorer |
| `/analytics` | Analytics |
| `/surfaces` | 3D Surfaces |
| `/admin` | Admin (not in the trader nav; reachable via the header gear) |

## Design Philosophy

Structure and functionality first; a clean, functional interface that traders can use without training. Colors and layout are driven by CSS variables (`--border`, `--text-h`, etc.) with theming applied globally.

## Language Toggle

All UI text is available in English (default) and Spanish via a toggle in the global header. Implemented with `react-i18next` + `i18next-browser-languagedetector`: `en.json` is the primary string file, `es.json` the translation, `fallbackLng` is `en`, and the selected language is persisted in `localStorage` across sessions (detection order `localStorage` → `navigator`). The toggle applies to:
- All labels, buttons, and form fields
- Error messages and validation text (the API returns bilingual `error_en` / `error_es`; the client picks by active language)
- Explanation text in the output panel (the backend returns both `explanation_en` and `explanation_es`)
- Chart axis labels, legends, and tooltips
- Data-freshness indicators and warnings

Numeric values, percentages, and basis points are not translated but their labels are.

---

## Global Header

Persistent across all views (`Header.tsx`). Left to right:
- **Brand:** short mark `CRFA` + full name `Cotizador Automatizado de Renta Fija`
- **Navigation:** Pricing · Curve Explorer · Analytics · 3D Surfaces (React-Router `NavLink`s, active-state styled)
- **Freshness indicator** (`FreshnessIndicator.tsx`): reads `/api/curves/metadata`, shows `Curves as of <latest as-of date>` (the max `as_of_date` over `SUCCESS` rows). If any successful curve is older than **45 days**, a `⚠ Stale (n) ▾` badge appears; clicking it expands a popover listing each stale curve — its `curve_type`, `as_of_date`, age in days, and a source link (`↗`) when available, sorted oldest-first. Falls back to a loading/`unavailable` message if metadata can't be fetched.
- **Admin gear** (`⚙`): discreet `NavLink` to `/admin`, not part of the main nav.
- **Language toggle:** `EN` / `ES` buttons with `aria-pressed`.

---

## Views

### Pricing View (default)

The main trader-facing view (`PricingView.tsx`). Two-panel layout: instrument form on the left, output on the right. The right panel shows an empty-state hint until a quote succeeds, a submitting message while pricing, or an error card on failure.

**Left panel — Instrument input form (`InstrumentForm.tsx`)**

A **Presets** row at the top fills the whole form with a representative configuration (dates set relative to today so they stay valid):
`PYG Corporate` · `PYG Treasury` · `USD Corporate` · `PYG CDA (Bank)`.

Fields:
1. Instrument type (Dropdown: **Corporate Bond** / **Treasury / Government Bond** / **CDA**)
2. Issuer name (Text, optional)
3. Currency (Dropdown: PYG / USD)
4. Credit rating (Dropdown: AAA / AA / A / BBB) — shown **only for `bond`** (hidden for Treasury and CDA). Sub-BBB and unrated instruments are out of scope for Phase 1.
5. Issuer type (Dropdown: Banco / Financiera) — visible **only for CDA**
6. Face value (Numeric)
7. Coupon rate (Numeric, %)
8. Coupon frequency (Dropdown: Annual / Semi-annual / Quarterly / Monthly / Bi-monthly / Bi-annual) — default Quarterly
9. Day count convention (Dropdown: Actual/365 / Actual/360 / 30/360) — default Actual/365
10. Business day convention (Dropdown: Next / Previous) — default Next
11. Issue date (Date)
12. Term (years) (Numeric) — with hint *"Links issue & maturity — set any two, the third auto-fills"*
13. Maturity date (Date)
14. Settlement date (Date) — defaults to today, trader can override
15. Clean price (Numeric, optional) — hint explains that entering a market/quoted price yields the market-implied YTM and Z-spread (rich/cheap vs curve); leaving it blank gives the curve-implied fair value

**Linked issue / term / maturity:** these three fields are interdependent. Editing any two recomputes the third (issue + term → maturity; maturity + term → issue; issue + maturity → term).

Buttons: **Get Quote** (submit; disabled until valid, shows "Pricing…" while in flight) and **Reset**. The form does **not** clear after a successful quote — inputs persist so the trader can tweak and re-quote; Reset restores defaults with settlement date = today. Client-side validation runs on every change (submit disabled until valid).

**Validation rules** (`validate()`):
- Face value must be positive
- Coupon rate between 0% and 50%
- Issue date, settlement date, and maturity date are required
- Maturity date must be after the settlement date
- Clean price, if provided, must be between 1 and 200

The request sent to `POST /api/price` nulls out fields that don't apply: `rating` only for bonds, `issuer_type` only for CDAs, `clean_price` null when blank.

**Right panel — Output area (`OutputPanel.tsx`)**

Appears after a successful quote. Stacked sections:

*1. Yield output panel* (`yield-grid`)

| Field | Notes |
|---|---|
| Fair value YTM (non-CDA) / YTM (CDA) | label toggles on `pricing_method === "CDA"`; with an **EAY / Nominal** toggle (`ytm_eay_pct` vs `ytm_nominal_pct`) |
| Fair value price / Clean price | label depends on `price_is_fair_value`; `clean_price_per_100`, per 100 face |
| Dirty price | `dirty_price_per_100` with inline `(accrued <accrued_interest_per_100>)` |
| G-Spread | non-CDA only; `±XXX bps` or N/A; InfoTip |
| Z-Spread | non-CDA only; `±XXX bps` or N/A (N/A carries a "requires a market price" tooltip); InfoTip |
| Credit Spread | non-CDA only; `XXX bps` or N/A; InfoTip |
| Modified duration | `risk.modified_duration` yrs, with inline `· Macaulay <macaulay_duration>`; InfoTip |
| Convexity | `risk.convexity`; InfoTip |
| DV01 | `risk.dv01_per_100`, per 100 face; InfoTip |
| Pricing method | translated `pricing_method` — `FULL_MODEL` → Full Model, `TREASURY` → Sovereign, `CDA` → CDA Curve |
| Confidence | `HIGH` (green badge) / else red badge |
| Curve as-of date | earliest `as_of_date` across `curves_used`, formatted DD/MM/YYYY |
| Data sources | list of `curves_used` — each name links to its `source_url` (`↗`) when present, with its as-of date |

The G/Z/Credit spread rows are hidden entirely for CDAs.

*2. Explanation* — collapsible (`Hide`/`Show`). Plain-language, bilingual text generated server-side (not an LLM); the panel picks `explanation_es` or `explanation_en` by active language.

*3. Yield curve chart* — `CurveChart` (see Chart Specification). Series come from `chart_data`: sovereign zero, sovereign par, and the corporate (or CDA) curve, plus a `bond_position` marker. When a par series is present, a note explains why the YTM dot sits on the par line rather than the zero line.

*4. Price / Yield sensitivity* — `PriceYieldChart`: the actual convex price curve (`price_yield_curve`) vs the straight modified-duration approximation, with a marker at the current yield/dirty price. The gap between the two lines is convexity.

*5. Cash flow breakdown* — collapsible table (`cashflow_breakdown`): date, years, type (Coupon / Interest / Principal), amount, discount factor, present value, and a weight column rendered as a percentage plus an inline bar.

---

### Curve Explorer View

Standalone view for exploring historical curve evolution without an active RFQ (`CurveExplorerView.tsx`). Controls:
- Currency (PYG / USD)
- Curve type (Sovereign / Corporate / CDA)
- Rating (AAA / AA / A / BBB) — shown only for Corporate
- Institution (Banco / Financiera) — shown only for CDA
- **Pin to chart** — snapshots the currently selected curve as a persistent overlay
- **Download CSV** — links to `/api/curves/history?…&format=csv` for the current selection
- **Download PNG** — exports the chart *as displayed* (all overlays plus the active snapshot) as an image. Rendered entirely client-side (`src/utils/exportChart.ts`), no server round-trip and no extra dependency. Disabled until a snapshot is loaded; the file is named after the active curve label (e.g. `PYG_CDA_banco_@_2026-06-01.png`).

Data is loaded from `/api/curves/history` whenever the selection changes; the most recent snapshot is selected by default. Below the controls:
- **Overlay chips** — each pinned curve shows a colored chip (label = `<currency> <rating/CDA/…> @ <as-of date>`) with a remove `×`; a **Clear all** button drops them. Overlays are cycled through an 8-color palette.
- **Time slider** — a range input across all available snapshots; the current snapshot's `as_of_date`, the full date range, and the snapshot count are shown. Moving the slider re-renders the active curve at that historical date.
- **Chart** — `CurveChart` renders all overlays plus the active snapshot. Sovereign curves (which can carry thousands of daily points) are thinned to ~150 points for a readable line.

Empty/loading/no-data states are handled with cards.

---

### Analytics View

On-demand curve-analytics engine (`AnalyticsView.tsx`) — pick a metric (or a preset), a curve, and tenors, and a chart is generated. Nine metrics grouped in the selector:

- **Time series (over history):** Level (rate at tenor), Slope (long − short), Curvature (butterfly), Spread (curve A − curve B), Implied forward
- **Distribution:** Percentile bands
- **Visual:** Heatmap (tenor × time), Correlation matrix, Curve diff (two dates)

Controls adapt to the metric:
- Curve selector (currency / type / rating / institution), reused for both curves when the metric is **Spread** (a second `vs` curve row appears).
- Tenor inputs vary by metric: single tenor (level); short + long tenor (slope); short + mid + long (curvature); from- + to-tenor (forward).
- **Curve diff** replaces the date-range inputs with a Date A / Date B pair.
- All non-diff metrics accept an optional From / To date range.

**Presets** (one-click): PYG 2s10s slope · 5y PYG sovereign · BBB credit spread (5y) · BBB–AAA (5y) · PYG 1y1y forward · PYG sovereign bands · PYG heatmap · PYG correlations.

**Saved queries** — `★ Save query` prompts for a name and stores the full query in `localStorage` (`crfa_saved_queries`); saved queries appear as chips that re-apply on click and delete via `×`.

Each metric renders its own chart:
- **Time-series metrics** (`/api/analytics/series`) — Recharts line of `value` over `as_of_date`, labeled with the metric unit and point count; a **Download CSV** link mirrors the query.
- **Percentile bands** (`/api/analytics/percentiles`) — `PercentileBandChart`: today's curve against its historical 5–95th / 25–75th percentile envelope and median.
- **Heatmap** (`/api/analytics/heatmap`) — `HeatmapGrid` (sequential): tenors × dates, color = rate.
- **Correlation** (`/api/analytics/correlation`) — `HeatmapGrid` (diverging): tenor × tenor co-movement of month-over-month rate changes.
- **Curve diff** (`/api/analytics/curve-diff`) — `ComposedChart`: both dated curves as lines plus per-tenor change (`delta_bps`) as bars on a right axis; prompts to pick two dates until both are set.

An InfoTip on the metric selector and a per-metric description line explain each choice.

---

### 3D Surfaces View

Interactive yield-surface viewer (`SurfacesView.tsx` + `YieldSurface3D.tsx`, Plotly). Tabs:
- **Base surfaces** (single curve): PYG Sovereign · PYG/USD FX Forward · USD Sovereign (CIP)
- **Corporate NSS surfaces** (require a rating): PYG Corporate · USD Corporate — selecting either reveals a rating dropdown (AAA / AA / A / BBB)

Surfaces are loaded from static JSON produced by the backend (`build_surface()`): `/surface_<key>.json`, or `/surface_corporate_<currency>_<rating>.json` for corporates. Each render draws an interpolated Plotly `surface` (Viridis, contours) plus dark **ribs** — one polyline per actual as-of date — over a tenor × time grid. Drag to rotate, scroll to zoom.

**Flagged-data toggle:** when the payload includes flagged snapshots, a `⚠ Show N flagged snapshot(s)` button appears (tooltip lists each flagged date and reason). Toggling it merges the flagged rows into the surface (re-sorted along the time axis) so their effect is visible.

A missing/failed JSON load shows an inline message pointing at `python scripts/gen_surface_json.py`.

---

## Chart Specification

Shared line chart used by the Pricing and Curve Explorer views (`CurveChart.tsx`).

**Implementation:** Recharts `LineChart`, one `Line` per series, series merged into shared rows keyed by `tenor_years`.

**Series:** each series carries `{ key, name, color, data: ChartPoint[] }`. In the Pricing view these are the sovereign zero curve, the sovereign par curve, and the instrument's corporate or CDA curve (whichever the backend returns as non-empty). In Curve Explorer they are the pinned overlays plus the active snapshot.

**Instrument marker:** a `ReferenceDot` at the instrument's maturity tenor and computed YTM (`chart_data.bond_position`), Pricing view only.

**Interactions:**
- Hover tooltip showing tenor (years) and rate (%)
- Legend per series
- In Curve Explorer, the time slider re-renders the active curve across historical monthly snapshots

**Axes:**
- X: Tenor (years), numeric domain `dataMin`…`dataMax`
- Y: Rate (%), auto-scaled to the visible data

All axis labels, legend, and tooltip text toggle with the language toggle.

**PNG export** (`src/utils/exportChart.ts`, used by the Curve Explorer). An `<svg>`
loaded as an image renders in isolation — external CSS and CSS variables
(`var(--border)`, themed text colors) do **not** apply — so the exporter clones the
live SVG, inlines its on-screen computed styles, then rasterizes onto a canvas at
2× over the resolved page background. Two Recharts details it accounts for: the
chart and every legend icon share the `recharts-surface` class (so it picks the
*largest* SVG, not the first in DOM order), and the legend is sibling HTML rather
than part of the SVG (so it is redrawn onto the canvas from the series data).

---

## Admin Panel

Reachable only via the header gear (`⚙` → `/admin`), not the trader nav (`AdminView.tsx`).

- **Manual triggers:** a **Run full pipeline** button plus a per-source button for each ingestion source (`sovereign_pyg_zero`, `fx_forward`, `sovereign_usd_zero`, `corporate_pyg`, `corporate_usd`, `cda`, `irm_auction`). All call `POST /api/ingest/stream` (with `sources: null` for the full run); buttons disable while a run is in flight.
- **Live progress** — because a real run drives headless Chromium and can take minutes, the panel consumes the NDJSON event stream rather than blocking:
  - A **determinate progress bar**: completed steps plus within-step progress parsed from the scrapers' own `[i/n]` counters, so it keeps moving during a long multi-date scrape. It falls back to an indeterminate sweep in the brief window before the first `start` event arrives, and shows the percentage, current step name, and a `done/total steps` counter.
  - An auto-scrolling **live log** of the scrapers' real output (capped at the last 250 lines), e.g. `corporate: [dashboard] 9s — 2/2 curve(s) captured`.
- **Last-run result:** overall status plus, per source, a status badge (`SUCCESS` / `SKIPPED` / `FAILED`), rows ingested, and an optional `detail` string. The metadata table refreshes when the run finishes.
- **Ingestion status table** from `/api/curves/metadata`: curve type, as-of date, last-ingested timestamp, status badge, a `BCP ↗` source link when a `source_url` is present, and notes.
