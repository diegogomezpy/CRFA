# Database Schema

## Overview

SQLite database for Phase 1 (`backend/crfa.db` by default; override with the
`CRFA_DB_PATH` env var). The schema is defined in `backend/crfa/db/schema.sql`
and created idempotently by `init_db()` in `backend/crfa/db/database.py`
(every `CREATE TABLE` uses `IF NOT EXISTS`, so re-running never touches data).

Curve tables carry an `as_of_date` field holding the publication date of that
snapshot. Historical snapshots are retained — records are **append-only**, never
overwritten or deleted. This enables the historical curve viewer in the UI.

All rates and yields are stored as nominal annual percentage (%). The pricing
engine always divides by 100 when reading any rate from the database.
Conversions from raw source units are applied at ingestion time.

The canonical table → primary-key map lives in `database.TABLES` and is used by
tests and ingestion validation.

---

## Tables

### `sovereign_pyg_zero`
Stores the BCP PYG sovereign zero coupon curve snapshots.

| Column | Type | Description |
|---|---|---|
| `as_of_date` | DATE | Publication date of the curve snapshot |
| `plazo_days` | INTEGER | Tenor in days (1 to 3,650) |
| `yield_pct` | REAL | Zero coupon yield as nominal annual percentage (e.g. 5.36) |

**Primary key:** `(as_of_date, plazo_days)`
**Source unit:** Already nominal annual % — no conversion on ingestion (confirmed 2026-07 against the rendered source table; the earlier "basis points" note, still echoed in the `schema.sql` inline comment, is incorrect)

---

### `fx_forward`
Stores the BCP PYG/USD FX forward curve snapshots.

| Column | Type | Description |
|---|---|---|
| `as_of_date` | DATE | Publication date |
| `plazo_days` | INTEGER | Tenor in days (1 to 1,095) |
| `cotizacion_pygusd` | REAL | Forward PYG/USD price (e.g. 6082.35) |

**Primary key:** `(as_of_date, plazo_days)`
**Source unit:** PYG/USD price — no conversion needed

---

### `sovereign_usd_zero`
Stores the derived USD sovereign zero curve, computed via CIP from the two tables above.

| Column | Type | Description |
|---|---|---|
| `as_of_date` | DATE | Same as source curves |
| `plazo_days` | INTEGER | Tenor in days (1 to 1,095) |
| `yield_pct` | REAL | Zero coupon yield as nominal annual percentage (e.g. 6.42) |

**Primary key:** `(as_of_date, plazo_days)`
**Source unit:** Decimal (derived) → multiply by 100 on ingestion

---

### `corporate_curves`
Stores the Superintendency NSS corporate zero coupon curves for both currencies.

| Column | Type | Description |
|---|---|---|
| `as_of_date` | DATE | Publication date |
| `currency` | TEXT | 'PYG' or 'USD' |
| `rating` | TEXT | 'AAA', 'AA', 'A', or 'BBB' |
| `tenor_years` | REAL | Tenor in years (0.5 to 10.0) |
| `zero_rate_pct` | REAL | Zero coupon rate as nominal annual percentage (e.g. 8.87) |

**Primary key:** `(as_of_date, currency, rating, tenor_years)`
**Source unit:** Decimal → multiply by 100 on ingestion

Ratings in Phase 1 scope: `AAA`, `AA`, `A`, `BBB` (`config.RATINGS_IN_SCOPE`;
sub-BBB/unrated deferred). USD `AAA` is only intermittently published — sparse
USD AAA transaction data — so only `AA`, `A`, `BBB` are required for USD
(`config.USD_RATINGS_EXPECTED`); an `AAA` snapshot is stored in the months the
source provides one.

---

### `cda_rates`
Stores the BCP weighted average CDA deposit rate snapshots.

| Column | Type | Description |
|---|---|---|
| `as_of_date` | DATE | Publication date |
| `currency` | TEXT | 'PYG' or 'USD' |
| `institution_type` | TEXT | 'banco' or 'financiera' |
| `tenor_days` | INTEGER | Upper bound of tenor bucket in days (e.g. 60 means >30 and ≤60 days) |
| `rate_nominal_pct` | REAL | Nominal annual rate as percentage (e.g. 8.66); **nullable** |

**Primary key:** `(as_of_date, currency, institution_type, tenor_days)`
**Source unit:** Percentage — no conversion needed
`rate_nominal_pct` is NULL for institution types with no activity at a given
tenor in a given month.

---

### `irm_auctions`
Auxiliary / reference data — **not a pricing curve**. BCP LRM/IRM
monetary-regulation-instrument auction results: the actual auction-clearing
(adjudication) rate per tenor per auction date. Used to reconcile the sovereign
zero curve's short end and sanity-check the rate regime. Amounts are in
Guaraníes. Note this table is keyed on `auction_date`, not `as_of_date`.

| Column | Type | Description |
|---|---|---|
| `auction_date` | DATE | Auction date |
| `plazo_days` | INTEGER | Instrument tenor in days |
| `monto_maximo` | INTEGER | Max amount to adjudicate (NULL if source shows '-') |
| `monto_ofertado` | INTEGER | Total amount offered |
| `monto_asignado` | INTEGER | Total amount assigned |
| `tasa_adjudicacion_pct` | REAL | Clearing rate, nominal annual % |

**Primary key:** `(auction_date, plazo_days)`
All value columns except the primary key are nullable.

---

### `curve_metadata`
Append-only audit log for every ingestion run. Never updated in place.

| Column | Type | Description |
|---|---|---|
| `id` | INTEGER | Auto-increment primary key (`AUTOINCREMENT`) |
| `as_of_date` | DATE | Snapshot publication date the run targeted (auction date for `irm_auction`) |
| `curve_type` | TEXT | Curve/dataset identifier — see values below |
| `source_url` | TEXT | URL the data was fetched from (nullable) |
| `ingestion_timestamp` | DATETIME | ISO timestamp of when the run executed |
| `row_count` | INTEGER | Number of rows written by the run (nullable) |
| `status` | TEXT | 'SUCCESS', 'FAILED', or 'VALIDATION_ERROR' |
| `notes` | TEXT | Warnings, error messages, or run summary (nullable) |

**Primary key:** `id`

`curve_type` values on a successful run: the six pricing datasets
(`sovereign_pyg_zero`, `fx_forward`, `sovereign_usd_zero`, `corporate_pyg`,
`corporate_usd`, `cda`) plus `irm_auction` for the auxiliary auction data — all
seven of which the pipeline now runs. The authoritative list and order is
`pipeline.ALL_SOURCES`; `config.INGESTION_ORDER` is the older constant covering
only the six pricing datasets and does not drive the pipeline. Rows are appended by
`common.log_metadata()`. Some early failure paths log a coarser value: the
corporate scraper logs `curve_type = 'corporate'` (before the currency is
known) and `pipeline.py` logs `as_of_date = 'unknown'` when a scraper raises —
so `FAILED` rows may carry those placeholder values.

---

## Append-only snapshot model

Snapshots are only ever inserted, never mutated. `common.write_snapshot()`
writes a snapshot's rows with:

```sql
INSERT OR IGNORE INTO <table> (<cols>) VALUES (...)
```

Because the target table's **primary key already encodes the snapshot identity**
(`as_of_date` plus the tenor/dimension columns — see each table above), an
`INSERT OR IGNORE` re-run for a date that is already present produces no
duplicates and overwrites nothing. `write_snapshot` returns the count of rows
*newly* written (via `total_changes`), so a re-ingest of an already-loaded date
reports 0 new rows.

Idempotency at the run level is tracked by **ingestion status, not row count**,
because valid historical curves legitimately vary in length. Pipelines skip a
date when `common.successful_as_of_dates(curve_type)` already contains it —
i.e. a prior run logged a `SUCCESS` row in `curve_metadata` for that
`(curve_type, as_of_date)`.

---

## Resolving "latest"

There are two distinct notions of "latest", both driven by `as_of_date`:

1. **Latest curve data** — the pricing engine (`pricing/discount.py`, via
   `_latest_as_of`) and the `GET /api/curves/latest` endpoint (`api/curves.py`,
   via `_max_as_of`) select the newest snapshot straight from the curve table:

   ```sql
   SELECT MAX(as_of_date) FROM <table> [WHERE <currency/rating filters>]
   ```

   This is independent of `curve_metadata` status — it is whatever snapshot is
   physically present. `GET /api/curves/history` does **not** use `MAX`; it
   returns the range of `DISTINCT as_of_date` snapshots (optionally bounded by
   `from_date`/`to_date`). The UI may also request a specific historical
   `as_of_date`.

2. **Latest freshness / audit status** — `GET /api/curves/metadata` reports one
   row per `curve_type`, the freshest *successfully* ingested snapshot, using a
   `ROW_NUMBER()` window over `curve_metadata`:

   ```sql
   ROW_NUMBER() OVER (
     PARTITION BY curve_type
     ORDER BY CASE WHEN status = 'SUCCESS' THEN 0 ELSE 1 END,  -- SUCCESS first
              as_of_date DESC,                                 -- then newest date
              ingestion_timestamp DESC,                        -- then newest write
              id DESC                                          -- final tie-break
   ) AS rn
   ```

   Taking `rn = 1` per partition means a curve type with any `SUCCESS` surfaces
   its most recent successful snapshot; a curve type with only failures surfaces
   its most recent failure. This is a data-freshness view, not a raw write log:
   because backfills re-log older dates later, "latest write" ≠ "latest data".

---

## Notes

- No records are ever deleted or updated. New snapshots are always appended,
  preserving the full history for the curve explorer feature.
- The pricing engine uses the latest `as_of_date` snapshot for each curve type
  unless a specific historical date is requested by the UI.
- NULL is permitted in `cda_rates.rate_nominal_pct` for institution types with
  no activity at a given tenor in a given month.
- Curves older than `config.STALENESS_THRESHOLD_DAYS` (45) trigger the staleness
  warning badge in the UI.
