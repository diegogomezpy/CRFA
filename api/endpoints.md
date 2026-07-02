# API Endpoints

## Overview

FastAPI backend serving the pricing engine and curve data to the React frontend. All endpoints return JSON. All responses include the as-of date of the curves used so the frontend can display data freshness information.

## Base URL

```
http://localhost:8000/api
```

Configurable via environment variable for deployment flexibility.

---

## Endpoints

### POST `/price`

Submit an RFQ and receive yield output.

**Request body:**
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

**Response:**
```json
{
  "ytm_eay_pct": 10.42,
  "ytm_nominal_pct": 10.01,
  "g_spread_bps": 155,
  "z_spread_bps": null,
  "credit_spread_bps": 148,
  "pricing_method": "FULL_MODEL",
  "confidence": "HIGH",
  "curves_used": [
    {"name": "BCP PYG Sovereign Zero Curve", "as_of_date": "2026-06-26"},
    {"name": "Superintendency PYG AAA NSS Curve", "as_of_date": "2026-06-01"}
  ],
  "explanation_en": "...",
  "explanation_es": "...",
  "chart_data": {
    "sovereign": [{"tenor_years": 0.5, "rate_pct": 5.36}, "..."],
    "corporate": [{"tenor_years": 0.5, "rate_pct": 9.65}, "..."],
    "bond_position": {"tenor_years": 3.0, "ytm_pct": 10.42}
  }
}
```

**Field values:**

| Field | Accepted values |
|---|---|
| `instrument_type` | `bond`, `cda` |
| `currency` | `PYG`, `USD` |
| `rating` | `AAA`, `AA`, `A`, `BBB` (null for CDAs). Sub-BBB (`BB`, `B`) and `unrated` are out of scope for Phase 1 and rejected with a `400`. |
| `issuer_type` | `banco`, `financiera` (CDAs only, null for bonds) |
| `coupon_frequency` | `annual`, `semi_annual`, `quarterly`, `monthly`, `bi_monthly`, `bi_annual` |
| `day_count_convention` | `Actual/365`, `Actual/360`, `30/360` |
| `business_day_convention` | `next`, `previous` |

---

### GET `/curves/latest`

Retrieve the latest curve snapshot for display in the UI.

**Query parameters:**
- `currency` — `PYG` or `USD`
- `type` — `sovereign`, `corporate`, or `cda`
- `rating` — `AAA`, `AA`, `A`, `BBB` (required when `type=corporate`)
- `institution_type` — `banco` or `financiera` (required when `type=cda`)

**Response:**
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

---

### GET `/curves/history`

Retrieve historical curve snapshots for the chart time slider.

**Query parameters:**
- `currency` — `PYG` or `USD`
- `type` — `sovereign`, `corporate`, or `cda`
- `rating` — required when `type=corporate`
- `institution_type` — required when `type=cda`
- `from_date` — `YYYY-MM-DD`
- `to_date` — `YYYY-MM-DD`

**Response:**
```json
{
  "currency": "PYG",
  "type": "corporate",
  "rating": "AAA",
  "snapshots": [
    {
      "as_of_date": "2026-05-01",
      "data": [{"tenor_years": 0.5, "rate_pct": 9.45}]
    },
    {
      "as_of_date": "2026-06-01",
      "data": [{"tenor_years": 0.5, "rate_pct": 9.65}]
    }
  ]
}
```

---

### GET `/curves/metadata`

Retrieve as-of dates and ingestion status for all curves. Used by the frontend to display the data freshness indicator and surface ingestion errors.

**Response:**
```json
{
  "curves": [
    {
      "curve_type": "sovereign_pyg_zero",
      "as_of_date": "2026-06-26",
      "ingestion_timestamp": "2026-07-01T09:23:11",
      "status": "SUCCESS",
      "notes": null
    },
    {
      "curve_type": "corporate_usd",
      "as_of_date": "2026-06-01",
      "ingestion_timestamp": "2026-07-01T09:24:05",
      "status": "SUCCESS",
      "notes": "USD AAA curve unavailable this month — insufficient market data"
    }
  ]
}
```

---

### POST `/ingest/trigger`

Manually trigger the monthly ingestion pipeline. Intended for internal admin use only — not exposed to traders.

**Request body:**
```json
{
  "sources": ["sovereign_pyg_zero", "fx_forward", "sovereign_usd_zero", "corporate_pyg", "corporate_usd", "cda"]
}
```

Omit `sources` to run the full pipeline in the correct order. Include specific sources to re-run individual scrapers only.

**Response:**
```json
{
  "status": "SUCCESS",
  "results": [
    {"source": "sovereign_pyg_zero", "status": "SUCCESS", "rows_ingested": 3650},
    {"source": "fx_forward", "status": "SUCCESS", "rows_ingested": 1095},
    {"source": "sovereign_usd_zero", "status": "SUCCESS", "rows_ingested": 1095},
    {"source": "corporate_pyg", "status": "SUCCESS", "rows_ingested": 156},
    {"source": "corporate_usd", "status": "SUCCESS", "rows_ingested": 117},
    {"source": "cda", "status": "SUCCESS", "rows_ingested": 84}
  ]
}
```

---

## Error Handling

All endpoints return standard HTTP status codes:
- `200` — success
- `400` — invalid request (missing fields, invalid values)
- `422` — validation error (e.g. maturity date before settlement date)
- `500` — internal server error

Error response format:
```json
{
  "error_en": "YTM solver did not converge — check instrument inputs.",
  "error_es": "El solver de YTM no convergió — verifique los datos del instrumento."
}
```
