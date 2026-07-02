"""Export each curve surface as a standalone, self-contained interactive HTML file.

Unlike gen_surface_json.py (which feeds the React app), this bundles Plotly + the
data into a single .html you can open directly in any browser — no dev server.

Usage:
    python scripts/export_surface_html.py            # all curves -> ../viz_html/
    python scripts/export_surface_html.py fx_forward
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import plotly.graph_objects as go  # noqa: E402

from crfa import config  # noqa: E402
from crfa.db import get_connection  # noqa: E402
from crfa.viz.surface import CURVE_CONFIGS, build_surface  # noqa: E402

_OUT_DIR = Path(__file__).resolve().parents[2] / "viz_html"


def _figure(payload: dict) -> go.Figure:
    z = [[v if v is not None else None for v in row] for row in payload["z"]]

    surface = go.Surface(
        name="Interpolated surface",
        x=payload["tenor_years"], y=payload["time_years"], z=z,
        colorscale="Viridis",
        cmin=payload.get("color_min"), cmax=payload.get("color_max"),
        opacity=0.88,
        colorbar=dict(title=dict(text=payload["z_label"]), thickness=14, len=0.6),
        contours=dict(z=dict(show=True, usecolormap=True, width=1)),
        hovertemplate=(f"Tenor %{{x:.2f}}y<br>Year %{{y:.2f}}<br>"
                      f"{payload['z_label']}: %{{z:.2f}}<extra></extra>"),
    )

    # Ribs: one polyline per observation date, broken by None between dates.
    rx: list = []
    ry: list = []
    rz: list = []
    for i, t in enumerate(payload["time_years"]):
        for j, ten in enumerate(payload["tenor_years"]):
            rx.append(ten); ry.append(t); rz.append(payload["z"][i][j])
        rx.append(None); ry.append(None); rz.append(None)
    ribs = go.Scatter3d(name="Observed curves", mode="lines", x=rx, y=ry, z=rz,
                        line=dict(color="rgba(10,10,20,0.55)", width=2),
                        hoverinfo="skip")

    fig = go.Figure(data=[surface, ribs])
    fig.update_layout(
        title=f"{payload['label']} — surface over time",
        scene=dict(
            xaxis=dict(title="Tenor (years)"),
            yaxis=dict(title="As-of date (year)", dtick=1),
            zaxis=dict(title=payload["z_label"]),
            camera=dict(eye=dict(x=1.7, y=-1.7, z=0.85)),
            aspectratio=dict(x=1.15, y=1.7, z=0.7),
        ),
        margin=dict(l=0, r=0, t=40, b=0),
        height=780,
    )
    return fig


def main() -> int:
    curves = sys.argv[1:] or list(CURVE_CONFIGS)
    _OUT_DIR.mkdir(parents=True, exist_ok=True)
    with get_connection(config.DB_PATH) as conn:
        for curve in curves:
            payload = build_surface(conn, curve)
            if not payload["dates"]:
                print(f"skip {curve}: no data")
                continue
            out = _OUT_DIR / f"{curve}_surface.html"
            _figure(payload).write_html(str(out), include_plotlyjs=True,
                                        full_html=True)
            print(f"wrote {out}  ({out.stat().st_size // 1024} KB, "
                  f"{len(payload['dates'])} dates)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
