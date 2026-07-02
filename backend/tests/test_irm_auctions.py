"""Unit tests for IRM auction parsing/validation (no network)."""

from crfa.ingestion import irm_auctions


def test_parse_caption_date():
    assert irm_auctions.parse_caption_date(
        "Subasta de LRM de Fecha 25 de Enero de 2023") == "2023-01-25"
    assert irm_auctions.parse_caption_date(
        "Subasta de LRM de Fecha 1 de Setiembre de 2020") == "2020-09-01"
    assert irm_auctions.parse_caption_date("no date here") is None


def test_parse_monto():
    assert irm_auctions.parse_monto("1.315.000.000.000") == 1_315_000_000_000
    assert irm_auctions.parse_monto("-") is None
    assert irm_auctions.parse_monto("") is None
    assert irm_auctions.parse_monto("50.000.000.000") == 50_000_000_000


def test_parse_rate():
    assert irm_auctions.parse_rate("9,38") == 9.38
    assert irm_auctions.parse_rate("5,80") == 5.80
    assert irm_auctions.parse_rate("-") is None
    assert irm_auctions.parse_rate("0,00") is None  # not adjudicated -> NULL


def test_parse_rows():
    raw = [
        ["364", "-", "400.000.000.000", "400.000.000.000", "9,38"],
        ["546", "-", "1.611.000.000.000", "1.236.000.000.000", "9,60"],
        ["bad"],
    ]
    rows = irm_auctions.parse_rows(raw)
    assert rows == [
        (364, None, 400_000_000_000, 400_000_000_000, 9.38),
        (546, None, 1_611_000_000_000, 1_236_000_000_000, 9.60),
    ]


def test_validate():
    assert irm_auctions.validate([(364, None, 1, 1, 9.38)])[0]
    assert not irm_auctions.validate([])[0]                       # void auction
    assert not irm_auctions.validate([(364, None, 1, 1, 45.0)])[0]  # rate too high


def test_parse_monto_legacy_decimal():
    # Legacy amounts carry a ',00' decimal tail; still parsed to integer guaraníes.
    assert irm_auctions.parse_monto("62.000.000.000,00") == 62_000_000_000


def test_write_and_read_roundtrip(db_conn):
    rows = [("2023-01-25", 364, None, 400_000_000_000, 400_000_000_000, 9.38)]
    from crfa.ingestion.common import write_snapshot
    n = write_snapshot(db_conn, irm_auctions.TABLE, irm_auctions.COLUMNS, rows)
    assert n == 1
    got = db_conn.execute(
        "SELECT tasa_adjudicacion_pct, monto_ofertado, monto_maximo "
        "FROM irm_auctions WHERE auction_date=? AND plazo_days=?",
        ("2023-01-25", 364),
    ).fetchone()
    assert got["tasa_adjudicacion_pct"] == 9.38
    assert got["monto_ofertado"] == 400_000_000_000
    assert got["monto_maximo"] is None
    # idempotent
    assert write_snapshot(db_conn, irm_auctions.TABLE, irm_auctions.COLUMNS, rows) == 0
