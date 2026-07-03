"""Shared Plotly helpers for the 3D "surface over time" exporters.

Two ingredients give every surface the same look as the sovereign surface:

* a **value-graded colorscale** — colour intensity tracks the z value (a light
  tint at the low end, the full hue at the high end), the multi-series analogue
  of the sovereign's Viridis ramp; and
* **ribs** — one polyline per observation date, broken by ``None`` so they trace
  only the *real* data and never the interpolated/extrapolated hole cells.
"""

from __future__ import annotations

import numpy as np
import plotly.graph_objects as go


def _hex_rgb(hex_color: str) -> tuple[int, int, int]:
    h = hex_color.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def _blend(hex_color: str, toward: tuple[int, int, int], f: float) -> str:
    r, g, b = _hex_rgb(hex_color)
    tr, tg, tb = toward
    return "rgb({},{},{})".format(
        round(r + (tr - r) * f), round(g + (tg - g) * f), round(b + (tb - b) * f))


def lighten(hex_color: str, f: float = 0.8) -> str:
    """Blend a colour toward white (f=1 -> white)."""
    return _blend(hex_color, (255, 255, 255), f)


def darken(hex_color: str, f: float = 0.4) -> str:
    """Blend a colour toward black (f=1 -> black)."""
    return _blend(hex_color, (0, 0, 0), f)


def graded_colorscale(hex_color: str, light: float = 0.82) -> list:
    """A light-tint -> full-hue scale so colour intensity encodes the value."""
    return [[0.0, lighten(hex_color, light)], [1.0, hex_color]]


def zrange(zs, *, robust: bool = True) -> tuple[float | None, float | None]:
    """Colour bounds over one or more z-matrices, ignoring None holes.

    ``robust`` clips to the 2nd/98th percentiles (as the sovereign surface does)
    so a few sparse-market outliers don't wash out the gradient.
    """
    vals = [v for z in zs for row in z for v in row if v is not None]
    if not vals:
        return None, None
    if robust and len(vals) >= 50:
        return (round(float(np.percentile(vals, 2)), 4),
                round(float(np.percentile(vals, 98)), 4))
    return min(vals), max(vals)


def rib_trace(tenors, times, z, *, name: str, color: str, width: int = 2,
              legendgroup: str | None = None) -> go.Scatter3d:
    """Observed-curve ribs: a polyline per date, gaps (None) across hole cells.

    Pass ``legendgroup`` (matching the paired surface) so that deselecting the
    series in the legend hides its ribs too (with ``legend.groupclick`` at its
    default ``"togglegroup"``).
    """
    rx: list = []
    ry: list = []
    rz: list = []
    for i, t in enumerate(times):
        for j, ten in enumerate(tenors):
            rx.append(ten)
            ry.append(t)
            rz.append(z[i][j])          # None here -> the rib breaks (no extrapolation)
        rx.append(None)
        ry.append(None)
        rz.append(None)
    return go.Scatter3d(name=name, mode="lines", x=rx, y=ry, z=rz,
                        line=dict(color=color, width=width),
                        legendgroup=legendgroup,
                        hoverinfo="skip", showlegend=False)
