"""Pipe network of every gas, read from the drawing: the joined graph, riser links, source, diameters, units.

For one gas the reader's per-sheet pipe graphs (lines of every confirmed layer of that gas, whatever its diameter)
are joined into one graph:
  * the pipes entering and leaving a valve box are joined through the box; pipe ends at a line-valve symbol likewise;
  * sheets of consecutive floors are joined at their risers: a small circle on the gas layer (read), or the open end
    of the sheet's main (inferred) when the two floors agree within RISER_MATCH_M. Nothing else is joined: no link
    borrowed from another gas, no assumed length, no stub bridged across metres (owner's decision 2026-12-09);
  * the SOURCE is proven only where a pipe end touches a plant symbol (TOUCH_M). Otherwise the gas has no source:
    the candidates (ends near a plant symbol; open ends of the trunk that feed nothing) are listed for the engineer,
    who answers ``answers["sources"][gas] = candidate id or node id``.
From the source every node is reached by its shortest pipe path (the tree the calculation works on). A unit the
tree does not reach is listed as not connected, with its reason; its flow is not moved anywhere else.

Diameters: the layer's diameter (confirmed in the layer table) first. Where the layer gives none, a size text beside
the pipe (leader tip, or the middle of a plain text). Where both exist and differ: a question, neither is used. A
text is AMBIGUOUS when a second pipe is nearly as close as the first, relative to the text's own distance
(LABEL_TIE_RATIO) or within drafting precision (LABEL_TIE_ABS_M). A text naming gas A whose point lies on a pipe of
gas B, with no pipe of A within reach, is a gas conflict: asked, and gas B is blocked until answered.
"""
import heapq
import math
import re
from collections import defaultdict

from .. import config as C
from . import geom, gread
from .registration import register

RX_SIZE = re.compile(C.SIZE_TEXT_PATTERN, re.I)
RX_DIA = re.compile(C.SIZE_TEXT_DIAMETER_ONLY, re.I)


def nid(node):
    """Public id of a graph node (sheet, index)."""
    return "%d:%d" % node


def _parse_sizes(text):
    """{engine gas or None: mm} of a size text; only tube diameters count. None = a size naming no gas."""
    t = gread.plain((text or "").replace("\\P", " "))
    sizes = {}
    for g, v in RX_SIZE.findall(t):
        if int(v) in C.TUBE_MM:
            key = C.SIZE_TEXT_GAS.get(g.upper(), g.upper()) if g else None
            sizes.setdefault(key, int(v))
    if not sizes:
        for v in RX_DIA.findall(t):
            if int(v) in C.TUBE_MM:
                sizes.setdefault(None, int(v))
    if None in sizes and len(sizes) > 1:
        sizes.pop(None)                       # a text naming gases: its bare numbers are not sizes of a pipe
    return sizes


def size_texts(mleaders, texts):
    """[{handle, point, sizes, kind}] of leader labels (point = arrow tip) and plain texts (point = middle)."""
    out = []
    for m in mleaders:
        sizes = _parse_sizes(m.get("s"))
        if sizes and m.get("lines") and m["lines"][0]:
            out.append({"handle": m.get("h"), "point": tuple(m["lines"][0][0][:2]), "sizes": sizes, "kind": "leader"})
    for e in texts:
        sizes = _parse_sizes(e.get("s"))
        if not sizes or not e.get("p"):
            continue
        p = _text_middle(e)
        out.append({"handle": e["h"], "point": p, "sizes": sizes, "kind": "text"})
    return sorted(out, key=lambda r: (str(r["handle"]), r["point"]))


def _text_middle(e):
    """Middle of a plain text, from its alignment (DXF halign 0 left, 1 centre, 2 right, 3 aligned, 4 middle, 5 fit;
    valign 0 baseline, 1 bottom, 2 middle, 3 top). MTEXT: its insertion point (attachment not modelled)."""
    if e["t"] == "MTEXT":
        return (e["p"][0], e["p"][1])
    h = e.get("ht") or 0.0
    w = C.TEXT_WIDTH_FACTOR * h * len(gread.plain(e["s"]))
    a = math.radians(e.get("rot") or 0.0)
    ux, uy, vx, vy = math.cos(a), math.sin(a), -math.sin(a), math.cos(a)
    ha, va = e.get("ha", 0) or 0, e.get("va", 0) or 0
    ins, ap = e["p"], e.get("ap") or e["p"]
    if ha in (3, 5):                                  # aligned / fit: between the two points
        return ((ins[0] + ap[0]) / 2 + 0.5 * h * vx, (ins[1] + ap[1]) / 2 + 0.5 * h * vy)
    if ha == 4:                                       # middle: the alignment point is the middle
        return (ap[0], ap[1])
    base = ins if (ha == 0 and va == 0) else ap
    along = {0: 0.5 * w, 1: 0.0, 2: -0.5 * w}.get(ha, 0.5 * w)
    up = {0: 0.5 * h, 1: 0.5 * h, 2: 0.0, 3: -0.5 * h}.get(va, 0.5 * h)
    return (base[0] + along * ux + up * vx, base[1] + along * uy + up * vy)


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


def _build(model, gas, review):
    """One gas: the joined graph, the riser links between floors, and the proven source (or the candidates)."""
    s = model["scale"]
    sheets = {sh["id"]: sh for sh in model["sheets"]}
    level = {sid: (sh["floors"][0] if sh.get("floors") else None) for sid, sh in sheets.items()}
    per_sheet = {sid: v for (sid, lg), v in sorted(model["_graphs"].items()) if lg == gas}
    adj = defaultdict(dict)                         # (sheet, node) -> {(sheet, node): (metres, floors, kind)}
    why = {}

    def link(a, b, metres, floors=0, kind="pipe", note=""):
        if b not in adj[a] or metres < adj[a][b][0]:
            adj[a][b] = adj[b][a] = (metres, floors, kind)
            if note:
                why[(a, b)] = why[(b, a)] = note

    risers, mains, trunk_ends = {}, {}, {}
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
        seen, pieces = set(), []
        for n in sorted(g.adj):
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
            pieces.append(sorted(piece))
        ends_here = [r for r in pool if r["kind"] in ("term", "gasish", "plant")]
        at_symbol = lambda n: any(gread.bdist(g.nodes[n], r["bb"]) * s <= C.TOUCH_M for r in ends_here)
        at_circle = lambda n: any(math.hypot(g.nodes[n][0] - c["p"][0], g.nodes[n][1] - c["p"][1]) * s <= c["r"] * s + C.RISER_REACH_M for c in circles)
        units_on = lambda c: sum(1 for n in c if len(g.adj[n]) == 1 and any(gread.bdist(g.nodes[n], r["bb"]) * s <= C.TOUCH_M for r in ends_here if r["kind"] != "plant"))
        # the main of this sheet: the piece on the supply side of the valve boxes that reaches the most of them
        main = max(pieces, key=lambda c: (len({port_of[n] for n in c if n in port_of}), -units_on(c), len(c), [-x for x in c[:1]])) if pieces else []
        mains[sid] = set(main)
        found = []
        for c in circles:                             # a riser drawn as a small circle on the gas layer
            best = min(g.adj, key=lambda n: (math.hypot(g.nodes[n][0] - c["p"][0], g.nodes[n][1] - c["p"][1]), n), default=None)
            if best is not None and math.hypot(g.nodes[best][0] - c["p"][0], g.nodes[best][1] - c["p"][1]) * s <= c["r"] * s + C.RISER_REACH_M:
                found.append((best, tuple(c["p"][:2]), "circle", c["l"]))
        for n in sorted(main):                        # a riser drawn as the open end of the main
            if len(g.adj[n]) == 1 and n not in port_of and not at_symbol(n):
                found.append((n, tuple(g.nodes[n]), "open", None))
        risers[sid] = found
        # trunk ends that feed nothing: open ends of pieces that reach a valve box or a riser mark
        trunk_ends[sid] = sorted(n for c in pieces if any(x in port_of or at_circle(x) for x in c)
                                 for n in c if len(g.adj[n]) == 1 and n not in port_of and not at_symbol(n) and not at_circle(n))
        by_box = defaultdict(list)
        for n, h in sorted(port_of.items()):
            if n in g.adj:
                by_box[h].append(n)
        for h, ports in sorted(by_box.items()):        # through the valve box
            for i in range(len(ports)):
                for j in range(i + 1, len(ports)):
                    link((sid, ports[i]), (sid, ports[j]), 0.0, kind="box")

    plant_of = {}

    def plant_ends(sid):
        g = per_sheet[sid][0]
        # a plant that names gases is a source only of those gases (a vacuum pump never feeds oxygen)
        plants = [r for r in model["symbols"] if r["sheet"] == sid and r["kind"] == "plant" and r["strong"] and (not r.get("gases") or gas in r["gases"])]
        if not plants:
            return []
        out = []
        for n in g.adj:
            if len(g.adj[n]) != 1:
                continue
            r = min(plants, key=lambda r: (gread.bdist(g.nodes[n], r["bb"]), r["h"]))
            out.append((gread.bdist(g.nodes[n], r["bb"]) * s, n, r["n"]))
            plant_of[(sid, n)] = r
        return sorted(out)

    name = lambda sid: sheets[sid]["name"]
    proven = lambda sid: [x for x in plant_ends(sid) if x[0] <= C.TOUCH_M]
    named = [level[x] for x in per_sheet if level[x] is not None]
    if named and not any(proven(x) for x in per_sheet if level[x] is not None):
        for sid in per_sheet:                        # the plant room drawn on a sheet of its own, without a floor title
            if level[sid] is None and proven(sid):
                level[sid] = min(named) - 1
                review.append("%s: sheet %r has no floor title and holds the source of this gas; taken as the plant room below the lowest floor (inferred)." % (gas, name(sid)))
                break
    ordered = sorted((sid for sid in per_sheet if level[sid] is not None), key=lambda sid: (level[sid], sid))
    for sid in per_sheet:
        if level[sid] is None and per_sheet[sid][0].length(list(per_sheet[sid][0].adj)) * s > C.UNTITLED_SHEET_MIN_PIPE_M:
            review.append("%s: sheet %r has no floor title, so it was not linked to the rest of the building." % (gas, name(sid)))
    riser_links, riser_layer, unresolved = [], {}, []
    for lo, hi in zip(ordered, ordered[1:]):
        reg = register(model, lo, hi)
        def unresolved_link(reason):
            text = "%s: no riser link between %r and %r: %s" % (gas, name(lo), name(hi), reason)
            review.append(text)
            unresolved.append({"lower_sheet": lo, "upper_sheet": hi, "reason": text, "registration": reg})
        if level[lo] == level[hi]:
            unresolved_link("two sheets at the same level cannot establish a vertical riser")
            continue
        if not risers[lo] or not risers[hi]:
            unresolved_link("no riser mark or open main end")
            continue
        if reg["offset"] is None:
            unresolved_link(reg["basis"])
            continue
        dx, dy = reg["offset"]
        # A drawn circle takes precedence. An unrelated open end may never rescue
        # misaligned circles. Reject multiple candidate pairings instead of choosing one.
        def candidates_on(sid):
            marks = [r for r in risers[sid] if r[2] == "circle"]
            return sorted(set(marks or risers[sid]))
        pairs = sorted((math.hypot(p[0] + dx - q[0], p[1] + dy - q[1]) * s, na, nb, ka, kb, la or "", lb or "")
                       for na, p, ka, la in candidates_on(lo) for nb, q, kb, lb in candidates_on(hi))
        eligible = [pair for pair in pairs if pair[0] <= C.RISER_MATCH_M]
        if not eligible:
            unresolved_link("best XY residual %.3f m exceeds %g m (%s)" % (pairs[0][0], C.RISER_MATCH_M, reg["basis"]))
            continue
        if len(eligible) != 1:
            unresolved_link("%d possible pairs after registration; engineer pairing required" % len(eligible))
            continue
        miss, a, b, ka, kb, la, lb = eligible[0]
        floors = max(1, level[hi] - level[lo]) if level[hi] < C.FLOOR_ROOF_LEVEL else 1
        reasons = []
        if "open" in (ka, kb):
            reasons.append("open end of the main")
        if reg["inferred"]:
            reasons.append(reg["basis"])
        if not sheets[lo].get("floors") or not sheets[hi].get("floors") or level[hi] >= C.FLOOR_ROOF_LEVEL:
            reasons.append("unverified floor count")
        reason = "riser inferred from " + ", ".join(reasons) if reasons else ""
        link((lo, a), (hi, b), 0.0, floors=floors, kind="riser", note=reason)
        riser_layer[((lo, a), (hi, b))] = riser_layer[((hi, b), (lo, a))] = (la if la == lb else None) or None
        riser_links.append({"lower_sheet": lo, "upper_sheet": hi, "a": (lo, a), "b": (hi, b), "floors": floors,
                            "layer": riser_layer[((lo, a), (hi, b))], "marks": [ka, kb], "registration": reg,
                            "miss_m": round(miss, 4), "provenance": "inferred" if reasons else "read"})
        if reasons:
            review.append("%s: %s between %r and %r; paths through it are not judged." % (gas, reason, name(lo), name(hi)))

    source, source_name, candidates, choice = None, None, [], []
    for sid in ordered:                              # the lowest sheet where a pipe end touches a plant symbol
        hit = proven(sid)
        if hit:
            d, n, plant = hit[0]
            source, source_name = (sid, n), "%s / %s" % (plant, name(sid))
            break
    every = [(sid, d, n, plant) for sid in ordered + sorted(x for x in per_sheet if level[x] is None) for d, n, plant in proven(sid)]
    if len(every) > 1:                               # more than one pipe end touches a plant symbol: the engineer chooses
        choice = []
        for sid, d, n, plant in every:
            r = plant_of[(sid, n)]
            choice.append({"id": "cand:%s" % nid((sid, n)), "node": nid((sid, n)), "sheet": sid, "plant": plant, "gap_m": round(d, 3),
                           "plant_handle": r["h"], "plant_gases": r.get("gases", []),
                           "plant_area_m2": round((r["bb"][2] - r["bb"][0]) * (r["bb"][3] - r["bb"][1]) * s * s, 3),
                           "why": "pipe end %.2f m from plant symbol %r on %r" % (d, plant, name(sid))})
        review.append("%s: %d pipe ends touch plant symbols (%s); the source is a question, paths are not judged until it is answered."
                      % (gas, len(every), "; ".join(c["why"] for c in choice)))
    if source is None:
        for sid in ordered + sorted(x for x in per_sheet if level[x] is None):
            for d, n, plant in plant_ends(sid):
                if d <= C.SOURCE_REACH_M:
                    candidates.append({"id": "cand:%s" % nid((sid, n)), "node": nid((sid, n)), "sheet": sid, "why": "pipe end %.2f m from plant symbol %r" % (d, plant), "rank": (0, d)})
        seen = {c["node"] for c in candidates}
        for sid in ordered + sorted(x for x in per_sheet if level[x] is None):
            for n in trunk_ends[sid]:
                if nid((sid, n)) not in seen:
                    candidates.append({"id": "cand:%s" % nid((sid, n)), "node": nid((sid, n)), "sheet": sid,
                                       "why": "open end of the trunk that feeds nothing", "rank": (1, level[sid] if level[sid] is not None else 999)})
        candidates.sort(key=lambda c: (c["rank"], _key(c["node"])))
        for c in candidates:
            c.pop("rank")
    return {"adj": adj, "per_sheet": per_sheet, "ordered": ordered, "source": source, "source_name": source_name, "why": why,
            "level": level, "unresolved_risers": unresolved, "riser_links": riser_links, "candidates": candidates, "riser_layer": riser_layer, "choice": choice}


def _key(node_id):
    a, b = node_id.split(":")
    return (int(a), int(b))


def _edge_layer(model, B, u, v):
    """Layer of a drawn edge; of a riser link, the layer of its two riser circles when they agree."""
    if B["adj"][u][v][2] == "riser":
        return B["riser_layer"].get((u, v))
    if u[0] != v[0] or B["adj"][u][v][2] != "pipe":
        return None
    g = B["per_sheet"][u[0]][0]
    h = g.edge_handle.get((min(u[1], v[1]), max(u[1], v[1])))
    return model["_handle_layer"].get(h)


def _chains(adj, layer_of, layer_mm):
    """Maximal chains of drawn pipe edges between junctions, ends, non-pipe links and changes of layer diameter."""
    pipe_nb = {u: sorted(v for v, (w, f, k) in nb.items() if k == "pipe") for u, nb in adj.items()}

    def passes(u):                                   # a plain point along one pipe of one layer
        if not (len(pipe_nb[u]) == 2 and len(adj[u]) == 2):
            return False
        la, lb = (layer_of(u, x) for x in pipe_nb[u])
        return la == lb or la is None or lb is None or layer_mm.get(la) == layer_mm.get(lb)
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


def _near_chains(point, chains_xy, sheets, s):
    """[(distance m, chain key)] of the chains within LABEL_REACH_M of the point, nearest first."""
    reach = C.LABEL_REACH_M / s
    out = []
    for key, (sid, segs) in chains_xy.items():
        bb = sheets[sid]["bbox"]
        if not (bb[0] - reach <= point[0] <= bb[2] + reach and bb[1] - reach <= point[1] <= bb[3] + reach):
            continue
        d = min(geom.point_seg_dist(point, a, b)[0] for a, b in segs) * s
        if d <= C.LABEL_REACH_M:
            out.append((d, key))
    return sorted(out)


def _ambiguous(near):
    if len(near) < 2:
        return False
    d1, d2 = near[0][0], near[1][0]
    return d2 <= max(d1 + C.LABEL_TIE_ABS_M, C.LABEL_TIE_RATIO * d1)


def networks(model, answers=None):
    """model: reader.read() result (with its in-memory graphs and groups). Returns {engine gas: network}; every
    network is plain data (JSON-serialisable)."""
    answers = answers or {}
    s = model["scale"]
    sheets = {sh["id"]: sh for sh in model["sheets"]}
    symbols = {r["h"]: r for r in model["symbols"]}
    groups = model["groups"]
    texts = size_texts(model.get("_mleaders", []), model.get("_texts", []))
    gas_list = [g for g in C.GAS_ORDER if any(lg == g for (_, lg) in model["_graphs"])]
    built, reviews = {}, {g: [] for g in gas_list}
    for gas in gas_list:
        built[gas] = _build(model, gas, reviews[gas])

    # ---- chains of every gas, for the size texts (one pass over all gases: a text naming no gas may belong to any)
    chains, chains_xy, layer_fn = {}, {}, {}
    for gas in gas_list:
        B = built[gas]
        xy = lambda node, B=B: B["per_sheet"][node[0]][0].nodes[node[1]]
        lf = (lambda u, v, B=B: _edge_layer(model, B, u, v))
        layer_fn[gas] = lf
        for ci, ch in enumerate(_chains(B["adj"], lf, model["_layer_mm"])):
            chains[(gas, ci)] = ch
            chains_xy[(gas, ci)] = (ch[0][0][0], [(xy(a), xy(b)) for a, b in ch])
    by_gas_chains = defaultdict(dict)
    for k, v in chains_xy.items():
        by_gas_chains[k[0]][k] = v
    reads, doubtful, records, label_conflicts = defaultdict(set), set(), [], []
    text_conflicts = []                              # sections carrying two different size texts (all gases)
    reads_h = defaultdict(list)                      # chain -> [(mm, text handle)] of the texts read on it
    given = answers.get("conflicts") or {}
    text_choice = {str(k): v for k, v in (answers.get("text_choice") or {}).items()}   # engineer: "text:<handle>" | "computed"
    label_use = {str(k): v for k, v in (answers.get("label_use") or {}).items()}   # engineer: "ignore" | "nearest" | "text"
    model["size_text_handles"] = sorted({str(t["handle"]) for t in texts})
    for t in texts:
        for g_word, mm in sorted(t["sizes"].items(), key=lambda kv: str(kv[0])):
            pool = by_gas_chains.get(g_word, {}) if g_word else chains_xy
            rec = {"handle": t["handle"], "kind": t["kind"], "point": list(t["point"]), "gas_word": g_word, "mm": mm, "state": "unassigned", "chains": [], "distance_m": None}
            records.append(rec)
            use = label_use.get(str(t["handle"]))
            if use == "ignore":
                rec["state"] = "ignored"                 # the engineer said this text sizes nothing
                continue
            near = _near_chains(t["point"], pool, sheets, s)
            if g_word and len(t["sizes"]) == 1:      # gas conflict: the text names one gas, its point lies on another gas's pipe
                anyg = _near_chains(t["point"], chains_xy, sheets, s)
                if anyg and anyg[0][1][0] != g_word and anyg[0][0] <= C.LABEL_TIE_ABS_M and not near:
                    cid = "label:%s" % t["handle"]
                    other = anyg[0][1]
                    rec.update(state="gas_conflict", chains=[other], distance_m=round(anyg[0][0], 3))
                    label_conflicts.append({"id": cid, "kind": "label", "text_gas": g_word, "pipe_gas": other[0], "mm": mm, "at": list(t["point"]),
                                            "handles": sorted({h for h in (_handle(model, built[other[0]], a, b) for a, b in chains[other]) if h}),
                                            "answer": given.get(cid)})
                    continue
            if not near:
                continue
            rec["distance_m"] = round(near[0][0], 3)
            if _ambiguous(near) and use != "nearest":
                tied = [k for d, k in near if d <= max(near[0][0] + C.LABEL_TIE_ABS_M, C.LABEL_TIE_RATIO * near[0][0])]
                rec.update(state="ambiguous", chains=tied)
                doubtful.update(tied)
                reviews[tied[0][0]].append(tied[0][0] + ": size text %d mm at (%.0f, %.0f) on %r is ambiguous: %d pipes lie within %.2f m of its point (nearest %.2f m); not used, the engineer says which."
                                           % (mm, t["point"][0], t["point"][1], sheets[chains[tied[0]][0][0][0]]["name"], len(tied),
                                              max(near[0][0] + C.LABEL_TIE_ABS_M, C.LABEL_TIE_RATIO * near[0][0]), near[0][0]))
            else:
                # an engineer's answer about this text is final: it stays assigned whatever else stands on that pipe
                rec.update(state="read", chains=[near[0][1]], answered=use, provenance="engineer" if use in ("nearest", "text") else "drawing")
                reads[near[0][1]].add(mm)
                reads_h[near[0][1]].append((mm, str(t["handle"]), use))

    out = {}
    for gas in gas_list:
        B, review = built[gas], reviews[gas]
        adj, per_sheet = B["adj"], B["per_sheet"]
        lf = layer_fn[gas]
        blocked = list(model.get("blocked_gases", {}).get(gas, []))
        mine = [c for c in label_conflicts if c["pipe_gas"] == gas]
        for c in mine:
            if c["answer"] is None:
                blocked.append(c["id"])
                review.append("%s: gas conflict %s: a size text says %s %d mm but its point lies on a %s pipe and no %s pipe is near; gas %s is BLOCKED until the engineer answers."
                              % (gas, c["id"], c["text_gas"], c["mm"], gas, c["text_gas"], gas))
        # ---- diameters per edge: layer first, text fallback, disagreement = conflict
        state, dia_conflicts = {}, []
        for key, ch in chains.items():
            if key[0] != gas:
                continue
            lay = sorted({model["_layer_mm"].get(lf(a, b)) for a, b in ch} - {None})
            text = sorted(reads[key])
            if len(lay) > 1:
                st = (None, "ambiguous", None)
            elif key in doubtful and lay and not text:
                # A nearby unassigned size text could contradict the layer. Keep the layer
                # evidence in the model and withhold the affected paths until resolved.
                st = (None, "ambiguous", None)
            elif lay and text and text != lay:
                over = sorted({mm for mm, h, u in reads_h[key] if u == "text"})
                xy0 = per_sheet[ch[0][0][0]][0].nodes[ch[0][0][1]]
                first = next((r for r in records if r["chains"] == [key] and r["state"] == "read"), None)
                rec_c = {"gas": gas, "layer_mm": lay[0], "text_mm": text[0] if len(text) == 1 else None, "texts": sorted({h for mm, h, u in reads_h[key]}),
                         "segments": [list(per_sheet[a[0]][0].nodes[a[1]]) + list(per_sheet[b[0]][0].nodes[b[1]]) for a, b in ch],
                         "sheet": ch[0][0][0], "at": first["point"] if first else [xy0[0], xy0[1]], "answer": "text" if len(over) == 1 else None}
                dia_conflicts.append(rec_c)
                if len(over) == 1:
                    st = (over[0], "read", "text")          # the engineer said the size text is right
                else:
                    st = (None, "conflict", None)
                    review.append("%s: layer diameter %d mm and size text %s mm disagree on one pipe of %r; neither is used, the engineer says which."
                                  % (gas, lay[0], "/".join(map(str, text)), sheets[ch[0][0][0]]["name"]))
            elif lay:
                st = (lay[0], "read", "layer")
            elif len(text) == 1:
                st = (text[0], "read", "text")
            elif len(text) > 1:
                # two texts on one section that differ: its own question (text A / text B / computed), asked once per
                # section; the texts stay assigned (an engineer's answer about a text is never asked again)
                mm_of = {h: mm for mm, h, u in reads_h[key]}
                hs = sorted(mm_of)
                cid = "%s|%s" % (gas, "+".join(hs))
                pts = {str(r["handle"]): r for r in records if r["state"] == "read" and r["chains"] == [key]}
                xy0 = per_sheet[ch[0][0][0]][0].nodes[ch[0][0][1]]
                choice = text_choice.get(cid)
                text_conflicts.append({"id": cid, "gas": gas, "sheet": ch[0][0][0], "answer": choice,
                                       "texts": [{"handle": h, "mm": mm_of[h], "point": pts[h]["point"] if h in pts else [xy0[0], xy0[1]],
                                                  "provenance": pts[h].get("provenance", "drawing") if h in pts else "drawing"} for h in hs],
                                       "at": pts[hs[0]]["point"] if hs[0] in pts else [xy0[0], xy0[1]],
                                       "segments": [list(per_sheet[a[0]][0].nodes[a[1]]) + list(per_sheet[b[0]][0].nodes[b[1]]) for a, b in ch]})
                for rec in pts.values():
                    rec["text_conflict"] = cid
                if choice == "computed":
                    st = (None, "none", "engineer")
                elif isinstance(choice, str) and choice.startswith("text:") and choice[5:] in mm_of:
                    st = (mm_of[choice[5:]], "read", "engineer")
                else:
                    st = (None, "ambiguous", None)
                    review.append("%s: one pipe on %r carries different size texts (%s mm); none is used, the engineer says which."
                                  % (gas, sheets[ch[0][0][0]]["name"], ", ".join(map(str, text))))
            elif key in doubtful:
                st = (None, "ambiguous", None)
            else:
                st = (None, "none", None)
            for e in ch:
                state[e] = st

        unresolved_size = {edge for ck in doubtful if ck[0] == gas for edge in chains[ck]}
        source = B["source"]
        src_answer = (answers.get("sources") or {}).get(gas)
        source_choice = B["choice"]
        outside = src_answer == "not_in_drawing"       # the engineer: the source is not in this drawing (flows only)
        if outside:
            src_answer = None
            review.append("%s: the engineer said the source is not in this drawing: flows are given, nothing along the pipes is calculated." % gas)
        if (source is None or source_choice) and src_answer:
            node = src_answer[5:] if str(src_answer).startswith("cand:") else str(src_answer)
            if node in {nid(u) for u in adj}:
                source, B["source_name"] = _key(node), "set by the engineer at %s" % node
                source_choice = []
            else:
                review.append("%s: the answered source %r is not a node of this gas's network; ignored." % (gas, src_answer))
        if source is None:
            review.append("%s: no pipe end touches a plant symbol: the source is NOT proven; %d candidate(s) listed for the engineer. "
                          "Group and floor flows are still given; nothing along the pipes is calculated until the source is set." % (gas, len(B["candidates"])))
            dist, parent, crossed = {}, {}, {}
        else:
            dist, parent, crossed = _dijkstra(adj, source)

        # riser texts: a text that sized no drawn pipe, beside the riser end on the floor farther from the source
        for (a, b), (w, floors, kind) in sorted((tuple(sorted((u, x))), y) for u, nb in adj.items() for x, y in nb.items()):
            if kind != "riser" or (a, b) in state:
                continue
            far = b if parent.get(b) == a else a if parent.get(a) == b else None
            st = (None, "none", None)
            lmm = model["_layer_mm"].get(lf(a, b))
            if lmm:
                state[(a, b)] = (lmm, "read", "layer")
                continue
            if far is not None:
                bb, p = sheets[far[0]]["bbox"], per_sheet[far[0]][0].nodes[far[1]]
                near = sorted((math.hypot(r["point"][0] - p[0], r["point"][1] - p[1]) * s, r["mm"], i) for i, r in enumerate(records)
                              if r["state"] == "unassigned" and r["gas_word"] == gas and bb[0] <= r["point"][0] <= bb[2] and bb[1] <= r["point"][1] <= bb[3])
                near = [x for x in near if x[0] <= C.RISER_LABEL_REACH_M]
                if near:
                    st = (near[0][1], "read", "text")
                    records[near[0][2]]["state"] = "read_riser"
            state[(a, b)] = st

        # ---- every unit of every group: its pipe end, or listed as not connected with the reason
        terminals, unconnected = [], []
        users = [g for g in groups if g["units"].get(gas)]
        for grp in users:
            theatre = grp["department"] == "theatre"
            for h in grp["unit_handles"].get(gas, []):
                sid = grp["unit_sheet"][h]
                item = grp["unit_box"][gas].get(h, h) if theatre else h
                if grp.get("repeat_of"):
                    unconnected.append({"unit": h, "group": grp["id"], "item": item, "sheet": sid, "reason": "repeated typical floor: no pipes of its own"})
                    continue
                if sid not in per_sheet:
                    unconnected.append({"unit": h, "group": grp["id"], "item": item, "sheet": sid, "reason": "no %s pipe on its sheet" % gas})
                    continue
                g = per_sheet[sid][0]
                bb = symbols[h]["bb"] if h in symbols else None
                c = grp["unit_at"][h]
                reach = C.NEAR_UNIT_M if h in model.get("_attach", ()) else C.TOUCH_M
                touching = [n for n in g.adj if (gread.bdist(g.nodes[n], bb) * s <= reach if bb else math.hypot(g.nodes[n][0] - c[0], g.nodes[n][1] - c[1]) * s <= C.UNIT_REACH_M)]
                if h in model.get("declared_units", {}):
                    touching = [n for n in touching if tuple(g.nodes[n]) == tuple(c)]
                near = [n for n in touching if (sid, n) in dist]
                if not near:
                    unconnected.append({"unit": h, "group": grp["id"], "item": item, "sheet": sid,
                                        "reason": "no source proven" if source is None else
                                        "its pipe is not connected to the source" if touching else "no %s pipe reaches it" % gas})
                    continue
                n = max(near, key=lambda n: (dist[(sid, n)], -n))
                terminals.append({"unit": h, "group": grp["id"], "item": item, "node": nid((sid, n)), "sheet": sid,
                                  "path_m": round(dist[(sid, n)], 3), "floors_crossed": crossed[(sid, n)]})
        if unconnected and source is not None:
            by = defaultdict(int)
            for u in unconnected:
                by[(u["group"], u["reason"])] += 1
            for (gid, why), k in sorted(by.items()):
                review.append("%s: %d unit(s) of group %s are not on the network (%s); their flow is in no pipe section, nothing is assumed for them." % (gas, k, gid, why))
        if not users:
            review.append("%s: pipes are drawn but no terminal unit was read on them." % gas)
        elif source is not None and not terminals:
            review.append("%s: no unit is connected to the source." % gas)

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
                mm, st, frm = state.get((u, v), (None, "none", None))
                layer = lf(u, v)
                edges.append({"id": "%s-E%05d" % (gas, len(edges) + 1), "a": nid(u), "b": nid(v), "drawn_m": w, "sheet": u[0] if u[0] == v[0] else v[0],
                              "kind": kind, "floors": floors, "layer": layer,
                              "provenance": "inferred" if (kind == "riser" and B["why"].get((u, v))) else "read",
                              "note": B["why"].get((u, v), ""), "handle": _handle(model, B, u, v), "reached": u in reached and v in reached,
                              "written_mm": mm, "label_state": st, "size_from": frm, "ambiguous_size_text": (u, v) in unresolved_size})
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
        mine_records = [r for r in records if r["chains"] and r["chains"][0][0] == gas]
        out[gas] = {
            "nodes": nodes, "edges": edges, "layers": sorted({e["layer"] for e in edges if e["layer"]}),
            "source": nid(source) if source is not None else None, "source_name": B["source_name"],
            "source_candidates": B["candidates"], "source_choice": source_choice, "source_outside": bool(outside and source is None),
            "parent": {nid(k): nid(v) for k, v in sorted(parent.items())},
            "unresolved_risers": B["unresolved_risers"],
            "risers": [dict(r, a=nid(r["a"]), b=nid(r["b"])) for r in B["riser_links"]],
            "labels": [dict({k: v for k, v in r.items() if k != "chains"},
                            edges=sorted(edge_id[(nid(a), nid(b))] for ck in r["chains"] if ck[0] == gas for a, b in chains[ck]),
                            chain_segments=[[list(per_sheet[a[0]][0].nodes[a[1]]) + list(per_sheet[b[0]][0].nodes[b[1]]) for a, b in chains[ck]]
                                            for ck in r["chains"] if ck[0] == gas]) for r in mine_records],
            "conflicts": mine, "blocked": blocked, "diameter_conflicts": dia_conflicts,
            "text_conflicts": [c for c in text_conflicts if c["gas"] == gas],
            "terminals": terminals, "unconnected": unconnected, "isolated": isolated,
            "sheet_levels": {str(sid): B["level"][sid] for sid in sorted(per_sheet)},
            "review": review}
    return out


def _handle(model, B, u, v):
    if u[0] != v[0]:
        return None
    g = B["per_sheet"][u[0]][0]
    return g.edge_handle.get((min(u[1], v[1]), max(u[1], v[1])))
