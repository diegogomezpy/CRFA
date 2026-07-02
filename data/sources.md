# Data Sources

All data sources are published by the Banco Central del Paraguay (BCP) or its Superintendency of Securities. All sources update monthly. The as-of date of every curve snapshot must be recorded and displayed prominently in the UI alongside all yield outputs.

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
**Coverage:** Limited to 3 years by the FX forward curve. Beyond 3 years, fall back to the USD AA corporate curve as a sovereign proxy and flag this to the trader explicitly in the explanation output.
**Frequency:** Derived monthly after PYG zero curve and FX forward curve are ingested.

---

## Corporate NSS Curves — PYG

**Publisher:** Superintendency of Securities (BCP)
**URL:** https://www.bcp.gov.py/web/institucional/curvas-siv-bonos-corporativos
**Format:** CSV download via button click on page. Use Selenium or Playwright — simple requests fetch is insufficient. Parse with `pd.read_csv(encoding='utf-8-sig')`.
**Structure:** Three columns — `Plazo (años)`, `Calificación de Riesgo`, `Tasa cupon cero`.
**Coverage:** AAA, AA, A, BBB. 39 tenor points from 0.5 to 10.0 years at quarterly intervals. Rates as decimals (e.g. 0.088692 = 8.87%).
**Frequency:** Monthly.
**Notes:** Nelson-Siegel-Svensson model fitted to BVA transaction data by the Superintendency with hierarchical credit constraints enforced. Curves are consumed directly — no re-fitting required. BB and B curves are not published due to insufficient market liquidity. Full historical history available — pull on first run.

---

## Corporate NSS Curves — USD

**Publisher:** Superintendency of Securities (BCP)
**URL:** Same page as PYG curves — separate CSV download button
**Format:** CSV. Same structure as PYG curves. Parse with `pd.read_csv(encoding='utf-8-sig')`.
**Coverage:** AA, A, BBB. AAA excluded — intermittently unavailable due to sparse USD AAA transaction data. Same 39 tenor points.
**Frequency:** Monthly.
**Notes:** USD credit spreads are materially tighter than PYG (BBB-AA spread ~168bps USD vs ~200bps PYG) reflecting the more homogeneous higher-quality USD issuer pool. When USD AAA is unavailable, log a warning and continue — do not fail the pipeline.

---

## CDA Weighted Average Rates

**Publisher:** BCP Superintendency of Banks
**URL:** https://www.bcp.gov.py/web/institucional/curva-de-dep%C3%B3sitos-cda
**Format:** XLSX with multiple sheets per file. Sheet naming convention: `CDA_ML_MMYYYY` (PYG) and `CDA_ME_MMYYYY` (USD) where MM is month and YYYY is year.
**Structure:** Per sheet, tenor buckets in days (30, 60, 90, 120, 150, 180, 210, 240, 270, 300, 330, 360, 390, 420, 450, 480, 510, 540, 720, 1080, 1440, 1800, 2160, 2520, 2880, 3240, 3600, 3600+) with separate columns for Bancos and Financieras weighted average nominal rates.
**Coverage:** PYG and USD, Bancos and Financieras reported separately.
**Frequency:** Monthly.
**Parsing notes:** Heavy NaN padding throughout. Target data rows by detecting cells containing 'DÍAS' in column index 2 (0-indexed). Extract column index 2 (tenor label), column index 7 (Bancos rate), and column index 8 (Financieras rate). Stop parsing when a row contains 'OBSERVACIONES' or 'Fuente'. Each tenor label represents an interval upper bound — '60 DÍAS' means maturities greater than 30 days and up to 60 days inclusive.
**Notes:** Supersedes the coarser PROMEDIO PDF which only provides 3 tenor buckets. This XLSX provides up to 28 tenor buckets per currency. Rates are nominal annual percentages — no conversion needed on ingestion. Full historical history available — pull on first run.
