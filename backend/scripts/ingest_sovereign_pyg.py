"""Run the PYG sovereign zero curve ingestion (build_order.md Step 2).

Usage:
    python scripts/ingest_sovereign_pyg.py               # latest snapshot only
    python scripts/ingest_sovereign_pyg.py --full        # full history (first run)
    python scripts/ingest_sovereign_pyg.py --dates 20260626 20260529
    python scripts/ingest_sovereign_pyg.py --headed      # show the browser
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from crfa import config  # noqa: E402
from crfa.db import get_connection, init_db  # noqa: E402
from crfa.ingestion import sovereign_pyg  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description="Ingest BCP PYG sovereign zero curve")
    ap.add_argument("--full", action="store_true", help="pull full available history")
    ap.add_argument("--dates", nargs="+", metavar="YYYYMMDD",
                    help="specific snapshot dates to pull")
    ap.add_argument("--headed", action="store_true", help="run with a visible browser")
    args = ap.parse_args()

    init_db(config.DB_PATH)  # ensure schema exists
    with get_connection(config.DB_PATH) as conn:
        summary = sovereign_pyg.ingest(
            conn,
            full_history=args.full,
            dates=args.dates,
            headless=not args.headed,
        )

    print("\n=== Summary ===")
    for key in ("written", "skipped", "validation_error", "failed"):
        print(f"  {key:17s}: {len(summary[key])}")
    if summary["validation_error"]:
        print("  validation_error dates:", summary["validation_error"])
    if summary["failed"]:
        print("  failed dates:", summary["failed"])
    return 1 if summary["failed"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
