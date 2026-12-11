"""The picture of one standard block of an engine's legend (engine 5.0), for the questions page.

    python legendpic.py <engine bundle dir> <block name> <out.png>   ->  last line of stdout: {"ok": true|false, ...}

The block is drawn from the bundle's own legend drawing (medgas_architect/legend/legend.dxf): its lines, arcs, circles
and polylines as plain line work, texts left out (they are the block's own words, read in the card's options). The
picture depends only on the bundle and the name, so the application keeps it per bundle version.
"""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path


def segments(block, depth=0):
    """Line segments of a block definition in its own coordinates (nested inserts exploded, texts skipped)."""
    segs = []
    for e in block:
        t = e.dxftype()
        try:
            if t == "INSERT" and depth < 4:
                for v in e.virtual_entities():
                    segs.extend(segments([v], depth + 1))
            elif t == "LINE":
                segs.append(((e.dxf.start.x, e.dxf.start.y), (e.dxf.end.x, e.dxf.end.y)))
            elif t in ("LWPOLYLINE", "POLYLINE", "ARC", "CIRCLE", "ELLIPSE", "SPLINE"):
                pts = [(p[0], p[1]) for p in e.flattening(0.01)] if t != "LWPOLYLINE" else None
                if t == "LWPOLYLINE":
                    pts = [(p[0], p[1]) for p in e.get_points("xy")]
                    if e.closed and pts:
                        pts.append(pts[0])
                segs.extend(zip(pts, pts[1:]))
        except Exception:                       # one odd entity never stops the picture
            continue
    return segs


def render(bundle_dir, name, out):
    import ezdxf
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.collections import LineCollection
    doc = ezdxf.readfile(str(Path(bundle_dir) / "medgas_architect" / "legend" / "legend.dxf"))
    if name not in doc.blocks:
        return {"ok": False, "error": "no such block in the legend"}
    segs = [s for s in segments(doc.blocks[name]) if all(math.isfinite(v) for p in s for v in p)]
    if not segs:
        return {"ok": False, "error": "the block has no line work"}
    xs = [v[0] for s in segs for v in s]
    ys = [v[1] for s in segs for v in s]
    w, h = max(xs) - min(xs) or 1.0, max(ys) - min(ys) or 1.0
    fig = plt.figure(figsize=(4, 4 * min(2.0, max(0.4, h / w))), dpi=100)
    ax = fig.add_axes([0.03, 0.03, 0.94, 0.94])
    ax.add_collection(LineCollection(segs, colors="#1f2a30", linewidths=0.7))
    ax.set_xlim(min(xs) - 0.03 * w, max(xs) + 0.03 * w)
    ax.set_ylim(min(ys) - 0.03 * h, max(ys) + 0.03 * h)
    ax.set_aspect("equal")
    ax.axis("off")
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out, dpi=100, facecolor="white")
    plt.close(fig)
    return {"ok": True, "segments": len(segs)}


if __name__ == "__main__":
    try:
        res = render(sys.argv[1], sys.argv[2], sys.argv[3])
    except Exception as ex:
        res = {"ok": False, "error": f"{type(ex).__name__}: {ex}"}
    sys.stdout.write(json.dumps(res) + "\n")
