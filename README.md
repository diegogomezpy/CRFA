# Cotizador Automatizado de Renta Fija

Internal fixed income RFQ pricing system for CADIEM Casa de Bolsa.

## What it does

The system generates fair value yield estimates for any fixed-income instrument submitted via RFQ — Paraguayan corporate bonds, treasury bonds, and Certificates of Deposit (CDAs) — in both PYG and USD denominations. Traders input instrument details manually, receive a YTM output alongside relevant spread metrics and an interactive yield curve visualization, then apply their own reservation price and bid/ask spread before quoting to clients.

The system does not generate prices, execute trades, or send quotes. It is a pricing reference tool only.

## Phase structure

**Phase 1 (current):** BCP data only. Sovereign zero curve, FX forward curve, Superintendency NSS corporate curves, and CDA weighted average rates. All data is monthly.

**Phase 2 (planned):** C-Bonds transaction data and bank CDA quotes as a real-time override layer. Richness/cheapness monitor.

## Docs structure

- `decisions.md` — key architectural and product decisions
- `build_order.md` — step by step implementation guide for Claude Code
- `/architecture` — system overview and tech stack
- `/data` — data sources, ingestion procedures, database schema
- `/pricing` — pricing engine logic, curve construction, spread calculations
- `/api` — endpoint specification
- `/ui` — frontend specification
