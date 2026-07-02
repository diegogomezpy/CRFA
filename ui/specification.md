# UI Specification

## Overview

Single-page React web application accessible to CADIEM traders via internal server or local machine. Designed for desktop use at 1280px+ viewport. Mobile layout is not a priority.

## Design Philosophy

The UI specification defines structure and functionality only. Visual design, colors, and styling will be refined iteratively during development. The priority is a clean, functional interface that traders can use without training.

## Language Toggle

All UI text is available in English (default) and Spanish via a toggle in the global header. The selected language persists in localStorage across sessions. The toggle applies to:
- All labels, buttons, and form fields
- Error messages and validation text
- Explanation text in the output panel
- Chart axis labels and legends
- Data freshness indicators and warnings

Numeric values, percentages, and basis points are not translated but their labels are.

Implementation: `react-i18next` with `en.json` as the primary string file and `es.json` as the translation. English is the default — if a string is missing from `es.json`, fall back to `en.json`.

---

## Global Header

Persistent across all views. Contains:
- System name: Cotizador Automatizado de Renta Fija
- Language toggle: EN / ES
- Data freshness indicator: shows the as-of date of the currently active curves. Displays a warning badge if any curve is older than 45 days.
- Navigation: Pricing | Curve Explorer

---

## Views

### Pricing View (default)

The main trader-facing view. Two-panel layout.

**Left panel (40% width) — Instrument input form**

Field order:
1. Instrument type (Dropdown: Bond / CDA)
2. Issuer name (Text)
3. Currency (Dropdown: PYG / USD)
4. Credit rating (Dropdown: AAA / AA / A / BBB) — hidden when instrument type is CDA. Sub-BBB (BB / B) and unrated instruments are out of scope for Phase 1.
5. Issuer type (Dropdown: Banco / Financiera) — visible only when instrument type is CDA
6. Face value (Numeric)
7. Coupon rate (Numeric, %)
8. Coupon frequency (Dropdown: Annual / Semi-annual / Quarterly / Monthly / Bi-monthly / Bi-annual) — default: Quarterly
9. Day count convention (Dropdown: Actual/365 / Actual/360 / 30/360) — default: Actual/365
10. Business day convention (Dropdown: Next / Previous) — default: Next
11. Issue date (Date)
12. Maturity date (Date)
13. Settlement date (Date) — defaults to today, trader can override
14. Clean price (Numeric, optional) — leave blank for curve-implied fair value YTM

Submit button: **Get Quote** / **Obtener Cotización**

Form resets on new submission. Client-side validation runs before submission — submit button disabled until all required fields are populated and valid.

**Validation rules:**
- Maturity date must be after settlement date
- Coupon rate between 0% and 50%
- Face value must be positive
- Clean price if provided must be between 1 and 200

**Right panel (60% width) — Output area**

Appears after successful submission. Contains three stacked sections:

*1. Yield output panel*

| Field | Format | Notes |
|---|---|---|
| Fair Value YTM | XX.XX% | EAY/Nominal toggle |
| G-Spread | ±XXX bps or N/A | N/A if sovereign curve unavailable at maturity tenor |
| Z-Spread | ±XXX bps or N/A | N/A if no market price provided |
| Credit Spread | XXX bps | |
| Pricing Method | Label | Full Model / CDA Curve |
| Confidence | HIGH / ERROR | Color coded: green / red |
| Curve As-Of Date | DD/MM/YYYY | |
| Data Sources | List | Curve names and their as-of dates |

*2. Explanation text*

2-4 sentence plain language explanation of how the yield was derived. Generated from a bilingual Python template engine — not an LLM. Collapsible. Always includes:
- Which curves were used and their as-of dates
- Pricing tier (Full Model / CDA)
- Any material caveats (USD proxy beyond 3yr, staleness warning if curves older than 45 days)

*3. Yield curve chart*

See Chart Specification below.

---

### Curve Explorer View

Standalone view for exploring historical curve evolution without an active RFQ. Contains:
- Dropdowns to select currency, curve type, and rating
- Date range selector
- Interactive chart showing the selected curve across all available monthly snapshots
- No instrument input form

---

## Chart Specification

Used in both the Pricing View and Curve Explorer View.

**Implementation:** Recharts `LineChart`

**Series:**
- Sovereign zero curve for the relevant currency — always shown as reference line
- Relevant corporate or CDA curve for the instrument's rating and currency
- Bond position marker: `ReferenceDot` at the instrument's maturity tenor and computed YTM (Pricing View only)

**Interactions:**
- Hover tooltip showing tenor (years) and rate (%) at any point
- Time slider or month dropdown to view how the selected curve has evolved across historical monthly snapshots
- Selecting a historical snapshot updates both curve series simultaneously

**Axes:**
- X axis: Tenor (years), 0.5 to 10.0
- Y axis: Rate (%), auto-scaled to the visible data range

**Notes:**
- Show only the single most relevant corporate curve — the one matching the instrument's rating. Do not show all rating curves simultaneously.
- Sovereign curve always shown regardless of instrument type.
- For CDAs, show the CDA rate curve instead of the corporate curve. No sovereign reference line for CDAs.
- All axis labels and legend text must toggle with the language toggle.

---

## Admin Panel

Accessible via a separate route not linked from the main trader navigation. Contains:
- Ingestion status table showing all curve types from `/api/curves/metadata`
- Manual trigger button per source calling `/api/ingest/trigger`
- Validation errors from the most recent ingestion run displayed clearly
