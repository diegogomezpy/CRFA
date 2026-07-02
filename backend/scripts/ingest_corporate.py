"""Run the Superintendency corporate NSS curve ingestion (build_order.md Step 5).

Captures the embedded Oracle DV dashboard's data API to get the latest PYG + USD
corporate zero curves.

Usage:
    python scripts/ingest_corporate.py            # latest published period
    python scripts/ingest_corporate.py --headed
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from crfa import config  # noqa: E402
from crfa.db import get_connection, init_db  # noqa: E402
from crfa.ingestion import corporate  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description="Ingest BCP corporate NSS curves (PYG+USD)")
    ap.add_argument("--headed", action="store_true", help="run with a visible browser")
    args = ap.parse_args()

    init_db(config.DB_PATH)
    with get_connection(config.DB_PATH) as conn:
        summary = corporate.scrape(conn, headless=not args.headed)

    print("\n=== Summary ===")
    for key in ("written", "skipped", "validation_error", "failed"):
        print(f"  {key:17s}: {summary[key]}")
    return 1 if summary["failed"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
