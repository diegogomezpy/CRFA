"""Tests for sovereign curve data-quality flagging + surface exclusion."""

from crfa.data_quality import suspect_sovereign_dates
from crfa.viz.surface import build_surface


def _insert_curve(conn, as_of_date, peak):
    """Insert a small synthetic sovereign snapshot rising from 5% to ``peak``."""
    rows = [
        (as_of_date, d, round(5.0 + (peak - 5.0) * (d / 3650), 4))
        for d in range(1, 3651)
    ]
    conn.executemany(
        "INSERT INTO sovereign_pyg_zero (as_of_date, plazo_days, yield_pct) "
        "VALUES (?, ?, ?)", rows,
    )
    conn.commit()


def test_suspect_flags_only_implausible(db_conn):
    _insert_curve(db_conn, "2026-06-26", peak=11.4)   # normal
    _insert_curve(db_conn, "2023-01-25", peak=17.11)  # anomalous
    flagged = suspect_sovereign_dates(db_conn)
    assert set(flagged) == {"2023-01-25"}
    assert "17" in flagged["2023-01-25"]


def test_surface_excludes_flagged_snapshot(db_conn):
    _insert_curve(db_conn, "2026-06-26", peak=11.4)
    _insert_curve(db_conn, "2023-01-25", peak=17.11)
    surface = build_surface(db_conn)
    assert "2023-01-25" not in surface["dates"]      # excluded from grid
    assert "2026-06-26" in surface["dates"]
    assert [f["date"] for f in surface["flagged"]] == ["2023-01-25"]
    # Color range no longer stretched by the outlier.
    assert surface["z_max"] < 14.0
