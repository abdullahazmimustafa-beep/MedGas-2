"""Synthetic hospital drawings for the tests (built with ezdxf; no real drawing is involved).

The base building, in metres (written to the file in the requested drawing unit):

* two plan sheets side by side, 60 m apart: GROUND FLOOR PLAN (left) and FIRST FLOOR PLAN (right);
* two gases, each on its own layer: O2 (main at y = 5.0) and VAC (main at y = 5.5);
* on every floor: a riser circle per gas at the left end of the main, 8 m of header to one valve box,
  then a zone main with three 2 m tails down to three bed-head units (x = 14, 18, 22);
* on the ground floor a plant symbol; each gas runs about 4 m + 7 m from it to its riser;
* size labels on leaders: see LABELS.

Everything the tests expect is derived from the constants of this file by hand, never from the reader.
"""
import ezdxf
from ezdxf.math import Vec2
from ezdxf.render import mleader

SHEET_DX = 60.0
UNIT_X = (14.0, 18.0, 22.0)
MAIN_Y = {"O2": 5.0, "VAC": 5.5}
RISER_X = {"O2": 2.0, "VAC": 2.2}
TAIL_DX = {"O2": 0.0, "VAC": 0.2}        # the VAC tail of a unit runs 0.2 m beside the O2 tail
SOURCE_Y = {"O2": 12.0, "VAC": 12.5}
SOURCE_X = -1.9
BOX_X = (10.0, 10.4)
ZONE_END_X = 22.0
TAIL_END_Y = 3.0
ROOM_TEXT = {0: "WARD", 1: "ICU"}
TITLES = {0: "GROUND FLOOR PLAN", 1: "FIRST FLOOR PLAN"}
# (floor, gas, text, tip x, tip y): the tip touches exactly one pipe
LABELS = [(0, "O2", "O2 28mm", 6.0, 5.0),       # ground header (riser -> box)
          (0, "O2", "O2 22mm", 12.0, 5.0),      # ground zone main, box -> first tee
          (0, "O2", "O2 12mm", 14.0, 4.0),      # ground tail of the first unit
          (0, "VAC", "VAC 42mm", 6.0, 5.5),     # ground header
          (1, "O2", "O2 22mm", 6.0, 5.0),       # first-floor header
          (1, "O2", "O2 12mm", 16.0, 5.0),      # first-floor zone main between the first and second tee
          (1, "VAC", "VAC 12mm", 6.0, 5.5)]     # first-floor header

# hand-computed drawn lengths, metres
HEADER_M = BOX_X[0] - RISER_X["O2"]                 # 8.0 for O2; VAC 7.8
SOURCE_RUN_M = {"O2": (RISER_X["O2"] - SOURCE_X) + (SOURCE_Y["O2"] - MAIN_Y["O2"]),
                "VAC": (RISER_X["VAC"] - SOURCE_X) + (SOURCE_Y["VAC"] - MAIN_Y["VAC"])}


def build(path, unit_m=0.001, variant=None):
    """Write the drawing. ``unit_m``: metres per drawing unit. ``variant``: None or one of
    'crossing', 'ambiguous_label', 'no_source', 'unknown_layer', 'no_room_text'."""
    k = 1.0 / unit_m
    doc = ezdxf.new("R2010")
    msp = doc.modelspace()
    for name, colour in (("O2", 3), ("VAC", 2), ("SYMBOLS", 7), ("TEXT", 7), ("GAS-X", 6)):
        doc.layers.add(name, color=colour)

    def blk(name, w, h):
        b = doc.blocks.new(name)
        b.add_lwpolyline([(0, 0), (w * k, 0), (w * k, h * k), (0, h * k)], close=True, dxfattribs={"layer": "SYMBOLS"})

    blk("VALVE BOX", BOX_X[1] - BOX_X[0], 1.5)
    blk("BED HEAD UNIT", 0.8, 0.4)
    blk("MANIFOLD", 1.0, 1.4)

    def line(layer, a, b):
        return msp.add_line((a[0] * k, a[1] * k), (b[0] * k, b[1] * k), dxfattribs={"layer": layer})

    def label(text, x, y):
        ml = msp.add_multileader_mtext("Standard")
        ml.set_content(text, char_height=0.2 * k)
        ml.add_leader_line(mleader.ConnectionSide.left, [Vec2(x * k, y * k)])
        ml.build(insert=Vec2((x + 0.8) * k, (y + 1.6) * k))

    for floor in (0, 1):
        ox = floor * SHEET_DX
        msp.add_text(TITLES[floor], dxfattribs={"layer": "TEXT", "height": 0.4 * k}).set_placement((ox * k, -9.0 * k))
        if variant != "no_room_text" or floor == 0:
            msp.add_text(ROOM_TEXT[floor], dxfattribs={"layer": "TEXT", "height": 0.3 * k}).set_placement(((ox + 18.0) * k, 1.5 * k))
        msp.add_blockref("VALVE BOX", ((ox + BOX_X[0]) * k, 4.8 * k), dxfattribs={"layer": "SYMBOLS"})
        for x in UNIT_X:
            msp.add_blockref("BED HEAD UNIT", ((ox + x - 0.3) * k, 2.55 * k), dxfattribs={"layer": "SYMBOLS"})
        for gas in ("O2", "VAC"):
            y, rx = MAIN_Y[gas], ox + RISER_X[gas]
            msp.add_circle((rx * k, y * k), 0.05 * k, dxfattribs={"layer": gas})
            line(gas, (rx, y), (ox + BOX_X[0], y))                              # header: riser -> valve box
            line(gas, (ox + BOX_X[1], y), (ox + ZONE_END_X + TAIL_DX[gas], y))  # zone main
            for x in UNIT_X:
                line(gas, (ox + x + TAIL_DX[gas], y), (ox + x + TAIL_DX[gas], TAIL_END_Y))
            if floor == 0 and not (variant == "no_source" and gas == "VAC"):
                line(gas, (SOURCE_X, SOURCE_Y[gas]), (rx, SOURCE_Y[gas]))
                line(gas, (rx, SOURCE_Y[gas]), (rx, y))
    msp.add_blockref("MANIFOLD", (-3.0 * k, 11.6 * k), dxfattribs={"layer": "SYMBOLS"})
    for floor, gas, text, x, y in LABELS:
        label(text, floor * SHEET_DX + x, y)
    if variant == "crossing":
        # an O2 pipe drawn across the ground zone main at x = 16 with no end on it
        line("O2", (16.0, 7.0), (16.0, 4.2))
    if variant == "ambiguous_label":
        # the tip sits on the tee at x = 18: main before, main after and the tail all touch it
        label("O2 15mm", 18.0, 5.0)
    if variant == "contradicting_label":
        # the tip sits 0.02 m before the first ground tee: on the zone main that already carries "O2 22mm", 0.02 m from
        # the tail and the main beyond the tee (ambiguous); its nearest pipe contradicts the text already on it
        label("O2 15mm", 13.98, 5.0)
    if variant == "brand_label":
        # a maker's label written just above each ground-floor bed-head unit (a label of the equipment, not a room name)
        for x in UNIT_X:
            msp.add_text("Zeus", dxfattribs={"layer": "TEXT", "height": 0.1 * k}).set_placement(((x - 0.2) * k, 3.0 * k))
    if variant == "far_label":
        # first floor: the tip is 0.55 m from the first tail and 1.00 m from the zone main (a fixed 0.03 m margin reads it)
        label("O2 15mm", SHEET_DX + 14.55, 4.0)
    if variant == "unknown_layer":
        # a third gas drawn like the others on a layer whose name is no known gas
        for floor in (0, 1):
            ox = floor * SHEET_DX
            line("GAS-X", (ox + 2.4, 6.0), (ox + BOX_X[0], 6.0))
            line("GAS-X", (ox + BOX_X[1], 6.0), (ox + ZONE_END_X + 0.4, 6.0))
            for x in UNIT_X:
                line("GAS-X", (ox + x + 0.4, 6.0), (ox + x + 0.4, TAIL_END_Y))
    doc.saveas(path)
    return path


# ---------------------------------------------------------------- reading with the layer table confirmed
def read_confirmed(path, unit_m=0.001, answers=None, skip_layers=(), learned=None):
    """Read as the application will after the engineer confirmed the proposed layer table as it stands (layers in
    ``skip_layers`` left unconfirmed). ``answers`` are merged over the confirmation."""
    from medgas_takeoff import reader
    from medgas_takeoff.reader import dump, layers
    dumped = dump.dump(path)
    props = reader.propose_layers(path, unit_m, learned=learned, dumped=dumped)
    conf = layers.accept_proposals(props)
    for k in skip_layers:
        conf["layers"].pop(k, None)
    merged = dict(answers or {})
    merged["layers"] = dict(conf["layers"], **(merged.get("layers") or {}))
    model = reader.read(path, unit_m, answers=merged, learned=learned, dumped=dumped)
    return model, reader.pipes.networks(model, merged), merged


# ---------------------------------------------------------------- the organised drawing (Amendment 1)
# Same building as above, three gases, every pipe on a layer that names its gas and diameter, in the engineer's own
# naming style (one style per gas, to show that names are his):
ORG_GASES = ("O2", "VAC", "MA4")
ORG_MAIN_Y = {"O2": 5.0, "VAC": 5.5, "MA4": 6.0}
ORG_DX = {"O2": 0.0, "VAC": 0.2, "MA4": 0.4}
ORG_RISER_X = {"O2": 2.0, "VAC": 2.2, "MA4": 2.4}
ORG_SOURCE_Y = {"O2": 12.0, "VAC": 12.5, "MA4": 13.0}
ORG_COLOUR = {"O2": 3, "VAC": 2, "MA4": 5}
ORG_MM = {"O2": (28, 22, 15), "VAC": (35, 28, 22), "MA4": (28, 22, 15)}      # header, zone main, tails


def org_layer(gas, mm):
    return {"O2": "O2-%d" % mm, "VAC": "VAC %dmm" % mm, "MA4": "MA4_%d" % mm}[gas]


def build_organised(path, unit_m=0.001, variant=None):
    """Variants: None; 'text_only' (O2 tails on layer 'O2' with size texts beside them); 'disagree' (a text says 15 mm
    on a pipe of layer O2-22); 'deviation' (part of the first-floor O2 header drawn on layer '0'); 'colour_conflict'
    (a VAC tail drawn on layer O2-15 in the VAC colour); 'gas_conflict' (a text naming N2O, a gas not drawn, on the
    O2 header); 'narrow' (first-floor O2 main between the tees on O2-12); 'estimated_header' (first-floor O2 header on
    layer 'O2', no size); 'no_plant' (no plant symbol); 'unknown_plant' (the plant block has a name no vocabulary knows);
    'extra_symbols' (a bed-head unit no pipe reaches, a block with a gas text no pipe reaches, a bed-head unit far
    outside the plan); 'unnamed_tails' (MA4 tails on layer 'PIPE-T', a name with no gas, in the MA4 colour);
    'gap_small' / 'gap_large' (first-floor O2 main between the tees broken by 0.05 m / 0.50 m); 'declared_gas' (the
    unit block names O2 VAC MA4 in a text; the middle unit of each floor has no MA4 tail); 'theatre' (the first-floor room
    is an operating theatre: its units are counted per valve box); 'centre_lines' (a grid layer in the O2 colour whose
    lines end at its own small circles, far from every pipe)."""
    k = 1.0 / unit_m
    doc = ezdxf.new("R2010")
    msp = doc.modelspace()
    for name, colour in (("SYMBOLS", 7), ("TEXT", 7)):
        doc.layers.add(name, color=colour)
    used = set()

    def lay(gas, mm=None):
        name = org_layer(gas, mm) if mm else gas
        if name not in used:
            doc.layers.add(name, color=ORG_COLOUR[gas])
            used.add(name)
        return name

    def blk(name, w, h, text=None):
        b = doc.blocks.new(name)
        b.add_lwpolyline([(0, 0), (w * k, 0), (w * k, h * k), (0, h * k)], close=True, dxfattribs={"layer": "SYMBOLS"})
        if text:
            b.add_text(text, dxfattribs={"height": 0.1 * k}).set_placement((0.05 * k, 0.05 * k))

    blk("VALVE BOX", BOX_X[1] - BOX_X[0], 1.5)
    blk("BED HEAD UNIT", 0.9, 0.4, text="O2 VAC MA4" if variant == "declared_gas" else None)   # the block says its gases
    plant = {"no_plant": None, "unknown_plant": "QX-17", "wrong_plant": "VACUUM PUMP"}.get(variant, "MANIFOLD")
    if plant:
        blk(plant, 1.0, 1.4)
    if variant == "extra_symbols":
        blk("GAS PANEL", 0.4, 0.4, text="O2")

    def line(layer, a, b, colour=None):
        attrs = {"layer": layer}
        if colour is not None:
            attrs["color"] = colour
        return msp.add_line((a[0] * k, a[1] * k), (b[0] * k, b[1] * k), dxfattribs=attrs)

    def text(t, x, y, h=0.1):
        w = 0.6 * h * len(t)
        msp.add_text(t, dxfattribs={"layer": "TEXT", "height": h * k}).set_placement(((x - w / 2) * k, (y - h / 2) * k))

    def leader(t, x, y):
        ml = msp.add_multileader_mtext("Standard")
        ml.set_content(t, char_height=0.2 * k)
        ml.add_leader_line(mleader.ConnectionSide.left, [Vec2(x * k, y * k)])
        ml.build(insert=Vec2((x + 0.8) * k, (y + 1.6) * k))

    for floor in (0, 1):
        ox = floor * SHEET_DX
        msp.add_text(TITLES[floor], dxfattribs={"layer": "TEXT", "height": 0.4 * k}).set_placement((ox * k, -9.0 * k))
        msp.add_text("OPERATING THEATRE" if (variant == "theatre" and floor == 1) else ROOM_TEXT[floor], dxfattribs={"layer": "TEXT", "height": 0.3 * k}).set_placement(((ox + 18.0) * k, 1.5 * k))
        msp.add_blockref("VALVE BOX", ((ox + BOX_X[0]) * k, 4.8 * k), dxfattribs={"layer": "SYMBOLS"})
        for x in UNIT_X:
            msp.add_blockref("BED HEAD UNIT", ((ox + x - 0.3) * k, 2.55 * k), dxfattribs={"layer": "SYMBOLS"})
        for gas in ORG_GASES:
            y, rx, dx = ORG_MAIN_Y[gas], ox + ORG_RISER_X[gas], ORG_DX[gas]
            head, main, tail = ORG_MM[gas]
            L_head = lay(gas, head)
            if gas == "O2" and floor == 1 and variant == "estimated_header":
                L_head = lay(gas)
            msp.add_circle((rx * k, y * k), 0.05 * k, dxfattribs={"layer": lay(gas, head)})
            if gas == "O2" and floor == 1 and variant == "deviation":
                doc.layers.add("0") if "0" not in doc.layers else None
                line(L_head, (rx, y), (ox + 6.0, y))
                line("0", (ox + 6.0, y), (ox + BOX_X[0], y))                      # the deviation: a trunk piece on layer 0
            else:
                line(L_head, (rx, y), (ox + BOX_X[0], y))
            L_main = lay(gas, main)
            line(L_main, (ox + BOX_X[1], y), (ox + 14 + dx, y))
            mid = lay(gas, 12) if (gas == "O2" and floor == 1 and variant == "narrow") else L_main
            if gas == "O2" and floor == 0 and variant == "two_stubs":       # two dead ends on one floor: one question
                line(L_main, (ox + 16 + dx, y), (ox + 16 + dx, y + 2.0))
                line(L_main, (ox + 20 + dx, y), (ox + 20 + dx, y + 1.5))
            if gas == "O2" and floor == 0 and variant == "stub":
                line(L_main, (ox + 16 + dx, y), (ox + 16 + dx, y + 2.0))          # a 2 m dead-end branch that feeds no unit
            gap = {"gap_small": 0.05, "gap_large": 0.50}.get(variant) if (gas == "O2" and floor == 1) else None
            if gap:
                line(mid, (ox + 14 + dx, y), (ox + 16 + dx, y))
                line(mid, (ox + 16 + dx + gap, y), (ox + 18 + dx, y))
            else:
                line(mid, (ox + 14 + dx, y), (ox + 18 + dx, y))
            line(L_main, (ox + 18 + dx, y), (ox + 22 + dx, y))
            L_tail = lay(gas) if (gas == "O2" and variant == "text_only") else lay(gas, tail)
            if gas == "MA4" and variant == "unnamed_tails":
                if "PIPE-T" not in used:
                    doc.layers.add("PIPE-T", color=ORG_COLOUR["MA4"])
                    used.add("PIPE-T")
                L_tail = "PIPE-T"
            for x in UNIT_X:
                if variant == "colour_conflict" and gas == "VAC" and floor == 0 and x == 22.0:
                    line(lay("O2", ORG_MM["O2"][2]), (ox + x + dx, y), (ox + x + dx, TAIL_END_Y), colour=ORG_COLOUR["VAC"])
                    continue
                if variant == "declared_gas" and gas == "MA4" and x == 18.0:
                    continue                                   # the middle unit of each floor has no MA4 tail drawn
                line(L_tail, (ox + x + dx, y), (ox + x + dx, TAIL_END_Y))
                if gas == "O2" and variant == "text_only":
                    text("15mm", ox + x - 0.10, 4.0)
            if floor == 0:
                sy = ORG_SOURCE_Y[gas]
                line(L_head, (SOURCE_X, sy), (rx, sy))
                line(L_head, (rx, sy), (rx, y))
    if plant:
        msp.add_blockref(plant, (-3.0 * k, 11.6 * k), dxfattribs={"layer": "SYMBOLS"})
    if variant == "centre_lines":
        # a structural grid on its own layer in the O2 colour: grid bubbles (small circles) joined by lines, away from every pipe
        doc.layers.add("CL-GRID", color=ORG_COLOUR["O2"])
        pts = [(30.0 + 4.0 * i, 20.0) for i in range(4)]
        for x, y in pts:
            msp.add_circle((x * k, y * k), 0.05 * k, dxfattribs={"layer": "CL-GRID"})
        for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
            msp.add_line((x0 * k, y0 * k), (x1 * k, y1 * k), dxfattribs={"layer": "CL-GRID"})
    if variant == "disagree":
        text("O2 15mm", 12.0, 4.9)                    # beside the ground O2 zone main (layer O2-22), 0.1 m below it
    if variant == "gas_conflict":
        leader("N2O 12mm", 6.0, 5.0)                   # on the ground O2 header; no N2O pipe anywhere
    if variant == "extra_symbols":
        msp.add_blockref("BED HEAD UNIT", (24.0 * k, 2.55 * k), dxfattribs={"layer": "SYMBOLS"})      # on the plan, no pipe
        msp.add_blockref("GAS PANEL", (25.5 * k, 2.55 * k), dxfattribs={"layer": "SYMBOLS"})          # gas text, no pipe
        msp.add_blockref("BED HEAD UNIT", (45.0 * k, 2.55 * k), dxfattribs={"layer": "SYMBOLS"})      # far outside the plan
    doc.saveas(path)
    return path
