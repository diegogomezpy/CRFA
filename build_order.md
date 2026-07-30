# Build Order

## Philosophy

Build and fully test each layer before moving to the next. Do not proceed to the next step until the current step is working correctly and validated. Each step has explicit completion criteria — these must be met before moving on.

Read all files in `/docs` before writing any code. Use `decisions.md` as the authoritative reference for all architectural choices. Use the relevant spec file for each layer as the detailed implementation reference.

## Step 1 — Database Setup

Set up the SQLite database with the full schema from `data/schema.md`.

**Tasks:**
- Create the database file
- Create all tables with correct column types and primary keys
- Write a simple script that inserts a row into each table and reads it back

**Completion criteria:**
- All tables created without errors
- Insert and read test passes for every table
- Schema matches `data/schema.md` exactly

---

## Step 2 — Data Ingestion: PYG Sovereign Zero Curve

Build and test the PYG sovereign zero curve scraper.

**Tasks:**
- Inspect the BCP page at `https://www.bcp.gov.py/webapps/web/cupon/curva/semanal` and determine the exact download mechanism
- Render the page with Playwright (headless Chromium clears the Cloudflare challenge) and extract the hidden `<table id="datatable">` via the DOM — `pd.read_html()` cannot parse this table
- Store yields as-is — the source values are **already nominal annual %** (not basis points, despite earlier docs); no conversion
- Write to `sovereign_pyg_zero` table
- Log to `curve_metadata`
- Run validation checks from `data/ingestion.md`
- Pull full historical history (via the `availableDates` array + `#form-fecha` POST) on first run

**Completion criteria:**
- Exactly 3,650 rows written for the current monthly snapshot (historical snapshots are legitimately shorter — see `data/ingestion.md` relaxed checks)
- All yields positive and below 30%
- Current monthly curve broadly upward sloping
- Metadata row written with status SUCCESS
- Re-running the scraper for the same month does not create duplicate rows

**Status: DONE** — implemented in `backend/crfa/ingestion/sovereign_pyg.py` + `bcp_browser.py`; 110 snapshots (2017–2026) ingested.

---

## Step 3 — Data Ingestion: FX Forward Curve

Build and test the FX forward curve scraper.

**Tasks:**
- Inspect `https://www.bcp.gov.py/webapps/web/forward/curva/diaria` — same structure as the sovereign page; reuse `BcpDatatableSession` and extract the hidden `#datatable` via the DOM (`pd.read_html` doesn't work)
- Write to `fx_forward` table (values stored as-is; no conversion)
- Log to `curve_metadata`
- Run validation checks (strict for latest, relaxed for historical)
- FX forward is **daily**; ingest the **sovereign-aligned** subset for CIP (`--full`), or `--all-daily` for the full daily series

**Completion criteria:**
- Exactly 1,095 rows written for the current snapshot (early-2017 snapshots use a sparser grid)
- All Cotización values positive
- Forward prices broadly increasing across tenors (current snapshot)
- Spot rate within a plausible PYG/USD range
- Metadata row written with status SUCCESS
- No duplicate rows on re-run

**Status: DONE** — `backend/crfa/ingestion/fx_forward.py`; 108 sovereign-aligned snapshots ingested (3 early-2017 edge cases skipped).

---

## Step 4 — Data Ingestion: USD Sovereign Zero Curve (Derived)

Derive and store the USD sovereign zero curve from Steps 2 and 3.

**Tasks:**
- Read latest `sovereign_pyg_zero` and `fx_forward` snapshots
- Apply CIP formula from `data/sources.md`
- Write to `sovereign_usd_zero` table
- Log to `curve_metadata`
- Run validation checks

**Completion criteria:**
- Exactly 1,095 rows written for the latest snapshot
- All yields positive and below 20%
- Yields broadly increasing across tenors
- Derived USD yields materially lower than PYG yields at equivalent tenors
- Metadata row written with status SUCCESS

**Status: DONE** — `backend/crfa/ingestion/sovereign_usd.py`. Latest curve derived (3.19–5.59%, materially below PYG), strict-validated. **Historical backfill now done** (`derive_curve_smoothed`): all 110 sovereign snapshots re-derived, 105 stored (2017-05→2026-06), 5 peak-FX-stress months (2020-02/10, 2021-06/08/09) flagged VALIDATION_ERROR where CIP still blows past the −8% floor. The short end is bootstrapped flat from the first reliable tenor (60d) and the basis is Savitzky–Golay smoothed, killing the point-wise sawtooth while preserving genuine negative local-USD rates in 47 low-rate-era months (2017–2022). Latest snapshot keeps strict positive/increasing checks; historical uses a relaxed band (−8%..20%, no monotonicity).

---

## Step 5 — Data Ingestion: Corporate NSS Curves

Build and test the corporate curve scrapers for both PYG and USD.

**Tasks:**
- Inspect the Superintendency page — it is NOT a CSV button; the curves are an embedded Oracle Analytics (DV) dashboard. Consume its `executeQuery` data API (capture + parse the JSON) via Playwright
- Parse the PYG and USD "Cupón Cero" chart responses; classify currency by rate level
- Convert rates from decimal to percentage; read the as-of period from the "Periodo" filter
- Write to `corporate_curves` table; log to `curve_metadata`
- Run validation checks including credit hierarchy
- Ingest the latest published period (historical deferred — see below)

**Completion criteria:**
- Exactly 39 rows per rating per currency for the latest snapshot
- Credit hierarchy maintained at every tenor for both currencies
- All rates positive and below 30%
- USD AAA missing data handled gracefully — note logged, pipeline continues
- Metadata rows written with status SUCCESS for both currencies
- No duplicate rows on re-run

**Status: DONE** — `backend/crfa/ingestion/corporate.py`. Latest period (2026-05) ingested: PYG + USD × AAA/AA/A/BBB × 39 tenors, hierarchy valid. Historical corporate curves deferred (Oracle DV Periodo control / paginated table pivot). Par yields + NSS params are also published and could be added later.

---

## Step 6 — Data Ingestion: CDA Rates

Build and test the CDA rate scraper and parser.

**Tasks:**
- Download the single `Curva_CDA.xlsx` document (behind Cloudflare → headless-Chromium download); it holds the full monthly history
- Parse with `openpyxl`; iterate `CDA_ML_*` (PYG) / `CDA_ME_*` (USD) sheets (as_of + currency from the sheet name)
- Detect 'DÍAS' in **column index 5** (not 2); Bancos rate col 7, Financieras rate col 8
- Convert tenor labels to days; skip buckets where both rates are empty
- Write to `cda_rates` table; log to `curve_metadata`; run validation checks

**Completion criteria:**
- At least 10 tenor buckets written per currency per monthly snapshot
- Both PYG and USD ingested
- Both Bancos and Financieras rows written where available
- NULL handled correctly for missing institution rates
- All rates positive
- Metadata rows written with status SUCCESS
- No duplicate rows on re-run

**Status: DONE** — `backend/crfa/ingestion/cda.py`. One download = full history: PYG + USD, banco + financiera, 99 months each (2018-01→2026-05), tenors 30–3240d, NULLs handled, idempotent.

---

## Step 7 — Full Ingestion Pipeline

Wire Steps 2-6 into a single pipeline triggerable via the API.

**Tasks:**
- Create a single `run_ingestion(sources=None)` function that runs all scrapers in the correct order
- Implement the `/api/ingest/trigger` endpoint from `api/endpoints.md`
- Test full pipeline run end to end

**Completion criteria:**
- Full pipeline runs to completion without errors on a clean database
- Full pipeline runs without errors on a database that already has data — no duplicates created
- Individual sources can be re-run selectively via the `sources` parameter
- Any failed step logs to `curve_metadata` with status FAILED and does not overwrite prior good data
- `/api/ingest/trigger` endpoint triggers the pipeline and returns correct response schema

**Status: DONE** — `backend/crfa/ingestion/pipeline.py` (`run_ingestion`) + `backend/crfa/api/{app,ingest}.py` (`POST /api/ingest/trigger`). Runs Steps 2-6 in dependency order (PYG→FX→USD derivation→corporate→CDA→IRM auctions); one `corporate` step serves both currencies. *(Updated 2026-07-24: the IRM/LRM auction scraper — previously manual-only reference data — was wired in as the final step, and `POST /api/ingest/stream` was added to stream NDJSON progress events for the admin progress bar; `plan_steps()` exposes the step plan up front.)* `rows_ingested` is the measured DB row delta, so idempotent re-runs honestly report SKIPPED/0. Failure isolation: a scraper that fails/raises is logged FAILED to `curve_metadata`, reported FAILED, and never aborts later steps or overwrites good data (overall status SUCCESS/PARTIAL/FAILED). Verified live against the populated DB: everything already present SKIPPED, one new FX snapshot (2026-07-02, 1095 rows) written, zero duplicates. 16 orchestration/endpoint tests (73 total).

---

## Step 8 — Pricing Engine: Cash Flow Generator

Build and test the cash flow generator for bonds and CDAs.

**Tasks:**
- Source the official Paraguayan public holiday calendar from a reliable source (BCP or government website)
- Implement coupon date generation stepping backward from maturity at specified frequency
- Implement next/previous business day adjustment using the holiday calendar
- Implement all three day count conventions for accrued interest (Actual/365, Actual/360, 30/360)
- Implement dirty price conversion from clean price
- Implement CDA cash flow generation with periodic interest payments and bullet principal at maturity
- Design the cash flow generator to be extensible for amortizing bonds and other structures in future phases

**Completion criteria:**
- Given a known bond with a known coupon schedule, generated dates match exactly
- Accrued interest computed correctly under all three day count conventions
- Business day adjustment handles weekends and Paraguayan holidays correctly
- Dirty price = clean price + accrued interest within floating point tolerance
- CDA cash flows include periodic interest payments and bullet principal at maturity
- Unit tests pass for at least 3 bond examples and 2 CDA examples covering different frequencies and conventions

**Status: DONE** — `backend/crfa/pricing/{calendar,daycount,cashflows}.py`. Calendar: Paraguay statutory feriados + Easter-derived Semana Santa (Ley 5723/2016), next/previous business-day adjustment (year-specific traslados/decrees noted as out of scope). Day counts: Actual/365, Actual/360, 30/360 (US). Cash flows: backward coupon schedule anchored to maturity's day-of-month with month-end clamping + day-count-prorated stub first period; fixed periodic coupons; accrued interest per convention; clean→dirty; bullet bond + CDA (periodic interest + bullet principal, short CDA collapses to one payment). Bullet only, structured for amortizing extension (per-period notional, principal as its own CashFlow). 25 tests (111 total). `bi_monthly`=every 2 months, `bi_annual`=biennial.

---

## Step 9 — Pricing Engine: YTM Solver

Build and test the YTM solver.

**Tasks:**
- Implement `scipy.optimize.brentq` solver against cash flow schedule from Step 8
- Implement EAY output
- Implement nominal rate conversion at display time
- Implement convergence failure error handling in both languages

**Completion criteria:**
- Given a known bond price and cash flows, solver returns correct YTM within 0.01bps tolerance
- EAY and nominal rate conversion consistent with each other
- Solver handles edge cases: very short maturity, very long maturity, high yield, near-zero yield
- Convergence failure returns correct error message in both English and Spanish
- Unit tests pass for at least 5 bond examples with known YTMs

**Status: DONE** — `backend/crfa/pricing/ytm.py`. `solve_ytm` prices future cash flows on an **Actual/365** discount base (per decisions.md, independent of the accrual day-count) and Brent-solves the unique EAY (PV strictly decreasing → sign-bracketed, xtol 1e-12 ≪ 0.01 bps). `eay_to_nominal`/`nominal_to_eay` convert at the coupon frequency (round-trip exact). `bond_ytm`/`cda_ytm` wrap clean→accrued→dirty→solve. `YtmError` carries `error_en`/`error_es` (codes: invalid_price, no_cashflows, no_convergence) for the API contract. 16 tests (127 total): 9 known-yield bonds incl. short/long/high(50%)/near-zero/negative, accrued round-trip, EAY↔nominal, all three error paths.

---

## Step 10 — Pricing Engine: Discount Curve Constructor

Build and test the discount curve constructor.

**Tasks:**
- Implement PYG bond discount curve (sovereign + corporate spread blending)
- Implement USD bond discount curve with 3yr proxy fallback and flag generation
- Implement CDA discount curve
- Implement linear interpolation between tenor points
- Implement flat extrapolation beyond maximum tenor
- Reject sub-BBB (BB/B) and unrated instruments as out of scope for Phase 1 — return the insufficient-data error. (Matrix fallback for these is deferred to Phase 2; keep the discount curve constructor extensible so it can be added without refactoring.)

**Completion criteria:**
- Blended curve values match manual calculations at spot-checked tenors
- Linear interpolation correct between observed points
- Flat extrapolation applied correctly beyond 10 years
- USD proxy fallback triggered correctly for tenors beyond 3 years and flag generated
- Sub-BBB (BB/B) and unrated instruments rejected with the insufficient-data error
- Unit tests pass for PYG bond, USD bond, and CDA curve construction

**Status: DONE** — `backend/crfa/pricing/discount.py`. Curves in EAY on Actual/365 (`DF=(1+z)^-t`), consistent with the YTM solver. **Compounding reconciled:** corporate NSS zeros are continuously compounded (verified from the source `Factor de descuento`: `DF=exp(-z·t)`), converted to EAY via `exp(z)-1` (lossless — reproduces market DFs exactly, avoids the ~10-15bps annual-discounting error); sovereign/CDA treated as effective annual (documented assumption). Bond curve = sovereign base + credit-spread layer (blending gives a proper sub-0.5y short end the corporate NSS grid lacks); USD base = USD sovereign ≤3y then USD **AA** corporate proxy beyond, with a per-tenor bilingual flag. CDA curve = deposit-rate curve directly, by institution type. Linear interp + flat extrapolation both ends. Sub-BBB/unrated → `CurveError(unsupported_rating)`. Shared `PricingError` base (`errors.py`), `YtmError` now subclasses it. 12 tests (139 total); real-DB spot-check economically sound (PYG BBB 12.6→15.2% EAY, USD A proxy>3y, CDA banco 6.5→9.8%).

---

## Step 11 — Pricing Engine: Spread Calculations

Build and test all spread calculations.

**Tasks:**
- Implement G-spread
- Implement Z-spread solver
- Implement credit spread
- Implement N/A handling for each metric

**Completion criteria:**
- G-spread matches manual calculation at spot-checked maturities
- Z-spread solver converges correctly when market price is provided
- Z-spread returns N/A correctly when no market price provided
- Credit spread equals corporate curve minus sovereign curve at maturity tenor
- Z-spread minus credit spread gives correct richness/cheapness indication
- Unit tests pass for all three metrics with and without market price input

**Status: DONE** — `backend/crfa/pricing/spreads.py`. **G-spread** = YTM − sovereign zero at remaining maturity. **Credit spread** = the discount curve's spread layer at maturity (corporate − sovereign). **Z-spread** = constant spread over the sovereign base (the curve's `base`, AA-proxied for USD >3y) Brent-solved to reprice to the market dirty price; N/A without a market price. **Richness/cheapness** = Z − credit (+ cheap, − rich, ~0 fair). CDAs → all spreads N/A (YTM only). `fair_ytm`/`price_on_curve` price off the curve for fair-value mode. 10 tests (149 total); real-DB end-to-end sane (PYG BBB fair 13.10% EAY with G≈credit≈670bps; clean 96 → 16.06%, Z 967 − credit 671 = +296bps → cheap).

---

## Step 12 — Pricing Engine: Explanation Text Generator

Build and test the bilingual explanation text template engine.

**Tasks:**
- Implement English and Spanish templates for each Phase 1 pricing tier (Full Model, CDA)
- Parameterize templates with curve names, as-of dates, spread values, and caveats
- Implement staleness caveat when curves are older than 45 days
- Implement USD proxy caveat when bond maturity exceeds 3 years

**Completion criteria:**
- Both Phase 1 pricing tiers (Full Model, CDA) generate correct explanation text in both languages
- Curve names and as-of dates correctly interpolated into templates
- Staleness caveat appears when as-of date is more than 45 days ago
- USD proxy caveat appears for bonds with maturity beyond 3 years
- No untranslated strings in either language output

**Status: DONE** — `backend/crfa/pricing/explain.py`. Deterministic EN/ES template engine (no LLM). Two tiers: `FULL_MODEL` (bond: names the sovereign + corporate curves with as-of dates, states fair-value or market-price YTM in EAY+nominal, credit/G-spread, and — with a price — the Z-spread and translated cheap/rich/fair assessment) and `CDA` (deposit-rate curve, spreads N/A). Caveats: staleness (any curve >45d old, with age + date) and USD proxy (>3y). Returns `explanation_en/es`, `curves_used`, `caveats`, `pricing_method`, `confidence`. Bilingual curve names, `EAY↔TEA`, `bps↔pb`, `DD/MM/YYYY`; a cross-language leak guard test confirms no untranslated fragments. 7 tests (156 total); real-DB prose reads cleanly in both languages.

---

## Step 13 — API

Build and test all API endpoints.

**Tasks:**
- Set up FastAPI project
- Implement all endpoints from `api/endpoints.md`
- Wire endpoints to pricing engine and database
- Implement error handling and HTTP status codes in both languages

**Completion criteria:**
- `/api/price` returns correct response schema for bond and CDA inputs
- `/api/price` returns correct error responses for invalid inputs
- `/api/curves/latest` returns correct curve data for all curve types
- `/api/curves/history` returns correct historical snapshots within date range
- `/api/curves/metadata` returns correct ingestion status for all curve types
- `/api/ingest/trigger` triggers pipeline and returns correct results
- All endpoints tested with valid and invalid inputs
- Response schemas match `api/endpoints.md` exactly

**Status: DONE** — `backend/crfa/api/{app,pricing,curves,deps}.py`. `POST /api/price` assembles the whole engine (cash flows → discount curve → YTM → spreads → bilingual explanation → chart_data) for bonds and CDAs, fair-value and market modes. `GET /api/curves/{latest,history,metadata}` serve the published snapshots + ingestion status; `/api/ingest/trigger` from Step 7. Bilingual error handlers map `PricingError`→status-by-code (400 malformed/invalid input incl. sub-BBB, 422 unpriceable/semantic), Pydantic→400, uncaught→500, all as `{error_en,error_es}`. Run with `uvicorn crfa.api.app:app`. 15 endpoint tests (171 total); real-DB smoke matches the manual pricing (PYG BBB @96 → 16.06% EAY, Z 967/credit 671).

---

## Step 14 — Frontend: Project Setup and Language Toggle

Set up the React project and implement the language toggle before building any screens.

**Tasks:**
- Initialize React project
- Install and configure react-i18next
- Create `en.json` and `es.json` string files with all UI strings
- Implement language toggle in header
- Verify toggle switches all strings correctly

**Completion criteria:**
- All UI strings defined in both `en.json` and `es.json`
- Toggle switches language for all strings simultaneously
- English is the default language
- Language selection persists in localStorage across sessions
- No hardcoded strings anywhere in the component tree

**Status: DONE** — react-i18next + i18next-browser-languagedetector on the existing Vite/React 19 scaffold. `src/locales/{en,es}.json` hold every UI string (incl. the 3D surfaces view); EN default, ES falls back to EN; selection persisted as `crfa_lang` in localStorage. Verified live: toggle switches nav/form/output/explanation/chart legend/freshness simultaneously.

---

## Step 15 — Frontend: Global Header and Navigation

**Tasks:**
- Implement global header with system name, language toggle, and data freshness indicator
- Implement navigation between Pricing and Curve Explorer views
- Wire data freshness indicator to `/api/curves/metadata`
- Implement 45-day staleness warning badge

**Completion criteria:**
- Header renders correctly at 1280px+ viewport
- Data freshness indicator shows correct as-of dates from API
- Staleness warning badge appears when any curve is older than 45 days
- Navigation switches between views without page reload

**Status: DONE** — `src/components/{Header,FreshnessIndicator}.tsx` + react-router (Pricing | Curve Explorer | 3D Surfaces; /admin unlinked). Freshness wired to `/api/curves/metadata`; staleness badge live (currently 3 curves >45d: corporate ×2 + CDA). Fixed a real backend bug this exposed: the metadata endpoint matched dozens of same-second backfill rows and picked "latest write" over "latest data" — now one row per curve type, freshest SUCCESS snapshot (ROW_NUMBER window).

---

## Step 16 — Frontend: Instrument Input Form

**Tasks:**
- Implement full instrument input form with all fields from `ui/specification.md`
- Implement conditional field visibility (rating hidden for CDAs, issuer type visible for CDAs only)
- Implement all client-side validation rules
- Implement form reset on new submission

**Completion criteria:**
- All fields render correctly with correct input types and defaults
- Conditional fields show and hide correctly based on instrument type
- All validation rules enforced client-side
- Submit button disabled until form is valid
- Form resets correctly after submission
- All field labels and error messages available in both languages

**Status: DONE** — `src/components/InstrumentForm.tsx`. All 14 spec fields with defaults (Quarterly, Actual/365, Next, settlement=today); rating hidden for CDAs, issuer type CDA-only; client-side rules (maturity>settlement, coupon 0–50%, face>0, clean price 1–200) with bilingual messages; submit disabled until valid; resets after submission. Verified live in the preview.

---

## Step 17 — Frontend: Output Panel

**Tasks:**
- Implement yield output panel with all fields from `ui/specification.md`
- Implement EAY/nominal toggle
- Implement confidence color coding (green for HIGH, red for ERROR)
- Implement collapsible explanation text
- Wire to `/api/price` endpoint

**Completion criteria:**
- All output fields render correctly
- EAY/nominal toggle switches correctly and consistently
- Confidence badge displays correct color for each tier
- Explanation text renders in the active language
- Data sources and as-of dates displayed correctly
- Panel appears only after successful submission
- Error states render correctly for all error types

**Status: DONE** — `src/components/OutputPanel.tsx` wired to `POST /api/price`. YTM with EAY/Nominal toggle, G/Z/credit spreads (Z shows N/A + tooltip without a market price), method + color-coded confidence badge, curve as-of date, data-sources list, collapsible explanation in the active language; bilingual API errors render in an alert card. Verified live (PYG BBB @96 → 16.26% EAY quarterly, Z 987/credit 671).

---

## Step 18 — Frontend: Yield Curve Chart

**Tasks:**
- Implement Recharts LineChart with sovereign and corporate/CDA series
- Implement ReferenceDot for bond position marker
- Implement hover tooltip
- Implement historical time slider wired to `/api/curves/history`
- Implement Curve Explorer standalone view

**Completion criteria:**
- Chart renders sovereign and relevant corporate/CDA curve correctly
- Bond position marker appears at correct tenor and YTM
- Hover tooltip shows correct tenor and rate values
- Time slider updates both curve series simultaneously
- Historical snapshots load correctly from API
- Chart axis labels toggle correctly with language toggle
- Curve Explorer view works independently of the pricing form

**Status: DONE** — `src/components/CurveChart.tsx` (Recharts LineChart: sovereign + corporate/CDA series, ReferenceDot at maturity×YTM, hover tooltip, i18n axis labels/legend) + `src/views/CurveExplorerView.tsx` (currency/type/rating/institution + date range → `/api/curves/history`, month dropdown as the snapshot selector, daily sovereign curves thinned for rendering). Verified live: PYG corporate A 2024→2026 loads 29 snapshots. The 3D surfaces view from the earlier sidetrack is preserved at /surfaces (payloads regenerated post-USD-smoothing).

---

## Step 19 — Frontend: Admin Panel

**Tasks:**
- Implement admin panel at separate route not accessible from main trader navigation
- Display ingestion status table from `/api/curves/metadata`
- Implement manual ingestion trigger buttons per source
- Display validation errors from most recent ingestion run

**Completion criteria:**
- Admin panel not accessible from main trader navigation
- Ingestion status displays correctly for all curve types
- Manual trigger buttons call `/api/ingest/trigger` with correct source parameter
- Validation errors displayed clearly when present

**Status: DONE** — `src/views/AdminView.tsx` at /admin (unlinked from trader nav). Metadata table for all 7 curve types, full-pipeline + per-source trigger buttons, last-run results (status + rows per source) refreshing the table. Verified live: sovereign_usd_zero trigger ran the real pipeline and reported SKIPPED · 0 rows (idempotent). *(Updated 2026-07-24: triggers now call the streaming `POST /api/ingest/stream` and render a determinate progress bar — completed steps plus within-step `[i/n]` parsing — with an auto-scrolling live log of the scrapers' output, so a minutes-long scrape is no longer a blind spinner. An `irm_auction` source button was added.)*

---

## Step 20 — End to End Testing

Full system test before handoff.

**Tasks:**
- Run full ingestion pipeline on a clean database
- Submit RFQ for a PYG corporate bond with known characteristics
- Submit RFQ for a USD corporate bond
- Submit RFQ for a PYG CDA
- Submit RFQ for a USD CDA
- Submit RFQ for a sub-BBB or unrated bond and verify it is rejected with the insufficient-data error (out of scope for Phase 1)
- Submit RFQ with a market price and verify Z-spread computes correctly
- Submit RFQ without a market price and verify Z-spread is N/A
- Toggle language and verify all strings switch correctly
- View historical curves in Curve Explorer
- Trigger ingestion from admin panel and verify results

**Completion criteria:**
- All RFQ types return correct yield output
- All spread metrics compute correctly
- Language toggle works across all views
- Historical curve explorer loads and displays correctly
- Admin panel triggers ingestion successfully
- No unhandled errors in any flow

---

## Post-plan additions

Features built after the original 20-step plan was completed. All are live at HEAD; the 20 steps above remain as the historical record and are unchanged.

### Rate-risk analytics (`backend/crfa/pricing/risk.py`)
On the same Actual/365 EAY basis as the YTM solver, every `POST /api/price` bond/treasury response now also carries:
- **Duration/convexity/DV01** — Macaulay + modified duration (years), convexity, and DV01 per 100 of face (`risk_metrics` → `risk`).
- **Cash-flow PV attribution** — per-flow amount, discount factor, present value, and weight-in-price (`cashflow_attribution` → `cashflow_breakdown`).
- **Price/yield profile** — dirty price per 100 across ±300bps parallel yield shifts at 25bps steps, with the modified-duration tangent alongside so convexity is the visible gap (`price_yield_profile` → `price_yield_curve`).
- **Par yields** — the coupon-bond-equivalent of the zero curve, plotted as the EAY reference against a bond's YTM (`par_yield_eay` → `chart_data.par`).

Rendered in `src/components/OutputPanel.tsx` + `src/components/PriceYieldChart.tsx`.

### On-demand Analytics query engine (`backend/crfa/api/analytics.py`)
A derived-series query layer over the published curve history, mounted under `/api`, wired in `src/views/AnalyticsView.tsx` (nav route `/analytics`):
- `GET /api/analytics/series` — a scalar computed at every snapshot date as a time series. Metrics: `level`, `slope`, `curvature`, `spread` (cross-curve, nearest-date matched within a 45-day window), and `forward` (native-basis: continuous for corporate NSS, effective-annual otherwise). Supports `format=csv`.
- `GET /api/analytics/percentiles` — per-tenor historical distribution (p5/p25/p50/p75/p95, min/max) plus the latest value, for "where are we now" band charts (`src/components/PercentileBandChart.tsx`).
- `GET /api/analytics/heatmap` — tenor × time grid of rates (`src/components/HeatmapGrid.tsx`).
- `GET /api/analytics/correlation` — correlation of month-over-month rate *changes* across tenors, NaN-tolerant for coverage holes.
- `GET /api/analytics/curve-diff` — two snapshots (nearest to requested dates) and their per-tenor delta in bps.

The view ships one-click **presets** (2s10s slope, 5y level, credit spread, rating spread, forward, bands, heatmap, correlation) and **saved queries** persisted to `localStorage` (`crfa_saved_queries`).

### Treasury pricing tier
`instrument_type: "treasury"` in `POST /api/price` prices a government bond directly off the sovereign discount curve (`sovereign_discount_curve`), with its own bilingual `TREASURY` explanation tier in `backend/crfa/pricing/explain.py` and a form preset. No rating or issuer type required.

### CSV export
`format=csv` on `/api/curves/latest`, `/api/curves/history` (full resolution — JSON payloads are thinned to 200 points, CSV is not), and `/api/analytics/series`, via a shared `_csv_response` helper. Download links surfaced in the Curve Explorer and Analytics views.

### Presets (pricing form)
`src/components/InstrumentForm.tsx` ships instrument presets (PYG corporate, PYG treasury, USD corporate, PYG CDA) that populate the whole form in one click.

### 3D corporate surfaces
`backend/crfa/viz/surface.py` + `src/views/SurfacesView.tsx` (nav route `/surfaces`) render tenor × as-of-date × value surfaces. Beyond the three base surfaces (PYG sovereign, FX forward, CIP-derived USD sovereign), corporate NSS surfaces are now available per currency and rating (`corporate_pyg` / `corporate_usd` × AAA/AA/A/BBB), rendered via `src/components/YieldSurface3D.tsx` from pre-generated static JSON payloads.

### Source links
`GET /api/curves/metadata` and each `PriceResponse.curves_used` entry now carry a `source_url` (BCP/Superintendency source page per curve type, from `config.SOURCE_URLS`) so users can verify data at the source. Metadata maps each curve type through `_SOURCE_BY_CURVE` in `api/curves.py`; `curves_used` entries carry the URL from `explain.py` (its `_SOURCE_SOVEREIGN`/`_SOURCE_CORPORATE`/`_SOURCE_CDA` constants).

### Per-100 pricing
`POST /api/price` quotes clean/dirty/accrued **per 100 of face** (`clean_price_per_100`, `dirty_price_per_100`, `accrued_interest_per_100`), normalising between the 1–200 clean-price input and the face-value cash flows via a `face_value/100` scale factor.

### Tooltips
`src/components/InfoTip.tsx` — a CSS-only, keyboard-accessible ⓘ help bubble used across the Output panel (spread and risk-metric definitions) and the Analytics view.

### Streaming ingestion progress (2026-07-24)
`POST /api/ingest/stream` (`backend/crfa/api/ingest.py`) runs the pipeline step-by-step in a worker thread and streams **NDJSON** events (`start` → `step_start` → `log` → `step_done` → `done`), routing the scrapers' existing `progress` callback lines to the client through a thread-safe queue. `pipeline.plan_steps()` exposes the step plan before the run starts. `src/views/AdminView.tsx` consumes it via the `api.ingestStream()` async generator, rendering a determinate progress bar (completed steps + within-step `[i/n]` parsing) and an auto-scrolling live log. `/ingest/trigger`, `run_ingestion`, and every scraper are unchanged.

### IRM auctions wired into the pipeline (2026-07-24)
`irm_auctions` was reference data run manually; it is now the pipeline's final step (`irm_auction` source), so a full run keeps it current — latest auction on a normal run, modern-era backfill under `--full-history`. It depends on nothing, so it runs last.

### Curve Explorer PNG export (2026-07-24)
`src/utils/exportChart.ts` — `downloadChartPng()` rasterizes the rendered Recharts SVG client-side (inline computed styles → canvas at 2× over the theme background → legend redrawn from the series data), exposed as a **Download PNG** button beside the existing CSV link. No new dependency, no server round-trip.

### Maintenance fixes (2026-07-24)
- **Corporate scraper unblocked.** `page.goto(..., wait_until="networkidle")` never settles on the polling Oracle DV dashboard, so every corporate run failed for ~2 weeks (`Page.goto: Timeout 60000ms exceeded`) and the curves froze at the 2026-05-01 period. Now loads with `domcontentloaded` and polls for the `executeQuery` chart data (~10–40s to render). Recovered the newly published June curves on the first run.
- **SQLite threading.** `get_connection` now opens with `check_same_thread=False`: FastAPI can run a sync endpoint and its `get_conn` dependency on different anyio threadpool threads, which intermittently 500'd the curve endpoints under a concurrent page load ("SQLite objects created in a thread can only be used in that same thread"). Each request still gets its own connection.

### Standalone data platform (`data-platform/`)
A self-contained copy of the BCP acquisition layer (scrapers + cleaning + storage + its own FastAPI serving app, package `dataplatform`), packaged to be lifted into a separate repository as the seed of a general market-data platform. It does **get → clean → serve** of *observed* source data only and deliberately omits derived curves — the USD-sovereign CIP derivation and credit spreads remain CRFA's. Additive: `backend/crfa/` is untouched and CRFA still runs its own ingestion. Rewiring CRFA to consume the platform over HTTP is a planned follow-up. See [`data-platform/README.md`](data-platform/README.md).
