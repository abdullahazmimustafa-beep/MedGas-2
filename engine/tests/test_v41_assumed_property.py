"""engine 4.1 (task Z), property: for any terminal outside every zone, within zone_snap_m of exactly one zone (the next
one at least zone_snap_margin_ratio times farther) the result is assigned + assumed; otherwise it stays a fix. Two turned
zones at a random gap, drawings in m, cm or mm; the oracle measures distances with its own code."""
import pytest

pytest.importorskip("hypothesis")
from hypothesis import given, settings, strategies as st  # noqa: E402

from medgas_architect.equipment.read import Terminal, assign_zones, snap_settings  # noqa: E402


def _t(i, xy):
    x, y = xy
    return Terminal(i, "BHU O2 MA4 VAC", "O2", (x, y), (x - 0.3, y - 0.1, x + 0.3, y + 0.1), None, "F1", ["O2", "MA4", "VAC"], "name")


def _seg_dist(p, a, b):
    """Point-to-segment distance, written here so the oracle does not share code with the reader."""
    (px, py), (ax, ay), (bx, by) = p, a, b
    dx, dy = bx - ax, by - ay
    L2 = dx * dx + dy * dy
    t = 0.0 if L2 == 0 else max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / L2))
    return ((px - ax - t * dx) ** 2 + (py - ay - t * dy) ** 2) ** 0.5


def _inside(p, ring):
    x, y = p
    c = False
    for (x1, y1), (x2, y2) in zip(ring, ring[1:] + ring[:1]):
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            c = not c
    return c


def _square(cx, cy, half, ang):
    import math
    c, s = math.cos(math.radians(ang)), math.sin(math.radians(ang))
    return [(cx + c * u - s * v, cy + s * u + c * v) for u, v in ((-half, -half), (half, -half), (half, half), (-half, half))]


@settings(max_examples=300, deadline=None, derandomize=True)
@given(scale=st.sampled_from([1.0, 100.0, 1000.0]), ang1=st.floats(0, 90), ang2=st.floats(0, 90),
       gap=st.floats(0.2, 6.0), px=st.floats(-8, 16), py=st.floats(-8, 8))
def test_property_assumed_exactly_when_within_tolerance_of_one_zone(scale, ang1, ang2, gap, px, py):
    """Two turned square zones (4 m sides) at a random gap, a terminal anywhere around them, drawings in m, cm or mm."""
    from shapely.geometry import Polygon
    s = snap_settings()
    r1 = _square(0, 0, 2, ang1)
    r2 = _square(4 + 2 * 2 ** 0.5 + gap, 0, 2, ang2)
    rings = {"Z1": [(x * scale, y * scale) for x, y in r1], "Z2": [(x * scale, y * scale) for x, y in r2]}
    p = (px * scale, py * scale)
    t = _t("T", p)
    assign_zones([t], [], {k: Polygon(v) for k, v in rings.items()}, f=1.0 / scale, snap=s)
    inside = [k for k, v in rings.items() if _inside(p, v)]
    d = sorted((min(_seg_dist(p, a, b) for a, b in zip(v, v[1:] + v[:1])) / scale, k) for k, v in rings.items())
    if inside:
        assert t.zone == inside[0] and not t.assumed
        return
    (d1, k1), (d2, _) = d
    margin = 1e-6
    if d1 <= s["zone_snap_m"] - margin and d2 >= s["zone_snap_margin_ratio"] * d1 + margin and d2 > d1 + margin:
        assert t.zone == k1 and t.assumed and t.assumed["rule"] == "nearest_zone"
    elif d1 > s["zone_snap_m"] + margin or d2 < s["zone_snap_margin_ratio"] * d1 - margin:
        assert t.zone is None and not t.assumed


