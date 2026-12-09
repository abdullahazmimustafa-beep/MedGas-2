"""Read-only geometry helpers on dumped drawing records (see dump.py)."""
import math


def xf(p, ins, sx, sy, rot_deg, base=(0.0, 0.0)):
    """Block-space point -> world point for an INSERT (2D)."""
    x, y = (p[0] - base[0]) * sx, (p[1] - base[1]) * sy
    a = math.radians(rot_deg or 0.0)
    c, s = math.cos(a), math.sin(a)
    return (ins[0] + x * c - y * s, ins[1] + x * s + y * c)


def _ent_points(e):
    t = e["t"]
    p = e.get("p")
    if p is None:
        return []
    if t in ("LINE", "LWPOLYLINE", "POLYLINE", "SPLINE", "SOLID", "LEADER"):
        return [tuple(q) for q in p]
    if t in ("CIRCLE", "ARC"):
        r = e.get("r", 0.0)
        return [(p[0] - r, p[1] - r), (p[0] + r, p[1] + r)]
    if t == "ELLIPSE":
        m = e.get("maj", [0, 0])
        r = math.hypot(m[0], m[1])
        return [(p[0] - r, p[1] - r), (p[0] + r, p[1] + r)]
    if t in ("TEXT", "MTEXT", "ATTDEF", "ATTRIB", "POINT"):
        return []  # texts are ignored for the geometric extent on purpose
    return []


def block_points(name, blocks, depth=0, cache=None):
    """Geometry points of a block definition in block space (texts excluded, nested inserts expanded)."""
    if cache is None:
        cache = {}
    if name in cache:
        return cache[name]
    pts = []
    b = blocks.get(name)
    if b is None or depth > 6:
        cache[name] = pts
        return pts
    for e in b["entities"]:
        if e["t"] == "INSERT":
            sub = block_points(e["n"], blocks, depth + 1, cache)
            sb = blocks.get(e["n"], {}).get("base") or (0.0, 0.0)
            pts.extend(xf(q, e["p"], e.get("sx", 1.0), e.get("sy", 1.0), e.get("rot", 0.0), sb) for q in sub)
        else:
            pts.extend(_ent_points(e))
    cache[name] = pts
    return pts


def insert_bbox(e, blocks, cache=None):
    """World bbox (xmin, ymin, xmax, ymax) of an INSERT's geometry, or None if the block is empty."""
    pts = block_points(e["n"], blocks, cache=cache)
    if not pts:
        return None
    base = blocks.get(e["n"], {}).get("base") or (0.0, 0.0)
    w = [xf(q, e["p"], e.get("sx", 1.0), e.get("sy", 1.0), e.get("rot", 0.0), base) for q in pts]
    xs = [q[0] for q in w]
    ys = [q[1] for q in w]
    return (min(xs), min(ys), max(xs), max(ys))


def bbox_center(b):
    return ((b[0] + b[2]) / 2.0, (b[1] + b[3]) / 2.0)


def seg_len(p, q):
    return math.hypot(q[0] - p[0], q[1] - p[1])


def point_seg_dist(p, a, b):
    """Distance from p to segment ab and the projection parameter t in [0, 1]."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    L2 = dx * dx + dy * dy
    if L2 == 0:
        return math.hypot(p[0] - a[0], p[1] - a[1]), 0.0
    t = ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / L2
    t = max(0.0, min(1.0, t))
    return math.hypot(p[0] - (a[0] + t * dx), p[1] - (a[1] + t * dy)), t
