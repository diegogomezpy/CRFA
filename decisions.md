# Key Decisions

## Project

**System name:** Cotizador Automatizado de Renta Fija
*Descriptive Spanish name reflecting what the system does — automated fixed income quoting.*

**Documentation format:** Markdown files organized in a `/docs` repo folder.
*Chosen over Word/PDF for version control compatibility and Claude Code readability.*

## Scope

**Output is YTM plus a reference price per 100 of face.**
*Primary output is the YTM; the engine also returns the clean and dirty price per 100 of face (the curve-implied fair value when no market price is given, or the quoted clean price + accrued when one is). Prices are quoted per 100 of face regardless of the input face value. (Revised 2026-07 from the original "YTM only" — traders still apply their own reservation price, but the reference price is shown alongside.)*

**Phase 1 data sources: BCP only.**
*C-Bonds transaction data and bank CDA quotes deferred to Phase 2 to reduce initial complexity.*

**Instruments in scope: corporate bonds, treasury bonds, CDAs in PYG and USD.**
*Floaters, callables, and sub-BBB rated instruments deferred.*

**Callable bonds not in scope.**
*Callable bonds are not prevalent in the Paraguayan fixed income market. OAS calculation deferred indefinitely.*

**No pre-loaded bond universe.**
*Traders input all instrument details manually for each RFQ. The system prices any instrument on the fly.*

**Phase 1 assumes bullet bonds only.**
*Amortizing bonds are not common in Paraguay. The cash flow generator is designed to accommodate amortizing schedules in a future phase without refactoring existing code.*

## Pricing Methodology

**Primary pricing method: Z-spread against the sovereign zero curve plus NSS corporate credit spread layer.**
*G-spread displayed as secondary metric for trader intuition. Z-spread requires a market price input — displayed as N/A when no price is provided.*

**YTM output convention: EAY (Effective Annual Yield) by default, toggleable to nominal.**
*EAY is the theoretically correct output. Nominal rate display added for trader familiarity. All internal calculations use EAY — conversion to nominal applied at display time only.*

**Compounding exponent uses Actual/365 regardless of instrument day count convention.**
*Day count convention affects accrued interest calculation only, not the YTM compounding base.*

**Business day convention: next business day by default, toggleable per instrument.**
*Standard convention in Paraguayan and Latin American fixed income markets. Toggleable to accommodate instruments whose prospectus specifies otherwise.*

**CDA discount curve: CDA rate curve directly, no sovereign base or credit spread layer.**
*CDAs are priced off the deposit rate curve, not the bond curve. Issuer type (Banco vs Financiera) is the relevant stratifier.*

**Sub-BBB and unrated instruments deferred to Phase 2.**
*BB and B curves are not published by the Superintendency due to insufficient liquidity, so there is no curve to price against. Phase 1 prices AAA/AA/A/BBB bonds and CDAs only; sub-BBB/unrated are rejected at input. A Matrix fallback (grid populated from NSS curve values at tenor bucket midpoints, priced at LOW confidence) is the intended Phase 2 approach — the pricing engine's fallback hierarchy is designed to accommodate it without refactoring.*

## Curves

**Sovereign PYG zero curve: consumed directly from BCP, no re-fitting.**
*BCP publishes a complete daily-resolution zero curve out to 10 years. No interpolation or curve fitting needed at the sovereign layer.*

**USD sovereign zero curve: derived via covered interest rate parity from PYG zero curve and PYG/USD FX forward curve.**
*Paraguay uses local USD reference rates, not US Treasuries. CIP derivation is internally consistent with local market conditions. Coverage limited to 3 years by the FX forward curve.*

**Beyond 3 years USD tenor: proxy from USD AA corporate curve.**
*FX forward curve only extends to 3 years. USD AA curve used as sovereign proxy for longer tenors. Flagged explicitly to trader in explanation output.*

**Corporate credit curves: Superintendency NSS curves consumed directly, no re-fitting.**
*Superintendency already publishes monthly NSS curves with hierarchical credit constraints enforced. No need to rebuild the fitting machinery.*

**One curve per rating bucket: AAA, AA, A, BBB.**
*Pragmatic given market data availability. Financials treated within rating buckets for Phase 1 — sector-differentiated curves deferred to when market depth increases.*

**PYG and USD treated as entirely separate curve environments.**
*Instruments are never mixed currency. Two independent curve stacks.*

**CDA curve: volume-weighted average of Bancos and Financieras rates from BCP XLSX archive.**
*More granular than the PROMEDIO PDF (up to 28 tenor buckets vs 3). Linear interpolation between observed tenor buckets for Phase 1. NSS fitting of CDA curve deferred to Phase 2.*

**All rates stored as nominal annual percentage (%) in the database.**
*Equalizes storage units across all sources. Pricing engine always divides by 100 on read. Conversions applied at ingestion time.*

**Compounding conventions (confirmed 2026-07, Step 10): corporate NSS zeros are continuously compounded; sovereign and CDA rates are effective annual.**
*Verified empirically from the corporate source's `Factor de descuento` column — `DF = exp(−z·τ)` matches exactly, so discounting the corporate zeros as annual `(1+z)^−τ` would introduce ~10-15 bps of error (flagged in the NSS methodology paper). The discount curve constructor converts corporate zeros to EAY via `exp(z)−1` (lossless: reproduces the market discount factors exactly). The sovereign/CDA effective-annual reading is inferred from the published sovereign 1y matching the IRM auction effective rate; it is the working assumption and, if BCP confirms otherwise, changes only one conversion in `discount.py`. All curves are carried internally as EAY on Actual/365, consistent with the YTM solver.*

**Historical curve snapshots retained — records never overwritten.**
*Enables the historical curve explorer in the UI. New monthly snapshots always appended.*

## Data

**CDA data source: BCP XLSX archive supersedes PROMEDIO PDF.**
*XLSX provides up to 28 tenor buckets vs 3 coarse buckets in the PDF.*

**Ingestion order is fixed: PYG zero → FX forward → USD zero (derived) → corporate PYG → corporate USD → CDA.**
*USD sovereign curve depends on PYG zero and FX forward being available first.*

**Failed validation retains prior month snapshot as active curve.**
*Do not overwrite good data with bad. Surface the error in the admin panel instead.*

**Corporate NSS curve CSV downloads require a button click on the Superintendency page.**
*Simple requests fetch is insufficient. Use Selenium or Playwright for this scraper. Claude Code to determine the exact mechanism on implementation.*

**Sovereign zero curve, FX forward curve, and CDA download mechanisms to be confirmed during build.**
*Claude Code to inspect the relevant BCP pages and determine whether direct download links or browser automation is required.*

**Paraguayan public holiday calendar to be sourced during build.**
*Claude Code to fetch the official holiday calendar from a reliable source (BCP or government website) for use in the business day adjustment logic. The BCP treasury auction calendar may also be useful for curve publication date awareness.*

**Full historical curve data available on BCP website.**
*Scrapers should pull full history on first run to populate the database for the historical curve explorer.*

## Architecture

**SQLite for Phase 1.**
*Sufficient for 1-2 concurrent users. Migrate to PostgreSQL if usage grows.*

**Explanation text generated by bilingual Python template engine, not an LLM.**
*Output must be deterministic and auditable. Templates parameterized by pricing tier, curve names, as-of dates, and computed spread values.*

**Staleness warning threshold: 45 days.**
*Any curve older than 45 days triggers a warning badge in the UI header.*

## UI

**Desktop only, 1280px+ viewport.**
*Internal trader tool. Mobile layout not a priority.*

**English default, Spanish toggle via react-i18next.**
*Claude Code builds in English by default. Spanish toggle for trader convenience given CADIEM operates in Paraguay.*

**Show only the single most relevant corporate curve in the pricing chart.**
*Showing all rating curves simultaneously adds noise. Sovereign curve always shown as reference.*

**Visual design deferred to development iteration.**
*UI specification defines structure and functionality only. Styling refined during build.*

## Analytics, Risk & Delivery (added 2026-07)

*Decisions recorded after the initial build, as the pricing engine gained a treasury tier, risk analytics, and an on-demand analytics view. Appended in log order — earlier sections above are unchanged.*

**Treasury/government bonds priced off the pure sovereign curve — no credit-spread layer.**
*`instrument_type: "treasury"` builds a `sovereign_discount_curve` with `spread=None` (`backend/crfa/pricing/discount.py`), so no rating or issuer type is required and the credit spread is reported as N/A. G-spread and Z-spread are still computed over the sovereign base. Surfaced as a distinct `TREASURY` pricing tier in the explanation output, separate from the `FULL_MODEL` (corporate) and `CDA` tiers (`backend/crfa/api/pricing.py`).*

**Risk metrics computed and surfaced in both the API and the UI.**
*Each `POST /api/price` response carries Macaulay/modified duration, convexity, and DV01 per 100 of face (`RiskMetrics`), plus a per-cash-flow present-value attribution (`cashflow_breakdown`) and a price/yield profile with the modified-duration tangent so convexity is the visible gap (`price_yield_curve`). All on the same Actual/365 EAY basis as the YTM solver (`backend/crfa/pricing/risk.py`). A sovereign par-yield curve (coupon-bond-equivalent of the zero curve) is plotted as the apples-to-apples reference for the bond's YTM. Rendered in `frontend/src/components/OutputPanel.tsx`.*

**Negative credit spreads reported as a caveat, not re-fitted away.**
*At long tenors the independently-fit BCP sovereign and corporate NSS curves can cross (the sovereign rises steeply while the corporate NSS curve flattens), producing a negative credit spread. Rather than re-fit, clamp, or otherwise reconcile the crossing curves — which are used exactly as published (see "consumed directly, no re-fitting" above) — the engine emits a bilingual `negative_credit_spread` caveat that explains the long-end artifact (`backend/crfa/pricing/explain.py`, appended only for `FULL_MODEL` when `credit_spread_bps < 0`).*

**Analytics view computes derived curve series on demand — nothing precomputed.**
*`GET /api/analytics/*` (`backend/crfa/api/analytics.py`) reads the stored curve snapshots and computes, at query time, per-snapshot interpolated series (level/slope/curvature/spread/forward), historical percentile bands, a tenor×time heatmap, month-over-month change correlations, and two-date curve diffs. Nothing is precomputed or cached — this trades a little query latency for zero derived-data maintenance and full flexibility over the retained history. Explicitly an exploration surface, not a pricing path: cross-curve spreads are taken on published rates where the convention difference largely cancels (corporate NSS continuously compounded vs sovereign/CDA effective annual), and no extrapolation is done beyond each curve's coverage.*

**Dev server bound to all interfaces for LAN access; backend stays localhost-only.**
*`frontend/vite.config.ts` sets `server.host = process.env.HOST || true` so the Vite dev server is reachable at `http://<machine-ip>:5173` for on-desk testing from another machine. FastAPI is never exposed to the network — `/api` is proxied server-side to `localhost:8000`. Set `HOST=127.0.0.1` to revert to localhost-only binding.*

**Ingestion progress is streamed, not polled — and the scrapers' existing `progress` callback is the source.**
*A real run drives headless Chromium for minutes, so `POST /api/ingest/stream` emits NDJSON events (`start`/`step_start`/`log`/`step_done`/`done`) while the pipeline runs in a worker thread, feeding an async generator through a thread-safe queue. Chosen over a job-id + polling endpoint (no job store, no cleanup, no extra round-trips) and over SSE (no reconnect/event-type semantics needed for a single hand-triggered run). Crucially it required **no scraper changes**: every scraper already took a `progress` callback that printed to stdout, including `[i/n]` counters, so the endpoint just redirects those lines. `/ingest/trigger` is kept as the simple blocking form for scripts (`backend/crfa/api/ingest.py`).*

**Never wait for `networkidle` on the corporate DV dashboard.**
*The Oracle Analytics dashboard behind the corporate NSS curves polls continuously, so `page.goto(..., wait_until="networkidle")` can never settle; it silently broke every corporate run for ~2 weeks in July 2026 once BCP made the dashboard heavier, freezing the curves at the May-2026 period while the data path itself stayed perfectly healthy. The scraper now loads with `domcontentloaded` and **polls for the data it actually needs** — the two `executeQuery` chart responses — with an early exit once both currencies are captured (`backend/crfa/ingestion/corporate.py`). A fixed sleep was rejected: the dashboard's render time varies from ~10s to ~40s. General rule for these BCP pages: wait for the payload, not for the network to go quiet.*

**IRM/LRM auctions promoted from manual script to a pipeline step.**
*Reference data (not a pricing curve), so it was originally left out of `run_ingestion` and drifted months behind. Since it depends on nothing, it now runs as the pipeline's final step and stays current with a normal run, at the cost of one extra browser session per run. Reference data going stale is still a data-quality problem even when nothing prices off it.*

**SQLite connections opened with `check_same_thread=False`.**
*FastAPI runs sync endpoints on an anyio threadpool and may execute a request's `get_conn` dependency and its endpoint body on different pool threads, which intermittently 500'd the curve endpoints under a concurrent page load. Each request still gets its own connection, created and closed in `get_conn` and never shared between concurrent requests, so the thread affinity check protects nothing here. Failure mode worth remembering: invisible to sequential testing, reproducible only when several `/api` calls overlap.*

**Data acquisition packaged as a standalone platform, but derivations stay in CRFA.**
*`data-platform/` is a self-contained copy of the scrapers + storage + a serving API (package `dataplatform`), meant to be lifted into its own repo as the seed of a broader market-data platform. The boundary is deliberate: the platform does **get → clean → serve** of *observed* source data only, so the USD-sovereign CIP derivation and credit spreads — which are pricing opinions, not observations — remain in CRFA's backend. Kept additive rather than a cutover: `backend/crfa/` is untouched and CRFA still runs its own ingestion, so the copy carries a duplication cost until CRFA is rewired to consume the platform over HTTP (planned follow-up).*
