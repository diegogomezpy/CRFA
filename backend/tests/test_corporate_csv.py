"""Tests for the corporate CSV historical ingestion (no network)."""

from crfa.ingestion import corporate_csv


def test_period_to_iso():
    assert corporate_csv._period_to_iso("11/01/2010 12:00:00 AM") == "2010-11-01"
    assert corporate_csv._period_to_iso("05/31/2026 12:00:00 AM") == "2026-05-01"
    assert corporate_csv._period_to_iso("06/15/2024") == "2024-06-01"
    assert corporate_csv._period_to_iso("nonsense") is None


def test_parse_csv_filters_and_scales(tmp_path):
    csv = tmp_path / "curvas.csv"
    csv.write_text(
        "﻿Periodo,Moneda,Calificación de Riesgo,Plazo (años),Tasa cupon cero,"
        "Factor de descuento,Tasa Par,beta0,beta1,beta2,beta3,lambda1,lambda2\n"
        "05/31/2026 12:00:00 AM,PYG,AAA,0.5,0.0887,0.9,0.09,0,0,0,0,2,6\n"
        "05/31/2026 12:00:00 AM,PYG,BB,0.5,0.15,0.9,0.15,0,0,0,0,2,6\n"   # sub-BBB dropped
        "05/31/2026 12:00:00 AM,USD,AA,1,0.054,0.9,0.055,0,0,0,0,2,6\n"
        "05/31/2026 12:00:00 AM,PYG,AAA,0.5,45.0,0.9,0.09,0,0,0,0,2,6\n",  # out-of-range dropped
        encoding="utf-8",
    )
    rows = corporate_csv.parse_csv(str(csv))
    assert ("2026-05-01", "PYG", "AAA", 0.5, 8.87) in rows
    assert ("2026-05-01", "USD", "AA", 1.0, 5.4) in rows
    assert not any(r[2] == "BB" for r in rows)          # sub-BBB filtered
    assert all(0 < r[4] < 30 for r in rows)             # 45% row dropped
    assert len(rows) == 2


def test_ingest_csv_end_to_end(db_conn, tmp_path):
    csv = tmp_path / "c.csv"
    csv.write_text(
        "﻿Periodo,Moneda,Calificación de Riesgo,Plazo (años),Tasa cupon cero,"
        "Factor de descuento,Tasa Par,beta0,beta1,beta2,beta3,lambda1,lambda2\n"
        "01/31/2024 12:00:00 AM,PYG,AAA,0.5,0.09,0.9,0.09,0,0,0,0,2,6\n"
        "02/29/2024 12:00:00 AM,PYG,AAA,0.5,0.095,0.9,0.09,0,0,0,0,2,6\n",
        encoding="utf-8",
    )
    s = corporate_csv.ingest_csv(db_conn, str(csv), progress=lambda *_: None)
    assert s["rows_inserted"] == 2
    assert s["currencies"]["PYG"] == 2  # two distinct periods
    n = db_conn.execute("SELECT COUNT(*) FROM corporate_curves").fetchone()[0]
    assert n == 2
    # idempotent
    s2 = corporate_csv.ingest_csv(db_conn, str(csv), progress=lambda *_: None)
    assert s2["rows_inserted"] == 0
