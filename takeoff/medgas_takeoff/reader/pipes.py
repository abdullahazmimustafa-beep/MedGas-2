"""Pipe network of every gas, read from the drawing: the joined graph, riser links, source, size labels, units.

For one gas the reader's per-sheet pipe graphs are joined into one graph (rules of the reference reader, unchanged):
  * the pipes entering and leaving a valve box are joined through the box; pipe ends at a line-valve symbol likewise;
  * sheets are joined at their risers. A riser is a small circle on the gas layer, or the open end of the sheet's
    main. Two sheets of consecutive floors are linked at the pair of marks that line up best across the sheets;
  * a gas with no readable riser between two sheets rises where the other gases do (marked estimated);
  * the source is the pipe end nearest a plant symbol on the lowest sheet that has one.
From the source every node is reached by its shortest pipe path (the tree the calculation works on).

Size labels (new in this bundle; the reference reader sized the index path only): a leader label "GAS nn mm" sizes
the pipe of that gas its tip touches. A "pipe" here is a chain of drawn segments between junctions, ends and
symbols. When the tip is as near to a second chain as to the first (within LABEL_TIE_M) the label is AMBIGUOUS: it
is used for neither, and both chains say so. Nothing here chooses a formula, a limit or a length allowance.
"""
import heapq
import math
import re
from collections import defaultdict

from .. import config as C
from . import geom, gread

RX_SIZE = re.compile(C.SIZE_LABEL_PATTERN, re.I)


def nid(node):
    """Public id of a graph node (sheet, index)."""
    return "%d:%d" % node


def _labels(mleaders):
    """Diameter labels written on leaders: [(tip point, {engine gas: mm}, handle)]."""
    out = []
    for m in mleaders:
        found = RX_SIZE.findall(gread.plain((m.get("s") or "").replace("\\P", " ")))
        if found and m.get("lines") and m["lines"][0]:
            sizes = {}
            for g, v in found:
                sizes.setdefault(C.SIZE_LABEL_GAS.get(g.upper(), g.upper()), int(v))
            out.append((tuple(m["lines"][0][0][:2]), sizes, m.get("h")))
    return out


def _dijkstra(adj, start, allowed=None):
    """Shortest pipe paths from ``start``. Ties are settled by the node order (sheet, index): deterministic."""
    dist, parent, crossed, pq = {start: 0.0}, {}, {start: 0}, [(0.0, start)]
    while pq:
        d, u = heapq.heappop(pq)
        if d > dist.get(u, 1e18):
            continue
        for v in sorted(adj[u]):
            w, floors, kind = adj[u][v]
            if allowed is not None and v[0] != allowed:
                continue
            nd = d + w
            if nd < dist.get(v, 1e18):
                dist[v], parent[v], crossed[v] = nd, u, crossed[u] + floors
                heapq.heappush(pq, (nd, v))
    return dist, parent, crossed


def _build(model, layer, gas, review):
    """One gas: the joined graph, the riser links between floors, and the source."""
    s = model["scale"]
    sheets = {sh["id"]: sh for sh in model["sheets"]}
    level = {sid: (sh["floors"][0] if sh.get("floors") else None) for sid, sh in sheets.items()}
    per_sheet = {sid: v for (sid, lg), v in sorted(model["_graphs"].items()) if lg == layer}
    adj = defaultdict(dict)                         # (sheet, node) -> {(sheet, node): (metres, floors, kind)}
    why = {}                                        # (a, b) -> why this link or length is assumed

    def link(a, b, metres, floors=0, kind="pipe", note=""):
        if b not in adj[a] or metres < adj[a][b][0]:
            adj[a][b] = adj[b][a] = (metres, floors, kind)
            if note:
                why[(a, b)] = why[(b, a)] = note

    risers, mains = {}, {}
    for sid, (g, port_of, circles) in per_sheet.items():
        for a in g.adj:
            for b, w in g.adj[a].items():
                if a < b:
                    link((sid, a), (sid, b), w * s)
        pool = [r for r in model["symbols"] if r["sheet"] == sid and r["kind"] != "bed"]
        leaves = [n for n in g.adj if len(g.adj[n]) == 1 and n not in port_of]
        for r in pool:                                # through a line valve drawn as a symbol between two pipe ends
            if r["kind"] != "lva":
                continue
            at = [n for n in leaves if gread.bdist(g.nodes[n], r["bb"]) * s <= C.TOUCH_M]
            for i in range(len(at)):
                for j in range(i + 1, len(at)):
                    link((sid, at[i]), (sid, at[j]), 0.0, kind="valve")
        # the main of this sheet: the piece on the supply side of the valve boxes that reaches the most of them
        seen, pieces = set(), []
        for n in g.adj:
            if n in seen:
                continue
            piece, stack = [], [n]
            seen.add(n)
            while stack:
                u = stack.pop()
                piece.append(u)
                for v in adj[(sid, u)]:
                    if v[0] == sid and v[1] not in seen:
                        seen.add(v[1])
                        stack.append(v[1])
            pieces.append(piece)
        ends_here = [r for r in pool if r["kind"] in ("term", "gasish", "plant")]
        units_on = lambda c: sum(1 for n in c if len(g.adj[n]) == 1 and any(gread.bdist(g.nodes[n], r["bb"]) * s <= C.TOUCH_M for r in ends_here if r["kind"] != "plant"))
        # the supply side of the boxes carries no terminal units of its own
        main = max(pieces, key=lambda c: (len({port_of[n] for n in c if n in port_of}), -units_on(c), len(c))) if pieces else []
        mains[sid] = set(main)
        found = []
        for c in circles:                             # a riser drawn as a small circle on the gas layer
            best = min(g.adj, key=lambda n: math.hypot(g.nodes[n][0] - c["p"][0], g.nodes[n][1] - c["p"][1]), default=None)
            if best is not None and math.hypot(g.nodes[best][0] - c["p"][0], g.nodes[best][1] - c["p"][1]) * s <= c["r"] * s + C.RISER_REACH_M:
                found.append((best, tuple(c["p"][:2]), "circle"))
        for n in main:                                # a riser drawn as the open end of the main: the commonest way
            if len(g.adj[n]) == 1 and n not in port_of and not any(gread.bdist(g.nodes[n], r["bb"]) * s <= C.TOUCH_M for r in ends_here):
                found.append((n, tuple(g.nodes[n]), "open"))
        risers[sid] = found
        by_box = defaultdict(list)
        for n, h in port_of.items():
            if n in g.adj:
                by_box[h].append(n)
        for h, ports in by_box.items():               # through the valve box
            for i in range(len(ports)):
                for j in range(i + 1, len(ports)):
                    link((sid, ports[i]), (sid, ports[j]), 0.0, kind="box")

    def source_on(sid):
        g = per_sheet[sid][0]
        plants = [r for r in model["symbols"] if r["sheet"] == sid and r["kind"] == "plant" and r["strong"]]
        ends = sorted((min(gread.bdist(g.nodes[n], r["bb"]) for r in plants) * s, n) for n in g.adj if len(g.adj[n]) == 1) if plants else []
        if ends and ends[0][0] <= C.SOURCE_REACH_M:
            d, n = ends[0]
            return d, n, min(plants, key=lambda r: gread.bdist(g.nodes[n], r["bb"]))
        return None

    name = lambda sid: sheets[sid]["name"]
    named = [level[x] for x in per_sheet if level[x] is not None]
    if named and not any(source_on(x) for x in per_sheet if level[x] is not None):
        for sid in per_sheet:                        # the plant room drawn on a sheet of its own, without a floor title
            if level[sid] is None and source_on(sid):
                level[sid] = min(named) - 1
                review.append("%s: sheet %r has no floor title and holds the source of this gas; taken as the plant room below the lowest floor." % (gas, name(sid)))
                break
    ordered = sorted((sid for sid in per_sheet if level[sid] is not None), key=lambda sid: (level[sid], sid))
    for sid in per_sheet:
        if level[sid] is None and per_sheet[sid][0].length(list(per_sheet[sid][0].adj)) * s > C.UNTITLED_SHEET_MIN_PIPE_M:
            review.append("%s: sheet %r has no floor title, so it was not linked to the rest of the building." % (gas, name(sid)))
    anchors = defaultdict(dict)                     # sheet -> {'down': node, 'up': node}
    links = {}                                      # (lower sheet, upper sheet) -> (point below, point above, floors)
    riser_links = []
    for lo, hi in zip(ordered, ordered[1:]):
        if not risers[lo] or not risers[hi]:
            review.append("%s: no riser read between %r and %r (no circle and no open end on the main); what lies above is not connected to the source." % (gas, name(lo), name(hi)))
            continue
        cx = [(sheets[x]["bbox"][0] + sheets[x]["bbox"][2]) / 2 for x in (lo, hi)]
        cy = [(sheets[x]["bbox"][1] + sheets[x]["bbox"][3]) / 2 for x in (lo, hi)]
        axis = 1 if abs(cx[1] - cx[0]) >= abs(cy[1] - cy[0]) else 0          # sheets side by side: compare y; stacked: compare x
        pairs = [(abs(p[axis] - q[axis]) * s, na, nb, ka, kb) for na, p, ka in risers[lo] for nb, q, kb in risers[hi]]
        both = [x for x in pairs if x[3] == x[4] == "circle"]
        miss, a, b, ka, kb = min(both) if both and min(both)[0] <= C.RISER_MATCH_M else min(pairs)
        floors = max(1, level[hi] - level[lo]) if level[hi] < C.FLOOR_ROOF_LEVEL else 1
        weak = ""
        if "open" in (ka, kb) and miss > C.RISER_MATCH_M:   # a line that merely stops is not proof of a riser: the two floors must agree
            weak = ("estimated riser link between %r and %r: an open line end without a circle, standing %.1f m apart on the two sheets. "
                    "The line may be incomplete in the drawing. The engineer confirms it" % (name(lo), name(hi), miss))
        link((lo, a), (hi, b), 0.0, floors=floors, kind="riser", note=weak)
        anchors[lo]["up"], anchors[hi]["down"] = (lo, a), (hi, b)
        links[(lo, hi)] = (per_sheet[lo][0].nodes[a], per_sheet[hi][0].nodes[b], floors)
        riser_links.append({"lower_sheet": lo, "upper_sheet": hi, "a": (lo, a), "b": (hi, b), "floors": floors,
                            "marks": [ka, kb], "miss_m": round(miss, 2), "estimated": bool(weak), "borrowed": False})
        if "open" in (ka, kb) and miss <= C.RISER_MATCH_M:
            review.append("%s: the riser between %r and %r was taken from an open end on the main; the two ends agree on the two sheets (%.1f m apart)." % (gas, name(lo), name(hi), miss))
        elif "open" in (ka, kb):
            review.append("%s: the riser between %r and %r is an open end with no matching position on the other sheet; the link is estimated." % (gas, name(lo), name(hi)))
        if miss > C.RISER_MATCH_M:
            review.append("%s: the riser between %r and %r was linked at two points that do not line up (%.1f m apart); review." % (gas, name(lo), name(hi), miss))

    # ---- a riser drawn as a short stub beside the main: join it to the main of its sheet
    for sid, a in sorted(anchors.items()):
        g, port_of, _ = per_sheet[sid]
        main, inside = sorted(mains.get(sid, ())), mains.get(sid, set())
        if not main:
            continue
        for node in sorted({a.get("down"), a.get("up")} - {None}):
            if node[1] in inside:
                continue
            p = g.nodes[node[1]]
            gap, near = min((math.hypot(g.nodes[x][0] - p[0], g.nodes[x][1] - p[1]) * s, x) for x in main)
            if gap <= C.STUB_REACH_M:
                link(node, (sid, near), gap, kind="assumed",
                     note="the riser on %r is drawn apart from the main; joined across a gap of %.1f m" % (name(sid), gap))
                review.append("%s: the riser on %r is drawn apart from the main by %.1f m; joined across it, review." % (gas, name(sid), gap))

    source = source_name = None
    for sid in ordered:                              # the lowest sheet where a pipe ends at a plant symbol
        hit = source_on(sid)
        if hit:
            d, n, plant = hit
            source, source_name = (sid, n), "%s / %s" % (plant["n"], name(sid))
            anchors[sid]["down"] = source
            if d > C.TOUCH_M:
                review.append("%s: the pipe end nearest the plant symbol %r is %.1f m from it; taken as the source, review." % (gas, plant["n"], d))
            break
    return {"adj": adj, "per_sheet": per_sheet, "ordered": ordered, "anchors": anchors, "source": source, "source_name": source_name, "link": link, "why": why,
            "links": links, "level": level, "riser_links": riser_links}


def _chains(adj):
    """Maximal chains of drawn pipe edges between junctions, ends and non-pipe links: [[(a, b), ...]] with a < b."""
    pipe_nb = {u: sorted(v for v, (w, f, k) in nb.items() if k == "pipe") for u, nb in adj.items()}
    passes = lambda u: len(pipe_nb[u]) == 2 and len(adj[u]) == 2        # a plain point along a pipe
    seen, chains = set(), []
    for u in sorted(adj):
        if passes(u):
            continue
        for v in pipe_nb[u]:
            if (min(u, v), max(u, v)) in seen:
                continue
            chain, a, b = [], u, v
            while True:
                chain.append((min(a, b), max(a, b)))
                seen.add(chain[-1])
                if not passes(b):
                    break
                a, b = b, next(x for x in pipe_nb[b] if x != a)
            chains.append(chain)
    for u in sorted(adj):                           # closed rings of plain points only
        for v in pipe_nb[u]:
            if (min(u, v), max(u, v)) in seen:
                continue
            chain, a, b = [], u, v
            while (min(a, b), max(a, b)) not in seen:
                chain.append((min(a, b), max(a, b)))
                seen.add(chain[-1])
                a, b = b, next((x for x in pipe_nb[b] if x != a), a)
            chains.append(chain)
    return chains


def _assign_labels(model, B, gas, labels, parent, review):
    """Which pipe every size label of this gas sizes. Returns ({edge: (mm, state)}, label records)."""
    s = model["scale"]
    sheets = {sh["id"]: sh for sh in model["sheets"]}
    adj, per_sheet = B["adj"], B["per_sheet"]
    xy = lambda node: per_sheet[node[0]][0].nodes[node[1]]
    chains = _chains(adj)
    by_sheet = defaultdict(list)
    for ci, chain in enumerate(chains):
        by_sheet[chain[0][0][0]].append(ci)
    reads, doubtful = defaultdict(set), set()        # chain -> written sizes read clearly; chains a doubtful label touches
    records = []
    reach = C.LABEL_REACH_M / s
    for tip, sizes, handle in labels:
        if gas not in sizes:
            continue
        rec = {"handle": handle, "tip": [tip[0], tip[1]], "mm": sizes[gas], "state": "unassigned", "edges": []}
        records.append(rec)
        near = []
        for sid in sorted(by_sheet):
            bb = sheets[sid]["bbox"]
            if not (bb[0] - reach <= tip[0] <= bb[2] + reach and bb[1] - reach <= tip[1] <= bb[3] + reach):
                continue
            for ci in by_sheet[sid]:
                d = min(geom.point_seg_dist(tip, xy(a), xy(b))[0] for a, b in chains[ci]) * s
                if d <= C.LABEL_REACH_M:
                    near.append((d, ci))
        if not near:
            continue
        near.sort()
        tied = [ci for d, ci in near if d <= near[0][0] + C.LABEL_TIE_M]
        if len(tied) > 1:
            rec["state"] = "ambiguous"
            rec["edges"] = [e for ci in tied for e in chains[ci]]
            doubtful.update(tied)
            review.append("%s: size label %d mm at (%.0f, %.0f) on %r is ambiguous: its tip is as near to %d pipes; not used for any of them, the engineer says which."
                          % (gas, sizes[gas], tip[0], tip[1], sheets[chains[tied[0]][0][0][0]]["name"], len(tied)))
        else:
            rec["state"] = "read"
            rec["edges"] = list(chains[tied[0]])
            reads[tied[0]].add(sizes[gas])
    state = {}
    for ci, chain in enumerate(chains):
        if len(reads[ci]) == 1:
            st = (next(iter(reads[ci])), "read")
        elif len(reads[ci]) > 1:
            st = (None, "ambiguous")
            review.append("%s: one pipe on %r carries different size labels (%s mm); none is used, the engineer says which."
                          % (gas, sheets[chain[0][0][0]]["name"], ", ".join(str(v) for v in sorted(reads[ci]))))
            for rec in records:
                if rec["state"] == "read" and rec["edges"] and rec["edges"][0] in chain:
                    rec["state"] = "ambiguous"
        elif ci in doubtful:
            st = (None, "ambiguous")
        else:
            st = (None, "none")
        for e in chain:
            state[e] = st
    # a riser: a label that sizes no drawn pipe, beside the riser's end on the floor farther from the source
    for (a, b), (w, floors, kind) in sorted((k, v) for u, nb in adj.items() for k, v in ((tuple(sorted((u, x))), y) for x, y in nb.items())):
        if kind != "riser" or (a, b) in state:
            continue
        far = b if parent.get(b) == a else a if parent.get(a) == b else None
        st = (None, "none")
        if far is not None:
            bb, p = sheets[far[0]]["bbox"], xy(far)
            near = sorted((math.hypot(rec["tip"][0] - p[0], rec["tip"][1] - p[1]) * s, rec["mm"], i) for i, rec in enumerate(records)
                          if rec["state"] == "unassigned" and bb[0] <= rec["tip"][0] <= bb[2] and bb[1] <= rec["tip"][1] <= bb[3])
            near = [x for x in near if x[0] <= C.RISER_LABEL_REACH_M]
            if near:
                st = (near[0][1], "read")
                records[near[0][2]]["state"] = "read"
                records[near[0][2]]["edges"] = [(a, b)]
        state[(a, b)] = st
    return state, records


def networks(model):
    """model: reader.read() result (with its in-memory graphs and groups).
    Returns {engine gas: network}; every network is plain data (JSON-serialisable)."""
    s = model["scale"]
    sheets = {sh["id"]: sh for sh in model["sheets"]}
    symbols = {r["h"]: r for r in model["symbols"]}
    groups = model["groups"]
    labels = _labels(model.get("_mleaders", []))
    layers = {lg for (_, lg) in model["_graphs"]}
    layer_of = {C.ENGINE_GAS.get(lg, lg): lg for lg in sorted(layers)}
    gas_list = [g for g in C.GAS_ORDER if g in layer_of]
    built, reviews = {}, {g: [] for g in gas_list}
    for gas in gas_list:
        built[gas] = _build(model, layer_of[gas], gas, reviews[gas])
    name = lambda sid: sheets[sid]["name"]

    # ---- a gas with no readable riser between two sheets rises where the other gases of the bundle do
    for gas in gas_list:
        B = built[gas]
        ordered = B["ordered"]
        for lo, hi in zip(ordered, ordered[1:]):
            if (lo, hi) in B["links"]:
                continue
            ref = next((built[o]["links"][(lo, hi)] for o in C.RISER_REFERENCE_ORDER if o in built and o != gas and (lo, hi) in built[o]["links"]), None)
            if ref is None or lo not in B["per_sheet"] or hi not in B["per_sheet"]:
                continue
            picks = []
            for sid, pos in ((lo, ref[0]), (hi, ref[1])):
                g = B["per_sheet"][sid][0]
                d, n = min(((math.hypot(g.nodes[n][0] - pos[0], g.nodes[n][1] - pos[1]) * s, n) for n in g.adj), default=(1e9, None))
                picks.append((d, n))
            if max(d for d, _ in picks) <= C.STUB_REACH_M:
                a, b = (lo, picks[0][1]), (hi, picks[1][1])
                B["link"](a, b, 0.0, floors=ref[2], kind="riser",
                          note="estimated riser link between %r and %r: no riser drawn for this gas; linked where the other gases rise. The engineer confirms it" % (name(lo), name(hi)))
                B["anchors"][lo].setdefault("up", a)
                B["anchors"][hi].setdefault("down", b)
                B["links"][(lo, hi)] = (ref[0], ref[1], ref[2])
                B["riser_links"].append({"lower_sheet": lo, "upper_sheet": hi, "a": a, "b": b, "floors": ref[2], "marks": ["borrowed", "borrowed"],
                                         "miss_m": None, "estimated": True, "borrowed": True})
                reviews[gas].append("%s: no riser read between %r and %r on this gas layer; linked where the other gases rise, review." % (gas, name(lo), name(hi)))

    # ---- a floor crossed without a drawn connection borrows the length of the gases that have one
    through = defaultdict(dict)
    for gas in gas_list:
        B = built[gas]
        for sid, a in sorted(B["anchors"].items()):
            if "down" in a and "up" in a:
                d = _dijkstra(B["adj"], a["down"], allowed=sid)[0].get(a["up"])
                if d is not None:
                    through[sid][gas] = d
    for gas in gas_list:
        B = built[gas]
        for sid, a in sorted(B["anchors"].items()):
            if "down" in a and "up" in a and gas not in through[sid] and through[sid]:
                vals = sorted(through[sid].values())
                borrowed = (vals[(len(vals) - 1) // 2] + vals[len(vals) // 2]) / 2      # median
                B["link"](a["down"], a["up"], borrowed, kind="assumed",
                          note="estimated length: the %s line on %r is not drawn connected between its two link points; the median length of the gases "
                               "connected in the drawing (%s) was taken. Review when the full %s route is available" % (gas, name(sid), ", ".join(sorted(through[sid])), gas))
                reviews[gas].append("%s: the line on %r between its two link points is not connected on this gas layer; its length was assumed %.1f m from the other gases (%s)."
                                    % (gas, name(sid), borrowed, ", ".join(sorted(through[sid]))))

    out = {}
    for gas in gas_list:
        B, review = built[gas], reviews[gas]
        adj, per_sheet, source = B["adj"], B["per_sheet"], B["source"]
        users = [g for g in groups if g["units"].get(gas)]
        if source is None:
            review.append("%s: no pipe end found at a plant or manifold symbol; the source is not read, nothing of this gas is calculated until it is set." % gas)
            dist, parent, crossed = {}, {}, {}
        else:
            dist, parent, crossed = _dijkstra(adj, source)

        # ---- every unit of every group: its pipe end, and what counts as one for the formula
        terminals, stranded, virtual, unconnected = [], [], [], []
        for grp in users:
            theatre = grp["department"] == "theatre"
            for h in grp["unit_handles"].get(gas, []):
                sid = grp["unit_sheet"][h]
                item = grp["unit_box"][gas].get(h, h) if theatre else h
                if sid not in per_sheet or grp.get("repeat_of"):          # a repeated typical floor has no pipes of its own
                    stranded.append((sid, grp["id"], item, h))
                    continue
                g = per_sheet[sid][0]
                bb = symbols[h]["bb"] if h in symbols else None
                c = grp["unit_at"][h]
                near = [n for n in g.adj if (sid, n) in dist and
                        (gread.bdist(g.nodes[n], bb) * s <= C.TOUCH_M if bb else math.hypot(g.nodes[n][0] - c[0], g.nodes[n][1] - c[1]) * s <= C.UNIT_REACH_M)]
                if not near:
                    stranded.append((sid, grp["id"], item, h))
                    continue
                n = max(near, key=lambda n: (dist[(sid, n)], -n))
                terminals.append({"unit": h, "group": grp["id"], "item": item, "node": nid((sid, n)), "sheet": sid,
                                  "path_m": round(dist[(sid, n)], 3), "floors_crossed": crossed[(sid, n)]})
        # a unit whose pipe is not drawn through on this layer still loads the trunk: it enters at the riser of its floor
        joined, dropped = defaultdict(int), defaultdict(int)
        for sid, gid, item, h in stranded:
            anchor = B["anchors"].get(sid, {}).get("down")
            if anchor in dist and terminals:
                virtual.append({"unit": h, "group": gid, "item": item, "node": nid(anchor), "sheet": sid})
                joined[gid] += 1
            else:
                unconnected.append({"unit": h, "group": gid, "item": item, "sheet": sid})
                dropped[gid] += 1
        for gid, k in sorted(joined.items()):
            review.append("%s: %d unit(s) of group %s are not connected on this gas layer; their flow enters at the riser of their floor (ESTIMATED), and they start no pressure path." % (gas, k, gid))
        for gid, k in sorted(dropped.items()):
            review.append("%s: %d unit(s) of group %s are not connected to the source; their flow is in no pipe section." % (gas, k, gid))
        if not users:
            review.append("%s: pipes are drawn but no terminal unit was read on them." % gas)
        elif source is not None and not terminals:
            review.append("%s: no unit is connected to the source." % gas)

        label_state, label_records = _assign_labels(model, B, gas, labels, parent, review)

        # ---- plain data
        reached = set(dist)
        nodes, edges, isolated = {}, [], []
        for u in sorted(adj):
            if not adj[u]:
                continue
            p = per_sheet[u[0]][0].nodes[u[1]]
            nodes[nid(u)] = {"sheet": u[0], "xy": [p[0], p[1]]}
        for u in sorted(adj):
            for v in sorted(adj[u]):
                if not u < v:
                    continue
                w, floors, kind = adj[u][v]
                mm, st = label_state.get((u, v), (None, "none"))
                g = per_sheet[u[0]][0]
                handle = g.edge_handle.get((min(u[1], v[1]), max(u[1], v[1]))) if (kind == "pipe" and u[0] == v[0]) else None
                edges.append({"id": "%s-E%05d" % (gas, len(edges) + 1), "a": nid(u), "b": nid(v), "drawn_m": round(w, 4), "sheet": u[0] if u[0] == v[0] else v[0],
                              "kind": kind, "floors": floors, "assumed": kind == "assumed" or (kind == "riser" and bool(B["why"].get((u, v)))),
                              "note": B["why"].get((u, v), ""), "handle": handle, "reached": u in reached and v in reached,
                              "written_mm": mm, "label_state": st})
        edge_id = {(e["a"], e["b"]): e["id"] for e in edges}
        seen = set()
        for u in sorted(adj):                           # pieces of pipe the source does not reach
            if u in reached or u in seen or not adj[u]:
                continue
            comp, stack = [], [u]
            seen.add(u)
            while stack:
                x = stack.pop()
                comp.append(x)
                for y in adj[x]:
                    if y not in seen:
                        seen.add(y)
                        stack.append(y)
            length = sum(adj[x][y][0] for x in comp for y in adj[x]) / 2.0
            first = min(comp)
            isolated.append({"sheet": first[0], "length_m": round(length, 2), "nodes": len(comp), "at": nodes[nid(first)]["xy"]})
        if isolated and source is not None:
            review.append("%s: %d piece(s) of pipe, %.1f m in all, are not connected to the source (a visual crossing is not a connection); listed, not calculated."
                          % (gas, len(isolated), sum(i["length_m"] for i in isolated)))
        out[gas] = {
            "layer_gas": layer_of[gas], "nodes": nodes, "edges": edges,
            "source": nid(source) if source is not None else None, "source_name": B["source_name"],
            "parent": {nid(k): nid(v) for k, v in sorted(parent.items())},
            "risers": [dict(r, a=nid(r["a"]), b=nid(r["b"])) for r in B["riser_links"]],
            "labels": [dict(r, edges=[edge_id[(nid(a), nid(b))] for a, b in r["edges"]]) for r in label_records],
            "terminals": terminals, "virtual": virtual, "unconnected": unconnected, "isolated": isolated,
            "sheet_levels": {str(sid): B["level"][sid] for sid in sorted(B["per_sheet"])},
            "review": review}
    return out
