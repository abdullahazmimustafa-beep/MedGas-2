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

SUPPORTS_NULLABLE_FLOW = True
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
    order = sorted(net.risers, key=lambda fid: (lvl(fid), fid))
    # v2.1: floors crossed = difference of RANK among the plan floors (a title level such as ROOF = 99 is an order
    # marker, not a storey count)
    ranked = sorted([k for k, v in floors.items() if not (v.auxiliary is True or v.auxiliary == "True")], key=lambda fid: (lvl(fid), fid))
    rank = {k: i for i, k in enumerate(ranked)}
    for gas in gases:
        T = nx.DiGraph()
        # Use the physical source as the unique root. A virtual edge to a lower floor
        # would bypass both the source feed and the vertical leg when supplying downwards.
        from ..export.engineer_style import tail_length
        tail = {fid: tail_length(net.risers[fid]) * f for fid in order}
        riser = {fid: (fid, _node(net.risers[fid]["xy"])) for fid in order}
        froot = {fid: node[1] for fid, node in riser.items()}
        source_floor = net.floors.get(src_floor, {})
        source_xy = (getattr(net, "source", None) or {}).get("cell_xy") or source_floor.get("root")
        if source_xy is not None:
            froot[src_floor] = _node(source_xy)
        source_failed = any(e.get("what") in ("source", "source-riser") for e in source_floor.get("failures", []))
        root = (src_floor, froot[src_floor]) if src_floor in froot and not source_failed else ("SRC",)
        T.add_node(root)
        if src_floor in order:
            pos = order.index(src_floor)
            for direction in (order[pos + 1:], reversed(order[:pos])):
                prev = src_floor
                for fid in direction:
                    if fid not in rank or prev not in rank:
                        out["issues"].append(f"{gas}: cannot determine floor crossing from {prev} to {fid}")
                        break
                    crossed = abs(rank[fid] - rank[prev])
                    T.add_edge(riser[prev], riser[fid], kind="riser", floor=fid,
                               drawn=tail[prev] + tail[fid], crossed=crossed, level="riser")
                    prev = fid
        term_nodes = {}
        for fid, fn in sorted(net.floors.items()):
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
            tree = nx.bfs_tree(G, rn, sort_neighbors=sorted)
            for a, b in tree.edges:
                dd = G.edges[a, b]
                T.add_edge((fid, a), (fid, b), kind="pipe", floor=fid, drawn=math.dist(a, b) * f, crossed=0, level=dd["level"], zone=dd["zone"],
                           **({"route": dd["route"]} if dd.get("route") else {}))
            for e in fn["edges"]:
                if e["level"] == "terminal" and gas in e["gases"]:
                    term_nodes[e["demand"]] = (fid, _node(e["pts"][-1]))
        # A terminal marker on a disconnected component is not a source-fed outlet.
        expected = {d for z in plan["zones"] for d in z["demands"] if gas in dem[d].gases}
        reached = nx.descendants(T, root)
        term_nodes = {d: n for d, n in sorted(term_nodes.items()) if n in reached and d in expected}
        unconnected = sorted(expected - term_nodes.keys())
        if unconnected:
            out["issues"].append(f"{gas}: no source path for " + ", ".join(unconnected))
        at_node = defaultdict(list)
        for d, n in term_nodes.items():
            at_node[n].append(d)
        below = {}
        for n in reversed(list(nx.topological_sort(T))):
            below[n] = set(at_node.get(n, ()))
            for child in T.successors(n):
                below[n].update(below[child])
        # Drop dead stubs before finding branch points. A valve or riser, even when
        # degree two, separates the pressure-table lookups on either side.
        T.remove_nodes_from([n for n in T if n != root and not below[n]])
        # Q15/Q16 add the vertical length only at the terminal. Where another
        # run continues along the ceiling, give the outlet its own vertical leg.
        # This also separates coincident terminal symbols with different drops.
        for n, ids in list(at_node.items()):
            if not T.out_degree(n) and len(ids) == 1:
                continue
            del at_node[n]
            for d in ids:
                leaf = (*n, d)
                T.add_edge(n, leaf, kind="drop", level="terminal", floor=n[0], drawn=0.0, crossed=0)
                below[leaf] = {d}
                at_node[leaf] = [d]
                term_nodes[d] = leaf
        boundaries = {root, *riser.values(), *at_node}
        for z in plan["zones"]:
            xy = z.get("avsu_cell_xy") or z.get("avsu_xy")
            if xy is not None and gas in z["gases"]:
                boundaries.add((z["floor"], _node(xy)))

        def is_break(n):
            return n in boundaries or T.out_degree(n) != 1

        rows = []
        starts = [root] + [n for n in T.nodes if n != root and is_break(n)]
        sec_of_node = {}
        for s0 in sorted(starts, key=str):
            for c in sorted(T.successors(s0), key=str):
                chain = [s0, c]
                while not is_break(chain[-1]):
                    chain.append(next(iter(T.successors(chain[-1]))))
                data = [T.edges[a, b] for a, b in zip(chain, chain[1:])]
                drawn = math.fsum(x["drawn"] for x in data)
                crossed = sum(x["crossed"] for x in data)
                lvls = [x["level"] for x in data]
                end = chain[-1]
                ds = sorted(below[end])
                term = at_node[end][0] if end in at_node else None
                rows.append({"id": f"{gas}-S{len(rows) + 1:03d}", "from": "SOURCE" if s0 == root else _lbl(s0), "to": _lbl(end), "floor": data[-1]["floor"],
                             "level": "riser" if "riser" in lvls else max(lvls, key=["terminal", "room", "zone", "backbone"].index),
                             "drawn_m": drawn, "floors_crossed": crossed, "terminal": term, "demands": ds,
                             "_end": end, "_start": s0,
                             "_segments": [(a[0], a[1], b[1]) for a, b in zip(chain, chain[1:])
                                           if T.edges[a, b]["kind"] == "pipe"]})
                rts = [x["route"] for x in data if x.get("route")]    # 5.2: the least certain route level of the section
                if rts:
                    rows[-1]["route"] = max(rts, key=["strict", "edited", "room", "wall", "direct"].index)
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
                except KeyError as e:
                    q = None
                    out["issues"].append(f"{gas} {r['id']} {z}: {e}")
                parts.append((z, dep, n, q))
            r["zones"] = [p[0] for p in parts]
            r["departments"] = sorted({p[1] for p in parts if p[1]})
            r["theatres"] = sum(p[2] for p in parts if p[1] == "theatre")
            r["n"] = sum(p[2] for p in parts)
            unknown = [p for p in parts if p[3] is None]
            r["flow_known_lpm"] = round(math.fsum(p[3] for p in parts if p[3] is not None), 2)
            r["flow_lpm"] = None if unknown else r["flow_known_lpm"]
            r["flow_state"] = "unknown" if unknown else "calculated"
            if unknown:
                r["flow_basis"] = "UNKNOWN: no approved formula for " + ", ".join(
                    f"{z} ({dep}, {gas}, n={n})" for z, dep, n, _ in unknown)
            elif len(parts) == 1:
                r["flow_basis"] = f"{parts[0][1]} formula, n={parts[0][2]}"
            else:
                r["flow_basis"] = "sum of zone flows: " + " + ".join(
                    f"{z}({dep},n={n})={q:g}" for z, dep, n, q in parts)
            terminal = dem.get(r["terminal"])
            unit = (getattr(terminal, "unit_kind", None) or UNIT_KIND.get(terminal.position_type)) if terminal else None
            if unit not in ("bedhead", "wall_outlet", "pendant"):
                unit = None
            r["unit_kind"] = unit
            if r["terminal"] and unit is None:
                r["length_basis"] = "lower bound: terminal type unknown or conflicting, vertical drop excluded"
                out["issues"].append(f"{gas} {r['id']}: {r['length_basis']}")
            r["design_m"] = AP.design_length(r["drawn_m"], floors_crossed=r["floors_crossed"], unit=unit)
        # A section never carries less design flow than a section it feeds (physical consistency). Needed where a
        # diversity formula is not monotonic in n (e.g. the approved SA7 rule gives 875 L/min at n=4, 700 at n=5).
        by_start = defaultdict(list)
        for r in rows:
            by_start[r["_start"]].append(r)
        for r in sorted(rows, key=lambda r: -len(nx.ancestors(T, r["_end"]))):
            kids = by_start.get(r["_end"], [])
            mx = max((k["flow_lpm"] for k in kids if k["flow_lpm"] is not None), default=0)
            if r["flow_lpm"] is not None and mx > r["flow_lpm"]:
                r["flow_basis"] += f"; raised to {mx:g} L/min = largest downstream section (formula gave {r['flow_lpm']:g})"
                r["flow_lpm"] = mx
                out["issues"].append(f"{gas} {r['id']}: diversity formula not monotonic in n; section flow raised to the downstream maximum")
        g_out = {"rows": rows, "terminals": [], "limit": None, "unit": None, "pressure": gas not in NO_PRESSURE}
        g_out["unconnected"] = unconnected
        g_out["source_provisional"] = bool(plan["source"].get("provisional"))
        beds = out["hospital_beds"]["value"]
        if gas not in NO_PRESSURE:
            _size(gas, T, rows, sec_of_node, term_nodes, project, g_out, root, sizing, beds)
            out["issues"].extend(f"{gas}: {msg}" for msg in g_out.get("sizing_failures", []))
            out["issues"].extend(f"{gas} {r['id']}: {warning}" for r in rows for warning in r["table_warnings"])
        elif sizing["start"].get(gas):
            # no pressure table for this gas (AGSS): the engineer's rules alone give the diameters
            paths = {d_: _path_rows(T, sec_of_node, tn) for d_, tn in term_nodes.items()}
            _apply_rule_minimums(gas, rows, paths, sec_of_node, sizing, beds, list(SZ.TUBE_MM), None, g_out)
            g_out["diameter_basis"] = "engineer's rules only (no pressure table for this gas)"
        for r in rows:
            r.pop("_end", None); r.pop("_start", None)
        out["gases"][gas] = g_out
    return out


def _lbl(n):
    if n == ("SRC",):
        return "SOURCE"
    suffix = f" outlet {n[2]}" if len(n) == 3 else ""
    return f"{n[0]}:{n[1][0]:.2f},{n[1][1]:.2f}{suffix}"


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
    # A section that cannot be evaluated must not turn into a zero-loss link.
    # Invalid lengths cannot be repaired by upsizing. Flow outside the current
    # column, in contrast, can often be served by the next diameter.
    def evaluate(r):
        r["table_warnings"] = []
        r["table_error"] = None
        if r["flow_lpm"] is None:
            return None, None
        if r["flow_lpm"] == 0 or r["design_m"] == 0:
            return 0.0, True
        try:
            res = PR.segment_drop(system, r["diameter_mm"], r["design_m"], r["flow_lpm"], project=project)
        except (KeyError, ValueError) as exc:
            r["table_error"] = str(exc)
            return None, False
        r["table_warnings"] = list(res.get("warnings") or [])
        return res["drop"] if res["ok"] else None, res["ok"]

    limit = g_out["limit"]
    # Each pass increases at least one diameter strictly, up to the finite
    # table maximum. An impossible path does not stop other branches sizing.
    dirty = list(rows)
    failures = {}
    while dirty:
        for r in dirty:
            r["drop_exact"], r["table_ok"] = evaluate(r)
        dirty = []
        growable = [r for r in rows if r["table_ok"] is False and not r["table_error"]
                    and r["diameter_mm"] < sizes[-1]]
        target = max(growable, key=lambda r: (r["flow_lpm"], r["id"]), default=None)
        if target is None and limit is not None:
            worst = None
            for d, path in paths.items():
                if not path or any(r["drop_exact"] is None for r in path):
                    continue
                total = math.fsum(r["drop_exact"] for r in path)
                if total <= limit + 1e-9:
                    continue
                candidates = [r for r in path if r["diameter_mm"] < sizes[-1]]
                if not candidates:
                    failures[d] = f"{d}: largest table diameter still insufficient (all sections at {sizes[-1]} mm)"
                    continue
                if worst is None or (total, d) > worst:
                    worst = (total, d)
                    target = max(candidates, key=lambda r: (r["drop_exact"] / max(r["design_m"], 1e-9), r["id"]))
        if target is None:
            break
        target["diameter_mm"] = next(d for d in sizes if d > target["diameter_mm"])
        dirty.append(target)
        # A parent is never narrower than a child.
        node = target["_start"]
        while node in sec_of_node:
            up = sec_of_node[node]
            if up["diameter_mm"] >= target["diameter_mm"]:
                break
            up["diameter_mm"] = target["diameter_mm"]
            dirty.append(up)
            node = up["_start"]

    for r in rows:
        if r["table_ok"] is False:
            reason = r["table_error"] or f"largest table diameter still insufficient ({sizes[-1]} mm)"
            g_out.setdefault("sizing_failures", []).append(f"{r['id']}: {reason}")
        if r["drop_exact"] is None:
            r["diameter_mm"] = None
        r["drop"] = None if r["drop_exact"] is None else round(r["drop_exact"], 4)
    if failures:
        g_out.setdefault("sizing_failures", []).extend(failures[d] for d in sorted(failures))

    incomplete = set()
    source_reason = "provisional source, plant-to-riser loss not established"
    lower_bound_reasons = {source_reason}
    if g_out.get("unconnected"):
        incomplete.add("No source path for " + ", ".join(g_out["unconnected"]))
    for d, path in sorted(paths.items()):
        reasons = []
        rooted = bool(path) and path[-1]["_start"] == root
        if not rooted:
            reasons.append("no complete path to the source")
        if g_out.get("source_provisional"):
            reasons.append(source_reason)
        if limit is None or g_out["unit"] != table["loss_levels_alt"]["unit"]:
            reasons.append("no matching pressure limit and unit")
        for r in path:
            if r["flow_lpm"] is None:
                reasons.append(f"{r['id']}: unknown flow")
            elif r["drop_exact"] is None:
                reasons.append(f"{r['id']}: " + (r["table_error"] or "no valid pressure-table loss"))
            if r.get("length_basis"):
                reason = f"{r['id']}: {r['length_basis']}"
                reasons.append(reason)
                lower_bound_reasons.add(reason)
            reasons.extend(f"{r['id']}: {msg}" for msg in r["table_warnings"])
        if rooted and not any(r["flow_lpm"] is not None and r["flow_lpm"] > 0 and r["design_m"] > 0 for r in path):
            reasons.append("no positive-length loaded section")
        exact = (math.fsum(r["drop_exact"] for r in path)
                 if rooted and all(r["drop_exact"] is not None for r in path) else None)
        within = None if reasons or exact is None else exact <= limit + 1e-9
        # An omitted supply segment cannot reduce the loss already established
        # on a fully quantified downstream path. Never infer a pass from it.
        if reasons == [source_reason] and exact is not None and exact > limit + 1e-9:
            within = False
        total = None if exact is None else round(exact, 4)
        if within is False and total <= limit:
            total = exact  # Keep a failing value visibly above the limit.
        incomplete.update(reasons)
        g_out["terminals"].append({"demand": d, "rows": [r["id"] for r in reversed(path)],
                                   "total": total, "total_exact": exact,
                                   "length_m": round(math.fsum(r["design_m"] for r in path), 1) if rooted else None,
                                   "within_limit": within, "not_judged_because": reasons})
    if g_out["terminals"]:
        def loss(t):
            return t["total_exact"] if t["total_exact"] is not None else -1
        g_out["index_path"] = max(g_out["terminals"], key=lambda t: (t["length_m"] or 0, loss(t), t["demand"]))
        # Never let an unknown or provisional total hide an established failure.
        g_out["worst_path"] = max(g_out["terminals"], key=lambda t: (t["within_limit"] is False, loss(t), t["demand"]))
    else:
        incomplete.add("no connected terminal path")
    g_out["not_judged_because"] = sorted(incomplete)
    g_out["pressure_state"] = "incomplete" if incomplete else "complete"
    lower_bound_only = (bool(incomplete) and incomplete <= lower_bound_reasons
                        and limit is not None and not g_out.get("sizing_failures")
                        and all(t["total_exact"] is not None and t["total_exact"] <= limit + 1e-9
                                for t in g_out["terminals"]))
    g_out["pressure_scope_only"] = lower_bound_only and incomplete == {source_reason}
    g_out["pressure_lower_bound_only"] = lower_bound_only
