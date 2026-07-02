"""Unit tests for FX forward parse/validate logic (no network)."""

from crfa.ingestion import fx_forward


def _synthetic(n: int = 1095, spot: float = 6000.0, end: float = 6800.0):
    """A valid increasing forward curve as raw [plazo, cotizacion] strings."""
    return [[str(d), f"{spot + (end - spot) * (d / n):.2f}"] for d in range(1, n + 1)]


def test_parse_rows_sorts_and_casts():
    raw = [["3", "6001.5"], ["1", "6000.0"], ["2", "6000.7"], ["x", "y"]]
    assert fx_forward.parse_rows(raw) == [(1, 6000.0), (2, 6000.7), (3, 6001.5)]


def test_validate_accepts_good_curve():
    ok, reason = fx_forward.validate(fx_forward.parse_rows(_synthetic()), strict=True)
    assert ok, reason


def test_validate_strict_rejects_wrong_count():
    ok, reason = fx_forward.validate(fx_forward.parse_rows(_synthetic()[:-1]), strict=True)
    assert not ok and "1095" in reason


def test_validate_strict_rejects_bad_spot():
    curve = _synthetic(spot=100.0, end=200.0)  # spot far below plausible band
    ok, reason = fx_forward.validate(fx_forward.parse_rows(curve), strict=True)
    assert not ok and "spot" in reason


def test_validate_strict_rejects_decreasing():
    curve = [[str(d), f"{6800 - 800 * (d / 1095):.2f}"] for d in range(1, 1096)]
    ok, reason = fx_forward.validate(fx_forward.parse_rows(curve), strict=True)
    assert not ok and "increasing" in reason


def test_validate_rejects_nonpositive():
    curve = _synthetic()
    curve[0] = ["1", "0"]
    assert not fx_forward.validate(fx_forward.parse_rows(curve), strict=False)[0]


def test_validate_historical_accepts_short_and_decreasing():
    # Relaxed: a short contiguous curve is fine.
    assert fx_forward.validate(fx_forward.parse_rows(_synthetic(n=400)), strict=False)[0]
    # Relaxed: a decreasing curve is accepted (strict would reject).
    dec = [[str(d), f"{6800 - 800 * (d / 1095):.2f}"] for d in range(1, 1096)]
    assert fx_forward.validate(fx_forward.parse_rows(dec), strict=False)[0]


def test_sovereign_aligned_dates_uses_exact_or_nearest_prior(db_conn):
    # Seed two sovereign snapshots.
    for d in ("2020-03-25", "2026-06-26"):
        db_conn.execute(
            "INSERT INTO sovereign_pyg_zero (as_of_date, plazo_days, yield_pct) "
            "VALUES (?, 1, 5.0)", (d,))
    db_conn.commit()
    # FX available: exact match for 2026-06-26, only a prior date for 2020-03-25.
    available = ["20200320", "20200401", "20260626"]
    resolved = fx_forward._sovereign_aligned_dates(db_conn, available)
    assert "20260626" in resolved          # exact
    assert "20200320" in resolved          # nearest prior to 20200325
    assert "20200401" not in resolved      # after -> not used
