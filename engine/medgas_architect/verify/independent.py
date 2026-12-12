"""Independent engineering verifier (v2.0).

Interface: ``verify(out_dxf, arch_drawing, floors, registry, plan, f, project=None) -> dict``

Why it exists. The v1.0 validator re-used the router's own raster classification (region kinds, the ``inside``
mask). A space the understanding stage mis-classified (a roof terrace read as a room, a courtyard read as a
corridor) was therefore passable for the router *and* invisible to the validator: zero violations proved
nothing. This module re-derives the building from the ORIGINAL vector geometry with a different method (Shapely
polygons, not the routing raster) and reads the network ONLY from the exported DXF.

Evidence it uses
  - exported DXF: MGA-<GAS> lines, MGA-TERMINAL circles+labels, MGA-AVSU rectangles+labels, MGA-RISER, MGA-SOURCE
  - the architectural vector extraction (lines, blocks, hatches, texts) - never the routing raster or region kinds
  - the demand registry and the plan, as the statement of intent (what must be served, by which AVSU)
  - config/verification.json (general vocabulary and tolerances) and project.json ``verification`` (permissions)

Every check returns PASS, FAIL or UNVERIFIED per item. UNVERIFIED means the evidence cannot decide (an
unlabelled void, a partition penetration under a conditional policy, a proposed demand) and is never counted as
PASS. The coverage list states what is NOT checked.
"""
from __future__ import annotations

import json
import math
import re
from collections import Counter, defaultdict
from pathlib import Path

import networkx as nx
from shapely import STRtree
from shapely.geometry import LineString, Point, Polygon, box
from shapely.ops import unary_union

from ..understand.extract import conventions
from ..understand.rooms import layer_role, symbol_role, department_of_text, block_owner_reader

CFG_PATH = Path(__file__).resolve().parent.parent / "config" / "verification.json"
PASS, FAIL, UNV = "PASS", "FAIL", "UNVERIFIED"
UNCAPPED = ("G7_wall_crossing", "G1_exterior")     # fix wave: listed whole, every one is an item's marker (invariants.py)


def vcfg():
    return json.loads(CFG_PATH.read_text(encoding="utf-8"))


def _rx(words):
    return re.compile("|".join(f"(?:{w})" for w in words), re.I)


def _obb_poly(b):
    cx, cy, L, S, ang = b.obb
    a = math.radians(ang); ca, sa = math.cos(a), math.sin(a)
    pts = [(-L / 2, -S / 2), (L / 2, -S / 2), (L / 2, S / 2), (-L / 2, S / 2)]
    return Polygon([(cx + x * ca - y * sa, cy + x * sa + y * ca) for x, y in pts])


# ----------------------------------------------------------------------------------------------- building model
class FloorModel:
    """Vector model of one floor: walls, doors, windows, structure, cells (closed spaces) and their classes."""

    def __init__(self, d, floor_id, bbox, f, cfg=None, conv=None, swings=None):
        cfg = cfg or vcfg(); conv = conv or conventions()
        self.id, self.f = floor_id, f
        pad = 3.0 / f
        self.box = box(bbox[0] - pad, bbox[1] - pad, bbox[2] + pad, bbox[3] + pad)
        bx = self.box.bounds
        inb = lambda x, y: bx[0] <= x <= bx[2] and bx[1] <= y <= bx[3]
        roles = {}
        bid = {b.id: b for b in d.blocks}

        def top(o):
            while o and bid[o].parent:
                o = bid[o].parent
            return bid[o] if o else None

        walls, structure, doors, windows = [], [], [], []
        self.solid_walls = set()
        srole = {}
        owner_of = block_owner_reader(d, f)
        for b in d.blocks:
            if not inb(*b.centre):
                continue
            r = srole.setdefault(b.family, symbol_role(b.family, conv) or symbol_role(b.layer, conv))
            if r == "door":
                doors.append(_obb_poly(b).buffer(cfg["door_margin_m"] / f))
            elif r == "window" and b.depth == 0:
                windows.append(_obb_poly(b))
            elif r == "column" and b.depth == 0:
                structure.append(_obb_poly(b))
        for sw in swings or []:                            # 5.0 (legend mode): a door drawn with its swing is a door opening
            if inb(*sw["hinge"]):
                doors.append(Polygon([sw["hinge"], sw["ends"][0], sw["ends"][1]]).buffer(cfg["door_margin_m"] / f + 0.3 * sw["r"]))
        for s in d.segments:
            if not (inb(s[0], s[1]) and inb(s[2], s[3])):
                continue
            role = roles.setdefault(s[4], layer_role(s[4], conv))
            if role in ("gas_network", "annotation", "site", "hidden") or s[4].upper().startswith("MGA-"):
                continue
            if (s[0], s[1]) == (s[2], s[3]):
                continue
            if s[5] is not None:
                o = owner_of(s[5])        # v3.0: drawn directly inside an inserted plan -> read like top level (None)
                if o is False:
                    continue                               # a block larger than any building adds nothing
                if o is not None:
                    r = srole.setdefault(o.family, symbol_role(o.family, conv) or symbol_role(o.layer, conv))
                    if r in ("window", "column", "lift", "stair") or (r is None and layer_role(o.layer, conv) in ("wall", "structure")
                                                                         and not (0.3 <= o.obb[2] * f <= 3.0 and o.obb[3] * f <= 1.5)):
                        self.solid_walls.add(len(walls))
                        walls.append(LineString([s[:2], s[2:4]]))
                    continue                               # furniture/equipment/door leaves are not walls
            if role in ("wall", "structure", "window"):
                self.solid_walls.add(len(walls))
            walls.append(LineString([s[:2], s[2:4]]))
        for h in d.hatches:
            if h[3] is not None or len(h[2]) < 3:
                continue
            role = roles.setdefault(h[0], layer_role(h[0], conv))
            if role == "structure":
                p = Polygon(h[2])
                if p.is_valid and p.area * f * f < 25:
                    structure.append(p)
        self.walls, self.doors, self.windows = walls, unary_union(doors) if doors else Polygon(), windows
        self.structure = unary_union(structure) if structure else Polygon()
        self.cfg, self.conv = cfg, conv
        self._mass_parts = [self.structure] if not self.structure.is_empty else []
        self._cache = {}
        r = cfg["opening_close_m"] / f                       # wall buffer radius: closes openings up to 2*r wide
        self.r = r
        ext, cells = self.cells_at(r)
        self.cells = cells
        # Envelope: the closure (among the door/opening scales) that encloses the largest interior. A wide entrance
        # leaks at the fine scale; the envelope is taken where it closes. If no scale encloses at least
        # envelope_min_fraction of the floor box, the drawing does not close the perimeter (e.g. a basement whose
        # retaining walls are not drawn): outside/inside is then provable only beyond the structural grid.
        best = max(cfg["opening_close_scales_m"], key=lambda rr: (round(self.box.area - self.cells_at(rr / f)[0].area, 6), -rr))
        self.envelope_r_m = best
        self.exterior = self.cells_at(best / f)[0]
        inner = self.box.area - self.exterior.area
        self.envelope_closed = inner >= cfg["envelope_min_fraction"] * self.box.area
        # the convex hull of everything drawn on the floor (walls + structure): beyond it nothing is building
        self.grid_hull = unary_union(walls + ([self.structure] if not self.structure.is_empty else [])).convex_hull.buffer(0.5 / f) if walls else self.box
        self.tree = STRtree(self.cells) if self.cells else None
        self.wall_tree = STRtree(walls) if walls else None
        ext_rx, res_rx = _rx(cfg["exterior_vocabulary"]), _rx(cfg["restricted_vocabulary"])
        self.ext_rx, self.res_rx = ext_rx, res_rx
        proh_rx = _rx(conv["prohibited_vocabulary"])
        self.texts = [t for t in d.texts if t.owner is None and inb(t.x, t.y) and len(t.text.strip()) >= 2]
        texts = defaultdict(list)
        for t in self.texts:
            k = self.cell_index(t.x, t.y)
            if k is not None:
                texts[k].append(t.text.replace("\n", " "))
        self.cell_texts = texts
        self.kind = {}
        wtree = STRtree(windows) if windows else None
        numeric = lambda t: re.fullmatch(r"[\d.,\s m²2]+", t) is not None
        for k, c in enumerate(self.cells):
            ts = texts.get(k, [])
            joined = " | ".join(ts)
            clinical = any(department_of_text(t, conv)[0] for t in ts)
            if ts and res_rx.search(joined) and not clinical:
                kind = "restricted"
            elif ts and proh_rx.search(joined) and not clinical and not ext_rx.search(joined):
                named = [t for t in ts if not numeric(t)]
                # v2.1: prohibited only when every name in the cell is prohibited; a cell that merged a room with its
                # en-suite toilet (door closure) is ambiguous -> UNVERIFIED
                kind = "prohibited" if all(proh_rx.search(t) for t in named) else "mixed_prohibited"
            elif not [t for t in ts if not numeric(t)] and c.area * f * f >= cfg["void_candidate"]["min_area_m2"]:
                band = c.exterior.buffer(cfg["void_candidate"]["boundary_band_m"] / f)
                nwin = len(wtree.query(band, predicate="intersects")) if wtree is not None else 0
                kind = "void_candidate" if nwin >= cfg["void_candidate"]["min_windows_on_boundary"] else "room"
            else:
                kind = "room"
            self.kind[k] = kind
        # v2.1: a space that wraps the whole floor (bounds >= 85% of the floor box in both directions) and carries no
        # room name (only floor titles / numbers) is the paper space between the building and a sheet frame: outside.
        title_rx = re.compile(conv["floor_title_pattern"], re.I)
        fw, fh = bbox[2] - bbox[0], bbox[3] - bbox[1]
        wrap = []
        for k, c in enumerate(self.cells):
            x0, y0, x1, y1 = c.bounds
            if (x1 - x0) >= 0.85 * fw and (y1 - y0) >= 0.85 * fh and all(numeric(t) or title_rx.search(t) for t in texts.get(k, [])):
                wrap.append(c); self.kind[k] = "wraps_floor"
        if wrap:
            self.exterior = unary_union([self.exterior] + wrap)
        # Exterior labels (roof, terrace, court...): the smallest enclosing space that holds no other room name,
        # searched over increasing door/opening closures. If no closure isolates it, the label stays UNRESOLVED.
        self.exterior_spaces, self.exterior_unresolved = [], []
        self.restricted_spaces, self.restricted_unresolved = [], []
        for t in self.texts:
            cls = "exterior" if ext_rx.search(t.text) else ("restricted" if res_rx.search(t.text) else None)
            if cls is None or department_of_text(t.text, conv)[0]:
                continue
            p = Point(t.x, t.y)
            if cls == "exterior" and self.envelope_closed and self.exterior.contains(p):
                continue                                     # already outside the envelope
            found = None
            for rr in cfg["opening_close_scales_m"]:
                ext_r, cells_r = self.cells_at(rr / f)
                hit = [c for c in cells_r if c.contains(p)]
                if not hit:
                    continue
                c = min(hit, key=lambda c: c.area)
                others = [u for u in self.texts if c.contains(Point(u.x, u.y)) and not ext_rx.search(u.text) and not res_rx.search(u.text) and not numeric(u.text)]
                if not others:
                    found = c; break
            lab = t.text.replace("\n", " ")
            if found is not None:
                (self.exterior_spaces if cls == "exterior" else self.restricted_spaces).append((found, lab))
            else:
                (self.exterior_unresolved if cls == "exterior" else self.restricted_unresolved).append((p.buffer(cfg["unresolved_label_radius_m"] / f), lab))

    def cells_at(self, r):
        key = round(r * self.f, 3)
        if key not in self._cache:
            mass = unary_union([w.buffer(r, quad_segs=2) for w in self.walls] + self._mass_parts)
            free = self.box.difference(mass)
            comps = list(free.geoms) if hasattr(free, "geoms") else [free]
            ext, cells = [], []
            outer = self.box.exterior.buffer(r)
            for c in comps:
                if c.area * self.f * self.f < self.cfg["min_cell_area_m2"] * 0.2:
                    continue
                (ext if c.intersects(outer) else cells).append(c)
            self._cache[key] = (unary_union([c.buffer(r * 0.9) for c in ext]) if ext else Polygon(), [c.buffer(r * 0.9) for c in cells])
        return self._cache[key]

    def cell_index(self, x, y):
        if self.tree is None:
            return None
        p = Point(x, y)
        idx = self.tree.query(p, predicate="intersects")
        if len(idx):
            return int(min(idx, key=lambda i: self.cells[i].area))
        return None


# ------------------------------------------------------------------------------------------------- DXF reading
def read_network(out_dxf, f):
    from .mga_reader import load_mga
    doc = load_mga(out_dxf)                 # v2.1: stream only the network layers
    msp = doc.modelspace()
    lines = defaultdict(list)
    for e in msp.query("LINE"):
        m = re.fullmatch(r"MGA-([A-Z0-9]+)", e.dxf.layer)
        if m:
            lines[m.group(1)].append(((e.dxf.start.x, e.dxf.start.y), (e.dxf.end.x, e.dxf.end.y)))
    circles = defaultdict(list)
    for e in msp.query("CIRCLE"):
        if e.dxf.layer.startswith("MGA-"):
            circles[e.dxf.layer].append((e.dxf.center.x, e.dxf.center.y))
    texts = defaultdict(list)
    for e in msp.query("TEXT"):
        if e.dxf.layer.startswith("MGA-"):
            texts[e.dxf.layer].append((e.dxf.text, (e.dxf.insert.x, e.dxf.insert.y)))
    avsu = []
    for e in msp.query("LWPOLYLINE"):
        if e.dxf.layer == "MGA-AVSU":
            pts = [(p[0], p[1]) for p in e.get_points()]
            cx = sum(p[0] for p in pts) / len(pts); cy = sum(p[1] for p in pts) / len(pts)
            anchor = (cx - 0.3 / f, cy + 0.3 / f)
            labs = [t for t in texts["MGA-AVSU"] if math.dist(t[1], anchor) * f < 0.01]
            for lab in labs:
                parts = lab[0].split()
                avsu.append({"zone": parts[1], "gases": parts[-1].split("/"), "xy": (cx, cy)})
            if not labs:
                avsu.append({"zone": "?", "gases": [], "xy": (cx, cy)})
    ports = defaultdict(list)                               # v2.1: exact per-gas connection points of riser/source
    ppts = [(e.dxf.location.x, e.dxf.location.y) for e in msp.query("POINT") if e.dxf.layer == "MGA-PORT"]
    for txt, xy in texts["MGA-PORT"]:
        p_ = txt.split()
        if len(p_) == 3 and any(math.dist(xy, v) * f < 0.001 for v in ppts):
            ports[(p_[0], p_[2])].append(xy)
    valves = {}
    vpts = [(e.dxf.location.x, e.dxf.location.y) for e in msp.query("POINT") if e.dxf.layer == "MGA-VALVE"]
    for txt, xy in texts["MGA-VALVE"]:
        p = txt.split()
        if len(p) == 3 and any(math.dist(xy, v) * f < 0.001 for v in vpts):
            valves[(p[1], p[2])] = xy
    terminals = {}
    for c in circles["MGA-TERMINAL"]:
        lab = min(texts["MGA-TERMINAL"], key=lambda t: math.dist(t[1], (c[0] + 0.15 / f, c[1] + 0.15 / f)), default=None)
        if lab and math.dist(lab[1], (c[0] + 0.15 / f, c[1] + 0.15 / f)) * f < 0.01:
            p = lab[0].split()
            terminals[p[0]] = {"xy": c, "gases": p[1].split("/") if len(p) > 1 else []}
    # per-gas offset vector of the bundle, measured from the exported geometry: every terminal is reached by a
    # last segment that runs from (terminal + gas offset) to the terminal point itself
    offsets = {}
    tpts = {(round(t["xy"][0], 6), round(t["xy"][1], 6)) for t in terminals.values()}
    for gas, segs in lines.items():
        votes = Counter()
        for a, b in segs:
            for p, q in ((a, b), (b, a)):
                if (round(q[0], 6), round(q[1], 6)) in tpts:
                    votes[(round(p[0] - q[0], 6), round(p[1] - q[1], 6))] += 1
        n_t = sum(votes.values())
        if votes and votes.most_common(1)[0][1] >= 0.8 * n_t:
            offsets[gas] = votes.most_common(1)[0][0]
        else:
            offsets[gas] = (0.0, 0.0)          # no consistent connector vector: the gas runs on the centre line
    return {"lines": lines, "terminals": terminals, "avsu": avsu, "offsets": offsets, "valves": valves, "ports": ports,
            "risers": circles["MGA-RISER"], "sources": circles["MGA-SOURCE"]}


def gas_graph(segs, f, snap_mm=1.0):
    """Per-gas topology from line end points only. A line end lying on another line of the same gas splits it
    (T-junction); a crossing without a shared end point is NOT a connection."""
    q = snap_mm / 1000.0 / f
    key = lambda p: (round(p[0] / q), round(p[1] / q))
    G = nx.Graph()
    geoms = [LineString(s) for s in segs]
    ends = {}
    for a, b in segs:
        ends[key(a)] = a; ends[key(b)] = b
    tree = STRtree(geoms)
    on_line = defaultdict(list)
    for k, p in ends.items():
        for i in tree.query(Point(p).buffer(q)):
            a, b = segs[i]
            if key(a) == k or key(b) == k:
                continue
            if geoms[i].distance(Point(p)) <= q:
                on_line[i].append(k)
    for i, (a, b) in enumerate(segs):
        ka, kb = key(a), key(b)
        pts = [ka] + sorted(set(on_line.get(i, [])), key=lambda k: math.dist(ends[k], a)) + [kb]
        for u, v in zip(pts, pts[1:]):
            if u != v:
                G.add_edge(u, v, seg=i)
    for k in G.nodes:
        G.nodes[k]["xy"] = ends[k]
    return G, key


# ------------------------------------------------------------------------------------------------------ verify
def attach_roots(G, net, gas, f, cfg):
    """Join the virtual SOURCE and RISER nodes to the gas graph: exact exported ports (v2.1), or any line end
    near the marker for older outputs. v2.1: a source port standing at a riser port (the provisional source at the
    riser foot) feeds the riser directly, even when no pipe of that floor touches them."""
    R = cfg["attach_radius_m"] / f
    q = cfg["snap_mm"] / 1000.0 / f * 5
    plain = [n for n in G.nodes if isinstance(n, tuple) and len(n) == 2]
    pts = {}
    for root, kind, markers in ((("SOURCE",), "SOURCE", net["sources"]), (("RISER",), "RISER", net["risers"])):
        exact = net["ports"].get((kind, gas))
        pts[kind] = (exact, q) if exact else (list(markers), R)
        for c in pts[kind][0]:
            for n in plain:
                if math.dist(G.nodes[n]["xy"], c) <= pts[kind][1]:
                    G.add_edge(root, n)
    tol = max(pts["SOURCE"][1], pts["RISER"][1])
    if any(math.dist(a, b) <= tol for a in pts["SOURCE"][0] for b in pts["RISER"][0]):
        G.add_edge(("SOURCE",), ("RISER",))


def wall_verdict(model, point, solid, authorized, policy):
    """A nearby door symbol cannot disprove an intersection with an explicit partition."""
    if not solid and not model.doors.is_empty and model.doors.contains(point):
        return PASS, "through a door opening"
    if any(a.contains(point) for a in authorized):
        return PASS, "engineer-authorised penetration"
    if policy == "allowed":
        return PASS, "partition penetration allowed by project policy"
    if policy == "hard":
        return FAIL, "partition penetration forbidden by project policy"
    return UNV, "partition penetration: needs engineer authorisation (policy conditional)"


def verify(out_dxf, d, floors, registry, plan, f, project=None):
    cfg = vcfg(); conv = conventions(); project = project or {}
    vp = project.get("verification", {})
    policy = vp.get("partition_policy", project.get("partition_policy", cfg["partition_policy_default"]))
    authorized = [Point(p).buffer(0.3 / f) for p in vp.get("authorized_penetrations", [])]
    confirmed_ext = vp.get("confirmed_exterior_points", [])     # engineer marks a void/courtyard as exterior
    permitted_void = vp.get("permitted_void_points", [])         # engineer permits routing over a void
    net = read_network(out_dxf, f)
    fl = [x for x in floors if not x["auxiliary"]]

    def floor_of(p):
        for x in fl:
            b = x["bbox"]
            if b[0] - 1 / f <= p[0] <= b[2] + 1 / f and b[1] - 1 / f <= p[1] <= b[3] + 1 / f:
                return x["id"]

    swings = None
    if project.get("door_swings"):                         # 5.0: the legend mode reads doors drawn with their swing
        from ..understand.corridors import door_swings
        swings = door_swings(d, f)
    models = {}
    for x in fl:
        models[x["id"]] = FloorModel(d, x["id"], x["bbox"], f, cfg, conv, swings=swings)
    for fm in models.values():
        for k, c in enumerate(fm.cells):
            if any(c.contains(Point(p)) for p in confirmed_ext):
                fm.exterior_spaces.append((c, "engineer-confirmed exterior"))
            elif fm.kind[k] == "void_candidate" and any(c.contains(Point(p)) for p in permitted_void):
                fm.kind[k] = "room"

    items = defaultdict(list)          # check id -> [{status, ...}]
    tol = cfg["structure_tolerance_m"] / f
    # ---------- geometric checks per pipe segment
    crossings = []
    for gas, segs in sorted(net["lines"].items()):
        for a, b in segs:
            fid = floor_of(a) or floor_of(b)
            ls = LineString([a, b])
            if fid is None:
                items["G1_exterior"].append({"status": FAIL, "gas": gas, "seg": [a, b], "why": "outside every floor"})
                continue
            fm = models[fid]
            L = ls.length
            out_len = ls.intersection(fm.exterior).length if not fm.exterior.is_empty else 0.0
            if out_len > tol:
                if fm.envelope_closed:
                    items["G1_exterior"].append({"status": FAIL, "gas": gas, "floor": fid, "seg": [a, b], "len_m": round(out_len * f, 2), "why": f"outside the building envelope (walls closed at {fm.envelope_r_m} m)"})
                elif ls.difference(fm.grid_hull).length > tol:
                    items["G1_exterior"].append({"status": FAIL, "gas": gas, "floor": fid, "seg": [a, b], "len_m": round(ls.difference(fm.grid_hull).length * f, 2), "why": "outside the structural grid of a floor whose perimeter is not drawn"})
                else:
                    items["G1_exterior"].append({"status": UNV, "gas": gas, "floor": fid, "seg": [a, b], "len_m": round(out_len * f, 2), "why": "the drawing does not close this floor's perimeter: inside/outside not provable (within the structural grid)"})
            for poly, lab in fm.exterior_spaces:
                ll = ls.intersection(poly).length * f
                if ll > cfg["structure_tolerance_m"] * 10:
                    items["G2_exterior_space"].append({"status": FAIL, "gas": gas, "floor": fid, "seg": [a, b], "len_m": round(ll, 2), "space": lab})
            for poly, lab in fm.restricted_spaces + fm.restricted_unresolved:
                if ls.intersects(poly):
                    items["G4_restricted_space"].append({"status": UNV, "gas": gas, "floor": fid, "seg": [a, b], "space": lab, "why": "space that needs the engineer's permission for pipes"})
            for poly, lab in fm.exterior_unresolved:
                if ls.intersects(poly):
                    items["G2_exterior_space"].append({"status": UNV, "gas": gas, "floor": fid, "seg": [a, b], "space": lab, "why": "near an exterior label whose boundary could not be isolated"})
            if fm.tree is not None:
                for k in fm.tree.query(ls, predicate="intersects"):
                    kind = fm.kind[int(k)]
                    if kind in ("room", "wraps_floor"):
                        continue
                    ll = ls.intersection(fm.cells[int(k)]).length * f
                    if ll * 1.0 <= cfg["structure_tolerance_m"] * 10:
                        continue
                    lab = " | ".join(fm.cell_texts.get(int(k), []))[:60]
                    if kind == "void_candidate":
                        items["G3_void_candidate"].append({"status": UNV, "gas": gas, "floor": fid, "seg": [a, b], "len_m": round(ll, 2), "why": "unlabelled enclosed space with windows on its boundary (courtyard/light-well candidate)"})
                    elif kind == "restricted":
                        items["G4_restricted_space"].append({"status": UNV, "gas": gas, "floor": fid, "seg": [a, b], "len_m": round(ll, 2), "space": lab})
                    elif kind == "prohibited":
                        items["G5_prohibited_room"].append({"status": FAIL, "gas": gas, "floor": fid, "seg": [a, b], "len_m": round(ll, 2), "space": lab})
                    elif kind == "mixed_prohibited":
                        items["G5_prohibited_room"].append({"status": UNV, "gas": gas, "floor": fid, "seg": [a, b], "len_m": round(ll, 2), "space": lab,
                                                            "why": "the space holds a prohibited name and another room's name (rooms not separable): check the toilet part"})
            if not fm.structure.is_empty and ls.intersection(fm.structure).length > tol:
                items["G6_structure"].append({"status": FAIL, "gas": gas, "floor": fid, "seg": [a, b], "len_m": round(ls.intersection(fm.structure).length * f, 3)})
            if fm.wall_tree is not None:
                for i in fm.wall_tree.query(ls, predicate="crosses"):
                    p = ls.intersection(fm.walls[int(i)])
                    if p.geom_type == "Point":
                        st, why = wall_verdict(fm, p, int(i) in fm.solid_walls, authorized, policy)
                        crossings.append((gas, fid, (p.x, p.y), st, why))
    # Group only geometrically nearby hits that agree on permission and evidence.
    merge = cfg["wall_crossing_merge_m"] / f
    locs = []
    for gas, fid, p, st, why in sorted(crossings, key=lambda c: (c[1], c[2], c[3], c[4], c[0])):
        for L_ in locs:
            if (L_["floor"] == fid and L_["why"] == why and L_["status"] == st
                    and math.dist(L_["xy"], p) <= merge):
                L_["gases"].add(gas)
                break
        else:
            locs.append({"floor": fid, "xy": p, "gases": {gas}, "status": st, "why": why})
    for L_ in locs:
        st, why = L_["status"], L_["why"]
        items["G7_wall_crossing"].append({"status": st, "floor": L_["floor"], "xy": L_["xy"], "gases": sorted(L_["gases"]), "why": why})

    # ---------- network checks
    graphs = {}
    for gas, segs in net["lines"].items():
        G, key = gas_graph(segs, f, cfg["snap_mm"])
        attach_roots(G, net, gas, f, cfg)
        graphs[gas] = (G, key)
    reg = {x["id"]: x for x in registry}
    zone_of = {dm: z["id"] for z in plan["zones"] for dm in z["demands"]}
    planned = set(zone_of)
    conn = {}
    for did, t in net["terminals"].items():
        x = reg.get(did)
        for gas in t["gases"]:
            G, key = graphs.get(gas, (None, None))
            n = key(t["xy"]) if key else None
            conn[(did, gas)] = bool(G is not None and n in G and ("SOURCE",) in G and nx.has_path(G, n, ("SOURCE",)))
    # N1 completeness / N5 unresolved
    for x in registry:
        did, st = x["id"], x["status"]
        t = net["terminals"].get(did)
        if st in ("ambiguous", "excluded") or x.get("needs_engineer") and did not in planned:
            items["N5_unresolved"].append({"status": UNV, "demand": did, "why": f"demand status '{st}' (engineer decides)"})
            continue
        if did not in planned:
            items["N1_required_terminals"].append({"status": FAIL if st == "confirmed_required" else UNV, "demand": did, "why": "not planned"})
            continue
        if t is None or math.dist(t["xy"], x["xy"]) * f > cfg["terminal_tolerance_m"]:
            items["N1_required_terminals"].append({"status": FAIL if st == "confirmed_required" else UNV, "demand": did, "why": "no terminal at the connection point"})
            continue
        missing = [g for g in x["gases"] if not conn.get((did, g))]
        if missing:
            items["N1_required_terminals"].append({"status": FAIL if st == "confirmed_required" else UNV, "demand": did, "why": "no path to source for " + ",".join(missing)})
        elif st != "confirmed_required":
            items["N1_required_terminals"].append({"status": UNV, "demand": did, "why": f"connected, but the demand itself is '{st}'"})
        else:
            items["N1_required_terminals"].append({"status": PASS, "demand": did})
    # N2 gas correctness at each terminal (labels and actual line contact)
    for did, t in net["terminals"].items():
        x = reg.get(did)
        if x is None:
            items["N2_gas_correctness"].append({"status": FAIL, "demand": did, "why": "terminal for an unknown demand"}); continue
        req = set(x["gases"])
        touching = {g for g, (G, key) in graphs.items() if key(t["xy"]) in G}
        extra, lab_extra = touching - req, set(t["gases"]) - req
        if extra or lab_extra:
            items["N2_gas_correctness"].append({"status": FAIL, "demand": did, "why": f"gas not required here: {sorted(extra | lab_extra)}"})
        else:
            items["N2_gas_correctness"].append({"status": PASS, "demand": did})
    # N3 AVSU isolation: virtual closure of each AVSU per gas
    R = cfg["avsu_search_m"] / f
    seen = defaultdict(list)
    for av in net["avsu"]:
        seen[(round(av["xy"][0] * f, 2), round(av["xy"][1] * f, 2))].append(av["zone"])
    for xy, zs in seen.items():
        if len(set(zs)) > 1 or len(zs) > 1:
            items["N3_avsu_isolation"].append({"status": FAIL, "zones": zs, "why": "several AVSUs at one point: they cannot isolate separately"})
    for av in sorted(net["avsu"], key=lambda a: a["zone"]):
        zid = av["zone"]
        zone = next((z for z in plan["zones"] if z["id"] == zid), None)
        if zone is None:
            continue
        for gas in av["gases"]:
            G, key = graphs.get(gas, (None, None))
            mine = [dm for dm in zone["demands"] if conn.get((dm, gas))]
            if G is None or not mine:
                continue
            if gas in zone.get("gases_past_box", ()):
                items["N3_avsu_isolation"].append({"status": UNV, "zone": zid, "gas": gas,
                                                   "why": "The box does not list this gas. Confirm how the service is isolated."})
                continue
            if (zid, gas) in net["valves"]:
                vxy = net["valves"][(zid, gas)]                          # explicit valve point exported with the design
            else:                                                        # older outputs: AVSU point + inferred bundle offset
                off = net["offsets"].get(gas, (0.0, 0.0))
                vxy = (av["xy"][0] + off[0], av["xy"][1] + off[1])
            cand = [n for n in G.nodes if isinstance(n, tuple) and len(n) == 2 and math.dist(G.nodes[n]["xy"], vxy) <= cfg["snap_mm"] / 1000.0 / f * 5]
            if not cand:
                items["N3_avsu_isolation"].append({"status": FAIL, "zone": zid, "gas": gas, "why": "no pipe node at the AVSU (valve not on the line)"}); continue
            valve = min(cand, key=lambda n: (math.dist(G.nodes[n]["xy"], vxy), n))
            H = G.copy(); H.remove_node(valve)
            src = nx.node_connected_component(H, ("SOURCE",)) if ("SOURCE",) in H else set()
            bypass = [dm for dm in mine if key(net["terminals"][dm]["xy"]) in src]
            others = [dm for (dm, g), ok in conn.items() if ok and g == gas and zone_of.get(dm) != zid and key(net["terminals"][dm]["xy"]) not in src]
            if bypass or others:
                items["N3_avsu_isolation"].append({"status": FAIL, "zone": zid, "gas": gas, "bypass": bypass[:10], "n_bypass": len(bypass),
                                                   "other_zones_cut": others[:10], "n_other_cut": len(others)})
            else:
                items["N3_avsu_isolation"].append({"status": PASS, "zone": zid, "gas": gas, "n": len(mine)})
    # N4 circuits
    for gas, cs in plan.get("circuits", {}).items():
        unassigned = [c for c in cs if c["id"].endswith("-unassigned")]
        if unassigned:
            items["N4_circuits"].append({"status": UNV, "gas": gas, "why": "zones not assigned to a circuit by the engineer"})
        elif len(cs) > 1:
            items["N4_circuits"].append({"status": UNV, "gas": gas, "why": "several circuits; circuit roots are not distinguishable in the DXF"})
        else:
            items["N4_circuits"].append({"status": PASS, "gas": gas})
    for u in plan.get("unresolved", []):
        items["N5_unresolved"].append({"status": UNV, "decision": u["id"], "why": u["decision"]})
    for fid, r in plan.get("risers", {}).items():
        if r.get("shaft_present") is False:
            items["N5_unresolved"].append({"status": UNV, "floor": fid, "why": "riser passes a floor with no shaft at that place: slab penetration needs engineer approval"})

    summary = {}
    for k in sorted(items):
        c = Counter(i["status"] for i in items[k])
        summary[k] = {PASS: c.get(PASS, 0), FAIL: c.get(FAIL, 0), UNV: c.get(UNV, 0)}
    for k in ("G1_exterior", "G2_exterior_space", "G5_prohibited_room", "G6_structure", "G3_void_candidate", "G4_restricted_space"):
        summary.setdefault(k, {PASS: 0, FAIL: 0, UNV: 0})
    verdict = FAIL if any(v[FAIL] for v in summary.values()) else (UNV if any(v[UNV] for v in summary.values()) else PASS)
    spaces = {fid: dict(Counter(m.kind.values()), exterior_spaces=[[lab, round(p.area * f * f, 1)] for p, lab in m.exterior_spaces],
                        exterior_unresolved=[lab for _, lab in m.exterior_unresolved], restricted=[lab for _, lab in m.restricted_spaces + m.restricted_unresolved],
                        envelope_closure_m=m.envelope_r_m, envelope_closed=m.envelope_closed) for fid, m in models.items()}
    coverage = {
        "checked": ["exterior envelope (vector)", "labelled exterior spaces (roof/terrace/court...)", "void/courtyard candidates",
                    "restricted spaces (car park...)", "prohibited rooms (vocabulary)", "structure (column blocks, structure hatches)",
                    "wall crossings vs door openings and policy", "required terminals and gas paths to source",
                    "gas at each terminal", "AVSU virtual closure per gas", "circuit assignment", "open engineering decisions"],
        "not_checked": ["clearance from other services (no MEP drawings)", "vertical riser geometry (riser is a marker)",
                        "hydraulics (verified separately against calculation.json and the workbook)",
                        "walls drawn only as hatches or blocks of unknown role", "spaces whose labels use words outside the vocabulary",
                        "floor segmentation itself (taken from the understanding stage)"],
    }
    return {"verdict": verdict, "summary": summary, "policy": policy, "spaces_by_floor": spaces,
            # fix wave: the wall crossings and the envelope findings are kept whole (the run's check marks each one)
            "items": {k: (v if k in UNCAPPED else v[:400]) for k, v in items.items()}, "coverage": coverage}
