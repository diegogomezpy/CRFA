# Data Sources

All data sources are published by the Banco Central del Paraguay (BCP) or its Superintendency of Securities. Most publish monthly; the PYG/USD FX forward publishes daily (consumed sovereign-aligned — see below). The as-of date of every curve snapshot must be recorded and displayed prominently in the UI alongside all yield outputs.

`backend/crfa/config.py` (`SOURCE_URLS`) holds four BCP page URLs — `sovereign_pyg_zero`, `fx_forward`, `corporate` (the corporate landing page), and `cda`. The sovereign-zero and FX-forward ingesters read their URLs from `SOURCE_URLS`; the corporate ingester hardcodes the interactive dashboard page (distinct from the landing URL in config), and the CDA and IRM auction ingesters hardcode their own URLs (see those sections).

## Sovereign PYG Zero Coupon Curve

**Publisher:** BCP
**URL:** https://www.bcp.gov.py/webapps/web/cupon/curva/semanal
**Access mechanism (confirmed 2026-07):** The page is behind a Cloudflare managed challenge — a plain `requests`/`curl` fetch returns HTTP 403. Headless Chromium (Playwright) clears the challenge automatically. The curve data lives in a hidden `<table id="datatable">` (`display:none`) that renders server-side for the date in the hidden `#fecha` input. `pd.read_html()` **cannot** parse this table (fails across lxml/bs4/html5lib on the JS-rendered fragment), so rows are extracted directly from the DOM. The "PLANILLA" button is a separate POST to `…/semanal/xls`, not used.
**Structure:** Two columns — `Plazo` (days, 1 to 3,650) and `Tasa Interes` (yield). **Unit: values are already nominal annual percentages** (e.g. day 1 = 5.36 → 5.36%). The earlier "basis points, divide by 100" description was incorrect — no conversion is applied.
**Coverage:** Daily resolution from 1 day to 10 years (3,650 tenor points).
**Frequency:** Monthly, published following the BCP auction with a one-day lag.
**History:** The page embeds a JS `availableDates` array (`YYYYMMDD` strings — 110 snapshots from 2017-05-24 as of 2026-07). Historical snapshots are loaded by setting `#fecha` and submitting the `#form-fecha` POST form inside the live browser (POSTing outside the browser re-triggers Cloudflare). Full history is pulled on first run.
**Notes:** Provides a complete pre-interpolated sovereign zero coupon curve. No curve fitting required on our end for the sovereign layer.

---

## PYG/USD FX Forward Curve

**Publisher:** BCP
**URL:** https://www.bcp.gov.py/webapps/web/forward/curva/diaria
**Access mechanism (confirmed 2026-07):** Identical structure to the sovereign zero page — Cloudflare challenge (needs headless Chromium), hidden `<table id="datatable">`, `#form-fecha` POST, embedded `availableDates`. Same `BcpDatatableSession` reused; rows extracted via the DOM. Columns `Plazo` / `Cotización`; values stored as-is (no conversion).
**Structure:** Two columns — `Plazo` (days, 1 to 1,095) and `Cotización` (PYG/USD forward price, e.g. spot ≈ 6082).
**Coverage:** Daily resolution from 1 day to 3 years (1,095 tenor points).
**Frequency:** Published **daily** (~2,081 dates back to 2017-05), not monthly as previously stated. Early-2017 snapshots use a different, sparser tenor grid.
**Ingestion scope:** Its only Phase 1 use is the CIP derivation of the USD sovereign curve, which aligns FX forward to each monthly sovereign snapshot. The default full pull ingests the **sovereign-aligned** subset (exact date, or nearest prior business day for the ~12 early sovereign dates the FX series lacks). `--all-daily` pulls the full daily history if needed.
**Notes:** Used to derive the USD sovereign zero curve via covered interest rate parity. The spot rate is the Cotización at day 1. Coverage limited to 3 years — USD sovereign rates beyond this tenor cannot be derived from this curve alone.

---

## USD Sovereign Zero Curve (Derived)

**Publisher:** N/A — derived internally
**Source inputs:** PYG sovereign zero curve + PYG/USD FX forward curve
**Derivation formula:**
```
r_USD(τ) = [(1 + r_PYG(τ))^τ / (F(τ) / S)]^(1/τ) - 1
```
Where `r_PYG(τ)` is the PYG zero rate at tenor τ in years (as decimal), `F(τ)` is the forward PYG/USD rate at tenor τ, and `S` is the spot rate (Cotización at day 1).
**Short-end smoothing (confirmed 2026-07):** Raw point-wise inversion is stable only on the cleanest (latest) snapshot; historically the `^(1/τ)` annualization amplifies FX-quote rounding into a short-end *sawtooth*. Production derivation (`derive_curve_smoothed`) instead works on the **basis** `p(τ)=r_PYG(τ)−r_USD(τ)` — smooth well beyond the noisy short end — bootstraps it flat below 60 days, and applies a light Savitzky–Golay smooth, then `r_USD = r_PYG − p`. This removes the jitter without distorting the level, including the genuinely **negative** local-USD rates of low-rate periods (2017–2022).
**Coverage:** Limited to 3 years by the FX forward curve. Beyond 3 years, fall back to the USD AA corporate curve as a sovereign proxy and flag this to the trader explicitly in the explanation output. **History:** 105 monthly snapshots (2017-05→2026-06); 5 peak-FX-stress months (2020-02/10, 2021-06/08/09) are flagged and not stored (CIP still exceeds the −8% sanity floor there).
**Frequency:** Derived monthly after PYG zero curve and FX forward curve are ingested; the full history is (re)built on first run.

---

## Corporate NSS Curves — PYG

**Publisher:** Superintendency of Securities (BCP)
**Landing page:** https://www.bcp.gov.py/web/institucional/curvas-siv-bonos-corporativos (intro + methodology PDFs). The interactive curves are on the linked page https://www.bcp.gov.py/web/institucional/curva-bonos-corporativos-
**Access mechanism (confirmed 2026-07):** NOT a CSV button. The curves are rendered by an embedded **Oracle Analytics (DV) dashboard** at `estadisticas.bcp.gov.py`. The manual "Exportar → Archivo → Datos (csv)" export works but is unreliable to automate headless (async popup download). Instead we consume the dashboard's own data API: on load, each "Cupón Cero" chart fires an `executeQuery` whose JSON response carries the full rating × tenor grid at full precision. We capture and parse those responses (see `crfa/ingestion/corporate.py`). Currency (PYG vs USD) is inferred from the rate level (~450bps apart). The as-of period comes from the dashboard's "Periodo" filter (e.g. "may/26").
**Page-load gotcha (fixed 2026-07-24):** the DV dashboard polls continuously and never reaches network idle, so a `page.goto(..., wait_until="networkidle")` times out — this broke every corporate run for ~2 weeks (curves stuck at the May-2026 period) after BCP made the dashboard heavier. Load with `domcontentloaded` and then poll for the `executeQuery` chart data (it needs ~10–40s to render). The page and data API were never actually down.
**Structure:** Per rating: `Plazo (años)` × `Tasa cupon cero`. Rates as decimals (e.g. 0.088692 = 8.87%) → ×100 on ingestion.
**Coverage:** AAA, AA, A, BBB. 39 tenor points from 0.5 to 10.0 years at quarterly intervals.
**Frequency:** Monthly.
**Also available (not yet ingested):** par yields (Cupón Par tab) and the full NSS parameters + discount factors, back to Nov 2010, via the "Tablas descargables" table view.
**Scope:** Phase 1 ingests the **latest published period only** (what pricing uses). Historical corporate curves would require driving the Periodo control or decoding the paginated run-length pivot of the table view — deferred (consistent with the USD sovereign curve).
**Notes:** Nelson-Siegel-Svensson model fitted to BVA transaction data by the Superintendency with hierarchical credit constraints enforced (see the methodology paper). Curves consumed directly — no re-fitting. BB and B not published (insufficient liquidity).

---

## Corporate NSS Curves — USD

**Publisher:** Superintendency of Securities (BCP)
**Access mechanism:** Same Oracle DV dashboard as the PYG corporate curves — the USD "Cupón Cero" chart is a second `executeQuery`, parsed identically and classified as USD by its (lower) rate level.
**Coverage:** AA, A, BBB, and **AAA when available** (present as of the May-2026 period; intermittently unavailable due to sparse USD AAA transaction data — handled gracefully, logged as a note, pipeline continues). Same 39 tenor points.
**Frequency:** Monthly.
**Notes:** USD credit spreads are materially tighter than PYG (BBB-AA spread ~168bps USD vs ~200bps PYG) reflecting the more homogeneous higher-quality USD issuer pool. When USD AAA is unavailable, log a warning and continue — do not fail the pipeline.

---

## CDA Weighted Average Rates

**Publisher:** BCP Superintendency of Banks
**URL:** https://www.bcp.gov.py/web/institucional/curva-de-dep%C3%B3sitos-cda
**Access mechanism (confirmed 2026-07):** The page links a single Liferay document, `Curva_CDA.xlsx` (`/documents/20117/2353830/Curva_CDA.xlsx/...`), containing the **entire monthly history** — one download = all months, both currencies (101 months per currency back to Jan 2018 as of 2026-07). Behind Cloudflare, so fetch via a headless-Chromium download (a plain request returns 403). Parse with `openpyxl`.
**Structure:** Sheets `CDA_ML_MMYYYY` (PYG) and `CDA_ME_MMYYYY` (USD); also `OPERACIONES_VOLUMEN_*` volume sheets (ignored). Per sheet, tenor buckets in days (30 … 540, 720, 1080 … 3600, 3600+) with separate Bancos and Financieras weighted-average nominal rates.
**Coverage:** PYG and USD, Bancos and Financieras reported separately.
**Frequency:** Monthly (new sheet appended to the same file each month).
**Parsing notes (0-indexed columns):** `DÍAS` tenor label is in **column 5** (the docs' "column index 2" was wrong); Bancos rate column 7, Financieras rate column 8. Detect data rows by 'DÍAS' in column 5; stop at 'OBSERVACIONES'/'Fuente'. Skip a bucket when **both** rates are empty (drops the open-ended '3600+' overflow). Each label is an interval upper bound. Rates are nominal annual percentages — no conversion.
**Notes:** Supersedes the coarser PROMEDIO PDF (3 buckets); up to ~28 buckets per currency.

---

## IRM/LRM Auction Results (reference)

**Publisher:** BCP
**URL:** https://www.bcp.gov.py/webapps/web/subastas-irm/debito (defined in `crfa/ingestion/irm_auctions.py`, not in `config.SOURCE_URLS`)
**Access mechanism (confirmed 2026-07):** Same Cloudflare challenge (needs headless Chromium), `#form-fecha` POST, and embedded `availableDates` array as the other `/webapps/web` curva pages. Does **not** reuse `BcpDatatableSession`; it drives its own Playwright page and reads the `#subasta-irm` table. The loaded auction date is read from the `#dp_subasta_irm` datepicker — reliable across eras (the caption is absent and the hidden `#fecha` stays empty for legacy auctions).
**Structure (modern format, 2015-present, monthly):** caption "Subasta de LRM de Fecha …"; `#subasta-irm` columns `[Plazos, Monto Máximo a Adjudicar, Monto Ofertado, Monto Asignado, Tasa de interés de Adjudicación (%)]`. Montos parsed as integer guaraníes; a `0,00` clearing rate means that tenor was not adjudicated (no accepted bid) and is stored NULL rather than a real 0%.
**Legacy format (2004–2014, daily/weekly, not ingested):** no caption; columns `[Plazo, Monto, Tasa Mínima, Tasa Máxima, Prom]` — offer-rate statistics with different semantics. Detected by the absence of an "Adjudicación" column and skipped.
**Scope:** Auxiliary/reference data, **not a pricing curve** — but wired into `run_ingestion` as the final step since 2026-07-24 (a normal run takes the latest auction; `--full-history` backfills). The default full-history pull covers the modern era (`>= 2015-01-01`); `dates` restricts to specific auctions. Used to reconcile the sovereign zero curve's short end and sanity-check the rate regime (e.g. the 2023-01-25 auction cleared at 9.38% for 364d, matching the sovereign zero's 1y).
**Frequency:** Monthly (modern era).
**Notes:** Idempotent — dates with a SUCCESS metadata row are skipped and writes use `INSERT OR IGNORE`. Each adjudication rate is validated in `(0, 30%)`; a void auction (no rows) is logged as a validation error.
