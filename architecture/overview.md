# System Architecture Overview

## Summary

Cotizador Automatizado de Renta Fija is an internal web application that generates fair value yield estimates for fixed-income RFQs. It consists of four layers: data ingestion, pricing engine, API, and web UI.

## Layers

**Data ingestion**
Monthly scrapers pull curve data from BCP and the Superintendency of Securities, parse it, and store it in a local database. Ingestion is triggered manually or via a scheduled task at the start of each month.

**Pricing engine**
A Python module that takes instrument inputs and the current curve environment and returns YTM, G-spread, Z-spread, credit spread, and the data needed to render the yield curve chart.

**API**
A FastAPI backend that exposes the pricing engine and curve data to the frontend via REST endpoints.

**Web UI**
A React frontend where traders input instrument details, receive yield output and visualizations, and toggle between English and Spanish.

## Tech stack

| Layer | Technology | Rationale |
|---|---|---|
| Data ingestion | Python (requests, pandas, pdfplumber, Selenium/Playwright as needed) | All BCP sources are HTML tables or CSVs; pandas handles all formats natively. Browser automation used where direct download links are unavailable. |
| Database | SQLite | Sufficient for 1-2 concurrent users; low ops overhead |
| Pricing engine | Python (numpy, scipy) | Z-spread solver requires numerical root-finding; scipy.optimize.brentq is the natural fit |
| API | FastAPI | Lightweight, async, auto-generates OpenAPI docs |
| Frontend | React + Recharts | Recharts handles interactive yield curve visualization cleanly |
| Language toggle | react-i18next | EN/ES toggle across all UI text |

## Deployment

Single server or local machine. Frontend and backend served from the same machine. OS-agnostic — no platform-specific dependencies.

## Concurrency

Designed for 1-2 simultaneous users. SQLite is sufficient at this scale. If usage grows beyond this, migrate to PostgreSQL with minimal schema changes.

## Extensibility

The system is designed for extensibility. Phase 1 implements core functionality for bullet fixed-rate bonds and CDAs. The architecture should make it straightforward to add new instrument types, cash flow structures, curve sources, and pricing methodologies without refactoring existing code.
