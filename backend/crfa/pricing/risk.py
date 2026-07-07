"""Rate-risk analytics on top of the YTM and curves.

* Duration (Macaulay + modified), convexity and DV01 — all on the same
  Actual/365 EAY basis as the YTM solver.
* Per-cash-flow present-value attribution (each flow's PV and its weight in the
  price — the same weights that define Macaulay duration).
* A price/yield profile (price at a range of parallel yield shifts) plus the
  modified-duration tangent, so convexity shows up as the gap between the curved
  actual price and the straight-line approximation.
* Par yields derived from the zero curve — the coupon-bond-equivalent of the zero
  curve, the apples-to-apples reference for a bond's YTM.
"""

from __future__ import annotations

from datetime import date

from crfa.pricing.cashflows import CashFlow
from crfa.pricing.discount import Curve

_DAYS = 365.0


def _future(cashflows: list[CashFlow], settlement: date) -> list[tuple[float, CashFlow]]:
    return [((cf.date - settlement).days / _DAYS, cf) for cf in cashflows
            if (cf.date - settlement).days > 0]


def cashflow_attribution(cashflows: list[CashFlow], settlement: date, ytm_eay: float,
                         scale: float) -> list[dict]:
    """Per-cash-flow PV breakdown (amounts/PV per 100 of face; weight in price)."""
    rows = [(t, cf, (1 + ytm_eay) ** (-t), cf.amount * (1 + ytm_eay) ** (-t))
            for t, cf in _future(cashflows, settlement)]
    total = sum(pv for *_, pv in rows) or 1.0
    return [{
        "date": cf.date.isoformat(), "years": round(t, 4), "kind": cf.kind,
        "amount": round(cf.amount / scale, 4),
        "discount_factor": round(df, 6),
        "present_value": round(pv / scale, 4),
        "weight_pct": round(pv / total * 100, 3),
    } for (t, cf, df, pv) in rows]


def risk_metrics(cashflows: list[CashFlow], settlement: date, ytm_eay: float,
                 dirty_per_100: float) -> dict:
    """Macaulay/modified duration (years), convexity, and DV01 per 100 of face."""
    pvs = [(t, cf.amount * (1 + ytm_eay) ** (-t)) for t, cf in _future(cashflows, settlement)]
    total = sum(pv for _, pv in pvs)
    if total <= 0:
        return {"macaulay_duration": 0.0, "modified_duration": 0.0,
                "convexity": 0.0, "dv01_per_100": 0.0}
    mac = sum(t * pv for t, pv in pvs) / total
    mod = mac / (1 + ytm_eay)
    convexity = sum(t * (t + 1) * pv for t, pv in pvs) / (total * (1 + ytm_eay) ** 2)
    dv01 = mod * dirty_per_100 * 1e-4          # price change per 1bp, per 100 face
    return {"macaulay_duration": round(mac, 4), "modified_duration": round(mod, 4),
            "convexity": round(convexity, 4), "dv01_per_100": round(dv01, 5)}


def price_yield_profile(cashflows: list[CashFlow], settlement: date, ytm_eay: float,
                        dirty_per_100: float, scale: float, modified_duration: float,
                        *, span_bps: int = 300, step_bps: int = 25) -> list[dict]:
    """Dirty price (per 100) across parallel yield shifts, with the linear
    modified-duration approximation alongside so convexity is the visible gap."""
    fut = _future(cashflows, settlement)
    out = []
    for d in range(-span_bps, span_bps + 1, step_bps):
        y = ytm_eay + d * 1e-4
        if y <= -0.99:
            continue
        price = sum(cf.amount * (1 + y) ** (-t) for t, cf in fut) / scale
        linear = dirty_per_100 * (1 - modified_duration * (d * 1e-4))
        out.append({"yield_pct": round(y * 100, 3),
                    "price_per_100": round(price, 4),
                    "duration_line_per_100": round(linear, 4)})
    return out


def par_yield_eay(base_curve: Curve, tenor_years: float, periods_per_year: float) -> float:
    """Par coupon yield at ``tenor_years`` from the zero curve, expressed in EAY.

    Par rate c solves 100 = Σ (c/f)·DF(kᵢ) + DF(T) on the zero curve; returned as
    the effective annual yield of that par bond so it plots against the EAY axis.
    """
    f = periods_per_year
    n = max(1, round(tenor_years * f))
    dfs = [base_curve.discount_factor(k / f) for k in range(1, n + 1)]
    annuity = sum(dfs)
    if annuity <= 0 or dfs[-1] <= 0:
        return base_curve.zero_rate(tenor_years)
    c = f * (1 - dfs[-1]) / annuity            # nominal par coupon (compounded f/yr)
    return (1 + c / f) ** f - 1                # -> effective annual
