# Key Decisions

## Project

**System name:** Cotizador Automatizado de Renta Fija
*Descriptive Spanish name reflecting what the system does — automated fixed income quoting.*

**Documentation format:** Markdown files organized in a `/docs` repo folder.
*Chosen over Word/PDF for version control compatibility and Claude Code readability.*

## Scope

**Output is YTM plus a reference price per 100 of face.**
*Primary output is the YTM; the engine also returns the clean and dirty price per 100 of face (the curve-implied fair value when no market price is given, or the quoted clean price + accrued when one is). Prices are quoted per 100 of face regardless of the input face value. (Revised 2026-07 from the original "YTM only" — traders still apply their own reservation price, but the reference price is shown alongside.)*

**Phase 1 data sources: BCP only.**
*C-Bonds transaction data and bank CDA quotes deferred to Phase 2 to reduce initial complexity.*

**Instruments in scope: corporate bonds, treasury bonds, CDAs in PYG and USD.**
*Floaters, callables, and sub-BBB rated instruments deferred.*

**Callable bonds not in scope.**
*Callable bonds are not prevalent in the Paraguayan fixed income market. OAS calculation deferred indefinitely.*

**No pre-loaded bond universe.**
*Traders input all instrument details manually for each RFQ. The system prices any instrument on the fly.*

**Phase 1 assumes bullet bonds only.**
*Amortizing bonds are not common in Paraguay. The cash flow generator is designed to accommodate amortizing schedules in a future phase without refactoring existing code.*

## Pricing Methodology

**Primary pricing method: Z-spread against the sovereign zero curve plus NSS corporate credit spread layer.**
*G-spread displayed as secondary metric for trader intuition. Z-spread requires a market price input — displayed as N/A when no price is provided.*

**YTM output convention: EAY (Effective Annual Yield) by default, toggleable to nominal.**
*EAY is the theoretically correct output. Nominal rate display added for trader familiarity. All internal calculations use EAY — conversion to nominal applied at display time only.*

**Compounding exponent uses Actual/365 regardless of instrument day count convention.**
*Day count convention affects accrued interest calculation only, not the YTM compounding base.*

**Business day convention: next business day by default, toggleable per instrument.**
*Standard convention in Paraguayan and Latin American fixed income markets. Toggleable to accommodate instruments whose prospectus specifies otherwise.*

**CDA discount curve: CDA rate curve directly, no sovereign base or credit spread layer.**
*CDAs are priced off the deposit rate curve, not the bond curve. Issuer type (Banco vs Financiera) is the relevant stratifier.*

**Sub-BBB and unrated instruments deferred to Phase 2.**
*BB and B curves are not published by the Superintendency due to insufficient liquidity, so there is no curve to price against. Phase 1 prices AAA/AA/A/BBB bonds and CDAs only; sub-BBB/unrated are rejected at input. A Matrix fallback (grid populated from NSS curve values at tenor bucket midpoints, priced at LOW confidence) is the intended Phase 2 approach — the pricing engine's fallback hierarchy is designed to accommodate it without refactoring.*

## Curves

**Sovereign PYG zero curve: consumed directly from BCP, no re-fitting.**
*BCP publishes a complete daily-resolution zero curve out to 10 years. No interpolation or curve fitting needed at the sovereign layer.*

**USD sovereign zero curve: derived via covered interest rate parity from PYG zero curve and PYG/USD FX forward curve.**
*Paraguay uses local USD reference rates, not US Treasuries. CIP derivation is internally consistent with local market conditions. Coverage limited to 3 years by the FX forward curve.*

**Beyond 3 years USD tenor: proxy from USD AA corporate curve.**
*FX forward curve only extends to 3 years. USD AA curve used as sovereign proxy for longer tenors. Flagged explicitly to trader in explanation output.*

**Corporate credit curves: Superintendency NSS curves consumed directly, no re-fitting.**
*Superintendency already publishes monthly NSS curves with hierarchical credit constraints enforced. No need to rebuild the fitting machinery.*

**One curve per rating bucket: AAA, AA, A, BBB.**
*Pragmatic given market data availability. Financials treated within rating buckets for Phase 1 — sector-differentiated curves deferred to when market depth increases.*

**PYG and USD treated as entirely separate curve environments.**
*Instruments are never mixed currency. Two independent curve stacks.*

**CDA curve: volume-weighted average of Bancos and Financieras rates from BCP XLSX archive.**
*More granular than the PROMEDIO PDF (up to 28 tenor buckets vs 3). Linear interpolation between observed tenor buckets for Phase 1. NSS fitting of CDA curve deferred to Phase 2.*

**All rates stored as nominal annual percentage (%) in the database.**
*Equalizes storage units across all sources. Pricing engine always divides by 100 on read. Conversions applied at ingestion time.*

**Compounding conventions (confirmed 2026-07, Step 10): corporate NSS zeros are continuously compounded; sovereign and CDA rates are effective annual.**
*Verified empirically from the corporate source's `Factor de descuento` column — `DF = exp(−z·τ)` matches exactly, so discounting the corporate zeros as annual `(1+z)^−τ` would introduce ~10-15 bps of error (flagged in the NSS methodology paper). The discount curve constructor converts corporate zeros to EAY via `exp(z)−1` (lossless: reproduces the market discount factors exactly). The sovereign/CDA effective-annual reading is inferred from the published sovereign 1y matching the IRM auction effective rate; it is the working assumption and, if BCP confirms otherwise, changes only one conversion in `discount.py`. All curves are carried internally as EAY on Actual/365, consistent with the YTM solver.*

**Historical curve snapshots retained — records never overwritten.**
*Enables the historical curve explorer in the UI. New monthly snapshots always appended.*

## Data

**CDA data source: BCP XLSX archive supersedes PROMEDIO PDF.**
*XLSX provides up to 28 tenor buckets vs 3 coarse buckets in the PDF.*

**Ingestion order is fixed: PYG zero → FX forward → USD zero (derived) → corporate PYG → corporate USD → CDA.**
*USD sovereign curve depends on PYG zero and FX forward being available first.*

**Failed validation retains prior month snapshot as active curve.**
*Do not overwrite good data with bad. Surface the error in the admin panel instead.*

**Corporate NSS curve CSV downloads require a button click on the Superintendency page.**
*Simple requests fetch is insufficient. Use Selenium or Playwright for this scraper. Claude Code to determine the exact mechanism on implementation.*

**Sovereign zero curve, FX forward curve, and CDA download mechanisms to be confirmed during build.**
*Claude Code to inspect the relevant BCP pages and determine whether direct download links or browser automation is required.*

**Paraguayan public holiday calendar to be sourced during build.**
*Claude Code to fetch the official holiday calendar from a reliable source (BCP or government website) for use in the business day adjustment logic. The BCP treasury auction calendar may also be useful for curve publication date awareness.*

**Full historical curve data available on BCP website.**
*Scrapers should pull full history on first run to populate the database for the historical curve explorer.*

## Architecture

**SQLite for Phase 1.**
*Sufficient for 1-2 concurrent users. Migrate to PostgreSQL if usage grows.*

**Explanation text generated by bilingual Python template engine, not an LLM.**
*Output must be deterministic and auditable. Templates parameterized by pricing tier, curve names, as-of dates, and computed spread values.*

**Staleness warning threshold: 45 days.**
*Any curve older than 45 days triggers a warning badge in the UI header.*

## UI

**Desktop only, 1280px+ viewport.**
*Internal trader tool. Mobile layout not a priority.*

**English default, Spanish toggle via react-i18next.**
*Claude Code builds in English by default. Spanish toggle for trader convenience given CADIEM operates in Paraguay.*

**Show only the single most relevant corporate curve in the pricing chart.**
*Showing all rating curves simultaneously adds noise. Sovereign curve always shown as reference.*

**Visual design deferred to development iteration.**
*UI specification defines structure and functionality only. Styling refined during build.*
