"""Unit tests for credit spread curves (no network)."""

from crfa.viz import credit_spreads as cs


def _seed_sovereign(conn, currency, as_of, rate_pct, max_day=3650):
    table = cs.SOV_TABLE[currency]
    conn.executemany(
        f"INSERT INTO {table} (as_of_date, plazo_days, yield_pct) VALUES (?,?,?)",
        [(as_of, d, rate_pct) for d in range(1, max_day + 1)])
    conn.commit()


def _seed_corporate(conn, as_of, currency, rate_by_rating, tenors=(1.0, 2.0, 3.0)):
    conn.executemany(
        "INSERT INTO corporate_curves "
        "(as_of_date, currency, rating, tenor_years, zero_rate_pct) VALUES (?,?,?,?,?)",
        [(as_of, currency, rt, t, rate) for rt, rate in rate_by_rating.items()
         for t in tenors])
    conn.commit()


def test_spread_equals_corp_minus_sovereign_in_bps(db_conn):
    _seed_sovereign(db_conn, "PYG", "2026-01-01", 5.0)
    _seed_corporate(db_conn, "2026-01-05", "PYG",
                    {"AAA": 6.0, "AA": 6.5, "A": 7.0, "BBB": 8.0})
    d = cs.build_credit_spreads(db_conn, "PYG")
    assert d["as_of"] == "2026-01-05" and d["sovereign_as_of"] == "2026-01-01"
    # Flat 5% sovereign -> spread = (corp - 5) * 100 bps at every tenor.
    assert d["ratings"]["AAA"]["spread_bps"] == [100.0, 100.0, 100.0]
    assert d["ratings"]["BBB"]["spread_bps"] == [300.0, 300.0, 300.0]


def test_hierarchy_preserved(db_conn):
    _seed_sovereign(db_conn, "PYG", "2026-01-01", 5.0)
    _seed_corporate(db_conn, "2026-01-05", "PYG",
                    {"AAA": 6.0, "AA": 6.5, "A": 7.0, "BBB": 8.0})
    d = cs.build_credit_spreads(db_conn, "PYG")
    at3 = {rt: dict(zip(s["tenor_years"], s["spread_bps"]))[3.0]
           for rt, s in d["ratings"].items()}
    assert at3["AAA"] < at3["AA"] < at3["A"] < at3["BBB"]


def test_tenor_beyond_sovereign_coverage_is_none(db_conn):
    # USD-style: sovereign only to 3y; a 5y corporate tenor has no benchmark.
    _seed_sovereign(db_conn, "USD", "2026-01-01", 3.0, max_day=1095)
    _seed_corporate(db_conn, "2026-01-05", "USD", {"AA": 5.0},
                    tenors=(1.0, 3.0, 5.0, 10.0))
    d = cs.build_credit_spreads(db_conn, "USD")
    s = dict(zip(d["ratings"]["AA"]["tenor_years"], d["ratings"]["AA"]["spread_bps"]))
    assert s[1.0] == 200.0 and s[3.0] == 200.0
    assert s[5.0] is None and s[10.0] is None
    assert d["max_benchmark_years"] == 3.0 and "≤3y" in d["notes"]


def test_no_sovereign_in_window_yields_no_spread(db_conn):
    _seed_sovereign(db_conn, "PYG", "2026-01-01", 5.0)
    _seed_corporate(db_conn, "2026-06-01", "PYG", {"AAA": 6.0})  # ~151d away > window
    d = cs.build_credit_spreads(db_conn, "PYG")
    assert d["ratings"] == {} and "sovereign" in d["notes"]


def test_surface_excludes_unaligned_periods(db_conn):
    _seed_sovereign(db_conn, "PYG", "2026-01-01", 5.0)
    _seed_corporate(db_conn, "2026-01-05", "PYG", {"A": 7.0})   # aligned
    _seed_corporate(db_conn, "2026-06-05", "PYG", {"A": 7.5})   # no sovereign in range
    surf = cs.build_credit_spread_surface(db_conn, "PYG", "A")
    assert surf["dates"] == ["2026-01-05"]
    assert [e["date"] for e in surf["excluded"]] == ["2026-06-05"]
    assert surf["z"][0] == [200.0, 200.0, 200.0]


def test_surface_empty_for_absent_rating(db_conn):
    _seed_sovereign(db_conn, "PYG", "2026-01-01", 5.0)
    _seed_corporate(db_conn, "2026-01-05", "PYG", {"AAA": 6.0})
    surf = cs.build_credit_spread_surface(db_conn, "PYG", "BBB")  # not seeded
    assert surf["dates"] == [] and surf["z"] == []
