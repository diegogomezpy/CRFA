"""Unit tests for corporate NSS curve parsing/validation (no network)."""

import json

from crfa.ingestion import corporate


def test_parse_period():
    assert corporate.parse_period("may/26") == "2026-05-01"
    assert corporate.parse_period("ene/25") == "2025-01-01"
    assert corporate.parse_period("dic/2024") == "2024-12-01"
    assert corporate.parse_period("garbage") is None


def _fake_chart(ratings, tenors, base, step):
    """Build a minimal Oracle DV executeQuery chart response."""
    keys = ["Plazoaos", "CalificacindeRiesgo", *ratings, "DM!MEASURE_DIMENSION",
            "Tasa cupon cero", "Tasacuponcero"]
    edges = [{"ed": [{"ln": "Plazo (años)", "s": [{"a": str(t)} for t in tenors]}]}]
    # data[tenor][rating] = {"r": rate_decimal}; rate rises with rating index.
    data = [[{"r": f"{(base + step * ri + 0.001 * ti):.6f}"} for ri in range(len(ratings))]
            for ti in range(len(tenors))]
    return json.dumps([{"report": {"views": {"v": {"dm": {
        "keys": keys, "edges": edges, "data": data}}}}}])


def test_parse_chart_response():
    body = _fake_chart(["AAA", "AA", "A"], [0.5, 0.75, 1.0], base=0.08, step=0.01)
    curve = corporate.parse_chart_response(body)
    assert set(curve) == {"AAA", "AA", "A"}
    assert curve["AAA"][0.5] == 8.0
    assert curve["AA"][0.5] == 9.0        # +1pp per rating step
    assert round(curve["A"][1.0], 3) == round((0.08 + 0.02 + 0.002) * 100, 3)
    assert corporate.parse_chart_response("not json") is None


def test_classify_currency():
    pyg = corporate.parse_chart_response(_fake_chart(["AAA", "AA"], [0.5, 5.0], 0.09, 0.01))
    usd = corporate.parse_chart_response(_fake_chart(["AAA", "AA"], [0.5, 5.0], 0.05, 0.01))
    assert corporate.classify_currency(pyg) == "PYG"
    assert corporate.classify_currency(usd) == "USD"


def _valid_curve(ratings=("AAA", "AA", "A", "BBB"), base=8.0):
    tenors = [round(0.5 + 0.25 * i, 2) for i in range(39)]  # 39 tenors 0.5..10
    return {r: {t: base + 1.5 * ri + 0.05 * ti for ti, t in enumerate(tenors)}
            for ri, r in enumerate(ratings)}


def test_validate_accepts_good_curve():
    ok, reason, note = corporate.validate(_valid_curve(), "PYG")
    assert ok, reason
    assert note is None


def test_validate_rejects_wrong_tenor_count():
    curve = _valid_curve()
    curve["AAA"].pop(0.5)  # 38 tenors
    ok, reason, _ = corporate.validate(curve, "PYG")
    assert not ok and "tenors" in reason


def test_validate_rejects_hierarchy_violation():
    curve = _valid_curve()
    # Make AA dip below AAA everywhere -> hierarchy broken.
    curve["AA"] = {t: v - 5 for t, v in curve["AA"].items()}
    ok, reason, _ = corporate.validate(curve, "PYG")
    assert not ok and "hierarchy" in reason


def test_validate_usd_missing_aaa_notes():
    curve = _valid_curve(ratings=("AA", "A", "BBB"), base=6.0)
    ok, reason, note = corporate.validate(curve, "USD")
    assert ok and note and "AAA" in note
