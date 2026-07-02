"""Run the PYG/USD FX forward curve ingestion (build_order.md Step 3).

Usage:
    python scripts/ingest_fx_forward.py               # latest snapshot only
    python scripts/ingest_fx_forward.py --full        # sovereign-aligned history (CIP set)
    python scripts/ingest_fx_forward.py --all-daily   # every daily snapshot (~2081)
    python scripts/ingest_fx_forward.py --dates 20260626 20260529
    python scripts/ingest_fx_forward.py --headed
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from crfa import config  # noqa: E402
from crfa.db import get_connection, init_db  # noqa: E402
from crfa.ingestion import fx_forward  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description="Ingest BCP PYG/USD FX forward curve")
    ap.add_argument("--full", action="store_true",
                    help="pull the sovereign-aligned history (Phase 1 CIP set)")
    ap.add_argument("--all-daily", action="store_true",
                    help="pull every daily snapshot the site exposes (~2081)")
    ap.add_argument("--dates", nargs="+", metavar="YYYYMMDD", help="specific dates")
    ap.add_argument("--headed", action="store_true", help="run with a visible browser")
    args = ap.parse_args()

    init_db(config.DB_PATH)
    with get_connection(config.DB_PATH) as conn:
        summary = fx_forward.ingest(
            conn, full_history=args.full, all_daily=args.all_daily,
            dates=args.dates, headless=not args.headed,
        )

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
