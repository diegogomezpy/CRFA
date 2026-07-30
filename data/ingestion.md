# Data Ingestion

## Overview

The monthly pricing curves update once a month. The ingestion pipeline is triggered manually at the start of each month when new BCP publications become available, or via a scheduled task. Ingestion must always run in the order specified below since the USD sovereign curve is *derived* from the PYG zero curve and FX forward curve, which must be in the database first.

On first run, pull the full historical history available on the BCP website for the sources that support it (`--full-history`) to populate the database for the historical curve explorer.

## Ingestion Order

1. Scrape and ingest PYG sovereign zero curve
2. Scrape and ingest PYG/USD FX forward curve
3. Derive and store USD sovereign zero curve via CIP
4. Download and ingest PYG corporate NSS curves
5. Download and ingest USD corporate NSS curves
6. Parse and ingest CDA rates for the new month
7. Scrape and ingest the latest IRM/LRM auction (reference data)
8. Log all ingestion runs to `curve_metadata`
9. Run validation checks
10. If any validation check fails, retain the prior month's snapshot as the active curve and surface the error in the UI admin panel. Do not overwrite good data with bad.

The corporate PYG and USD curves (steps 4-5) are captured in a **single** browser session, so they run as one pipeline step. The **IRM/LRM auction** scraper (step 7) is reference data rather than a pricing curve, so it runs last and depends on nothing; it was wired into `run_ingestion` on 2026-07-24 (previously manual-only) so a full run keeps it current too. One auxiliary ingester remains outside the pipeline: the **corporate CSV backfill** (`corporate_csv.py`, a one-off historical load), documented below.

## Pipeline Orchestration (Step 7)

The monthly steps are wired together by `crfa/ingestion/pipeline.py`:

- **`run_ingestion(conn, sources=None, *, headless=True, full_history=False, runners=None, progress=print)`**
  runs the scrapers in the fixed dependency order below and returns a per-source
  report (`{"status", "sources", "results"}`). `sources` echoes the request; the
  HTTP response drops it (see below).
  - `sources=None` runs the full pipeline; a subset re-runs only those scrapers
    (still in canonical order). The USD derivation reads whatever PYG/FX data is
    already in the DB.
  - `full_history=True` triggers first-run historical backfill for the four
    sources that honor it — **PYG sovereign zero**, **FX forward** (sovereign-aligned
    subset), the **USD sovereign derivation**, and **IRM auctions** (modern era,
    ≥2015). The corporate step ignores the flag (always latest period only; backfill
    is the separate CSV path) and the CDA step always ingests the full monthly
    history from one XLSX regardless. The default monthly run is latest-only.
  - `runners` overrides a step's callable by step name — used by tests to exercise
    the orchestration without hitting the network.
- **Canonical source order:** `sovereign_pyg_zero` → `fx_forward` →
  `sovereign_usd_zero` → `corporate_pyg`/`corporate_usd` → `cda` → `irm_auction`
  (exposed as `ALL_SOURCES`).
- **`plan_steps(sources=None)`** returns the ordered `[(step, sources)]` a run
  *would* execute, applying the same filtering as `run_ingestion` and raising on
  unknown names. It exists so a caller can know the step count and names *before*
  a minutes-long run starts — used by the streaming endpoint to drive a progress bar.
- **Failure isolation:** a scraper that fails validation or raises is logged to
  `curve_metadata` with status `VALIDATION_ERROR`/`FAILED` and reported `FAILED`
  for that source; it never aborts the remaining steps and never overwrites prior
  good data. A step that raises an exception is caught, logged `FAILED` (with
  `as_of_date="unknown"`), and the remaining steps continue.
- **Idempotency** is inherited from the scrapers: snapshots with a SUCCESS
  metadata row are skipped, and all writes use `INSERT OR IGNORE`
  (`common.write_snapshot`), so a re-run on a populated DB creates no duplicates.
- **CLI:** `python scripts/run_ingestion.py [--sources ...] [--full-history] [--headed]`.
- **HTTP:** `POST /api/ingest/trigger` (blocking, one report at the end) or
  `POST /api/ingest/stream` (live NDJSON progress) — `crfa/api/ingest.py`, internal
  admin only.
- **Progress reporting:** every scraper takes a `progress` callback (default
  `print`) and emits human-readable lines, including `[i/n]` counters as it works
  through target dates. The pipeline prefixes each step with a `=== <step> ===`
  banner. `/ingest/stream` routes these to the browser instead of stdout.

### Per-source result model

Each entry in `results` is `{"source", "status", "rows_ingested", "detail"}`. The
status is one of **SUCCESS**, **SKIPPED**, or **FAILED**, and `detail` explains it
in plain language. `rows_ingested` is the *measured* row delta on the source's
table (rows after − rows before), so an idempotent re-run — where the scraper
re-writes existing snapshots via `INSERT OR IGNORE` — honestly reports `SKIPPED`
with `rows_ingested: 0`, while a genuinely new snapshot reports its true insert
count. The status is decided per source (`pipeline._source_result`):

- **FAILED** — the scraper summary carries a `failed`/`validation_error` id
  attributable to the source (for the currency-shared `corporate_*` sources this is
  filtered by a `/PYG` or `/USD` id suffix; a bare id with no `/` applies to both).
  `detail` is `"Validation/fetch failed — prior snapshot kept."` plus the reason
  read from the source's most recent `FAILED`/`VALIDATION_ERROR` metadata note.
  Prior good data is untouched. A step that raised also yields FAILED, with an
  extra `error` field and `detail: "Scraper raised an exception: …"`.
- **SUCCESS** — `rows_ingested > 0`. `detail` is
  `"Ingested snapshot <as_of> (<n> rows)."` and an `as_of_date` field is added when
  the written ids carry a date.
- **SKIPPED** — no net-new rows and nothing failed:
  `"Latest published snapshot is already in the database — nothing new to fetch."`

**Overall status:** `SUCCESS` (all ok / no results), `PARTIAL` (some FAILED, some
not), or `FAILED` (all FAILED) — `pipeline._overall_status`.

### `POST /api/ingest/trigger`

`crfa/api/ingest.py`, internal admin use only (not exposed to traders). Body is
`{"sources": [...]}` — omit or send `null` to run the full pipeline in order,
include names to re-run a subset. It runs synchronously (`init_db` then a
`get_connection` context) because the scrapers drive headless Chromium and can take
minutes, which is acceptable for a hand-triggered admin action. Always runs with
`headless=True, full_history=False` (the monthly run; `--full-history` is
CLI-only). The response is `IngestResponse{status, results:[{source, status,
rows_ingested, detail}]}` — the `sources` echo, `as_of_date`, and `error` fields
from `run_ingestion` are dropped by the response model. An unknown source name
returns HTTP 400; FastAPI wraps the handler's payload, so the body is
`{"detail": {error_en, error_es}}`. `VALID_SOURCES` (== `ALL_SOURCES`)
is exported for an admin UI to list runnable sources.

### `POST /api/ingest/stream`

Same run as `/ingest/trigger`, but streams progress as **NDJSON** (one JSON object
per line, `application/x-ndjson`) so the admin panel can show a live progress bar
instead of a blind spinner. Same request body and the same 400 on an unknown source
(validated up front via `plan_steps`, before any work starts, so a bad request is
never a mid-stream error).

Execution model: the blocking pipeline runs in a worker thread, one `run_ingestion`
call per step, and hands its `progress` lines to the async response generator
through a thread-safe queue. Event types:

| `type` | Payload | When |
|---|---|---|
| `start` | `total_steps`, `steps[]` | once, before any work |
| `step_start` | `index`, `step`, `sources[]` | entering a step |
| `log` | `index`, `step`, `message` | a scraper progress line (blank lines dropped) |
| `step_done` | `index`, `step`, `results[]` | step finished |
| `done` | `status`, `results[]` | terminal — the full report, same shape as `/trigger` |
| `error` | `error_en`, `error_es` | terminal — the run itself failed to start/complete |

The `done` event's `status`/`results` are computed over all steps
(`_overall_status`), so the final payload matches what `/ingest/trigger` would have
returned for the same request.

## Validation Checks

The three day-grid curve scrapers (**sovereign PYG zero**, **FX forward**, **USD
sovereign**) apply **strict** checks to the current/latest snapshot (what pricing
uses) and **relaxed** checks to historical-backfill snapshots (BCP curve coverage
grew over time, so older curves are legitimately shorter, and some months are
genuinely inverted). Those three share a floor of ≥ 30 tenor points
(`_MIN_TENOR_POINTS`) to reject an empty/broken scrape. The corporate, CDA, and IRM
checks below are fixed — no strict/relaxed split — each with its own minimum
(corporate: exactly 39 tenors per rating; CDA: ≥ 10 buckets; IRM: ≥ 1 adjudication
row).

### Sovereign PYG zero curve
Strict (latest snapshot):
- Exactly 3,650 tenor points present
- Tenor points contiguous from day 1 (1..N)
- All yields positive and below 30%
- Curve broadly upward sloping — average yield in the 5-10yr bucket exceeds average yield in the 0-1yr bucket

Relaxed (historical backfill):
- Contiguous from day 1; all yields in (0%, 30%). Row count and slope not enforced (historical curves range from ~540 points in 2017 to 3,650; 2023 months can be inverted). A short shape note (point count / "inverted/flat curve") is logged.

### FX forward curve
Strict (latest snapshot):
- Exactly 1,095 tenor points present, contiguous from day 1
- All Cotización values positive
- Forward prices broadly increasing across tenors (PYG expected to depreciate vs USD)
- Spot rate (day 1) within a plausible PYG/USD band (3,000–15,000)

Relaxed (historical, sovereign-aligned backfill):
- Contiguous from day 1; all positive. Row count and slope not enforced.
- A few early-2017 snapshots use a different sparse tenor grid and fail the contiguity check — they are logged `VALIDATION_ERROR` and skipped; they only affect explorer-era USD derivation, not pricing.

### USD sovereign zero curve
Strict (latest snapshot — what pricing uses):
- Exactly 1,095 tenor points present, contiguous from day 1
- All yields positive and below 20%
- Yields broadly increasing across tenors
- Derived USD yields materially lower than PYG yields at equivalent tenors (compared beyond ~180d, where F≈S makes USD≈PYG by construction)

Relaxed (historical backfill, built via `derive_curve_smoothed`):
- Contiguous from day 1; yields within a **−8%..20%** band (low-rate periods 2017-22 genuinely produce negative local-USD rates); still materially below PYG on average. Row count and monotonicity not enforced.
- Point-wise CIP is unstable at the ultra-short end (the `^(1/τ)` annualization amplifies FX-quote rounding into a sawtooth), so the derivation smooths the **basis** `p(τ)=r_PYG−r_USD` and bootstraps the short end by holding the basis flat below 60 days, then applies a light Savitzky–Golay smooth (window 121, poly 2). See [sources.md](sources.md).
- The handful of peak-FX-stress months where CIP still falls below the −8% floor are logged `VALIDATION_ERROR` and left unstored (no bad data written).

### Corporate NSS curves (PYG and USD)
- Exactly 39 tenor points per rating present, per currency
- All rates positive and below 30%
- Credit hierarchy strictly maintained at every shared tenor — yield increases from best to worst among the ratings present (AAA < AA < A < BBB in yield)
- USD AAA curve: if absent for the period, validation still passes; a note (`"USD AAA curve unavailable this period"`) is logged to `curve_metadata` — the pipeline does not fail

### CDA rates
- At least 10 tenor buckets present per (month, currency) sheet; sheets below that are logged `VALIDATION_ERROR` and skipped
- All rates positive and below 30% (enforced per-cell at parse time; out-of-range cells are dropped)

### IRM/LRM auctions (auxiliary)
- At least one adjudication row (an empty table means a void auction → `VALIDATION_ERROR`)
- Every non-null clearing rate in (0%, 30%); a `0,00` clearing rate is stored as NULL (that tenor was not adjudicated)
- Legacy pre-2015 auctions (a different, offer-rate layout with no "Adjudicación" column) are detected by format and skipped (`skipped_legacy`), never mis-parsed

## Unit Conversions on Ingestion

All rates stored as nominal annual percentage (%). Conversions applied during ingestion before writing to the database:

| Source | Raw unit | Conversion |
|---|---|---|
| Sovereign PYG zero curve | Already nominal annual % | No conversion (confirmed 2026-07; not basis points) |
| FX forward curve | PYG/USD price | No conversion |
| USD sovereign zero curve | Decimal (derived) | Multiply by 100 |
| Corporate NSS curves | Decimal | Multiply by 100 |
| CDA rates | Percentage | No conversion |
| IRM auctions | Percentage (`9,38`) / guaraní amounts | Rate: decimal-comma → float, no scaling. Montos: strip thousand-separator dots → integer guaraníes |

## Parser Implementation Notes

**Sovereign PYG zero curve and FX forward curve:** Both BCP "curva" pages share a
structure handled by the reusable `BcpDatatableSession` (`bcp_browser.py`):
- They sit behind a Cloudflare managed challenge, so a plain `requests` fetch returns HTTP 403. Headless Chromium (Playwright) clears the challenge automatically.
- The curve data lives in a hidden `<table id="datatable">` (`display:none`) — this is the "HTML table disguised as .xls" older docs describe. `pd.read_html()` cannot parse the JS-rendered fragment (fails across lxml/bs4/html5lib), so rows are extracted **directly from the DOM** (deterministic, dependency-free) and coerced to `(plazo_days, value)`.
- Historical snapshots are selected via the `#form-fecha` POST form. Valid publication dates are read from the page's JS `availableDates` array (`YYYYMMDD`). POSTing outside the live browser re-triggers Cloudflare, so date changes are driven through the rendered page and the reader waits for the `#fecha` value plus a stable row count before extracting (guards a race that once stored a truncated snapshot). Sovereign is published roughly monthly; FX forward is published **daily** (~2,081 dates back to 2017-05), so the FX full-history pull ingests only the **sovereign-aligned** subset (exact date, else nearest prior business day) needed by the CIP derivation. `--all-daily` pulls the entire daily history if ever needed.

**USD sovereign zero curve:** No scraping — derived from stored PYG zero + FX
forward snapshots via covered interest parity (`sovereign_usd.derive`). For each
PYG snapshot the FX snapshot on-or-before that date is aligned; coverage is bounded
to 3 years (1,095 days) by the FX forward. `derive_curve_smoothed` (basis-smoothed
with short-end bootstrap) is used for **all** snapshots. See [sources.md](sources.md)
for the CIP formula.

**Corporate NSS curves:** NOT a CSV download. The curves are an embedded Oracle
Analytics (DV) dashboard (`estadisticas.bcp.gov.py`, page `curva-bonos-corporativos-`).
Consume the dashboard's `executeQuery` data API via Playwright: load the page,
capture every `executeQuery` response, and parse the rating × tenor grid from the
JSON (`data[tenor][rating].r`, ratings from `keys` between `CalificacindeRiesgo` and
`DM!MEASURE_DIMENSION`, tenors from the Plazo edge). Currency is classified by the
top rating's rate level (PYG averages > 7%, ~450bps above USD); when the same
currency is seen twice, the most complete curve wins. The as-of period is read from
the "Periodo" filter input (`"may/26"` → `2026-05-01`). Latest period only in Phase 1.

> **Never wait for `networkidle` on this page.** The DV dashboard polls
> continuously, so `page.goto(..., wait_until="networkidle")` never settles and the
> navigation times out — this silently broke every corporate run between 2026-07-08
> and 2026-07-24 (`Page.goto: Timeout 60000ms exceeded`, curves frozen at the
> May-2026 period) once BCP made the dashboard heavier. Load with
> `wait_until="domcontentloaded"` and then **poll** until both currency curves have
> arrived (`_await_dashboard`: 3s interval, 120s budget, early exit at 2/2). The
> dashboard needs roughly 10–40s to render, so a short fixed wait is not enough
> either. Diagnosis note: a `networkidle` timeout means the page loads but never
> goes quiet — it is not a dead URL, and the data path was intact the whole time.

**Corporate CSV backfill:** The full historical corporate NSS history (all periods
back to Nov 2010, both currencies) is loaded once from the dashboard's "Tablas
descargables → Datos (csv)" export via `corporate_csv.ingest_csv(conn, path)` (no
scraping; module utility, not part of `run_ingestion`). Columns of interest:
`Periodo` (MM/DD/YYYY, mapped to first-of-month), `Moneda`, `Calificación de Riesgo`,
`Plazo (años)`, `Tasa cupon cero` (× 100). Only the zero-coupon rate is stored
(par yields and NSS params are present but out of the Phase 1 schema). Sub-BBB
(BB/B) and out-of-range rows are dropped. Idempotent via `INSERT OR IGNORE`.

**CDA XLSX:** A single Liferay document `Curva_CDA.xlsx` holds the full monthly
history (one download = all months/currencies; ~101 months per currency back to
Jan 2018 as of 2026-07). It is behind Cloudflare, so download it via a
headless-Chromium browser download (a plain request returns 403), then parse with
`openpyxl`. Iterate sheets `CDA_ML_MMYYYY` (PYG) / `CDA_ME_MMYYYY` (USD) —
`as_of` (first-of-month) and currency come from the sheet name; `OPERACIONES_VOLUMEN_*`
sheets are ignored. Per sheet (0-indexed columns): the `DÍAS` tenor label is in
**column 5** (not 2), Bancos rate in column 7, Financieras rate in column 8. Stop at
`OBSERVACIONES`/`Fuente`. Convert tenor labels to days via the numeric value
(`"180 DÍAS"` → 180). Skip buckets where both institution rates are empty (which also
drops the open-ended `3600+` overflow row). Idempotent via `INSERT OR IGNORE`, so
re-running just appends the newest month.

**IRM/LRM auctions:** Auxiliary/reference data (`irm_auctions.py`, own script
`scripts/ingest_irm_auctions.py`; not a pricing curve, but **wired into
`run_ingestion` as the final step** since 2026-07-24 so full runs keep it current —
a normal run takes the latest auction, `--full-history` backfills the modern era).
Each modern auction publishes the per-tenor adjudication (clearing) rate, useful to
sanity-check the sovereign zero short end. Same Cloudflare + `#form-fecha` +
`availableDates` mechanics as the curva pages, but the loaded date is read from the
`#dp_subasta_irm` datepicker (reliable across eras; the caption is absent for legacy
and the hidden `#fecha` stays empty). Modern format (2015-present) has the
`#subasta-irm` columns `[Plazos, Monto Máximo, Monto Ofertado, Monto Asignado,
Tasa de Adjudicación (%)]` — this is what is ingested; legacy pre-2015 auctions have
a different offer-rate layout and are skipped. `--full` covers the modern era
(`>= --since`, default 2015). Idempotent (SUCCESS-metadata skip + `INSERT OR IGNORE`).

## Publication Cadence — reading "stale" correctly

Most apparent staleness is BCP's publication schedule, not a broken scraper. Before
investigating a stale curve (or the header's `⚠ Stale (n)` badge), check the
source's real cadence — confirmed by a full-puller audit on 2026-07-24:

| Source | Cadence | Notes |
|---|---|---|
| `fx_forward` | **Daily** | Should be ~today. If not, something is genuinely wrong. |
| `sovereign_pyg_zero` | **Monthly** | One snapshot on ~the last Friday of each month, despite the URL saying `semanal`. 2026: 01-30, 02-27, 03-27, 04-24, 05-29, 06-26. Being 3–4 weeks old late in a month is normal. |
| `sovereign_usd_zero` | Follows PYG | Derived; can only be as fresh as the PYG sovereign snapshot it is built from. |
| `corporate_pyg` / `corporate_usd` | **Monthly** | Dashboard "Periodo" (`jun/26` → first-of-month). |
| `cda` | **Monthly, after month-end** | June's sheet is the newest available through most of July. The XLSX link's `t=` query param is the file's last-modified epoch-ms — decode it to check the file itself is fresh even when its newest sheet is not. |
| `irm_auction` | ~Monthly auctions | Reference data. |

**Distinguishing a cadence gap from a real failure:** a genuine failure logs
`FAILED`/`VALIDATION_ERROR` in `curve_metadata` (or raises); a cadence gap logs
`SUCCESS`/`SKIPPED` — the source was fetched fine and simply has no newer period.
A `SKIPPED` result with a fresh `ingestion_timestamp` is a healthy, up-to-date source.

## Handling Missing Data

- CDA tenor buckets with an empty/invalid rate in both Bancos and Financieras columns are skipped — they represent tenors with no activity that month
- If only one institution type has a rate at a given CDA tenor, store that rate and leave the other unwritten (row emitted only for the institution that has a value)
- Corporate USD AAA curve: if unavailable for a given month, log a note to `curve_metadata` and continue — do not fail the pipeline
- Corporate CSV backfill: sub-BBB (BB/B) ratings and rates outside (0%, 30%) are dropped
- IRM auction: a `0,00` clearing rate → NULL (tenor not adjudicated); an empty table → `VALIDATION_ERROR` (void auction); legacy-format auctions → skipped
- Any source that fails validation retains the prior month's snapshot as the active curve
