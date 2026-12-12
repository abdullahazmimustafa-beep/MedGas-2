"""Vector extraction: one pass over a DXF that returns plain, normalised records.

Interface: ``extract(path) -> Drawing``. Everything downstream works on ``Drawing`` only, never on ezdxf
objects, so the understanding rules can be tested on synthetic drawings built in memory (``Drawing``
is also constructible directly).

What is normalised
- INSERTs are expanded recursively (nested, rotated, scaled, mirrored) with ezdxf ``virtual_entities``;
  every instance, nested or not, becomes a ``BlockInstance`` in world coordinates with its parent chain.
- A block **family** is the block name with exporter ids stripped (configurable regexes); a block
  **signature** is a hash of the definition's own geometry (entity types and rounded local extents),
  so differently named copies of one symbol (typical of Revit exports) fall in one group, and one name
  reused for different geometry does not.
- Line work is kept as 2-D segments with its layer; arcs and circles are polygonised.
- Texts (TEXT, MTEXT, ATTRIB values, MULTILEADER text) become ``Text`` records with height.
Order: entities are visited in file order; every output list is then sorted by a stable key, so the
result does not depend on entity order (tested).
"""
from __future__ import annotations

import hashlib
import json
import math
import re
from dataclasses import dataclass, field, asdict
from pathlib import Path

CONFIG = Path(__file__).resolve().parent.parent / "config"


def conventions():
    return json.loads((CONFIG / "conventions.json").read_text(encoding="utf-8"))


@dataclass
class BlockInstance:
    id: str
    name: str
    family: str
    signature: str
    layer: str
    x: float
    y: float
    rotation: float
    sx: float
    sy: float
    bbox: tuple           # world (xmin, ymin, xmax, ymax)
    obb: tuple            # (cx, cy, long, short, angle_deg) of the world footprint
    depth: int            # 0 = top level
    parent: str | None
    attribs: dict = field(default_factory=dict)
    handle: str = ""

    @property
    def centre(self):
        return ((self.bbox[0] + self.bbox[2]) / 2, (self.bbox[1] + self.bbox[3]) / 2)


@dataclass
class Text:
    id: str
    text: str
    layer: str
    x: float
    y: float
    height: float
    handle: str = ""
    owner: str | None = None   # block instance id when the text came from a block


@dataclass
class Drawing:
    source: str
    insunits: int
    blocks: list            # [BlockInstance]
    texts: list             # [Text]
    segments: list          # [(x1, y1, x2, y2, layer, owner_or_None)]
    hatches: list           # [(layer, pattern, [(x, y), ...] outer ring, owner_or_None)]
    layers: dict            # name -> entity count
    extents: tuple
    arcs: list = field(default_factory=list)   # 5.0: [(cx, cy, r, x0, y0, x1, y1, sweep_deg, layer, owner_or_None)]

    def to_json(self):
        return {"source": self.source, "insunits": self.insunits, "extents": self.extents, "layers": self.layers,
                "blocks": [asdict(b) for b in self.blocks], "texts": [asdict(t) for t in self.texts],
                "segments": self.segments, "hatches": self.hatches, "arcs": self.arcs}

    @staticmethod
    def from_json(d):
        return Drawing(d["source"], d["insunits"], [BlockInstance(**b) for b in d["blocks"]],
                       [Text(**t) for t in d["texts"]], [tuple(s) for s in d["segments"]],
                       [tuple(h) for h in d["hatches"]], d["layers"], tuple(d["extents"]),
                       [tuple(a) for a in d.get("arcs", [])])


_NORMALISERS = None


def family_of(name: str) -> str:
    """Block name without exporter ids or floor suffixes (configurable; see conventions.json)."""
    global _NORMALISERS
    if _NORMALISERS is None:
        _NORMALISERS = [re.compile(p, re.I) for p in conventions()["block_name_normalisers"]]
    out = name.strip()
    for _ in range(3):
        before = out
        for rx in _NORMALISERS:
            if rx.fullmatch(out):
                return "*anonymous"
            out = rx.sub("", out).strip(" -_")
        if out == before:
            break
    return out or name


def obb_of(points):
    """Minimum-area rectangle of a point set: (cx, cy, long, short, angle). Exact on rectangles."""
    from shapely.geometry import MultiPoint
    if len(points) < 3:
        xs = [p[0] for p in points] or [0]
        ys = [p[1] for p in points] or [0]
        return ((min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2, max(xs) - min(xs), max(ys) - min(ys), 0.0)
    rect = MultiPoint(points).minimum_rotated_rectangle
    if rect.geom_type != "Polygon":
        xs, ys = zip(*points)
        return ((min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2, max(xs) - min(xs), max(ys) - min(ys), 0.0)
    c = list(rect.exterior.coords)[:4]
    e1 = math.dist(c[0], c[1]); e2 = math.dist(c[1], c[2])
    a, b = (c[0], c[1]) if e1 >= e2 else (c[1], c[2])
    ang = math.degrees(math.atan2(b[1] - a[1], b[0] - a[0])) % 180.0
    cen = rect.centroid
    return (cen.x, cen.y, max(e1, e2), min(e1, e2), round(ang, 3) % 180.0)


def _poly_arc(cx, cy, r, a0, a1, step_deg=15):
    a0, a1 = math.radians(a0), math.radians(a1)
    while a1 <= a0:
        a1 += 2 * math.pi
    n = max(2, int(math.degrees(a1 - a0) / step_deg) + 1)
    return [(cx + r * math.cos(a0 + (a1 - a0) * i / (n - 1)), cy + r * math.sin(a0 + (a1 - a0) * i / (n - 1)))
            for i in range(n)]


def _entity_points_segments(e):
    """(points, segments) of one primitive entity in world coordinates. Unknown types return empty."""
    t = e.dxftype()
    pts, segs = [], []
    try:
        if t == "LINE":
            a, b = e.dxf.start, e.dxf.end
            segs.append((a.x, a.y, b.x, b.y)); pts += [(a.x, a.y), (b.x, b.y)]
        elif t in ("LWPOLYLINE", "POLYLINE"):
            if t == "LWPOLYLINE":
                # A Vec3 is indexable, but slicing it raises TypeError in ezdxf 1.4.
                vs = [(v.x, v.y) for v in e.vertices_in_wcs()]
                closed = e.closed
            else:
                vs = [(v.x, v.y) for v in e.points_in_wcs()]
                closed = e.is_closed
            if closed and len(vs) > 2:
                vs = vs + [vs[0]]
            for p, q in zip(vs, vs[1:]):
                segs.append((p[0], p[1], q[0], q[1]))
            pts += vs
        elif t == "ARC":
            c = e.dxf.center; ex = e.dxf.extrusion
            a0, a1 = (e.dxf.start_angle, e.dxf.end_angle)
            vs = _poly_arc(c.x, c.y, e.dxf.radius, a0, a1)
            if ex.z < 0:
                vs = [(-x, y) for x, y in vs]
            segs += [(p[0], p[1], q[0], q[1]) for p, q in zip(vs, vs[1:])]; pts += vs
        elif t == "CIRCLE":
            c = e.dxf.center
            vs = _poly_arc(c.x, c.y, e.dxf.radius, 0, 360, 30)
            if e.dxf.extrusion.z < 0:
                vs = [(-x, y) for x, y in vs]
            segs += [(p[0], p[1], q[0], q[1]) for p, q in zip(vs, vs[1:])]; pts += vs
        elif t in ("ELLIPSE", "SPLINE"):
            vs = [(p.x, p.y) for p in e.flattening(0.05)]
            segs += [(p[0], p[1], q[0], q[1]) for p, q in zip(vs, vs[1:])]; pts += vs
        elif t in ("SOLID", "TRACE", "3DFACE"):
            # SOLID and TRACE vertices use OCS. The 3DFACE accessor already returns WCS.
            pts.extend((v.x, v.y) for v in e.wcs_vertices())
        elif t == "POINT":
            pts.append((e.dxf.location.x, e.dxf.location.y))
    except Exception:
        return [], []
    return pts, segs


def _text_of(e):
    t = e.dxftype()
    try:
        if t == "TEXT" or t == "ATTRIB":
            return e.dxf.text, e.ocs().to_wcs(e.dxf.insert), e.dxf.height
        if t == "MTEXT":
            return e.plain_text(), e.dxf.insert, e.dxf.char_height
        if t == "MULTILEADER":
            ctx = e.context
            if ctx.mtext is not None:
                from ezdxf.tools.text import plain_mtext
                return plain_mtext(ctx.mtext.default_content), ctx.mtext.insert, ctx.char_height
    except Exception:
        return None
    return None


def _hatch_ring(e):
    try:
        best = None
        for path in e.paths:
            if hasattr(path, "vertices"):
                vs = [(v[0], v[1]) for v in path.vertices]
            else:
                vs = []
                for edge in path.edges:
                    if hasattr(edge, "start") and hasattr(edge, "end") and not hasattr(edge, "radius"):
                        vs.append((edge.start[0], edge.start[1]))
                    elif hasattr(edge, "center") and hasattr(edge, "radius") and hasattr(edge, "start_angle"):
                        vs += _poly_arc(edge.center[0], edge.center[1], edge.radius, edge.start_angle, edge.end_angle)
            if len(vs) >= 3:
                area = abs(sum(vs[i][0] * vs[i - 1][1] - vs[i - 1][0] * vs[i][1] for i in range(len(vs)))) / 2
                if best is None or area > best[0]:
                    best = (area, vs)
        if best:
            ocs = e.ocs()
            return [(w.x, w.y) for w in (ocs.to_wcs((x, y, e.dxf.elevation.z)) for x, y in best[1])]
        return None
    except Exception:
        return None


_SIG_CACHE: dict = {}


def block_signature(doc, name):
    """Geometry hash of a block definition: entity type counts plus local extents rounded to 1/1000 of
    the larger side. Stable across renamed copies; independent of the name."""
    if name in _SIG_CACHE:
        return _SIG_CACHE[name]
    try:
        blk = doc.blocks.get(name)
        counts = {}
        xs, ys = [], []
        for e in blk:
            counts[e.dxftype()] = counts.get(e.dxftype(), 0) + 1
            p, _ = _entity_points_segments(e)
            for x, y in p:
                xs.append(x); ys.append(y)
        w = (max(xs) - min(xs)) if xs else 0.0
        h = (max(ys) - min(ys)) if ys else 0.0
        q = max(w, h, 1e-9) / 1000.0
        key = json.dumps([sorted(counts.items()), round(w / q), round(h / q), round(w, 3), round(h, 3)])
        sig = hashlib.sha1(key.encode()).hexdigest()[:12]
    except Exception:
        sig = "unknown"
    _SIG_CACHE[name] = sig
    return sig


def insert_occurrences(e):
    """Unique grid positions in DXF row-major order. A zero spacing collapses that axis."""
    if e.mcount <= 1:
        yield e, ""
        return
    columns = e.dxf.column_count if e.dxf.column_spacing else 1
    for number, copy in enumerate(e.multi_insert()):
        row, column = divmod(number, columns)
        yield copy, f":r{row}c{column}"


def child_entities(e):
    """World-space children and their local occurrence IDs.

    A nested array must be expanded before the parent transform. Transforming the first
    INSERT and then applying the original spacing loses the parent's scale and reflection.
    """
    for i, child in enumerate(e.virtual_entities()):
        if child.dxftype() != "INSERT":
            yield child, ""
            continue
        source = child.source_of_copy
        key = (source.dxf.handle if source is not None else None) or f"child{i}"
        if source is not None and source.mcount > 1:
            mat = e.matrix44()
            for instance, suffix in insert_occurrences(source):
                instance.transform(mat)
                yield instance, key + suffix
        else:
            yield child, key


def extract(path, *, max_depth=6) -> Drawing:
    import ezdxf
    _SIG_CACHE.clear()
    doc = ezdxf.readfile(str(path))
    msp = doc.modelspace()
    blocks, texts, segs, hatches, arcs = [], [], [], [], []
    layers = {}
    counter = {"b": 0, "t": 0}

    def visit(e, depth, parent, inherited_layer, path_id=""):
        t = e.dxftype()
        layer = e.dxf.get("layer", "0")
        if layer == "0" and inherited_layer:
            layer = inherited_layer          # entities on layer 0 inside a block take the INSERT's layer
        layers[layer] = layers.get(layer, 0) + 1
        if t == "INSERT":
            counter["b"] += 1
            bid = f"B{counter['b']}"
            name = e.dxf.name
            pts_all = []
            children = []
            try:
                children = list(child_entities(e))
            except Exception:
                children = []
            for c, _ in children:
                p, _ = _entity_points_segments(c)
                pts_all += p
            ins = e.ocs().to_wcs(e.dxf.insert)
            if not pts_all:
                pts_all = [(ins.x, ins.y)]
            xs = [p[0] for p in pts_all]; ys = [p[1] for p in pts_all]
            attribs = {}
            for a in getattr(e, "attribs", []):
                try:
                    attribs[a.dxf.tag] = a.dxf.text
                except Exception:
                    pass
            blocks.append(BlockInstance(
                id=bid, name=name, family=family_of(name), signature=block_signature(doc, name), layer=layer,
                x=ins.x, y=ins.y, rotation=float(e.dxf.get("rotation", 0.0)),
                sx=float(e.dxf.get("xscale", 1.0)), sy=float(e.dxf.get("yscale", 1.0)),
                bbox=(min(xs), min(ys), max(xs), max(ys)), obb=obb_of(_thin(pts_all)), depth=depth, parent=parent,
                attribs=attribs, handle=path_id or e.dxf.handle or ""))
            for a in getattr(e, "attribs", []):
                tx = _text_of(a)
                if tx and tx[0].strip():
                    counter["t"] += 1
                    texts.append(Text(f"T{counter['t']}", tx[0].strip(), layer, tx[1].x, tx[1].y, float(tx[2] or 0), a.dxf.handle or "", bid))
            if depth < max_depth:
                for c, key in children:
                    visit(c, depth + 1, bid, layer, f"{path_id}/{key}" if key else "")
            return
        tx = _text_of(e) if t in ("TEXT", "MTEXT", "MULTILEADER") else None
        if tx is not None:
            if tx[0] and tx[0].strip():
                counter["t"] += 1
                texts.append(Text(f"T{counter['t']}", tx[0].strip(), layer, tx[1].x, tx[1].y, float(tx[2] or 0),
                                  e.dxf.get("handle", "") or "", parent))
            return
        if t == "HATCH":
            ring = _hatch_ring(e)
            if ring:
                hatches.append((layer, e.dxf.get("pattern_name", ""), [tuple(map(float, p)) for p in ring], parent))
            return
        _, s = _entity_points_segments(e)
        for a in s:
            if a[0] != a[2] or a[1] != a[3]:
                segs.append((a[0], a[1], a[2], a[3], layer, parent))
        if t == "ARC" and s:                 # 5.0: arcs are also kept as arcs (door swings); ends from the drawn polyline
            try:
                c = e.dxf.center
                cx = -c.x if e.dxf.extrusion.z < 0 else c.x
                sweep = (e.dxf.end_angle - e.dxf.start_angle) % 360.0
                arcs.append((float(cx), float(c.y), float(e.dxf.radius), s[0][0], s[0][1], s[-1][2], s[-1][3], float(sweep), layer, parent))
            except Exception:
                pass

    for e in msp:
        if e.dxftype() == "INSERT":
            for occurrence, suffix in insert_occurrences(e):
                visit(occurrence, 0, None, None, (e.dxf.handle or "") + suffix)
        else:
            visit(e, 0, None, None)

    allx = [s[0] for s in segs] + [s[2] for s in segs] + [b.bbox[0] for b in blocks] + [b.bbox[2] for b in blocks]
    ally = [s[1] for s in segs] + [s[3] for s in segs] + [b.bbox[1] for b in blocks] + [b.bbox[3] for b in blocks]
    ext = (min(allx), min(ally), max(allx), max(ally)) if allx else (0, 0, 0, 0)
    d = Drawing(str(path), int(doc.header.get("$INSUNITS", 0)), blocks, texts, segs, hatches, layers, ext, arcs)
    return canonical(d)


def _thin(pts, limit=400):
    if len(pts) <= limit:
        return pts
    step = len(pts) / limit
    return [pts[int(i * step)] for i in range(limit)] + [max(pts), min(pts)]


def canonical(d: Drawing) -> Drawing:
    """Sort every list by geometry (never by file order) and renumber ids, so permuting the entities of a
    drawing yields the same Drawing. Parent links are remapped."""
    r = lambda v: round(v, 6)
    d.blocks.sort(key=lambda b: (b.depth, r(b.x), r(b.y), b.name, r(b.rotation), b.bbox))
    remap = {b.id: f"B{i + 1}" for i, b in enumerate(d.blocks)}
    for b in d.blocks:
        b.id = remap[b.id]
        b.parent = remap.get(b.parent) if b.parent else None
    d.texts.sort(key=lambda t: (r(t.x), r(t.y), t.text, t.layer))
    for i, t in enumerate(d.texts):
        t.id = f"T{i + 1}"
        t.owner = remap.get(t.owner) if t.owner else None
    d.segments = sorted(((s[0], s[1], s[2], s[3], s[4], remap.get(s[5]) if s[5] else None) for s in d.segments),
                        key=lambda s: (r(min(s[0], s[2])), r(min(s[1], s[3])), r(max(s[0], s[2])), r(max(s[1], s[3])), s[4]))
    d.hatches = sorted(((h[0], h[1], h[2], remap.get(h[3]) if h[3] else None) for h in d.hatches),
                       key=lambda h: (r(min(p[0] for p in h[2])), r(min(p[1] for p in h[2])), h[0], len(h[2])))
    d.layers = dict(sorted(d.layers.items()))
    d.arcs = sorted((tuple(a[:9]) + (remap.get(a[9]) if a[9] else None,) for a in getattr(d, "arcs", [])),
                    key=lambda a: tuple(r(v) for v in a[:8]) + (a[8],))
    return d
