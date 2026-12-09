"""Own-made hospital drawings for the acceptance tests (ezdxf).

Three layouts, none copied from a real project:
  make_mm_two_floors  - millimetres, offset, English+Arabic mixed labels, two floors side by side
  make_m_rotated      - metres, whole drawing rotated 27 degrees and offset, Arabic layer/block names
  make_marked         - like the mm drawing but with gas terminal-unit blocks on gas layers
"""
import math
import ezdxf


class Xf:
    """Similarity transform: scale, rotate (deg), translate."""
    def __init__(self, s=1.0, rot=0.0, dx=0.0, dy=0.0):
        self.s, self.rot, self.dx, self.dy = s, rot, dx, dy
        self.c, self.sn = math.cos(math.radians(rot)), math.sin(math.radians(rot))

    def p(self, x, y):
        x, y = x * self.s, y * self.s
        return (x * self.c - y * self.sn + self.dx, x * self.sn + y * self.c + self.dy)


def _rect(msp, xf, x0, y0, x1, y1, layer):
    pts = [xf.p(x0, y0), xf.p(x1, y0), xf.p(x1, y1), xf.p(x0, y1)]
    msp.add_lwpolyline(pts, close=True, dxfattribs={"layer": layer})


def _bed_block(doc, name, w, h):
    b = doc.blocks.new(name)
    b.add_lwpolyline([(0, 0), (w, 0), (w, h), (0, h)], close=True)
    b.add_line((0, 0), (w, h))
    b.add_line((0, h), (w, 0))
    return b


def _text(msp, xf, txt, x, y, h, layer):
    t = msp.add_text(txt, height=h * xf.s, dxfattribs={"layer": layer, "rotation": xf.rot})
    t.set_placement(xf.p(x, y))
    return t


def build(path, *, unit_scale, xf, layers, bed_block, rooms_plan, floor_titles,
          gas_blocks=None, floor_dx=40.0):
    """unit_scale only documents the unit; coordinates are given in metres and
    multiplied by xf.s (1000 for mm). Each floor is 30 x 14 m, corridor y 6..8."""
    doc = ezdxf.new("R2010")
    doc.header["$INSUNITS"] = 4 if unit_scale == 1000 else 6
    for ly in layers.values():
        if ly not in doc.layers:
            doc.layers.add(ly)
    bw, bh = 1.0, 2.0
    _bed_block(doc, bed_block, bw * xf.s, bh * xf.s)
    if gas_blocks:
        for gname in gas_blocks.values():
            g = doc.blocks.new(gname)
            g.add_circle((0, 0), 0.12 * xf.s)
    msp = doc.modelspace()
    for fi, plan in enumerate(rooms_plan):
        ox = fi * floor_dx
        f = lambda x, y: (x + ox, y)
        # outer walls, corridor walls
        _rect(msp, xf, ox, 0, ox + 30, 14, layers["wall"])
        for y in (6, 8):
            a, b = xf.p(ox, y), xf.p(ox + 30, y)
            msp.add_line(a, b, dxfattribs={"layer": layers["wall"]})
        # room partitions
        for k in range(1, 4):
            for y0, y1 in ((0, 6), (8, 14)):
                a, b = xf.p(ox + 7.5 * k, y0), xf.p(ox + 7.5 * k, y1)
                msp.add_line(a, b, dxfattribs={"layer": layers["wall"]})
        # corridor text
        _text(msp, xf, "CORRIDOR", ox + 12, 6.8, 0.35, layers["text"])
        # rooms: plan = list of 8 entries (label or None, n_beds); south row then north row
        idx = 0
        for (y0, y1) in ((0, 6), (8, 14)):
            for k in range(4):
                label, nbeds = plan[idx]
                idx += 1
                rx0, rx1 = ox + 7.5 * k, ox + 7.5 * (k + 1)
                if label:
                    _text(msp, xf, label, rx0 + 0.6, y1 - 0.8, 0.35, layers["text"])
                for b in range(nbeds):
                    bx = rx0 + 1.0 + b * 1.8
                    by = y0 + 1.0 if y0 == 0 else y0 + 1.0
                    msp.add_blockref(bed_block, xf.p(bx, by),
                                     dxfattribs={"layer": layers["bed"], "rotation": xf.rot})
                    if gas_blocks:
                        for gk, gname in gas_blocks.items():
                            off = {"O2": 0.2, "VAC": 0.5, "AIR": 0.8}[gk]
                            msp.add_blockref(gname, xf.p(bx + off, by + 2.2),
                                             dxfattribs={"layer": layers["gas_" + gk]})
        _text(msp, xf, floor_titles[fi], ox + 10, -2.5, 0.8, layers["text"])
    doc.saveas(path)
    return path


PLAN_GROUND = [
    # south row (y 0..6); spare beds are parked in the store rooms
    ("ICU", 3), ("Ward 1", 3), ("icu.", 2), ("Store", 2),
    # north row (y 8..14)
    (None, 2), ("Operating Theatre", 2), ("STORE.", 2), (None, 2),
]
PLAN_FIRST = [
    ("ICU", 3), ("Ward 2", 3), ("Pharmacy", 2), (None, 0),
    (None, 2), ("PHARMACY ", 2), ("Linen-Room", 2), (None, 2),
]


def make_mm_two_floors(path, revised=False, angle=0.0, unit_mm=True):
    """revised=True is a later revision of the same drawing: the architect
    wrote a name into one room that was unnamed before."""
    ground = list(PLAN_GROUND)
    if revised:
        ground[4] = ("Day Room", 2)
    xf = Xf(1000, angle, 250000, -90000) if unit_mm else Xf(1, angle, 250, -90)
    return build(path, unit_scale=1000 if unit_mm else 1, xf=xf,
                 layers=dict(wall="A-WALL-MM", text="A-ANNO-TXT", bed="FURN-PT"),
                 bed_block="PT_BED_01", rooms_plan=[ground, PLAN_FIRST],
                 floor_titles=["GROUND FLOOR PLAN", "FIRST FLOOR PLAN"])


def make_m_rotated(path):
    return build(path, unit_scale=1, xf=Xf(1, 27, 120.0, 45.0),
                 layers=dict(wall="جدران", text="نصوص", bed="أسرّة"),
                 bed_block="سرير_مريض", rooms_plan=[PLAN_FIRST, PLAN_GROUND],
                 floor_titles=["الطابق الارضي", "الطابق الاول"])


def make_marked(path):
    """Drawing with the engineer's marks: terminal-unit blocks on gas layers,
    one AVSU block and one closed polyline (layer MG-ZONE) per bedded room,
    one riser circle per gas on every floor."""
    gl = dict(wall="A-WALL-MM", text="A-ANNO-TXT", bed="FURN-PT",
              gas_O2="OXYGEN", gas_VAC="VACUUM", gas_AIR="MED_AIR")
    build(path, unit_scale=1000, xf=Xf(1000, 0, 250000, -90000),
          layers=gl, bed_block="PT_BED_01",
          rooms_plan=[PLAN_GROUND, PLAN_FIRST],
          floor_titles=["GROUND FLOOR PLAN", "FIRST FLOOR PLAN"],
          gas_blocks=dict(O2="O2_OUTLET", VAC="VAC_OUTLET", AIR="AIR_OUTLET"))
    doc = ezdxf.readfile(path)
    msp = doc.modelspace()
    doc.layers.add("MG-ZONE")
    av = doc.blocks.new("AVSU")
    av.add_lwpolyline([(0, 0), (400, 0), (400, 400), (0, 400)], close=True)
    mm = lambda x, y: (250000 + x * 1000, -90000 + y * 1000)
    for fi, plan in enumerate([PLAN_GROUND, PLAN_FIRST]):
        ox, idx = fi * 40, 0
        for (y0, y1) in ((0, 6), (8, 14)):
            for k in range(4):
                _, n = plan[idx]
                idx += 1
                if n == 0:
                    continue
                x0, x1 = ox + 7.5 * k + 0.2, ox + 7.5 * (k + 1) - 0.2
                pts = [mm(x0, y0 + .2), mm(x1, y0 + .2), mm(x1, y1 - .2), mm(x0, y1 - .2)]
                msp.add_lwpolyline(pts, close=True, dxfattribs={"layer": "MG-ZONE"})
                msp.add_blockref("AVSU", (pts[0][0] + 300, pts[0][1] + 3000),
                                 dxfattribs={"layer": "OXYGEN"})
        for i, lay in enumerate(("OXYGEN", "VACUUM", "MED_AIR")):
            msp.add_circle(mm(ox + 1 + 0.4 * i, 7), 100, dxfattribs={"layer": lay})
    doc.saveas(path)
    return path


def make_m_rotated_twin(path):
    """Same room plan as make_mm_two_floors, but metres, rotated 27 degrees,
    offset, Arabic layer names. Used to check rotation/unit invariance."""
    return build(path, unit_scale=1, xf=Xf(1, 27, 120.0, 45.0),
                 layers=dict(wall="جدران", text="نصوص", bed="أسرّة"),
                 bed_block="PT_BED_01", rooms_plan=[PLAN_GROUND, PLAN_FIRST],
                 floor_titles=["GROUND FLOOR PLAN", "FIRST FLOOR PLAN"])
