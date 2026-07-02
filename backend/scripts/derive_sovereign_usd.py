"""Derive the USD sovereign zero curve via CIP (build_order.md Step 4).

Reads the stored PYG sovereign zero + FX forward curves (no network).

Usage:
    python scripts/derive_sovereign_usd.py            # latest sovereign date only
    python scripts/derive_sovereign_usd.py --full     # all sovereign dates
    python scripts/derive_sovereign_usd.py --dates 2026-06-26 2026-05-29
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from crfa import config  # noqa: E402
from crfa.db import get_connection, init_db  # noqa: E402
from crfa.ingestion import sovereign_usd  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description="Derive USD sovereign zero curve (CIP)")
    ap.add_argument("--full", action="store_true", help="all sovereign snapshot dates")
    ap.add_argument("--dates", nargs="+", metavar="YYYY-MM-DD", help="specific dates")
    args = ap.parse_args()

    init_db(config.DB_PATH)
    with get_connection(config.DB_PATH) as conn:
        summary = sovereign_usd.derive(conn, full_history=args.full, dates=args.dates)

    print("\n=== Summary ===")
    for key in ("written", "skipped", "validation_error", "failed"):
        print(f"  {key:17s}: {len(summary[key])}")
    if summary["validation_error"]:
        print("  validation_error:", summary["validation_error"][:20])
    if summary["failed"]:
        print("  failed:", summary["failed"][:20])
    return 1 if summary["failed"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
