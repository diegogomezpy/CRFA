"""Ingest BCP weighted-average CDA deposit rates (build_order.md Step 6).

Source page: https://www.bcp.gov.py/web/institucional/curva-de-depósitos-cda
It links a single Liferay document, ``Curva_CDA.xlsx``, that holds the entire
monthly history in per-month sheets: ``CDA_ML_MMYYYY`` (PYG) and ``CDA_ME_MMYYYY``
(USD), plus ``OPERACIONES_VOLUMEN_*`` volume sheets (ignored). As of 2026-07:
101 months per currency back to Jan 2018. So one download yields the full history.

The document sits behind Cloudflare, so it is fetched via a headless-Chromium
download (a plain request returns 403). Per-sheet layout (0-indexed columns):
col 5 = tenor label ("30 DÍAS"…"3600 DÍAS+"), col 7 = Bancos rate, col 8 =
Financieras rate. (The docs said col 2 for the tenor — that is wrong; it is 5.)
Rates are nominal annual percentages (no conversion). A bucket with both rates
empty is skipped (that also drops the open-ended "3600+" overflow row).
"""

from __future__ import annotations

import re
import sqlite3
import tempfile
from pathlib import Path

import openpyxl
from playwright.sync_api import sync_playwright

from dataplatform.ingestion.common import log_metadata, write_snapshot

URL = "https://www.bcp.gov.py/web/institucional/curva-de-dep%C3%B3sitos-cda"
TABLE = "cda_rates"
COLUMNS = ["as_of_date", "currency", "institution_type", "tenor_days", "rate_nominal_pct"]
CURVE_TYPE = {"PYG": "cda", "USD": "cda"}

_UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
       "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36")
_SHEET_RE = re.compile(r"CDA_(ML|ME)_(\d{2})(\d{4})$")
_MIN_BUCKETS = 10
_MAX_RATE_PCT = 30.0
_TENOR_COL, _BANCO_COL, _FIN_COL = 5, 7, 8


# --- Pure parsing / validation (no network) ---------------------------------

def _num(v) -> float | None:
    """Parse a positive, in-range rate; anything else -> None."""
    if v is None:
        return None
    try:
        f = float(v)
    except (ValueError, TypeError):
        return None
    return f if 0 < f < _MAX_RATE_PCT else None


def parse_sheet(ws) -> list[tuple[int, float | None, float | None]]:
    """Return (tenor_days, banco_rate, financiera_rate) for each data bucket."""
    out = []
    for row in ws.iter_rows(values_only=True):
        joined = " ".join(str(c) for c in row if c is not None).upper()
        if "OBSERVACIONES" in joined or "FUENTE" in joined:
            break
        label = row[_TENOR_COL] if len(row) > _TENOR_COL else None
        if not label or "DÍAS" not in str(label).upper() and "DIAS" not in str(label).upper():
            continue
        m = re.search(r"(\d+)", str(label))
        if not m:
            continue
        tenor = int(m.group(1))
        banco = _num(row[_BANCO_COL] if len(row) > _BANCO_COL else None)
        fin = _num(row[_FIN_COL] if len(row) > _FIN_COL else None)
        if banco is None and fin is None:
            continue
        out.append((tenor, banco, fin))
    return out


def sheet_rows(sheet_name: str, buckets: list[tuple]) -> tuple[str, str, list[tuple]] | None:
    """Map a CDA sheet name + parsed buckets to (as_of, currency, db_rows)."""
    m = _SHEET_RE.fullmatch(sheet_name)
    if not m:
        return None
    currency = "PYG" if m.group(1) == "ML" else "USD"
    as_of = f"{m.group(3)}-{m.group(2)}-01"
    rows = []
    for tenor, banco, fin in buckets:
        if banco is not None:
            rows.append((as_of, currency, "banco", tenor, banco))
        if fin is not None:
            rows.append((as_of, currency, "financiera", tenor, fin))
    return as_of, currency, rows


def parse_workbook(path: str) -> dict:
    """Parse every CDA sheet -> {(as_of, currency): db_rows}."""
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    snapshots: dict[tuple[str, str], list[tuple]] = {}
    for sn in wb.sheetnames:
        if not _SHEET_RE.fullmatch(sn):
            continue
        mapped = sheet_rows(sn, parse_sheet(wb[sn]))
        if mapped:
            as_of, currency, rows = mapped
            if rows:
                snapshots[(as_of, currency)] = rows
    wb.close()
    return snapshots


# --- Orchestration ----------------------------------------------------------

def download_xlsx(dest: str, headless: bool = True) -> None:
    """Download Curva_CDA.xlsx via a Cloudflare-cleared browser download."""
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=headless)
        ctx = browser.new_context(user_agent=_UA, locale="es-PY", accept_downloads=True)
        page = ctx.new_page()
        try:
            page.goto(URL, wait_until="domcontentloaded", timeout=60_000)
            page.wait_for_timeout(4000)
            link = page.locator("a[href*='Curva_CDA'], a[download]").first
            with page.expect_download(timeout=90_000) as di:
                link.click()
            di.value.save_as(dest)
        finally:
            ctx.close()
            browser.close()


def ingest(conn: sqlite3.Connection, *, xlsx_path: str | None = None,
           headless: bool = True, progress=print) -> dict:
    """Download (or use a local) Curva_CDA.xlsx, parse all months, and store them."""
    summary = {"written": [], "skipped_empty": [], "validation_error": [], "failed": []}

    tmp = None
    try:
        if xlsx_path is None:
            tmp = tempfile.NamedTemporaryFile(suffix=".xlsx", delete=False)
            tmp.close()
            download_xlsx(tmp.name, headless=headless)
            xlsx_path = tmp.name
        snapshots = parse_workbook(xlsx_path)
    except Exception as exc:
        summary["failed"].append(str(exc)[:80])
        progress(f"FAILED to download/parse: {exc}")
        return summary
    finally:
        if tmp is not None:
            Path(tmp.name).unlink(missing_ok=True)

    progress(f"parsed {len(snapshots)} (period, currency) snapshots")
    per_cur_periods: dict[str, set[str]] = {}
    total_inserted = 0
    for (as_of, currency), rows in sorted(snapshots.items()):
        buckets = len({t for _, _, _, t, _ in rows})
        if buckets < _MIN_BUCKETS:
            summary["validation_error"].append(f"{as_of}/{currency}")
            continue
        inserted = write_snapshot(conn, TABLE, COLUMNS, rows)
        total_inserted += inserted
        summary["written"].append(f"{as_of}/{currency}")
        per_cur_periods.setdefault(currency, set()).add(as_of)

    for currency, periods in per_cur_periods.items():
        log_metadata(conn, as_of_date=max(periods), curve_type="cda",
                     source_url=URL, row_count=None, status="SUCCESS",
                     notes=f"{currency}: {len(periods)} periods "
                           f"({min(periods)}..{max(periods)})")
    periods_by_cur = {c: len(p) for c, p in per_cur_periods.items()}
    progress(f"inserted {total_inserted} new rows; periods per currency: {periods_by_cur}")
    return summary
