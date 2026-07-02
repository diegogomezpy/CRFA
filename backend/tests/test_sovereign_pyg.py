"""Unit tests for the sovereign PYG zero curve parse/validate logic (no network)."""

import pytest

from crfa.ingestion import sovereign_pyg
from crfa.ingestion.bcp_browser import yyyymmdd_to_dmy
from crfa.ingestion.common import dmy_to_iso, yyyymmdd_to_iso


def _synthetic_curve() -> list[list[str]]:
    """A valid upward-sloping 3650-point curve as raw [plazo, yield] strings."""
    rows = []
    for d in range(1, 3651):
        # 5.0% at day 1 rising smoothly to ~11% at day 3650.
        rate = 5.0 + 6.0 * (d / 3650)
        rows.append([str(d), f"{rate:.2f}"])
    return rows


def test_date_conversions():
    assert yyyymmdd_to_iso("20260626") == "2026-06-26"
    assert yyyymmdd_to_dmy("20260626") == "26/06/2026"
    assert dmy_to_iso("26/06/2026") == "2026-06-26"
    assert dmy_to_iso("5/6/2026") == "2026-06-05"  # single-digit padding


def test_parse_rows_sorts_dedupes_and_casts():
    raw = [["3", "5.4"], ["1", "5.36"], ["2", "5.37"], ["2", "5.38"], ["x", "y"], []]
    parsed = sovereign_pyg.parse_rows(raw)
    assert parsed == [(1, 5.36), (2, 5.38), (3, 5.4)]  # sorted, last dup wins


def _inverted_curve(n: int = 3650) -> list[list[str]]:
    """Downward sloping: high at the short end, low at the long end."""
    return [[str(d), f"{12.0 - 6.0 * (d / n):.2f}"] for d in range(1, n + 1)]


def _short_curve(n: int = 546) -> list[list[str]]:
    """A valid but short historical curve (contiguous 1..n)."""
    return [[str(d), f"{5.0 + 1.5 * (d / n):.2f}"] for d in range(1, n + 1)]


def test_validate_accepts_good_curve():
    parsed = sovereign_pyg.parse_rows(_synthetic_curve())
    ok, reason = sovereign_pyg.validate(parsed, strict=True)
    assert ok, reason


def test_validate_strict_rejects_wrong_row_count():
    parsed = sovereign_pyg.parse_rows(_synthetic_curve()[:-1])  # 3649 rows
    ok, reason = sovereign_pyg.validate(parsed, strict=True)
    assert not ok and "3650" in reason


def test_validate_rejects_out_of_range_yield():
    raw = _synthetic_curve()
    raw[10] = ["11", "45.0"]  # 45% > 30% cap
    ok, reason = sovereign_pyg.validate(sovereign_pyg.parse_rows(raw), strict=True)
    assert not ok and "range" in reason


def test_validate_rejects_negative_yield_in_both_modes():
    raw = _synthetic_curve()
    raw[0] = ["1", "-0.5"]
    parsed = sovereign_pyg.parse_rows(raw)
    assert not sovereign_pyg.validate(parsed, strict=True)[0]
    assert not sovereign_pyg.validate(parsed, strict=False)[0]


def test_validate_strict_rejects_inverted_curve():
    ok, reason = sovereign_pyg.validate(
        sovereign_pyg.parse_rows(_inverted_curve()), strict=True)
    assert not ok and "upward" in reason


def test_validate_historical_accepts_inverted_and_short():
    # Relaxed mode: inverted full-length curve is accepted (real economic data).
    assert sovereign_pyg.validate(
        sovereign_pyg.parse_rows(_inverted_curve()), strict=False)[0]
    # Relaxed mode: short contiguous historical curve is accepted.
    assert sovereign_pyg.validate(
        sovereign_pyg.parse_rows(_short_curve()), strict=False)[0]
    # But strict mode rejects the short one on count.
    assert not sovereign_pyg.validate(
        sovereign_pyg.parse_rows(_short_curve()), strict=True)[0]


def test_validate_rejects_noncontiguous_in_both_modes():
    raw = _synthetic_curve()
    del raw[100]  # create a gap in plazo_days
    parsed = sovereign_pyg.parse_rows(raw)
    assert not sovereign_pyg.validate(parsed, strict=True)[0]
    ok, reason = sovereign_pyg.validate(parsed, strict=False)
    assert not ok and "contiguous" in reason


def test_describe_shape():
    assert sovereign_pyg.describe_shape(
        sovereign_pyg.parse_rows(_synthetic_curve())) is None
    short_note = sovereign_pyg.describe_shape(
        sovereign_pyg.parse_rows(_short_curve()))
    assert short_note and "tenor points" in short_note
    inv_note = sovereign_pyg.describe_shape(
        sovereign_pyg.parse_rows(_inverted_curve()))
    assert inv_note and "inverted" in inv_note


def test_ingest_writes_and_is_idempotent(db_conn, monkeypatch):
    """End-to-end ingest with the browser session stubbed out."""
    curve = _synthetic_curve()

    class FakeSession:
        def __init__(self, *a, **k):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def open(self, url):
            pass

        def available_dates(self):
            return ["20260529", "20260626"]

        def current_fecha(self):
            return "26/06/2026"

        def load_date(self, dmy):
            pass

        def extract_rows(self):
            return curve

    monkeypatch.setattr(sovereign_pyg, "BcpDatatableSession", FakeSession)

    s1 = sovereign_pyg.ingest(db_conn, full_history=True, progress=lambda *_: None)
    assert set(s1["written"]) == {"2026-05-29", "2026-06-26"}

    total = db_conn.execute("SELECT COUNT(*) FROM sovereign_pyg_zero").fetchone()[0]
    assert total == 2 * 3650

    # Re-run: everything already complete -> skipped, no duplicates.
    s2 = sovereign_pyg.ingest(db_conn, full_history=True, progress=lambda *_: None)
    assert set(s2["skipped"]) == {"2026-05-29", "2026-06-26"}
    assert s2["written"] == []
    total_after = db_conn.execute("SELECT COUNT(*) FROM sovereign_pyg_zero").fetchone()[0]
    assert total_after == total

    # Metadata rows recorded.
    meta = db_conn.execute(
        "SELECT status, COUNT(*) FROM curve_metadata WHERE curve_type=? GROUP BY status",
        (sovereign_pyg.CURVE_TYPE,),
    ).fetchall()
    statuses = {r[0]: r[1] for r in meta}
    assert statuses.get("SUCCESS") == 2
