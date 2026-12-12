"""Flow, design length, diameters and pressure drop on the network read from the drawing.

Interface: ``calculate(model, networks, answers=None) -> dict`` shaped like the engine's calculation result
(``gases[gas].rows / terminals / index_path / worst_path / limit / unit``) plus, per row, ``written_mm``,
``computed_mm``, ``used_mm``, ``size_source``, ``drop_written``, ``drop_computed``.

Every table, formula and sizing rule is the engine's own, called here, never copied:
* Section = maximal chain of the gas's tree between branch points, terminal units, valve boxes, risers, the source and
  changes of written diameter (not changes of layer name).
  The tree is the shortest pipe path from the source to every node (reader.pipes).
* Flow of a section = sum over the valve-box groups it serves of ``approved_flow(department, gas, n)``, n = the
  counting units of that group downstream for that gas (a theatre counts once per valve box). A section never
  carries less than a section it feeds (the engine's monotonic rule).
* Design length = ``approved.design_length``: drawn x 1.10 + 5 m per floor crossed + the unit drop at a terminal.
* Computed diameters = the engine's ``calc.calculate._size`` on these rows (engineer minimums, then HTM pressure sizing).
* Used diameter = the engineer's answer when given, else the diameter WRITTEN in the drawing (layer name first, size
  text fallback) when one was read for the section, else the computed one, marked ESTIMATED; an estimated diameter
  is never smaller than the largest diameter written downstream of it. Pressure drop per row and per terminal path
  with ``pressure.segment_drop`` on the used diameter; the drop on the computed diameters is kept beside it.
* AGSS: flow only, as in the engine.
* Verdict: a path is judged against its limit only when every part of it was read (no inferred riser) and nothing
  of its gas is excluded (no unit off the network, no isolated pipe, no blocked lines, no unknown flow); otherwise
  "not judged", with the reasons. The result carries ``status`` COMPLETE or INCOMPLETE with what was left out.
* Group and floor flows (approved_flow of each valve-box group, summed per floor) are given even when a gas has no
  proven source or is blocked: they do not depend on the pipes.

Kinds of knowledge: lengths, counts and written diameters are READ; flows, design lengths, drops and computed
diameters are CALCULATED; departments and unit types are INFERRED by the reader (or given by the engineer in
``answers``). Unknown is not zero: a group with no department, or a department with no approved formula for the
gas, makes the flow of every section it loads None, and what depends on it None.

``answers`` (all optional): {"departments": {group id: department}, "diameters": {row id: mm},
"hospital_beds": int}.
"""
from __future__ import annotations

import math
from collections import defaultdict

import networkx as nx

from medgas_architect.calc import calculate as EC
from medgas_architect.legacy.medgas import approved as AP
from medgas_architect.legacy.medgas import pressure as PR
from medgas_architect.rules import sizing as SZ
from medgas_architect.rules.book import load_rules

from . import config as C


SOURCE_FLOW_BUILDING = "building total (no source in the drawing)"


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
    out = {"gases": {}, "issues": [], "unknown_flow_groups": [], "method": [p.strip() for p in __doc__.split("\n\n")[2:4]],
           "excluded": [], "not_judged": [], "questions": [], "notes": []}
    if answers.get("hospital_beds") is not None:
        if type(answers["hospital_beds"]) is not int or answers["hospital_beds"] <= 0:
            raise ValueError("hospital_beds must be a positive integer or omitted")
        out["hospital_beds"] = {"value": int(answers["hospital_beds"]), "basis": "engineer's answer hospital_beds"}
    else:
        nb = sum(len(g.get("unit_sheet") or {}) for g in model["groups"] if dep_of(g["id"]) != "theatre" and not g.get("repeat_of"))
        out["hospital_beds"] = {"value": nb, "basis": "ESTIMATE: terminal units read outside theatres (answer hospital_beds to fix it)"}
    beds = out["hospital_beds"]["value"]
    _symbol_exclusions(out, model, answers)
    _model_exclusions(out, model)
    said = defaultdict(list)                        # units the engineer declared at open pipe ends: said, never silent
    for h, d in sorted((model.get("declared_units") or {}).items()):
        for gas in d["gases"]:
            said[(gas, d["unit_type"])].append(h)
    for (gas, utype), hs in sorted(said.items()):
        out["notes"].append({"kind": "unit_declared_by_engineer", "gas": gas, "units": len(hs), "unit_type": utype, "provenance": "engineer", "unit_ids": hs,
                             "text": "%d open %s pipe end(s) are units without a symbol by the engineer's answer (%s)" % (len(hs), gas, utype)})
    unknown = {}                                    # (group, gas) -> reason

    for gas in [g for g in C.GAS_ORDER if g in networks] + sorted(set(networks) - set(C.GAS_ORDER)):
        net = networks[gas]
        pressure = gas not in EC.NO_PRESSURE
        g_out = {"status": "calculated", "rows": [], "terminals": [], "index_path": None, "worst_path": None, "limit": None, "unit": None,
                 "pressure": pressure, "comparison": [], "source_flow_lpm": None, "source_name": net.get("source_name"),
                 "unconnected": sorted(u["unit"] for u in net.get("unconnected", [])),
                 # counted as the flow counts them (a theatre counts per valve box: several pendants are one item), so the
                 # number never exceeds the units counted; the symbols themselves are given beside it
                 "units_on_network": len({(t["group"], t["item"]) for t in net.get("terminals", [])}),
                 "unit_symbols_on_network": len(net.get("terminals", [])), "source_candidates": net.get("source_candidates", []),
                 "blocked_by": list(net.get("blocked", [])), "source_flow_partial": None, "excluded_flow_lpm": None}
        out["gases"][gas] = g_out
        note = lambda text: out["issues"].append("%s: %s" % (gas, text))
        _exclusions(out, gas, net, model)
        if net.get("blocked"):
            g_out["status"] = "blocked"
            note("BLOCKED by %s: nothing along the pipes is calculated until the engineer answers; group and floor flows are given" % ", ".join(net["blocked"]))
            _not_calculated(out, g_out, gas, "the gas is blocked by an unanswered conflict (%s)" % ", ".join(net["blocked"]), model)
            continue
        if net.get("source") is None and net.get("source_outside"):
            g_out["status"] = "source_not_in_drawing"
            why = "the source is not in this drawing (engineer's answer): flows are given, no pressure drop is calculated"
            note(why)
            out["excluded"].append({"kind": "source_not_in_drawing", "gas": gas, "units": 0, "metres": 0.0, "reason": why})
            _not_calculated(out, g_out, gas, why, model)
            continue
        if net.get("source") is None:
            g_out["status"] = "no_source"
            note("no source proven; nothing along the pipes is calculated (%d unit(s) listed as not on the network, %d source candidate(s) listed); group and floor flows are given"
                 % (len(g_out["unconnected"]), len(g_out["source_candidates"])))
            _not_calculated(out, g_out, gas, "no source proven: no pipe end touches a plant symbol", model)
            continue
        if not net.get("terminals"):
            g_out["status"] = "no_units"
            note("no terminal unit is connected to the source; nothing of this gas is calculated")
            _not_calculated(out, g_out, gas, "no terminal unit is connected to the source", model)
            # its pipe is all pipe in no section: listed with its metres and its open ends (an open end is not a unit)
            rest = [e for e in net["edges"] if e.get("reached") and e["kind"] in ("pipe", "assumed")]
            deg = defaultdict(int)
            for e in net["edges"]:
                deg[e["a"]] += 1
                deg[e["b"]] += 1
            ends = sorted((n for n in {x for e in rest for x in (e["a"], e["b"])} if deg[n] == 1 and n != net["source"]), key=_key)
            g_out["not_in_sections"] = {"edges": len(rest), "length_m": round(sum(e["drawn_m"] for e in rest), 2)}
            if rest:
                out["excluded"].append({"kind": "pipe_in_no_section", "gas": gas, "units": 0, "metres": g_out["not_in_sections"]["length_m"],
                                        "reason": "pipe connected to the source that ends at no read unit (%d open end(s))" % len(ends),
                                        "places": [{"sheet": net["nodes"][n]["sheet"], "at": net["nodes"][n]["xy"]} for n in ends]})
            continue
        source, parent = net["source"], net["parent"]
        edge = {}
        for e in net["edges"]:
            edge[(e["a"], e["b"])] = edge[(e["b"], e["a"])] = e

        # ---- what hangs below every node: (group, counting item, unit, entered at a riser)
        below = defaultdict(set)
        term_node = {}
        terminal_types = {}
        for t in sorted(net["terminals"], key=lambda t: t["unit"]):
            h = t["unit"]
            term_node[h] = t["node"]
            group = groups[t["group"]]
            if h in model.get("declared_units", {}):
                terminal_types[h] = model["declared_units"][h]["unit_type"]
            else:
                terminal_types[h] = group.get("unit_types", {}).get(h, group.get("unit_type"))
        entries = [(t["node"], (t["group"], t["item"], t["unit"], False)) for t in net["terminals"]]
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
        kind = lambda a, b: edge[(a, b)]["kind"]
        dia = lambda a, b: edge[(a, b)]["written_mm"] if edge[(a, b)]["label_state"] == "read" else None

        def is_break(n):
            if n == source or len(children[n]) != 1 or n in terminal_nodes:
                return True
            if kind(parent[n], n) == "riser" or kind(n, children[n][0]) in ("riser", "box"):
                return True
            # a change of written diameter breaks a section; a change of layer NAME alone does not (the table length
            # column is chosen per section, so splitting a run of one diameter would lower its drop)
            if kind(parent[n], n) != "pipe" or kind(n, children[n][0]) != "pipe":
                return False                                                  # a valve box or line valve passes the diameter on
            return dia(parent[n], n) != dia(n, children[n][0])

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
                       "drawn_m": math.fsum(x["drawn_m"] for x in data), "floors_crossed": sum(x["floors"] for x in data),
                       "provenance": "inferred" if any(x.get("provenance") == "inferred" for x in data) else "read",
                       "ambiguous_size_text": any(x.get("ambiguous_size_text", False) for x in data),
                       "layers": sorted({x["layer"] for x in data if x.get("layer")}),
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
            kinds = {terminal_types[h] for h in r["terminals_here"]}
            unit = next(iter(kinds)) if len(kinds) == 1 else None
            if kinds and unit not in C.DECLARED_UNIT_TYPES:
                unit = None
                r["length_basis"] = "lower bound: terminal type unknown or conflicting, vertical drop excluded"
                note("%s: %s" % (r["id"], r["length_basis"]))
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
        eng = {"rows": rows, "terminals": [], "limit": None, "unit": None}
        system = None
        try:
            if pressure:
                system = PR.system_of(gas, project)
                if blind and not getattr(EC, "SUPPORTS_NULLABLE_FLOW", False):
                    # Legacy engines cannot size a network with unknown flows. Never inject a zero.
                    limit = project["path_loss_limits"].get(gas, {})
                    eng.update(limit=limit.get("value"), unit=limit.get("unit"))
                    note("computed sizing unavailable: this engine cannot handle unknown section flows")
                else:
                    EC._size(gas, T, rows, sec_of_node, term_node, project, eng, source, sizing, beds)
            elif sizing["start"].get(gas):
                paths = {u: EC._path_rows(T, sec_of_node, n) for u, n in term_node.items()}
                EC._apply_rule_minimums(gas, rows, paths, sec_of_node, sizing, beds, list(SZ.TUBE_MM), None, eng)
                g_out["diameter_basis"] = "engineer's rules only (no pressure table for this gas)"
        except KeyError as ex:
            pressure = g_out["pressure"] = False
            note("no pressure table or limit for this gas in the engine (%s); flows only" % (ex.args[0] if ex.args else ex))
        partial = bool(blind) or any(r.get("length_basis") for r in rows)
        for k in ("limit", "unit", "sizing_failures", "rule_minimums"):
            if k in eng:
                g_out[k] = eng[k]
        g_out["terminals_computed"] = None if partial else eng.get("terminals", [])
        g_out["computed_state"] = "lower_bound" if partial else "calculated"
        if partial:
            note("unknown flow or terminal type: computed diameters and drops of this gas are provisional or unknown")

        # ---- written, computed and used diameters; drops
        def drop_of(r, mm):
            """Return unrounded loss, table eligibility and any caveats for this specific diameter."""
            if not pressure or mm is None or r["flow_lpm"] is None:
                return None, None, []
            if r["flow_lpm"] <= 0 or r["design_m"] <= 0:
                return 0.0, True, []
            try:
                res = PR.segment_drop(system, mm, r["design_m"], r["flow_lpm"], project=project)
            except (KeyError, ValueError) as exc:
                return None, False, [str(exc)]
            return res["drop"] if res["ok"] else None, res["ok"], list(res.get("warnings") or [])

        engineer = answers.get("diameters") or {}
        for r in rows:
            data = r.pop("_data")
            r["min_mm"], r["min_rule"] = r.get("min_mm"), r.get("min_rule")
            computed = r.pop("diameter_mm", None)
            r.pop("table_ok", None)
            r.pop("drop", None)
            r.pop("drop_exact", None)
            r["computed_table_error"] = r.pop("table_error", None)
            drop_c, _, r["computed_table_warnings"] = drop_of(r, computed)
            r["drop_computed_exact"] = drop_c
            r["computed_mm"] = None if r["flow_lpm"] is None else computed
            r["computed_state"] = "unknown" if r["flow_lpm"] is None else g_out["computed_state"]
            r["drop_computed"] = round(drop_c, 4) if drop_c is not None else None
            if pressure and computed is None:
                r["computed_state"] = "unknown"
            reads = sorted({x["written_mm"] for x in data if x["label_state"] == "read" and x["written_mm"] is not None})
            froms = sorted({x.get("size_from") for x in data if x["label_state"] == "read" and x.get("size_from")})
            r["size_from"] = None
            if any(x["label_state"] == "conflict" for x in data):
                r["written_mm"], r["label_state"] = None, "conflict"
                out["questions"].append({"kind": "diameter_conflict", "gas": gas, "row": r["id"], "at": r["to_xy"],
                                         "text": "layer diameter and size text disagree; neither is used"})
            elif len(reads) == 1:
                r["written_mm"], r["label_state"], r["size_from"] = reads[0], "read", "/".join(froms)
            elif len(reads) > 1:
                r["written_mm"], r["label_state"] = None, "ambiguous"
                note("%s: the section carries different written diameters (%s mm); none is used" % (r["id"], ", ".join(str(v) for v in reads)))
            else:
                r["written_mm"], r["label_state"] = None, "ambiguous" if any(x["label_state"] == "ambiguous" for x in data) else "none"
            r["drop_written"], _, r["written_table_warnings"] = drop_of(r, r["written_mm"])
            r["drop_written"] = None if r["drop_written"] is None else round(r["drop_written"], 4)
            if r["id"] in engineer:
                r["used_mm"], r["size_source"] = int(engineer[r["id"]]), "engineer"
            elif r["written_mm"] is not None:
                r["used_mm"], r["size_source"] = r["written_mm"], "written"
            elif r["computed_mm"] is not None:
                r["used_mm"], r["size_source"] = r["computed_mm"], "estimated"
            else:
                r["used_mm"], r["size_source"] = None, "unknown"
        # an estimated diameter is never smaller than the largest diameter written (or answered) downstream of it
        kids = defaultdict(list)
        for r in rows:
            kids[r["_start"]].append(r)

        memo = {}
        for r in reversed(rows):                        # rows run source-outwards: children are settled first
            m = 0
            for k in kids.get(r["_end"], []):
                own = k["used_mm"] if k["size_source"] in ("written", "engineer") else 0
                m = max(m, own or 0, memo[k["id"]])
            memo[r["id"]] = m
        max_written_below = lambda r: memo[r["id"]]
        for r in rows:
            if r["size_source"] != "estimated" or r["label_state"] == "conflict":
                continue                                # a section in conflict keeps its computed size: nothing of the conflict is used
            m = max_written_below(r)
            if m and m > r["used_mm"]:
                r["estimated_basis"] = "raised from the computed %d mm to %d mm, the largest diameter written downstream" % (r["used_mm"], m)
                r["used_mm"] = m
        for r in rows:
            r["_drop_raw"], r["table_ok"], r["table_warnings"] = drop_of(r, r["used_mm"])
            for warning in r["table_warnings"]:
                note("%s: %s" % (r["id"], warning))
            r["drop"] = None if r["_drop_raw"] is None else round(r["_drop_raw"], 4)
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

        # counts of the group table against what stands on the network
        on_net = defaultdict(set)
        for gid, item, unit, virtual in below[source]:
            on_net[gid].add(item)
        for gid in sorted(g for g in groups if groups[g]["units"].get(gas)):
            want, got = groups[gid]["units"][gas], len(on_net.get(gid, ()))
            if want != got:
                note("group %s: the reader counts %d unit(s) for this gas, %d stand on the network; section flows use what is on the network" % (gid, want, got))
            listed = sum(1 for u in net.get("unconnected", []) if u["group"] == gid)
            if want > got + listed:
                out["excluded"].append({"kind": "unit_not_on_network", "gas": gas, "group": gid, "units": want - got - listed, "metres": 0.0,
                                        "reason": "counted in the group (a drawn unit of the same block) but not on the %s network: its %s line is missing or ties to no valve box" % (gas, gas)})
        # ---- pipe reached from the source that is in no section (dead ends without a read unit, loop closures)
        in_rows = {eid for r in rows for eid in r["edges"]}
        rest_all = [e for e in net["edges"] if e.get("reached") and e["id"] not in in_rows and e["kind"] in ("pipe", "assumed")]
        ignored = {str(h) for h in (answers.get("ignore_pipes") or [])}
        pieces = _pieces(rest_all, net)
        g_out["dead_ends"] = []
        for pc in pieces:
            if pc["handles"] and set(pc["handles"]) <= ignored:
                out["notes"].append({"kind": "dead_end_ignored", "gas": gas, "length_m": pc["length_m"], "at": pc["at"],
                                     "text": "%.1f m of %s pipe in no section ignored by the engineer" % (pc["length_m"], gas)})
            else:
                g_out["dead_ends"].append(pc)
        rest = [e for pc in g_out["dead_ends"] for e in pc["_edges"]]
        for pc in pieces:
            pc.pop("_edges", None)
        g_out["not_in_sections"] = {"edges": len(rest), "length_m": round(sum(e["drawn_m"] for e in rest), 2)}
        if rest:
            note("%.1f m of pipe connected to the source is in no section: it ends at no read unit or closes a loop (%d drawn pieces)"
                 % (g_out["not_in_sections"]["length_m"], len(rest)))
            out["excluded"].append({"kind": "pipe_in_no_section", "gas": gas, "units": 0, "metres": g_out["not_in_sections"]["length_m"],
                                    "reason": "pipe connected to the source that ends at no read unit or closes a loop",
                                    "places": [{"sheet": pc["sheet"], "at": pc["at"]} for pc in g_out["dead_ends"]]})
        # ---- terminal paths on the used diameters; a verdict only where every part was read and nothing is excluded
        lim = g_out["limit"]
        gas_blockers = _verdict_blockers(out, gas)
        if net.get("source_choice"):
            gas_blockers = sorted(gas_blockers + ["more than one pipe end touches a plant symbol: the source is a question"])
        if blind:
            gas_blockers.append("a group of this gas has an unknown flow")
        if pressure and lim is not None and g_out["unit"] != PR._table(system, project)["loss_levels_alt"]["unit"]:
            gas_blockers.append("the pressure table and limit units do not match")
        g_out["not_judged_because"] = gas_blockers
        narrow = set()
        if pressure:
            for unit in sorted(term_node):
                p = EC._path_rows(T, sec_of_node, term_node[unit])
                rooted = bool(p) and p[-1]["_start"] == source
                exact = math.fsum(r["_drop_raw"] for r in p) if rooted and all(r["_drop_raw"] is not None for r in p) else None
                exact_c = math.fsum(r["drop_computed_exact"] for r in p) if rooted and all(r["drop_computed_exact"] is not None for r in p) else None
                tot = _display_loss(exact, lim)
                tot_c = _display_loss(exact_c, lim)
                why = list(gas_blockers)
                if not rooted:
                    why.append("no complete path to the source")
                elif exact is not None and not any(r["flow_lpm"] > 0 and r["design_m"] > 0 for r in p):
                    why.append("no positive-length loaded section")
                for r in p:
                    if r.get("length_basis"):
                        why.append("%s: %s" % (r["id"], r["length_basis"]))
                    why.extend("%s: %s" % (r["id"], warning) for warning in r["table_warnings"])
                if any(r["ambiguous_size_text"] or r["label_state"] == "ambiguous" for r in p):
                    why.append("a size text on this path is ambiguous")
                if any(r["provenance"] == "inferred" for r in p):
                    why.append("the path includes an inferred riser: " + ", ".join(
                        n for r in p if r["provenance"] == "inferred" for n in r["notes"]))
                if any(r["label_state"] == "conflict" for r in p):
                    why.append("a section of the path has a diameter conflict (layer and size text disagree)")
                if any(r["size_source"] in ("estimated", "unknown") for r in p):
                    why.append("a section of the path has no written diameter (estimated)")
                if tot is None:
                    why.append("a section of the path has no drop (unknown flow, or a diameter the table cannot serve)")
                if lim is None:
                    why.append("no limit for this gas")
                within = None if why else exact <= lim + 1e-9
                computed_review = (partial or any(r["computed_table_warnings"] for r in p)
                                   or not rooted or not any(r["design_m"] > 0 and r["flow_lpm"] for r in p))
                g_out["terminals"].append({"demand": unit, "rows": [r["id"] for r in reversed(p)], "total": tot, "total_exact": exact,
                                           "total_computed": tot_c, "total_computed_exact": exact_c,
                                           "length_m": round(sum(r["design_m"] for r in p), 1),
                                           "estimated_sizes": sum(1 for r in p if r["size_source"] == "estimated"),
                                           "within_limit": within,
                                           "verdict": "not judged" if within is None else "within limit" if within else "over limit",
                                           "not_judged_because": why,
                                           "within_limit_computed": None if computed_review or exact_c is None or lim is None else exact_c <= lim + 1e-9})
                # a written diameter narrower than both its written neighbours along the path is listed (a misread text?)
                seq = [r for r in reversed(p) if r["size_source"] == "written"]
                for a, b, c in zip(seq, seq[1:], seq[2:]):
                    if b["used_mm"] < a["used_mm"] and b["used_mm"] < c["used_mm"] and b["id"] not in {x[0] for x in narrow}:
                        narrow.add((b["id"], a["id"], c["id"], a["used_mm"], b["used_mm"], c["used_mm"]))
            for rid, up, down, ua, ub, uc in sorted(narrow):
                note("%s: written %d mm is narrower than both its neighbours on the path (%s %d mm upstream, %s %d mm downstream); check the size text"
                     % (rid, ub, up, ua, down, uc))
                out["questions"].append({"kind": "narrow_written", "gas": gas, "row": rid, "text": "written %d mm between %d and %d mm" % (ub, ua, uc)})
            judged = [t for t in g_out["terminals"] if t["within_limit"] is not None]
            if len(judged) < len(g_out["terminals"]):          # every reason a path of this gas is not judged, at gas level too
                g_out["not_judged_because"] = sorted(set(gas_blockers) | {w for t in g_out["terminals"] for w in t["not_judged_because"]})
            open_paths = _unit_places(model, [t["demand"] for t in g_out["terminals"] if t["within_limit"] is None])
            if g_out["terminals"] and not judged:
                out["not_judged"].append({"gas": gas, "paths": len(g_out["terminals"]), "reasons": sorted({w for t in g_out["terminals"] for w in t["not_judged_because"]}),
                                          "places": open_paths})
            elif len(judged) < len(g_out["terminals"]):
                out["not_judged"].append({"gas": gas, "paths": len(g_out["terminals"]) - len(judged),
                                          "reasons": sorted({w for t in g_out["terminals"] for w in t["not_judged_because"]}), "places": open_paths})
            if g_out["terminals"]:
                loss = lambda t: t["total_exact"] if t["total_exact"] is not None else -1
                g_out["index_path"] = max(g_out["terminals"], key=lambda t: (t["length_m"], loss(t), t["demand"]))
                g_out["worst_path"] = max(g_out["terminals"], key=lambda t: (t["within_limit"] is False, loss(t), t["demand"]))
        first = by_start.get(source, [])
        g_out["source_flow_lpm"] = round(sum(r["flow_lpm"] for r in first), 2) if first and all(r["flow_lpm"] is not None for r in first) else None
        g_out["source_flow_partial"], g_out["excluded_flow_lpm"] = _excluded_flow(out, gas, net, groups, dep_of)
        if g_out["source_flow_partial"]:
            note("the source flow is PARTIAL: part of this gas is excluded (excluded flow %s)"
                 % (("%g L/min" % g_out["excluded_flow_lpm"]) if g_out["excluded_flow_lpm"] != "unknown" else "unknown"))
        if len(first) > 1:
            note("%d sections leave the source; the source flow is their sum" % len(first))

        for r in rows:
            r.pop("_start"); r.pop("_end")
            r["drop_exact"] = r.pop("_drop_raw", None)          # unrounded, for sums; "drop" is rounded for display
        g_out["rows"] = rows
    for (gid, gas), why in sorted(unknown.items()):
        out["unknown_flow_groups"].append({"group": gid, "gas": gas, "reason": why})
        out["excluded"].append({"kind": "unknown_flow", "gas": gas, "group": gid, "units": groups[gid]["units"].get(gas, 0), "metres": 0.0,
                                "reason": "flow of the group unknown: %s" % why})
        out["issues"].append("%s: flow of group %s is UNKNOWN (%s); every section it loads has no flow value, not zero"
                             % (gas, gid, "its department was not read; the engineer decides" if why == "department unknown" else why))
    out["groups"] = [{"id": g["id"], "floor": g.get("floor"), "department": dep_of(g["id"]),
                      "department_state": "engineer" if g["id"] in dep_answers else g.get("department_state", "inferred"),
                      "unit_type": g.get("unit_type"), "units": dict(g["units"])} for g in model["groups"]]
    _group_flows(out, model, dep_of)
    # the source is not in this drawing (engineer's answer): the whole building's flow of the gas is what the source
    # must supply, reported as the source flow figure with its basis; its pressure stays not judged
    for gas, g_out in out["gases"].items():
        if g_out["status"] == "source_not_in_drawing":
            b = out["building_flows"].get(gas) or {}
            g_out["source_flow_lpm"] = b.get("flow_lpm")
            g_out["source_flow_basis"] = SOURCE_FLOW_BUILDING
    _status(out)
    return out


def _exclusions(out, gas, net, model):
    """What of this gas is left out of the calculation, with the reason per item."""
    for x in net.get("unresolved_risers", []):
        out["excluded"].append({"kind": "riser_unresolved", "gas": gas, "units": 0, "metres": 0.0,
                                "floor": next(sh["name"] for sh in model["sheets"] if sh["id"] == x["upper_sheet"]),
                                "reason": x["reason"]})
    for c in net.get("conflicts", []):
        if c.get("answer") is None:
            out["questions"].append({"kind": "gas_conflict", "id": c["id"], "gas": gas, "options": [c["pipe_gas"], c["text_gas"]], "at": c["at"],
                                     "text": "a size text says %s %d mm on a %s pipe" % (c["text_gas"], c["mm"], c["pipe_gas"])})
    if net.get("source_choice"):
        out["questions"].append({"kind": "source_choice", "gas": gas, "candidates": net["source_choice"],
                                 "text": "%d pipe ends touch plant symbols: which is the source of %s?" % (len(net["source_choice"]), gas)})
    for cand in net.get("source_candidates", [])[:1] if net.get("source") is None else []:
        out["questions"].append({"kind": "source", "gas": gas, "candidates": len(net["source_candidates"]), "first": cand})
    if net.get("blocked"):
        out["excluded"].append({"kind": "gas_blocked", "gas": gas, "units": len(net.get("terminals", [])) + len(net.get("unconnected", [])),
                                "metres": 0.0, "reason": "conflict(s) %s unanswered: nothing of this gas along the pipes is calculated" % ", ".join(net["blocked"])})
        return
    by = defaultdict(list)
    for u in net.get("unconnected", []):
        by[u.get("reason", "not on the network")].append(u["unit"])
    for why, units in sorted(by.items()):
        out["excluded"].append({"kind": "unit_not_on_network", "gas": gas, "units": len(units), "metres": 0.0, "reason": why, "unit_ids": sorted(units),
                                "places": _unit_places(model, sorted(units))})
    iso = net.get("isolated", [])
    if iso and net.get("source") is not None:
        out["excluded"].append({"kind": "isolated_pipe", "gas": gas, "units": 0, "metres": round(sum(i["length_m"] for i in iso), 2),
                                "reason": "%d piece(s) of pipe not connected to the source" % len(iso), "at": [i["at"] for i in iso]})


def _unit_places(model, unit_ids):
    """Where the given units stand: [{"symbol", "sheet", "at"}], in the order given; a unit no group holds is left out."""
    where = {}
    for g in model.get("groups", []):
        for h, at in (g.get("unit_at") or {}).items():
            where.setdefault(h, {"symbol": h, "sheet": (g.get("unit_sheet") or {}).get(h), "at": list(at)})
    return [where[h] for h in unit_ids if h in where]


def _model_exclusions(out, model):
    s = model.get("scale", 1.0)
    for p in model.get("layer_questions", []):
        # metres count as excluded pipe only when the layer is proposed as a gas; a layer whose gas nothing tells is a
        # question about lines that may not be pipes at all (its line length is shown, not added)
        at = p.get("at")
        out["excluded"].append({"kind": "layer_unconfirmed", "gas": p.get("gas"), "layer": p["layer"], "units": 0,
                                "metres": p["length_m"] if p.get("gas") else 0.0, "line_m": p["length_m"],
                                "places": [{"sheet": _sheet_at(model, at), "at": at}] if at else [],
                                "reason": "layer not confirmed (%.1f m of lines): " % p["length_m"] + ("; ".join(p.get("evidence", [])) or "no evidence")})
        out["questions"].append({"kind": "layer_gas", "layer": p["layer"], "proposed_gas": p.get("gas"), "proposed_mm": p.get("diameter_mm"),
                                 "confidence": p.get("confidence")})
    other = model.get("other_layers", [])
    if other:                                       # said, not counted as excluded pipe: nothing but a colour makes them gas
        out["notes"].append({"kind": "layers_not_used", "layers": [p["layer"] for p in other], "line_m": round(sum(p["length_m"] for p in other), 1),
                             "text": "%d other layer(s) not used (only the colour of a gas, at no unit, continuing no gas pipe): %s"
                                     % (len(other), ", ".join(p["layer"] for p in other))})
    for x in model.get("layers_excluded_by_answer", []):
        at = x.get("at")
        lose = "; %d units of gas %s lose their pipe" % (x["units"], x["gas"]) if x["units"] and x["gas"] else \
               "; %d unit(s) lose a pipe" % x["units"] if x["units"] else "; its lines continue confirmed gas pipes (%s)" % ", ".join(sorted(x["joins"]))
        out["excluded"].append({"kind": "layer_excluded_by_answer", "gas": x["gas"], "layer": x["layer"], "units": x["units"], "metres": x["length_m"],
                                "unit_ids": x["unit_handles"], "places": [{"sheet": _sheet_at(model, at), "at": at}] if at else [],
                                "reason": "layer %r excluded by your answer (%.1f m of lines)%s" % (x["layer"], x["length_m"], lose)})
    for c in model.get("conflicts", []):
        if c.get("answer") is None:
            out["excluded"].append({"kind": "colour_conflict", "gas": c["layer_gas"], "layer": c["layer"], "units": 0, "metres": c["length_m"],
                                    "reason": "lines drawn in the colour of the %s layer: which gas?" % c["colour_gas"], "at": c["at"]})
            out["questions"].append({"kind": "colour_conflict", "id": c["id"], "layer": c["layer"], "options": [c["layer_gas"], c["colour_gas"]]})
    for u in model.get("unknown_symbols", []):
        out["questions"].append({"kind": "symbol", "block": u["name"], "pipe_ends": u["pipe_ends"], "gases": u["gases"]})


def _symbol_exclusions(out, model, answers=None):
    """Terminal symbols that stand outside every group: with no gas line at all, or on a line tied to no valve box.
    A pipe end that stops near a unit it does not reach is a question (attach?) and holds back the verdicts of its gas.
    An attachment beyond drafting tolerance is a note."""
    floor_of = {sh["id"]: sh["name"] for sh in model.get("sheets", [])}
    agg = defaultdict(list)
    for a in model.get("attachments", []):
        if a["answered"] and a["gap_m"] > C.TOUCH_M:      # attached because the engineer said so: listed per unit
            out["notes"].append({"kind": "attached_by_answer", "gas": a["gas"], "symbol": a["symbol"], "name": a["name"], "gap_m": a["gap_m"],
                                 "floor": floor_of.get(a["sheet"]), "at": a["at"],
                                 "text": "%s pipe end attached to %s across %.2f m by the engineer's answer" % (a["gas"], a["name"], a["gap_m"])})
        elif a["gap_m"] <= C.ATTACH_NOTE_MAX_M and a.get("kind") in ("term", "gasish"):   # units only, never a plant
            agg[(a["gas"], a["sheet"])].append(a)
    for (gas, sid), xs in sorted(agg.items(), key=lambda kv: (kv[0][0], kv[0][1])):   # one item per gas and floor (decision a)
        big, small = max(x["gap_m"] for x in xs), min(x["gap_m"] for x in xs)
        out["notes"].append({"kind": "attached_beyond_drafting", "gas": gas, "floor": floor_of.get(sid), "sheet": sid, "count": len(xs),
                             "largest_m": big, "smallest_m": small, "symbols": sorted(x["symbol"] for x in xs),
                             "text": "%d units attached %.2f-%.2f m from their %s pipe end on %s" % (len(xs), small, big, gas, floor_of.get(sid, "an unknown floor"))})
    reached = defaultdict(set)
    for c in model.get("components", []):
        for h in c["touch"]:
            reached[h].add(c["gas"])
    near = defaultdict(dict)
    for e in model.get("near_ends", []):
        if e["gas"] in reached.get(e["symbol"], set()):
            continue                                  # this gas reaches the unit elsewhere: the end is another matter
        cur = near[e["symbol"]].get(e["gas"])
        if cur is None or e["gap_m"] < cur["gap_m"]:
            near[e["symbol"]][e["gas"]] = e
    refused = {h for h, v in ((answers or {}).get("attach") or {}).items() if v is False}
    for h, per in sorted(near.items()):
        any_e = min(per.values(), key=lambda e: e["gap_m"])
        if h in refused:                                # the engineer said: not attached; the unit stays out, the question is closed
            for gas in sorted(per):
                out["excluded"].append({"kind": "unit_not_attached", "gas": gas, "units": 1, "metres": 0.0, "unit_ids": [h],
                                        "places": [{"sheet": per[gas].get("sheet"), "at": per[gas]["at"]}],
                                        "reason": "the engineer said the %s pipe end %.2f m away does not feed unit %s" % (gas, per[gas]["gap_m"], h)})
            continue
        out["questions"].append({"kind": "attach", "symbol": h, "name": any_e["name"], "gases": sorted(per), "gap_m": any_e["gap_m"],
                                 "at": any_e["at"], "text": "pipe end(s) of %s stop %.2f m from %s: attach?" % (", ".join(sorted(per)), any_e["gap_m"], any_e["name"])})
        for gas in sorted(per):
            out["excluded"].append({"kind": "unit_near_pipe_end", "gas": gas, "units": 1, "metres": 0.0, "unit_ids": [h],
                                    "places": [{"sheet": per[gas].get("sheet"), "at": per[gas]["at"]}],
                                    "reason": "a %s pipe end stops %.2f m from unit %s without reaching it (answer attach)" % (gas, per[gas]["gap_m"], h)})
    asked = set(near)                                   # one end state per symbol: a unit beside a pipe end is that, not pipeless
    rows = [r for r in model.get("symbol_accounting", []) if r["state"] == "unconnected" and r.get("unit") is None and r["h"] not in asked]
    if rows:
        out["excluded"].append({"kind": "terminal_symbol_without_pipe", "gas": None, "units": len(rows), "metres": 0.0,
                                "reason": "terminal symbol that no line of a confirmed gas layer reaches (its gases are unknown: no gas is marked partial)",
                                "unit_ids": [r["h"] for r in rows],
                                "places": [{"symbol": r["h"], "name": r["n"], "sheet": r["sheet"], "at": r["c"]} for r in rows]})
    # a unit whose block names a gas that is drawn in this drawing but whose pipe does not reach it: listed per gas and floor
    lost = {h for x in model.get("layers_excluded_by_answer", []) for h in x["unit_handles"]}        # said once, with their layer
    miss = defaultdict(list)
    for h, d in sorted((model.get("declared_gases") or {}).items()):
        if not reached.get(h) or h in lost:
            continue                                  # no pipe at all: listed as a symbol without pipe
        for gas in d["gases"]:
            if gas in (model.get("confirmed_gases") or []) and gas not in reached[h] and gas not in near.get(h, {}):
                miss[(gas, d["sheet"])].append((h, d))
    for (gas, sid), xs in sorted(miss.items(), key=lambda kv: (kv[0][0], str(floor_of.get(kv[0][1])))):
        out["excluded"].append({"kind": "unit_missing_gas", "gas": gas, "floor": floor_of.get(sid), "units": len(xs), "metres": 0.0,
                                "unit_ids": [h for h, _ in xs], "reason": "%d unit(s) whose block names %s have no %s pipe" % (len(xs), gas, gas),
                                "places": [{"symbol": h, "name": d["n"], "sheet": sid, "at": d["c"]} for h, d in xs]})
    by = defaultdict(set)
    for r in model.get("symbol_accounting", []):
        if r["state"] == "unconnected" and r.get("unit") is not None:
            for gas in r.get("gases", []):
                by[gas].add(r["unit"])
    for gas, units in sorted(by.items()):
        out["excluded"].append({"kind": "unit_without_group", "gas": gas, "units": len(units), "metres": 0.0,
                                "reason": "a %s line reaches the unit but it is tied to no valve-box group (no flow formula applies)" % gas, "unit_ids": sorted(units)})


def _not_calculated(out, g_out, gas, why, model=None):
    """A gas calculated nowhere along its pipes: its paths are not judged, and the reason is said."""
    g_out["not_judged_because"] = [why]
    if g_out["pressure"]:
        units = sorted({h for g in (model or {}).get("groups", []) for h in (g.get("unit_handles") or {}).get(gas, [])})
        out["not_judged"].append({"gas": gas, "paths": 0, "reasons": [why], "places": _unit_places(model or {}, units)})


def _pieces(edges, net):
    """Connected pieces of the given edges: [{"handles", "length_m", "sheet", "at", "_edges"}], deterministic order."""
    by_node, net_deg = defaultdict(list), defaultdict(int)
    for e in edges:
        by_node[e["a"]].append(e)
        by_node[e["b"]].append(e)
    for e in net["edges"]:
        net_deg[e["a"]] += 1
        net_deg[e["b"]] += 1
    seen, out = set(), []
    for e0 in sorted(edges, key=lambda e: e["id"]):
        if e0["id"] in seen:
            continue
        stack, piece = [e0], []
        seen.add(e0["id"])
        while stack:
            e = stack.pop()
            piece.append(e)
            for n in (e["a"], e["b"]):
                for f in by_node[n]:
                    if f["id"] not in seen:
                        seen.add(f["id"])
                        stack.append(f)
        deg = defaultdict(int)
        for e in piece:
            deg[e["a"]] += 1
            deg[e["b"]] += 1
        ends = sorted((n for n, d in deg.items() if d == 1), key=_key) or sorted(deg, key=_key)
        free = [n for n in ends if net_deg[n] == 1] or ends                  # the open end of the dead end
        nd = net["nodes"][free[0]]
        out.append({"handles": sorted({str(e["handle"]) for e in piece if e.get("handle")}), "length_m": round(sum(e["drawn_m"] for e in piece), 2),
                    "sheet": nd["sheet"], "at": nd["xy"], "segments": [net["nodes"][e["a"]]["xy"] + net["nodes"][e["b"]]["xy"] for e in sorted(piece, key=lambda e: e["id"])],
                    "_edges": piece})
    return out


def _excluded_flow(out, gas, net, groups, dep_of):
    """(partial, excluded flow). Units cut off but belonging to a group of known department: the group's formula with
    and without them gives the flow left out. Anything excluded that no formula can price (a unit in no group, a
    layer or lines not confirmed) makes the excluded flow "unknown"."""
    priced = {"unit_not_on_network", "isolated_pipe", "pipe_in_no_section"}
    unpriced = {"unit_without_group", "unit_near_pipe_end", "unit_not_attached", "layer_unconfirmed", "colour_conflict",
                "layer_excluded_by_answer", "unit_missing_gas"}
    mine = [x for x in out["excluded"] if x["gas"] == gas]
    # a layer excluded by the answer that only continues gas pipes cuts units off downstream: those are listed (and
    # priced) as units not on the network; one whose lines stand at units takes pipes no formula can price
    mine = [x for x in mine if not (x["kind"] == "layer_excluded_by_answer" and not x["units"])]
    partial = any(x["kind"] in priced | unpriced and (x["units"] or x["kind"] in unpriced) for x in mine)
    if not partial:
        return False, 0.0
    if any(x["kind"] in unpriced for x in mine):
        return True, "unknown"
    on, off = defaultdict(set), defaultdict(set)
    for t in net.get("terminals", []):
        on[t["group"]].add(t["item"])
    for u in net.get("unconnected", []):
        off[u["group"]].add(u["item"])
    for x in mine:                                     # counted in a group, no pipe of this gas reaches it
        if x["kind"] == "unit_not_on_network" and x.get("group") and not x.get("unit_ids"):
            off[x["group"]].update("count:%d" % i for i in range(x["units"]))
    total = 0.0
    for gid in sorted(off):
        dep = dep_of(gid)
        if dep is None:
            return True, "unknown"
        try:
            n_on, n_off = len(on[gid]), len(off[gid] - on[gid])
            total += AP.approved_flow(dep, gas, n_on + n_off) - AP.approved_flow(dep, gas, n_on)
        except KeyError:
            return True, "unknown"
    return True, round(total, 2)


def _sheet_at(model, xy):
    for sh in model.get("sheets", []):
        b = sh["bbox"]
        if b[0] <= xy[0] <= b[2] and b[1] <= xy[1] <= b[3]:
            return sh["id"]
    near = min(model.get("sheets", []), key=lambda sh: (max(sh["bbox"][0] - xy[0], 0, xy[0] - sh["bbox"][2]) + max(sh["bbox"][1] - xy[1], 0, xy[1] - sh["bbox"][3]), sh["id"]), default=None)
    return near["id"] if near else None


def _verdict_blockers(out, gas):
    kinds = {"riser_unresolved": "an inter-floor connection is unresolved", "gas_blocked": "the gas is blocked by a conflict", "unit_not_on_network": "unit(s) of this gas are not on the network",
             "isolated_pipe": "pipe of this gas is not connected to the source", "unknown_flow": "a group of this gas has an unknown flow",
             "unit_without_group": "unit(s) on a line of this gas are tied to no valve-box group",
             "unit_near_pipe_end": "a unit stands near a pipe end of this gas without being attached",
             "unit_not_attached": "a unit near a pipe end of this gas is not fed (engineer)",
             "pipe_in_no_section": "pipe of this gas is in no section (dead end or loop)",
             "layer_excluded_by_answer": "a layer of this gas is excluded by the engineer's answer",
             "unit_missing_gas": "unit(s) whose block names this gas have no pipe of it"}
    return sorted({kinds[x["kind"]] for x in out["excluded"] if x["gas"] == gas and x["kind"] in kinds})


def _group_flows(out, model, dep_of):
    """Flow of every valve-box group per gas (approved formula, n = the reader's count) and their direct sum per floor
    and per building. Independent of the pipes: given even when a gas has no proven source or is blocked."""
    rows, floors = [], defaultdict(lambda: defaultdict(lambda: {"known_lpm": 0.0, "unknown_groups": []}))
    for g in model["groups"]:
        dep = dep_of(g["id"])
        for gas, n in sorted(g["units"].items(), key=lambda kv: C.GAS_ORDER.index(kv[0]) if kv[0] in C.GAS_ORDER else 99):
            q, why = None, None
            if dep is None:
                why = "department unknown"
            else:
                try:
                    q = AP.approved_flow(dep, gas, n)
                except KeyError as ex:
                    why = str(ex.args[0]) if ex.args else "no approved formula"
            rows.append({"group": g["id"], "floor": g.get("floor"), "department": dep, "gas": gas, "n": n, "flow_lpm": q, "unknown_because": why})
            f = floors[g.get("floor")][gas]
            if q is None:
                f["unknown_groups"].append(g["id"])
            else:
                f["known_lpm"] = round(f["known_lpm"] + q, 2)
    out["group_flows"] = rows
    out["floor_flows"] = [{"floor": fl, "gas": gas, "flow_lpm": None if v["unknown_groups"] else v["known_lpm"], "known_lpm": v["known_lpm"],
                           "unknown_groups": v["unknown_groups"]} for fl, per in floors.items() for gas, v in per.items()]
    tot = defaultdict(lambda: {"known_lpm": 0.0, "unknown": 0})
    for r in rows:
        if r["flow_lpm"] is None:
            tot[r["gas"]]["unknown"] += 1
        else:
            tot[r["gas"]]["known_lpm"] = round(tot[r["gas"]]["known_lpm"] + r["flow_lpm"], 2)
    out["building_flows"] = {gas: {"flow_lpm": None if v["unknown"] else v["known_lpm"], "known_lpm": v["known_lpm"], "unknown_groups": v["unknown"],
                                   "basis": "direct sum of group flows (no diversity between groups)"} for gas, v in sorted(tot.items())}


def _display_loss(exact, limit):
    """Round for display only. Keep an exceedance visible even at a four-decimal boundary."""
    if exact is None:
        return None
    shown = round(exact, 4)
    return exact if limit is not None and shown <= limit and exact > limit + 1e-9 else shown


def _verdict(values):
    values = set(values)
    if "over limit" in values:
        return "over limit"
    if "not judged" in values or not values:
        return "not judged"
    return "within limit" if "within limit" in values else "flow only"


def _status(out):
    """COMPLETE only when nothing is excluded, every path is judged and no question is open; else INCOMPLETE."""
    units = sum(x["units"] for x in out["excluded"])
    metres = round(sum(x["metres"] for x in out["excluded"]), 2)
    out["status"] = "COMPLETE" if not out["excluded"] and not out["not_judged"] and not out["questions"] and out["gases"] else "INCOMPLETE"
    for g in out["gases"].values():
        g["paths_over_limit"] = sum(t["within_limit"] is False for t in g["terminals"])
        g["pressure_verdict"] = _verdict(t["verdict"] for t in g["terminals"]) if g["pressure"] else "flow only"
    out["summary"] = {"pressure_verdict": _verdict(g["pressure_verdict"] for g in out["gases"].values()),
                      "paths_over_limit": sum(g["paths_over_limit"] for g in out["gases"].values()),
                      "status": out["status"], "units_excluded": units, "metres_excluded": metres,
                      "unit_gas_pairs_excluded_note": "units are counted per gas: a unit missing for two gases counts twice",
                      "excluded_items": len(out["excluded"]),
                      "terminal_symbols_without_pipe": sum(x["units"] for x in out["excluded"] if x["kind"] == "terminal_symbol_without_pipe"), "gases_not_judged": sorted({x["gas"] for x in out["not_judged"]}),
                      "questions_open": len(out["questions"])}


def _label(net, sheets, node):
    n = net["nodes"][node]
    return "%s:%.2f,%.2f" % (sheets.get(n["sheet"], {}).get("name", n["sheet"]), n["xy"][0], n["xy"][1])
