"""Floor pictures for the agent: the drawing's own line work with the code's region ids written on it."""
from __future__ import annotations


def make_tiles(bbox, max_regions: int, regions: list[tuple]) -> list[dict]:
    """Split a floor into tiles holding at most ``max_regions`` regions each. ``regions``: (id, x, y) by centre.
    Deterministic: split the longer side at the median centre; ties by id."""
    regions = sorted(regions, key=lambda r: (r[1], r[2], str(r[0])))
    if len(regions) <= max_regions:
        return [{"bbox": tuple(bbox), "regions": [r[0] for r in regions]}] if regions else []
    x0, y0, x1, y1 = bbox
    axis = 1 if (x1 - x0) >= (y1 - y0) else 2
    ordered = sorted(regions, key=lambda r: (r[axis], str(r[0])))
    half = len(ordered) // 2
    cut = (ordered[half - 1][axis] + ordered[half][axis]) / 2
    a = (x0, y0, cut, y1) if axis == 1 else (x0, y0, x1, cut)
    b = (cut, y0, x1, y1) if axis == 1 else (x0, cut, x1, y1)
    return make_tiles(a, max_regions, ordered[:half]) + make_tiles(b, max_regions, ordered[half:])


def render(tile: dict, drawing, space, f: float, out_png, *, margin_m: float = 2.0, px: int = 1568):
    """Grey line work of the tile area, room texts as drawn, and each asked region's id in red at its centre."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.collections import LineCollection

    ids = set(tile["regions"])
    boxes = [space.regions[i].bbox for i in ids]
    m = margin_m / f
    x0 = min(b[0] for b in boxes) - m; y0 = min(b[1] for b in boxes) - m
    x1 = max(b[2] for b in boxes) + m; y1 = max(b[3] for b in boxes) + m
    segs = [((s[0], s[1]), (s[2], s[3])) for s in drawing.segments
            if min(s[0], s[2]) <= x1 and max(s[0], s[2]) >= x0 and min(s[1], s[3]) <= y1 and max(s[1], s[3]) >= y0]
    w, h = x1 - x0, y1 - y0
    fig = plt.figure(figsize=(px / 100 * (w / max(w, h)), px / 100 * (h / max(w, h))), dpi=100)
    ax = fig.add_axes([0, 0, 1, 1]); ax.set_xlim(x0, x1); ax.set_ylim(y0, y1); ax.set_aspect("equal"); ax.axis("off")
    ax.add_collection(LineCollection(segs, colors="#555555", linewidths=0.4))
    for t in drawing.texts:
        if x0 <= t.x <= x1 and y0 <= t.y <= y1 and t.owner is None and len(t.text) <= 40:
            ax.text(t.x, t.y, t.text.replace("\n", " "), fontsize=5, color="#1a3c8a")
    for i in sorted(ids):
        cx, cy = space.regions[i].centroid
        ax.text(cx, cy, i, fontsize=7, color="red", ha="center", va="center", fontweight="bold",
                bbox=dict(facecolor="white", edgecolor="red", linewidth=0.4, pad=0.6, alpha=0.85))
    fig.savefig(out_png); plt.close(fig)
    return (x0, y0, x1, y1)
