"""Generate three independent synthetic DXFs for a blind room classification experiment.

Usage: python fixtures.py OUTPUTDIR
Run this outside the application. The manifest contains units and scope only.
Keep keys.json outside the evidence supplied to the reader. A sample inside an
unlabelled room denotes its intended use even when the drawing does not settle it.
All dimensions in the specifications below are metres. Exported key coordinates
are in the drawing coordinate system. No engine code is used to generate the data.
"""
import argparse
from itertools import accumulate
import json
from pathlib import Path

import ezdxf
from ezdxf.enums import TextEntityAlignment


# Each bay has an independent design use, optional visible label and furnishing.
# Left and right banks may have different numbers of bays and different widths.
PROGRAMS = [
    dict(file="a.dxf", unit="mm", offset=(48.25, -29.7), turn=False,
         layers=("A-WALL", "A-DOOR", "A-ROOM", "FURN-A", "SHEET"),
         depths=(5.6, 2.6, 6.2), style="line", spine="MAIN CORRIDOR",
         lower=[(6, "ward", "INPATIENT 01", "pair"), (5.4, "ward", "WARD 02", "bed"),
                (4.2, "prohibited", "WC", "basin"), (5.6, "non_clinical", "CLEAN STORE", None),
                (6.8, "ward", "", "pair")],
         upper=[(5, "treatment", "DRESSING", "couch"), (6.4, "emergency", "RESUS", "bed"),
                (5.6, "treatment", "PROCEDURE", "couch"), (5.5, "non_clinical", "STAFF BASE", "desk"),
                (5.5, "non_clinical", "", "desk")]),
    dict(file="b.dxf", unit="cm", offset=(-38.4, 103.55), turn=True,
         layers=("جدران", "أبواب", "تسميات", "تجهيزات", "إطار"),
         depths=(6.8, 3.2, 5.8), style="poly", spine="",
         lower=[(7.4, "critical", "العناية المركزة", "pair"), (6.8, "critical", "", "pair"),
                (5, "non_clinical", "مخزن", None), (6, "recovery", "إفاقة", "bed")],
         upper=[(5.2, "non_clinical", "مكتب الطبيب", "desk"), (4.6, "prohibited", "دورة مياه", "basin"),
                (5.4, "newborn", "حديثو الولادة", "cot"), (4.6, "nicu", "عناية الخدج", "cot"),
                (5.4, "non_clinical", "استراحة", "desk")]),
    dict(file="c.dxf", unit="m", offset=(124.63, 51.26), turn=False,
         layers=("AR-MURS", "PORTES", "NOM-LOCAL", "MOBILIER", "CARTOUCHE"),
         depths=(5.2, 2.9, 7.1), style="double", spine="DÉGAGEMENT",
         lower=[(5.4, "non_clinical", "BUREAU", "desk"), (6, "radiology", "RADIOGRAPHIE", "couch"),
                (5.1, "radiology", "TDM", "couch"), (4.1, "prohibited", "SANITAIRES", "basin"),
                (5.6, "non_clinical", "RÉSERVE", None), (5, "treatment", "", "couch")],
         upper=[(7, "theatre", "SALLE OPÉRATOIRE", "table"), (6.5, "recovery", "SSPI", "pair"),
                (5.5, "ldr", "ACCOUCHEMENT", "bed"), (6.8, "treatment", "SOINS", "couch"),
                (5.4, "non_clinical", "LOCAL 12", None)]),
]


def draw(spec, folder):
    unit = spec["unit"]
    scale, code = {"m": (1, 6), "cm": (100, 5), "mm": (1000, 4)}[unit]
    dx, dy = spec["offset"]
    doc = ezdxf.new("R2010", units=code)
    ms = doc.modelspace()
    wall, door, text, furniture, title = spec["layers"]
    for layer, colour in zip(spec["layers"], (7, 3, 2, 4, 8)):
        doc.layers.add(layer, color=colour)

    def xy(x, y):
        if spec["turn"]:
            x, y = -y, x
        return (round((x + dx) * scale, 6), round((y + dy) * scale, 6))

    def line(x1, y1, x2, y2, layer=wall):
        ends = [xy(x1, y1), xy(x2, y2)]
        if spec["style"] == "poly" and layer == wall:
            ms.add_lwpolyline(ends, dxfattribs={"layer": layer})
        else:
            ms.add_line(*ends, dxfattribs={"layer": layer})

    def label(x, y, word, layer=text, height=.21):
        if word:
            ms.add_text(word, height=height * scale, dxfattribs={"layer": layer}).set_placement(
                xy(x, y), align=TextEntityAlignment.MIDDLE_CENTER)

    def fixture(x, y, role):
        if not role:
            return
        symbol = {"pair": "bed", "bed": "bed", "cot": "cot", "couch": "couch",
                  "table": "table", "desk": "desk", "basin": "basin"}[role]
        name, w, h = {"bed": ("BED-S", .95, 2.05), "cot": ("N-CRADLE", .62, 1.02),
                      "couch": ("COUCH", .75, 1.90), "table": ("SURGICAL TABLE", .72, 2.12),
                      "desk": ("DESK", 1.55, .72), "basin": ("WHB", .60, .43)}[symbol]
        if name not in doc.blocks:
            block = doc.blocks.new(name)
            w, h = w * scale, h * scale
            block.add_lwpolyline([(-w/2, -h/2), (w/2, -h/2), (w/2, h/2), (-w/2, h/2)], close=True)
            if symbol == "basin":
                block.add_circle((0, 0), .31 * h)
            else:
                block.add_line((-w/2, .28*h), (w/2, .28*h))
        for offset in ((-1.2, 1.2) if role == "pair" else (0,)):
            ms.add_blockref(name, xy(x + offset, y),
                            dxfattribs={"layer": furniture, "rotation": 90 if spec["turn"] else 0})

    low, width, high = spec["depths"]
    length = sum(t[0] for t in spec["lower"])
    assert abs(length - sum(t[0] for t in spec["upper"])) < 1e-8
    height = low + width + high
    # Paper frame separated from the building by clear space, with a title cell.
    ms.add_lwpolyline([xy(-3, -4), xy(length + 3, -4), xy(length + 3, height + 3),
                       xy(-3, height + 3)], close=True, dxfattribs={"layer": title})
    line(length - 6, -2, length + 3, -2, title)
    line(length - 6, -4, length - 6, -2, title)
    line(length, -4, length, -2, title)
    label(length - 3, -3, "LEVEL 01", title, .27)
    label(length + 1.5, -3, "1 / 100", title)
    label(length * .47, low + width / 2, spec["spine"])
    keys = [{"xy": xy(length * .57, low + width / 2), "kind": "corridor"}]
    line(0, 0, 0, height)
    line(length, 0, length, height)
    for bank, base, edge, sign in (("lower", low, 0, -1), ("upper", low + width, height, 1)):
        bays = spec[bank]
        cuts = list(accumulate((b[0] for b in bays), initial=0))
        for x in cuts[1:-1]:
            line(x, edge, x, base)
            if spec["style"] == "double":
                line(x + .16, edge, x + .16, base)
        for i, ((span, kind, word, role), x) in enumerate(zip(bays, cuts)):
            line(x, edge, x + span, edge)
            # Alternating door jambs, unscaled clearance and a quarter-circle swing.
            gap = (.92, 1.04, 1.12)[i % 3]
            hinge = x + (.78 if i % 2 else span - gap - .72)
            for face in ([base, base + sign * .16] if spec["style"] == "double" else [base]):
                line(x, face, hinge, face)
                line(hinge + gap, face, x + span, face)
            line(hinge, base, hinge, base + sign * gap, door)
            start = (0 if sign > 0 else -90) + 90 * int(spec["turn"])
            ms.add_arc(xy(hinge, base), gap * scale, start, start + 90, dxfattribs={"layer": door})
            cx = x + span / 2
            label(cx, base + sign * 1.72, word)
            fixture(cx, edge - sign * 1.65, role)
            keys.append({"xy": xy(cx + .46, base + sign * 2.35), "kind": kind})
    doc.saveas(folder / spec["file"])
    return keys


def main(folder):
    folder.mkdir(parents=True, exist_ok=True)
    ezdxf.options.write_fixed_meta_data_for_testing = True
    cases, keys = [], {}
    for spec in PROGRAMS:
        name = spec["file"]
        cases.append({"file": name, "unit": spec["unit"], "scope": "One storey inside the sheet frame"})
        keys[name] = draw(spec, folder)
    for name, data in (("cases", cases), ("keys", keys)):
        (folder / (name + ".json")).write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("outputdir", type=Path)
    main(cli.parse_args().outputdir)
