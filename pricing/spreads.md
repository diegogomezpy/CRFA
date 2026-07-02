# Spread Calculations

## Overview

For each RFQ the engine computes three spread metrics alongside the YTM. All spreads are output in basis points. The same extensibility principle from `engine.md` applies here — new spread metrics should be addable without modifying existing calculations.

## G-Spread

The simplest spread metric. The difference between the instrument's YTM and the sovereign zero rate at the instrument's maturity tenor.

```
G_spread = YTM - sovereign_zero(maturity_years)
```

Where `sovereign_zero(maturity_years)` is linearly interpolated from the sovereign zero curve at the exact maturity tenor.

**Units:** Basis points (multiply decimal difference by 10,000).
**When unavailable:** If the maturity tenor exceeds the sovereign curve coverage, return NULL and display as N/A in the UI.

---

## Z-Spread

The constant spread `z` added to the entire sovereign zero curve such that the present value of all discounted cash flows equals the dirty price:

```
Dirty_Price = Σ [ CF_t / (1 + (r_sovereign(t) + z) / 100)^((t - settlement) / 365) ]
```

Where `r_sovereign(t)` is the sovereign zero rate in percentage at tenor `t`, interpolated from the curve.

**Solver:** `scipy.optimize.brentq` with bounds `[-0.05, 2.0]` (i.e. -500bps to +20,000bps).

**When no market price is provided:** Z-spread cannot be computed without an observed market price. Return NULL and display as N/A in the UI with tooltip:
- English: *"Z-spread requires a market price input."*
- Spanish: *"El Z-spread requiere un precio de mercado."*

**When a market price is provided:** Z-spread reflects the total non-sovereign premium embedded in the market price — credit risk, liquidity premium, and any issuer-specific factors.

**Units:** Basis points.

---

## Credit Spread

The spread attributable specifically to the credit rating layer. Computed directly from the curves without a solver.

```
Credit_spread = corporate_curve(maturity_years) - sovereign_zero(maturity_years)
```

Where both rates are linearly interpolated at the instrument's maturity tenor.

**Units:** Basis points.
**Always available** as long as a corporate curve exists for the instrument's rating and currency. (In Phase 2, when Matrix pricing is added for sub-BBB/unrated instruments, credit spread will be computed from the matrix cell value and flagged accordingly.)

---

## Relationship Between Spreads

For a bond priced at fair value (no market price provided):
- Z-spread = N/A
- Credit spread = the curve-implied premium over sovereign
- G-spread ≈ credit spread (small difference due to curve shape)

For a bond where a market price is provided:
- Z-spread reflects total market premium over sovereign
- Credit spread reflects the curve-implied component of that premium
- Z-spread minus credit spread gives an approximate measure of richness/cheapness — positive means cheap (bond trading wider than the curve implies), negative means rich (bond trading tighter)

This relationship is the foundation of the Phase 2 richness/cheapness monitor.

---

## Future Spread Metrics

The following are not implemented in Phase 1 but the architecture should accommodate them:

- **OAS (Option-Adjusted Spread):** relevant if callable bonds are added to scope. Requires a rate model to simulate the call option value.
- **ASW (Asset Swap Spread):** spread over the floating rate curve, relevant if interest rate swap data becomes available.
- **I-Spread:** spread over the interpolated sovereign par yield curve rather than the zero curve.
