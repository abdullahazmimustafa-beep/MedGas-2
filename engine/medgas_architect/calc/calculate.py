"""Engineering calculations on the actual generated network (reuses the verified v1.6 calculation engine).

Interface: ``calculate(state, plan, net) -> dict`` with, per gas: rows (pipe sections), terminal paths,
index path and limit check. Everything is deterministic Python; nothing is copied from any workbook.

Method (sources in brackets; the formulas/tables themselves live unchanged in legacy/medgas):
* Section = maximal chain of the gas's tree between branch points, terminals, AVSUs and the riser.
* Flow of a section [Mohammed Q9/Q10, workbooks; HTM 02-01 diversity]:
    - downstream of one AVSU: approved_flow(department, gas, n), n = counting units downstream for that gas
      (position; theatre = theatres; LDR = rooms);
    - upstream of AVSUs: sum over the zones served of approved_flow(zone department, gas, n_zone).
* Design length [Q15, Q16, Q17]: drawn length x 1.10 + 5 m per floor crossed + unit drop at a terminal, rounded up.
* Pressure loss [HTM 02-01 App. G tables A2/A3/A5 via pressure.py]: per section, summed along each terminal path.
* Sizing [Q18]: start at the minimum diameter; while any terminal path exceeds its limit, enlarge the section with
  the largest loss per metre on the worst path among the sections that can still grow (engine 4.0); diameters never
  decrease toward the source. AGSS: flow only (Q12).
"""
from __future__ import annotations

import math
from collections import defaultdict

import networkx as nx

from ..legacy.medgas import approved as AP
from ..legacy.medgas import pressure as PR
from ..generate.router import floor_graph, _node

NO_PRESSURE = {"AGSS"}
UNIT_KIND = {"ceiling_pendant": "pendant", "operating_table": "pendant", "headwall_unit": "bedhead", "patient_bed": "bedhead",
             "infant_cot_or_incubator": "bedhead", "delivery_bed": "bedhead", "examination_couch": "bedhead",
             "terminal_outlet": "wall_outlet", "room_without_symbol": "bedhead"}


def calculate(state, plan, net, sizing=None):
    """``sizing``: the engineer's starting/minimum diameters (rules.sizing.rules_of(book)); None = approved minimums only."""
    from ..rules import sizing as SZ
    sizing = sizing or SZ.rules_of(None)
    f = state["f"]
    dem = {x.id: x for x in state["demands"]}
    floors = {x.id: x for x in state["floors"]}
    zone_of, zone_dep = {}, {}
    for z in plan["zones"]:
        zone_dep[z["id"]] = z["department"]
        for d_ in z["demands"]:
            zone_of[d_] = z["id"]
    project = AP.approved_project()
    gases = sorted({g for z in plan["zones"] for g in z["gases"]})
    out = {"gases": {}, "method": __doc__.strip().split("\n\n")[1:], "issues": []}
    # hospital size for the engineer's main-line rules: his figure when the project gives it, else the marked units
    # outside theatres (an estimate, labelled as one)
    if plan.get("hospital_beds"):
        out["hospital_beds"] = {"value": int(plan["hospital_beds"]), "basis": "project setting hospital_beds"}
    else:
        nb = sum(1 for z in plan["zones"] if z["department"] != "theatre" for _ in z["demands"])
        out["hospital_beds"] = {"value": nb, "basis": "ESTIMATE: terminal units marked outside theatres (set hospital_beds in the project file to fix it)"}
    src_floor = plan["source"]["floor"]
    lvl = lambda fid: ((0, floors[fid].level_index, floors[fid].order) if floors[fid].level_index is not None else (1, floors[fid].order, 0))
    order = sorted(net.risers, key=lvl)
    # v2.1: floors crossed = difference of RANK among the plan floors (a title level such as ROOF = 99 is an order
    # marker, not a storey count)
    ranked = sorted([k for k, v in floors.items() if not (v.auxiliary is True or v.auxiliary == "True")], key=lvl)
    rank = {k: i for i, k in enumerate(ranked)}
    for gas in gases:
        T = nx.DiGraph()
        root = ("SRC",)
        T.add_node(root)
        # vertical chain: source floor riser, then floors in level order, each crossing counted once
        prev = None
        from ..export.engineer_style import tail_length
        tail = {fid: tail_length(net.risers[fid]) * f for fid in order}       # v3.2: routing cell -> drawn riser circles
        froot = {fid: _node(net.risers[fid]["xy"]) for fid in order}
        if src_floor in net.floors and net.floors[src_floor].get("root"):
            froot[src_floor] = net.floors[src_floor]["root"]
            T.add_edge(root, (src_floor, froot[src_floor]), kind="riser", floor=src_floor, drawn=0.0, crossed=0, level="riser")
        for fid in order:
            rn = (fid, _node(net.risers[fid]["xy"]))
            if prev is None:
                if fid != src_floor:
                    T.add_edge(root, rn, kind="riser", floor=fid, drawn=tail[fid], crossed=0, level="riser")
            else:
                a, b = floors[prev[0]], floors[fid]
                crossed = abs(rank.get(fid, 0) - rank.get(prev[0], 0)) or 1
                T.add_edge(prev, rn, kind="riser", floor=fid, drawn=tail[prev[0]] + tail[fid], crossed=crossed, level="riser")
            prev = rn
        term_nodes = {}
        for fid, fn in net.floors.items():
            G = floor_graph(fn["edges"], gas)
            if G.number_of_nodes() == 0 or fid not in net.risers:
                continue
            rn = froot[fid]
            if rn not in G:
                out["issues"].append(f"{gas} {fid}: riser node not on the network")
                continue
            for comp in nx.connected_components(G):
                if rn not in comp:
                    out["issues"].append(f"{gas} {fid}: {len(comp)} network nodes not connected to the riser")
            tree = nx.bfs_tree(G, rn)
            for a, b in tree.edges:
                dd = G.edges[a, b]
                T.add_edge((fid, a), (fid, b), kind="pipe", floor=fid, drawn=math.dist(a, b) * f, crossed=0, level=dd["level"], zone=dd["zone"],
                           **({"route": dd["route"]} if dd.get("route") else {}))
            for e in fn["edges"]:
                if e["level"] == "terminal" and gas in e["gases"]:
                    term_nodes[e["demand"]] = (fid, _node(e["pts"][-1]))
        # demands below each node
        below = {}
        for n in reversed(list(nx.topological_sort(T))):
            s = set()
            for c in T.successors(n):
                s |= below[c]
            s |= {d_ for d_, tn in term_nodes.items() if tn == n}
            below[n] = s
        # sections: chains of single-child nodes without terminals
        def is_break(n):
            return T.out_degree(n) != 1 or n == root or any(tn == n for tn in term_nodes.values()) or T.in_degree(n) == 0
        rows = []
        starts = [root] + [n for n in T.nodes if n != root and is_break(n)]
        sec_of_node = {}
        for s0 in sorted(starts, key=str):
            for c in sorted(T.successors(s0), key=str):
                chain = [s0, c]
                while not is_break(chain[-1]):
                    chain.append(next(iter(T.successors(chain[-1]))))
                data = [T.edges[a, b] for a, b in zip(chain, chain[1:])]
                drawn = sum(x["drawn"] for x in data)
                crossed = sum(x["crossed"] for x in data)
                lvls = [x["level"] for x in data]
                end = chain[-1]
                ds = sorted(below[end])
                term = next((d_ for d_, tn in term_nodes.items() if tn == end), None)
                rows.append({"id": f"{gas}-S{len(rows) + 1:03d}", "from": _lbl(s0), "to": _lbl(end), "floor": data[-1]["floor"],
                             "level": "riser" if "riser" in lvls else max(lvls, key=["terminal", "room", "zone", "backbone"].index),
                             "drawn_m": round(drawn, 2), "floors_crossed": crossed, "terminal": term, "demands": ds,
                             "_end": end, "_start": s0,
                             "_segments": [(a[0], a[1], b[1]) for a, b in zip(chain, chain[1:])
                                           if a != ("SRC",) and T.edges[a, b]["kind"] == "pipe"]})
                rts = [x["route"] for x in data if x.get("route")]    # 5.2: the least certain route level of the section
                if rts:
                    rows[-1]["route"] = max(rts, key=["strict", "room", "wall", "direct"].index)
                segs_ = rows[-1]["_segments"]
                if segs_:
                    longest = max(segs_, key=lambda s_: math.dist(s_[1], s_[2]))
                    rows[-1]["_mid"] = (longest[0], ((longest[1][0] + longest[2][0]) / 2, (longest[1][1] + longest[2][1]) / 2))
                sec_of_node[end] = rows[-1]
        # flows
        for r in rows:
            zs = defaultdict(list)
            for d_ in r["demands"]:
                zs[zone_of.get(d_)].append(d_)
            parts = []
            for z, ds in sorted(zs.items(), key=lambda kv: str(kv[0])):
                dep = zone_dep.get(z)
                n = _count(ds, dem)
                try:
                    q = AP.approved_flow(dep, gas, n)
                    parts.append((z, dep, n, q))
                except KeyError as e:
                    out["issues"].append(f"{gas} {r['id']}: {e}")
            r["zones"] = [p[0] for p in parts]
            r["departments"] = sorted({p[1] for p in parts if p[1]})
            r["theatres"] = sum(p[2] for p in parts if p[1] == "theatre")
            r["n"] = sum(p[2] for p in parts)
            r["flow_lpm"] = round(sum(p[3] for p in parts), 2)
            r["flow_basis"] = (f"{parts[0][1]} formula, n={parts[0][2]}" if len(parts) == 1 else
                               "sum of zone flows: " + " + ".join(f"{p[0]}({p[1]},n={p[2]})={p[3]:g}" for p in parts))
            unit = UNIT_KIND.get(dem[r["terminal"]].position_type) if r["terminal"] else None
            r["unit_kind"] = unit
            r["design_m"] = AP.design_length(max(r["drawn_m"], 0.0), floors_crossed=r["floors_crossed"], unit=unit) if (r["drawn_m"] > 0 or r["floors_crossed"] or unit) else 0.0
        # A section never carries less design flow than a section it feeds (physical consistency). Needed where a
        # diversity formula is not monotonic in n (e.g. the approved SA7 rule gives 875 L/min at n=4, 700 at n=5).
        by_start = defaultdict(list)
        for r in rows:
            by_start[r["_start"]].append(r)
        for r in sorted(rows, key=lambda r: -len(nx.ancestors(T, r["_end"]))):
            kids = by_start.get(r["_end"], [])
            mx = max((k["flow_lpm"] for k in kids), default=0)
            if mx > r["flow_lpm"]:
                r["flow_basis"] += f"; raised to {mx:g} L/min = largest downstream section (formula gave {r['flow_lpm']:g})"
                r["flow_lpm"] = mx
                out["issues"].append(f"{gas} {r['id']}: diversity formula not monotonic in n; section flow raised to the downstream maximum")
        g_out = {"rows": rows, "terminals": [], "limit": None, "unit": None, "pressure": gas not in NO_PRESSURE}
        beds = out["hospital_beds"]["value"]
        if gas not in NO_PRESSURE:
            _size(gas, T, rows, sec_of_node, term_nodes, project, g_out, root, sizing, beds)
        elif sizing["start"].get(gas):
            # no pressure table for this gas (AGSS): the engineer's rules alone give the diameters
            paths = {d_: _path_rows(T, sec_of_node, tn) for d_, tn in term_nodes.items()}
            _apply_rule_minimums(gas, rows, paths, sec_of_node, sizing, beds, list(SZ.TUBE_MM), None, g_out)
            g_out["diameter_basis"] = "engineer's rules only (no pressure table for this gas)"
        for r in rows:
            r.pop("_end", None); r.pop("_start", None)
        g_out["unconnected"] = sorted(set(d_ for z in plan["zones"] for d_ in z["demands"] if gas in dem[d_].gases) - set(term_nodes))
        out["gases"][gas] = g_out
    return out


def _lbl(n):
    if n == ("SRC",):
        return "SOURCE"
    return f"{n[0]}:{n[1][0]:.2f},{n[1][1]:.2f}"


def _count(ds, dem):
    """Counting units for a set of demands: room-basis demands count once per room; duplicates marked
    'not counted' are skipped."""
    seen = set(); n = 0
    for d_ in ds:
        x = dem[d_]
        if "not counted" in x.counting_basis:
            continue
        # theatres count once per room whatever the number of pendants in it (approved rule: n = theatres)
        key = ((x.floor, x.region, "room") if (x.counting_basis == "room" and x.department == "ldr")
               or (x.department == "theatre" and x.region) else d_)
        if key in seen:
            continue
        seen.add(key); n += 1
    return n


def _path_rows(T, rows_by_end, node):
    rows = []
    while node in rows_by_end:
        r = rows_by_end[node]
        rows.append(r)
        node = r["_start"]
    return rows


def _apply_rule_minimums(gas, rows, paths, sec_of_node, sizing, beds, sizes, base_min, g_out):
    """Start every section at the engineer's minimum for its situation (rules.sizing), or at ``base_min`` (the
    approved minimum) when his book says nothing about the gas; then never narrower toward the source."""
    from ..rules import sizing as SZ
    longest = {}
    for d_, p in paths.items():
        L = sum(r["design_m"] for r in p)
        for r in p:
            longest[id(r)] = max(longest.get(id(r), 0.0), L)
    most = max((len(r["demands"]) for r in rows), default=0)
    used = defaultdict(int)
    for r in rows:
        ctx = {"departments": set(r.get("departments") or ()), "tail": r.get("terminal") is not None,
               "main": most > 0 and len(r["demands"]) == most, "units": r.get("n", 0), "theatres": r.get("theatres", 0),
               "tail_length_m": r["design_m"] if r.get("terminal") is not None else None,
               "path_length_m": longest.get(id(r), 0.0), "hospital_beds": beds}
        mm, rid = SZ.minimum_for(gas, ctx, sizing)
        if mm is None:
            mm, rid = base_min, None
        fit = [s_ for s_ in sizes if s_ >= mm]
        if not fit:
            g_out.setdefault("sizing_failures", []).append(f"{r['id']}: rule {rid} asks for {mm} mm, above the largest table diameter {sizes[-1]}")
        r["diameter_mm"] = fit[0] if fit else sizes[-1]
        r["min_mm"], r["min_rule"] = mm, rid
        if rid:
            used[rid] += 1
        for mx, rid2 in SZ.expected_max(gas, ctx, sizing):
            r["expected_max_mm"], r["expected_max_rule"] = mx, rid2
    depth = {}

    def dep(r):
        k = 0; node = r["_start"]
        while node in sec_of_node:
            k += 1; node = sec_of_node[node]["_start"]
        return k
    for r in sorted(rows, key=lambda r: (-dep(r), r["id"])):       # deepest first: a parent is never narrower than a child
        up = sec_of_node.get(r["_start"])
        if up is not None and up["diameter_mm"] < r["diameter_mm"]:
            up["diameter_mm"] = r["diameter_mm"]
    g_out["rule_minimums"] = dict(sorted(used.items()))


def _size(gas, T, rows, sec_of_node, term_nodes, project, g_out, root, sizing=None, beds=0):
    from ..rules import sizing as SZ
    sizing = sizing or SZ.rules_of(None)
    system = PR.system_of(gas, project)
    table = PR._table(system, project)
    sizes = [int(x) for x in table["diameters_mm"]]
    dmin = AP.minimum_diameter(gas)
    lim = project["path_loss_limits"].get(gas, {})
    g_out["limit"], g_out["unit"] = lim.get("value"), lim.get("unit")
    paths = {d_: _path_rows(T, sec_of_node, tn) for d_, tn in term_nodes.items()}
    _apply_rule_minimums(gas, rows, paths, sec_of_node, sizing, beds, sizes, dmin, g_out)
    children = defaultdict(list)
    for r in rows:
        if r["_start"] in sec_of_node:
            children[id(sec_of_node[r["_start"]])].append(r)

    def drop(r):
        if r["flow_lpm"] <= 0 or r["design_m"] <= 0:
            return 0.0, True
        res = PR.segment_drop(system, r["diameter_mm"], r["design_m"], r["flow_lpm"], project=project)
        return (res["drop"] if res["ok"] else math.inf), res["ok"]

    for _ in range(4000):
        for r in rows:
            r["drop"], r["table_ok"] = drop(r)
        totals = {d_: sum(r["drop"] for r in p) for d_, p in paths.items()}
        worst = max(totals.items(), key=lambda kv: (kv[1], kv[0])) if totals else None
        bad = [r for r in rows if not r["table_ok"]]
        # engine 4.0: the section to enlarge is chosen among those that can still grow (a section already at the
        # largest table diameter cannot help); the order among them is unchanged. Stop only when none can grow.
        can_grow = lambda r: r["diameter_mm"] < sizes[-1]
        target, stuck = None, None
        if bad:
            cand = [r for r in bad if can_grow(r)]
            if cand:
                target = max(cand, key=lambda r: (r["flow_lpm"], r["id"]))
            else:
                stuck = max(bad, key=lambda r: (r["flow_lpm"], r["id"]))
        elif worst and lim.get("value") is not None and worst[1] > lim["value"]:
            steep = lambda r: (r["drop"] / max(r["design_m"], 1e-9), r["id"])
            cand = [r for r in paths[worst[0]] if can_grow(r)]
            if cand:
                target = max(cand, key=steep)
            else:
                stuck = max(paths[worst[0]], key=steep)
        if stuck is not None:
            g_out.setdefault("sizing_failures", []).append(f"{stuck['id']}: largest table diameter still insufficient "
                                                           f"(every section that could help is at {sizes[-1]} mm)")
            break
        if target is None:
            break
        bigger = [s for s in sizes if s > target["diameter_mm"]]
        target["diameter_mm"] = bigger[0]
        # never narrower toward the source: propagate up the chain
        node = target["_start"]
        dmin_up = target["diameter_mm"]
        while node in sec_of_node:
            up = sec_of_node[node]
            if up["diameter_mm"] < dmin_up:
                up["diameter_mm"] = dmin_up
            dmin_up = up["diameter_mm"]
            node = up["_start"]
    for r in rows:
        r["drop"] = None if r["drop"] == math.inf else round(r["drop"], 4)
    for d_, p in sorted(paths.items()):
        tot = sum((r["drop"] or 0) for r in p) if all(r["drop"] is not None for r in p) else None
        g_out["terminals"].append({"demand": d_, "rows": [r["id"] for r in reversed(p)], "total": None if tot is None else round(tot, 4),
                                   "length_m": round(sum(r["design_m"] for r in p), 1),
                                   "within_limit": None if tot is None or lim.get("value") is None else tot <= lim["value"] + 1e-9})
    if g_out["terminals"]:
        idx = max(g_out["terminals"], key=lambda t: (t["length_m"], t["total"] or 0, t["demand"]))
        g_out["index_path"] = idx
        g_out["worst_path"] = max(g_out["terminals"], key=lambda t: ((t["total"] or 0), t["demand"]))
