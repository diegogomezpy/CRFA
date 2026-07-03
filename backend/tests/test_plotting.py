"""Unit tests for the shared 3D-surface plotting helpers."""

from crfa.viz import plotting as p


def test_graded_colorscale_light_to_full():
    scale = p.graded_colorscale("#f0b400")
    assert scale[0][0] == 0.0 and scale[1][0] == 1.0
    assert scale[1][1] == "#f0b400"           # high end = full hue
    assert scale[0][1].startswith("rgb(")     # low end = light tint


def test_darken_and_lighten():
    assert p.darken("#ffffff", 1.0) == "rgb(0,0,0)"
    assert p.lighten("#000000", 1.0) == "rgb(255,255,255)"


def test_zrange_ignores_none_and_is_robust():
    # 100 values 0..99 plus a wild outlier -> 2nd/98th percentile clip the tail.
    z = [[float(i) for i in range(100)] + [None, 100000.0]]
    lo, hi = p.zrange([z])
    assert lo < 5 and hi < 200                # outlier clipped, not ~100000
    # Small samples fall back to exact min/max.
    lo2, hi2 = p.zrange([[[1.0, None, 9.0]]])
    assert (lo2, hi2) == (1.0, 9.0)


def test_rib_trace_breaks_at_holes():
    tenors = [1.0, 2.0, 3.0]
    times = [2020.0, 2021.0]
    z = [[10.0, None, 30.0], [11.0, 21.0, 31.0]]
    rib = p.rib_trace(tenors, times, z, name="obs", color="rgb(0,0,0)")
    assert rib.type == "scatter3d" and rib.showlegend is False
    # The None hole is preserved (rib breaks), plus one None separator per date.
    assert list(rib.z).count(None) == 1 + len(times)
    # Real vertices carried through.
    assert 10.0 in rib.z and 31.0 in rib.z
