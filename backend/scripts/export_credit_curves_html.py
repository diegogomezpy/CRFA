"""Export the corporate credit yield curves as a standalone interactive HTML.

Two panels (PYG, USD), one line per rating (AAA/AA/A/BBB). Self-contained Plotly.

Usage:
    python scripts/export_credit_curves_html.py
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import plotly.graph_objects as go  # noqa: E402
from plotly.subplots import make_subplots  # noqa: E402

from crfa import config  # noqa: E402
from crfa.db import get_connection  # noqa: E402
from crfa.viz.credit_curves import build_credit_curves  # noqa: E402

_OUT = Path(__file__).resolve().parents[2] / "viz_html" / "corporate_credit_curves.html"
_COLORS = {"AAA": "#f0b400", "AA": "#2d6cdf", "A": "#111827", "BBB": "#8a8f98"}


def main() -> int:
    with get_connection(config.DB_PATH) as conn:
        payload = build_credit_curves(conn)
    if not payload["as_of"]:
        print("no corporate curves in DB")
        return 1

    currencies = [c for c in ("PYG", "USD") if c in payload["currencies"]]
    fig = make_subplots(rows=1, cols=len(currencies),
                        subplot_titles=[f"{c} corporate" for c in currencies],
                        horizontal_spacing=0.08)
    for col, cur in enumerate(currencies, 1):
        for rating, s in payload["currencies"][cur].items():
            fig.add_trace(go.Scatter(
                x=s["tenor_years"], y=s["rate_pct"], mode="lines+markers",
                name=rating, legendgroup=rating, showlegend=(col == 1),
                line=dict(color=_COLORS.get(rating), width=2),
                marker=dict(size=4),
                hovertemplate=f"{cur} {rating}<br>%{{x}}y: %{{y:.2f}}%<extra></extra>",
            ), row=1, col=col)
        fig.update_xaxes(title_text="Tenor (years)", row=1, col=col)
        fig.update_yaxes(title_text="Zero-coupon yield (%)", row=1, col=col, ticksuffix="%")

    fig.update_layout(
        title=f"Corporate NSS credit curves — {payload['as_of']} "
              f"(lower rating → higher yield)",
        height=560, legend_title_text="Rating", template="plotly_white",
        margin=dict(l=60, r=30, t=70, b=50),
    )
    _OUT.parent.mkdir(parents=True, exist_ok=True)
    fig.write_html(str(_OUT), include_plotlyjs=True, full_html=True)
    print(f"wrote {_OUT}  ({_OUT.stat().st_size // 1024} KB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
