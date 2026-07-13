"""Bilingual explanation text generator (build_order.md Step 12).

Deterministic English/Spanish prose describing how a yield was derived — a
template engine, **not** an LLM, so output is auditable and reproducible
(decisions.md). Three Phase 1 pricing tiers:

* ``FULL_MODEL`` — bonds priced on the sovereign + corporate credit-spread curve.
* ``TREASURY``   — government bonds priced on the pure sovereign curve (no spread).
* ``CDA``        — priced directly off the deposit-rate curve (no spreads).

The prose always names the curves used with their as-of dates and the pricing
tier, and appends material caveats: a **staleness** warning when a curve is older
than the 45-day threshold, and the **USD proxy** note when a USD bond's maturity
runs past the 3-year sovereign coverage. Every string is emitted in both
languages — there are no untranslated fragments in either output.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

from crfa import config
from crfa.pricing.spreads import SpreadResult

_STALE_DAYS = config.STALENESS_THRESHOLD_DAYS
_SRC = config.SOURCE_URLS
_SOURCE_SOVEREIGN = _SRC["sovereign_pyg_zero"]   # USD sovereign is derived from it
_SOURCE_CORPORATE = _SRC["corporate"]
_SOURCE_CDA = _SRC["cda"]

_TIER_LABEL = {
    "FULL_MODEL": ("full model", "modelo completo"),
    "TREASURY": ("sovereign curve", "curva soberana"),
    "CDA": ("CDA deposit-rate curve", "curva de tasas de CDA"),
}
_ASSESSMENT = {
    "cheap": ("cheap (trading wider than the curve implies)",
              "barato (cotizando más amplio de lo que implica la curva)"),
    "rich": ("rich (trading tighter than the curve implies)",
             "caro (cotizando más ajustado de lo que implica la curva)"),
    "fair": ("in line with the curve", "en línea con la curva"),
}
_INSTITUTION = {"banco": ("bank", "de bancos"),
                "financiera": ("finance company", "de financieras")}


@dataclass(frozen=True)
class ExplanationResult:
    pricing_method: str                       # "FULL_MODEL" | "CDA"
    confidence: str                           # "HIGH"
    explanation_en: str
    explanation_es: str
    curves_used: list[dict] = field(default_factory=list)   # {name, as_of_date}
    caveats: list[dict] = field(default_factory=list)        # {code, en, es}


# --- formatting helpers ------------------------------------------------------

def _ddmmyyyy(iso: str) -> str:
    y, m, d = iso.split("-")
    return f"{d}/{m}/{y}"


def _pct(x: float) -> str:
    return f"{x * 100:.2f}"


def _bps(x: float, signed: bool = False) -> str:
    return f"{x:+.0f}" if signed else f"{x:.0f}"


def _sovereign_name(currency: str) -> tuple[str, str]:
    if currency == "PYG":
        return ("BCP PYG sovereign zero curve",
                "curva cupón cero soberana PYG del BCP")
    return ("CIP-derived USD sovereign zero curve",
            "curva cupón cero soberana USD derivada por CIP")


def _corporate_name(currency: str, rating: str) -> tuple[str, str]:
    return (f"Superintendency {currency} {rating} corporate NSS curve",
            f"curva corporativa NSS {rating} {currency} de la Superintendencia")


def _cda_name(currency: str, institution_type: str) -> tuple[str, str]:
    inst_en, inst_es = _INSTITUTION[institution_type]
    return (f"BCP {currency} {inst_en} CDA deposit-rate curve",
            f"curva de tasas de CDA {inst_es} {currency} del BCP")


# --- caveats -----------------------------------------------------------------

def _staleness_caveats(as_of_dates: dict, names: dict, valuation_date: date) -> list[dict]:
    caveats = []
    for role, iso in as_of_dates.items():
        if role not in names or not iso:
            continue
        age = (valuation_date - date.fromisoformat(iso)).days
        if age > _STALE_DAYS:
            en, es = names[role]
            caveats.append({
                "code": f"stale_{role}",
                "en": (f"Caveat: the {en} is {age} days old (as of "
                       f"{_ddmmyyyy(iso)}), beyond the {_STALE_DAYS}-day freshness "
                       f"threshold."),
                "es": (f"Advertencia: la {es} tiene {age} días de antigüedad (al "
                       f"{_ddmmyyyy(iso)}), más allá del umbral de frescura de "
                       f"{_STALE_DAYS} días."),
            })
    return caveats


def _negative_spread_caveat(rating: str, credit_bps: float) -> dict:
    gap = abs(credit_bps)
    return {
        "code": "negative_credit_spread",
        "en": (f"Caveat: at this maturity the {rating} corporate curve sits {gap:.0f} "
               f"bps below the sovereign, so the credit spread is negative. This is a "
               f"long-end artifact where the two independently-fit BCP curves cross "
               f"(the sovereign rises steeply while the corporate NSS curve flattens); "
               f"the curves are used as published, not re-fitted."),
        "es": (f"Advertencia: a este plazo la curva corporativa {rating} está {gap:.0f} "
               f"pb por debajo de la soberana, por lo que el spread de crédito es "
               f"negativo. Es un artefacto del tramo largo donde las dos curvas del BCP "
               f"—ajustadas de forma independiente— se cruzan (la soberana sube y la "
               f"corporativa NSS se aplana); las curvas se usan como se publican, sin "
               f"reajustar."),
    }


def _proxy_caveat() -> dict:
    return {
        "code": "usd_sovereign_proxy",
        "en": ("Caveat: beyond 3 years the USD sovereign curve is unavailable, so "
               "the USD AA corporate curve proxies the sovereign at this bond's "
               "longer tenors."),
        "es": ("Advertencia: más allá de 3 años la curva soberana USD no está "
               "disponible, por lo que la curva corporativa USD AA actúa como proxy "
               "soberano en los plazos más largos de este bono."),
    }


# --- tier builders -----------------------------------------------------------

def _bond_explanation(currency, rating, ytm_eay, ytm_nominal, as_of_dates,
                      spreads: SpreadResult, has_market_price) -> tuple[str, str]:
    sov_en, sov_es = _sovereign_name(currency)
    corp_en, corp_es = _corporate_name(currency, rating)
    sov_d = _ddmmyyyy(as_of_dates["sovereign"])
    corp_d = _ddmmyyyy(as_of_dates["corporate"])
    tier_en, tier_es = _TIER_LABEL["FULL_MODEL"]
    ey, ny = _pct(ytm_eay), _pct(ytm_nominal)
    credit = _bps(spreads.credit_spread_bps)
    g = _bps(spreads.g_spread_bps)

    method_en = (f"Priced with the {tier_en}: the {sov_en} (as of {sov_d}) plus the "
                 f"{corp_en} (as of {corp_d}).")
    method_es = (f"Cotizado con el {tier_es}: la {sov_es} (al {sov_d}) más la "
                 f"{corp_es} (al {corp_d}).")

    if has_market_price and spreads.z_spread_bps is not None:
        assess_en, assess_es = _ASSESSMENT[spreads.assessment]
        z = _bps(spreads.z_spread_bps)
        rc = _bps(spreads.richness_cheapness_bps, signed=True)
        yield_en = (f"At the quoted price the yield to maturity is {ey}% EAY "
                    f"({ny}% nominal).")
        yield_es = (f"Al precio cotizado el rendimiento al vencimiento es {ey}% TEA "
                    f"({ny}% nominal).")
        spread_en = (f"Its Z-spread of {z} bps is {assess_en} relative to the curve's "
                     f"{credit} bps credit spread ({rc} bps); the G-spread is {g} bps.")
        spread_es = (f"Su Z-spread de {z} pb está {assess_es} respecto al spread de "
                     f"crédito de la curva de {credit} pb ({rc} pb); el G-spread es "
                     f"{g} pb.")
    else:
        yield_en = (f"The fair-value yield to maturity is {ey}% EAY ({ny}% nominal).")
        yield_es = (f"El rendimiento al vencimiento de valor razonable es {ey}% TEA "
                    f"({ny}% nominal).")
        spread_en = f"The credit spread is {credit} bps and the G-spread is {g} bps."
        spread_es = f"El spread de crédito es {credit} pb y el G-spread es {g} pb."

    return (f"{method_en} {yield_en} {spread_en}",
            f"{method_es} {yield_es} {spread_es}")


def _treasury_explanation(currency, ytm_eay, ytm_nominal, as_of_dates,
                          spreads: SpreadResult, has_market_price) -> tuple[str, str]:
    sov_en, sov_es = _sovereign_name(currency)
    sov_d = _ddmmyyyy(as_of_dates["sovereign"])
    ey, ny = _pct(ytm_eay), _pct(ytm_nominal)
    g = _bps(spreads.g_spread_bps)

    method_en = (f"Priced as a government bond directly off the {sov_en} (as of "
                 f"{sov_d}); no credit-spread layer is applied.")
    method_es = (f"Cotizado como bono de gobierno directamente sobre la {sov_es} (al "
                 f"{sov_d}); no se aplica capa de spread de crédito.")
    if has_market_price and spreads.z_spread_bps is not None:
        z = _bps(spreads.z_spread_bps)
        yield_en = (f"At the quoted price the yield to maturity is {ey}% EAY "
                    f"({ny}% nominal), a Z-spread of {z} bps over the sovereign "
                    f"(G-spread {g} bps).")
        yield_es = (f"Al precio cotizado el rendimiento al vencimiento es {ey}% TEA "
                    f"({ny}% nominal), un Z-spread de {z} pb sobre la soberana "
                    f"(G-spread {g} pb).")
    else:
        yield_en = (f"The fair-value yield to maturity is {ey}% EAY ({ny}% nominal); "
                    f"the G-spread over the sovereign is {g} bps.")
        yield_es = (f"El rendimiento al vencimiento de valor razonable es {ey}% TEA "
                    f"({ny}% nominal); el G-spread sobre la soberana es {g} pb.")
    return f"{method_en} {yield_en}", f"{method_es} {yield_es}"


def _cda_explanation(currency, institution_type, ytm_eay, ytm_nominal,
                     as_of_dates) -> tuple[str, str]:
    cda_en, cda_es = _cda_name(currency, institution_type)
    cda_d = _ddmmyyyy(as_of_dates["cda"])
    ey, ny = _pct(ytm_eay), _pct(ytm_nominal)
    en = (f"Priced directly off the {cda_en} (as of {cda_d}). The yield to maturity "
          f"is {ey}% EAY ({ny}% nominal). Spread metrics do not apply to CDAs, which "
          f"are priced off the deposit curve rather than the sovereign and credit "
          f"curves.")
    es = (f"Cotizado directamente con la {cda_es} (al {cda_d}). El rendimiento al "
          f"vencimiento es {ey}% TEA ({ny}% nominal). Las métricas de spread no aplican "
          f"a los CDA, que se cotizan con la curva de depósitos y no con las curvas "
          f"soberana y de crédito.")
    return en, es


# --- public API --------------------------------------------------------------

def build_explanation(*, tier: str, currency: str, ytm_eay: float, ytm_nominal: float,
                      as_of_dates: dict, valuation_date: date,
                      rating: str | None = None, institution_type: str | None = None,
                      spreads: SpreadResult | None = None,
                      has_market_price: bool = False,
                      proxy_applies: bool = False) -> ExplanationResult:
    """Assemble the bilingual explanation, curves-used list, and caveats."""
    if tier == "FULL_MODEL":
        names = {"sovereign": _sovereign_name(currency),
                 "corporate": _corporate_name(currency, rating)}
        body_en, body_es = _bond_explanation(currency, rating, ytm_eay, ytm_nominal,
                                             as_of_dates, spreads, has_market_price)
        curves_used = [
            {"name": names["sovereign"][0], "as_of_date": as_of_dates["sovereign"],
             "source_url": _SOURCE_SOVEREIGN},
            {"name": names["corporate"][0], "as_of_date": as_of_dates["corporate"],
             "source_url": _SOURCE_CORPORATE},
        ]
        if proxy_applies and as_of_dates.get("proxy"):
            aa_en, _ = _corporate_name(currency, "AA")
            curves_used.append({"name": f"{aa_en} (sovereign proxy >3y)",
                                "as_of_date": as_of_dates["proxy"],
                                "source_url": _SOURCE_CORPORATE})
    elif tier == "TREASURY":
        names = {"sovereign": _sovereign_name(currency)}
        body_en, body_es = _treasury_explanation(currency, ytm_eay, ytm_nominal,
                                                 as_of_dates, spreads, has_market_price)
        curves_used = [
            {"name": names["sovereign"][0], "as_of_date": as_of_dates["sovereign"],
             "source_url": _SOURCE_SOVEREIGN}]
        if proxy_applies and as_of_dates.get("proxy"):
            aa_en, _ = _corporate_name(currency, "AA")
            curves_used.append({"name": f"{aa_en} (sovereign proxy >3y)",
                                "as_of_date": as_of_dates["proxy"],
                                "source_url": _SOURCE_CORPORATE})
    elif tier == "CDA":
        names = {"cda": _cda_name(currency, institution_type)}
        body_en, body_es = _cda_explanation(currency, institution_type, ytm_eay,
                                            ytm_nominal, as_of_dates)
        curves_used = [{"name": names["cda"][0], "as_of_date": as_of_dates["cda"],
                        "source_url": _SOURCE_CDA}]
    else:
        raise ValueError(f"unknown pricing tier {tier!r}")

    caveats = _staleness_caveats(as_of_dates, names, valuation_date)
    if proxy_applies:
        caveats.append(_proxy_caveat())
    if (tier == "FULL_MODEL" and spreads is not None
            and spreads.credit_spread_bps is not None and spreads.credit_spread_bps < 0):
        caveats.append(_negative_spread_caveat(rating, spreads.credit_spread_bps))

    explanation_en = " ".join([body_en, *(c["en"] for c in caveats)])
    explanation_es = " ".join([body_es, *(c["es"] for c in caveats)])

    return ExplanationResult(
        pricing_method=tier, confidence="HIGH",
        explanation_en=explanation_en, explanation_es=explanation_es,
        curves_used=curves_used, caveats=caveats)
