"""Unit tests for the bilingual explanation generator."""

from datetime import date

from crfa.pricing.explain import build_explanation
from crfa.pricing.spreads import SpreadResult

_FAIR = SpreadResult(g_spread_bps=670.2, z_spread_bps=None, credit_spread_bps=671.4,
                     richness_cheapness_bps=None, assessment=None)
_CHEAP = SpreadResult(g_spread_bps=966.4, z_spread_bps=967.3, credit_spread_bps=671.4,
                      richness_cheapness_bps=295.9, assessment="cheap")

# Word fragments that must never leak across languages (acronyms/spread are shared).
_EN_ONLY = ["curve", "sovereign", "yield", "maturity", "priced", "quoted",
            "threshold", "beyond"]
_ES_ONLY = ["curva", "soberan", "rendimiento", "vencimiento", "cotizad", "crédito",
            "advertencia", "umbral", "días"]


def _assert_no_cross_language(en: str, es: str):
    low_en, low_es = en.lower(), es.lower()
    assert not [w for w in _ES_ONLY if w in low_en], f"Spanish leaked into EN: {en}"
    assert not [w for w in _EN_ONLY if w in low_es], f"English leaked into ES: {es}"


def test_full_model_fair_value_both_languages():
    r = build_explanation(
        tier="FULL_MODEL", currency="PYG", rating="BBB",
        ytm_eay=0.13102, ytm_nominal=0.12699,
        as_of_dates={"sovereign": "2026-06-26", "corporate": "2026-06-01"},
        valuation_date=date(2026, 6, 30), spreads=_FAIR, has_market_price=False)

    assert r.pricing_method == "FULL_MODEL" and r.confidence == "HIGH"
    # EN mentions curves, as-of dates, fair-value yield, credit + G spread; no Z.
    assert "BCP PYG sovereign zero curve" in r.explanation_en
    assert "26/06/2026" in r.explanation_en and "13.10% EAY" in r.explanation_en
    assert "credit spread is 671 bps" in r.explanation_en and "G-spread is 670" in r.explanation_en
    assert "Z-spread" not in r.explanation_en
    # ES parallels.
    assert "curva cupón cero soberana PYG del BCP" in r.explanation_es
    assert "13.10% TEA" in r.explanation_es and "671 pb" in r.explanation_es
    assert len(r.curves_used) == 2
    assert r.curves_used[1]["as_of_date"] == "2026-06-01"
    _assert_no_cross_language(r.explanation_en, r.explanation_es)


def test_full_model_market_price_richness_translated():
    r = build_explanation(
        tier="FULL_MODEL", currency="PYG", rating="BBB",
        ytm_eay=0.16064, ytm_nominal=0.155,
        as_of_dates={"sovereign": "2026-06-26", "corporate": "2026-06-01"},
        valuation_date=date(2026, 6, 30), spreads=_CHEAP, has_market_price=True)

    assert "Z-spread of 967 bps is cheap" in r.explanation_en
    assert "(+296 bps)" in r.explanation_en
    assert "Z-spread de 967 pb está barato" in r.explanation_es
    assert "(+296 pb)" in r.explanation_es
    assert "cheap" not in r.explanation_es          # assessment translated
    _assert_no_cross_language(r.explanation_en, r.explanation_es)


def test_cda_tier():
    r = build_explanation(
        tier="CDA", currency="PYG", institution_type="banco",
        ytm_eay=0.095, ytm_nominal=0.093,
        as_of_dates={"cda": "2026-06-01"}, valuation_date=date(2026, 6, 20))

    assert r.pricing_method == "CDA"
    assert "BCP PYG bank CDA deposit-rate curve" in r.explanation_en
    assert "Spread metrics do not apply" in r.explanation_en
    assert "curva de tasas de CDA de bancos PYG del BCP" in r.explanation_es
    assert "no aplican" in r.explanation_es
    assert len(r.curves_used) == 1
    _assert_no_cross_language(r.explanation_en, r.explanation_es)


def test_staleness_caveat_appears_when_old():
    r = build_explanation(
        tier="FULL_MODEL", currency="PYG", rating="A",
        ytm_eay=0.12, ytm_nominal=0.117,
        as_of_dates={"sovereign": "2026-06-26", "corporate": "2026-05-01"},
        valuation_date=date(2026, 7, 6), spreads=_FAIR, has_market_price=False)
    # Corporate is 66 days old (>45); sovereign is 10 days old (fresh).
    codes = [c["code"] for c in r.caveats]
    assert "stale_corporate" in codes and "stale_sovereign" not in codes
    assert "66 days old" in r.explanation_en and "66 días" in r.explanation_es
    _assert_no_cross_language(r.explanation_en, r.explanation_es)


def test_no_staleness_when_fresh():
    r = build_explanation(
        tier="FULL_MODEL", currency="PYG", rating="A",
        ytm_eay=0.12, ytm_nominal=0.117,
        as_of_dates={"sovereign": "2026-06-26", "corporate": "2026-06-01"},
        valuation_date=date(2026, 6, 30), spreads=_FAIR, has_market_price=False)
    assert r.caveats == []


def test_usd_proxy_caveat_and_curve():
    r = build_explanation(
        tier="FULL_MODEL", currency="USD", rating="A",
        ytm_eay=0.09, ytm_nominal=0.088,
        as_of_dates={"sovereign": "2026-06-26", "corporate": "2026-06-01",
                     "proxy": "2026-06-01"},
        valuation_date=date(2026, 6, 30), spreads=_FAIR, has_market_price=False,
        proxy_applies=True)

    codes = [c["code"] for c in r.caveats]
    assert "usd_sovereign_proxy" in codes
    assert "USD AA corporate curve proxies the sovereign" in r.explanation_en
    assert "curva corporativa USD AA actúa como proxy soberano" in r.explanation_es
    # The AA proxy curve is listed among the sources.
    assert any("sovereign proxy >3y" in c["name"] for c in r.curves_used)
    assert len(r.curves_used) == 3
    _assert_no_cross_language(r.explanation_en, r.explanation_es)


def test_negative_credit_spread_caveat():
    neg = SpreadResult(g_spread_bps=50.0, z_spread_bps=None, credit_spread_bps=-87.0,
                       richness_cheapness_bps=None, assessment=None)
    r = build_explanation(
        tier="FULL_MODEL", currency="PYG", rating="AAA",
        ytm_eay=0.105, ytm_nominal=0.103,
        as_of_dates={"sovereign": "2026-06-26", "corporate": "2026-06-01"},
        valuation_date=date(2026, 6, 30), spreads=neg, has_market_price=False)
    codes = [c["code"] for c in r.caveats]
    assert "negative_credit_spread" in codes
    assert "87 bps below the sovereign" in r.explanation_en
    assert "87 pb por debajo de la soberana" in r.explanation_es


def test_no_negative_caveat_when_positive():
    r = build_explanation(
        tier="FULL_MODEL", currency="PYG", rating="BBB",
        ytm_eay=0.13, ytm_nominal=0.127,
        as_of_dates={"sovereign": "2026-06-26", "corporate": "2026-06-01"},
        valuation_date=date(2026, 6, 30), spreads=_FAIR, has_market_price=False)
    assert "negative_credit_spread" not in [c["code"] for c in r.caveats]


def test_unknown_tier_raises():
    try:
        build_explanation(tier="MATRIX", currency="PYG", ytm_eay=0.1,
                          ytm_nominal=0.1, as_of_dates={}, valuation_date=date.today())
        assert False
    except ValueError:
        pass
