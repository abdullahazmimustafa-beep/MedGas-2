"""Generator of synthetic hospital drawings for the 6c acceptance tests (own layouts, layers, units).

Every drawing is a single floor: a long corridor along local x with rooms on both sides, a plant room at the
west end, one riser (a row of small circles, one per gas), one AVSU + one MG-ZONE ring per group of rooms.
Local coordinates are metres; `Frame` turns them into drawing units, rotation and offset.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from pathlib import Path

import ezdxf


@dataclass
class Frame:
    scale: float = 1.0        # drawing units per metre (1 = m, 100 = cm, 1000 = mm)
    rot_deg: float = 0.0
    off: tuple = (0.0, 0.0)   # offset in metres, applied after rotation

    def pt(self, x, y):
        c, s = math.cos(math.radians(self.rot_deg)), math.sin(math.radians(self.rot_deg))
        return ((x * c - y * s + self.off[0]) * self.scale, (x * s + y * c + self.off[1]) * self.scale)

    def inv(self, X, Y):
        """Drawing coordinates in the drawing's own unit -> local metres."""
        x, y = X / self.scale - self.off[0], Y / self.scale - self.off[1]
        c, s = math.cos(math.radians(self.rot_deg)), math.sin(math.radians(self.rot_deg))
        return (x * c + y * s, -x * s + y * c)

    def L(self, v):
        return v * self.scale


@dataclass
class Spec:
    name: str
    frame: Frame
    gas_layers: dict = field(default_factory=lambda: {"O2": "O2 LINE", "VAC": "VAC LINE", "MA4": "MA4 LINE"})
    wall_layer: str = "WALLS"
    text_layer: str = "ROOM-TEXT"
    bed_block: str = "BHU O2 VAC MA4"
    avsu_block: str = "AVSU 3 GASES"
    corridor_len: float = 60.0
    rooms_per_side: int = 8
    room_w: float = 6.0
    room_d: float = 6.0
    corridor_w: float = 2.6
    beds_per_room: int = 2
    zone_rooms: int = 4           # rooms per side per zone
    corridor_texts: tuple = ("CORRIDOR",)
    riser_label: str | None = None
    riser_label_at: tuple | None = None
    annex_w: float = 0.0               # a closed room east of the building, entered from the corridor's east end
    annex_h: float = 0.0
    annex_texts: tuple = ()            # texts written inside the annex
    room_names: tuple = ("WARD", "ICU", "TREATMENT", "OFFICE")
    mark: bool = True              # terminal units on gas layers + AVSU + MG-ZONE
    bad_layer_rooms: tuple = ()    # indices (side,idx) whose beds are put on a non gas layer
    bad_layer: str = "FURNITURE"
    riser_x: float = 3.0
    plant_x: float = -9.0
    riser: bool = True
    stray: tuple = ()                  # (block, layer, x, y) extra blocks, local metres
    furniture_in_rooms: bool = False   # SOFA blocks on the bad layer in every room (not terminal units)
    divider_x: float | None = None     # full-height wall, no opening
    divider_layer: str = "WALLS"
    only_east_of: float | None = None   # beds/zones only east of this x
    riser_y: float = 0.0
    zone_short_m: float = 0.0          # task Z: the zone rings stop this much short of the outer wall (beds left outside)
    bed_attribs: tuple = ()            # task Z: (tag, value) attributes written on every bed-head insert
    bad_bed_block: str | None = None   # task Z: another block name for the beds on the bad layer
    doors: bool = True
    plant_door: bool = True


def _line(msp, f, a, b, layer):
    msp.add_line(f.pt(*a), f.pt(*b), dxfattribs={"layer": layer})


def _rect_walls(msp, f, x0, y0, x1, y1, layer, gaps=()):
    """Closed rectangle; `gaps` = list of (side, centre, width) openings (side in S,N,W,E)."""
    def seg(a, b, side, along_x):
        lo, hi = (a[0], b[0]) if along_x else (a[1], b[1])
        cuts = sorted((c - w / 2, c + w / 2) for s, c, w in gaps if s == side)
        cur = lo
        for c0, c1 in cuts:
            if c0 > cur:
                _line(msp, f, (cur, a[1]) if along_x else (a[0], cur), (c0, a[1]) if along_x else (a[0], c0), layer)
            cur = max(cur, c1)
        if cur < hi:
            _line(msp, f, (cur, a[1]) if along_x else (a[0], cur), (hi, a[1]) if along_x else (a[0], hi), layer)
    seg((x0, y0), (x1, y0), "S", True)
    seg((x0, y1), (x1, y1), "N", True)
    seg((x0, y0), (x0, y1), "W", False)
    seg((x1, y0), (x1, y1), "E", False)


def _text(msp, f, s, x, y, h=0.35, layer="ROOM-TEXT"):
    t = msp.add_text(s, dxfattribs={"layer": layer, "height": f.L(h), "rotation": f.rot_deg})
    t.set_placement(f.pt(x, y))
    return t


def _define_block(doc, name, f, kind):
    if name in doc.blocks:
        return
    b = doc.blocks.new(name)
    r = f.L(0.25)
    if kind == "avsu":
        b.add_lwpolyline([(-r, -r), (r, -r), (r, r), (-r, r)], close=True)
        b.add_line((-r, -r), (r, r))
    else:
        b.add_circle((0, 0), r * 0.6)
        b.add_line((-r, 0), (r, 0))
        b.add_line((0, -r), (0, r))


def build(spec: Spec, path) -> dict:
    f = spec.frame
    doc = ezdxf.new("R2010", setup=True)
    doc.header["$INSUNITS"] = {1.0: 6, 100.0: 5, 1000.0: 4}.get(f.scale, 6)
    msp = doc.modelspace()
    for ly in [spec.wall_layer, spec.text_layer, "MG-ZONE", spec.bad_layer, *spec.gas_layers.values()]:
        if ly not in doc.layers:
            doc.layers.add(ly)
    _define_block(doc, spec.bed_block, f, "bed")
    _define_block(doc, spec.avsu_block, f, "avsu")
    cw, rw, rd, L = spec.corridor_w, spec.room_w, spec.room_d, spec.corridor_len
    hw = cw / 2
    n = spec.rooms_per_side
    xs0 = 0.0
    xs1 = n * rw
    info = {"beds": 0, "rooms": 0, "zones": 0}
    # exterior shell
    _rect_walls(msp, f, xs0, -hw - rd, xs1, hw + rd, spec.wall_layer, gaps=[("E", 0.0, 1.0)] if spec.annex_w else [])
    # corridor walls (with a door opening per room), partitions
    for side, sgn in (("N", 1), ("S", -1)):
        y_c = sgn * hw
        cuts = [(xs0 + (i + 0.5) * rw - 0.55, xs0 + (i + 0.5) * rw + 0.55) for i in range(n)] if spec.doors else []
        cur = xs0
        for c0, c1 in cuts:
            _line(msp, f, (cur, y_c), (c0, y_c), spec.wall_layer)
            cur = c1
        _line(msp, f, (cur, y_c), (xs1, y_c), spec.wall_layer)
        for i in range(1, n):
            _line(msp, f, (xs0 + i * rw, y_c), (xs0 + i * rw, sgn * (hw + rd)), spec.wall_layer)
    # room names + beds
    bedpos = []
    for side, sgn in (("N", 1), ("S", -1)):
        for i in range(n):
            cx = xs0 + (i + 0.5) * rw
            name = spec.room_names[(i + (0 if sgn > 0 else 1)) % len(spec.room_names)]
            _text(msp, f, f"{name} {side}{i + 1}", cx - 1.6, sgn * (hw + rd / 2), layer=spec.text_layer)
            info["rooms"] += 1
            for b in range(spec.beds_per_room):
                bx = cx - rw / 2 + (b + 0.5) * rw / spec.beds_per_room
                by = sgn * (hw + rd - 0.5)
                bedpos.append((side, i, bx, by))
    if spec.divider_x is not None:
        for dx in (spec.divider_x, spec.divider_x + 0.3):
            _line(msp, f, (dx, -hw - rd), (dx, hw + rd), spec.divider_layer)
    # corridor texts / riser label
    for k, t in enumerate(spec.corridor_texts):
        _text(msp, f, t, 10.0 + 14 * k, 0.0, layer=spec.text_layer)
    if spec.riser_label:
        ax, ay = spec.riser_label_at or (spec.riser_x + 6, 0.0)
        _text(msp, f, spec.riser_label, ax, ay, layer=spec.text_layer)
    # annex: a closed room at the east end of the corridor, with a door from the corridor
    annex_box = None
    if spec.annex_w:
        ax0, ax1, ay = xs1, xs1 + spec.annex_w, spec.annex_h / 2
        _rect_walls(msp, f, ax0, -ay, ax1, ay, spec.wall_layer, gaps=[("W", 0.0, 1.0)])
        for k, t in enumerate(spec.annex_texts):
            _text(msp, f, t, ax0 + 0.3, ay - 0.6 - 0.5 * k, h=0.25, layer=spec.text_layer)
        annex_box = (ax0, -ay, ax1, ay)
    info["annex_box"] = annex_box
    # plant room west of the building, joined to the corridor by a door opening
    px0, px1 = spec.plant_x, 0.0
    _rect_walls(msp, f, px0, -hw, px1, hw, spec.wall_layer, gaps=[("E", 0.0, 1.4)] if spec.plant_door else [])
    _text(msp, f, "PLANT", px0 + 1.0, 1.0, layer=spec.text_layer)
    if spec.mark:
        gl = spec.gas_layers
        first_layer = list(gl.values())[0]
        # plant blocks
        for k, nm in enumerate(("OXYGEN MANIFOLD", "VACUUM PUMP", "MEDICAL AIR COMPRESSOR")):
            _define_block(doc, nm, f, "bed")
            msp.add_blockref(nm, f.pt(px0 + 1.5 + 2.0 * k, -0.4), dxfattribs={"layer": spec.wall_layer, "rotation": f.rot_deg})
        # riser: one circle per gas, in a row
        for k, (g, ly) in enumerate(gl.items() if spec.riser else []):
            msp.add_circle(f.pt(spec.riser_x + 0.4 * k, spec.riser_y), f.L(0.1), dxfattribs={"layer": ly})
        # beds
        bad = set(spec.bad_layer_rooms)
        for side, i, bx, by in bedpos:
            if spec.only_east_of is not None and bx < spec.only_east_of:
                continue
            ly = spec.bad_layer if (side, i) in bad else first_layer
            nm = spec.bad_bed_block if (side, i) in bad and spec.bad_bed_block else spec.bed_block
            _define_block(doc, nm, f, "bed")
            ref = msp.add_blockref(nm, f.pt(bx, by), dxfattribs={"layer": ly, "rotation": f.rot_deg})
            for tag, val in spec.bed_attribs:
                ref.add_attrib(tag, val, f.pt(bx, by), dxfattribs={"layer": ly, "height": f.L(0.1)})
            info["beds"] += 1
        # zones
        zr = spec.zone_rooms
        z = 0
        for z0 in range(0, n, zr):
            z1 = min(n, z0 + zr)
            if spec.only_east_of is not None and xs0 + z1 * rw <= spec.only_east_of:
                continue
            x0, x1 = xs0 + z0 * rw + 0.15, xs0 + z1 * rw - 0.15
            z += 1
            yo = hw + rd - 0.15 - spec.zone_short_m
            pts = [f.pt(x0, -yo), f.pt(x1, -yo), f.pt(x1, yo), f.pt(x0, yo)]
            msp.add_lwpolyline(pts, close=True, dxfattribs={"layer": "MG-ZONE"})
            ax = (x0 + x1) / 2
            msp.add_blockref(spec.avsu_block, f.pt(ax, hw - 0.4), dxfattribs={"layer": first_layer, "rotation": f.rot_deg})
            _text(msp, f, f"Z{z:02d}", ax + 0.5, hw - 0.5, h=0.3, layer="MG-ZONE")
            info["zones"] += 1
    for blk, ly, x, y in spec.stray:
        _define_block(doc, blk, f, "bed")
        msp.add_blockref(blk, f.pt(x, y), dxfattribs={"layer": ly, "rotation": f.rot_deg})
    if spec.furniture_in_rooms:
        _define_block(doc, "SOFA", f, "bed")
        for side, sgn in (("N", 1), ("S", -1)):
            for i in range(n):
                msp.add_blockref("SOFA", f.pt(xs0 + (i + 0.5) * rw, sgn * (hw + 2.0)), dxfattribs={"layer": spec.bad_layer, "rotation": f.rot_deg})
    info["frame"] = f
    doc.saveas(str(path))
    return info
