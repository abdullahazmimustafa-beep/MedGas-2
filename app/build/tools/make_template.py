"""Build the ready block template (DXF, mm) from the engineer's own block library.

    python3 -I scripts/make_template.py LIB.dxf EVIDENCE.json ENGINE_DIR OUT.dxf OUT.json

Nothing is redrawn or renamed: every gas block is imported as it is in the library and inserted once on the layer
and at the scale the library itself uses. Under each block a note says what the app reads from the block name
(computed by the engine's own vocabulary), what the engineer's earlier drawings show (measured pipe ends, with n),
and whether the two agree. A gas set is never invented here: without evidence the note says so.
"""
import json, re, sys
from collections import OrderedDict

import ezdxf
from ezdxf import bbox
from ezdxf.addons.importer import Importer

lib_path, ev_path, engine, out_dxf, out_json = sys.argv[1:6]
sys.path.insert(0, engine)
from medgas_architect.equipment import vocab as V

GASREL = re.compile(r'BHU|AVSU|ABSU|OUTLET|OUT ?LET|BRIDGE|COLUMN|GASES|GAS MODULE|PENDANT|pen1|hb1|^BR$|MANIFOLD|VIE|^LV', re.I)
NOTE_LAYER, ZONE_LAYER, ZONE_ID = "MG-TEMPLATE-NOTES", "MG-ZONE", "MG-ZONE-ID"
SHOW = {"SA7": "MA7"}                      # the package id of surgical air is SA7; the engineer writes MA7
norm = lambda s: re.sub(r"[^A-Z0-9]", "", s.upper())
show = lambda gs: ", ".join(SHOW.get(g, g) for g in gs) if gs else "none"

src = ezdxf.readfile(lib_path)
ev = {norm(k): v for k, v in json.load(open(ev_path, encoding="utf-8")).items()}
first = OrderedDict()
for e in src.modelspace().query("INSERT"):
    if GASREL.search(e.dxf.name) and e.dxf.name not in first:
        first[e.dxf.name] = e

doc = ezdxf.new("R2013", setup=True)
doc.header["$INSUNITS"] = 4; doc.header["$MEASUREMENT"] = 1
imp = Importer(src, doc)
imp.import_blocks(list(first))
imp.finalize()
for name, color in ((NOTE_LAYER, 8), (ZONE_LAYER, 6), (ZONE_ID, 6)):
    doc.layers.add(name, color=color)
ms = doc.modelspace()


DEF_TOKENS = {"O2": "O2", "OXYGEN": "O2", "N2O": "N2O", "MA4": "MA4", "AIR": "MA4", "MA7": "MA7", "SA7": "MA7", "AIR7": "MA7",
              "VAC": "VAC", "VACUUM": "VAC", "AGSS": "AGSS", "AGS": "AGSS", "CO2": "CO2"}
DEF_ORDER = ["O2", "N2O", "MA4", "MA7", "VAC", "AGSS", "CO2"]


def written_inside(name, seen=()):
    """Gas services named by the texts inside the block definition itself (nested blocks included), plus the gas
    layers its outlet symbols sit on. Whole-text matches only: a word inside a sentence is not a gas label."""
    b = src.blocks.get(name)
    found = set()
    if b is None or name in seen:
        return found
    for e in b:
        t = e.dxftype()
        txt = e.dxf.text if t == "TEXT" else (e.plain_text() if t == "MTEXT" else None)
        if txt is not None and txt.strip().upper() in DEF_TOKENS:
            found.add(DEF_TOKENS[txt.strip().upper()])
        elif t == "INSERT":
            if e.dxf.layer.upper() in DEF_TOKENS and len(b) > 1:
                found.add(DEF_TOKENS[e.dxf.layer.upper()])
            found |= written_inside(e.dxf.name, seen + (name,))
    return found


try:                                       # engine 3.3 and later read the block definition itself
    from medgas_architect.equipment import definition as DEF
    DEFS = DEF.read_definitions(lib_path)
except ImportError:
    DEF, DEFS = None, {}


def reading(name):
    d = DEF.lookup(DEFS, name) if DEF else None
    role = V.role_of_block(name, d) if DEF else V.role_of_block(name)
    if role == "terminal":
        g, basis = V.terminal_gases(name, d) if DEF else V.terminal_gases(name)
        return role, g, basis
    if role == "avsu":
        g, basis = V.avsu_gases(name, d) if DEF else V.avsu_gases(name)
        return role, g, basis
    return role, None, None


ORDER = {"terminal": 0, "unknown": 1, "avsu": 2, "plant": 3}
rows = []
for name, e in first.items():
    role, gases, basis = reading(name)
    line_valve = role == "line_valve" or bool(re.match(r"^LV\b", name, re.I))
    E = ev.get(norm(name))
    seen = [(s, k) for s, k in (E or {}).get("sets", [])]
    top = seen[0][0] if seen else None
    app = [SHOW.get(g, g) for g in (gases or [])]
    inside = [g for g in DEF_ORDER if g in written_inside(name)]
    if line_valve:
        status, l2, l3 = "info", "App: line valve symbol, not routed to", ""
    elif role == "plant":
        status, l2, l3 = "info", "App: plant item (marks the source room)", ""
    elif role == "unknown":
        status = "confirm"
        l2 = "App: name not recognised. Counted only inside an MG-ZONE ring, as O2, MA4, VAC"
    elif gases is None:
        status, l2 = "confirm", "App: gas count not read from this name"
    else:
        how = "written in the name" if basis.startswith("name") else "from the labels inside the block" if basis == "block labels" else "assumed from " + basis
        l2 = f"App reads: {', '.join(app)}  ({how})"
        status = "ok" if (basis.startswith("name") or basis == "block labels") else "assumed"
    l4 = ""
    if not line_valve and role != "plant":
        l4 = ("Inside the block: " + ", ".join(inside)) if inside else "Inside the block: no gas labels"
        if seen:
            n = E["n"]
            l3 = "His drawings: " + "; ".join(f"{show(s)} in {k} of {n}" for s, k in seen[:3])
            if role == "unknown" or gases is None:
                status = "confirm"
            elif len(seen) == 1 and sorted(top) == sorted(app):
                status = "agrees"
            else:
                status = "confirm"
        else:
            l3 = "His drawings: no pipe evidence for this block"
            if status != "ok":
                status = "confirm"
        # the block's own labels are the strongest evidence of what the unit carries
        pipes_agree = (not seen) or (len(seen) == 1 and sorted(top) == sorted(inside))
        if inside and pipes_agree:
            status = "agrees" if (gases is not None and role != "unknown" and sorted(app) == sorted(inside)) else "app_differs"
        elif inside:
            status = "confirm"
    rows.append({"name": name, "role": "line valve" if line_valve else role, "layer": e.dxf.layer, "scale": round(e.dxf.xscale, 4),
                 "app_reads": app if gases is not None else None, "basis": basis, "written_inside_block": inside or None, "evidence": E, "status": status, "l2": l2, "l3": l3, "l4": l4})
rows.sort(key=lambda r: (4 if r["role"] == "line valve" else ORDER.get(r["role"], 5), r["name"].upper()))

COLS, CW, CH, TH = 4, 6500.0, 4200.0, 90.0
for i, r in enumerate(rows):
    e = first[r["name"]]
    cx, cy = (i % COLS) * CW, -(i // COLS) * CH
    sx, sy = e.dxf.xscale, e.dxf.yscale
    if e.dxf.layer not in doc.layers:
        doc.layers.add(e.dxf.layer, color=src.layers.get(e.dxf.layer).dxf.color if e.dxf.layer in src.layers else 7)
    ins = ms.add_blockref(r["name"], (0, 0), dxfattribs={"layer": e.dxf.layer, "xscale": sx, "yscale": sy, "zscale": e.dxf.zscale})
    bb = bbox.extents([ins], fast=True)
    if bb.has_data:                        # centre the symbol in its cell whatever its base point is
        ins.dxf.insert = (cx + CW / 2 - bb.center.x, cy - 1300 - bb.center.y)
        r["size_mm"] = [round(bb.size.x), round(bb.size.y)]
    mark = {"agrees": "OK - matches his drawings", "ok": "OK", "assumed": "ASSUMED - confirm", "confirm": "CONFIRM WITH THE ENGINEER",
            "app_differs": "GASES KNOWN (block labels). Engine 3.2 and earlier read this name differently; use engine 3.3", "info": ""}[r["status"]]
    for k, t in enumerate([r["name"], r["l4"], r["l2"], r["l3"], mark]):
        if t:
            ms.add_text(t, height=TH * (1.3 if k == 0 else 1.0), dxfattribs={"layer": NOTE_LAYER, "color": 1 if (k == 4 and r["status"] in ("confirm", "assumed", "app_differs")) else 256}
                        ).set_placement((cx + 150, cy - 2900 - k * 190))

# how to mark a drawing: one AVSU group ring with its label, and one riser row
top = 1500.0
for k, t in enumerate(["MedGas ready block template (mm). Copy a block from here into the hospital drawing; keep its layer.",
                       "Each AVSU group: one closed polyline on layer MG-ZONE around its units and its AVSU, group label (Z01...) as text inside.",
                       "Riser: one small circle (radius 150 mm or less) per gas, on that gas's layer, in a row, on every floor the riser serves.",
                       "Notes on layer MG-TEMPLATE-NOTES are not read by the app. To state a block's gases yourself, add them to the block name (e.g. BHU O2 MA4 VAC)."]):
    ms.add_text(t, height=140, dxfattribs={"layer": NOTE_LAYER}).set_placement((0, top + 1200 - k * 300))
zx, zy = COLS * CW + 1500, 0
ms.add_lwpolyline([(zx, zy), (zx + 6000, zy), (zx + 6000, zy - 3500), (zx, zy - 3500)], close=True, dxfattribs={"layer": ZONE_LAYER})
ms.add_text("Z01", height=200, dxfattribs={"layer": ZONE_ID}).set_placement((zx + 300, zy - 500))
ms.add_text("example AVSU group ring (layer MG-ZONE) with its label", height=TH, dxfattribs={"layer": NOTE_LAYER}).set_placement((zx, zy + 200))
for k, g in enumerate(["O2", "N2O", "MA4", "MA7", "VAC", "AGSS", "CO2"]):
    if g not in doc.layers:
        doc.layers.add(g)
    ms.add_circle((zx + 400 + k * 400, zy - 5200), 100, dxfattribs={"layer": g})
    ms.add_text(g, height=70, dxfattribs={"layer": NOTE_LAYER}).set_placement((zx + 320 + k * 400, zy - 5500))
ms.add_text("example riser row: one circle per gas, each on its gas layer", height=TH, dxfattribs={"layer": NOTE_LAYER}).set_placement((zx, zy - 4800))

doc.saveas(out_dxf)
for r in rows:
    r.pop("l2"); r.pop("l3"); r.pop("l4")
json.dump({"template": "MedGas block template 1.0", "units": "mm", "source": "engineer's block library (unchanged geometry and names)",
           "blocks": rows}, open(out_json, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
from collections import Counter
print(len(rows), "blocks;", dict(Counter(r["status"] for r in rows)))
