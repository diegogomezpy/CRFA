"""Reusable Playwright session for BCP "curva" pages.

The BCP sovereign zero and FX forward pages share the same structure:

* They sit behind a Cloudflare managed challenge, so a plain ``requests`` fetch
  returns HTTP 403. Headless Chromium clears the challenge automatically.
* The curve data lives in a hidden ``<table id="datatable">`` (``display:none``)
  — this is the "HTML table disguised as .xls" the docs describe. It renders
  server-side for the date currently in the hidden ``#fecha`` input.
* Historical snapshots are selected via a ``#form-fecha`` POST form. The valid
  publication dates are embedded in the page as a JS ``availableDates`` array
  (``YYYYMMDD`` strings). POSTing outside the live browser re-triggers Cloudflare,
  so date changes must be driven through the rendered page.

``pd.read_html`` cannot parse this page's table (it fails across the lxml, bs4,
and html5lib flavors on the JS-rendered fragment), so rows are extracted directly
from the DOM — deterministic and dependency-free.
"""

from __future__ import annotations

import re
import time
from types import TracebackType

from playwright.sync_api import sync_playwright

_UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)

_DATATABLE = "#datatable"
_FECHA_INPUT = "#fecha"
_NAV_TIMEOUT_MS = 60_000
_TABLE_TIMEOUT_MS = 45_000


def yyyymmdd_to_dmy(s: str) -> str:
    """'20260626' -> '26/06/2026' (the format the #fecha input expects)."""
    return f"{s[6:8]}/{s[4:6]}/{s[0:4]}"


class BcpDatatableSession:
    """Context-managed browser session for a single BCP curva page.

    Usage::

        with BcpDatatableSession() as s:
            s.open(url)
            for yyyymmdd in s.available_dates():
                s.load_date(yyyymmdd_to_dmy(yyyymmdd))
                rows = s.extract_rows()
    """

    def __init__(self, headless: bool = True) -> None:
        self._headless = headless
        self._pw = None
        self._browser = None
        self._ctx = None
        self.page = None

    def __enter__(self) -> "BcpDatatableSession":
        self._pw = sync_playwright().start()
        self._browser = self._pw.chromium.launch(headless=self._headless)
        self._ctx = self._browser.new_context(
            user_agent=_UA, viewport={"width": 1400, "height": 900}, locale="es-PY"
        )
        self.page = self._ctx.new_page()
        self.page.set_default_timeout(_TABLE_TIMEOUT_MS)
        return self

    def __exit__(self, exc_type: type[BaseException] | None,
                 exc: BaseException | None, tb: TracebackType | None) -> None:
        for closer in (self._ctx, self._browser):
            try:
                if closer is not None:
                    closer.close()
            except Exception:
                pass
        if self._pw is not None:
            self._pw.stop()

    def open(self, url: str) -> None:
        """Navigate to the page and wait for the datatable to render."""
        self.page.goto(url, wait_until="domcontentloaded", timeout=_NAV_TIMEOUT_MS)
        self._wait_for_table()

    def _row_count(self) -> int:
        return self.page.locator("#datatable tbody tr").count()

    def _wait_rows_stable(self, settle_ms: int = 400,
                          timeout_ms: int = _TABLE_TIMEOUT_MS) -> int:
        """Wait until the datatable row count is > 0 and unchanged across a short
        interval, so we never read the table mid-render (guards a rare race that
        once stored a truncated snapshot).
        """
        deadline = time.monotonic() + timeout_ms / 1000
        last = -1
        while time.monotonic() < deadline:
            n = self._row_count()
            if n > 0 and n == last:
                return n
            last = n
            self.page.wait_for_timeout(settle_ms)
        return last

    def _wait_for_table(self) -> None:
        self.page.wait_for_selector(_DATATABLE, state="attached", timeout=_TABLE_TIMEOUT_MS)
        self._wait_rows_stable()

    def current_fecha(self) -> str:
        """The date the rendered table currently represents, as 'DD/MM/YYYY'."""
        return self.page.locator(_FECHA_INPUT).get_attribute("value")

    def available_dates(self) -> list[str]:
        """All valid publication dates as 'YYYYMMDD', ascending.

        ``availableDates`` is a local var inside ``$(document).ready`` (not on
        ``window``), so it is read from the page source rather than evaluated.
        """
        html = self.page.content()
        m = re.search(r"availableDates\s*=\s*(\[[^\]]*\])", html)
        if not m:
            return []
        return sorted(re.findall(r"\d{8}", m.group(1)))

    def load_date(self, dmy: str) -> None:
        """Submit the date form and wait until the table reflects ``dmy``.

        ``dmy`` must be 'DD/MM/YYYY'. Waits on the #fecha value so we never read
        a stale (pre-navigation) table.
        """
        self.page.evaluate(
            """(d) => {
                const el = document.querySelector('#fecha');
                el.value = d;
                document.querySelector('#form-fecha').submit();
            }""",
            dmy,
        )
        self.page.wait_for_load_state("domcontentloaded", timeout=_NAV_TIMEOUT_MS)
        self.page.wait_for_function(
            "(d) => { const f = document.querySelector('#fecha');"
            " return f && f.value === d"
            " && document.querySelectorAll('#datatable tbody tr').length > 0; }",
            arg=dmy,
            timeout=_TABLE_TIMEOUT_MS,
        )
        self._wait_rows_stable()

    def extract_rows(self) -> list[list[str]]:
        """Return every datatable row as a list of trimmed cell-text lists."""
        return self.page.locator(_DATATABLE).evaluate(
            """el => Array.from(el.querySelectorAll('tbody tr'))
                .map(tr => Array.from(tr.querySelectorAll('td'))
                    .map(td => td.textContent.trim()))
                .filter(r => r.length >= 2 && r[0] !== '')"""
        )
