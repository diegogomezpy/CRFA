# Database Schema

## Overview

SQLite database for Phase 1. All curve data is stored with an `as_of_date` field representing the monthly publication date. Historical snapshots are retained — records are never overwritten, only appended. This enables the historical curve viewer in the UI.

All rates and yields are stored as nominal annual percentage (%). The pricing engine always divides by 100 when reading any rate from the database. Conversions from raw source units are applied at ingestion time.

---

## Tables

### `sovereign_pyg_zero`
Stores the monthly BCP PYG sovereign zero coupon curve.

| Column | Type | Description |
|---|---|---|
| `as_of_date` | DATE | Publication date of the curve snapshot |
| `plazo_days` | INTEGER | Tenor in days (1 to 3,650) |
| `yield_pct` | REAL | Zero coupon yield as nominal annual percentage (e.g. 5.36) |

**Primary key:** `(as_of_date, plazo_days)`
**Source unit:** Already nominal annual % — no conversion on ingestion (confirmed 2026-07; the earlier "basis points" note was incorrect)

---

### `fx_forward`
Stores the monthly BCP PYG/USD FX forward curve.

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
Stores the monthly Superintendency NSS corporate zero coupon curves for both currencies.

| Column | Type | Description |
|---|---|---|
| `as_of_date` | DATE | Publication date |
| `currency` | TEXT | 'PYG' or 'USD' |
| `rating` | TEXT | 'AAA', 'AA', 'A', or 'BBB' |
| `tenor_years` | REAL | Tenor in years (0.5 to 10.0) |
| `zero_rate_pct` | REAL | Zero coupon rate as nominal annual percentage (e.g. 8.87) |

**Primary key:** `(as_of_date, currency, rating, tenor_years)`
**Source unit:** Decimal → multiply by 100 on ingestion

---

### `cda_rates`
Stores the monthly BCP weighted average CDA deposit rates.

| Column | Type | Description |
|---|---|---|
| `as_of_date` | DATE | Publication date |
| `currency` | TEXT | 'PYG' or 'USD' |
| `institution_type` | TEXT | 'banco' or 'financiera' |
| `tenor_days` | INTEGER | Upper bound of tenor bucket in days (e.g. 60 means >30 and ≤60 days) |
| `rate_nominal_pct` | REAL | Nominal annual rate as percentage (e.g. 8.66) |

**Primary key:** `(as_of_date, currency, institution_type, tenor_days)`
**Source unit:** Percentage — no conversion needed

---

### `curve_metadata`
Audit trail for all ingestion runs.

| Column | Type | Description |
|---|---|---|
| `id` | INTEGER | Auto-increment primary key |
| `as_of_date` | DATE | Curve publication date |
| `curve_type` | TEXT | 'sovereign_pyg_zero', 'fx_forward', 'sovereign_usd_zero', 'corporate_pyg', 'corporate_usd', 'cda' |
| `source_url` | TEXT | URL the data was fetched from |
| `ingestion_timestamp` | DATETIME | When the ingestion ran |
| `row_count` | INTEGER | Number of rows ingested — used for validation |
| `status` | TEXT | 'SUCCESS', 'FAILED', 'VALIDATION_ERROR' |
| `notes` | TEXT | Any warnings or error messages |

**Primary key:** `id`

---

## Notes

- No records are ever deleted or updated. New monthly snapshots are always appended. This preserves the full history for the curve explorer feature.
- The pricing engine always uses the latest `as_of_date` snapshot for each curve type unless a specific historical date is requested by the UI.
- NULL is permitted in `cda_rates.rate_nominal_pct` for institution types with no activity at a given tenor in a given month.
