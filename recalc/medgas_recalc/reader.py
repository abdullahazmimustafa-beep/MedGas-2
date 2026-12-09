"""Read one floor's hand-drawn routes into a network, or say exactly why it cannot be read.

Pure geometry: no drawing file, no bundle state. ``build`` takes straight pieces and the fixed markers of the floor
(riser, source, valve boxes, outlets) and returns the tree the engineer drew, classified the way the bundle names
its pipes, together with the problems that stop a calculation and the notices that do not.

Rules applied (the same ones the engineer is given):
  * a joint exists only where a line END (or a polyline corner) meets something; two lines that merely cross are
    a crossing, never a joint;
  * an end closer than ``heal_m`` to a marker, to another end or to a line is joined by the code and logged; an end
    between ``heal_m`` and ``near_m`` is reported as a near miss and NOT joined;
  * every outlet is fed through its own valve box only; no loops. A pipe may end at an outlet or run on through it.
Nothing is guessed: what cannot be decided from the drawing is reported with its place.
"""
from __future__ import annotations

import math
from collections import defaultdict, namedtuple

import networkx as nx

Anchor = namedtuple("Anchor", "kind id xy zone")     # kind: riser | source | box | outlet ; zone: the box's or the outlet's zone

ON_LINE = 1e-6          # a point this close to a line (drawing units x its length) lies on it: the bundle's own tee rule


def _node(xy):
    return (round(float(xy[0]), 4), round(float(xy[1]), 4))


def _proj(p, a, b):
    """(distance from p to segment ab, the nearest point on it, its position 0..1 along ab)."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    L2 = dx * dx + dy * dy
    if L2 <= 0.0:
        return math.dist(p, a), a, 0.0
    t = max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / L2))
    q = (a[0] + t * dx, a[1] + t * dy)
    return math.dist(p, q), q, t


class _Index:
    """Bucket index of points or segments, so that every search stays local on a whole-hospital floor."""

    def __init__(self, size):
        self.size, self.b = size, defaultdict(list)

    def _keys(self, x0, y0, x1, y1):
        s = self.size
        for i in range(int(math.floor(min(x0, x1) / s)), int(math.floor(max(x0, x1) / s)) + 1):
            for j in range(int(math.floor(min(y0, y1) / s)), int(math.floor(max(y0, y1) / s)) + 1):
                yield (i, j)

    def add(self, item, x0, y0, x1=None, y1=None):
        for k in self._keys(x0, y0, x0 if x1 is None else x1, y0 if y1 is None else y1):
            self.b[k].append(item)

    def near(self, p, r):
        seen, out = set(), []
        for k in self._keys(p[0] - r, p[1] - r, p[0] + r, p[1] + r):
            for it in self.b.get(k, ()):
                if id(it) not in seen:
                    seen.add(id(it)); out.append(it)
        return out


def _label(a):
    return f"{'valve box' if a.kind == 'box' else a.kind} {a.id}"


def build(segments, anchors, f, heal_m=0.05, near_m=0.30, min_piece_m=0.0001, tee_m=0.0005):
    """segments: [((x, y), (x, y)), ...] in drawing units; anchors: [Anchor]; f: metres per drawing unit.

    Returns {"edges": [...], "connected": {outlet ids}, "blocking": [...], "notices": [...], "root": node or None}.
    ``edges`` (only when nothing is blocking... they are always returned for what could be read) are straight
    pieces {"pts": [a, b], "level": backbone|zone|terminal, "zone", "demand", "length"} of the tree joined to the
    riser, in a fixed order. Every problem and notice carries "code", "xy" (drawing units) and its own fields."""
    heal, near, tee = heal_m / f, near_m / f, tee_m / f
    blocking, notices = [], []
    anchors = sorted(anchors, key=lambda a: (a.kind, str(a.id)))
    a_at = {}
    for a in anchors:
        a_at.setdefault(_node(a.xy), a)

    # 1. pieces: canonical direction, duplicates and double clicks dropped, fixed order
    segs = set()
    for p, q in segments:
        p, q = (float(p[0]), float(p[1])), (float(q[0]), float(q[1]))
        if math.dist(p, q) * f < min_piece_m:
            continue
        segs.add((p, q) if p <= q else (q, p))
    segs = sorted(segs)
    if not segs:
        return {"edges": [], "connected": set(), "blocking": [], "root": None,
                "notices": [{"code": "OUTLET_WITHOUT_PIPE", "ref": a.id, "xy": tuple(a.xy)} for a in anchors if a.kind == "outlet"]}

    cell = max(near, heal, 0.25 / f) * 4
    ai = _Index(cell)
    for a in anchors:
        ai.add(a, a.xy[0], a.xy[1])
    # 2. joining small gaps. Only a FREE end moves (an end no other piece shares, not on a marker, not already
    #    lying on a line): a corner or a joint drawn exactly never moves. Free ends, markers and exact joints
    #    within the tolerance of each other are brought together NEAREST PAIR FIRST, and never when that would
    #    (i) put both ends of one piece on one point (a short piece is never swallowed), (ii) join two markers or
    #    two exact joints, or (iii) move an end further than the tolerance. The result does not depend on the
    #    order the lines were drawn in. A free end still alone but within the tolerance of a line is put on it.
    def norm(ss):
        return sorted({(a, b) if a <= b else (b, a) for a, b in ss if a != b})

    def joined(p, d, to, target):
        notices.append({"code": "GAP_JOINED", "xy": p, "gap_m": round(d * f, 4), "to": to,
                        "text": f"a line ended {round(d * f * 100, 1)} cm short of {to}: joined by the code"})
        move[p] = target
    segs = norm((_node(p), _node(q)) for p, q in segs)
    deg, other = defaultdict(int), {}
    for p, q in segs:
        deg[p] += 1; deg[q] += 1
        other[p], other[q] = q, p                               # only read for free ends, where it is unique
    s0 = _Index(cell)
    for s_ in segs:
        s0.add(s_, s_[0][0], s_[0][1], s_[1][0], s_[1][1])

    def on_a_line(p):
        # ... on its run, away from that line's own ends (near an end the two ends are a gap to join, not a tee)
        return any(p not in s_ and _proj(p, s_[0], s_[1])[0] <= tee and min(math.dist(p, s_[0]), math.dist(p, s_[1])) > heal for s_ in s0.near(p, tee))
    free = sorted(p for p in deg if deg[p] == 1 and p not in a_at and not on_a_line(p))     # an end ON a line is a tee already
    adj = defaultdict(list)
    for p, q in segs:
        adj[p].append(q); adj[q].append(p)

    def own(p, reach=3.0):
        """Points this end is already joined to by drawn pieces within a short way (3 x the tolerance): joining the
        end to one of them would only make a tiny loop or swallow the pieces between."""
        seen, todo = {p: 0.0}, [p]
        while todo:
            n = todo.pop()
            for m in adj[n]:
                d = seen[n] + math.dist(n, m)
                if d <= reach * heal and d < seen.get(m, math.inf):
                    seen[m] = d; todo.append(m)
        return seen
    own_of = {p: own(p) for p in free}
    # clusters: one per free end, one per marker, one per exact joint (the last two cannot move)
    cl = {}                                                     # id -> {"ends": [free ends], "fix": (point, rank, label) or None}
    where = _Index(cell)                                        # (point, cluster id)
    for p in free:
        cl[("e", p)] = {"ends": [p], "fix": None}
        where.add((p, ("e", p)), p[0], p[1])
    for n, a in a_at.items():
        cl[("f", n)] = {"ends": [], "fix": (n, 0, _label(a))}
        where.add((n, ("f", n)), n[0], n[1])
    for p in deg:
        if deg[p] > 1 and p not in a_at:
            cl[("f", p)] = {"ends": [], "fix": (p, 1, "a joint")}
            where.add((p, ("f", p)), p[0], p[1])
    pairs = []
    for p in free:
        for q, cid in where.near(p, heal):
            d = math.dist(p, q)
            if q != p and d <= heal and (cid[0] == "f" or q > p) and q not in own_of[p]:
                pairs.append((d, 0 if cid[0] == "f" else 1, p, q, cid))
    pairs.sort()
    cid_of = {p: ("e", p) for p in free}
    alias = {}

    def root_of(c):
        while c in alias:
            c = alias[c]
        return c
    for d, _, p, q, qc in pairs:
        ca, cb = root_of(cid_of[p]), root_of(qc)
        if ca == cb:
            continue
        A, B = cl[ca], cl[cb]
        if A["fix"] and B["fix"]:
            continue                                            # (ii)
        ends = A["ends"] + B["ends"]
        fix = A["fix"] or B["fix"]
        rep = fix[0] if fix else min(ends)
        if any(other[e] in ends or other[e] == rep or rep in own_of[e] and rep != e or any(x in own_of[e] for x in ends if x != e) for e in ends):
            continue                                            # (i)
        if any(math.dist(e, rep) > heal for e in ends):
            continue                                            # (iii)
        keep, drop = (ca, cb) if (A["fix"] or (not B["fix"] and ca < cb)) else (cb, ca)
        cl[keep] = {"ends": sorted(ends), "fix": fix}
        alias[drop] = keep
        del cl[drop]
    move, grouped = {}, set()
    for c, v in sorted(cl.items(), key=lambda kv: (kv[1]["ends"][:1], str(kv[0]))):
        if not v["ends"] or (len(v["ends"]) == 1 and not v["fix"]):
            continue
        rep, lab = (v["fix"][0], v["fix"][2]) if v["fix"] else (min(v["ends"]), "a line end")
        grouped.update(v["ends"])
        for e in v["ends"]:
            if e != rep:
                joined(e, math.dist(e, rep), lab, rep)
    rest = [p for p in free if p not in grouped]
    segs = norm((move.get(p, p), move.get(q, q)) for p, q in segs)
    si = _Index(cell)                                           # c.
    for s in segs:
        si.add(s, s[0][0], s[0][1], s[1][0], s[1][1])
    onto = {}
    for p in rest:
        best = None
        mine = {move.get(x, x) for x in own_of[p]}
        for s in si.near(p, heal):
            if p in s or s[0] in mine or s[1] in mine:
                continue
            d, q, t = _proj(p, s[0], s[1])
            if d <= heal and (best is None or (d, s) < (best[0], best[2])):
                best = (d, q, s)
        if best is None or best[0] <= tee:
            continue                                            # nothing near, or the end already lies on the line (a tee)
        if math.dist(best[1], other[p]) * f < min_piece_m:
            continue
        notices.append({"code": "GAP_JOINED", "xy": p, "gap_m": round(best[0] * f, 4), "to": "a line",
                        "text": f"a line ended {round(best[0] * f * 100, 1)} cm short of a line: joined by the code"})
        onto[p] = (best[1][0], best[1][1])
    if onto:
        segs = norm((onto.get(p, p), onto.get(q, q)) for p, q in segs)

    # 4b. points closer together than the drawing can mean (the tee tolerance, 0.5 mm) are one point: a marker if one
    #     is among them, else the first. Without this, clutter of a fraction of a millimetre makes tiny loops.
    pts_all = sorted({p for s_ in segs for p in s_} | set(a_at))
    ti = _Index(max(tee * 8, 1e-9))
    for p in pts_all:
        ti.add(p, p[0], p[1])
    up = {p: p for p in pts_all}

    def top(p):
        while up[p] != p:
            up[p] = up[up[p]]
            p = up[p]
        return p
    for p in pts_all:
        for q in ti.near(p, tee):
            if q > p and math.dist(p, q) <= tee:
                ra, rb = top(p), top(q)
                if ra != rb:
                    keep = ra if (ra in a_at) or (rb not in a_at and ra < rb) else rb
                    up[rb if keep == ra else ra] = keep
    if any(top(p) != p for p in pts_all):
        segs = norm((top(_node(p)) if _node(p) in up else _node(p), top(_node(q)) if _node(q) in up else _node(q)) for p, q in segs)
    # 5. the graph: nodes are line ends and the markers that lie on a line; a node lying on a line splits it (tee)
    G = nx.Graph()
    for p, q in segs:
        a, b = _node(p), _node(q)
        if a != b:
            G.add_edge(a, b)
    si = _Index(cell)
    for s in segs:
        si.add(s, s[0][0], s[0][1], s[1][0], s[1][1])
    for n, a in a_at.items():
        if n in G:
            continue
        for s in si.near(n, tee):
            d, q, t = _proj(n, s[0], s[1])
            if d <= tee:
                G.add_node(n)
                break
    _split_tees(G, tee)
    for n in [n for n in G.nodes if G.degree(n) == 0]:
        G.remove_node(n)

    # 6. the root and what is joined to it
    by_kind = defaultdict(list)
    for a in anchors:
        by_kind[a.kind].append(a)
    root = next((_node(a.xy) for a in by_kind["source"] if _node(a.xy) in G), None) or next((_node(a.xy) for a in by_kind["riser"] if _node(a.xy) in G), None)
    outlet_at = defaultdict(list)                               # (two outlets marked on one point are both fed by the pipe that ends there)
    for a in by_kind["outlet"]:
        outlet_at[_node(a.xy)].append(a)
    outlet_at = dict(outlet_at)
    for n, al in sorted(outlet_at.items()):
        if len(al) > 1:
            notices.append({"code": "OUTLETS_ON_ONE_POINT", "xy": n, "refs": sorted(str(a.id) for a in al),
                            "text": f"{len(al)} outlets are marked on the same point ({', '.join(sorted(str(a.id) for a in al))}): both are counted; check the input drawing for a doubled block"})
    box_at = {_node(a.xy): a for a in by_kind["box"]}
    comps = sorted((sorted(c) for c in nx.connected_components(G)), key=lambda c: c[0])
    main = set(next((c for c in comps if root in c), []))
    for c in comps:
        if root in c:
            continue
        refs = sorted(str(a.id) for n in c if n in outlet_at for a in outlet_at[n])
        if refs:
            blocking.append({"code": "NOT_JOINED_TO_RISER", "xy": c[0], "refs": refs,
                             "text": f"{len(refs)} outlet(s) hang from pipes that are not joined to the riser"})
        else:
            notices.append({"code": "LOOSE_PIECE", "xy": c[0], "pieces": len(G.subgraph(c).edges),
                            "text": "a piece joined to nothing that feeds no outlet: left out of the result"})
    if root is None and any(n in G for n in outlet_at):
        blocking.append({"code": "NOTHING_AT_RISER", "xy": tuple(by_kind["riser"][0].xy) if by_kind["riser"] else None,
                         "text": "pipes are drawn on this floor but none starts at the riser (or the source)"})
    # 7. loops
    H = G.subgraph(main)
    if main and H.number_of_edges() >= H.number_of_nodes():
        cyc = min((sorted(c) for c in nx.cycle_basis(H)), key=lambda c: c[0])
        blocking.append({"code": "LOOP", "xy": cyc[0], "nodes": len(cyc), "text": "the pipes form a closed loop; the network must be a tree"})
    # 8. dead ends and near misses (a free end that reaches nothing)
    ni = _Index(cell)
    for n in G.nodes:
        ni.add(n, n[0], n[1])
    for n in sorted(G.nodes):
        if G.degree(n) != 1 or n in a_at:
            continue
        nb = next(iter(G[n]))
        ux, uy = n[0] - nb[0], n[1] - nb[1]
        ul = math.hypot(ux, uy) or 1.0

        def meant(t, d):
            """The thing lies where the line is heading (within 45 degrees of its direction), or right beside its end."""
            return d <= 1.5 * heal or ((t[0] - n[0]) * ux + (t[1] - n[1]) * uy) / (ul * d) >= 0.7071
        # A gap matters only when closing it would feed something: one side joined to the riser, the other not.
        # A stub left beside pipes that are already fed is a dead end, not a miss.
        best = None

        def cand(d, label, fed):
            nonlocal best
            if fed != (n in main) and (best is None or d < best[0]):
                best = (d, label)
        for a in ai.near(n, near):
            d = math.dist(n, a.xy)
            if 0 < d <= near and _node(a.xy) != nb and meant(a.xy, d):
                cand(d, _label(a), _node(a.xy) in main)
        for m in ni.near(n, near):
            d = math.dist(n, m)
            if m not in (n, nb) and 0 < d <= near and m not in a_at and meant(m, d):
                cand(d, "a line end", m in main)
        for s in si.near(n, near):
            if any(_node(e) in (n, nb) for e in s):
                continue
            d, q, t = _proj(n, s[0], s[1])
            if 0 < d <= near and meant(q, d):
                cand(d, "a line", _node(s[0]) in main or _node(s[1]) in main)
        if best:
            blocking.append({"code": "NEAR_MISS", "xy": n, "gap_m": round(best[0] * f, 4), "to": best[1],
                             "text": f"a line ends {round(best[0] * f * 100, 1)} cm from {best[1]}: too far to be joined by the code, and something is left without gas "
                                     "because of it. Join the two"})
        elif n in main:
            notices.append({"code": "DEAD_END", "xy": n, "text": "a line ends at nothing: it carries no gas and is left out of the result"})
    # 9. outlets
    par = {t: s for s, t in nx.bfs_edges(H, root)} if root in main and not any(b["code"] == "LOOP" for b in blocking) else None
    connected, zone_of_node = set(), {}
    for n, a in sorted(((n, a) for n, al in outlet_at.items() for a in al), key=lambda kv: str(kv[1].id)):
        if n not in G:
            notices.append({"code": "OUTLET_WITHOUT_PIPE", "ref": a.id, "xy": tuple(a.xy), "text": "no pipe ends at this outlet: it is left out of the calculation"})
            continue
        if n not in main:
            continue                                            # reported with its piece
        if par is None:
            continue
        path, m = [], n
        while m in par:
            m = par[m]; path.append(m)
        boxes = [box_at[m].zone for m in path if m in box_at]
        if a.zone not in boxes:
            blocking.append({"code": "NOT_THROUGH_OWN_BOX", "ref": a.id, "xy": n, "zone": a.zone, "through": boxes,
                             "text": f"this outlet is not fed through its own valve box ({a.zone})" + (f"; it is fed through {', '.join(map(str, boxes))}" if boxes else "")})
        elif len(boxes) > 1:
            blocking.append({"code": "THROUGH_ANOTHER_BOX", "ref": a.id, "xy": n, "zone": a.zone, "through": boxes,
                             "text": f"this outlet is fed through its own valve box and also through {', '.join(str(b) for b in boxes if b != a.zone)}"})
        else:
            connected.add(a.id)
    # 10. the tree, named the bundle's way
    edges = []
    if par is not None:
        zone_below = {}

        def zone_at(n):
            """The valve box above node n on its way to the root (None on the backbone)."""
            stack = []
            while n not in zone_below:
                stack.append(n)
                if n in box_at:
                    zone_below[n] = box_at[n].zone
                    break
                if n not in par:
                    zone_below[n] = None
                    break
                n = par[n]
            z = zone_below[n]
            for m in stack:
                zone_below.setdefault(m, z)
            return z
        # a piece that leads to no outlet carries no gas: it is not part of the result (it was reported above)
        # (on the source floor the pipe from the source to the riser feeds every other floor: the riser counts)
        through = {_node(a.xy) for a in by_kind["riser"]} if any(_node(a.xy) == root for a in by_kind["source"]) else set()
        feeds = {n: (n in outlet_at or n in through) for n in main}
        for s_, t_ in reversed(list(nx.bfs_edges(H, root))):
            feeds[s_] = feeds[s_] or feeds[t_]
        for child in sorted(par):
            if not feeds[child]:
                continue
            p = par[child]
            L = math.dist(p, child)
            a = None
            for a in outlet_at.get(child, ()):
                edges.append({"pts": [p, child], "level": "terminal", "zone": a.zone, "demand": a.id, "length": L})
            if a is None or G.degree(child) > 1:
                # (a pipe that feeds an outlet and runs on to the next one is both: the outlet's last piece and a run)
                z = zone_at(p)
                edges.append({"pts": [p, child], "level": "zone" if z is not None else "backbone", "zone": z, "demand": None, "length": L if a is None else 0.0})
    order = {"backbone": 0, "zone": 1, "terminal": 2}
    edges.sort(key=lambda e: (order[e["level"]], e["pts"], str(e["demand"])))
    blocking.sort(key=lambda x: (x["code"], str(x.get("ref", "")), str(x.get("xy"))))
    notices.sort(key=lambda x: (x["code"], str(x.get("ref", "")), str(x.get("xy"))))
    return {"edges": edges, "connected": connected, "blocking": blocking, "notices": notices, "root": root}


def _split_tees(G, tol):
    """The bundle's own tee rule (medgas_architect.generate.router._split_tees), imported when the bundle is on the
    path so there is one copy; the same code otherwise (tests of pure geometry)."""
    try:
        from medgas_architect.generate.router import _split_tees as bundle_split
    except Exception:                                           # pragma: no cover - the bundle is always present in use
        raise RuntimeError("the engine bundle must be importable (its tee rule is used)")
    bundle_split(G, tol)
