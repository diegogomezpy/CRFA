-- CRFA Phase 1 database schema.
-- Mirrors data/schema.md exactly. All rates/yields stored as nominal annual
-- percentage (%). Historical snapshots are append-only, keyed by as_of_date;
-- records are never updated or deleted.

-- Monthly BCP PYG sovereign zero coupon curve.
-- Source unit: basis points -> divided by 100 on ingestion.
CREATE TABLE IF NOT EXISTS sovereign_pyg_zero (
    as_of_date  DATE    NOT NULL,
    plazo_days  INTEGER NOT NULL,          -- tenor in days (1 to 3,650)
    yield_pct   REAL    NOT NULL,          -- zero coupon yield, nominal annual % (e.g. 5.36)
    PRIMARY KEY (as_of_date, plazo_days)
);

-- Monthly BCP PYG/USD FX forward curve.
-- Source unit: PYG/USD price -> no conversion.
CREATE TABLE IF NOT EXISTS fx_forward (
    as_of_date        DATE    NOT NULL,
    plazo_days        INTEGER NOT NULL,    -- tenor in days (1 to 1,095)
    cotizacion_pygusd REAL    NOT NULL,    -- forward PYG/USD price (e.g. 6082.35)
    PRIMARY KEY (as_of_date, plazo_days)
);

-- Derived USD sovereign zero curve (CIP from sovereign_pyg_zero + fx_forward).
-- Source unit: decimal (derived) -> multiplied by 100 on ingestion.
CREATE TABLE IF NOT EXISTS sovereign_usd_zero (
    as_of_date  DATE    NOT NULL,
    plazo_days  INTEGER NOT NULL,          -- tenor in days (1 to 1,095)
    yield_pct   REAL    NOT NULL,          -- zero coupon yield, nominal annual % (e.g. 6.42)
    PRIMARY KEY (as_of_date, plazo_days)
);

-- Monthly Superintendency NSS corporate zero coupon curves, both currencies.
-- Source unit: decimal -> multiplied by 100 on ingestion.
CREATE TABLE IF NOT EXISTS corporate_curves (
    as_of_date     DATE NOT NULL,
    currency       TEXT NOT NULL,          -- 'PYG' or 'USD'
    rating         TEXT NOT NULL,          -- 'AAA', 'AA', 'A', or 'BBB'
    tenor_years    REAL NOT NULL,          -- tenor in years (0.5 to 10.0)
    zero_rate_pct  REAL NOT NULL,          -- zero coupon rate, nominal annual % (e.g. 8.87)
    PRIMARY KEY (as_of_date, currency, rating, tenor_years)
);

-- Monthly BCP weighted average CDA deposit rates.
-- Source unit: percentage -> no conversion. rate_nominal_pct is nullable:
-- NULL when an institution type has no activity at a tenor in a given month.
CREATE TABLE IF NOT EXISTS cda_rates (
    as_of_date        DATE    NOT NULL,
    currency          TEXT    NOT NULL,     -- 'PYG' or 'USD'
    institution_type  TEXT    NOT NULL,     -- 'banco' or 'financiera'
    tenor_days        INTEGER NOT NULL,     -- upper bound of tenor bucket in days
    rate_nominal_pct  REAL,                 -- nominal annual rate %, nullable
    PRIMARY KEY (as_of_date, currency, institution_type, tenor_days)
);

-- Auxiliary / reference data (not a pricing curve). BCP LRM/IRM monetary
-- regulation instrument auctions: the actual auction-clearing (adjudication)
-- rate per tenor per auction date. Used to reconcile the sovereign zero curve's
-- short end and sanity-check the rate regime. Amounts are in Guaraníes.
CREATE TABLE IF NOT EXISTS irm_auctions (
    auction_date            DATE    NOT NULL,
    plazo_days              INTEGER NOT NULL,   -- instrument tenor in days
    monto_maximo            INTEGER,            -- max to adjudicate (NULL if '-')
    monto_ofertado          INTEGER,            -- total offered
    monto_asignado          INTEGER,            -- total assigned
    tasa_adjudicacion_pct   REAL,               -- clearing rate, nominal annual %
    PRIMARY KEY (auction_date, plazo_days)
);

-- Audit trail for all ingestion runs. Never updated in place.
CREATE TABLE IF NOT EXISTS curve_metadata (
    id                   INTEGER  PRIMARY KEY AUTOINCREMENT,
    as_of_date           DATE     NOT NULL,
    curve_type           TEXT     NOT NULL,  -- e.g. 'sovereign_pyg_zero', 'corporate_pyg', 'cda'
    source_url           TEXT,
    ingestion_timestamp  DATETIME NOT NULL,
    row_count            INTEGER,
    status               TEXT     NOT NULL,  -- 'SUCCESS', 'FAILED', 'VALIDATION_ERROR'
    notes                TEXT
);
