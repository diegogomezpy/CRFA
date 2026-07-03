# Data Ingestion

## Overview

All curves update monthly. The ingestion pipeline is triggered manually at the start of each month when new BCP publications become available, or via a scheduled task. Ingestion must always run in the order specified below since the USD sovereign curve depends on the PYG zero curve and FX forward curve being available first.

On first run, pull the full historical history available on the BCP website for all sources to populate the database for the historical curve explorer.

## Ingestion Order

1. Scrape and ingest PYG sovereign zero curve
2. Scrape and ingest PYG/USD FX forward curve
3. Derive and store USD sovereign zero curve via CIP
4. Download and ingest PYG corporate NSS curves
5. Download and ingest USD corporate NSS curves
6. Parse and ingest CDA rates for the new month
7. Log all ingestion runs to `curve_metadata`
8. Run validation checks
9. If any validation check fails, retain the prior month's snapshot as the active curve and surface the error in the UI admin panel. Do not overwrite good data with bad.

## Pipeline Orchestration (Step 7)

The steps above are wired together by `crfa/ingestion/pipeline.py`:

- **`run_ingestion(conn, sources=None, *, headless=True, full_history=False)`** runs
  the scrapers in the fixed dependency order below and returns a per-source report
  (`{"status", "sources", "results"}`, matching the `/api/ingest/trigger` schema).
  - `sources=None` runs the full pipeline; a subset re-runs only those scrapers
    (still in canonical order). The USD derivation reads whatever PYG/FX data is
    already in the DB.
  - `full_history=True` triggers first-run historical backfill for the sources
    that support it; the default monthly run is latest-only.
  - The corporate scraper captures **both** PYG and USD curves in one browser
    session, so a single `corporate` step satisfies both `corporate_pyg` and
    `corporate_usd`.
- **Canonical source order:** `sovereign_pyg_zero` → `fx_forward` →
  `sovereign_usd_zero` → `corporate_pyg`/`corporate_usd` → `cda`.
- **Failure isolation:** a scraper that fails validation or raises is logged to
  `curve_metadata` with status `FAILED`/`VALIDATION_ERROR` and reported `FAILED`
  for that source; it never aborts the remaining steps and never overwrites prior
  good data. Overall status is `SUCCESS` (all ok), `PARTIAL` (some failed), or
  `FAILED` (all failed).
- **Idempotency** is inherited from the scrapers: snapshots with a SUCCESS
  metadata row are skipped and all writes use `INSERT OR IGNORE`, so a re-run on a
  populated DB creates no duplicates (reported `SKIPPED`, `rows_ingested: 0`).
- **CLI:** `python scripts/run_ingestion.py [--sources ...] [--full-history] [--headed]`.
- **HTTP:** `POST /api/ingest/trigger` (`crfa/api/ingest.py`) — internal admin only.

## Validation Checks

### Sovereign PYG zero curve
Strict checks (applied to the **current monthly snapshot** — the latest available date):
- Exactly 3,650 tenor points present
- All yields positive and below 30%
- Curve broadly upward sloping — average yield in the 5-10yr bucket exceeds average yield in the 0-1yr bucket

Relaxed checks (applied to **historical backfill** snapshots — BCP curve coverage grew over time, so older curves are legitimately shorter, and some months are genuinely inverted):
- Tenor points contiguous from day 1 (1..N)
- All yields positive and below 30%
- Row count and slope not enforced (historical curves range from ~540 points in 2017 to 3,650; 2023 months can be inverted)

### FX forward curve
Strict checks (current/latest snapshot):
- Exactly 1,095 tenor points present
- All Cotización values positive
- Forward prices broadly increasing across tenors (PYG expected to depreciate vs USD)
- Spot rate (day 1) within a plausible PYG/USD band

Relaxed checks (historical, sovereign-aligned backfill):
- Tenor points contiguous from day 1; all positive. Row count and slope not enforced.
- A few early-2017 snapshots use a different sparse tenor grid and are skipped (logged) — they only affect explorer-era USD derivation, not pricing.

### USD sovereign zero curve
Strict checks (**latest** snapshot — what pricing uses):
- Exactly 1,095 tenor points present
- All yields positive and below 20%
- Yields broadly increasing across tenors
- Derived USD yields materially lower than PYG yields at equivalent tenors

Relaxed checks (**historical backfill**, now built via `derive_curve_smoothed`):
- Tenor points contiguous from day 1; yields within a **−8%..20%** band (low-rate
  periods 2017-22 genuinely produce negative local-USD rates); still materially
  below PYG on average. Row count and monotonicity not enforced.
- Point-wise CIP is unstable at the ultra-short end (the `^(1/τ)` annualization
  amplifies FX-quote rounding into a sawtooth), so the derivation smooths the
  **basis** and bootstraps the short end flat from 60 days (see data/sources.md).
- The handful of peak-FX-stress months where CIP still exceeds the −8% floor are
  logged VALIDATION_ERROR and left unstored (no bad data written).

### Corporate NSS curves (PYG and USD)
- Exactly 39 tenor points per rating per currency
- All rates positive and below 30%
- Credit hierarchy maintained at every tenor — AA > AAA (PYG only), A > AA, BBB > A
- USD AAA curve: if unavailable, log a warning to `curve_metadata` and continue — do not fail the pipeline

### CDA rates
- At least 10 tenor buckets present per currency
- All rates positive
- Rates broadly increase with tenor

## Unit Conversions on Ingestion

All rates stored as nominal annual percentage (%). Conversions applied during ingestion before writing to the database:

| Source | Raw unit | Conversion |
|---|---|---|
| Sovereign PYG zero curve | Already nominal annual % | No conversion (confirmed 2026-07; not basis points) |
| FX forward curve | PYG/USD price | No conversion |
| USD sovereign zero curve | Decimal (derived) | Multiply by 100 |
| Corporate NSS curves | Decimal | Multiply by 100 |
| CDA rates | Percentage | No conversion |

## Parser Implementation Notes

**Sovereign PYG zero curve and FX forward curve:** Both are HTML tables disguised as .xls downloads. The file content begins with `<html>` so `pd.read_excel()` will reject it. Use `pd.read_html()` only. Extract the first table returned, rename columns to `plazo_days` and the relevant value column. Determine the exact download mechanism by inspecting the BCP page — use browser automation if a direct download link is not available.

**Corporate NSS curves:** NOT a CSV download. The curves are an embedded Oracle Analytics (DV) dashboard (`estadisticas.bcp.gov.py`, page `curva-bonos-corporativos-`). Consume the dashboard's `executeQuery` data API via Playwright: load the page, capture the two "Cupón Cero" chart responses, and parse the rating × tenor grid from the JSON (`data[tenor][rating].r`, ratings from `keys`, tenors from the Plazo edge). Classify currency by rate level (PYG ~450bps above USD); read the as-of period from the "Periodo" filter input. Latest period only in Phase 1.

**CDA XLSX:** A single Liferay document `Curva_CDA.xlsx` holds the full monthly history (one download = all months/currencies). It is behind Cloudflare, so download it via a headless-Chromium browser download (a plain request returns 403), then parse with `openpyxl`. Iterate sheets `CDA_ML_MMYYYY` (PYG) / `CDA_ME_MMYYYY` (USD) — as_of and currency come from the sheet name (first-of-month). Per sheet: the `'DÍAS'` tenor label is in **column index 5** (not 2), Bancos rate in column 7, Financieras rate in column 8. Stop at `'OBSERVACIONES'`/`'Fuente'`. Convert tenor labels to days via the numeric value (`'180 DÍAS'` → 180). Skip buckets where both institution rates are empty. Idempotent via INSERT OR IGNORE, so re-running just appends the newest month.

## Handling Missing Data

- CDA tenor buckets with NaN in both Bancos and Financieras columns are skipped — they represent tenors with no activity that month
- If only one institution type has a rate at a given tenor, store that rate and leave the other as NULL
- Corporate USD AAA curve: if unavailable for a given month, log to `curve_metadata` with a note and skip — do not fail the pipeline
- Any source that fails validation retains the prior month's snapshot as the active curve
