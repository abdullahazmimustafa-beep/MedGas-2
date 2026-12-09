"""Flow, design length, diameters and pressure drop on the network read from the drawing.

Interface: ``calculate(model, networks, answers=None) -> dict`` shaped like the engine's calculation result
(``gases[gas].rows / terminals / index_path / worst_path / limit / unit``) plus, per row, ``written_mm``,
``computed_mm``, ``used_mm``, ``size_source``, ``drop_written``, ``drop_computed``.

Every table, formula and sizing rule is the engine's own, called here, never copied:
* Section = maximal chain of the gas's tree between branch points, terminal units, valve boxes, risers and the source.
  The tree is the shortest pipe path from the source to every node (reader.pipes).
* Flow of a section = sum over the valve-box groups it serves of ``approved_flow(department, gas, n)``, n = the
  counting units of that group downstream for that gas (a theatre counts once per valve box). A section never
  carries less than a section it feeds (the engine's monotonic rule).
* Design length = ``approved.design_length``: drawn x 1.10 + 5 m per floor crossed + the unit drop at a terminal.
* Computed diameters = the engine's ``calc.calculate._size`` on these rows (engineer minimums, then HTM pressure sizing).
* Used diameter = the engineer's answer when given, else the diameter WRITTEN in the drawing when one was read for
  the section, else the computed one, marked ESTIMATED. Pressure drop per row and per terminal path with
  ``pressure.segment_drop`` on the used diameter; the drop on the computed diameters is kept beside it.
* AGSS: flow only, as in the engine.

Kinds of knowledge: lengths, counts and written diameters are READ; flows, design lengths, drops and computed
diameters are CALCULATED; departments and unit types are INFERRED by the reader (or given by the engineer in
``answers``). Unknown is not zero: a group with no department, or a department with no approved formula for the
gas, makes the flow of every section it loads None, and what depends on it None.

``answers`` (all optional): {"departments": {group id: department}, "diameters": {row id: mm},
"hospital_beds": int}.
"""
from __future__ import annotations

from collections import defaultdict

import networkx as nx

from medgas_architect.calc import calculate as EC
from medgas_architect.legacy.medgas import approved as AP
from medgas_architect.legacy.medgas import pressure as PR
from medgas_architect.rules import sizing as SZ
from medgas_architect.rules.book import load_rules

from . import config as C


def _key(node_id):
    """Sort key of a node id 'sheet:index' (numeric, so the order does not depend on string comparison)."""
    a, b = node_id.split(":")
    return (int(a), int(b))


def calculate(model, networks, answers=None, sizing=None):
    """``sizing``: the engineer's starting/minimum diameters as ``rules.sizing.rules_of(book)`` returns them;
    None = the engine's own rule book."""
    answers = answers or {}
    sizing = sizing if sizing is not None else SZ.rules_of(load_rules())
    project = AP.approved_project()
    sheets = {sh["id"]: sh for sh in model["sheets"]}
    groups = {g["id"]: g for g in model["groups"]}
    dep_answers = answers.get("departments") or {}
    dep_of = lambda gid: dep_answers.get(gid, groups[gid]["department"]) if gid in groups else None
    out = {"gases": {}, "issues": [], "unknown_flow_groups": [], "method": [p.strip() for p in __doc__.split("\n\n")[2:4]]}
    if answers.get("hospital_beds"):
        out["hospital_beds"] = {"value": int(answers["hospital_beds"]), "basis": "engineer's answer hospital_beds"}
    else:
        nb = sum(len(g.get("unit_sheet") or {}) for g in model["groups"] if dep_of(g["id"]) != "theatre" and not g.get("repeat_of"))
        out["hospital_beds"] = {"value": nb, "basis": "ESTIMATE: terminal units read outside theatres (answer hospital_beds to fix it)"}
    beds = out["hospital_beds"]["value"]
    unknown = {}                                    # (group, gas) -> reason

    for gas in [g for g in C.GAS_ORDER if g in networks] + sorted(set(networks) - set(C.GAS_ORDER)):
        net = networks[gas]
        pressure = gas not in EC.NO_PRESSURE
        g_out = {"status": "calculated", "rows": [], "terminals": [], "index_path": None, "worst_path": None, "limit": None, "unit": None,
                 "pressure": pressure, "comparison": [], "source_flow_lpm": None, "source_name": net.get("source_name"),
                 "unconnected": sorted(u["unit"] for u in net.get("unconnected", [])),
                 "units_on_network": len(net.get("terminals", [])), "units_entered_at_riser": len(net.get("virtual", []))}
        out["gases"][gas] = g_out
        note = lambda text: out["issues"].append("%s: %s" % (gas, text))
        if net.get("source") is None:
            g_out["status"] = "no_source"
            note("no source read; nothing of this gas is calculated (%d unit(s) listed as unconnected)" % len(g_out["unconnected"]))
            continue
        if not net.get("terminals"):
            g_out["status"] = "no_units"
            note("no terminal unit is connected to the source; nothing of this gas is calculated")
            continue
        source, parent = net["source"], net["parent"]
        edge = {}
        for e in net["edges"]:
            edge[(e["a"], e["b"])] = edge[(e["b"], e["a"])] = e

        # ---- what hangs below every node: (group, counting item, unit, entered at a riser)
        below = defaultdict(set)
        term_node = {}
        for t in sorted(net["terminals"], key=lambda t: t["unit"]):
            term_node[t["unit"]] = t["node"]
        entries = [(t["node"], (t["group"], t["item"], t["unit"], False)) for t in net["terminals"]]
        entries += [(v["node"], (v["group"], v["item"], v["unit"], True)) for v in net.get("virtual", [])]
        for node, entry in entries:
            u = node
            while True:
                below[u].add(entry)
                if u == source:
                    break
                u = parent[u]
        kept = set(below)
        children = defaultdict(list)
        for n in kept:
            if n != source:
                children[parent[n]].append(n)
        for n in children:
            children[n].sort(key=_key)
        terminal_nodes = set(term_node.values())
        virtual_nodes = {v["node"] for v in net.get("virtual", [])}
        kind = lambda a, b: edge[(a, b)]["kind"]

        def is_break(n):
            if n == source or len(children[n]) != 1 or n in terminal_nodes or n in virtual_nodes:
                return True
            return kind(parent[n], n) == "riser" or kind(n, children[n][0]) in ("riser", "box")

        # ---- sections, numbered from the source outwards
        rows, sec_of_node, stack = [], {}, [source]
        T = nx.DiGraph()
        T.add_node(source)
        while stack:
            s0 = stack.pop()
            ends = []
            for c in children[s0]:
                chain = [s0, c]
                while not is_break(chain[-1]):
                    chain.append(children[chain[-1]][0])
                data = [edge[(a, b)] for a, b in zip(chain, chain[1:])]
                end = chain[-1]
                here = sorted(u for u, n in term_node.items() if n == end)
                p = net["nodes"][end]["xy"]
                row = {"id": "%s-S%03d" % (gas, len(rows) + 1),
                       "from": "SOURCE" if s0 == source else _label(net, sheets, s0), "to": _label(net, sheets, end),
                       "from_node": s0, "to_node": end, "to_xy": [p[0], p[1]],
                       "sheet": net["nodes"][end]["sheet"], "floor": sheets.get(net["nodes"][end]["sheet"], {}).get("name"),
                       "level": "riser" if any(x["kind"] == "riser" for x in data) else "pipe",
                       "through_valve_box": any(x["kind"] == "box" for x in data),
                       "drawn_m": round(sum(x["drawn_m"] for x in data), 2), "floors_crossed": sum(x["floors"] for x in data),
                       "length_assumed": any(x.get("assumed") for x in data),
                       "notes": sorted({x["note"] for x in data if x.get("note")}),
                       "terminal": here[0] if here else None, "terminals_here": here,
                       "demands": sorted({e[2] for e in below[end]}), "edges": [x["id"] for x in data],
                       "_start": s0, "_end": end, "_data": data}
                rows.append(row)
                sec_of_node[end] = row
                T.add_edge(s0, end)
                ends.append(end)
            stack.extend(reversed(ends))

        # ---- flows
        for r in rows:
            by_group = defaultdict(set)
            estimated = False
            for gid, item, unit, virtual in below[r["_end"]]:
                by_group[gid].add(item)
                estimated = estimated or virtual
            parts = []
            for gid in sorted(by_group):
                dep, n = dep_of(gid), len(by_group[gid])
                q, why = None, None
                if dep is None:
                    why = "department unknown"
                else:
                    try:
                        q = AP.approved_flow(dep, gas, n)
                    except KeyError as ex:
                        why = str(ex.args[0]) if ex.args else "no approved formula"
                if q is None:
                    unknown.setdefault((gid, gas), why)
                parts.append({"group": gid, "department": dep, "n": n, "flow_lpm": q})
            known = [p["flow_lpm"] for p in parts if p["flow_lpm"] is not None]
            r["groups"] = parts
            r["departments"] = sorted({p["department"] for p in parts if p["department"]})
            r["theatres"] = sum(p["n"] for p in parts if p["department"] == "theatre")
            r["n"] = sum(p["n"] for p in parts)
            r["flow_known_lpm"] = round(sum(known), 2)
            r["flow_lpm"] = round(sum(known), 2) if len(known) == len(parts) else None
            r["flow_state"] = "unknown" if r["flow_lpm"] is None else "estimated" if estimated else "calculated"
            if r["flow_lpm"] is None:
                r["flow_basis"] = "UNKNOWN: " + "; ".join("%s (%s)" % (p["group"], unknown[(p["group"], gas)]) for p in parts if p["flow_lpm"] is None)
            elif len(parts) == 1:
                r["flow_basis"] = "%s formula, n=%d" % (parts[0]["department"], parts[0]["n"])
            else:
                r["flow_basis"] = "sum of group flows: " + " + ".join("%s(%s,n=%d)=%g" % (p["group"], p["department"], p["n"], p["flow_lpm"]) for p in parts)
            if estimated and r["flow_lpm"] is not None:
                r["flow_basis"] += "; includes unit(s) not connected on this gas layer, entered at the riser of their floor (ESTIMATED)"
            unit = groups[next(t["group"] for t in net["terminals"] if t["unit"] == r["terminal"])].get("unit_type") if r["terminal"] else None
            r["unit_kind"] = unit
            r["design_m"] = (AP.design_length(max(r["drawn_m"], 0.0), floors_crossed=r["floors_crossed"], unit=unit)
                             if (r["drawn_m"] > 0 or r["floors_crossed"] or unit) else 0.0)
        # a section never carries less design flow than a section it feeds (the engine's rule; needed where a
        # diversity formula is not monotonic in n)
        by_start = defaultdict(list)
        depth = {}
        for r in rows:                                  # rows are in source-outwards order: a parent comes first
            by_start[r["_start"]].append(r)
            depth[r["id"]] = depth[sec_of_node[r["_start"]]["id"]] + 1 if r["_start"] in sec_of_node else 0
        for r in sorted(rows, key=lambda r: (-depth[r["id"]], r["id"])):
            if r["flow_lpm"] is None:
                continue
            mx = max((k["flow_lpm"] for k in by_start.get(r["_end"], []) if k["flow_lpm"] is not None), default=0)
            if mx > r["flow_lpm"]:
                r["flow_basis"] += "; raised to %g L/min = largest downstream section (formula gave %g)" % (mx, r["flow_lpm"])
                r["flow_lpm"] = mx
                note("%s: diversity formula not monotonic in n; section flow raised to the downstream maximum" % r["id"])

        # ---- computed diameters: the engine's own sizing on these rows
        blind = [r for r in rows if r["flow_lpm"] is None]
        for r in blind:
            r["flow_lpm"] = 0.0                         # only so that the engine's loop can run; undone below
        eng = {"rows": rows, "terminals": [], "limit": None, "unit": None}
        system = None
        try:
            if pressure:
                system = PR.system_of(gas, project)
                EC._size(gas, T, rows, sec_of_node, term_node, project, eng, source, sizing, beds)
            elif sizing["start"].get(gas):
                paths = {u: EC._path_rows(T, sec_of_node, n) for u, n in term_node.items()}
                EC._apply_rule_minimums(gas, rows, paths, sec_of_node, sizing, beds, list(SZ.TUBE_MM), None, eng)
                g_out["diameter_basis"] = "engineer's rules only (no pressure table for this gas)"
        except KeyError as ex:
            pressure = g_out["pressure"] = False
            note("no pressure table or limit for this gas in the engine (%s); flows only" % (ex.args[0] if ex.args else ex))
        for r in blind:
            r["flow_lpm"] = None
        partial = bool(blind)
        for k in ("limit", "unit", "sizing_failures", "rule_minimums"):
            if k in eng:
                g_out[k] = eng[k]
        g_out["terminals_computed"] = None if partial else eng.get("terminals", [])
        g_out["computed_state"] = "lower_bound" if partial else "calculated"
        if partial:
            note("%d section(s) have an unknown flow: computed diameters and drops of this gas are lower bounds or unknown until the flow is known" % len(blind))

        # ---- written, computed and used diameters; drops
        def drop_of(r, mm):
            """(drop or None, table could serve it)."""
            if not pressure or mm is None or r["flow_lpm"] is None:
                return None, None
            if r["flow_lpm"] <= 0 or r["design_m"] <= 0:
                return 0.0, True
            try:
                res = PR.segment_drop(system, mm, r["design_m"], r["flow_lpm"], project=project)
            except (KeyError, ValueError):              # not a tube of this table, or a length off the table
                return None, False
            return (round(res["drop"], 4), True) if res["ok"] else (None, False)

        engineer = answers.get("diameters") or {}
        for r in rows:
            data = r.pop("_data")
            r["min_mm"], r["min_rule"] = r.get("min_mm"), r.get("min_rule")
            computed = r.pop("diameter_mm", None)
            r.pop("table_ok", None)
            drop_c = r.pop("drop", None)
            r["computed_mm"] = None if r["flow_lpm"] is None else computed
            r["computed_state"] = "unknown" if r["flow_lpm"] is None else g_out["computed_state"]
            r["drop_computed"] = None if (r["flow_lpm"] is None or not pressure) else drop_c
            reads = sorted({x["written_mm"] for x in data if x["label_state"] == "read" and x["written_mm"] is not None})
            if len(reads) == 1:
                r["written_mm"], r["label_state"] = reads[0], "read"
            elif len(reads) > 1:
                r["written_mm"], r["label_state"] = None, "ambiguous"
                note("%s: the section carries different written diameters (%s mm); none is used" % (r["id"], ", ".join(str(v) for v in reads)))
            else:
                r["written_mm"], r["label_state"] = None, "ambiguous" if any(x["label_state"] == "ambiguous" for x in data) else "none"
            r["drop_written"], ok_w = drop_of(r, r["written_mm"])
            if r["id"] in engineer:
                r["used_mm"], r["size_source"] = int(engineer[r["id"]]), "engineer"
            elif r["written_mm"] is not None:
                r["used_mm"], r["size_source"] = r["written_mm"], "written"
            elif r["computed_mm"] is not None:
                r["used_mm"], r["size_source"] = r["computed_mm"], "estimated"
            else:
                r["used_mm"], r["size_source"] = None, "unknown"
            r["drop"], r["table_ok"] = drop_of(r, r["used_mm"])
            r["diameter_mm"] = r["used_mm"]
            if pressure and r["table_ok"] is False:
                note("%s: the %s diameter %d mm cannot carry %g L/min over %g m in the %s pressure table (or is not a tube of it); "
                     "kept as %s, its drop is unknown, not replaced by the computed %s mm"
                     % (r["id"], "written" if r["size_source"] == "written" else r["size_source"], r["used_mm"], r["flow_lpm"], r["design_m"], system,
                        r["size_source"], r["computed_mm"]))
            if r["written_mm"] is not None and r["computed_mm"] is not None and r["written_mm"] != r["computed_mm"]:
                g_out["comparison"].append({"row": r["id"], "written_mm": r["written_mm"], "computed_mm": r["computed_mm"],
                                            "difference_mm": r["written_mm"] - r["computed_mm"],
                                            "kind": "written_smaller" if r["written_mm"] < r["computed_mm"] else "written_larger",
                                            "computed_state": r["computed_state"]})
        for r in rows:                                  # a written diameter that narrows toward the source is listed
            up = sec_of_node.get(r["_start"])
            if up is not None and r["written_mm"] and up["written_mm"] and up["written_mm"] < r["written_mm"]:
                note("%s: written %d mm is narrower than %d mm written downstream on %s" % (up["id"], up["written_mm"], r["written_mm"], r["id"]))

        # ---- terminal paths on the used diameters
        lim = g_out["limit"]
        if pressure:
            for unit in sorted(term_node):
                p = EC._path_rows(T, sec_of_node, term_node[unit])
                tot = round(sum(r["drop"] for r in p), 4) if all(r["drop"] is not None for r in p) else None
                tot_c = round(sum(r["drop_computed"] for r in p), 4) if all(r["drop_computed"] is not None for r in p) else None
                g_out["terminals"].append({"demand": unit, "rows": [r["id"] for r in reversed(p)], "total": tot, "total_computed": tot_c,
                                           "length_m": round(sum(r["design_m"] for r in p), 1),
                                           "estimated_sizes": sum(1 for r in p if r["size_source"] == "estimated"),
                                           "within_limit": None if tot is None or lim is None else tot <= lim + 1e-9,
                                           "within_limit_computed": None if tot_c is None or lim is None else tot_c <= lim + 1e-9})
            if g_out["terminals"]:
                g_out["index_path"] = max(g_out["terminals"], key=lambda t: (t["length_m"], t["total"] or 0, t["demand"]))
                g_out["worst_path"] = max(g_out["terminals"], key=lambda t: ((t["total"] or 0), t["demand"]))
        first = by_start.get(source, [])
        g_out["source_flow_lpm"] = round(sum(r["flow_lpm"] for r in first), 2) if first and all(r["flow_lpm"] is not None for r in first) else None
        if len(first) > 1:
            note("%d sections leave the source; the source flow is their sum" % len(first))

        # ---- pipe reached from the source that is in no section (dead ends without a read unit, loop closures)
        in_rows = {eid for r in rows for eid in r["edges"]}
        rest = [e for e in net["edges"] if e.get("reached") and e["id"] not in in_rows and e["kind"] in ("pipe", "assumed")]
        g_out["not_in_sections"] = {"edges": len(rest), "length_m": round(sum(e["drawn_m"] for e in rest), 2)}
        if rest:
            note("%.1f m of pipe connected to the source is in no section: it ends at no read unit or closes a loop (%d drawn pieces)"
                 % (g_out["not_in_sections"]["length_m"], len(rest)))
        for r in rows:
            r.pop("_start"); r.pop("_end")
        g_out["rows"] = rows
        # counts of the group table against what stands on the network
        on_net = defaultdict(set)
        for gid, item, unit, virtual in below[source]:
            on_net[gid].add(item)
        for gid in sorted(g for g in groups if groups[g]["units"].get(gas)):
            want, got = groups[gid]["units"][gas], len(on_net.get(gid, ()))
            if want != got:
                note("group %s: the reader counts %d unit(s) for this gas, %d stand on the network; section flows use what is on the network" % (gid, want, got))

    for (gid, gas), why in sorted(unknown.items()):
        out["unknown_flow_groups"].append({"group": gid, "gas": gas, "reason": why})
        out["issues"].append("%s: flow of group %s is UNKNOWN (%s); every section it loads has no flow value, not zero"
                             % (gas, gid, "its department was not read; the engineer decides" if why == "department unknown" else why))
    out["groups"] = [{"id": g["id"], "floor": g.get("floor"), "department": dep_of(g["id"]),
                      "department_state": "engineer" if g["id"] in dep_answers else g.get("department_state", "inferred"),
                      "unit_type": g.get("unit_type"), "units": dict(g["units"])} for g in model["groups"]]
    return out


def _label(net, sheets, node):
    n = net["nodes"][node]
    return "%s:%.2f,%.2f" % (sheets.get(n["sheet"], {}).get("name", n["sheet"]), n["xy"][0], n["xy"][1])
