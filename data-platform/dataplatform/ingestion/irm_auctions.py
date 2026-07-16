"""Ingest BCP LRM/IRM monetary-regulation-instrument auction results.

Source: https://www.bcp.gov.py/webapps/web/subastas-irm/debito

Auxiliary/reference data (not a pricing curve). Each modern auction publishes the
adjudication (clearing) rate per tenor. Useful to reconcile the sovereign zero
curve's short end and sanity-check the rate regime — e.g. the 2023-01-25 auction
cleared at 9.38% for 364d, matching the sovereign zero's 1y and exposing that
month's 5-10y curve (12-17%) as a fitting artifact.

Page format changed over time (confirmed 2026-07):
* 2015-present ("modern", monthly): caption "Subasta de LRM de Fecha ..." and
  #subasta-irm columns [Plazos, Monto Máximo a Adjudicar, Monto Ofertado,
  Monto Asignado, Tasa de interés de Adjudicación (%)]. This is what we ingest.
* 2004-2014 ("legacy", daily/weekly): no caption; columns [Plazo, Monto, Tasa
  Mínima, Tasa Máxima, Prom] — offer-rate statistics, different semantics. Not
  ingested here (different schema/era); captured separately if ever needed.

Mechanics: same Cloudflare challenge (needs headless Chromium) and #form-fecha
POST with an embedded availableDates array. The loaded auction date is reflected
in the #dp_subasta_irm datepicker (reliable across both eras; the caption is
absent for legacy and the hidden #fecha stays empty).
"""

from __future__ import annotations

import re
import sqlite3

from playwright.sync_api import sync_playwright

from dataplatform.ingestion.common import (
    log_metadata,
    successful_as_of_dates,
    write_snapshot,
)

URL = "https://www.bcp.gov.py/webapps/web/subastas-irm/debito"
CURVE_TYPE = "irm_auction"
TABLE = "irm_auctions"
COLUMNS = [
    "auction_date", "plazo_days", "monto_maximo",
    "monto_ofertado", "monto_asignado", "tasa_adjudicacion_pct",
]

# The modern adjudication format begins in 2015; earlier auctions use a different
# (legacy) layout and cadence. Default full-history pull covers the modern era.
MODERN_SINCE = "20150101"

_UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)
_MONTHS_ES = {
    "enero": 1, "febrero": 2, "marzo": 3, "abril": 4, "mayo": 5, "junio": 6,
    "julio": 7, "agosto": 8, "septiembre": 9, "setiembre": 9, "octubre": 10,
    "noviembre": 11, "diciembre": 12,
}
_MAX_RATE_PCT = 30.0


# --- Pure parsing / validation (no network) ---------------------------------

def parse_caption_date(text: str) -> str | None:
    """'...de Fecha 25 de Enero de 2023' -> '2023-01-25' (modern captions only)."""
    m = re.search(r"Fecha\s+(\d{1,2})\s+de\s+([A-Za-zÁÉÍÓÚáéíóú]+)\s+de\s+(\d{4})",
                  text, re.IGNORECASE)
    if not m:
        return None
    month = _MONTHS_ES.get(m.group(2).lower())
    if not month:
        return None
    return f"{m.group(3)}-{month:02d}-{int(m.group(1)):02d}"


def parse_monto(s: str) -> int | None:
    """'1.315.000.000.000' -> 1315000000000; '-'/'' -> None (integer guaraníes)."""
    s = (s or "").strip()
    if s in ("", "-"):
        return None
    # Drop a legacy ',00' decimal tail, then thousand-separator dots.
    s = re.sub(r",\d+$", "", s)
    digits = s.replace(".", "").replace(" ", "")
    return int(digits) if digits.isdigit() else None


def parse_rate(s: str) -> float | None:
    """'9,38' -> 9.38; '-'/''/'0,00' -> None.

    A 0.00 clearing rate means that tenor was not adjudicated (no accepted bid),
    so it is stored as NULL rather than a real 0% rate.
    """
    s = (s or "").strip()
    if s in ("", "-"):
        return None
    try:
        v = float(s.replace(".", "").replace(",", "."))
    except ValueError:
        return None
    return v if v > 0 else None


def parse_rows(raw_rows: list[list[str]]) -> list[tuple]:
    """Parse modern #subasta-irm cells into (plazo, max, ofertado, asignado, rate)."""
    out = []
    for row in raw_rows:
        if len(row) < 5:
            continue
        try:
            plazo = int(re.sub(r"\D", "", row[0]))
        except (ValueError, TypeError):
            continue
        if plazo <= 0:
            continue
        out.append((
            plazo,
            parse_monto(row[1]),
            parse_monto(row[2]),
            parse_monto(row[3]),
            parse_rate(row[4]),
        ))
    return out


def validate(rows: list[tuple]) -> tuple[bool, str | None]:
    if not rows:
        return False, "no adjudication rows (auction may be void)"
    for plazo, _mx, _of, _as, rate in rows:
        if rate is not None and not (0 < rate < _MAX_RATE_PCT):
            return False, f"rate out of range at {plazo}d: {rate}"
    return True, None


# --- Orchestration (browser-driven) -----------------------------------------

def _available_dates(page) -> list[str]:
    m = re.search(r"availableDates\s*=\s*(\[[^\]]*\])", page.content())
    return sorted(re.findall(r"\d{8}", m.group(1))) if m else []


def _is_modern_format(page) -> bool:
    """Modern auctions expose an 'Adjudicación' rate column; legacy ones don't."""
    heads = page.locator("#subasta-irm thead th").all_inner_texts()
    return any("Adjudicaci" in h for h in heads)


def _extract_rows(page) -> list[tuple]:
    raw = page.locator("#subasta-irm tbody tr").evaluate_all(
        "trs => trs.map(tr => Array.from(tr.querySelectorAll('td'))"
        ".map(td => td.textContent.trim()))"
    )
    return parse_rows(raw)


def _resolve_targets(available, full_history, dates, since):
    if dates:
        wanted = set(dates)
        return [d for d in available if d in wanted]
    if full_history:
        return [d for d in available if d >= since]
    return [available[-1]] if available else []


def ingest(
    conn: sqlite3.Connection,
    *,
    full_history: bool = False,
    dates: list[str] | None = None,
    since: str = MODERN_SINCE,
    headless: bool = True,
    progress=print,
) -> dict:
    """Scrape and store modern IRM auction adjudication results.

    ``full_history`` pulls every modern-era auction (>= ``since``, default 2015).
    ``dates`` (YYYYMMDD) restricts to specific auctions. Legacy pre-2015 auctions
    that slip through are detected by format and skipped. Idempotent: dates with a
    SUCCESS metadata row are skipped; writes use INSERT OR IGNORE.
    """
    summary = {"written": [], "skipped": [], "skipped_legacy": [],
               "validation_error": [], "failed": []}

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=headless)
        ctx = browser.new_context(user_agent=_UA,
                                  viewport={"width": 1400, "height": 1000},
                                  locale="es-PY")
        page = ctx.new_page()
        page.set_default_timeout(45_000)
        try:
            page.goto(URL, wait_until="domcontentloaded", timeout=60_000)
            page.wait_for_selector("#subasta-irm", state="attached", timeout=45_000)

            available = _available_dates(page)
            targets = _resolve_targets(available, full_history, dates, since)
            progress(f"{len(available)} auctions available; {len(targets)} targeted "
                     f"(modern era >= {since})")
            done = successful_as_of_dates(conn, CURVE_TYPE)
            current_dp = page.locator("#dp_subasta_irm").get_attribute("value")

            for i, yyyymmdd in enumerate(targets, 1):
                iso = f"{yyyymmdd[0:4]}-{yyyymmdd[4:6]}-{yyyymmdd[6:8]}"
                dmy = f"{yyyymmdd[6:8]}/{yyyymmdd[4:6]}/{yyyymmdd[0:4]}"

                if iso in done:
                    summary["skipped"].append(iso)
                    continue

                try:
                    if dmy != current_dp:
                        page.evaluate(
                            "(d) => { document.querySelector('#fecha').value = d;"
                            " document.querySelector('#form-fecha').submit(); }", dmy)
                        page.wait_for_load_state("domcontentloaded", timeout=60_000)
                        page.wait_for_selector("#subasta-irm", state="attached", timeout=45_000)
                        page.wait_for_function(
                            "(d) => { const e = document.querySelector('#dp_subasta_irm');"
                            " return e && e.value === d; }", arg=dmy, timeout=45_000)
                        current_dp = dmy

                    if not _is_modern_format(page):
                        summary["skipped_legacy"].append(iso)
                        continue
                    rows = _extract_rows(page)
                except Exception as exc:
                    summary["failed"].append(iso)
                    log_metadata(conn, as_of_date=iso, curve_type=CURVE_TYPE,
                                 source_url=URL, row_count=None, status="FAILED",
                                 notes=f"scrape error: {exc}")
                    progress(f"[{i}/{len(targets)}] {iso} FAILED: {exc}")
                    continue

                ok, reason = validate(rows)
                if not ok:
                    summary["validation_error"].append(iso)
                    log_metadata(conn, as_of_date=iso, curve_type=CURVE_TYPE,
                                 source_url=URL, row_count=len(rows),
                                 status="VALIDATION_ERROR", notes=reason)
                    progress(f"[{i}/{len(targets)}] {iso} VALIDATION_ERROR: {reason}")
                    continue

                db_rows = [(iso, *r) for r in rows]
                inserted = write_snapshot(conn, TABLE, COLUMNS, db_rows)
                summary["written"].append(iso)
                log_metadata(conn, as_of_date=iso, curve_type=CURVE_TYPE, source_url=URL,
                             row_count=len(rows), status="SUCCESS", notes=None)
                progress(f"[{i}/{len(targets)}] {iso} SUCCESS — {inserted} rows")
        finally:
            ctx.close()
            browser.close()

    return summary
