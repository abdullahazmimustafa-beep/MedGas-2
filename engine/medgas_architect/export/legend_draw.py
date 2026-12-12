"""What the legend mode adds to the output drawing (engine 5.0): the accepted standard blocks, placed labels, markers.

Called by ``export.engineer_style.export_engineer`` when the plan is a legend-mode plan. Everything added is traceable:
own layers and XDATA ``MEDGAS``.
  MG-UNIT            accepted terminal units inserted from the legend (not those already drawn)
  MG-VALVE-BOX       accepted valve boxes
  MG-LABEL           one diameter label per section (export/labels.py)
  MG-CHECK-ASSUMED   "ASSUMED" beside a unit whose place was assumed; "LEARNED" beside one that rests on a learned answer
  MG-CHECK-FAIL      a red ring at every unit that misses a service, with the reason
  MG-ASSUMED-ROOM    5.2: the centre line of every piece routed outside the strict rules, one layer per level, beside the
  MG-ASSUMED-WALL    gas-layer lines (which stay, so the calculation and the checks read them as before); a ring and
  MG-ASSUMED-DIRECT  "WALL" at every wall crossing (on the layer of the level that made it)
"""
from __future__ import annotations

import math

from . import labels as LB

UNIT_LAYER, BOX_LAYER, ASSUMED_LAYER, FAIL_LAYER = "MG-UNIT", "MG-VALVE-BOX", "MG-CHECK-ASSUMED", "MG-CHECK-FAIL"
ROUTE_LAYERS = {"room": ("MG-ASSUMED-ROOM", 30), "wall": ("MG-ASSUMED-WALL", 6), "direct": ("MG-ASSUMED-DIRECT", 1)}   # 5.2: level -> layer, colour


def _definitions(doc, names):
    """Import the legend definitions the drawing lacks; return {name: (centre x, centre y, long-axis angle)} in legend units."""
    import ezdxf
    from ezdxf.addons import Importer
    from ..legend import library, fingerprint as FP
    from ..understand.extract import obb_of
    src = ezdxf.readfile(str(library.dxf_path()))
    need = [n for n in names if n not in doc.blocks]
    if need:
        imp = Importer(src, doc)
        for n in need:
            imp.import_block(n, rename=False)
        imp.finalize()
    geo = {}
    for n in names:
        pts = FP.geometry_points(list(src.blocks.get(n)))
        cx, cy, lo, sh, ang = obb_of(pts) if len(pts) >= 3 else (0.0, 0.0, 0.0, 0.0, 0.0)
        geo[n] = (cx, cy, ang)
    return geo


def _insert(msp, name, geo, xy, angle, scale, layer, xdata):
    cx, cy, a0 = geo[name]
    rot = math.radians(angle - a0)
    px = (cx * math.cos(rot) - cy * math.sin(rot)) * scale
    py = (cx * math.sin(rot) + cy * math.cos(rot)) * scale
    ref = msp.add_blockref(name, (xy[0] - px, xy[1] - py), dxfattribs={"layer": layer, "rotation": angle - a0, "xscale": scale, "yscale": scale, "zscale": scale})
    ref.set_xdata("MEDGAS", [(1000, v) for v in xdata])
    return ref


def sections_of(net, calc, label_text):
    """One section per calculated centre-line piece: the straight network segment its middle lies on, with its sizes."""
    q = {}
    for g, gv in calc["gases"].items():
        for r in gv["rows"]:
            if r.get("diameter_mm") and r.get("_mid"):
                fid, (mx, my) = r["_mid"]
                q.setdefault((fid, round(mx, 3), round(my, 3)), {})[g] = r["diameter_mm"]
    segs = {}
    for fid, fn in net.floors.items():
        for e in fn["edges"]:
            for a, b in zip(e["pts"], e["pts"][1:]):
                segs.setdefault(fid, []).append((a, b))
    hw = max((max(abs(o[0]), abs(o[1])) for o in net.gas_offsets.values()), default=0.0)
    out = []
    for (fid, mx, my) in sorted(q):
        text = label_text(dict(q[(fid, mx, my)]))
        if not text:
            continue
        best = None
        for a, b in segs.get(fid, []):
            dx, dy = b[0] - a[0], b[1] - a[1]
            L2 = dx * dx + dy * dy
            if L2 <= 1e-18:
                continue
            t = max(0.0, min(1.0, ((mx - a[0]) * dx + (my - a[1]) * dy) / L2))
            d = math.hypot(a[0] + t * dx - mx, a[1] + t * dy - my)
            if best is None or d < best[0] - 1e-9:
                best = (d, a, b)
        if best is None:
            continue
        out.append({"key": f"{fid}|{mx}|{my}", "a": tuple(best[1]), "b": tuple(best[2]), "text": text, "half_width": hw})
    return out


def new_boxes(boxes):
    """Keep original symbols. Older saved plans only had descriptive provenance."""
    return [b for b in boxes if b.get("accepted") and
            not b.get("drawn", str(b.get("block_basis", "")).startswith("drawn valve box"))]


def _obstacles(msp, lib, margin):
    """Actual tagged pipe geometry and standard symbols, including unused boxes.

    Compute a local extent once per definition. Project its four corners through
    each INSERT transform, including rotations, mirroring and nonzero base points.
    """
    from ezdxf import bbox
    local = {}
    for e in msp:
        if e.dxftype() == "LINE" and e.has_xdata("MEDGAS"):
            tag = e.get_xdata("MEDGAS")
            if tag and tag[0].value == "pipe":
                a, b = e.dxf.start, e.dxf.end
                yield (min(a.x, b.x) - margin, min(a.y, b.y) - margin,
                       max(a.x, b.x) + margin, max(a.y, b.y) + margin)
        elif e.dxftype() == "INSERT" and e.dxf.name in lib.by_name:
            name = e.dxf.name
            if name not in local:
                block = e.block()
                local[name] = bbox.extents(block, fast=True) if block is not None else None
            bb = local[name]
            if bb is None or not bb.has_data:
                continue
            lo, hi = bb.extmin, bb.extmax
            for instance in (e.multi_insert() if e.mcount > 1 else (e,)):
                transform = instance.matrix44()
                pts = [transform.transform((x, y, 0)) for x in (lo.x, hi.x) for y in (lo.y, hi.y)]
                yield (min(p.x for p in pts), min(p.y for p in pts), max(p.x for p in pts), max(p.y for p in pts))


def draw(doc, msp, state, plan, net, calc, label_text, font=None):
    L = plan["legend"]
    f = state["f"]
    from ..legend import library
    lib = library.load()
    scale = lib.unit_m / f
    for name, colour in ((UNIT_LAYER, 4), (BOX_LAYER, 4), (ASSUMED_LAYER, 8), (FAIL_LAYER, 1)):
        if name not in doc.layers:
            doc.layers.add(name, color=colour)
    units = [u for u in L["units"] if not u.get("drawn")]
    boxes = new_boxes(L["valve_boxes"])
    geo = _definitions(doc, sorted({u["block"] for u in units} | {b["block"] for b in boxes}))
    th = LB.text_height(f, scale=L.get("scale"), room_text_heights=L.get("room_text_heights"))
    h = th["height"]
    blocks = []
    for u in units:
        _insert(msp, u["block"], geo, u["xy"], u["angle"], scale, UNIT_LAYER,
                ["unit", u["id"], u["block"], u["basis"], "learned" if u.get("learned") else "answered"])
        blocks.append(tuple(u["bbox"]))
        tags = (["ASSUMED"] if u.get("assumed") else []) + (["LEARNED"] if u.get("learned") else [])
        if tags:
            msp.add_text(" ".join(tags) + " " + u["id"], height=h, dxfattribs={"layer": ASSUMED_LAYER}).set_placement((u["bbox"][0], u["bbox"][3] + 0.3 * h))
    for u in L["units"]:
        if u.get("drawn"):
            blocks.append(tuple(u["bbox"]))
    zone_xy = {z["id"]: z.get("avsu_cell_xy", z["avsu_xy"]) for z in plan["zones"]}
    for b in L["valve_boxes"]:
        if not b.get("accepted"):
            continue
        xy = b["xy"]
        if b in boxes:
            xy = zone_xy.get(b["id"], xy)
            _insert(msp, b["block"], geo, xy, 0.0, scale, BOX_LAYER, ["valve box", b["id"], b["block"], ",".join(b["gases"])])
        lo, sh = (v / f for v in lib.by_name[b["block"]]["fingerprint"]["size_m"])
        blocks.append((xy[0] - lo / 2, xy[1] - sh / 2, xy[0] + lo / 2, xy[1] + sh / 2))
    res = LB.place_labels(sections_of(net, calc, label_text), blocks, h, f,
                          obstacles=_obstacles(msp, lib, margin=h * 0.12))
    LB.draw(msp, doc, res, h, font)
    failed = {fl.get("demand") for fn in net.floors.values() for fl in fn["failures"]}
    n_fail = 0
    for it in (L.get("completeness") or {}).get("items", []):
        if it.get("code") != "C-UNIT" or it["unit"] in failed:
            continue                               # router failures already carry their red ring (engineer_style)
        p = (it["where_m"][0] / f, it["where_m"][1] / f)
        msp.add_circle(p, 0.5 / f, dxfattribs={"layer": FAIL_LAYER, "color": 1})
        msp.add_text(f"{it['unit']}: {it['reason']}"[:120], height=2 * h, dxfattribs={"layer": FAIL_LAYER, "color": 1}).set_placement((p[0] + 0.6 / f, p[1]))
        n_fail += 1
    assumed = draw_assumed(doc, msp, net, f, h)
    return {"units_inserted": len(units), "valve_boxes_inserted": len(boxes), "labels": res["summary"], "label_height": th, "assumed": assumed,
            "omitted_details": res["omitted"],
            "omitted_labels": [o["key"] for o in res["omitted"]], "fail_markers": n_fail,
            "label_boxes": [list(p["box"]) for p in res["placed"]], "block_boxes": [list(b) for b in blocks]}


def draw_assumed(doc, msp, net, f, h):
    """5.2: every network piece routed outside the strict rules, again on its level's layer (traceable: XDATA MEDGAS
    "assumed route", level, floor, zone), and every wall crossing marked. Returns the counts per layer."""
    out = {"pieces": {}, "crossings": 0}
    used = set()
    for fid, fn in net.floors.items():
        for e in fn["edges"]:
            lvl = e.get("route")
            if lvl not in ROUTE_LAYERS or len(e["pts"]) < 2:
                continue
            name, col = ROUTE_LAYERS[lvl]
            if name not in used and name not in doc.layers:
                doc.layers.add(name, color=col)
            used.add(name)
            pl = msp.add_lwpolyline([tuple(p[:2]) for p in e["pts"]], dxfattribs={"layer": name, "color": col})
            pl.set_xdata("MEDGAS", [(1000, "assumed route"), (1000, lvl), (1000, str(fid)), (1000, str(e.get("zone") or ""))])
            out["pieces"][name] = out["pieces"].get(name, 0) + 1
        for c in (fn.get("routes") or {}).get("crossings") or []:
            name, col = ROUTE_LAYERS.get(c["level"], ROUTE_LAYERS["wall"])
            if name not in doc.layers:
                doc.layers.add(name, color=col)
            msp.add_circle(tuple(c["xy"]), 0.35 / f, dxfattribs={"layer": name, "color": col})
            msp.add_text("WALL", height=h, dxfattribs={"layer": name, "color": col}).set_placement((c["xy"][0] + 0.4 / f, c["xy"][1] + 0.4 / f))
            out["crossings"] += 1
    return out
