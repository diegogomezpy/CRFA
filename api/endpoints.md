# API Endpoints

## Overview

FastAPI backend serving the pricing engine, curve data, and derived analytics to the React frontend. All routers are mounted under the `/api` prefix (`backend/crfa/api/app.py`). Endpoints return JSON unless `format=csv` is requested. Curve and pricing responses carry the as-of date(s) of the curves used so the frontend can display data-freshness information.

## Base URL

```
http://localhost:8000/api
```

Host/port are configurable via `CRFA_API_HOST` / `CRFA_API_PORT` (`backend/crfa/config.py`).

---

## Endpoints

### GET `/health`

Liveness check.

**Response:**
```json
{"status": "ok"}
```

---

### POST `/price`

Submit an RFQ and receive yield, price, spreads, risk, and chart data. Source: `backend/crfa/api/pricing.py`.

Two modes, selected by whether `clean_price` is supplied:

- **Fair-value mode** (no `clean_price`) — the engine prices the instrument off the discount curve; the returned prices are curve-implied fair value and `price_is_fair_value` is `true`.
- **Market mode** (`clean_price` given) — the supplied price drives the YTM solve, enabling a Z-spread / richness read; `price_is_fair_value` is `false`.

**Request body (`PriceRequest`):**
```json
{
  "instrument_type": "bond",
  "issuer_name": "Banco Continental",
  "currency": "PYG",
  "rating": "AAA",
  "issuer_type": null,
  "face_value": 100,
  "coupon_rate_pct": 10.5,
  "coupon_frequency": "quarterly",
  "day_count_convention": "Actual/365",
  "business_day_convention": "next",
  "issue_date": "2024-01-15",
  "maturity_date": "2027-01-15",
  "settlement_date": "2026-07-02",
  "clean_price": null
}
```

| Field | Type | Notes |
|---|---|---|
| `instrument_type` | `bond` \| `treasury` \| `cda` | required |
| `issuer_name` | string \| null | optional, display only |
| `currency` | `PYG` \| `USD` | required |
| `rating` | string \| null | required for `bond`; must be in scope (see below) |
| `issuer_type` | `banco` \| `financiera` \| null | required for `cda`; null otherwise |
| `face_value` | float `> 0` | face-value units |
| `coupon_rate_pct` | float `>= 0` | annual coupon, percent |
| `coupon_frequency` | `annual` \| `semi_annual` \| `quarterly` \| `monthly` \| `bi_monthly` \| `bi_annual` | required |
| `day_count_convention` | `Actual/365` \| `Actual/360` \| `30/360` | required |
| `business_day_convention` | `next` \| `previous` | default `next` |
| `issue_date` | date `YYYY-MM-DD` | required |
| `maturity_date` | date `YYYY-MM-DD` | must be after both `settlement_date` and `issue_date` |
| `settlement_date` | date `YYYY-MM-DD` | valuation date |
| `clean_price` | float \| null | per 100 of face; must be `> 0` if given |

By instrument type:
- `bond` — corporate bond, priced off sovereign base + rating credit curve. `rating` required and must be one of `AAA`, `AA`, `A`, `BBB` (`config.RATINGS_IN_SCOPE`). Sub-BBB (`BB`, `B`) and `unrated` are out of scope for Phase 1 and rejected with `400`.
- `treasury` — priced off the pure sovereign curve; no `rating`/`issuer_type`.
- `cda` — time deposit, priced off the CDA deposit curve; `issuer_type` required.

**Response (`PriceResponse`):**
```json
{
  "ytm_eay_pct": 10.42,
  "ytm_nominal_pct": 10.01,
  "clean_price_per_100": 100.31,
  "dirty_price_per_100": 104.77,
  "accrued_interest_per_100": 4.46,
  "price_is_fair_value": true,
  "g_spread_bps": 155,
  "z_spread_bps": null,
  "credit_spread_bps": 148,
  "risk": {
    "macaulay_duration": 2.61,
    "modified_duration": 2.49,
    "convexity": 8.12,
    "dv01_per_100": 0.026
  },
  "pricing_method": "FULL_MODEL",
  "confidence": "HIGH",
  "curves_used": [
    {"name": "BCP PYG Sovereign Zero Curve", "as_of_date": "2026-06-26", "source_url": "https://www.bcp.gov.py/..."},
    {"name": "Superintendency PYG AAA NSS Curve", "as_of_date": "2026-06-01", "source_url": "https://www.bcp.gov.py/..."}
  ],
  "explanation_en": "...",
  "explanation_es": "...",
  "chart_data": {
    "sovereign": [{"tenor_years": 0.5, "rate_pct": 5.36}],
    "corporate": [{"tenor_years": 0.5, "rate_pct": 9.65}],
    "par": [{"tenor_years": 0.5, "rate_pct": 5.29}],
    "bond_position": {"tenor_years": 3.0, "ytm_pct": 10.42}
  },
  "cashflow_breakdown": [
    {"date": "2026-10-15", "years": 0.29, "kind": "coupon", "amount": 2.625,
     "discount_factor": 0.9712, "present_value": 2.549, "weight_pct": 2.43}
  ],
  "price_yield_curve": [
    {"yield_pct": 8.42, "price_per_100": 105.9, "duration_line_per_100": 105.2}
  ]
}
```

**Response fields:**

| Field | Type | Notes |
|---|---|---|
| `ytm_eay_pct` | float | effective annual yield, percent |
| `ytm_nominal_pct` | float | nominal yield at the coupon frequency, percent |
| `clean_price_per_100` | float | per 100 of face; curve-implied fair value when no price given |
| `dirty_price_per_100` | float | clean + accrued, per 100 |
| `accrued_interest_per_100` | float | per 100 |
| `price_is_fair_value` | bool | `true` when no market `clean_price` was supplied |
| `g_spread_bps` | float \| null | rounded to 0.1 bp |
| `z_spread_bps` | float \| null | populated only in market mode |
| `credit_spread_bps` | float \| null | |
| `risk` | object | `macaulay_duration`, `modified_duration`, `convexity`, `dv01_per_100` (all float) |
| `pricing_method` | string | `FULL_MODEL` (bond), `TREASURY`, or `CDA` |
| `confidence` | string | `HIGH` |
| `curves_used` | array | `{name, as_of_date, source_url}` per curve (source_url may be null) |
| `explanation_en` / `explanation_es` | string | bilingual narrative |
| `chart_data` | object | see below |
| `cashflow_breakdown` | array | `{date, years, kind, amount, discount_factor, present_value, weight_pct}` per flow |
| `price_yield_curve` | array | `{yield_pct, price_per_100, duration_line_per_100}` — price/yield profile plus the modified-duration tangent line |

`chart_data` (`ChartData`) holds curve views in EAY for the pricing chart (distinct from the raw published curves under `/curves/*`):

| Field | Type | Notes |
|---|---|---|
| `sovereign` | `[{tenor_years, rate_pct}]` | sovereign base curve; empty for `cda` |
| `corporate` | `[{tenor_years, rate_pct}]` | rating/deposit curve; empty for `treasury` |
| `par` | `[{tenor_years, rate_pct}]` | sovereign par-yield curve (EAY); empty for `cda` |
| `bond_position` | `{tenor_years, ytm_pct}` | the priced instrument's point on the chart |

---

### GET `/curves/latest`

Latest published curve snapshot (raw stored rates). Source: `backend/crfa/api/curves.py`.

**Query parameters:**
- `currency` — `PYG` \| `USD`
- `type` — `sovereign` \| `corporate` \| `cda`
- `rating` — `AAA` \| `AA` \| `A` \| `BBB` (required when `type=corporate`)
- `institution_type` — `banco` \| `financiera` (required when `type=cda`)
- `format` — `json` (default) \| `csv`

**JSON response:**
```json
{
  "as_of_date": "2026-06-01",
  "currency": "PYG",
  "type": "corporate",
  "rating": "AAA",
  "data": [
    {"tenor_years": 0.5, "rate_pct": 9.65},
    {"tenor_years": 0.75, "rate_pct": 9.78}
  ]
}
```

`rating` and `institution_type` are echoed only when they apply to the requested curve. Sovereign curves are daily (up to ~3,650 points); JSON payloads are thinned to at most ~200 points (`_JSON_MAX_POINTS`) for the chart, keeping the last point. `format=csv` returns full resolution as a `text/csv` attachment with columns `as_of_date, tenor_years, rate_pct`.

---

### GET `/curves/history`

Historical curve snapshots for the chart time slider. Same source and thinning behaviour as `/curves/latest`.

**Query parameters:**
- `currency` — `PYG` \| `USD`
- `type` — `sovereign` \| `corporate` \| `cda`
- `rating` — required when `type=corporate`
- `institution_type` — required when `type=cda`
- `from_date` — `YYYY-MM-DD` (optional lower bound)
- `to_date` — `YYYY-MM-DD` (optional upper bound)
- `format` — `json` (default) \| `csv`

**JSON response:**
```json
{
  "currency": "PYG",
  "type": "corporate",
  "rating": "AAA",
  "snapshots": [
    {"as_of_date": "2026-05-01", "data": [{"tenor_years": 0.5, "rate_pct": 9.45}]},
    {"as_of_date": "2026-06-01", "data": [{"tenor_years": 0.5, "rate_pct": 9.65}]}
  ]
}
```

Each snapshot's `data` is thinned to ~200 points; `format=csv` streams every snapshot at full resolution (`as_of_date, tenor_years, rate_pct`).

---

### GET `/curves/metadata`

Per-curve as-of date and ingestion status, for the data-freshness indicator. Returns one row per `curve_type`: the freshest successfully ingested snapshot, or the most recent failure if a curve type has no `SUCCESS`.

**Response:**
```json
{
  "curves": [
    {
      "curve_type": "sovereign_pyg_zero",
      "as_of_date": "2026-06-26",
      "ingestion_timestamp": "2026-07-01T09:23:11",
      "status": "SUCCESS",
      "notes": null,
      "source_url": "https://www.bcp.gov.py/webapps/web/cupon/curva/semanal"
    },
    {
      "curve_type": "corporate_usd",
      "as_of_date": "2026-06-01",
      "ingestion_timestamp": "2026-07-01T09:24:05",
      "status": "SUCCESS",
      "notes": "USD AAA curve unavailable this month — insufficient market data",
      "source_url": "https://www.bcp.gov.py/web/institucional/curvas-siv-bonos-corporativos"
    }
  ]
}
```

`source_url` is the BCP source page for the curve type (`_SOURCE_BY_CURVE`), so users can verify the data at the source.

---

## Analytics

On-demand derived series over curve history. These read the published (raw stored) curves and interpolate per snapshot — meant for exploration, not pricing. Source: `backend/crfa/api/analytics.py`. All share the base curve selectors `currency` (`PYG`/`USD`), `type` (`sovereign`/`corporate`/`cda`), `rating` (corporate), `institution_type` (cda), and most accept `from_date`/`to_date` bounds.

### GET `/analytics/series`

A scalar computed at every snapshot date and returned as a time series.

**Query parameters:**
- `metric` — `level` \| `slope` \| `curvature` \| `spread` \| `forward`
- `currency`, `type`, `rating`, `institution_type` — the primary curve
- `tenor`, `tenor2`, `tenor_mid` — floats (years); which are required depends on the metric
- `currency2`, `type2`, `rating2`, `institution_type2` — the second curve (spread only; `type2` required)
- `from_date`, `to_date` — optional bounds
- `format` — `json` (default) \| `csv`

Metric definitions and required tenors:

| Metric | Requires | Value |
|---|---|---|
| `level` | `tenor` | zero rate at `tenor` (`%`) |
| `slope` | `tenor`, `tenor2` | `(rate(tenor2) − rate(tenor)) × 100` (`bps`) |
| `curvature` | `tenor`, `tenor_mid`, `tenor2` | `(2·rate(tenor_mid) − rate(tenor) − rate(tenor2)) × 100` (`bps`) |
| `forward` | `tenor`, `tenor2` | implied forward `tenor`→`tenor2` (`%`); continuous compounding when `type=corporate`, else effective annual |
| `spread` | `tenor`, `type2` (+ optional `currency2`/`rating2`/`institution_type2`) | `(primary(tenor) − second(tenor)) × 100` (`bps`); second curve matched to the nearest date within ~45 days |

Interpolation is linear with no extrapolation; a date yields no point if a required tenor is outside the snapshot's coverage.

**JSON response:**
```json
{
  "metric": "slope",
  "unit": "bps",
  "currency": "PYG",
  "type": "sovereign",
  "points": [
    {"as_of_date": "2026-05-01", "value": 182.4},
    {"as_of_date": "2026-06-01", "value": 175.9}
  ]
}
```

`unit` is `%` for `level`/`forward`, `bps` otherwise. `format=csv` returns `as_of_date, value`.

### GET `/analytics/percentiles`

Historical distribution of a curve at each tenor (grid `0.25, 0.5, 1, 2, 3, 5, 7, 10`) plus the latest value, for "where are we now" band charts.

**Query parameters:** `currency`, `type`, `rating`, `institution_type`, `from_date`, `to_date`.

**Response:**
```json
{
  "currency": "PYG",
  "type": "sovereign",
  "latest_as_of": "2026-06-26",
  "n_snapshots": 30,
  "bands": [
    {"tenor": 0.25, "p5": 4.80, "p25": 5.10, "p50": 5.31, "p75": 5.55,
     "p95": 5.90, "min": 4.62, "max": 6.05, "latest": 5.36}
  ]
}
```

A tenor is omitted from `bands` when fewer than 3 snapshots cover it. Returns `not_found` (422) when there is no history.

### GET `/analytics/heatmap`

Tenor × time grid of rates — a flat heatmap of the curve history. Grid `0.25, 0.5, 0.75, 1, 1.5, 2, 2.5, 3, 4, 5, 6, 7, 8, 9, 10`, clipped to the curves' max coverage.

**Query parameters:** `currency`, `type`, `rating`, `institution_type`, `from_date`, `to_date`.

**Response:**
```json
{
  "currency": "PYG",
  "type": "sovereign",
  "dates": ["2026-05-01", "2026-06-01"],
  "tenors": [0.25, 0.5, 1.0, 2.0, 3.0, 5.0, 7.0, 10.0],
  "z": [[5.31, 5.40, 5.62, 6.10, 6.55, 7.20, 7.55, 7.80], [5.36, "..."]],
  "min": 4.62,
  "max": 8.10
}
```

`z` is row-major (`rows = dates`, `cols = tenors`); a cell is `null` where a tenor is outside that snapshot's coverage. Returns `not_found` (422) when there is no history.

### GET `/analytics/correlation`

Correlation matrix of month-over-month rate *changes* across tenors (co-movement). Grid `0.5, 1, 2, 3, 5, 7, 10`, clipped to coverage.

**Query parameters:** `currency`, `type`, `rating`, `institution_type`, `from_date`, `to_date`.

**Response:**
```json
{
  "currency": "PYG",
  "type": "sovereign",
  "tenors": [0.5, 1.0, 2.0, 3.0, 5.0, 7.0, 10.0],
  "n_changes": 29,
  "matrix": [[1.0, 0.94, 0.81, "..."], "..."]
}
```

`matrix[i][j]` is the Pearson correlation of first-differences between tenor `i` and `j`, or `null` when fewer than 3 overlapping changes exist (or either tenor's changes have zero variance). Requires at least 4 snapshots and 2 tenors, else `insufficient_data` (422).

### GET `/analytics/curve-diff`

Two snapshots (nearest to the requested dates) and their per-tenor delta in bps.

**Query parameters:**
- `currency`, `type`, `rating`, `institution_type`
- `date_a`, `date_b` — required `YYYY-MM-DD`; resolved to the nearest available snapshot

**Response:**
```json
{
  "currency": "PYG",
  "type": "sovereign",
  "date_a": "2026-05-01",
  "date_b": "2026-06-01",
  "points": [
    {"tenor": 0.25, "a": 5.31, "b": 5.36, "delta_bps": 5.0}
  ]
}
```

`date_a`/`date_b` in the response are the resolved snapshot dates. Returns `not_found` (422) when there is no history.

---

### POST `/ingest/trigger`

Manually trigger the monthly ingestion pipeline. Internal admin use only — not exposed to traders. Runs synchronously (headless-Chromium scrapers can take minutes). Source: `backend/crfa/api/ingest.py`.

**Request body (`IngestRequest`):**
```json
{
  "sources": ["sovereign_pyg_zero", "fx_forward", "sovereign_usd_zero", "corporate_pyg", "corporate_usd", "cda", "irm_auction"]
}
```

Omit `sources` (or send `null`) to run the full pipeline in the correct order. Include specific names to re-run a subset. Valid source names (`ALL_SOURCES`): `sovereign_pyg_zero`, `fx_forward`, `sovereign_usd_zero`, `corporate_pyg`, `corporate_usd`, `cda`, `irm_auction`.

For a long run, prefer `POST /ingest/stream` (below) — same work, but with live progress instead of a single response minutes later.

**Response (`IngestResponse`):**
```json
{
  "status": "SUCCESS",
  "results": [
    {"source": "sovereign_pyg_zero", "status": "SUCCESS", "rows_ingested": 3650,
     "detail": "Ingested snapshot 2026-06-26 (3650 rows)."},
    {"source": "cda", "status": "SKIPPED", "rows_ingested": 0,
     "detail": "Latest published snapshot is already in the database — nothing new to fetch."}
  ]
}
```

| Field | Type | Notes |
|---|---|---|
| `status` | string | overall: `SUCCESS`, `PARTIAL` (some sources failed), or `FAILED` (all failed) |
| `results` | array | one `SourceResult` per source |

`IngestResponse` carries only `status` and `results` — the `sources` echo and the per-result `as_of_date`/`error` keys that `run_ingestion` returns internally are dropped by the `response_model`.

Each `SourceResult`: `source` (string), `status` (`SUCCESS` \| `SKIPPED` \| `FAILED`), `rows_ingested` (int — actual new rows added; 0 for skips/failures), `detail` (string \| null — plain-language explanation). A source that raises during the run also reports `FAILED` with the exception in `detail`.

An unknown source name returns `400` with `{"detail": {"error_en", "error_es"}}` (FastAPI `HTTPException`), distinct from the app-wide bilingual error envelope below.

---

### POST `/ingest/stream`

The same pipeline run as `/ingest/trigger`, but streaming **NDJSON** progress events so a UI can render a live progress bar rather than blocking on a multi-minute request. Internal admin use only. Source: `backend/crfa/api/ingest.py`.

**Request body:** identical to `/ingest/trigger` (`IngestRequest`). Source names are validated *before* any work begins (via `pipeline.plan_steps`), so an unknown name is a clean `400` — never a mid-stream failure.

**Response:** `200` with `Content-Type: application/x-ndjson`, one JSON object per line, terminated when the stream closes. Sent with `Cache-Control: no-cache` and `X-Accel-Buffering: no` so intermediaries don't buffer the stream.

| `type` | Fields | Emitted |
|---|---|---|
| `start` | `total_steps` (int), `steps` (string[]) | once, before any work — lets a client size its progress bar |
| `step_start` | `index`, `step`, `sources[]` | when a step begins |
| `log` | `index`, `step`, `message` | per scraper progress line; scrapers emit `[i/n]` counters, so a client can also show within-step progress |
| `step_done` | `index`, `step`, `results[]` | when a step completes |
| `done` | `status`, `results[]` | terminal — identical payload to a `/ingest/trigger` response |
| `error` | `error_en`, `error_es` | terminal — the run failed to start or complete |

**Example stream:**
```
{"type":"start","total_steps":6,"steps":["sovereign_pyg","fx_forward","sovereign_usd","corporate","cda","irm_auctions"]}
{"type":"step_start","index":0,"step":"sovereign_pyg","sources":["sovereign_pyg_zero"]}
{"type":"log","index":0,"step":"sovereign_pyg","message":"110 dates available; 1 targeted"}
{"type":"log","index":0,"step":"sovereign_pyg","message":"[1/1] 2026-06-26 already ingested — skip"}
{"type":"step_done","index":0,"step":"sovereign_pyg","results":[{"source":"sovereign_pyg_zero","status":"SKIPPED","rows_ingested":0,"detail":"..."}]}
...
{"type":"done","status":"SUCCESS","results":[...]}
```

Implementation note: the blocking pipeline runs in a worker thread and passes its `progress` callback lines to the async response generator through a thread-safe queue, one `run_ingestion` call per step.

---

## Error Handling

Bilingual error contract installed in `create_app()` (`backend/crfa/api/app.py`). Most errors return the flat envelope:
```json
{
  "error_en": "Maturity date must be after the settlement date.",
  "error_es": "La fecha de vencimiento debe ser posterior a la de liquidación."
}
```

Status codes:

| Trigger | Status |
|---|---|
| Success | `200` |
| `PricingError` with a code in `HTTP_STATUS_BY_CODE` (`rating_required`, `unsupported_rating`, `unsupported_currency`, `issuer_type_required`, `invalid_instrument`, `invalid_param`, `missing_param`) | `400` |
| Any other `PricingError` — well-formed but unpriceable (e.g. `maturity_before_settlement`, `maturity_before_issue`, `invalid_price`, `not_found`, `insufficient_data`, solver non-convergence) | `422` (`DEFAULT_ERROR_STATUS`) |
| Pydantic request validation (bad enum, missing/mistyped field) | `400`, generic bilingual message |
| Uncaught exception | `500`, generic bilingual message (no internals leaked) |

The `PricingError`-code → status mapping lives in `backend/crfa/api/deps.py`. The `/ingest/trigger` unknown-source error is the one case that nests its bilingual body under `detail` (see above).
