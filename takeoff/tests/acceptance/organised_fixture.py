# Author note: written by the second independent reviewer of the takeoff bundle (review of 1afd0e5, 2026-12-10), who
# built this organised drawing and calculated its expected results himself, without the bundle's code or tests.
# Copied into the bundle as an independent acceptance test; changes from his file are marked "CHANGED:".
"""Independent organised hospital drawing for the takeoff button (reviewer's fixture, not derived from takeoff/tests).

Two floors (GROUND / FIRST), plant room on the ground floor, one riser per gas drawn as small circles,
three gases (O2, MA4, VAC), two valve boxes (AVSU) per floor, three bed-head units (BHU) per box = 12 outlets,
departments 'ward' (room text WARD) and 'critical' (room text ICU). Layers named in an engineer's own varied style;
O2 is spread over four diameter layers. Drawing unit: centimetre (0.01 m per unit).

The geometry is defined once as a tree (SPEC) in metres; build() draws it, expected.py derives the expected
sections, flows, lengths and drops from the same tree with direct engine calls.
"""
import ezdxf

UNIT_M = 0.01
K = 1.0 / UNIT_M                    # metres -> drawing units
GASES = ("O2", "MA4", "VAC")
OFFSET = {"O2": 0.0, "MA4": 0.2, "VAC": 0.4}     # each gas runs parallel, offset in x and y
LAYERS = {   # role -> (layer name, diameter mm)
    "O2": {"src": ("MG O2 Ø42", 42), "hdr": ("O2-35", 35), "br": ("oxy 22mm", 22), "tail": ("MG O2 Ø15", 15)},
    "MA4": {"src": ("MA4 28", 28), "hdr": ("MA4 28", 28), "br": ("Med Air 22", 22), "tail": ("Air4 15mm", 15)},
    "VAC": {"src": ("vac-54", 54), "hdr": ("vac-42", 42), "br": ("Vacuum 28", 28), "tail": ("vac 22mm", 22)},
}
COLOUR = {"O2": 1, "MA4": 4, "VAC": 3}
# floors: (title, x shift, boxes [(box x, department text)], header nodes)
FLOORS = [
    {"title": "GROUND FLOOR PLAN", "level": 0, "boxes": [(15.0, "WARD"), (35.0, "ICU")]},
    {"title": "FIRST FLOOR PLAN", "level": 1, "boxes": [(115.0, "WARD"), (135.0, "ICU")]},
]
DEPT_OF_TEXT = {"WARD": "ward", "ICU": "critical"}
TAILS = (3.0, 7.0, 11.0)            # tee positions along a zone main, from the box x
Y_HDR, Y_FEED_END, Y_ZONE_START, Y_ZONE, Y_UNIT = 10.0, 14.3, 14.5, 18.0, 21.0
PLANT_X = 2.0
RISER_X = (50.0, 150.0)
RISER_R = 0.05
BHU_BOTTOM_GAP = 0.10               # gap between a tail end and the unit outline


def tree(gas, variant=None):
    """[(a, b, role, kind)] edges in metres for one gas; kind 'pipe' | 'box' | 'riser'. Nodes are (x, y) tuples."""
    d = OFFSET[gas]
    P = lambda x, y: (round(x + d, 4), round(y + d, 4))
    E = []
    # ground: source run, header to riser, two branches
    src = (PLANT_X, Y_HDR + d)
    E.append((src, P(15, Y_HDR), "src", "pipe"))
    if variant == "split_same_dia" and gas in ("O2", "VAC"):
        E.append((P(15, Y_HDR), P(25, Y_HDR), "hdr", "pipe"))
        E.append((P(25, Y_HDR), P(35, Y_HDR), "hdr2", "pipe"))
    else:
        E.append((P(15, Y_HDR), P(35, Y_HDR), "hdr_t12", "pipe"))
    E.append((P(35, Y_HDR), P(RISER_X[0], Y_HDR), "hdr", "pipe"))
    E.append((P(RISER_X[0], Y_HDR), P(RISER_X[1], Y_HDR), "hdr", "riser"))
    # first floor header: from the riser west to the far tee, which turns up into its branch
    E.append((P(RISER_X[1], Y_HDR), P(135, Y_HDR), "hdr", "pipe"))
    E.append((P(135, Y_HDR), P(115, Y_HDR), "hdr", "pipe"))
    for fl in FLOORS:
        for bx, _ in fl["boxes"]:
            fe = (bx + d, Y_FEED_END)
            zs = (bx + d, Y_ZONE_START)
            E.append((P(bx, Y_HDR), fe, "br", "pipe"))
            E.append((fe, zs, "box", "box"))
            E.append((zs, P(bx, Y_ZONE), "br", "pipe"))
            prev = P(bx, Y_ZONE)
            for t in TAILS:
                q = P(bx + t, Y_ZONE)
                E.append((prev, q, "br", "pipe"))
                E.append((q, (bx + t + d, Y_UNIT), "tail", "pipe"))
                prev = q
    return E


SPLIT_LAYER = {"O2": ("MG O2 \u00d835", 35), "VAC": ("VAC 42 east", 42)}   # same diameter as the header, another layer


def layer_of(gas, role, variant=None):
    if role == "hdr_t12":
        if variant == "unconfirmed_named" and gas == "O2":
            return ("O2 main 35", 35)
        if variant == "unconfirmed_unnamed" and gas == "O2":
            return ("MG-PIPE-X", None)
        role = "hdr"
    if role == "hdr2":
        return SPLIT_LAYER[gas]
    return LAYERS[gas][role]


def units():
    """[(box x, tail x offset, department text, floor level)] for the 12 outlets."""
    return [(bx, t, txt, fl["level"]) for fl in FLOORS for bx, txt in fl["boxes"] for t in TAILS]


def build(path, variant=None):
    doc = ezdxf.new("R2010")
    msp = doc.modelspace()
    for gas in GASES:
        for role in ("src", "hdr", "br", "tail"):
            name = LAYERS[gas][role][0]
            if name not in doc.layers:
                doc.layers.add(name, color=COLOUR[gas])
    extra = {"unconfirmed_named": ("O2 main 35", 1), "unconfirmed_unnamed": ("MG-PIPE-X", 1), "split_same_dia": ("MG O2 Ø35", 1)}
    if variant in extra:
        doc.layers.add(extra[variant][0], color=extra[variant][1])
    if variant == "split_same_dia":
        doc.layers.add(SPLIT_LAYER["VAC"][0], color=COLOUR["VAC"])
    for name, col in (("A-ROOM", 7), ("A-ANNO", 7), ("MG-SYMB", 7), ("MG-TEXT", 7)):
        doc.layers.add(name, color=col)

    def rect_block(name, w, h):
        b = doc.blocks.new(name)
        b.add_lwpolyline([(0, 0), (w * K, 0), (w * K, h * K), (0, h * K)], close=True)
        b.add_text(name, dxfattribs={"height": 0.1 * K}).set_placement((0.05 * K, 0.05 * K))
    rect_block("BHU", 1.0, 0.4)
    rect_block("AVSU", 1.2, 0.8)
    rect_block("MEDICAL GAS PLANT", 1.4, 2.5)
    S = lambda p: (p[0] * K, p[1] * K)
    for gas in GASES:
        for a, b, role, kind in tree(gas, variant):
            if kind != "pipe":
                continue
            msp.add_line(S(a), S(b), dxfattribs={"layer": layer_of(gas, role, variant)[0]})
        d = OFFSET[gas]
        for rx in RISER_X:
            msp.add_circle(S((rx + d, Y_HDR + d)), RISER_R * K, dxfattribs={"layer": LAYERS[gas]["hdr"][0]})
    msp.add_blockref("MEDICAL GAS PLANT", S((0.4, 9.0)), dxfattribs={"layer": "MG-SYMB"})
    for fl in FLOORS:
        for bx, txt in fl["boxes"]:
            msp.add_blockref("AVSU", S((bx - 0.4, 14.0)), dxfattribs={"layer": "MG-SYMB"})
            msp.add_text(txt, dxfattribs={"layer": "A-ROOM", "height": 0.3 * K}).set_placement(S((bx + 6.0, 23.0)))
            for t in TAILS:
                gap = BHU_BOTTOM_GAP
                if variant in ("outlet_030", "outlet_035") and (bx, t) == (15.0, 7.0):
                    gap = {"outlet_030": 0.30, "outlet_035": 0.35}[variant]
                msp.add_blockref("BHU", S((bx + t - 0.3, Y_UNIT + gap)), dxfattribs={"layer": "MG-SYMB"})
        x0 = 25.0 if fl["level"] == 0 else 130.0
        msp.add_text(fl["title"], dxfattribs={"layer": "A-ANNO", "height": 0.5 * K}).set_placement(S((x0, 3.0)))
    if variant == "text_contradicts":
        # a size text naming O2, 0.10 m below the O2 header between the two ground-floor tees, says 28 mm (layer: 35)
        msp.add_mtext("O2 28mm", dxfattribs={"layer": "MG-TEXT", "char_height": 0.2 * K, "insert": S((25.0, 9.9))})
    if variant == "second_plant":
        # a reserve O2 cylinder on a stub from the first ground-floor tee, 0.05 m from the stub end (main plant: 0.20 m)
        msp.add_line(S((15.0, 10.0)), S((15.0, 6.5)), dxfattribs={"layer": LAYERS["O2"]["src"][0]})
        doc.blocks.new("OXYGEN CYLINDER").add_lwpolyline([(0, 0), (1.0 * K, 0), (1.0 * K, 0.95 * K), (0, 0.95 * K)], close=True)
        msp.add_blockref("OXYGEN CYLINDER", S((14.5, 5.5)), dxfattribs={"layer": "MG-SYMB"})
    if variant == "crossing":
        # an O2 tail-layer pipe crossing the O2 ground header between the tees, no shared end
        msp.add_line(S((25.0, 8.0)), S((25.0, 12.0)), dxfattribs={"layer": LAYERS["O2"]["tail"][0]})
    doc.saveas(path)
    return path


def answers(variant=None):
    """The engineer's confirmation of the layer table (as he would give it) - the unconfirmed variants leave theirs out."""
    lay = {}
    for gas in GASES:
        for role in ("src", "hdr", "br", "tail"):
            name, mm = LAYERS[gas][role]
            lay[name] = {"gas": gas, "diameter_mm": mm}
    if variant == "split_same_dia":
        lay["MG O2 Ø35"] = {"gas": "O2", "diameter_mm": 35}
        lay[SPLIT_LAYER["VAC"][0]] = {"gas": "VAC", "diameter_mm": 42}
    return {"layers": lay}


VARIANTS = (None, "unconfirmed_named", "unconfirmed_unnamed", "text_contradicts", "outlet_030", "outlet_035", "crossing", "split_same_dia", "second_plant")

if __name__ == "__main__":
    import sys
    out = sys.argv[1] if len(sys.argv) > 1 else "."
    for v in VARIANTS:
        print(build("%s/organised_%s.dxf" % (out, v or "base"), v))
