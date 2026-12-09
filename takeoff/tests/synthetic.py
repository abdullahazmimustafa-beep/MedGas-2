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
