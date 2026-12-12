"""DXF export in the engineer's drafting style (v3.0, equipment mode).

What his drawings show (config/learned_style.json, measured on three of his drawings):
  * each gas on its own layer named by the gas (O2, N2O, MA4, MA7, VAC, AGSS, CO2): the drawing's own layer
    when it exists (its colour is kept), otherwise created with his colours (O2 4, N2O 5, MA4 1, MA7 3, VAC 2,
    AGSS 6, CO2 31);
  * gases parallel at 0.10 m in a fixed order;
  * one diameter label per pipe section: a MULTILEADER on layer "Copper pipe size text", font Arial Narrow,
    0.09 m text, one line per gas "{GAS}{pad}{DN} mm" (AGSS written AGS), arrow on the pipe, text beside it.
Owner's choice (2026-12-03): line weight grows with the diameter (R-16 table; ``lineweight_by_diameter``).
Traceability: every added pipe carries XDATA ``MEDGAS`` = (pipe, gas, floor, zone, level); checks read the
network through that tag. Machine points for the independent check stay on MGA-PORT / MGA-VALVE (layer off).
Anything the router could not do without breaking a rule is marked in red on ``MG-CHECK-FAIL`` with its reason.
"""
from __future__ import annotations

import math
from collections import defaultdict

R16 = [(12, 18), (15, 25), (22, 35), (28, 50), (35, 60), (42, 70), (54, 90), (76, 120), (108, 158), (10**6, 200)]
COLOURS = {"O2": 4, "N2O": 5, "MA4": 1, "MA7": 3, "VAC": 2, "AGSS": 6, "CO2": 31}
LABEL_ORDER = ["O2", "N2O", "MA4", "SA7", "CO2", "AGSS", "VAC"]
PADS = {"O2": 4, "N2O": 2, "MA4": 1, "MA7": 1, "VAC": 2, "AGS": 1, "CO2": 1}


def layer_name(gas):
    return "MA7" if gas == "SA7" else gas


def label_token(gas):
    return {"SA7": "MA7", "AGSS": "AGS"}.get(gas, gas)


def r16(d):
    return 13 if d is None else next(w for lim, w in R16 if d <= lim)


def label_text(sizes):
    """sizes: gas -> diameter mm. One line per gas in the engineer's order and spacing."""
    lines = []
    for g in LABEL_ORDER:
        if g in sizes and sizes[g]:
            t = label_token(g)
            dn = sizes[g]
            dn = int(dn) if float(dn).is_integer() else dn
            lines.append(f"{t}{' ' * PADS.get(t, 1)}{dn} mm")
    return "\n".join(lines)


def _gas_layers(doc, gases, style):
    cols = dict(COLOURS, **{k: v for k, v in (style.get("layer_colors") or {}).items() if isinstance(v, int)})
    rule = style.get("rule_layers") or {}
    out = {}
    for g in gases:
        if g in rule:                                    # engineer rule: exact layer (and colour) of this gas
            name, col = rule[g]
            if name not in doc.layers:
                doc.layers.add(name, color=col or cols.get(layer_name(g), 7))
            elif col:
                doc.layers.get(name).color = col
            out[g] = name
            continue
        name = layer_name(g)
        hit = next((L.dxf.name for L in doc.layers if L.dxf.name.upper() == name), None)
        if hit is None:
            doc.layers.add(name, color=cols.get(name, 7))
            hit = name
        out[g] = hit
    return out


def _clear(sp, x, y):
    """True where a pipe may be drawn: a cell of the building (a room region or other inside space) that is not a
    wall, not structure and not a region read as outside. Same reading as the routing grid's."""
    c = int((x - sp.origin[0]) // sp.cell); r = int((y - sp.origin[1]) // sp.cell)
    if not (0 <= r < sp.inside.shape[0] and 0 <= c < sp.inside.shape[1]):
        return False
    lab = int(sp.labels[r, c])
    region = sp.regions.get(f"R{lab}")
    inside = (bool(sp.inside[r, c]) or lab > 0) and getattr(region, "kind", None) not in ("outside", "exterior")
    return inside and not bool(sp.barrier[r, c]) and not bool(sp.structure[r, c])


def fitted_offset(sp, xy, off, scales=(1.0, 0.5, 0.25, 0.0)):
    """v3.2: the drawing offset of one gas at one network point, reduced where the bundle does not fit. The gases are
    drawn side by side around the routed centre line; beside a wall the outer gas of v3.1 was drawn inside the wall or
    beyond it. The largest of `scales` for which the whole way from the point to its offset position is clear (inside
    the building, no wall, no structure) is used; 0 puts the gas on the centre line. A point that is itself on a
    wall cell (a door opening, a unit on the wall) is not the offset's doing and keeps the full offset."""
    if sp is None or not _clear(sp, xy[0], xy[1]):
        return (off[0], off[1])
    n = max(2, int(math.hypot(off[0], off[1]) / (sp.cell / 2.0)) + 1)
    for s in scales:
        if all(_clear(sp, xy[0] + off[0] * s * k / n, xy[1] + off[1] * s * k / n) for k in range(1, n + 1)):
            return (round(off[0] * s, 6), round(off[1] * s, 6))
    return (0.0, 0.0)


def terminal_gas_points(pts, off):
    """v3.2: the drawn points of one gas on the last piece to a unit. `pts` is the centre line: routed end, (corner on
    the unit's wall line), unit. The first point takes the gas's whole drawing offset; the unit's point takes none.
    A corner lies on the wall the unit hangs on, so there the part of the offset that points past the unit (along
    the drop direction, into the wall) is dropped and only the sideways part is kept. v3.1 applied the whole offset
    there, which pushed the outer gases through the wall."""
    dx, dy = off
    out = [(round(pts[0][0] + dx, 6), round(pts[0][1] + dy, 6))]
    if len(pts) >= 3:
        ux, uy = pts[1][0] - pts[0][0], pts[1][1] - pts[0][1]
        n = math.hypot(ux, uy)
        ux, uy = (ux / n, uy / n) if n > 1e-12 else (0.0, 0.0)
        past = max(0.0, dx * ux + dy * uy)
        for p in pts[1:-1]:
            out.append((round(p[0] + dx - past * ux, 6), round(p[1] + dy - past * uy, 6)))
    out.append((float(pts[-1][0]), float(pts[-1][1])))
    return out


def resolve_offsets(floors, gas_offsets, fit, tol, node=lambda p: (round(p[0], 4), round(p[1], 4)), rounds=8):
    """v3.2: {(floor, node, gas): offset} for every network node, with the fitted (possibly reduced) offset of
    ``fit(floor, node, gas)`` wherever that is safe. Reducing the offset at one node moves that gas's line there; if
    its end then lies on a line of the same gas that the network does not join it to, two pipes would read as
    connected (a branch joined to the main beside its valve). Such a reduction is taken back to the full offset, at
    that node and at the reduced ends of the line it touched, until none is left. With every offset full the lines
    are the parallel copies of v3.1, which never touch. ``floors``: {floor: [edge]}; ``tol`` in drawing units."""
    from shapely.geometry import LineString, Point
    from shapely.strtree import STRtree
    off = {}
    for fid, edges in floors.items():
        for e in edges:
            for g in e["gases"]:
                for p in (e["pts"][:1] if e["level"] == "terminal" else e["pts"]):
                    k = (fid, node(p), g)
                    if k not in off:
                        off[k] = tuple(fit(fid, node(p), g))
    full = lambda k: (gas_offsets[k[2]][0], gas_offsets[k[2]][1])
    for _ in range(rounds):
        changed = False
        for fid, edges in floors.items():
            for g in sorted({g for e in edges for g in e["gases"]}):
                segs = []                                     # (a, b, nodes it belongs to)
                for e in edges:
                    if g not in e["gases"]:
                        continue
                    if e["level"] == "terminal":
                        n0 = node(e["pts"][0])
                        pts = terminal_gas_points(e["pts"], off[(fid, n0, g)])
                        segs += [(p, q, (n0,)) for p, q in zip(pts, pts[1:]) if math.dist(p, q) > 1e-9]
                    else:
                        ns = [node(p) for p in e["pts"]]
                        pts = [(n[0] + off[(fid, n, g)][0], n[1] + off[(fid, n, g)][1]) for n in ns]
                        segs += [(p, q, (a, b)) for p, q, a, b in zip(pts, pts[1:], ns, ns[1:]) if math.dist(p, q) > 1e-9]
                if not segs:
                    continue
                geoms = [LineString([a, b]) for a, b, _ in segs]
                tree = STRtree(geoms)
                revert = set()
                for a, b, ns in segs:
                    for P, n in ((a, ns[0]), (b, ns[-1])):
                        pt = Point(P)
                        for i in tree.query(pt.buffer(tol)):
                            if n in segs[i][2] or geoms[i].distance(pt) > tol:
                                continue
                            revert |= {(fid, m, g) for m in (n,) + tuple(segs[i][2]) if (fid, m, g) in off and off[(fid, m, g)] != full((fid, m, g))}
                for k in sorted(revert):
                    off[k] = full(k); changed = True
        if not changed:
            break
    return off


def riser_tails(riser, gas_offsets, gases, min_len=1e-6, fit=None):
    """v3.2: {gas: (start, end)} of the last piece of each gas at a riser: from that gas's line at the routing cell
    (cell + the gas offset) to the centre of the circle the engineer drew for the gas. The routing cell is the
    nearest passable cell to the shaft, which can be metres from the circles; the pipe must end on the circle.
    A gas with no drawn circle gets no tail (nothing is invented)."""
    out = {}
    for g in gases:
        c = (riser.get("by_gas") or {}).get(g)
        if c is None or g not in gas_offsets:
            continue
        dx, dy = fit(riser["xy"], g) if fit else gas_offsets[g]
        a = (round(riser["xy"][0] + dx, 6), round(riser["xy"][1] + dy, 6))
        b = (float(c[0]), float(c[1]))
        if math.dist(a, b) > min_len:
            out[g] = (a, b)
    return out


def tail_length(riser):
    """Length (drawing units) the riser tail adds to a gas path on this floor: routing cell to the drawn circles'
    centre. One figure for all gases, so the calculation stays one length per section."""
    c = list((riser.get("by_gas") or {}).values())
    if not c:
        return 0.0
    return math.dist(riser["xy"], (sum(p[0] for p in c) / len(c), sum(p[1] for p in c) / len(c)))


def drawing_offsets(state, net):
    """Resolve drawing offsets once per node, using identical rules for inspection and export."""
    f = state["f"]
    spaces = state.get("spaces") or {}

    from ..generate.router import _node

    _fit = resolve_offsets({fid: fn["edges"] for fid, fn in net.floors.items()}, net.gas_offsets,
                           fit=lambda fid, p, g: fitted_offset(spaces.get(fid), p, net.gas_offsets[g]), tol=0.005 / f, node=_node)

    def goff(fid, p, g):
        """v3.2: one offset per (floor, network node, gas), used for lines, valve points, ports and riser tails alike.
        The point is first brought to the network's own node rounding: the riser and AVSU points are stored
        unrounded, and two spellings of one node must not get two offsets."""
        k = (fid, _node(p), g)
        if k not in _fit:
            _fit[k] = fitted_offset(spaces.get(fid), k[1], net.gas_offsets[g])
        return _fit[k]
    return goff


def pipe_points(edge, fid, gas, goff):
    """Actual gas-line vertices, including the final unshifted point of a terminal."""
    if edge["level"] == "terminal":
        return terminal_gas_points(edge["pts"], goff(fid, edge["pts"][0], gas))
    return [(p[0] + off[0], p[1] + off[1]) for p in edge["pts"] for off in (goff(fid, p, gas),)]


def export_engineer(arch_path, out_path, state, plan, net, calc, style=None, lineweight_by_diameter=True,
                    label_offset_m=(-0.8, -0.6)):
    import ezdxf
    from ezdxf.math import Vec2
    from .dxf_out import _key, _segment_diameters
    style = dict(style or {}, **(plan.get("drafting") or {}))
    lab = style.get("rule_label") or {}
    if "rule_lineweight_by_diameter" in style:
        lineweight_by_diameter = style["rule_lineweight_by_diameter"]
    doc = ezdxf.readfile(str(arch_path))
    msp = doc.modelspace()
    f = state["f"]
    if "MEDGAS" not in doc.appids:
        doc.appids.new("MEDGAS")
    gl = _gas_layers(doc, list(net.gas_offsets), style)
    LBL, FAIL = lab.get("layer", "Copper pipe size text"), "MG-CHECK-FAIL"
    MACHINE = ("MGA-PORT", "MGA-VALVE", "MGA-TERMINAL", "MGA-AVSU", "MGA-RISER", "MGA-SOURCE")
    for L, c in [(LBL, 7), (FAIL, 1)] + [(m, 8) for m in MACHINE]:
        if L not in doc.layers:
            doc.layers.add(L, color=c)
    for L in MACHINE:                                    # machine-readable markers for the checks: hidden layers
        doc.layers.get(L).off()
    font = lab.get("font", "Arial Narrow")
    if font not in doc.styles:
        doc.styles.new(font, dxfattribs={"font": "arialn.ttf" if font == "Arial Narrow" else f"{font}.ttf"})
    if lineweight_by_diameter:
        doc.header["$LWDISPLAY"] = 1
    dia = _segment_diameters(calc, net)
    goff = drawing_offsets(state, net)
    spaces = state.get("spaces") or {}
    for fid, fn in net.floors.items():
        for e in fn["edges"]:
            for g in e["gases"]:
                pts = pipe_points(e, fid, g, goff)
                key = (g, fid, "T", e["demand"]) if e["level"] == "terminal" else (g, fid, _key(e["pts"]))
                d = dia.get(key)
                for p, q in zip(pts, pts[1:]):
                    if math.dist(p, q) > 1e-9:
                        ln = msp.add_line(p, q, dxfattribs={"layer": gl[g]})
                        if lineweight_by_diameter:
                            ln.dxf.lineweight = r16(d)
                        ln.set_xdata("MEDGAS", [(1000, "pipe"), (1000, g), (1000, fid), (1000, str(e.get("zone") or "")), (1000, e["level"])])
    for fid, r in net.risers.items():                   # v3.2: each gas ends on its own drawn riser circle
        used = {g for e in net.floors.get(fid, {}).get("edges", []) for g in e["gases"]}
        if fid == plan["source"]["floor"]:
            used |= {g for z in plan["zones"] for g in z["gases"]}
        for g, (a, b) in sorted(riser_tails(r, net.gas_offsets, [g for g in net.gas_offsets if g in used], fit=lambda p, g, fid=fid: goff(fid, p, g)).items()):
            ln = msp.add_line(a, b, dxfattribs={"layer": gl[g]})
            ln.set_xdata("MEDGAS", [(1000, "pipe"), (1000, g), (1000, fid), (1000, ""), (1000, "riser-tail")])
    th = float(lab.get("text_height_m", 0.09)) / f
    for fid, fn in net.floors.items():                  # each outlet's connection point (what the checks look for)
        for e in fn["edges"]:
            if e["level"] == "terminal":
                p = e["pts"][-1]
                msp.add_circle(p, 0.12 / f, dxfattribs={"layer": "MGA-TERMINAL"})
                msp.add_text(f"{e['demand']} {'/'.join(e['gases'])}", height=th, dxfattribs={"layer": "MGA-TERMINAL"}).set_placement((p[0] + 0.15 / f, p[1] + 0.15 / f))
    # per-gas valve points at each AVSU and riser/source ports (what the independent check attaches to)
    for z in plan["zones"]:
        x, y = z.get("avsu_cell_xy", z["avsu_xy"])
        msp.add_lwpolyline([(x - 0.3 / f, y - 0.2 / f), (x + 0.3 / f, y - 0.2 / f), (x + 0.3 / f, y + 0.2 / f), (x - 0.3 / f, y + 0.2 / f)],
                           close=True, dxfattribs={"layer": "MGA-AVSU"})
        msp.add_text(f"AVSU {z['id']} {z['department']} {'/'.join(z['gases'])}", height=th, dxfattribs={"layer": "MGA-AVSU"}).set_placement((x - 0.3 / f, y + 0.3 / f))
        for g in z["gases"]:
            # The pipe can pass the box without an installed valve for that gas.
            if g in net.gas_offsets and g not in z.get("gases_past_box", ()):
                dx, dy = goff(z["floor"], (x, y), g)
                msp.add_point((x + dx, y + dy), dxfattribs={"layer": "MGA-VALVE"})
                msp.add_text(f"V {z['id']} {g}", height=th, dxfattribs={"layer": "MGA-VALVE"}).set_placement((x + dx, y + dy))

    def port(kind, fid, xy, g, on=None):
        dx, dy = goff(on or fid, xy, g) if (on or fid) in spaces else net.gas_offsets[g]
        msp.add_point((xy[0] + dx, xy[1] + dy), dxfattribs={"layer": "MGA-PORT"})
        msp.add_text(f"{kind} {fid} {g}", height=th, dxfattribs={"layer": "MGA-PORT"}).set_placement((xy[0] + dx, xy[1] + dy))
    for fid, r in net.risers.items():
        for g in net.gas_offsets:
            port("RISER", fid, r["xy"], g)
    if net.source.get("cell_xy"):
        for g in net.gas_offsets:
            port("SOURCE", "-", net.source["cell_xy"], g, on=plan["source"]["floor"])
    for fid, r in net.risers.items():
        msp.add_circle(r["xy"], 0.25 / f, dxfattribs={"layer": "MGA-RISER"})
        msp.add_text("RISER R1", height=th, dxfattribs={"layer": "MGA-RISER"}).set_placement((r["xy"][0] + 0.3 / f, r["xy"][1] - 0.3 / f))
    if net.source.get("cell_xy"):
        sx = net.source["cell_xy"]
        msp.add_circle(sx, 0.4 / f, dxfattribs={"layer": "MGA-SOURCE"})
        msp.add_text("SOURCE", height=th, dxfattribs={"layer": "MGA-SOURCE"}).set_placement((sx[0] + 0.5 / f, sx[1]))
    # machine size labels per gas and section (hidden): the Excel <-> DXF consistency check reads them
    for g, gv in calc["gases"].items():
        L = f"MGA-{g}-SIZE"
        if L not in doc.layers:
            doc.layers.add(L, color=8); doc.layers.get(L).off()
        for r in gv["rows"]:
            if r.get("diameter_mm") and r.get("_mid") and g in net.gas_offsets:
                fid, (mx, my) = r["_mid"]
                dx, dy = net.gas_offsets[g]
                msp.add_text(f"{g} {r['diameter_mm']}", height=th, dxfattribs={"layer": L}).set_placement((mx + dx, my + dy))
    # diameter labels: one per centre-line section, every gas of the bundle in one label
    groups = defaultdict(dict)
    q = 0.05 / f
    for g, gv in calc["gases"].items():
        for r in gv["rows"]:
            if r.get("diameter_mm") and r.get("_mid"):
                fid, (mx, my) = r["_mid"]
                groups[(fid, round(mx / q), round(my / q))].update({g: r["diameter_mm"], "_xy": (mx, my)})
    n_lbl = n_fallback = 0
    legend_info = None
    if plan.get("legend_mode"):                          # 5.0: placed labels, standard blocks and markers of the legend mode
        from .legend_draw import draw as _legend_draw
        legend_info = _legend_draw(doc, msp, state, plan, net, calc, label_text, None)
        n_lbl = legend_info["labels"]["placed"]
        groups = {}
    for key in sorted(groups):
        sizes = groups[key]
        mx, my = sizes.pop("_xy")
        o = net.gas_offsets.get("O2") or next(iter(net.gas_offsets.values()))
        arrow = (mx + o[0], my + o[1])
        text_pt = (arrow[0] + label_offset_m[0] / f, arrow[1] + label_offset_m[1] / f)
        content = label_text(sizes)
        if not content:
            continue
        kind = add_label(msp, content, arrow, text_pt, th, LBL, font)
        n_fallback += kind == "mtext"
        n_lbl += 1
    # what the router could not do within the rules: red marker + reason, for the engineer to decide
    dem = {x.id: x for x in state["demands"]}
    n_fail = 0
    for fid, fn in net.floors.items():
        for fl in fn["failures"]:
            if fl.get("demand") in dem:
                pts = [dem[fl["demand"]].xy]
            elif fl.get("zone"):
                pts = [z["avsu_xy"] for z in plan["zones"] if z["id"] == fl["zone"]]
            else:                                        # a floor-level failure (e.g. no riser): mark every AVSU there
                pts = [z["avsu_xy"] for z in plan["zones"] if z["floor"] == fid] or [(plan["risers"].get(fid) or {}).get("xy")]
            for p in [q for q in pts if q]:
                msp.add_circle(p, 0.5 / f, dxfattribs={"layer": FAIL, "color": 1})
                msp.add_text(f"{fl.get('what', '')}: {fl.get('reason', '')}"[:120], height=th * 2,
                             dxfattribs={"layer": FAIL, "color": 1}).set_placement((p[0] + 0.6 / f, p[1]))
                n_fail += 1
    for v in plan.get("rule_violations", []):          # engineer rules broken where no compliant route existed
        p = v["xy"]
        msp.add_circle(p, 0.5 / f, dxfattribs={"layer": FAIL, "color": 1})
        msp.add_text(f"{v['rule']}: {v['what']}"[:120], height=th * 2, dxfattribs={"layer": FAIL, "color": 1}).set_placement((p[0] + 0.6 / f, p[1]))
        n_fail += 1
    doc.saveas(str(out_path))
    return {"labels": n_lbl, "labels_as_mtext": n_fallback, "fail_markers": n_fail, "layers": gl, "legend": legend_info}


def add_label(msp, content, arrow, text_pt, th, layer, font):
    """One diameter label: MULTILEADER as the engineer draws it; if ezdxf cannot build it, the half-built entity
    is removed and an MTEXT with a leader line is drawn instead. Returns "multileader" or "mtext"."""
    import ezdxf
    from ezdxf.math import Vec2
    from ezdxf.render import mleader
    ml = None
    try:
        ml = msp.add_multileader_mtext("Standard", dxfattribs={"layer": layer})
        ml.set_content(content, char_height=th, alignment=mleader.TextAlignment.left, style=font)
        if hasattr(ml, "set_arrow_properties"):
            ml.set_arrow_properties(size=th)
        if hasattr(ml, "set_connection_properties"):
            ml.set_connection_properties(landing_gap=th * 0.3, dogleg_length=th * 2)
        ml.add_leader_line(mleader.ConnectionSide.right, [Vec2(arrow)])
        ml.build(insert=Vec2(text_pt))
        return "multileader"
    except (ezdxf.DXFError, ValueError) :
        ent = getattr(ml, "multileader", None)
        if ent is not None and ent.is_alive:
            msp.delete_entity(ent)
        m = msp.add_mtext(content.replace("\n", "\\P"), dxfattribs={"layer": layer, "char_height": th, "style": font})
        m.set_location(text_pt)
        msp.add_line(arrow, text_pt, dxfattribs={"layer": layer})
        return "mtext"
