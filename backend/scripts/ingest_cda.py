"""Run the BCP CDA deposit-rate ingestion (build_order.md Step 6).

Downloads Curva_CDA.xlsx (one file = full monthly history, both currencies) and
ingests every CDA_ML_*/CDA_ME_* sheet.

Usage:
    python scripts/ingest_cda.py                 # download + ingest
    python scripts/ingest_cda.py --xlsx PATH     # use a local file (no download)
    python scripts/ingest_cda.py --headed
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from crfa import config  # noqa: E402
from crfa.db import get_connection, init_db  # noqa: E402
from crfa.ingestion import cda  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description="Ingest BCP CDA deposit rates")
    ap.add_argument("--xlsx", help="use a local Curva_CDA.xlsx instead of downloading")
    ap.add_argument("--headed", action="store_true", help="run with a visible browser")
    args = ap.parse_args()

    init_db(config.DB_PATH)
    with get_connection(config.DB_PATH) as conn:
        summary = cda.ingest(conn, xlsx_path=args.xlsx, headless=not args.headed)

    print("\n=== Summary ===")
    print(f"  written snapshots : {len(summary['written'])}")
    print(f"  validation_error  : {len(summary['validation_error'])}")
    print(f"  failed            : {summary['failed']}")
    return 1 if summary["failed"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
