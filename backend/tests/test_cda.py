"""Unit tests for CDA parsing/validation (no network)."""

import openpyxl

from crfa.ingestion import cda


def test_num():
    assert cda._num("4.63") == 4.63
    assert cda._num(7) == 7.0
    assert cda._num(None) is None
    assert cda._num("-1") is None       # non-positive
    assert cda._num(45.0) is None       # out of range
    assert cda._num("x") is None


def test_sheet_rows_name_mapping():
    assert cda.sheet_rows("CDA_ML_052026", []) is not None
    as_of, cur, _ = cda.sheet_rows("CDA_ML_052026", [(30, 4.6, None)])
    assert (as_of, cur) == ("2026-05-01", "PYG")
    as_of, cur, _ = cda.sheet_rows("CDA_ME_012018", [(30, 2.0, 3.0)])
    assert (as_of, cur) == ("2018-01-01", "USD")
    assert cda.sheet_rows("OPERACIONES_VOLUMEN_ML_052026", []) is None


def test_sheet_rows_null_handling():
    _, _, rows = cda.sheet_rows("CDA_ML_052026", [(30, 4.6, None), (60, None, 3.1),
                                                  (90, 5.0, 5.5)])
    assert (("2026-05-01", "PYG", "banco", 30, 4.6)) in rows
    assert (("2026-05-01", "PYG", "financiera", 60, 3.1)) in rows
    # 30d has no financiera row; 90d has both
    assert not any(r[2] == "financiera" and r[3] == 30 for r in rows)
    assert sum(1 for r in rows if r[3] == 90) == 2


def _make_sheet(tmp_path):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "CDA_ML_052026"
    # header at row 9 (1-indexed): col 8 (H) BANCOS, col 9 (I) FINANCIERAS
    ws.cell(row=9, column=8, value="BANCOS")
    ws.cell(row=9, column=9, value="FINANCIERAS")
    data = [("30 DÍAS", 4.6, None), ("60 DÍAS", 5.8, 3.0), ("3600 DÍAS+", None, None)]
    for i, (label, b, f) in enumerate(data, start=10):
        ws.cell(row=i, column=6, value=label)   # col index 5 (F) tenor
        if b is not None:
            ws.cell(row=i, column=8, value=b)   # col index 7 (H) banco
        if f is not None:
            ws.cell(row=i, column=9, value=f)   # col index 8 (I) financiera
    ws.cell(row=14, column=1, value="OBSERVACIONES: fin")
    ws.cell(row=15, column=6, value="999 DÍAS")  # after stop -> ignored
    ws.cell(row=15, column=8, value=9.9)
    path = tmp_path / "cda.xlsx"
    wb.save(path)
    return str(path)


def test_parse_sheet_and_stop(tmp_path):
    wb = openpyxl.load_workbook(_make_sheet(tmp_path), data_only=True)
    buckets = cda.parse_sheet(wb["CDA_ML_052026"])
    # 30d (banco only), 60d (both); 3600+ (both None) skipped; post-stop row ignored
    assert buckets == [(30, 4.6, None), (60, 5.8, 3.0)]


def test_ingest_end_to_end(db_conn, tmp_path):
    s = cda.ingest(db_conn, xlsx_path=_make_sheet(tmp_path), progress=lambda *_: None)
    # only 2 buckets -> below the 10-bucket minimum -> validation_error, nothing written
    assert s["written"] == [] and "2026-05-01/PYG" in s["validation_error"]
