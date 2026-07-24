"""Ingest the Superintendency corporate NSS zero curves, PYG and USD (Step 5).

Source page: https://www.bcp.gov.py/web/institucional/curva-bonos-corporativos-

Reality vs docs: this is NOT a CSV-button page. The curves are rendered by an
embedded Oracle Analytics (DV) dashboard at estadisticas.bcp.gov.py. The manual
"Exportar > Archivo > Datos (csv)" flow works but is unreliable to automate
headless, so we consume the dashboard's own data API instead: on load the two
"Cupón Cero" charts each fire an ``executeQuery`` whose response carries the full
rating x tenor grid at full precision (verified: PYG AAA 0.5y = 8.87%, matching
the methodology paper). We capture and parse those responses.

Phase 1 scope: the latest published period only (the dashboard's "Periodo"
filter, e.g. "may/26"). Historical corporate curves would require driving the
Periodo control or decoding the paginated run-length pivot of the table view —
deferred (consistent with the USD sovereign curve). The zero curve is stored;
par yields + NSS params are also published (Cupón Par / Tablas descargables) and
can be added later if needed.
"""

from __future__ import annotations

import json
import re
import sqlite3

from playwright.sync_api import sync_playwright

from dataplatform.ingestion.common import log_metadata, successful_as_of_dates, write_snapshot

URL = "https://www.bcp.gov.py/web/institucional/curva-bonos-corporativos-"
TABLE = "corporate_curves"
COLUMNS = ["as_of_date", "currency", "rating", "tenor_years", "zero_rate_pct"]
CURVE_TYPE = {"PYG": "corporate_pyg", "USD": "corporate_usd"}
EXPECTED_TENORS = 39
_MAX_RATE_PCT = 30.0
_PYG_LEVEL_THRESHOLD = 7.0  # avg AAA rate; PYG >> USD by ~450bps

_UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)
_MONTHS = {"ene": 1, "feb": 2, "mar": 3, "abr": 4, "may": 5, "jun": 6, "jul": 7,
           "ago": 8, "sep": 9, "set": 9, "oct": 10, "nov": 11, "dic": 12}
# Credit order best->worst, for hierarchy checks (AAA lowest yield).
_RATING_ORDER = ["AAA", "AA", "A", "BBB", "BB", "B"]


# --- Pure parsing / validation (no network) ---------------------------------

def parse_period(s: str) -> str | None:
    """'may/26' -> '2026-05-01' (first of the published month)."""
    m = re.match(r"\s*([A-Za-z]{3})\w*\s*[/\- ]\s*(\d{2,4})\s*$", s or "")
    if not m:
        return None
    month = _MONTHS.get(m.group(1).lower()[:3])
    if not month:
        return None
    year = int(m.group(2))
    year = year + 2000 if year < 100 else year
    return f"{year}-{month:02d}-01"


def parse_chart_response(body: str) -> dict[str, dict[float, float]] | None:
    """Parse an executeQuery chart response into {rating: {tenor_years: rate_pct}}.

    Returns None if the response is not a rating x tenor curve chart.
    """
    try:
        data = json.loads(body)
        views = data[0]["report"]["views"]
    except (ValueError, KeyError, IndexError, TypeError):
        return None

    for view in views.values():
        if not isinstance(view, dict):
            continue
        for dm in view.values():
            if not isinstance(dm, dict):
                continue
            keys = dm.get("keys") or []
            dd = dm.get("data")
            if "CalificacindeRiesgo" not in keys or not dd:
                continue
            try:
                i0 = keys.index("CalificacindeRiesgo")
                i1 = keys.index("DM!MEASURE_DIMENSION")
            except ValueError:
                continue
            ratings = keys[i0 + 1:i1]
            tenors = [float(m["a"]) for m in dm["edges"][0]["ed"][0]["s"]]
            if not ratings or len(tenors) < 2:
                continue
            curve: dict[str, dict[float, float]] = {}
            for ti, row in enumerate(dd):
                if ti >= len(tenors):
                    break
                for ri, cell in enumerate(row):
                    if ri >= len(ratings) or not isinstance(cell, dict):
                        continue
                    r = cell.get("r")
                    if r in (None, ""):
                        continue
                    curve.setdefault(ratings[ri], {})[tenors[ti]] = round(float(r) * 100, 6)
            if curve:
                return curve
    return None


def classify_currency(curve: dict[str, dict[float, float]]) -> str:
    """PYG corporate rates sit ~450bps above USD; classify by the top rating's level."""
    top = curve.get("AAA") or curve[next(iter(curve))]
    avg = sum(top.values()) / len(top)
    return "PYG" if avg > _PYG_LEVEL_THRESHOLD else "USD"


def validate(curve: dict[str, dict[float, float]], currency: str) -> tuple[bool, str | None, str | None]:
    """Check tenor count, range, and credit hierarchy. Returns (ok, error, note)."""
    note = None
    ratings = [r for r in _RATING_ORDER if r in curve]
    if not ratings:
        return False, "no ratings parsed", None

    for r in ratings:
        if len(curve[r]) != EXPECTED_TENORS:
            return False, f"{r}: expected {EXPECTED_TENORS} tenors, got {len(curve[r])}", None
        if not all(0 < v < _MAX_RATE_PCT for v in curve[r].values()):
            return False, f"{r}: rates out of range (0, {_MAX_RATE_PCT})", None

    # Credit hierarchy at every shared tenor: worse rating -> higher yield.
    tenors = sorted(set.intersection(*[set(curve[r]) for r in ratings]))
    for t in tenors:
        seq = [curve[r][t] for r in ratings]
        if any(seq[k] >= seq[k + 1] for k in range(len(seq) - 1)):
            return False, f"credit hierarchy violated at {t}y: {list(zip(ratings, seq))}", None

    if currency == "USD" and "AAA" not in curve:
        note = "USD AAA curve unavailable this period"
    return True, None, note


# --- Orchestration ----------------------------------------------------------

def _read_period(frame) -> str | None:
    val = frame.evaluate(
        """() => { const el = document.querySelector('[aria-label*=Periodo] input,"""
        """ [aria-label*=periodo] input'); return el ? el.value : null; }"""
    )
    return parse_period(val) if val else None


# The corporate curves render in an embedded Oracle Analytics (DV) dashboard that
# polls continuously, so the page never reaches Playwright's "networkidle" — a
# goto that waits for it just times out (observed live: BCP made the dashboard
# heavier ~2026-07, and every run since fails "Page.goto: Timeout ... networkidle").
# Instead we load the shell (domcontentloaded) and poll until the two "Cupón Cero"
# chart queries have streamed in. The dashboard takes ~40s to render, so a short
# fixed wait is not enough; poll up to a generous budget and stop early once both
# currency curves are captured.
_DASHBOARD_MAX_WAIT_MS = 120_000
_DASHBOARD_POLL_MS = 3_000


def _collect_curves(bodies: list[str]) -> dict[str, dict]:
    """Parse captured executeQuery bodies into one curve per currency (most complete)."""
    curves: dict[str, dict] = {}
    for body in bodies:
        curve = parse_chart_response(body)
        if not curve:
            continue
        cur = classify_currency(curve)
        if cur not in curves or len(curve) > len(curves[cur]):
            curves[cur] = curve
    return curves


def _await_dashboard(page, bodies: list[str], progress) -> tuple[str | None, dict[str, dict]]:
    """Wait for the DV dashboard to render and fire its chart queries.

    Polls until both currency curves are captured (or the budget elapses), then
    reads the active Periodo. Returns ``(as_of, curves)``.
    """
    waited = 0
    curves: dict[str, dict] = {}
    frame = None
    while waited < _DASHBOARD_MAX_WAIT_MS:
        page.wait_for_timeout(_DASHBOARD_POLL_MS)
        waited += _DASHBOARD_POLL_MS
        if frame is None:
            frame = next((f for f in page.frames if "estadisticas.bcp.gov.py" in f.url), None)
        curves = _collect_curves(bodies)
        progress(f"[dashboard] {waited // 1000}s — {len(curves)}/2 curve(s) captured")
        if len(curves) >= 2:
            break
    as_of = _read_period(frame) if frame else None
    return as_of, curves


def scrape(conn: sqlite3.Connection, *, headless: bool = True, progress=print) -> dict:
    """Scrape the latest PYG + USD corporate zero curves and store them."""
    summary = {"written": [], "skipped": [], "validation_error": [], "failed": []}
    bodies: list[str] = []

    def _capture(response) -> None:
        if "executeQuery" in response.url:
            try:
                bodies.append(response.text())
            except Exception:
                pass  # a body we can't read is not one of the chart responses

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=headless)
        ctx = browser.new_context(user_agent=_UA,
                                  viewport={"width": 1600, "height": 1100}, locale="es-PY")
        page = ctx.new_page()
        page.on("response", _capture)
        try:
            # networkidle never fires on this polling DV dashboard; load the shell
            # and then wait for its chart data to actually arrive.
            page.goto(URL, wait_until="domcontentloaded", timeout=60_000)
            as_of, curves = _await_dashboard(page, bodies, progress)
        finally:
            ctx.close()
            browser.close()

    if not as_of:
        summary["failed"].append("unknown-period")
        log_metadata(conn, as_of_date="unknown", curve_type="corporate", source_url=URL,
                     row_count=None, status="FAILED", notes="could not read Periodo")
        progress("FAILED — could not determine period")
        return summary

    if not curves:
        summary["failed"].append(as_of)
        log_metadata(conn, as_of_date=as_of, curve_type="corporate", source_url=URL,
                     row_count=None, status="FAILED", notes="no chart data captured")
        progress(f"{as_of} FAILED — no chart data captured")
        return summary

    for currency, curve in curves.items():
        ctype = CURVE_TYPE[currency]
        if as_of in successful_as_of_dates(conn, ctype):
            summary["skipped"].append(f"{as_of}/{currency}")
            progress(f"{as_of} {currency} already ingested — skip")
            continue

        ok, reason, note = validate(curve, currency)
        if not ok:
            summary["validation_error"].append(f"{as_of}/{currency}")
            log_metadata(conn, as_of_date=as_of, curve_type=ctype, source_url=URL,
                         row_count=None, status="VALIDATION_ERROR", notes=reason)
            progress(f"{as_of} {currency} VALIDATION_ERROR: {reason}")
            continue

        rows = [(as_of, currency, rating, tenor, rate)
                for rating, pts in curve.items() for tenor, rate in pts.items()]
        inserted = write_snapshot(conn, TABLE, COLUMNS, rows)
        summary["written"].append(f"{as_of}/{currency}")
        log_metadata(conn, as_of_date=as_of, curve_type=ctype, source_url=URL,
                     row_count=len(rows), status="SUCCESS", notes=note)
        progress(f"{as_of} {currency} SUCCESS — {inserted} rows ({len(curve)} ratings)"
                 + (f" [{note}]" if note else ""))

    return summary
