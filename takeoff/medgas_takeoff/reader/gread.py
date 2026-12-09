"""Generic reader for medical-gas drawings (read-only): sheets, symbols, per-gas pipe graphs, valve-box zones, units.

Port of the reference reader v2 (reference package v1.27). Its rules, unchanged:
  * pipes are cut at valve boxes BEFORE any gap repair, and an end close to a box is never snapped or extended onto
    another run (feed and return run centimetres apart there);
  * a box standing on a continuous pipe still separates header from zone;
  * floor titles are matched one-to-one and tolerate misspellings;
  * runs that merely cross are not joined.
What differs from the reference: one process on an in-memory dump; the drawing unit is given by the engineer and
checked (a unit that makes the largest sheet smaller or larger than a building stops the read); every tolerance and
word list comes from config.py. No drawing-specific name, coordinate or handle is used.
"""
import math
import re
from collections import Counter, defaultdict

from .. import config as C
from . import geom, net

RX_BOX = re.compile(C.RX_BOX, re.I)
RX_LVA = re.compile(C.RX_LINE_VALVE, re.I)
RX_TERM = re.compile(C.RX_TERMINAL, re.I)
RX_PLANT = re.compile(C.RX_PLANT, re.I)
RX_BED = re.compile(C.RX_BED, re.I)
RX_NOTGAS = re.compile(C.RX_NOT_GAS, re.I)
RX_FAMILY = re.compile(C.RX_FAMILY)
RX_SINGLE = re.compile(C.RX_SINGLE_OUTLET, re.I)
RX_GASTXT = re.compile(C.RX_GAS_TEXT, re.I)
RX_FLOORWORD = re.compile(C.RX_FLOOR_WORD, re.I)
PIPE_TYPES = ("LINE", "LWPOLYLINE", "POLYLINE")


class UnitSanityError(ValueError):
    """The chosen drawing unit gives plan sheets that are not the size of a building: nothing may be calculated."""


class NoPipesError(ValueError):
    """No pipe run was found on any layer whose name is a known gas."""


def plain(s):
    s = re.sub(r"\\[fFHhCcTtQqWwAaLlOoKkpP][^;\\]*;", "", s or "")
    return re.sub(r"\s+", " ", s.replace("\\P", " ").replace("{", "").replace("}", "")).strip()


def gas_of_layer(name):
    n = (name or "").strip()
    for g, rx in C.GAS_LAYER_PATTERNS:
        if re.fullmatch(rx, n, re.I):
            return g
    return None


def bdist(p, b):
    """Distance from point p to the rectangle b (0 inside)."""
    return math.hypot(max(b[0] - p[0], 0, p[0] - b[2]), max(b[1] - p[1], 0, p[1] - b[3]))


def _runs(e):
    pts = [tuple(q[:2]) for q in e["p"]]
    if e.get("closed") and len(pts) > 2:
        pts.append(pts[0])
    return [(a, b) for a, b in zip(pts, pts[1:]) if a != b]


def segments(ents):
    """[(gas, (x1,y1), (x2,y2), handle)] for every pipe run on a gas layer."""
    out = []
    for e in ents:
        g = gas_of_layer(e["l"])
        if g and e["t"] in PIPE_TYPES and e.get("p"):
            out.extend((g, a, b, e["h"]) for a, b in _runs(e))
    return out


def cluster(segs, cell, reach):
    """Group pipe segments into separate plan sheets: occupied grid cells joined when within `reach` cells."""
    occ = defaultdict(list)
    for i, (g, a, b, h) in enumerate(segs):
        L = math.hypot(b[0] - a[0], b[1] - a[1])
        n = max(1, int(L / (cell / 2)))
        for k in range(n + 1):
            t = k / n
            occ[(int(math.floor((a[0] + t * (b[0] - a[0])) / cell)), int(math.floor((a[1] + t * (b[1] - a[1])) / cell)))].append(i)
    seen, groups = set(), []
    offs = [(dx, dy) for dx in range(-reach, reach + 1) for dy in range(-reach, reach + 1)]
    for c0 in list(occ):
        if c0 in seen:
            continue
        seen.add(c0)
        stack, members = [c0], set()
        while stack:
            c = stack.pop()
            members.update(occ[c])
            for dx, dy in offs:
                c2 = (c[0] + dx, c[1] + dy)
                if c2 in occ and c2 not in seen:
                    seen.add(c2)
                    stack.append(c2)
        groups.append(sorted(members))
    return groups


def bbox_of(segs, idx):
    xs = [v for i in idx for v in (segs[i][1][0], segs[i][2][0])]
    ys = [v for i in idx for v in (segs[i][1][1], segs[i][2][1])]
    return (min(xs), min(ys), max(xs), max(ys))


def _reach_cells():
    return int(math.ceil(C.SHEET_GAP_M / C.SHEET_CELL_M))


def scale_report(segs, scales=C.SCALE_CANDIDATES):
    """{metres per unit: (longer side m, shorter side m, sheets)} of the largest plan sheet under each candidate unit."""
    report = {}
    for s in scales:
        groups = cluster(segs, C.SHEET_CELL_M / s, _reach_cells())
        cand = [gr for gr in groups if len(gr) >= C.SHEET_SHARE_MIN * len(segs)] or groups
        boxes = [bbox_of(segs, gr) for gr in cand]
        b = max(boxes, key=lambda b: (math.hypot(b[2] - b[0], b[3] - b[1]), b))
        w, h = (b[2] - b[0]) * s, (b[3] - b[1]) * s
        report[s] = (round(max(w, h), 1), round(min(w, h), 1), len(groups))
    return report


def plausible(entry):
    """True when the largest sheet has the size of a building floor."""
    return C.SHEET_SPAN_MIN_M <= entry[0] <= C.SHEET_SPAN_MAX_M and entry[1] >= C.SHEET_SIDE_MIN_M


def floor_ids(text):
    t = text.upper()
    ids = []
    m = re.search(r"(\d)\s*[-,&]\s*(\d)\s*(?:ST|ND|RD|TH)?", t)
    if m and RX_FLOORWORD.search(t):
        ids = list(range(int(m.group(1)), int(m.group(2)) + 1))
    for fid, rx in C.FLOOR_WORDS:
        if re.search(rx, t, re.I) and fid not in ids:
            ids.append(fid)
    if not ids:
        m = re.search(r"\b(\d{1,2})\s*(?:ST|ND|RD|TH)?[\s.]*FLOOR", t)
        if m:
            ids = [int(m.group(1))]
    return sorted(ids)


def read(dumped, unit_m, confirm_unit=False):
    """dumped: dump.dump() result. unit_m: metres per drawing unit, chosen by the engineer.
    ``confirm_unit``: the engineer confirmed the unit against a known dimension; the sanity stop becomes an issue."""
    ents, blocks = dumped["ents"], dumped["blocks"]
    segs = segments(ents)
    model = {"issues": []}
    if not segs:
        raise NoPipesError("no pipe runs found on gas layers")
    s = float(unit_m)
    if not s > 0:
        raise ValueError("unit_m must be positive (metres per drawing unit)")
    rep = scale_report(segs, tuple(sorted(set(C.SCALE_CANDIDATES) | {s})))
    model["scale_report"] = {repr(k): list(v) for k, v in sorted(rep.items())}
    others = [k for k in sorted(rep) if k != s and plausible(rep[k])]
    if not plausible(rep[s]):
        msg = ("drawing unit check failed: with %g m per drawing unit the largest plan sheet measures %.1f x %.1f m; a building "
               "floor is expected between %g and %g m long and at least %g m wide. Units that would pass: %s"
               % (s, rep[s][0], rep[s][1], C.SHEET_SPAN_MIN_M, C.SHEET_SPAN_MAX_M, C.SHEET_SIDE_MIN_M,
                  ", ".join("%g" % k for k in others) or "none of %s" % (C.SCALE_CANDIDATES,)))
        if not confirm_unit:
            raise UnitSanityError(msg)
        model["issues"].append(msg + " (unit confirmed by the engineer; read continued)")
    elif others:
        model["issues"].append("drawing unit: %g m per unit passes the size check, and so would %s; confirm against a known dimension"
                               % (s, ", ".join("%g" % k for k in others)))
    model["scale"] = s
    U = lambda metres: metres / s  # metres -> drawing units

    # ---------------- sheets
    groups = cluster(segs, C.SHEET_CELL_M / s, _reach_cells())
    titles = []
    for e in ents:
        if e["t"] in ("TEXT", "MTEXT") and e.get("s") and e.get("p"):
            t = plain(e["s"])
            if C.TITLE_LEN[0] <= len(t) <= C.TITLE_LEN[1] and RX_FLOORWORD.search(t):
                ids = floor_ids(t)
                if ids:
                    titles.append((tuple(e["p"][:2]), t, ids))
    sheets = []
    for idx in sorted(groups, key=lambda ix: (bbox_of(segs, ix)[:2], ix[0])):
        b = bbox_of(segs, idx)
        length = sum(math.hypot(segs[i][2][0] - segs[i][1][0], segs[i][2][1] - segs[i][1][1]) for i in idx) * s
        if length < C.STRAY_SHEET_M:
            model["issues"].append("stray pipe fragment ignored at (%.0f,%.0f), %.1f m" % (b[0], b[1], length))
            continue
        sheets.append({"id": len(sheets), "name": "S%d" % (len(sheets) + 1), "floors": [], "bbox": b, "seg_idx": idx, "pipe_m": round(length, 1),
                       "size_m": (round((b[2] - b[0]) * s, 1), round((b[3] - b[1]) * s, 1))})
    pairs = sorted((bdist(t[0], sh["bbox"]), sh["id"], ti) for sh in sheets for ti, t in enumerate(titles) if bdist(t[0], sh["bbox"]) <= U(C.TITLE_REACH_M))
    used_s, used_t = set(), set()
    for d, sid, ti in pairs:                      # nearest title wins, each title names one sheet only
        if sid in used_s or ti in used_t:
            continue
        used_s.add(sid); used_t.add(ti)
        sheets[sid]["name"], sheets[sid]["floors"] = titles[ti][1], titles[ti][2]
    model["sheets"] = sheets

    # ---------------- gases found (layer evidence) and layers that may be a gas but match none
    gases = {}
    for e in ents:
        g = gas_of_layer(e["l"])
        if g and e["t"] in PIPE_TYPES and e.get("p"):
            rec = gases.setdefault(g, {"layers": set(), "runs": 0, "pipe_m": 0.0})
            rec["layers"].add(e["l"]); rec["runs"] += 1
            rec["pipe_m"] += sum(geom.seg_len(a, b) for a, b in _runs(e)) * s
    model["gases"] = {g: {"layers": sorted(v["layers"]), "runs": v["runs"], "pipe_m": round(v["pipe_m"], 2)} for g, v in sorted(gases.items())}

    # ---------------- symbols
    cache = {}
    gas_txt_block = {}

    def block_has_gas_text(n):
        if n not in gas_txt_block:
            gas_txt_block[n] = any(x.get("t") in ("TEXT", "MTEXT", "ATTDEF", "ATTRIB") and RX_GASTXT.search(plain(x.get("s") or "")) for x in blocks.get(n, {}).get("entities", []))
        return gas_txt_block[n]
    syms = []
    for e in ents:
        if e["t"] != "INSERT":
            continue
        n = e["n"]
        notgas = bool(RX_NOTGAS.search(n))
        kind = "box" if RX_BOX.search(n) else "lva" if RX_LVA.search(n) else "term" if (RX_TERM.search(n) and not notgas) else "plant" if (RX_PLANT.search(n) and not notgas) else "bed" if (RX_BED.search(n) and not notgas) else None
        if kind is None and not notgas and (gas_of_layer(e["l"]) or block_has_gas_text(n)):
            kind = "gasish"
        if kind is None:
            continue
        bb = geom.insert_bbox(e, blocks, cache=cache)
        if bb is None or max(bb[2] - bb[0], bb[3] - bb[1]) * s > C.SYMBOL_MAX_SIZE_M:
            continue
        c = geom.bbox_center(bb)
        m_ = U(C.SYMBOL_SHEET_MARGIN_M)
        sh = next((sh["id"] for sh in sheets if sh["bbox"][0] - m_ <= c[0] <= sh["bbox"][2] + m_ and sh["bbox"][1] - m_ <= c[1] <= sh["bbox"][3] + m_), None)
        if sh is None:
            continue
        strong = kind in ("box", "lva") or bool(gas_of_layer(e["l"])) or not RX_FAMILY.search(n)
        syms.append({"h": e["h"], "n": n, "layer": e["l"], "kind": kind, "bb": bb, "c": c, "sheet": sh, "strong": strong})
    model["symbols"] = syms
    circ = [e for e in ents if e["t"] == "CIRCLE" and gas_of_layer(e["l"]) and e["r"] * s <= C.RISER_RADIUS_MAX_M]
    model["layer_questions"] = _suspect_layers(ents, syms, s)
    for q in model["layer_questions"]:
        model["issues"].append("layer %r matches no known gas but its lines behave like gas pipes (%d ends at valve boxes, %d at terminal units, "
                               "%.1f m of lines): its pipes are NOT in the calculation until the engineer says which gas it is"
                               % (q["layer"], q["ends_at_valve_boxes"], q["ends_at_units"], q["length_m"]))

    # ---------------- graphs, repairs, components
    comps_out, repairs = [], Counter()
    graphs = {}                                    # (sheet, gas) -> (graph, port_of, risers): in memory, for pipes.py
    for sh in sheets:
        pool = [r for r in syms if r["sheet"] == sh["id"]]
        gasy = [r for r in pool if r["kind"] != "bed"]
        beds = [r for r in pool if r["kind"] == "bed"]
        by_gas = defaultdict(list)
        for i in sh["seg_idx"]:
            g, a, b, h = segs[i]
            by_gas[g].append(((a, b), h))
        for gas, sub in by_gas.items():
            g = net.build_graph(sub, gas, U(C.NODE_TOL_M))
            rm = U(C.RISER_SHEET_MARGIN_M)
            cs = [c for c in circ if gas_of_layer(c["l"]) == gas and sh["bbox"][0] - rm <= c["p"][0] <= sh["bbox"][2] + rm and sh["bbox"][1] - rm <= c["p"][1] <= sh["bbox"][3] + rm]
            at_circle = lambda p: any(math.hypot(p[0] - c["p"][0], p[1] - c["p"][1]) <= c["r"] + U(C.RISER_CIRCLE_PAD_M) for c in cs)
            boxes = [r for r in gasy if r["kind"] == "box"]
            port_of = {}
            for bx in boxes:                       # separate what enters a valve box from what leaves it
                inside = lambda n: bdist(g.nodes[n], bx["bb"]) <= U(C.BOX_INSIDE_M)
                for a in list(g.adj):
                    for b in list(g.adj[a]):
                        if a < b and b in g.adj[a] and not inside(a) and not inside(b) and seg_hits_box(g.nodes[a], g.nodes[b], bx["bb"], 0.0):
                            del g.adj[a][b]; del g.adj[b][a]          # a pipe drawn straight through the box
                            port_of[a] = bx["h"]; port_of[b] = bx["h"]
                for u in list(g.adj):
                    if not inside(u):
                        continue
                    if len(g.adj[u]) >= 2:                              # two pipes sharing one point inside the box
                        for v in list(g.adj[u]):
                            del g.adj[u][v]; del g.adj[v][u]
                            if not inside(v):
                                port_of[v] = bx["h"]
                    elif len(g.adj[u]) == 1:
                        port_of[u] = bx["h"]
                for u in list(g.adj):
                    if len(g.adj[u]) == 1 and u not in port_of and bdist(g.nodes[u], bx["bb"]) <= U(C.PORT_M):
                        port_of[u] = bx["h"]
            for u in [u for u in list(g.adj) if not g.adj[u]]:
                del g.adj[u]; port_of.pop(u, None)
            # an end that already reaches a symbol is attached to it and must never be "repaired" onto a neighbouring run
            free = lambda p: not any(bdist(p, r["bb"]) <= U(C.TOUCH_M if r["strong"] else C.FREE_M) for r in gasy) and not at_circle(p)
            near_box = lambda p: any(bdist(p, r["bb"]) <= U(C.FREE_BOX_M) for r in boxes)
            guard = _Sides(g, port_of)             # a repair may never join the two sides of one valve box
            for kind in _repair(g, free, U(C.SNAP_M), U(C.RAY_M), U(C.JUMP_M), near_box, guard):
                repairs[kind] += 1
            if guard.refused:
                model["issues"].append("sheet %d %s: %d gap repair(s) refused because they would bridge a valve box" % (sh["id"], gas, guard.refused))
            graphs[(sh["id"], gas)] = (g, port_of, cs)
            for comp in g.components():
                touch, ends = {}, []
                for u in [n for n in comp if n in port_of or len(g.adj[n]) <= 1]:
                    p = g.nodes[u]
                    if u in port_of:
                        touch[port_of[u]] = "box"; ends.append({"p": p, "to": port_of[u], "kind": "box"}); continue
                    best = min((r for r in gasy if r["strong"] and r["kind"] != "box"), key=lambda r: bdist(p, r["bb"]), default=None)
                    if best is None or bdist(p, best["bb"]) > U(C.TOUCH_M):
                        best = min((r for r in gasy if not r["strong"] and r["kind"] != "box"), key=lambda r: bdist(p, r["bb"]), default=None)
                    if best is not None and bdist(p, best["bb"]) <= U(C.TOUCH_M):
                        touch[best["h"]] = best["kind"]
                        ends.append({"p": p, "to": best["h"], "kind": best["kind"]})
                    elif at_circle(p):
                        ends.append({"p": p, "to": None, "kind": "riser"})
                    else:
                        bed = min(beds, key=lambda r: bdist(p, r["bb"]), default=None)
                        if bed is not None and bdist(p, bed["bb"]) <= U(C.BED_TOUCH_M):
                            touch[bed["h"]] = "bed"
                            ends.append({"p": p, "to": bed["h"], "kind": "bed"})
                        else:
                            ends.append({"p": p, "to": None, "kind": "open"})
                comps_out.append({"sheet": sh["id"], "gas": gas, "len_m": round(g.length(comp) * s, 2), "touch": touch, "ends": ends, "nodes": len(comp),
                                  "handles": sorted({g.edge_handle.get((min(a, b), max(a, b))) for a in comp for b in g.adj[a] if g.edge_handle.get((min(a, b), max(a, b)))})})
    model["components"] = comps_out
    model["_graphs"] = graphs
    model["repairs"] = dict(sorted(repairs.items()))
    _zones(model)
    return model


def _suspect_layers(ents, syms, s):
    """Layers whose name is no known gas but whose lines behave like gas pipes: asked about, never guessed, never
    dropped silently. Evidence (all three): the layer's lines enter and leave at least SUSPECT_LAYER_MIN_BOXES valve
    boxes; at least SUSPECT_LAYER_MIN_END_SHARE of its line ends stand at valve boxes or terminal units (walls and
    dimensions pass by gas symbols, they do not end at them); it holds more than a stray fragment of line."""
    marks = [r for r in syms if r["kind"] in ("box", "term", "gasish")]
    if not any(r["kind"] == "box" for r in marks):
        return []
    reach = {True: C.PORT_M / s, False: C.TOUCH_M / s}
    cell = max(max(b["bb"][2] - b["bb"][0], b["bb"][3] - b["bb"][1]) for b in marks) + 2 * max(reach.values())
    grid = defaultdict(list)
    for b in marks:
        grid[(int(b["c"][0] // cell), int(b["c"][1] // cell))].append(b)

    def at_symbol(p):
        kx, ky = int(p[0] // cell), int(p[1] // cell)
        hits = [b for dx in (-1, 0, 1) for dy in (-1, 0, 1) for b in grid.get((kx + dx, ky + dy), ())
                if bdist(p, b["bb"]) <= reach[b["kind"] == "box"]]
        return min(hits, key=lambda b: (b["kind"] != "box", bdist(p, b["bb"]), b["h"])) if hits else None
    found = {}
    for e in ents:
        if e["t"] not in PIPE_TYPES or not e.get("p") or gas_of_layer(e["l"]) or e.get("closed"):
            continue
        runs = _runs(e)
        if not runs:
            continue
        rec = found.setdefault(e["l"], {"layer": e["l"], "runs": 0, "length_m": 0.0, "ends": 0, "ends_at_valve_boxes": 0, "ends_at_units": 0,
                                        "boxes": Counter(), "at": None})
        rec["runs"] += 1
        rec["length_m"] += sum(geom.seg_len(a, b) for a, b in runs) * s
        for p in (runs[0][0], runs[-1][1]):
            rec["ends"] += 1
            hit = at_symbol(p)
            if hit is None:
                continue
            if hit["kind"] == "box":
                rec["ends_at_valve_boxes"] += 1
                rec["boxes"][hit["h"]] += 1
                if rec["at"] is None:
                    rec["at"] = [p[0], p[1]]
            else:
                rec["ends_at_units"] += 1
    out = []
    for k, v in sorted(found.items()):
        through = sum(1 for n in v["boxes"].values() if n >= 2)
        share = (v["ends_at_valve_boxes"] + v["ends_at_units"]) / v["ends"]
        if through >= C.SUSPECT_LAYER_MIN_BOXES and share >= C.SUSPECT_LAYER_MIN_END_SHARE and v["length_m"] >= C.STRAY_SHEET_M:
            v = dict(v, length_m=round(v["length_m"], 2), valve_boxes_passed=through, end_share=round(share, 3))
            v.pop("boxes")
            out.append(v)
    return out


def seg_hits_box(a, b, bb, pad):
    """True when segment a-b touches the rectangle bb grown by pad (Liang-Barsky clipping)."""
    x0, y0, x1, y1 = bb[0] - pad, bb[1] - pad, bb[2] + pad, bb[3] + pad
    dx, dy = b[0] - a[0], b[1] - a[1]; t0, t1 = 0.0, 1.0
    for p, q in ((-dx, a[0] - x0), (dx, x1 - a[0]), (-dy, a[1] - y0), (dy, y1 - a[1])):
        if abs(p) < 1e-12:
            if q < 0:
                return False
        else:
            t = q / p
            if p < 0:
                t0 = max(t0, t)
            else:
                t1 = min(t1, t)
            if t0 > t1:
                return False
    return True


class _Sides:
    """Which valve boxes each connected piece touches (union-find), so that a repair joining both sides of one box is refused."""
    def __init__(self, g, port_of):
        self.par, self.box, self.cid, self.refused = [], [], {}, 0
        for i, comp in enumerate(g.components()):
            self.par.append(i); self.box.append({port_of[n] for n in comp if n in port_of})
            for n in comp:
                self.cid[n] = i

    def find(self, i):
        while self.par[i] != i:
            self.par[i] = self.par[self.par[i]]; i = self.par[i]
        return i

    def can(self, u, v):
        a, b = self.find(self.cid[u]), self.find(self.cid[v])
        if a == b or not (self.box[a] & self.box[b]):
            return True
        self.refused += 1
        return False

    def did(self, u, v, new=None):
        if new is not None and new not in self.cid:
            self.cid[new] = self.cid[v]
        a, b = self.find(self.cid[u]), self.find(self.cid[v])
        if a != b:
            self.par[b] = a; self.box[a] |= self.box[b]


def _repair(g, free, snap, ray, jump, near_box=lambda p: False, guard=None):
    """Direction-aware gap repairs on free pipe ends: snap, extend, jump. Returns the list of repair kinds applied."""
    done = []

    def outdir(u):
        nb = next(iter(g.adj[u])); p, q = g.nodes[u], g.nodes[nb]; L = geom.seg_len(p, q) or 1.0
        return ((p[0] - q[0]) / L, (p[1] - q[1]) / L), nb

    def split(a, b, X):
        pa, pb = g.nodes[a], g.nodes[b]
        if geom.seg_len(pa, X) <= g.tol:
            return a
        if geom.seg_len(pb, X) <= g.tol:
            return b
        g.nodes.append(X); x = len(g.nodes) - 1
        h = g.edge_handle.get((min(a, b), max(a, b)))
        del g.adj[a][b]; del g.adj[b][a]
        for m in (a, b):
            w = geom.seg_len(g.nodes[m], X); g.adj[m][x] = w; g.adj[x][m] = w; g.edge_handle[(min(m, x), max(m, x))] = h
        return x
    for u in [n for n in list(g.adj) if len(g.adj[n]) == 1]:
        if len(g.adj[u]) != 1:
            continue
        p = g.nodes[u]
        if not free(p):
            continue
        d, nb = outdir(u)
        side_ok = not near_box(p)          # beside a valve box only a straight-on jump is allowed
        best = None
        for v in list(g.adj) if side_ok else []:
            if v in (u, nb):
                continue
            dd = geom.seg_len(p, g.nodes[v])
            if dd <= snap and (best is None or dd < best[0]) and (guard is None or guard.can(u, v)):
                best = (dd, v)
        if best:
            g.adj[u][best[1]] = best[0]; g.adj[best[1]][u] = best[0]; done.append("snap")
            if guard:
                guard.did(u, best[1])
            continue
        best = None
        for a in list(g.adj) if side_ok else []:
            for b in list(g.adj[a]):
                if a >= b or u in (a, b):
                    continue
                pa, pb = g.nodes[a], g.nodes[b]
                ex, ey = pb[0] - pa[0], pb[1] - pa[1]
                den = d[0] * ey - d[1] * ex
                if abs(den) < 1e-9:
                    continue
                t = ((pa[0] - p[0]) * ey - (pa[1] - p[1]) * ex) / den
                sx = ((pa[0] - p[0]) * d[1] - (pa[1] - p[1]) * d[0]) / den
                if -ray <= t <= ray and -1e-6 <= sx <= 1 + 1e-6:
                    if nb in (a, b) and t < 0:
                        continue
                    if guard is not None and not guard.can(u, a):
                        continue
                    if best is None or abs(t) < abs(best[0]):
                        best = (t, a, b, (p[0] + t * d[0], p[1] + t * d[1]))
        if best:
            t, a, b, X = best
            x = split(a, b, X)
            if x != u:
                g.adj[u][x] = abs(t); g.adj[x][u] = abs(t); done.append("extend")
                if guard:
                    guard.did(u, a, x)
                continue
        best = None
        for v in list(g.adj):
            if v == u or len(g.adj[v]) != 1 or not free(g.nodes[v]):
                continue
            q = g.nodes[v]; wx, wy = q[0] - p[0], q[1] - p[1]; L = math.hypot(wx, wy)
            if L < 1e-9 or L > jump:
                continue
            along = wx * d[0] + wy * d[1]; lateral = abs(wx * d[1] - wy * d[0])
            dv, _ = outdir(v)
            if (along > 0 and lateral <= snap * C.JUMP_LATERAL_FRACTION and (dv[0] * d[0] + dv[1] * d[1]) < C.JUMP_FACING_COS
                    and (best is None or L < best[0]) and (guard is None or guard.can(u, v))):
                best = (L, v)
        if best:
            g.adj[u][best[1]] = best[0]; g.adj[best[1]][u] = best[0]; done.append("jump")
            if guard:
                guard.did(u, best[1])
    return done


def _zones(model):
    """Roles of components (header / feed / zone / loose) and terminal units: symbols, single-gas outlet sets and
    unmarked pipe-end clusters."""
    s = model["scale"]
    sym = {r["h"]: r for r in model["symbols"]}
    comps = model["components"]
    by_box = defaultdict(list)
    for ci, c in enumerate(comps):
        c["boxes"] = [h for h, k in c["touch"].items() if k == "box"]
        c["terms"] = [h for h, k in c["touch"].items() if k in ("term", "bed", "gasish")]
        c["src"] = any(e["kind"] == "riser" for e in c["ends"]) or any(k == "plant" for k in c["touch"].values())
        c["role"] = "header" if (c["src"] or len(c["boxes"]) >= 2) else "zone" if len(c["boxes"]) == 1 else "loose"
        for h in c["boxes"]:
            by_box[(h, c["gas"])].append(ci)
    for (h, gas), cis in by_box.items():           # a single-box floor: the side without outlets is the feed
        single = [ci for ci in cis if comps[ci]["role"] == "zone"]
        if len(single) >= 2:
            load = lambda ci: len(comps[ci]["terms"]) * 10 + sum(1 for e in comps[ci]["ends"] if e["kind"] == "open")
            feed = min(single, key=load)
            if not comps[feed]["terms"] and load(feed) <= 1:
                comps[feed]["role"] = "feed"
    units = {}

    def add(key, name, kind, sheet, c, gas, ci):
        u = units.setdefault(key, {"h": key, "n": name, "kind": kind, "sheet": sheet, "c": list(c), "gas": {}})
        u["gas"].setdefault(gas, []).append({"comp": ci, "role": comps[ci]["role"], "boxes": comps[ci]["boxes"]})
    for ci, c in enumerate(comps):
        for h in c["terms"]:
            add(h, sym[h]["n"], sym[h]["kind"] if sym[h]["strong"] else "family", sym[h]["sheet"], sym[h]["c"], c["gas"], ci)
    # single-gas outlets standing together are one unit
    ones = [u for u in units.values() if RX_SINGLE.search(u["n"])]
    used = set()
    for u in ones:
        if u["h"] in used:
            continue
        grp = [v for v in ones if v["h"] not in used and v["sheet"] == u["sheet"] and math.hypot(v["c"][0] - u["c"][0], v["c"][1] - u["c"][1]) * s <= C.OUTLET_SET_M]
        if len(grp) > 1:
            for v in grp[1:]:
                for gname, lst in v["gas"].items():
                    u["gas"].setdefault(gname, []).extend(lst)
                used.add(v["h"]); del units[v["h"]]
            u["n"] = "outlet set (%d single outlets)" % len(grp); u["kind"] = "outlet-set"
    # unmarked units: open pipe ends of a zone standing together
    opens = [(ci, e) for ci, c in enumerate(comps) for e in c["ends"] if e["kind"] == "open" and c["role"] == "zone"]
    taken = set()
    for i, (ci, e) in enumerate(opens):
        if i in taken:
            continue
        grp = [j for j, (cj, f) in enumerate(opens) if j not in taken and comps[cj]["sheet"] == comps[ci]["sheet"] and math.hypot(f["p"][0] - e["p"][0], f["p"][1] - e["p"][1]) * s <= C.UNIT_MERGE_M]
        taken.update(grp)
        cx = sum(opens[j][1]["p"][0] for j in grp) / len(grp); cy = sum(opens[j][1]["p"][1] for j in grp) / len(grp)
        key = "bare@%d,%d" % (round(cx), round(cy))
        for j in grp:
            add(key, C.UNMARKED_UNIT_NAME, "bare", comps[opens[j][0]]["sheet"], (cx, cy), comps[opens[j][0]]["gas"], opens[j][0])
    model["units"] = list(units.values())
