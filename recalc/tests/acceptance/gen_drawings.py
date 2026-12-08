"""Generator of three unmarked hospital drawings for the blind acceptance tests (own layout, own names)."""
import ezdxf


def _rect(msp, x0, y0, x1, y1, layer, s=1.0):
    pts = [(x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)]
    for a, b in zip(pts, pts[1:]):
        msp.add_line((a[0] * s, a[1] * s), (b[0] * s, b[1] * s), dxfattribs={"layer": layer})


def _bed_block(doc, name, w, l):
    if name in doc.blocks:
        return
    b = doc.blocks.new(name)
    b.add_lwpolyline([(0, 0), (w, 0), (w, l), (0, l)], close=True)
    b.add_line((0, l * 0.8), (w, l * 0.8))


def _floor(doc, msp, ox, oy, s, L, rooms_s, rooms_n, title, bed_block, bed_pitch, lay, text_h, cols=None):
    """One floor: corridor y 0..2.4 (m), rooms south (-6..0) and north (2.4..8.4); coordinates scaled by s."""
    wall, txt, furn = lay
    X = lambda v: (ox + v) * s
    Y = lambda v: (oy + v) * s
    xs = [0.0]
    for r in rooms_s:
        xs.append(xs[-1] + r[1])
    xn = [0.0]
    for r in rooms_n:
        xn.append(xn[-1] + r[1])
    total = max(xs[-1], xn[-1])

    def _wall_with_doors(yv, rooms, cuts):
        """Corridor wall with a 1.2 m door opening at the middle of every room."""
        x = 0.0
        for (name, w, nb), x0 in zip(rooms, cuts):
            d0, d1 = x0 + w / 2 - 0.6, x0 + w / 2 + 0.6
            msp.add_line((X(x), Y(yv)), (X(d0), Y(yv)), dxfattribs={"layer": wall})
            x = d1
        msp.add_line((X(x), Y(yv)), (X(total), Y(yv)), dxfattribs={"layer": wall})
    _wall_with_doors(0, rooms_s, xs)
    _wall_with_doors(2.4, rooms_n, xn)
    # outer
    msp.add_line((X(0), Y(-6)), (X(0), Y(8.4)), dxfattribs={"layer": wall})
    msp.add_line((X(total), Y(-6)), (X(total), Y(8.4)), dxfattribs={"layer": wall})
    msp.add_line((X(0), Y(-6)), (X(total), Y(-6)), dxfattribs={"layer": wall})
    msp.add_line((X(0), Y(8.4)), (X(total), Y(8.4)), dxfattribs={"layer": wall})
    for side, rooms, cuts in (("s", rooms_s, xs), ("n", rooms_n, xn)):
        y0, y1 = (-6, 0) if side == "s" else (2.4, 8.4)
        for (name, w, nbeds), x0 in zip(rooms, cuts):
            if x0 > 0:
                msp.add_line((X(x0), Y(y0)), (X(x0), Y(y1)), dxfattribs={"layer": wall})
            t = msp.add_text(name, dxfattribs={"layer": txt, "height": text_h * s})
            t.set_placement((X(x0 + w / 2 - 1.0), Y((y0 + y1) / 2 + 1.5)))
            for i in range(nbeds):
                bx = x0 + 0.8 + i * bed_pitch
                by = (y0 + 1.0) if side == "s" else (y1 - 3.0)
                msp.add_blockref(bed_block, (X(bx), Y(by)), dxfattribs={"layer": furn, "xscale": s, "yscale": s})
    if cols:  # structural columns at the same grid positions on every floor (lets floors be aligned)
        for cx in (0.4, total / 3, 2 * total / 3, total - 0.4):
            for cy in (0.3, 2.1):
                msp.add_lwpolyline([(X(cx - .2), Y(cy - .2)), (X(cx + .2), Y(cy - .2)), (X(cx + .2), Y(cy + .2)), (X(cx - .2), Y(cy + .2))],
                                   close=True, dxfattribs={"layer": cols})
    t = msp.add_text("CORRIDOR" if title is None else "COULOIR", dxfattribs={"layer": txt, "height": text_h * s})
    t.set_placement((X(total / 2), Y(1.0)))
    if title:
        t = msp.add_text(title, dxfattribs={"layer": txt, "height": text_h * 2 * s})
        t.set_placement((X(total / 2 - 8), Y(-9)))
    return total


def make_hospital_a(path):
    """Metres. French/Arabic/English mixed names; one long corridor; south wards, north ICU and others."""
    doc = ezdxf.new("R2010", setup=True)
    doc.units = 6
    msp = doc.modelspace()
    for l in ("MURS_A", "TXT_NOMS", "MEUBLES"):
        doc.layers.add(l)
    _bed_block(doc, "LIT_HOSPITALIER", 0.9, 2.0)
    south = [("غرفة المرضى 1", 6.5, 2), ("SALLE 2", 6.5, 2), ("WARD 3", 6.5, 3), ("مخزن", 4.0, 0), ("WARD 4", 6.5, 2)]
    north = [("REANIMATION", 8.0, 3), ("ICU 2", 7.0, 2), ("WC", 3.0, 0), ("SOINS INTENSIFS", 8.0, 3), ("BUREAU", 4.0, 0)]
    _floor(doc, msp, 0, 0, 1.0, 32, south, north, None, "LIT_HOSPITALIER", 2.1, ("MURS_A", "TXT_NOMS", "MEUBLES"), 0.5)
    doc.saveas(path)


def make_hospital_b_mm(path):
    """Millimetres. Spanish-ish layers; compact U-less layout, rooms of different widths, beds as blocks BED_1900."""
    doc = ezdxf.new("R2010", setup=True)
    doc.units = 4
    msp = doc.modelspace()
    for l in ("PARED", "ROTULO", "CAMA_MOB"):
        doc.layers.add(l)
    _bed_block(doc, "CAMA_1900", 0.9, 1.9)
    south = [("HABITACION 1 WARD", 5.5, 2), ("WARD 2", 5.5, 2), ("TOILET", 2.5, 0), ("ICU A", 7.0, 3)]
    north = [("SALA UCI", 9.0, 4), ("OFFICE", 4.0, 0), ("WARD 5", 7.5, 3)]
    _floor(doc, msp, 0, 0, 1000.0, 22, south, north, None, "CAMA_1900", 2.0, ("PARED", "ROTULO", "CAMA_MOB"), 0.45)
    doc.saveas(path)


def make_hospital_c_two_floors(path):
    """Metres. Ground floor and first floor side by side (60 m apart), each with a title text."""
    doc = ezdxf.new("R2010", setup=True)
    doc.units = 6
    msp = doc.modelspace()
    for l in ("ARCH-WALL", "ARCH-TEXT", "ARCH-BED", "S-COLUMN"):
        doc.layers.add(l)
    _bed_block(doc, "HOSP_BED", 1.0, 2.1)
    lay = ("ARCH-WALL", "ARCH-TEXT", "ARCH-BED")
    g_s = [("EMERGENCY WARD", 7.0, 3), ("OBSERVATION WARD", 7.0, 3), ("STORE", 5.0, 0)]
    g_n = [("TRIAGE", 6.0, 0), ("RESUS ICU", 8.0, 3), ("RECEPTION", 5.0, 0)]
    f_s = [("MALE WARD", 8.0, 4), ("FEMALE WARD", 8.0, 4)]
    f_n = [("PEDIATRIC WARD", 6.0, 3), ("NICU", 6.0, 3), ("OFFICE", 4.0, 0)]
    _floor(doc, msp, 0, 0, 1.0, 17, g_s, g_n, "GROUND FLOOR PLAN", "HOSP_BED", 2.2, lay, 0.5, "S-COLUMN")
    _floor(doc, msp, 60, 0, 1.0, 16, f_s, f_n, "FIRST FLOOR PLAN", "HOSP_BED", 2.2, lay, 0.5, "S-COLUMN")
    doc.saveas(path)


if __name__ == "__main__":
    import sys
    from pathlib import Path
    d = Path(sys.argv[1]); d.mkdir(parents=True, exist_ok=True)
    make_hospital_a(d / "a.dxf"); make_hospital_b_mm(d / "b_mm.dxf"); make_hospital_c_two_floors(d / "c.dxf")
