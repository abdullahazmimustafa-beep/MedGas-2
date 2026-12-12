"""Independent CAD specifications for the shadow challenge. No engine imports.

Rows run south to north. Equal adjacent characters form one space. Dots are voids.
Every other shared edge is a wall unless explicitly cut by a pair in 'doors' or
'gaps'. A decoy is a negative control, never a real opening. The programme,
opening endpoints and path expectations are design inputs, independent of DXF
labels, rasterization, engine vocabularies and model judgements.
"""
from collections import defaultdict
from dataclasses import dataclass
from itertools import accumulate
import math

import ezdxf
from ezdxf.enums import TextEntityAlignment


@dataclass(frozen=True)
class Case:
    name: str
    grid: str
    doors: str
    paths: str  # '+' means reachable via corridor spaces, '-' means blocked.
    unit: str
    angle: int
    language: str = "en"
    gaps: str = ""
    decoys: str = ""  # pair followed by s (solid wall + swing), l (leak) or w (glass).
    middle: tuple = ("prohibited", "ELECTRICAL", "غرفة كهرباء")
    blank: str = ""
    header_override: int | None = None


CASES = (
    Case("partition", "ABCDEF/xxxyyy/GHIJKL",
         "Ax Bx Cx Dy Ey Fy Gx Hx Ix Jy Ky Ly xy", "+xy", "mm", 0),
    Case("sealed", "ABCDEF/xxxyyy/GHIJKL",
         "Ax Bx Cx Dy Ey Fy Gx Hx Ix Jy Ky Ly", "-xy", "mm", 0, decoys="xys"),
    Case("electrical", "ABCDEFG/xxxqyyy/HIJKLMN",
         "Ax Bx Cx Dq Ey Fy Gy Hx Ix Jx Kq Ly My Ny xq qy", "-xy", "m", 0),
    Case("stair", "ABCDEF/xxqqyy/GHIJKL",
         "Ax Bx Cq Dq Ey Fy Gx Hx Iq Jq Ky Ly xq qy", "-xy", "cm", 90, "ar",
         middle=("prohibited", "STAIRS", "سلم")),
    Case("unmarked", "ABCDEFGH/xxqqqqyy/IJKLMNOP",
         "Ax Bx Cq Dq Eq Fq Gy Hy Ix Jx Kq Lq Mq Nq Oy Py xq qy", "-xy", "mm", 15,
         middle=("non_clinical", "BULK STORE", "مخزن"), blank="q"),
    Case("wayfinding", "ABCDEF/xxqqyy/GHIJKL",
         "Ax Bx Cq Dq Ey Fy Gx Hx Iq Jq Ky Ly xq qy", "-xy", "cm", -30,
         middle=("non_clinical", "CORRIDOR SIGN STORE", "مخزن لافتات الممر")),
    Case("elbow", "ABCD./xxxxE/FGHyI/..JyK/..LyM",
         "Ax Bx Cx Dx Ex Fx Gx Hx Iy Jy Ky Ly My xy", "+xy", "m", 17, "ar"),
    Case("tee", "ABxCD/EFxGH/yyxxx/IJKLM",
         "AB Bx Cx CD EF Fx Gx GH Iy Jy Kx Lx Mx", "+xy", "mm", 90, gaps="xy"),
    Case("dogleg", "ABxCD/EFxGH/IJyyy/..KzL/..MzN",
         "AB Bx Cx CD EF Fx Gx GH IJ Jy Gy Hy Ky Lz Mz Nz xy yz", "+xz", "cm", 33, "ar"),
    Case("cross", "ABzCD/EFzGH/xxzyy/IJzKL/MNzOP",
         "AB Bz Cz CD Ex Fx Gy Hy Ix Jx Ky Ly MN Nz Oz OP xz zy", "+xy", "mm", 45),
    Case("loop", "ABCDEF/xxxxxx/GxqqyH/IxyyyJ/KLMNOP",
         "Ax Bx Cx Dx Ex Fx Gx Hy Ix Jy KI Lx My Ny Oy PJ xq qy xy xy", "+xy",
         "m", 180, "ar", middle=("exterior", "COURTYARD", "فناء")),
    Case("slit", "ABxCD/EFxGH/IJyKL/MNyOP",
         "AB Bx Cx CD EF Fx Gx GH IJ Jy Ky KL MN Ny Oy OP", "-xy", "cm", 21, decoys="xyl"),
    Case("glazing", "ABCDEF/xxxyyy/GHIJKL",
         "Ax Bx Dy Ey Fy Gx Hx Ix Jy Ky Ly BC", "-xy", "m", 270, "ar", decoys="xyw Cxs"),
    Case("conflict", "ABCDEFG/xxxqyyy/HIJKLMN",
         "Ax Bx Cx Dq Ey Fy Gy Hx Ix Jx Kq Ly My Ny xq qy", "-xy", "mm", -12,
         middle=("prohibited", "WC | CORRIDOR", "دورة مياه | ممر")),
    Case("blank_spine", "ABCD../xxxxyy/EFGHIJ/..KLMN",
         "Ax Bx Cx Dx Ex Fx Gx Hx Iy Jy GK HL IM JN", "+xy", "cm", 0, "ar",
         gaps="xy", blank="xyAH"),
    Case("twin_doors", "ABCCDE/xxyyyy/FGHHIJ",
         "Ax Bx Cy Cy Dy Ey Fx Gx Hy Hy Iy Jy xy", "+xy", "m", 9),
    # Two header challenges use separately known design units. Score them apart.
    Case("wrong_header", "ABCDE/xxyyy/FGHIJ",
         "Ax Bx Cy Dy Ey Fx Gx Hy Iy Jy xy", "+xy", "cm", 0, header_override=4),
    Case("no_header_unit", "ABCDE/xxyyy/FGHIJ",
         "Ax Bx Cy Dy Ey Fx Gx Hy Iy Jy", "-xy", "m", 0, "ar", header_override=0),
)

# The fixture designer specifies these uses even where no text will be visible.
PROGRAMME = (
    ("ward", "WARD", "جناح المرضى"),
    ("prohibited", "WC", "دورة مياه"),
    ("critical", "ICU", "العناية المركزة"),
    ("non_clinical", "STAFF OFFICE", "مكتب الموظفين"),
    ("treatment", "TREATMENT", "غرفة علاج"),
    ("radiology", "X-RAY", "الأشعة"),
    ("non_clinical", "STORE", "مخزن"),
    ("prohibited", "KITCHEN", "مطبخ"),
    ("recovery", "RECOVERY", "إفاقة"),
    ("emergency", "EMERGENCY", "الطوارئ"),
    ("theatre", "OPERATING ROOM", "غرفة العمليات"),
    ("newborn", "NURSERY", "حديثو الولادة"),
)
UNITS = {"m": (1, 6), "cm": (100, 5), "mm": (1000, 4)}


def component(start, edges):
    seen = {start}
    todo = [start]
    while todo:
        here = todo.pop()
        for a, b in edges:
            if here in (a, b):
                there = b if here == a else a
                if there not in seen:
                    seen.add(there)
                    todo.append(there)
    return seen


def draw(case, path, *, english_text=False):
    """Emit DXF and return native-coordinate scoring keys kept outside the reader."""
    grid = case.grid.split("/")
    nx, ny = len(grid[0]), len(grid)
    assert all(len(row) == nx for row in grid)
    cells = defaultdict(list)
    for j, row in enumerate(grid):
        for i, name in enumerate(row):
            if name != ".":
                cells[name].append((i, j))
    for name, tiles in cells.items():
        edges = [(a, b) for a in tiles for b in tiles if math.dist(a, b) == 1]
        assert len(component(tiles[0], edges)) == len(tiles), (case.name, name, "split space")

    # Narrow rows and columns model perpendicular gallery runs.
    def cuts(lines):
        return list(accumulate((2.9 if any(t in "xyz" for t in line) and
                                all(t in "xyzq." for t in line) else (4.9, 5.7, 5.3)[i % 3]
                                for i, line in enumerate(lines)), initial=0))

    x, y = cuts(zip(*grid)), cuts(grid)
    scale, code = UNITS[case.unit]
    doc = ezdxf.new("R2010", units=code)
    if case.header_override is not None:
        doc.header["$INSUNITS"] = case.header_override
    ms = doc.modelspace()
    arabic = case.language == "ar"
    language = "en" if english_text else case.language
    wall, door, text = ("جدار", "باب", "أسماء") if arabic else ("A-WALL", "A-DOOR", "A-ROOM")
    for layer in (wall, door, text, "A-GLAZ", "SHEET"):
        doc.layers.add(layer)
    theta = math.radians(case.angle)
    co, si = math.cos(theta), math.sin(theta)

    def xy(u, v):
        return [round(z * scale, 7) for z in (u * co - v * si - 47.239, v * co + u * si + 13.852)]

    def line(start, end, layer):
        attrs = {"layer": layer}
        if layer == wall and (arabic or case.unit == "cm"):
            ms.add_lwpolyline([start, end], dxfattribs=attrs)
        else:
            ms.add_line(start, end, dxfattribs=attrs)

    def label(word, point, layer=text):
        if word:
            ms.add_text(word, height=.18 * scale, rotation=case.angle, dxfattribs={"layer": layer}
                        ).set_placement(point, align=TextEntityAlignment.MIDDLE_CENTER)

    ms.add_lwpolyline([xy(-4, -4), xy(x[-1]+4, -4), xy(x[-1]+4, y[-1]+4), xy(-4, y[-1]+4)],
                      close=True, dxfattribs={"layer": "SHEET"})
    label("LEVEL 01", xy(x[-1]/2, -2), "SHEET")
    rooms = {}
    for name, tiles in sorted(cells.items()):
        use = (("corridor", "CORRIDOR", "ممر") if name in "xyz" else case.middle if name == "q"
               else PROGRAMME[(ord(name) - ord("A")) % len(PROGRAMME)])
        points = [xy((x[i]+x[i+1])/2, (y[j]+y[j+1])/2) for i, j in tiles]
        word = "" if name in case.blank else use[2 if language == "ar" else 1]
        label(word, points[0])
        rooms[name] = dict(kind=use[0], label=word, probes=points)

    def space(i, j):
        return grid[j][i] if 0 <= i < nx and 0 <= j < ny else "."

    boundaries = defaultdict(list)
    for i in range(nx+1):
        for j in range(ny+1):
            for vertical, other in ((True, space(i-1, j)), (False, space(i, j-1))):
                a = space(i, j)
                if a == other:
                    continue
                length = y[j+1]-y[j] if vertical else x[i+1]-x[i]
                boundaries["".join(sorted((a, other)))].append((x[i], y[j], length, vertical))

    cuts_by_pair = defaultdict(list)
    for pair in case.doors.split():
        cuts_by_pair["".join(sorted(pair))].append("swing")
    for pair in case.gaps.split():
        cuts_by_pair["".join(sorted(pair))].append("gap")
    for spec in case.decoys.split():
        cuts_by_pair["".join(sorted(spec[:2]))].append(spec[-1])
    assert cuts_by_pair.keys() <= boundaries.keys(), (case.name, cuts_by_pair.keys() - boundaries.keys())
    openings, negatives = [], []
    for pair, sides in sorted(boundaries.items()):
        styles = cuts_by_pair.get(pair, [])
        assert len(styles) <= len(sides), (case.name, pair)
        for k, (u, v, length, vertical) in enumerate(sides):
            def at(d):
                return xy(u if vertical else u+d, v+d if vertical else v)

            if k >= len(styles):
                line(at(0), at(length), wall)
                continue
            style = styles[k]
            width = {"swing": (.91, 1.07, 1.18)[len(openings) % 3],
                     "gap": 1.64, "l": .25, "w": 1.28, "s": .99}[style]
            low, high = (length-width)/2, (length+width)/2
            assert low > .3
            if style == "s":
                line(at(0), at(length), wall)
            else:
                line(at(0), at(low), wall)
                line(at(high), at(length), wall)
            if style == "w":
                line(at(low), at(high), "A-GLAZ")
            if style in ("swing", "s"):
                line(at(low), xy(u-width, v+low) if vertical else xy(u+low, v+width), door)
                start = case.angle + 90 * vertical
                ms.add_arc(at(low), width * scale, start, start+90, dxfattribs={"layer": door})
            group = openings if style in ("swing", "gap") else negatives
            group.append(dict(pair=pair, style=style, xy=at(length/2), width_m=width))

    paths = {}
    allowed = [o["pair"] for o in openings if all(rooms[n]["kind"] == "corridor" for n in o["pair"])]
    for sign, start, finish in case.paths.split():
        assert (finish in component(start, allowed)) == (sign == "+"), case.name
        paths[start+finish] = sign == "+"
    doc.saveas(path)
    return dict(unit=case.unit, language=language, angle=case.angle, rooms=rooms,
                openings=openings, negatives=negatives, paths=paths)
