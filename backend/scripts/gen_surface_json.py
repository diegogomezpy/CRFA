"""Generate the yield-surface JSON the frontend loads.

Writes to frontend/public/ so the Vite dev server can fetch it directly. When
the API (Step 13) exists, the same crfa.viz.surface.build_surface() will back a
GET endpoint and the frontend will fetch that instead of this static file.

Usage:
    python scripts/gen_surface_json.py [curve]     # default: sovereign_pyg
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from crfa import config  # noqa: E402
from crfa.db import get_connection  # noqa: E402
from crfa.viz.surface import (  # noqa: E402
    CURVE_CONFIGS,
    build_corporate_surface,
    build_surface,
)

_OUT_DIR = Path(__file__).resolve().parents[2] / "frontend" / "public"
_RATINGS = ["AAA", "AA", "A", "BBB"]


def _write(out_name: str, payload: dict) -> None:
    out = _OUT_DIR / out_name
    out.write_text(json.dumps(payload), encoding="utf-8")
    print(f"wrote {out.name}  ({len(payload['dates'])} dates x "
          f"{len(payload['tenor_years'])} tenors, {out.stat().st_size // 1024} KB)")


def main() -> int:
    _OUT_DIR.mkdir(parents=True, exist_ok=True)
    with get_connection(config.DB_PATH) as conn:
        for curve in CURVE_CONFIGS:                      # sovereign / fx / usd
            _write(f"surface_{curve}.json", build_surface(conn, curve))
        for currency in ("PYG", "USD"):                  # corporate NSS per rating
            for rating in _RATINGS:
                payload = build_corporate_surface(conn, currency, rating)
                if payload["dates"]:
                    _write(f"surface_corporate_{currency.lower()}_{rating.lower()}.json",
                           payload)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
