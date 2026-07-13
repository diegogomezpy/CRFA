# Spread Calculations

## Overview

For each priced bond the engine computes three trader-facing spreads alongside the YTM, plus a derived richness/cheapness read. All spreads are output in basis points and rounded to one decimal (0.1 bp). They are implemented in `backend/crfa/pricing/spreads.py` and built on the discount curves (`discount.py`) and the YTM solver (`ytm.py`) — everything is on an **effective annual yield (EAY) / Actual/365** basis, consistent with the rest of the [pricing engine](engine.md).

`bond_spreads(...)` is the entry point. It returns a `SpreadResult` with:

| Field | Meaning |
|---|---|
| `g_spread_bps` | YTM minus the sovereign base zero at the maturity tenor |
| `z_spread_bps` | constant spread over the sovereign base that reprices to the **market** dirty price |
| `credit_spread_bps` | the curve's fair credit-spread layer at the maturity tenor |
| `richness_cheapness_bps` | `z_spread_bps − credit_spread_bps` (+ cheap, − rich) |
| `assessment` | `"cheap"` \| `"rich"` \| `"fair"` \| `None` |

**CDAs get no spreads.** When `discount_curve.kind == "cda"`, `bond_spreads` short-circuits and returns all five fields as `None` — CDAs are priced directly off the deposit-rate curve with no sovereign base or credit layer, so YTM is the only output. See the tier table under [When each spread is N/A](#when-each-spread-is-na).

The same extensibility principle from [`engine.md`](engine.md) applies here — new spread metrics should be addable without modifying existing calculations.

## G-Spread

The simplest spread metric: the difference between the instrument's YTM and the sovereign **base** zero rate at the instrument's maturity tenor.

```
g_spread_bps = (ytm_eay − base.zero_rate(maturity_years)) × 10_000
```

`base` is the discount curve's sovereign base curve (`discount_curve.base`), not the full bond curve. Both `ytm_eay` and the zero rate are decimals; the difference is scaled to bps by `_BPS = 10_000`. The zero rate is **linearly interpolated with flat extrapolation** beyond the curve ends (`Curve.zero_rate`), so the G-spread is defined for any tenor — it is never null for a bond.

**USD long end.** For USD bonds the base is the CIP-derived USD sovereign zero to 3 years, extended by the USD **AA** corporate curve as a sovereign proxy beyond 3 years (`discount.py`). The G-spread past 3y is therefore measured against that AA-proxied reference; the same proxy flag applies.

**Sign:** normally positive. It can be negative if the YTM prints below the sovereign base at that tenor (e.g. a rich government-style bond, or the long-end crossover described below).

**When null:** never for a bond (`kind == "bond"`); always `None` for a CDA.

**Units:** basis points.

---

## Z-Spread

The constant spread `z` added to every point of the sovereign **base** zero curve such that the present value of the remaining cash flows equals the observed **market dirty price**:

```
market_dirty = Σ_{t > 0}  CF_t / (1 + base.zero_rate(t) + z)^t        t = (cf.date − settlement).days / 365
```

`base.zero_rate(t)` and `z` are both decimals (EAY); the returned value is `z × 10_000`. Only cash flows strictly after settlement (`t > 0`) are discounted. Like the G-spread, the Z-spread is measured over the sovereign base (`discount_curve.base`) — for USD past 3y that base is the AA-corporate proxy, so the proxy flag applies.

**Solver:** `scipy.optimize.brentq` on `f(z) = PV(z) − market_dirty`, with bounds `_ZS_LOW = −0.9` to `_ZS_HIGH = 1.0` (i.e. −9,000 bps to +10,000 bps), `xtol = 1e-12`, `maxiter = 200`. The lower bound keeps `1 + base + z > 0` for the positive bases in scope.

**Requires a market price.** `z_spread_bps` needs a positive market dirty price. The failure modes raise a bilingual `PricingError`:

| Condition | Error `code` |
|---|---|
| `market_dirty <= 0` | `zspread_invalid_price` |
| No cash flows after settlement | `zspread_no_cashflows` |
| `brentq` raises `ValueError`/`RuntimeError` (no root in bounds, etc.) | `zspread_no_convergence` |

**When no market price is provided** (`market_dirty is None`), `bond_spreads` does **not** call the solver: `z_spread_bps` and `richness_cheapness_bps` are returned as `None` (N/A) with no error. A Z-spread is only meaningful against an observed price.

**Interpretation.** When a market price is present, the Z-spread reflects the total non-sovereign premium embedded in that price — credit risk, liquidity premium, and any issuer-specific factors — spread uniformly over the whole sovereign curve.

**Units:** basis points.

---

## Credit Spread

The curve-implied **fair** spread: the interpolated value of the bond curve's credit-spread layer at the maturity tenor.

```
credit_spread_bps = discount_curve.spread.zero_rate(maturity_years) × 10_000
```

The spread layer is built in `discount.py` (`_spread_curve`) as `corporate_EAY − sovereign_base`, evaluated at the corporate curve's tenor grid and then linearly interpolated (flat-extrapolated) to the maturity tenor. So this is effectively `corporate_zero(maturity) − sovereign_zero(maturity)`, with the small caveat that the difference is interpolated on the corporate grid rather than recomputed point-by-point.

This is exactly the spread layer that the full bond discount curve adds on top of the sovereign base (`decisions.md`: sovereign + credit-spread layer), which is why it is read straight off `discount_curve.spread` rather than re-derived.

**Sign:** normally positive (corporate yields above sovereign). It can go **negative** at long, thinly-extrapolated tenors where the two independently-fit BCP curves cross — see [Negative credit spread](#negative-credit-spread-long-end-crossover).

**When null:** `None` whenever `discount_curve.spread is None`. That is the case for CDAs and for pure treasury/government bonds (`sovereign_discount_curve`, `spread=None`) — the latter still get a G-spread and (with a price) a Z-spread over the sovereign, but no credit spread.

**Units:** basis points.

---

## Richness / Cheapness

When both a Z-spread and a credit spread exist, `richness(...)` compares them:

```
richness_cheapness_bps = z_spread_bps − credit_spread_bps
```

- `|z − credit| < fair_tol` → **fair** (in line with the curve)
- otherwise `z − credit > 0` → **cheap** (the market demands a wider spread than the curve's fair credit spread; the bond yields more than fair)
- otherwise → **rich** (trading tighter than the curve implies)

The tolerance is `_FAIR_TOL_BPS = 1.0` bp; the "fair" band is strict (`abs(rc) < fair_tol_bps`), so a gap of exactly ±1.0 bp reads as cheap/rich, not fair. If either input is `None` (no market price, or a curve with no credit layer), both `richness_cheapness_bps` and `assessment` are `None`.

This read feeds the bilingual explanation prose (`explain.py`, `_ASSESSMENT`): e.g. *"cheap (trading wider than the curve implies)"* / *"barato (cotizando más amplio de lo que implica la curva)"*.

**Spread relationships**

- Fair value, no market price → Z-spread and richness are N/A; the credit spread is the curve-implied premium over sovereign; the G-spread is approximately the credit spread (differing by curve shape / single-point vs whole-curve discounting).
- With a market price → the Z-spread is the total market premium over sovereign; the credit spread is the curve-implied component; their difference is the richness/cheapness measure above.

---

## When each spread is N/A

Which spreads are produced depends on the discount-curve tier the bond was priced on (`discount.py`) and whether a market price was supplied:

| Tier / curve | `kind` | `spread` | G-spread | Credit spread | Z-spread | Richness |
|---|---|---|---|---|---|---|
| Full model (`bond_discount_curve`) | `bond` | present | yes | yes | only with market price | only with market price |
| Treasury (`sovereign_discount_curve`) | `bond` | `None` | yes | **N/A** | only with market price | **N/A** |
| CDA (`cda_discount_curve`) | `cda` | `None` | **N/A** | **N/A** | **N/A** | **N/A** |

In `bond_spreads`: CDAs return all-`None` immediately; the credit spread is `None` when `discount_curve.spread is None`; and the Z-spread and richness are `None` when `market_dirty is None`.

---

## Negative credit spread (long-end crossover)

At long maturities the credit spread can come out **negative** — the corporate curve sitting below the sovereign. This is a data artifact, not a mispricing, and the engine surfaces it rather than clamping it.

When `tier == "FULL_MODEL"` and `credit_spread_bps < 0`, `explain.py` (`_negative_spread_caveat`) appends a bilingual caveat (`code: "negative_credit_spread"`) explaining that at this maturity the rating's corporate curve sits *N* bps below the sovereign, so the credit spread is negative; this is a long-end artifact where the two independently-fit BCP curves cross (the sovereign rises steeply while the corporate NSS curve flattens), and **the curves are used as published, not re-fitted**.

Consequences to keep in mind:

- The G-spread can likewise print below zero at those tenors, since both are measured against the same sovereign base.
- The negative credit spread flows into richness/cheapness unchanged (`z − credit`), so a bond can read as "cheap" partly because the fair credit spread it is compared against is negative. The caveat is what tells the trader why.

---

## Explanation output

The spreads are consumed by the deterministic bilingual explanation generator (`explain.py`, [engine.md](engine.md)), which selects wording by tier:

- **`FULL_MODEL`** — names both curves and reports the credit spread and G-spread; with a market price it adds the Z-spread, the richness/cheapness assessment, and the signed `z − credit` gap.
- **`TREASURY`** — reports the G-spread over the sovereign (and, with a market price, the Z-spread); no credit-spread layer.
- **`CDA`** — states explicitly that spread metrics do not apply.

Caveats appended alongside the spreads include curve **staleness** (older than `STALENESS_THRESHOLD_DAYS = 45`), the **USD >3y sovereign proxy** note, and the **negative credit spread** note above.

---

## Future Spread Metrics

The following are not implemented in Phase 1 but the architecture should accommodate them:

- **OAS (Option-Adjusted Spread):** relevant if callable bonds are added to scope. Requires a rate model to simulate the call option value.
- **ASW (Asset Swap Spread):** spread over the floating rate curve, relevant if interest rate swap data becomes available.
- **I-Spread:** spread over the interpolated sovereign par yield curve rather than the zero curve.
