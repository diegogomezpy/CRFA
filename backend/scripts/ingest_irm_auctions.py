"""Run the BCP IRM/LRM auction ingestion.

Usage:
    python scripts/ingest_irm_auctions.py               # latest auction only
    python scripts/ingest_irm_auctions.py --full        # full history (~1233 auctions)
    python scripts/ingest_irm_auctions.py --dates 20230125 20230223
    python scripts/ingest_irm_auctions.py --headed
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from crfa import config  # noqa: E402
from crfa.db import get_connection, init_db  # noqa: E402
from crfa.ingestion import irm_auctions  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description="Ingest BCP IRM/LRM auction results")
    ap.add_argument("--full", action="store_true",
                    help="pull full modern-era history (>= --since)")
    ap.add_argument("--since", default=irm_auctions.MODERN_SINCE, metavar="YYYYMMDD",
                    help=f"earliest date for --full (default {irm_auctions.MODERN_SINCE}, "
                         "when the modern adjudication format begins)")
    ap.add_argument("--dates", nargs="+", metavar="YYYYMMDD", help="specific auction dates")
    ap.add_argument("--headed", action="store_true", help="run with a visible browser")
    args = ap.parse_args()

    init_db(config.DB_PATH)
    with get_connection(config.DB_PATH) as conn:
        summary = irm_auctions.ingest(
            conn, full_history=args.full, dates=args.dates,
            since=args.since, headless=not args.headed
        )

    print("\n=== Summary ===")
    for key in ("written", "skipped", "skipped_legacy", "validation_error", "failed"):
        print(f"  {key:17s}: {len(summary[key])}")
    if summary["failed"]:
        print("  failed:", summary["failed"][:20])
    return 1 if summary["failed"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
