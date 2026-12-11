"""Generic reader for medical-gas drawings (read-only): sheets, symbols, per-gas pipe graphs, valve-box zones, units.

Port of the reference reader v2 (reference package v1.27). Its rules kept:
  * pipes are cut at valve boxes BEFORE any gap repair, and an end close to a box is never snapped or extended onto
    another run (feed and return run centimetres apart there);
  * a box standing on a continuous pipe still separates header from zone;
  * floor titles are matched one-to-one;
  * runs that merely cross are not joined.
Changed for the takeoff (owner's decisions of 2026-12-09):
  * the gas of a line comes from the CONFIRMED layer table (layers.py), not from a fixed list of layer names; lines
    of unconfirmed layers are excluded and listed; a colour conflict excludes its lines and blocks the gas;
  * gap healing is limited to drafting tolerance (config.HEAL_MAX_M); no metre-scale jumps;
  * vocabularies are general words + the learned-symbols file; a block at a pipe end that no vocabulary names is
    listed as an unknown symbol (a question), never guessed;
  * every terminal symbol is accounted for: unit, unit not connected, or not a unit with its reason.
One process on an in-memory dump; the drawing unit is given by the engineer and checked.
"""
import math
import re
from collections import Counter, defaultdict

from .. import config as C
from . import geom, layers as L, net

PIPE_TYPES = ("LINE", "LWPOLYLINE", "POLYLINE")


class UnitSanityError(ValueError):
    """The chosen drawing unit gives plan sheets that are not the size of a building: nothing may be calculated."""


class NoPipesError(ValueError):
    """No line was found on any confirmed or proposed gas layer."""


def plain(s):
    s = re.sub(r"\\[fFHhCcTtQqWwAaLlOoKkpP][^;\\]*;", "", s or "")
    return re.sub(r"\s+", " ", s.replace("\\P", " ").replace("{", "").replace("}", "")).strip()


def bdist(p, b):
    """Distance from point p to the rectangle b (0 inside)."""
    return math.hypot(max(b[0] - p[0], 0, p[0] - b[2]), max(b[1] - p[1], 0, p[1] - b[3]))


def _runs(e):
    pts = [tuple(q[:2]) for q in e["p"]]
    if e.get("closed") and len(pts) > 2:
        pts.append(pts[0])
    return [(a, b) for a, b in zip(pts, pts[1:]) if a != b]


def segments(ents, gas_of):
    """[(gas, (x1,y1), (x2,y2), handle)] for every pipe run whose gas ``gas_of(entity)`` gives."""
    out = []
    for e in ents:
        if e["t"] in PIPE_TYPES and e.get("p"):
            g = gas_of(e)
            if g:
                out.extend((g, a, b, e["h"]) for a, b in _runs(e))
    return out


def cluster(segs, cell, reach):
    """Group pipe segments into separate plan sheets: occupied grid cells joined when within `reach` cells."""
    occ = defaultdict(list)
    for i, (g, a, b, h) in enumerate(segs):
        L_ = math.hypot(b[0] - a[0], b[1] - a[1])
        n = max(1, int(L_ / (cell / 2)))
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


def floor_ids(text, vocab):
    t = text.upper()
    ids = []
    m = re.search(r"(\d)\s*[-,&]\s*(\d)\s*(?:ST|ND|RD|TH)?", t)
    if m and vocab["floor_word"].search(t):
        ids = list(range(int(m.group(1)), int(m.group(2)) + 1))
    for fid, rx in vocab["floors"]:
        if re.search(rx, t, re.I) and fid not in ids:
            ids.append(fid)
    if not ids:
        m = re.search(r"\b(\d{1,2})\s*(?:ST|ND|RD|TH)?[\s.]*FLOOR", t)
        if m:
            ids = [int(m.group(1))]
    return sorted(ids)


def classify_block(name, layer_is_gas, has_gas_text, vocab):
    """Kind of a block reference from its name (exact answers first, then the vocabularies), or None."""
    exact = vocab["exact"].get(name)
    if exact is not None:
        return {"terminal": "term", "plant": "plant", "bed": "bed", "box": "box", "line_valve": "lva"}.get(exact)
    notgas = bool(vocab["not_gas"].search(name))
    kind = ("box" if vocab["box"].search(name) else "lva" if vocab["line_valve"].search(name)
            else "term" if (vocab["terminal"].search(name) and not notgas) else "plant" if (vocab["plant"].search(name) and not notgas)
            else "bed" if (vocab["bed"].search(name) and not notgas) else None)
    if kind is None and not notgas and (layer_is_gas or has_gas_text):
        kind = "gasish"
    return kind


def read(dumped, unit_m, confirm_unit=False, answers=None, vocab=None):
    """dumped: dump.dump() result. unit_m: metres per drawing unit, chosen by the engineer. ``answers``: the
    engineer's confirmations (layers, conflicts, symbols). ``vocab``: config.vocabulary(...).
    ``confirm_unit``: the engineer confirmed the unit against a known dimension; the sanity stop becomes an issue."""
    answers = answers or {}
    vocab = vocab or C.vocabulary(None, answers.get("symbols"))
    ents, blocks = dumped["ents"], dumped["blocks"]
    s = float(unit_m)
    if not s > 0:
        raise ValueError("unit_m must be positive (metres per drawing unit)")
    model = {"issues": [], "_repair_gaps": []}
    lcol = dumped.get("layers", {})
    props = L.propose_names(ents, lcol)
    table = L.confirm(props, answers)
    conflicts, override = L.colour_conflicts(ents, table, lcol, answers)
    for h, g in sorted((answers.get("line_gas") or {}).items()):     # the engineer moved these lines to a gas
        override[h] = g
    scaffold = {k for k, p in props.items() if p["from_name"]} | set(table)       # layers that place sheets and symbols

    def gas_of(e):
        if e["h"] in override:
            return override[e["h"]]
        t = table.get(e["l"])
        return t["gas"] if t else None
    model["_gas_of"] = gas_of
    model["_layer_mm"] = {k: v["diameter_mm"] for k, v in table.items()}
    model["_handle_layer"] = {e["h"]: e["l"] for e in ents if e["t"] in PIPE_TYPES and e["l"] in table}
    frame = segments(ents, lambda e: e["l"] if e["l"] in scaffold else None)
    if not frame:
        raise NoPipesError("no lines on any layer whose name proposes a gas or that the engineer confirmed")
    rep = scale_report(frame, tuple(sorted(set(C.SCALE_CANDIDATES) | {s})))
    model["scale_report"] = {repr(k): list(v) for k, v in sorted(rep.items())}
    others = [k for k in sorted(rep) if k != s and plausible(rep[k])]
    if not plausible(rep[s]):
        msg = ("drawing unit check failed: with %g m per drawing unit the largest plan sheet measures %.1f x %.1f m; a building "
               "floor is expected between %g and %g m long and at least %g m wide. Units that would pass: %s"
               % (s, rep[s][0], rep[s][1], C.SHEET_SPAN_MIN_M, C.SHEET_SPAN_MAX_M, C.SHEET_SIDE_MIN_M,
                  ", ".join("%g" % k for k in others) or "none of %s" % (C.SCALE_CANDIDATES,)))
        if not confirm_unit:
            err = UnitSanityError(msg)
            err.units_that_pass = [float(k) for k in others]        # metres per drawing unit, for the app's one-click choices
            raise err
        model["issues"].append(msg + " (unit confirmed by the engineer; read continued)")
    elif others:
        model["issues"].append("drawing unit: %g m per unit passes the size check, and so would %s; confirm against a known dimension"
                               % (s, ", ".join("%g" % k for k in others)))
    model["scale"] = s
    U = lambda metres: metres / s  # metres -> drawing units

    # ---------------- sheets (placed by every proposed or confirmed gas layer)
    groups = cluster(frame, C.SHEET_CELL_M / s, _reach_cells())
    titles = []
    for e in ents:
        if e["t"] in ("TEXT", "MTEXT") and e.get("s") and e.get("p"):
            t = plain(e["s"])
            if C.TITLE_LEN[0] <= len(t) <= C.TITLE_LEN[1] and vocab["floor_word"].search(t):
                ids = floor_ids(t, vocab)
                if ids:
                    titles.append((tuple(e["p"][:2]), t, ids))
    sheets = []
    for idx in sorted(groups, key=lambda ix: (bbox_of(frame, ix)[:2], ix[0])):
        b = bbox_of(frame, idx)
        length = sum(math.hypot(frame[i][2][0] - frame[i][1][0], frame[i][2][1] - frame[i][1][1]) for i in idx) * s
        if length < C.STRAY_SHEET_M:
            model["issues"].append("stray pipe fragment ignored at (%.0f,%.0f), %.1f m" % (b[0], b[1], length))
            continue
        sheets.append({"id": len(sheets), "name": "S%d" % (len(sheets) + 1), "floors": [], "bbox": b, "pipe_m": round(length, 1),
                       "size_m": (round((b[2] - b[0]) * s, 1), round((b[3] - b[1]) * s, 1))})
    pairs = sorted((bdist(t[0], sh["bbox"]), sh["id"], ti) for sh in sheets for ti, t in enumerate(titles) if bdist(t[0], sh["bbox"]) <= U(C.TITLE_REACH_M))
    used_s, used_t = set(), set()
    for d, sid, ti in pairs:                      # nearest title wins, each title names one sheet only
        if sid in used_s or ti in used_t:
            continue
        used_s.add(sid); used_t.add(ti)
        sheets[sid]["name"], sheets[sid]["floors"] = titles[ti][1], titles[ti][2]
    model["sheets"] = sheets
    sheet_at = lambda p, m_: next((sh["id"] for sh in sheets if sh["bbox"][0] - m_ <= p[0] <= sh["bbox"][2] + m_ and sh["bbox"][1] - m_ <= p[1] <= sh["bbox"][3] + m_), None)

    # ---------------- the gas lines (confirmed layers only), assigned to sheets
    segs = segments(ents, gas_of)
    sheet_segs = defaultdict(list)
    for i, (g, a, b, h) in enumerate(segs):
        mid = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
        sid = sheet_at(mid, U(C.SHEET_GAP_M / 2))
        if sid is not None:
            sheet_segs[sid].append(i)
    gases = {}
    for e in ents:
        if e["t"] in PIPE_TYPES and e.get("p"):
            g = gas_of(e)
            if g:
                rec = gases.setdefault(g, {"layers": set(), "runs": 0, "pipe_m": 0.0})
                rec["layers"].add(e["l"]); rec["runs"] += 1
                rec["pipe_m"] += sum(geom.seg_len(a, b) for a, b in _runs(e)) * s
    model["gases"] = {g: {"layers": sorted(v["layers"]), "runs": v["runs"], "pipe_m": round(v["pipe_m"], 2)} for g, v in sorted(gases.items())}
    for c in conflicts:
        c["length_m"] = round(c.pop("length_units") * s, 2)
        if c["answer"] is None:
            model["issues"].append("colour conflict %s: %d line(s), %.1f m, on layer %r (%s) are drawn in colour %s, the colour of the %s layer: "
                                   "excluded, and gas %s is BLOCKED until the engineer says which gas they are"
                                   % (c["id"], c["lines"], c["length_m"], c["layer"], c["layer_gas"], c["colour"], c["colour_gas"], c["layer_gas"]))
    model["conflicts"] = conflicts
    model["blocked_gases"] = {}
    for c in conflicts:
        if c["answer"] is None:
            model["blocked_gases"].setdefault(c["layer_gas"], []).append(c["id"])

    # ---------------- symbols
    cache = {}
    gas_txt_block = {}

    def block_has_gas_text(n):
        if n not in gas_txt_block:
            gas_txt_block[n] = any(x.get("t") in ("TEXT", "MTEXT", "ATTDEF", "ATTRIB") and vocab["gas_text"].search(plain(x.get("s") or "")) for x in blocks.get(n, {}).get("entities", []))
        return gas_txt_block[n]
    syms, others, rejected = [], [], []
    for e in ents:
        if e["t"] != "INSERT":
            continue
        n = e["n"]
        kind = classify_block(n, e["l"] in scaffold, block_has_gas_text(n), vocab)
        bb = geom.insert_bbox(e, blocks, cache=cache)
        if bb is None:
            if kind in ("term", "gasish"):
                rejected.append({"h": e["h"], "n": n, "kind": kind, "reason": "block has no geometry"})
            continue
        c = geom.bbox_center(bb)
        big = max(bb[2] - bb[0], bb[3] - bb[1]) * s > C.SYMBOL_MAX_SIZE_M
        sh = sheet_at(c, U(C.SYMBOL_SHEET_MARGIN_M))
        if kind is None:
            if not big and sh is not None and not vocab["not_gas"].search(n):
                others.append({"h": e["h"], "n": n, "bb": bb, "c": c, "sheet": sh})
            continue
        if big or sh is None:
            if kind in ("term", "gasish"):
                rejected.append({"h": e["h"], "n": n, "kind": kind, "c": list(c),
                                 "reason": "larger than a gas symbol" if big else "outside every plan sheet"})
            continue
        strong = kind in ("box", "lva") or e["l"] in scaffold or not (vocab["family"] and vocab["family"].search(n))
        rec = {"h": e["h"], "n": n, "layer": e["l"], "kind": kind, "bb": bb, "c": c, "sheet": sh, "strong": strong}
        if kind == "plant":                            # the gases a plant names (block name, texts inside the block)
            rec["gases"] = sorted(L.gases_in(n) | set().union(*[L.gases_in(plain(x.get("s") or "")) for x in blocks.get(n, {}).get("entities", [])
                                                                  if x.get("t") in ("TEXT", "MTEXT", "ATTDEF", "ATTRIB")] or [set()]))
        if kind in ("term", "gasish"):                 # the gases a unit's block names: its name, texts inside it, its attributes
            said = L.gases_in(n) | set().union(*[L.gases_in(plain(x.get("s") or "")) for x in blocks.get(n, {}).get("entities", [])
                                                  if x.get("t") in ("TEXT", "MTEXT", "ATTDEF", "ATTRIB")] or [set()])
            for _tag, val in (e.get("att") or []) if isinstance(e.get("att"), list) else []:
                said |= L.gases_in(plain(val or ""))
            if said:
                rec["gases"] = sorted(said, key=C.GAS_ORDER.index)
        syms.append(rec)
    model["symbols"] = syms
    model["declared_gases"] = {r["h"]: {"gases": r["gases"], "n": r["n"], "sheet": r["sheet"], "c": list(r["c"])}
                               for r in syms if r["kind"] in ("term", "gasish") and r.get("gases")}
    model["confirmed_gases"] = sorted({t["gas"] for t in table.values()}, key=C.GAS_ORDER.index)
    circ_all = [e for e in ents if e["t"] == "CIRCLE" and e["r"] * s <= C.RISER_RADIUS_MAX_M]
    circ = [e for e in circ_all if e["l"] in table]
    # layers whose name proposes a gas and that are not answered yet: a generic layer continuing THEIR pipes is asked now
    named = {k: p["gas"] for k, p in props.items() if p.get("from_name") and p.get("gas") and k not in table and k not in (answers.get("layers") or {})}
    segs_named = segments(ents, lambda e: named.get(e["l"]))
    model["layers"] = L.add_touch_evidence(props, _touch(ents, syms, circ_all, s), s, _joins(ents, segs, table, s),
                                           _joins(ents, segs_named, dict(table, **named), s) if segs_named else None)
    for p in props.values():                       # the touch evidence can make a layer a candidate
        if p["state"] in ("unconfirmed", "not_candidate"):
            p["state"] = "unconfirmed" if p["candidate"] else "not_candidate"
    for k, p in sorted(props.items()):
        if p["candidate"] and p["state"] == "unconfirmed" and not p.get("other"):
            model["issues"].append("layer %r is not confirmed (%s): its %.1f m of lines are NOT calculated" % (k, "; ".join(p["evidence"]) or "no evidence", p["length_m"]))
    model["layer_questions"] = [p for k, p in sorted(props.items()) if p["candidate"] and p["state"] == "unconfirmed" and not p.get("other")]
    model["other_layers"] = [p for k, p in sorted(props.items()) if p["candidate"] and p["state"] == "unconfirmed" and p.get("other")]
    # a layer the engineer answered "not a gas layer" whose lines stand at gas units or continue confirmed gas pipes:
    # excluded by the answer, never silently (calc lists it with its metres and the units that lose their pipe)
    model["layers_excluded_by_answer"] = []
    for k, p in sorted(props.items()):
        t = p.get("touch") or {}
        if p["state"] == "not_gas" and (t.get("units") or p.get("joins")):
            gas = p.get("gas") or (list(p["joins"])[0] if len(p.get("joins") or {}) == 1 else None)
            model["layers_excluded_by_answer"].append({"layer": k, "gas": gas, "length_m": p["length_m"], "at": p.get("at"),
                                                       "units": len(t.get("unit_handles") or []), "unit_handles": list(t.get("unit_handles") or []),
                                                       "joins": dict(p.get("joins") or {})})

    # ---------------- graphs, repairs, components
    comps_out, repairs = [], Counter()
    model["attachments"], model["near_ends"] = [], []
    attach = {h for h, v in (answers.get("attach") or {}).items() if v}
    model["_attach"] = attach
    model["_declared"] = dict(answers.get("declared_units") or {})
    graphs = {}                                    # (sheet, gas) -> (graph, port_of, risers): in memory, for pipes.py
    unknown_at = defaultdict(lambda: {"ends": 0, "sheets": set(), "at": None, "gases": set(), "handles": set()})
    others_by_sheet = defaultdict(list)
    for o in others:
        others_by_sheet[o["sheet"]].append(o)
    for sh in sheets:
        pool = [r for r in syms if r["sheet"] == sh["id"]]
        gasy = [r for r in pool if r["kind"] != "bed"]
        beds = [r for r in pool if r["kind"] == "bed"]
        by_gas = defaultdict(list)
        for i in sheet_segs[sh["id"]]:
            g, a, b, h = segs[i]
            by_gas[g].append(((a, b), h))
        for gas in sorted(by_gas):
            sub = by_gas[gas]
            g = net.build_graph(sub, gas, U(C.NODE_TOL_M))
            rm = U(C.RISER_SHEET_MARGIN_M)
            cs = [c for c in circ if gas_of(c) == gas and sh["bbox"][0] - rm <= c["p"][0] <= sh["bbox"][2] + rm and sh["bbox"][1] - rm <= c["p"][1] <= sh["bbox"][3] + rm]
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
            for kind, gap in _repair(g, free, U(C.SNAP_M), U(C.RAY_M), U(C.JUMP_M), near_box, guard):
                repairs[kind] += 1
                model["_repair_gaps"].append((kind, gas, sh["id"], gap * s))
            if guard.refused:
                model["issues"].append("sheet %d %s: %d gap repair(s) refused because they would bridge a valve box" % (sh["id"], gas, guard.refused))
            graphs[(sh["id"], gas)] = (g, port_of, cs)
            for comp in g.components():
                touch, ends = {}, []
                for u in [n for n in comp if n in port_of or len(g.adj[n]) <= 1]:
                    p = g.nodes[u]
                    if u in port_of:
                        touch[port_of[u]] = "box"; ends.append({"p": p, "to": port_of[u], "kind": "box"}); continue
                    best = min((r for r in gasy if r["strong"] and r["kind"] != "box"), key=lambda r: (bdist(p, r["bb"]), r["h"]), default=None)
                    reach = lambda r: U(C.NEAR_UNIT_M if r["h"] in attach else C.TOUCH_M)
                    if best is None or bdist(p, best["bb"]) > reach(best):
                        best = min((r for r in gasy if not r["strong"] and r["kind"] != "box"), key=lambda r: (bdist(p, r["bb"]), r["h"]), default=None)
                    if best is not None and bdist(p, best["bb"]) <= reach(best):
                        touch[best["h"]] = best["kind"]
                        ends.append({"p": p, "to": best["h"], "kind": best["kind"]})
                        gap = bdist(p, best["bb"]) * s
                        if gap > C.HEAL_MAX_M:          # attached beyond drafting tolerance: said
                            model["attachments"].append({"symbol": best["h"], "name": best["n"], "kind": best["kind"], "gas": gas, "sheet": sh["id"], "gap_m": round(gap, 3),
                                                         "answered": best["h"] in attach, "at": [p[0], p[1]]})
                    elif at_circle(p):
                        ends.append({"p": p, "to": None, "kind": "riser"})
                    else:
                        bed = min(beds, key=lambda r: bdist(p, r["bb"]), default=None)
                        if bed is not None and bdist(p, bed["bb"]) <= U(C.BED_TOUCH_M):
                            touch[bed["h"]] = "bed"
                            ends.append({"p": p, "to": bed["h"], "kind": "bed"})
                        else:
                            ends.append({"p": p, "to": None, "kind": "open"})
                            near = min((r for r in gasy if r["kind"] in ("term", "gasish") and r["strong"]), key=lambda r: (bdist(p, r["bb"]), r["h"]), default=None)
                            if near is not None and bdist(p, near["bb"]) <= U(C.NEAR_UNIT_M):
                                model["near_ends"].append({"symbol": near["h"], "name": near["n"], "gas": gas, "sheet": sh["id"],
                                                           "gap_m": round(bdist(p, near["bb"]) * s, 3), "at": [p[0], p[1]]})
                            o = min(others_by_sheet[sh["id"]], key=lambda r: (bdist(p, r["bb"]), r["h"]), default=None)
                            if o is not None and bdist(p, o["bb"]) <= U(C.TOUCH_M):
                                rec = unknown_at[o["n"]]
                                rec["ends"] += 1; rec["sheets"].add(sh["id"]); rec["gases"].add(gas)
                                rec["at"] = rec["at"] or [p[0], p[1]]
                                rec["handles"].add(o["h"])
                comps_out.append({"sheet": sh["id"], "gas": gas, "len_m": round(g.length(comp) * s, 2), "touch": touch, "ends": ends, "nodes": len(comp),
                                  "handles": sorted({g.edge_handle.get((min(a, b), max(a, b))) for a in comp for b in g.adj[a] if g.edge_handle.get((min(a, b), max(a, b)))})})
    model["components"] = comps_out
    model["_graphs"] = graphs
    model["repairs"] = dict(sorted(repairs.items()))
    gaps = [x[3] for x in model["_repair_gaps"]]
    model["repair_max_gap_m"] = round(max(gaps), 4) if gaps else 0.0
    model["unknown_symbols"] = [{"name": n, "pipe_ends": v["ends"], "sheets": sorted(v["sheets"]), "gases": sorted(v["gases"]), "at": v["at"],
                                 "handles": sorted(v["handles"])}
                                for n, v in sorted(unknown_at.items(), key=lambda kv: (-kv[1]["ends"], kv[0]))]
    for u in model["unknown_symbols"]:
        model["issues"].append("block %r stands at %d open pipe end(s) of %s and no vocabulary names it: the engineer says what it is (terminal, plant, box, ...)"
                               % (u["name"], u["pipe_ends"], ", ".join(u["gases"])))
    _zones(model, vocab)
    model["_rejected_symbols"] = rejected
    return model


def _joins(ents, segs, table, s):
    """{layer: {gas: n}}: line ends of layers NOT confirmed that meet a confirmed gas pipe (end or run) within drafting
    tolerance. A layer whose lines continue gas pipes is asked about even when its name says nothing."""
    tol = C.HEAL_MAX_M / s
    cell = max(tol * 20, C.SHEET_CELL_M / s)
    grid = defaultdict(list)
    for g, a, b, h in segs:
        x0, x1 = sorted((a[0], b[0])); y0, y1 = sorted((a[1], b[1]))
        for kx in range(int((x0 - tol) // cell), int((x1 + tol) // cell) + 1):
            for ky in range(int((y0 - tol) // cell), int((y1 + tol) // cell) + 1):
                grid[(kx, ky)].append((g, a, b))
    out = defaultdict(Counter)
    for e in ents:
        if e["t"] not in PIPE_TYPES or not e.get("p") or e.get("closed") or e["l"] in table:
            continue
        runs = _runs(e)
        if not runs:
            continue
        for p in (runs[0][0], runs[-1][1]):
            hit = sorted({g for g, a, b in grid.get((int(p[0] // cell), int(p[1] // cell)), ()) if geom.point_seg_dist(p, a, b)[0] <= tol})
            if len(hit) == 1:
                out[e["l"]][hit[0]] += 1
    return {k: dict(v) for k, v in out.items()}


def _touch(ents, syms, circles, s):
    """{layer: {"ends", "units", "plant", "risers", "boxes"}}: where the line ends of every layer stand."""
    marks = [r for r in syms if r["kind"] in ("box", "term", "gasish", "plant")]
    reach = {"box": C.PORT_M / s, "term": C.TOUCH_M / s, "gasish": C.TOUCH_M / s, "plant": C.TOUCH_M / s}
    big = max([max(b["bb"][2] - b["bb"][0], b["bb"][3] - b["bb"][1]) for b in marks] + [0.0])
    cell = max(big + 2 * C.TOUCH_M / s, C.SHEET_CELL_M / s)
    grid = defaultdict(list)
    for b in marks:
        grid[(int(b["c"][0] // cell), int(b["c"][1] // cell))].append(b)
    cgrid = defaultdict(list)
    for c in circles:
        cgrid[(c["l"], int(c["p"][0] // cell), int(c["p"][1] // cell))].append(c)
    out = {}
    handles = defaultdict(set)                      # layer -> the unit symbols its line ends stand at
    for e in ents:
        if e["t"] not in PIPE_TYPES or not e.get("p") or e.get("closed"):
            continue
        runs = _runs(e)
        if not runs:
            continue
        rec = out.setdefault(e["l"], {"ends": 0, "units": 0, "plant": 0, "risers": 0, "boxes": 0})
        for p in (runs[0][0], runs[-1][1]):
            rec["ends"] += 1
            kx, ky = int(p[0] // cell), int(p[1] // cell)
            hits = [b for dx in (-1, 0, 1) for dy in (-1, 0, 1) for b in grid.get((kx + dx, ky + dy), ()) if bdist(p, b["bb"]) <= reach[b["kind"]]]
            if hits:
                hit = min(hits, key=lambda b: (bdist(p, b["bb"]), b["h"]))
                k = hit["kind"]
                rec[{"box": "boxes", "term": "units", "gasish": "units", "plant": "plant"}[k]] += 1
                if k in ("term", "gasish"):
                    handles[e["l"]].add(hit["h"])
            elif any(math.hypot(p[0] - c["p"][0], p[1] - c["p"][1]) <= c["r"] + C.RISER_CIRCLE_PAD_M / s
                     for dx in (-1, 0, 1) for dy in (-1, 0, 1) for c in cgrid.get((e["l"], kx + dx, ky + dy), ())):
                rec["risers"] += 1
    for layer, hs in handles.items():
        out[layer]["unit_handles"] = sorted(hs)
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
            g.adj[u][best[1]] = best[0]; g.adj[best[1]][u] = best[0]; done.append(("snap", best[0]))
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
                g.adj[u][x] = abs(t); g.adj[x][u] = abs(t); done.append(("extend", abs(t)))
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
            g.adj[u][best[1]] = best[0]; g.adj[best[1]][u] = best[0]; done.append(("jump", best[0]))
            if guard:
                guard.did(u, best[1])
    return done


def _zones(model, vocab):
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
    ones = [u for u in units.values() if vocab["single_outlet"].search(u["n"])]
    used = set()
    for u in ones:
        if u["h"] in used:
            continue
        grp = [v for v in ones if v["h"] not in used and v["sheet"] == u["sheet"] and math.hypot(v["c"][0] - u["c"][0], v["c"][1] - u["c"][1]) * s <= C.OUTLET_SET_M]
        if len(grp) > 1:
            u["members"] = [v["h"] for v in grp]
            for v in grp[1:]:
                for gname, lst in v["gas"].items():
                    u["gas"].setdefault(gname, []).extend(lst)
                used.add(v["h"]); del units[v["h"]]
            u["n"] = "outlet set (%d single outlets)" % len(grp); u["kind"] = "outlet-set"
    # unmarked units: open pipe ends of a zone standing together
    # (config.OPEN_END_IS_UNIT False: an open end is never a unit by itself; calc lists it as a dead end and asks)
    # ... unless the engineer answered that the end is a unit without a symbol (answers["declared_units"]: {"x,y": type})
    said = []
    for key, utype in sorted((model.get("_declared") or {}).items()):
        try:
            x, y = (float(t) for t in key.split(","))
        except ValueError:
            continue
        said.append((x, y, utype))
    tol = C.DECLARED_END_M / s + 1.0                 # the key is rounded to a drawing unit

    def declared(p):
        hit = min(said, key=lambda d: (math.hypot(d[0] - p[0], d[1] - p[1]), d[2]), default=None)
        return hit[2] if hit and math.hypot(hit[0] - p[0], hit[1] - p[1]) <= tol else None
    model["declared_units"] = {}
    if C.OPEN_END_IS_UNIT:
        opens = [(ci, e) for ci, c in enumerate(comps) for e in c["ends"] if e["kind"] == "open" and c["role"] == "zone"]
    else:
        opens = [(ci, e) for ci, c in enumerate(comps) for e in c["ends"] if e["kind"] == "open" and declared(e["p"])]
    taken = set()
    for i, (ci, e) in enumerate(opens):
        if i in taken:
            continue
        grp = [j for j, (cj, f) in enumerate(opens) if j not in taken and comps[cj]["sheet"] == comps[ci]["sheet"] and math.hypot(f["p"][0] - e["p"][0], f["p"][1] - e["p"][1]) * s <= C.UNIT_MERGE_M]
        taken.update(grp)
        cx = sum(opens[j][1]["p"][0] for j in grp) / len(grp); cy = sum(opens[j][1]["p"][1] for j in grp) / len(grp)
        utype = next((t for t in (declared(opens[j][1]["p"]) for j in grp) if t), None)
        key = ("declared@%d,%d" if utype else "bare@%d,%d") % (round(cx), round(cy))
        for j in grp:
            add(key, C.DECLARED_UNIT_NAME if utype else C.UNMARKED_UNIT_NAME, "declared" if utype else "bare", comps[opens[j][0]]["sheet"], (cx, cy), comps[opens[j][0]]["gas"], opens[j][0])
        if utype:
            model["declared_units"][key] = {"unit_type": utype, "provenance": "engineer", "sheet": comps[ci]["sheet"], "c": [cx, cy],
                                            "gases": sorted({comps[opens[j][0]]["gas"] for j in grp}, key=C.GAS_ORDER.index)}
    model["units"] = list(units.values())


def account_symbols(model):
    """Every terminal symbol ends as exactly one of: "unit" (in a group), "unconnected" (a unit no gas line ties to a
    valve-box group, listed) or "not_a_unit" (with its reason). Nothing disappears."""
    unit_of, units_by_key = {}, {u["h"]: u for u in model["units"]}
    for u in model["units"]:
        for h in u.get("members", [u["h"]]):
            unit_of[h] = u["h"]
    grouped = {h for g in model["groups"] for h in (g.get("unit_sheet") or {})}
    counted = {}
    for g in model["groups"]:
        for note in g.get("review", []):
            if "connected to no line was counted with this group" in note:
                counted.setdefault(g["id"], 0)
    unassigned = {u["unit"]: u for u in model.get("unassigned_units", [])}
    rows = []
    for r in sorted(model["symbols"], key=lambda r: r["h"]):
        if r["kind"] not in ("term", "gasish"):
            continue
        rec = {"h": r["h"], "n": r["n"], "kind": r["kind"], "sheet": r["sheet"], "c": list(r["c"])}
        uk = unit_of.get(r["h"])
        rec["gases"] = sorted(units_by_key[uk]["gas"]) if uk in units_by_key else []
        if uk is not None and uk in grouped:
            rec.update(state="unit", unit=uk, reason="" if uk == r["h"] else "one of the outlets of unit %s" % uk)
        elif uk is not None:
            rec.update(state="unconnected", unit=uk, reason=("a gas line reaches it but no valve-box group (%s)" % unassigned[uk]["state"]) if uk in unassigned
                       else "a gas line reaches it but no valve-box group; counted with its block's group by answer 11")
        elif r["kind"] == "term" and r["strong"]:
            rec.update(state="unconnected", unit=None, reason="terminal symbol: no line of a confirmed gas layer reaches it")
        else:
            rec.update(state="not_a_unit", unit=None, reason=("block holds a gas text but no gas line reaches it" if r["kind"] == "gasish"
                                                              else "weak symbol (exported family) and no gas line reaches it"))
        rows.append(rec)
    for r in model.get("_rejected_symbols", []):
        rows.append({"h": r["h"], "n": r["n"], "kind": r["kind"], "sheet": None, "c": r.get("c"), "gases": [], "state": "not_a_unit", "unit": None, "reason": r["reason"]})
    return rows
