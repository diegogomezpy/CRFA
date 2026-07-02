"""Unit tests for USD sovereign CIP derivation (no network)."""

from crfa.ingestion import sovereign_usd


def _pyg(rate_pct: float, days=range(1, 1096)) -> dict[int, float]:
    return {d: rate_pct for d in days}


def _pyg_upward(start=8.0, end=11.0, days=range(1, 1096)) -> dict[int, float]:
    n = max(days)
    return {d: round(start + (end - start) * (d / n), 4) for d in days}


def _fx_forward(spot: float, annual_depr: float, days=range(1, 1096)) -> dict[int, float]:
    """FX forward with a constant annual depreciation applied continuously."""
    return {d: round(spot * (1 + annual_depr) ** (d / 365.0), 4) for d in days}


def test_cip_recovers_usd_below_pyg():
    # PYG flat 10%, FX depreciates ~4%/yr -> USD ≈ (1.10/1.04 - 1) ≈ 5.77%.
    pyg = _pyg(10.0)
    fx = _fx_forward(6000.0, 0.04)
    usd = sovereign_usd.derive_curve(pyg, fx)
    assert len(usd) == 1095
    # At 1 year the USD rate should be materially below 10% and near ~5.8%.
    assert 5.0 < usd[365] < 6.5
    assert all(v < 10.0 for d, v in usd.items() if d >= 180)


def test_day1_equals_pyg_by_construction():
    # At day 1, F == S so there is no forward premium -> USD == PYG.
    usd = sovereign_usd.derive_curve(_pyg(9.0), _fx_forward(7000.0, 0.05))
    assert abs(usd[1] - 9.0) < 0.05


def test_validate_accepts_and_flags():
    pyg = _pyg_upward()  # upward-sloping PYG -> upward-sloping USD
    usd = sovereign_usd.derive_curve(pyg, _fx_forward(6000.0, 0.04))
    ok, reason = sovereign_usd.validate(usd, pyg, strict=True)
    assert ok, reason


def test_validate_rejects_usd_not_below_pyg():
    # No depreciation -> USD ≈ PYG everywhere -> should fail the "materially lower" check.
    pyg = _pyg(8.0)
    usd = sovereign_usd.derive_curve(pyg, _fx_forward(6000.0, 0.0))
    ok, reason = sovereign_usd.validate(usd, pyg, strict=False)
    assert not ok and "lower" in reason


def test_derive_end_to_end(db_conn):
    # Seed a PYG zero snapshot (to 1200d) and an aligned FX forward snapshot.
    pyg = _pyg_upward(days=range(1, 1201))
    fx = _fx_forward(6000.0, 0.04, days=range(1, 1201))
    db_conn.executemany(
        "INSERT INTO sovereign_pyg_zero (as_of_date, plazo_days, yield_pct) VALUES (?,?,?)",
        [("2026-06-26", d, r) for d, r in pyg.items()])
    db_conn.executemany(
        "INSERT INTO fx_forward (as_of_date, plazo_days, cotizacion_pygusd) VALUES (?,?,?)",
        [("2026-06-26", d, v) for d, v in fx.items()])
    db_conn.commit()

    summary = sovereign_usd.derive(db_conn, full_history=True, progress=lambda *_: None)
    assert summary["written"] == ["2026-06-26"]
    n = db_conn.execute("SELECT COUNT(*) FROM sovereign_usd_zero").fetchone()[0]
    assert n == 1095  # capped at 3y even though PYG went to 1200d

    # Idempotent re-run.
    s2 = sovereign_usd.derive(db_conn, full_history=True, progress=lambda *_: None)
    assert s2["skipped"] == ["2026-06-26"] and s2["written"] == []
