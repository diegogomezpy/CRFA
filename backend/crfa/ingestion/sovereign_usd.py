"""Derive the USD sovereign zero curve via covered interest rate parity (Step 4).

No scraping — computed from the stored PYG sovereign zero curve and the FX
forward curve. Per data/sources.md:

    r_USD(τ) = [ (1 + r_PYG(τ))^τ / (F(τ) / S) ]^(1/τ) - 1

where r_PYG(τ) is the PYG zero rate (decimal) at tenor τ (years), F(τ) is the
forward PYG/USD price at that tenor, and S is the spot (F at day 1). Annual
compounding, consistent with the EAY convention (decisions.md).

Coverage is bounded to 3 years (1,095 days) by the FX forward curve; beyond
that the pricing engine proxies from the USD AA corporate curve (Step 10).

For each PYG sovereign snapshot we align the FX forward snapshot on-or-before
that date (the FX series was ingested sovereign-aligned in Step 3). The derived
curve is stored under the sovereign snapshot's as_of_date.

Two derivations live here:

* ``derive_curve`` — the raw point-wise CIP primitive. Correct in the mean, but
  numerically unstable at the ultra-short end (annualizing a few-day forward
  premium via ``^(1/τ)`` amplifies FX-quote rounding into a sawtooth), which is
  why it is only safe on the latest, cleanest snapshot.
* ``derive_curve_smoothed`` — the production derivation used for **all** snapshots,
  latest and historical. It works on the *basis* p(τ) = r_PYG(τ) − r_USD(τ),
  which is smooth well beyond the noisy short end, then (a) bootstraps the short
  end by holding the basis flat at its first reliable tenor and (b) applies a
  light Savitzky–Golay smooth. This removes the sawtooth without distorting the
  genuine curve level — including the *negative* local-USD rates that legitimately
  appear in low-rate periods (e.g. 2020-22, when PYG rates fell near zero while
  forwards implied little PYG depreciation). Historical snapshots are validated
  with a relaxed band that permits those negatives; the latest snapshot keeps the
  strict positive/increasing checks pricing relies on.
"""

from __future__ import annotations

import math
import sqlite3

import numpy as np
from scipy.signal import savgol_filter

from crfa.ingestion.common import (
    log_metadata,
    successful_as_of_dates,
    write_snapshot,
)

CURVE_TYPE = "sovereign_usd_zero"
TABLE = "sovereign_usd_zero"
PYG_TABLE = "sovereign_pyg_zero"
FX_TABLE = "fx_forward"
COLUMNS = ["as_of_date", "plazo_days", "yield_pct"]

MAX_TENOR_DAYS = 1095
EXPECTED_ROWS = 1095
_MIN_TENOR_POINTS = 30
_MAX_YIELD_PCT = 20.0
_MIN_YIELD_PCT_HIST = -8.0        # historical curves may be genuinely negative

# Smoothing controls (see derive_curve_smoothed).
SHORT_CUTOFF_DAYS = 60            # below this the basis is bootstrapped flat
SMOOTH_WINDOW = 121              # Savitzky–Golay window (~4 months of tenor)
SMOOTH_POLY = 2


# --- Pure derivation / validation -------------------------------------------

def derive_curve(pyg_by_day: dict[int, float],
                 fx_by_day: dict[int, float]) -> dict[int, float]:
    """Raw point-wise CIP USD zero yields (%). {day: pyg_yield_pct}, {day: fx_price}."""
    spot = fx_by_day.get(1)
    if not spot:
        return {}
    out: dict[int, float] = {}
    for day in range(1, MAX_TENOR_DAYS + 1):
        if day not in pyg_by_day or day not in fx_by_day:
            continue
        r_pyg = pyg_by_day[day] / 100.0
        ratio = fx_by_day[day] / spot          # F(τ)/S, the forward premium
        tau = day / 365.0
        base = (1.0 + r_pyg) ** tau / ratio
        if base <= 0:
            continue
        r_usd = base ** (1.0 / tau) - 1.0
        out[day] = round(r_usd * 100.0, 6)
    return out


def _odd_window(target: int, n: int) -> int:
    """Largest odd Savitzky–Golay window <= target and < n (0 if too short)."""
    w = min(target, n if n % 2 else n - 1)
    if w % 2 == 0:
        w -= 1
    return w if w >= 5 else 0


def derive_curve_smoothed(
    pyg_by_day: dict[int, float],
    fx_by_day: dict[int, float],
    *,
    cutoff_days: int = SHORT_CUTOFF_DAYS,
    window: int = SMOOTH_WINDOW,
    poly: int = SMOOTH_POLY,
) -> dict[int, float]:
    """Production USD zero derivation: basis-smoothed with short-end bootstrap.

    Steps: raw CIP → basis p(day)=r_PYG−r_USD → hold p flat below ``cutoff_days``
    (the short end is unreliable) → light Savitzky–Golay smooth → r_USD = r_PYG − p.
    Preserves genuine level (incl. negatives) while removing the short-end sawtooth.
    """
    raw = derive_curve(pyg_by_day, fx_by_day)
    if len(raw) < _MIN_TENOR_POINTS:
        return {}
    days = sorted(raw)
    basis = np.array([pyg_by_day[d] - raw[d] for d in days])  # in %

    # Bootstrap: hold the basis flat at the first tenor >= cutoff (or the first
    # available tenor if the curve is shorter than the cutoff).
    ci = next((i for i, d in enumerate(days) if d >= cutoff_days), 0)
    basis[:ci] = basis[ci]

    w = _odd_window(window, len(basis))
    if w:
        basis = savgol_filter(basis, w, poly)

    return {d: round(pyg_by_day[d] - float(basis[i]), 4) for i, d in enumerate(days)}


def validate(usd: dict[int, float], pyg_by_day: dict[int, float], *,
             strict: bool = True) -> tuple[bool, str | None]:
    n = len(usd)
    if n < _MIN_TENOR_POINTS:
        return False, f"too few tenor points ({n})"

    days = sorted(usd)
    if days != list(range(1, n + 1)):
        return False, f"plazo_days not contiguous from 1 (n={n}, max={days[-1]})"

    # Latest snapshot must be strictly positive (pricing uses it); historical
    # snapshots may be genuinely negative in low-rate periods, but a value below
    # the historical floor signals a residual numerical blowup, not real data.
    lo = 0.0 if strict else _MIN_YIELD_PCT_HIST
    if not all(lo < v < _MAX_YIELD_PCT for v in usd.values()):
        bad = [(d, v) for d, v in usd.items() if not (lo < v < _MAX_YIELD_PCT)]
        return False, f"USD yields out of range ({lo}, {_MAX_YIELD_PCT}): {bad[:5]}"

    # Derived USD yields must be materially lower than PYG at equivalent tenors
    # (compare beyond the very short end, where F≈S makes USD≈PYG by construction).
    comp = [(usd[d], pyg_by_day[d]) for d in usd if d >= 180 and d in pyg_by_day]
    if comp:
        mu_usd = sum(u for u, _ in comp) / len(comp)
        mu_pyg = sum(p for _, p in comp) / len(comp)
        if mu_usd >= mu_pyg:
            return False, "USD not materially lower than PYG"

    if strict:
        if n != EXPECTED_ROWS:
            return False, f"expected {EXPECTED_ROWS} tenor points, got {n}"
        short = [usd[d] for d in usd if 1 <= d <= 180]
        long = [usd[d] for d in usd if 900 <= d <= 1095]
        if short and long and (sum(long) / len(long)) <= (sum(short) / len(short)):
            return False, "curve not broadly increasing"

    return True, None


# --- DB access helpers ------------------------------------------------------

def _pyg_snapshot(conn, as_of_date) -> dict[int, float]:
    rows = conn.execute(
        f"SELECT plazo_days, yield_pct FROM {PYG_TABLE} "
        f"WHERE as_of_date = ? AND plazo_days <= ?",
        (as_of_date, MAX_TENOR_DAYS),
    ).fetchall()
    return {r[0]: r[1] for r in rows}


def _aligned_fx_date(conn, as_of_date) -> str | None:
    """The FX forward snapshot on-or-before ``as_of_date``."""
    row = conn.execute(
        f"SELECT MAX(as_of_date) FROM {FX_TABLE} WHERE as_of_date <= ?",
        (as_of_date,),
    ).fetchone()
    return row[0] if row and row[0] else None


def _fx_snapshot(conn, fx_date) -> dict[int, float]:
    rows = conn.execute(
        f"SELECT plazo_days, cotizacion_pygusd FROM {FX_TABLE} WHERE as_of_date = ?",
        (fx_date,),
    ).fetchall()
    return {r[0]: r[1] for r in rows}


def _target_dates(conn, full_history, dates):
    all_sov = [r[0] for r in conn.execute(
        f"SELECT DISTINCT as_of_date FROM {PYG_TABLE} ORDER BY as_of_date")]
    if dates:
        wanted = set(dates)
        return [d for d in all_sov if d in wanted]
    if full_history:
        return all_sov
    return [all_sov[-1]] if all_sov else []


# --- Orchestration ----------------------------------------------------------

def derive(
    conn: sqlite3.Connection,
    *,
    full_history: bool = False,
    dates: list[str] | None = None,
    progress=print,
) -> dict:
    """Derive and store the USD sovereign zero curve for the target sovereign dates."""
    summary = {"written": [], "skipped": [], "validation_error": [], "failed": []}

    all_sov = [r[0] for r in conn.execute(
        f"SELECT DISTINCT as_of_date FROM {PYG_TABLE} ORDER BY as_of_date")]
    latest = all_sov[-1] if all_sov else None
    targets = _target_dates(conn, full_history, dates)
    done = successful_as_of_dates(conn, CURVE_TYPE)
    progress(f"{len(all_sov)} sovereign dates; {len(targets)} targeted")

    for i, sd in enumerate(targets, 1):
        strict = sd == latest
        if sd in done:
            summary["skipped"].append(sd)
            continue

        pyg = _pyg_snapshot(conn, sd)
        fx_date = _aligned_fx_date(conn, sd)
        if not fx_date:
            summary["failed"].append(sd)
            log_metadata(conn, as_of_date=sd, curve_type=CURVE_TYPE, source_url=None,
                         row_count=None, status="FAILED",
                         notes="no FX forward snapshot on-or-before this date")
            progress(f"[{i}/{len(targets)}] {sd} FAILED — no aligned FX")
            continue

        usd = derive_curve_smoothed(pyg, _fx_snapshot(conn, fx_date))
        ok, reason = validate(usd, pyg, strict=strict)
        if not ok:
            summary["validation_error"].append(sd)
            log_metadata(conn, as_of_date=sd, curve_type=CURVE_TYPE, source_url=None,
                         row_count=len(usd), status="VALIDATION_ERROR", notes=reason)
            progress(f"[{i}/{len(targets)}] {sd} VALIDATION_ERROR: {reason}")
            continue

        rows = [(sd, day, yld) for day, yld in sorted(usd.items())]
        inserted = write_snapshot(conn, TABLE, COLUMNS, rows)
        summary["written"].append(sd)
        parts = ["basis-smoothed (short-end bootstrap)"]
        if fx_date != sd:
            parts.append(f"FX aligned from {fx_date}")
        if min(usd.values()) < 0:
            parts.append(f"min {min(usd.values()):.2f}% (negative local-USD, low-rate period)")
        note = "; ".join(parts)
        log_metadata(conn, as_of_date=sd, curve_type=CURVE_TYPE, source_url=None,
                     row_count=len(usd), status="SUCCESS", notes=note)
        progress(f"[{i}/{len(targets)}] {sd} SUCCESS — {inserted} rows"
                 + (f" ({note})" if note else ""))

    return summary
