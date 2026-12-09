# Author note: written by the second independent reviewer of the takeoff bundle (review of 1afd0e5, 2026-12-10), who
# built this organised drawing and calculated its expected results himself, without the bundle's code or tests.
# Copied into the bundle as an independent acceptance test; changes from his file are marked "CHANGED:".
"""Expected sections, flows, design lengths, drops and index paths of the organised fixture, computed from the
fixture's own tree (organised_fixture.tree) with direct calls to the engine's approved / pressure functions.
Nothing here calls the takeoff reader or calculation.

Section rule used (design doc): maximal chain between the source, branch points, terminal units, valve boxes,
risers and changes of diameter (CHANGED: was "changes of layer", finding F4). Flow = sum over valve-box groups served of approved_flow(dept, gas, n downstream).
Design length = approved.design_length(drawn, floors_crossed, unit='bedhead' at a terminal).
Drop = pressure.segment_drop(system, layer diameter, design length, flow)."""
import math
import sys
from collections import defaultdict

# CHANGED: the engine is put on the path by takeoff/tests/conftest.py (MEDGAS_BUNDLE or the repository's engine/)
from medgas_architect.legacy.medgas import approved as AP, pressure as PR   # noqa: E402

import organised_fixture as F   # noqa: E402


def expected(gas, variant=None):
    project = AP.approved_project()
    edges = F.tree(gas, variant)
    adj = defaultdict(list)
    for a, b, role, kind in edges:
        adj[a].append((b, role, kind)); adj[b].append((a, role, kind))
    src = (F.PLANT_X, F.Y_HDR + F.OFFSET[gas])
    parent, pedge, order, stack = {src: None}, {}, [], [src]
    while stack:
        u = stack.pop(); order.append(u)
        for v, role, kind in sorted(adj[u]):
            if v not in parent:
                parent[v] = u; pedge[v] = (role, kind); stack.append(v)
    children = defaultdict(list)
    for v, u in parent.items():
        if u is not None:
            children[u].append(v)
    d = F.OFFSET[gas]
    terminals = {}
    for bx, t, txt, lvl in F.units():
        terminals[(round(bx + t + d, 4), F.Y_UNIT)] = ((lvl, bx), F.DEPT_OF_TEXT[txt])
    lay = lambda v: F.layer_of(gas, pedge[v][0], variant) if pedge[v][1] == "pipe" else None

    def is_break(n):
        if n == src or len(children[n]) != 1 or n in terminals:
            return True
        c = children[n][0]
        if pedge[n][1] == "riser" or pedge[c][1] in ("riser", "box"):
            return True
        la, lb = lay(n), lay(c)
        # CHANGED: a section breaks on a change of DIAMETER, not of layer name (finding F4 of this review)
        return la is not None and lb is not None and la[1] != lb[1]
    rows, stack = [], [(src, None)]
    while stack:
        s0, up = stack.pop()
        for c in children[s0]:
            chain = [s0, c]
            while not is_break(chain[-1]):
                chain.append(children[chain[-1]][0])
            drawn, floors, mm = 0.0, 0, None
            for a, b in zip(chain, chain[1:]):
                role, kind = pedge[b]
                if kind == "pipe":
                    drawn += math.hypot(b[0] - a[0], b[1] - a[1]); mm = F.layer_of(gas, role, variant)[1]
                elif kind == "riser":
                    floors += 1; mm = F.LAYERS[gas]["hdr"][1]
            end = chain[-1]
            below = [v for v in terminals if _under(v, end, parent)]
            groups = defaultdict(int)
            for v in below:
                groups[terminals[v]] += 1
            flow = sum(AP.approved_flow(dep, gas, n) for (g, dep), n in groups.items())
            unit = "bedhead" if end in terminals else None
            design = AP.design_length(drawn, floors_crossed=floors, unit=unit)
            res = PR.segment_drop(PR.system_of(gas, project), mm, design, flow, project=project) if flow > 0 and design > 0 else {"ok": True, "drop": 0.0}
            row = {"from": s0, "to": end, "drawn_m": round(drawn, 3), "floors": floors, "flow_lpm": round(flow, 4), "design_m": design,
                   "mm": mm, "drop": res["drop"] if res["ok"] else None, "up": up, "terminal": end in terminals}
            rows.append(row)
            stack.append((end, len(rows) - 1))
    lim = project["path_loss_limits"][gas]["value"]
    paths = []
    by_end = {r["to"]: i for i, r in enumerate(rows)}
    for t in terminals:
        i, tot, length, ids = by_end[t], 0.0, 0.0, []
        while i is not None:
            r = rows[i]; tot += r["drop"]; length += r["design_m"]; ids.append(i); i = r["up"]
        paths.append({"terminal": t, "total": round(tot, 4), "length_m": round(length, 1), "within": tot <= lim + 1e-9})
    index = max(paths, key=lambda p: (p["length_m"], p["total"]))
    return {"rows": rows, "paths": paths, "index": index, "limit": lim,
            "source_flow": round(sum(r["flow_lpm"] for r in rows if r["from"] == src), 4)}


def _under(v, end, parent):
    while v is not None:
        if v == end:
            return True
        v = parent[v]
    return False


if __name__ == "__main__":
    variant = sys.argv[1] if len(sys.argv) > 1 else None
    for gas in F.GASES:
        e = expected(gas, variant)
        print("==", gas, "sections", len(e["rows"]), "source flow", e["source_flow"], "limit", e["limit"])
        for r in e["rows"]:
            print("  %-16s -> %-16s drawn %7.3f fl %d flow %7.2f design %4.0f mm %3s drop %s" % (r["from"], r["to"], r["drawn_m"], r["floors"], r["flow_lpm"], r["design_m"], r["mm"], r["drop"]))
        print("  index path:", e["index"])
