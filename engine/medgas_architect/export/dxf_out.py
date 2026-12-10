"""DXF export: a NEW file = the architectural input plus the generated network on its own layers.

Layers (all prefixed MGA- so added elements are distinguishable and traceable):
  MGA-<GAS>            pipe centre lines of that gas (translated by the gas offset; lineweight grows with diameter)
  MGA-<GAS>-SIZE       diameter labels ("O2 22") at section mid-points
  MGA-TERMINAL         terminal connection points: circle + demand id text
  MGA-AVSU             AVSU rectangles + zone id/department text
  MGA-RISER            riser circle + "RISER <id>" text on every floor (same id = one vertical riser)
  MGA-SOURCE           source marker
Each gas pipe reaches the exact terminal point through a short connector from its offset run, so the outlet
point is shared by all gases of that position. The input file is never modified.
"""
from __future__ import annotations

import math

LW = [(12, 25), (15, 30), (22, 35), (28, 40), (35, 50), (42, 53), (54, 60), (76, 70), (108, 80), (10**6, 100)]
ACI = {"O2": 3, "N2O": 5, "MA4": 7, "SA7": 6, "VAC": 2, "AGSS": 220, "CO2": 8}


def lineweight(d):
    if d is None:
        return 25
    return next(w for lim, w in LW if d <= lim)


def export_dxf(arch_path, out_path, state, plan, net, calc):
    if plan.get("mode") == "equipment":                 # v3.0: the engineer's drafting style
        from ..equipment import vocab
        from .engineer_style import export_engineer
        info = export_engineer(arch_path, out_path, state, plan, net, calc, style=vocab.learned())
        if plan.get("legend_mode"):
            plan["legend"]["export"] = (info or {}).get("legend")
        return out_path
    import ezdxf
    doc = ezdxf.readfile(str(arch_path))
    msp = doc.modelspace()
    f = state["f"]
    th = 0.18 / f
    for g in net.gas_offsets:
        for L in (f"MGA-{g}", f"MGA-{g}-SIZE"):
            if L not in doc.layers:
                doc.layers.add(L, color=ACI.get(g, 1))
    for L, c in (("MGA-TERMINAL", 1), ("MGA-AVSU", 2), ("MGA-VALVE", 2), ("MGA-PORT", 6), ("MGA-RISER", 6), ("MGA-SOURCE", 5)):
        if L not in doc.layers:
            doc.layers.add(L, color=c)
    # diameter per (floor, segment) per gas from calculation rows: map each centre-line segment to its section
    dia = _segment_diameters(calc, net)
    for fid, fn in net.floors.items():
        for e in fn["edges"]:
            for g in e["gases"]:
                dx, dy = net.gas_offsets[g]
                if e["level"] == "terminal":
                    a, b = e["pts"][0], e["pts"][-1]
                    pts = [(a[0] + dx, a[1] + dy), (b[0] + dx, b[1] + dy), (b[0], b[1])]
                    d = dia.get((g, fid, "T", e["demand"]))
                else:
                    pts = [(p[0] + dx, p[1] + dy) for p in e["pts"]]
                    d = dia.get((g, fid, _key(e["pts"])))
                for p, q in zip(pts, pts[1:]):
                    if math.dist(p, q) > 1e-9:
                        ln = msp.add_line(p, q, dxfattribs={"layer": f"MGA-{g}"})
                        ln.dxf.lineweight = lineweight(d)
        for x in state["demands"]:
            pass
    dem = {x.id: x for x in state["demands"]}
    for fid, fn in net.floors.items():
        for e in fn["edges"]:
            if e["level"] == "terminal":
                p = e["pts"][-1]
                msp.add_circle(p, 0.12 / f, dxfattribs={"layer": "MGA-TERMINAL"})
                msp.add_text(f"{e['demand']} {'/'.join(e['gases'])}", height=th, dxfattribs={"layer": "MGA-TERMINAL"}).set_placement((p[0] + 0.15 / f, p[1] + 0.15 / f))
    for z in plan["zones"]:
        x, y = z.get("avsu_cell_xy", z["avsu_xy"])
        msp.add_lwpolyline([(x - 0.3 / f, y - 0.2 / f), (x + 0.3 / f, y - 0.2 / f), (x + 0.3 / f, y + 0.2 / f), (x - 0.3 / f, y + 0.2 / f)],
                           close=True, dxfattribs={"layer": "MGA-AVSU"})
        msp.add_text(f"AVSU {z['id']} {z['department']} {'/'.join(z['gases'])}", height=th, dxfattribs={"layer": "MGA-AVSU"}).set_placement((x - 0.3 / f, y + 0.3 / f))
        # one isolation valve per gas, on that gas's pipe at the AVSU (the bundle offset point)
        for g in z["gases"]:
            if g in net.gas_offsets:
                dx, dy = net.gas_offsets[g]
                msp.add_point((x + dx, y + dy), dxfattribs={"layer": "MGA-VALVE"})
                msp.add_text(f"V {z['id']} {g}", height=th * 0.5, dxfattribs={"layer": "MGA-VALVE"}).set_placement((x + dx, y + dy))
    # v2.1: exact per-gas connection points of the riser on each floor and of the source (what the network joins)
    def port(kind, fid, xy, g):
        dx, dy = net.gas_offsets[g]
        msp.add_point((xy[0] + dx, xy[1] + dy), dxfattribs={"layer": "MGA-PORT"})
        msp.add_text(f"{kind} {fid} {g}", height=th * 0.5, dxfattribs={"layer": "MGA-PORT"}).set_placement((xy[0] + dx, xy[1] + dy))
    for fid, r in net.risers.items():
        for g in net.gas_offsets:
            port("RISER", fid, r["xy"], g)
    if net.source.get("cell_xy"):
        for g in net.gas_offsets:
            port("SOURCE", "-", net.source["cell_xy"], g)
    for fid, r in net.risers.items():
        msp.add_circle(r["xy"], 0.25 / f, dxfattribs={"layer": "MGA-RISER"})
        msp.add_text("RISER R1", height=th * 1.3, dxfattribs={"layer": "MGA-RISER"}).set_placement((r["xy"][0] + 0.3 / f, r["xy"][1] - 0.3 / f))
    if net.source.get("cell_xy"):
        s = net.source["cell_xy"]
        msp.add_circle(s, 0.4 / f, dxfattribs={"layer": "MGA-SOURCE"})
        msp.add_text("SOURCE (proposed)", height=th * 1.5, dxfattribs={"layer": "MGA-SOURCE"}).set_placement((s[0] + 0.5 / f, s[1]))
    # size labels: one per calculated section
    for g, gv in calc["gases"].items():
        for r in gv["rows"]:
            if r.get("diameter_mm") and r.get("_mid"):
                fid, (mx, my) = r["_mid"]
                dx, dy = net.gas_offsets[g]
                msp.add_text(f"{g} {r['diameter_mm']}", height=th * 0.8, dxfattribs={"layer": f"MGA-{g}-SIZE"}).set_placement((mx + dx, my + dy))
    doc.saveas(str(out_path))
    return out_path


def _key(pts):
    a, b = tuple(round(v, 4) for v in pts[0]), tuple(round(v, 4) for v in pts[-1])
    return (a, b) if a <= b else (b, a)


def _segment_diameters(calc, net):
    """(gas, floor, segment key) -> diameter, from the calculation's section membership (calc stores it)."""
    out = {}
    for g, gv in calc["gases"].items():
        for r in gv["rows"]:
            for fid, a, b in r.get("_segments", []):
                k = (a, b) if a <= b else (b, a)
                out[(g, fid, k)] = r.get("diameter_mm")
            if r.get("terminal"):
                out[(g, r["floor"], "T", r["terminal"])] = r.get("diameter_mm")
    return out


CHECK_LAYER = "MG-CHECK"
CHECK_RADIUS_M = 0.5


def check_marks(check, plan_items=None):
    """(text, where_m) of every located item of a run's check (validate/invariants.py): the invariant items and the
    outlets not routed, in the check's own order, then the plan items that carry a place (P-SHAFTLABEL; review I3),
    marked with their id up to the floor part."""
    marks = [(i["code"], i["where_m"]) for i in check.get("items") or [] if i.get("where_m")]
    marks += [(f"NOT ROUTED {x['id']}", x["where_m"]) for x in check.get("not_routed") or [] if x.get("where_m")]
    marks += [(_plan_code(u["id"], u.get("floor")), u["where_m"]) for u in plan_items or [] if u.get("where_m")]
    # fix wave: the places of the aggregated items (one per open position, wall crossing or run of unproved pipe)
    marks += [(_marker_text(m), m["where_m"]) for m in check.get("markers") or [] if m.get("where_m")]
    return marks


MARKER_TEXT = {"I-POSITIONS": "OPEN {id}", "I-WALLS": "WALL", "I-ENVELOPE": "ENVELOPE", "I-ASSUMED": "ASSUMED {id}"}
# fix-wave re-review N1: the many places of the aggregated "confirm" items go on their own layer per kind, in a muted
# colour (ACI 8, dark grey), so that the engineer can freeze or isolate them; MG-CHECK (red) keeps what needs action:
# outlets not routed, I-STOPPED, I-ORPHAN, plan items, invariant items with a place, and fix-level markers (a wall
# crossing against the policy, pipe outside the building). MG-CHECK-FAIL (rule book) is a different layer, never touched.
# engine 4.1: terminals a general rule settled (I-ASSUMED) on MG-CHECK-ASSUMED, grey as well
MARKER_LAYER_OF = {"I-WALLS": "MG-CHECK-WALL", "I-POSITIONS": "MG-CHECK-OPEN", "I-ENVELOPE": "MG-CHECK-ENVELOPE",
                   "I-ASSUMED": "MG-CHECK-ASSUMED"}
MARKER_LAYERS = {"MG-CHECK-WALL": 8, "MG-CHECK-OPEN": 8, "MG-CHECK-ENVELOPE": 8, "MG-CHECK-ASSUMED": 8}
CHECK_COLOR = 1


def _marker_text(m):
    if m.get("text"):                     # 4.1: the marker names itself (ASSUMED / EXCLUDED / DUPLICATE / NOT READ)
        return m["text"]
    return MARKER_TEXT.get(m.get("code"), "{code}").format(id=m.get("id"), code=m.get("code"))


def marker_layer(m):
    """The layer a marker of check["markers"] is drawn on (N1): MG-CHECK for a fix-level one, else its kind's layer."""
    return CHECK_LAYER if m.get("level") == "fix" else MARKER_LAYER_OF.get(m.get("code"), CHECK_LAYER)


def check_marks_on_layers(check, plan_items=None):
    """(layer, text, where_m) of every mark, in the order of check_marks."""
    n = len(check_marks({k: v for k, v in check.items() if k != "markers"}, plan_items))
    out = [(CHECK_LAYER, t, w) for t, w in check_marks(check, plan_items)]
    located = [m for m in check.get("markers") or [] if m.get("where_m")]
    for i, m in enumerate(located):
        out[n + i] = (marker_layer(m),) + out[n + i][1:]
    return out


def _plan_code(uid, floor):
    uid = str(uid)
    return uid.split(f"-{floor}-")[0] if floor and f"-{floor}-" in uid else uid


def add_check_markers(dxf_path, check, f, plan_items=None, clear=False):
    """Task M: draw each located item on the OUTPUT drawing, layer MG-CHECK (N1: or its kind's muted layer): a circle of 0.5 m and its short code,
    where the engineer fixes it (MG-ROUTE line, then recalculate). Nothing is written when no item has a place, so a
    clean run's DXF is unchanged. The input drawing is never opened for writing. ``clear`` (a resumed run writing into
    a DXF that may already carry markers) removes the earlier MG-CHECK entities first (review M4)."""
    marks = check_marks_on_layers(check, plan_items)
    if not marks and not clear:
        return 0
    import ezdxf
    doc = ezdxf.readfile(str(dxf_path))
    msp = doc.modelspace()
    ours = {CHECK_LAYER} | set(MARKER_LAYERS)            # exactly these layers (never MG-CHECK-FAIL or a wildcard)
    old = [e for e in msp if e.dxf.layer in ours] if clear else []
    for e in old:
        msp.delete_entity(e)
    if not marks:
        if old:
            doc.saveas(str(dxf_path))
        return 0
    for lay in sorted({m[0] for m in marks}):
        if lay not in doc.layers:
            doc.layers.add(lay, color=MARKER_LAYERS.get(lay, CHECK_COLOR))
    r, th = CHECK_RADIUS_M / f, 0.25 / f
    for lay, text, (x, y) in marks:
        c = (x / f, y / f)
        msp.add_circle(c, r, dxfattribs={"layer": lay})
        msp.add_text(text, height=th, dxfattribs={"layer": lay}).set_placement((c[0] + r, c[1] + r))
    doc.saveas(str(dxf_path))
    return len(marks)
