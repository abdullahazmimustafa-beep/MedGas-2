"""Stage 4 — INDEPENDENT VALIDATION. Reads the exported DXF and workbook; does not trust the router's status.

Interface: ``validate(out_dxf, out_xlsx, state, plan, calc) -> dict``

Evidence used: the exported DXF (MGA-* layers only for the network), the understanding's constraint masks
(structure, building envelope, prohibited spaces) and the demand registry. A visual crossing of two pipes is not
a connection: connectivity is computed per gas layer from line end points (snapped at 1 mm) with T-junction
splitting only within that layer. A gas line attaches to a riser/source marker when its end lies within the
marker's bundle radius (0.6 m). Every planned demand gets exactly one final status:
  correctly connected | unconnected | invalid connection | blocked by a constraint | awaiting engineering clarification
The denominator of every rate is stated; difficult demands are never removed from it.
"""
from __future__ import annotations

import math
import re
from collections import defaultdict

import networkx as nx

from ..generate.router import _split_tees

BUNDLE_M = 0.6
SAMPLE_M = 0.05


def _snap_m(xy, f, shift_m=0.0):
    """One integer millimetre grid for exported points, demand points and displaced labels.

    Round away sub-nanometre serialization noise before applying the same nearest-even
    tie rule. Subtract the text displacement in millimetres before quantization.
    """
    return tuple(round(round(x * f * 1000 - shift_m * 1000, 6)) / 1000 for x in xy)


def _attach_markers(G, risers, sources, f):
    """Risers and sources as virtual nodes. v2.1: a source standing at a riser marker (the provisional source at
    the riser foot) feeds the riser directly, even when that floor carries no pipe of the gas."""
    plain = [n for n in G.nodes if len(n) == 2]
    for fid, c in risers:
        for n in plain:
            if math.dist((n[0], n[1]), (c[0] * f, c[1] * f)) <= BUNDLE_M:
                G.add_edge(("RISER",), n)
    for fid, c in sources:
        for n in plain:
            if math.dist((n[0], n[1]), (c[0] * f, c[1] * f)) <= BUNDLE_M:
                G.add_edge(("SOURCE",), n)
        if any(rf == fid and math.dist((c[0] * f, c[1] * f), (r[0] * f, r[1] * f)) <= BUNDLE_M for rf, r in risers):
            G.add_edge(("SOURCE",), ("RISER",))


def validate(out_dxf, out_xlsx, state, plan, calc, net=None):
    from ..verify.mga_reader import load_mga
    doc = load_mga(out_dxf)                 # v2.1: stream only the network layers (very large drawings)
    msp = doc.modelspace()
    f = state["f"]
    floors = [x for x in state["floors"] if not x.auxiliary and x.id in state["spaces"]]

    def floor_of(p):
        for fl in floors:
            if fl.bbox[0] <= p[0] <= fl.bbox[2] and fl.bbox[1] <= p[1] <= fl.bbox[3]:
                return fl.id
        return None

    lines = defaultdict(list)
    for e in msp.query("LINE"):
        m = re.fullmatch(r"MGA-([A-Z0-9]+)", e.dxf.layer)
        if m:
            lines[m.group(1)].append(((e.dxf.start.x, e.dxf.start.y), (e.dxf.end.x, e.dxf.end.y)))
    circles = defaultdict(list)
    for e in msp.query("CIRCLE"):
        if e.dxf.layer.startswith("MGA-"):
            circles[e.dxf.layer].append((e.dxf.center.x, e.dxf.center.y))
    texts = [(e.dxf.text, (e.dxf.insert.x, e.dxf.insert.y)) for e in msp.query("TEXT") if e.dxf.layer == "MGA-TERMINAL"]
    terminals = {}
    # the exporter writes each terminal label at circle centre + (0.15 m, 0.15 m): pair them exactly (1 mm)
    by_anchor = {_snap_m(t[1], f, 0.15): t[0] for t in texts}
    for c in circles["MGA-TERMINAL"]:
        lab = by_anchor.get(_snap_m(c, f))
        if lab:
            terminals[lab.split()[0]] = (c, lab.split()[1].split("/") if len(lab.split()) > 1 else [])
    risers = [(floor_of(c), c) for c in circles["MGA-RISER"]]
    sources = [(floor_of(c), c) for c in circles["MGA-SOURCE"]]
    # per gas connectivity
    reach = {}
    viol_edges = defaultdict(set)
    violations = []
    for gas, ls in lines.items():
        G = nx.Graph()
        snap = lambda p: _snap_m(p, f)
        for a, b in ls:
            G.add_edge(snap(a), snap(b))
        _split_tees(G, tol=1e-4)
        _attach_markers(G, risers, sources, f)
        # The single vertical riser joins the floors (markers with the same id on every floor).
        comp = nx.node_connected_component(G, ("SOURCE",)) if ("SOURCE",) in G else set()
        reach[gas] = (G, comp)
        for a, b in G.edges:
            if len(a) != 2 or len(b) != 2:
                continue
            v = _check_segment(state, (a[0] / f, a[1] / f), (b[0] / f, b[1] / f), floor_of)
            if v:
                viol_edges[gas].add(frozenset((a, b)))
                violations.append({"gas": gas, "from_m": a, "to_m": b, "violation": v})
    # demands
    planned = {d_ for z in plan["zones"] for d_ in z["demands"]}
    fails = {}
    if net is not None:
        for fid, fn in net.floors.items():
            for x in fn["failures"]:
                if x.get("demand"):
                    fails[x["demand"]] = x["reason"]
    res = []
    target = "riser reference (plant connection unverified)" if (plan.get("source") or {}).get("provisional") else "source"
    for x in state["demands"]:
        if x.id not in planned:
            res.append({"demand": x.id, "final": "awaiting engineering clarification", "detail": x.status})
            continue
        if x.id in fails:
            res.append({"demand": x.id, "final": "blocked by a constraint", "detail": fails[x.id]})
            continue
        t = terminals.get(x.id)
        if t is None or math.dist(t[0], x.xy) * f > 0.01:
            res.append({"demand": x.id, "final": "unconnected", "detail": "no terminal at the demand's connection point in the DXF"})
            continue
        bad_g, inval = [], []
        for gas in x.gases:
            G, comp = reach.get(gas, (None, set()))
            n = _snap_m(x.xy, f)
            if G is None or n not in comp:
                bad_g.append(gas)
                continue
            path = nx.shortest_path(G, n, ("SOURCE",))
            if any(frozenset((a, b)) in viol_edges[gas] for a, b in zip(path, path[1:])):
                inval.append(gas)
        if bad_g:
            res.append({"demand": x.id, "final": "unconnected", "detail": f"no path to the {target} for {','.join(bad_g)}"})
        elif inval:
            res.append({"demand": x.id, "final": "invalid connection", "detail": f"path crosses a constraint for {','.join(inval)}"})
        else:
            res.append({"demand": x.id, "final": "correctly connected", "detail": f"all gases reach the {target}" + ("" if x.status == "confirmed_required" else " (demand itself is PROPOSED)")})
    excel = _excel_checks(out_xlsx, calc, doc)
    from collections import Counter
    fin = Counter(r["final"] for r in res)
    n_planned = len(planned)
    summ = {"demands_in_registry": len(state["demands"]),
            "planned_demands (denominator)": n_planned,
            "correctly_connected": fin.get("correctly connected", 0),
            "connection_rate": f"{fin.get('correctly connected', 0)}/{n_planned}",
            "unconnected": fin.get("unconnected", 0), "invalid": fin.get("invalid connection", 0),
            "blocked": fin.get("blocked by a constraint", 0),
            "awaiting_clarification (not planned)": fin.get("awaiting engineering clarification", 0),
            "constraint_violations (segments)": len(violations),
            "violations_by_type": dict(Counter(v["violation"] for v in violations)),
            "pressure_within_limit": {g: _pressure_status(gv) for g, gv in calc["gases"].items() if gv["pressure"]},
            "flow_monotonic_toward_source": _flow_monotonic(calc),
            "excel_dxf_consistency": excel["ok"]}
    return {"summary": summ, "demands": res, "violations": violations[:500], "excel": excel}


def _pressure_status(gv):
    """True / False against the limit, or 'not calculated' when no path was calculated (never reported as False)."""
    if any(t.get("within_limit") is False for t in gv.get("terminals", [])):
        return False
    if gv.get("pressure_state") == "incomplete":
        return "not calculated"
    wp = gv.get("worst_path") or {}
    total = wp.get("total_exact", wp.get("total"))
    if total is None or gv.get("limit") is None:
        return "not calculated"
    return total <= gv["limit"] + 1e-9


def _check_segment(state, a, b, floor_of):
    fid = floor_of(a) or floor_of(b)
    if fid is None:
        return "outside every floor"
    sp = state["spaces"][fid]
    f = state["f"]
    L = math.dist(a, b) * f
    n = max(2, int(L / SAMPLE_M) + 1)
    kinds = {int(r.id[1:]): r.kind for r in sp.regions.values()}
    for i in range(1, n - 1):
        t = i / (n - 1)
        x, y = a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t
        r, c = sp.cell_of(x, y)
        if not (0 <= r < sp.shape[0] and 0 <= c < sp.shape[1]):
            return "outside the floor raster"
        if sp.structure[r, c]:
            return "crosses structure (column/concrete)"
        lab = int(sp.labels[r, c])
        if lab and kinds.get(lab) in ("outside", "exterior"):
            return "outside the building envelope"
        if lab and kinds.get(lab) in ("prohibited",):
            return "passes through a prohibited space"
    return None


def _flow_monotonic(calc):
    bad = 0
    for g, gv in calc["gases"].items():
        by_to = {r["to"]: r for r in gv["rows"]}
        for r in gv["rows"]:
            up = by_to.get(r["from"])
            if up and up.get("flow_lpm") is not None and r.get("flow_lpm") is not None and up["flow_lpm"] + 1e-9 < r["flow_lpm"]:
                bad += 1
    return {"sections_with_more_flow_than_their_upstream": bad}


def _excel_checks(xlsx, calc, doc):
    from openpyxl import load_workbook
    wb = load_workbook(str(xlsx))
    ok = True
    notes = []
    ws = wb["Sections"]
    n_x = defaultdict(int)
    for row in ws.iter_rows(min_row=2, values_only=True):
        if row[0]:
            n_x[row[0]] += 1
    for g, gv in calc["gases"].items():
        if n_x.get(g, 0) != len(gv["rows"]):
            ok = False; notes.append(f"{g}: {n_x.get(g, 0)} sections in Excel vs {len(gv['rows'])} calculated")
    labels = defaultdict(int)
    for e in doc.modelspace().query("TEXT"):
        m = re.fullmatch(r"MGA-([A-Z0-9]+)-SIZE", e.dxf.layer)
        if m:
            labels[m.group(1)] += 1
    for g, gv in calc["gases"].items():
        exp = sum(1 for r in gv["rows"] if r.get("diameter_mm") and r.get("_mid"))
        if labels.get(g, 0) != exp:
            ok = False; notes.append(f"{g}: {labels.get(g, 0)} size labels in DXF vs {exp} sized sections")
    for g, gv in calc["gases"].items():
        if gv["pressure"] and gv.get("index_path") and f"Pressure-{g}" in wb.sheetnames:
            ws = wb[f"Pressure-{g}"]
            vals = [r[10] for r in ws.iter_rows(min_row=2, values_only=True) if isinstance(r[0], str) and r[0].startswith(g)]
            if gv["index_path"].get("total") is None:
                continue
            if any(not isinstance(v, (float, int)) for v in vals):
                ok = False
                notes.append(f"{g}: missing Excel pressure losses for a calculated index path")
                continue
            tot = round(sum(vals), 4)
            if abs(tot - gv["index_path"]["total"]) > 1e-3:
                ok = False; notes.append(f"{g}: Excel index loss {tot} vs calculated {gv['index_path']['total']}")
    return {"ok": ok, "notes": notes}
