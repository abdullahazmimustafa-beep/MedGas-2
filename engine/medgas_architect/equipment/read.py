"""Read the equipment the engineer has marked on a drawing (v3.0).

Marked items: terminal units and AVSUs (blocks on gas/medical-gas layers), risers (small circles on gas layers,
one per gas in a row), the source (plant blocks), and the AVSU groups (closed polylines on ``MG-ZONE``; a
terminal belongs to the polygon containing it; the label text inside names the group).

Nothing here guesses a position. What cannot be read is reported in ``issues`` with its location:
``no_zone`` (terminal outside every group), ``zone_avsu_count`` (group with zero or several AVSUs),
``unknown_equipment`` (block on a gas layer with an unknown name and no group), ``floor`` (outside every floor),
``terminal_off_gas_layer`` (engine 4.0: a terminal-unit block on a non-gas layer inside a group: it gets no gas).

engine 4.1 (task Z): two recurring slips are settled by a general rule and listed, never silently, as assumptions
(``Equipment.assumed``; one item per floor and rule in the run's check, validate/invariants.py):
``nearest_zone``   a terminal outside every group but within ``zone_snap_m`` of one group, the next group at least
                   ``zone_snap_margin_ratio`` times farther, belongs to that group;
``non_gas_layer``  a terminal-unit block on a non-gas layer inside a group whose own name, attributes or labels
                   declare its gases is read with those gases (a block is terminal-like by its name or definition only;
                   attributes give gases, never the role);
``duplicate_symbol`` such a block within ``duplicate_symbol_m`` of a unit marked on a gas layer in the same room is
                   that unit's duplicate symbol: not read;
``service_block``  a block that lists gases in its attributes without being terminal-like (a room tag): not read.
A rule the engineer declined leaves its units out of the run, listed.
The values are settings (config/conventions.json, ``marked_drawing_assumptions``).

Evidence about one element is ranked (engine 4.1): what the block itself declares (its name, its attributes, the labels
inside its definition) > the layer it sits on > the geometry around it (the zone polygon it lies in or near). A weaker
clue gives way to a stronger one only when the stronger one is unambiguous: the element is then read, state "assumed",
and listed once per floor and rule. When the block's own clues disagree (name against attributes or labels), when two
groups are about as near, or when two slips meet on one element (a non-gas layer AND outside every group), nothing is
guessed: the element stays an item to fix.
"""
from __future__ import annotations

import math
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from functools import lru_cache

import numpy as np

from . import vocab


@dataclass
class Terminal:
    id: str
    name: str
    layer: str
    xy: tuple
    bbox: tuple
    obb: tuple | None
    floor: str | None
    gases: list
    gas_basis: str
    zone: str | None = None
    outlets: dict | None = None      # v3.3: outlets per gas, only when the block's labels add up to the name's number
    assumed: dict | None = None      # engine 4.1: {"rule", "detail", ...} when a general rule settled a slip in the marking
    department: str | None = None    # engine 5.0: set for a legend unit (the department of its room kind)
    department_basis: str = ""


@dataclass
class Avsu:
    id: str
    name: str
    xy: tuple
    bbox: tuple
    floor: str | None
    gases: list | None
    gas_basis: str
    zone: str | None = None


@dataclass
class Equipment:
    terminals: list = field(default_factory=list)
    avsus: list = field(default_factory=list)
    risers: dict = field(default_factory=dict)        # floor id -> {"xy", "circles", "basis"}
    sources: list = field(default_factory=list)       # [{"floor", "xy", "names"}]
    zones: dict = field(default_factory=dict)         # label -> {"avsu": id | None, "terminals": [ids], "floor"}
    issues: list = field(default_factory=list)
    ignored: Counter = field(default_factory=Counter)
    assumed: list = field(default_factory=list)       # engine 4.1: [{"id", "name", "floor", "xy", "zone", "rule", "read",
                                                      #               "declined", "detail"}]: settled by a rule, read or not


ASSUMED_DECLARED_BASES = ("name", "block labels", "block attributes")   # gases the block itself writes (not a count,
                                                                      # a type or a default) and nothing contradicts


def unit_gases(name, dfn, attribs):
    """(gases, basis) of a terminal unit from what the block declares, ranked: name > attributes > labels inside the
    definition > type / count / default (vocab.terminal_gases). Two declared sources that disagree: the higher one is used
    and the basis says CONFLICT (shown, never settled)."""
    g, basis = vocab.terminal_gases(name, dfn)
    ag = vocab.gases_of_attributes(attribs)
    if not ag:
        return g, basis
    if basis.startswith("name") and not basis.startswith("name (CONFLICT"):
        return (g, basis) if set(ag) == set(g) else (g, f"name (CONFLICT: block attributes give {','.join(ag)})")
    if basis.startswith("name (CONFLICT"):
        return g, basis
    if basis == "block labels" and set(ag) != set(g):
        return ag, f"block attributes (CONFLICT: labels inside the block give {','.join(g)})"
    return ag, "block attributes"


@lru_cache(maxsize=1)
def _assumption_config():
    import json
    from pathlib import Path
    cfg = json.loads((Path(__file__).resolve().parent.parent / "config" / "conventions.json").read_text(encoding="utf-8"))
    return cfg.get("marked_drawing_assumptions") or {}


def snap_settings():
    """engine 4.1: the settings of the assumption rules (config/conventions.json, marked_drawing_assumptions)."""
    a = _assumption_config()
    return {"zone_snap_m": float(a.get("zone_snap_m", 1.0)), "zone_snap_margin_ratio": float(a.get("zone_snap_margin_ratio", 2.0)),
            "zone_room_overlap_min": float(a.get("zone_room_overlap_min", 0.5)),
            "duplicate_symbol_m": float(a.get("duplicate_symbol_m", 0.5)),
            "wall_evidence_radius_m": float(a.get("wall_evidence_radius_m", 3.0)),
            "read_declared_off_layer": bool(a.get("read_declared_off_layer", True))}


def walls_read_near(sp, xy, radius_m, f):
    """Review r2 N-1: the space model read wall cells within ``radius_m`` of the point. Without them, a clear line or a
    shared region proves nothing (the walls may exist but were not read)."""
    r, c = sp.cell_of(*xy)
    k = max(1, int(radius_m / f / sp.cell))
    win = sp.barrier[max(0, r - k):r + k + 1, max(0, c - k):c + k + 1]
    return bool(win.size and win.any())


def room_evidence(spaces, f, min_overlap=None):
    """engine 4.1 (review I-2, r2 N-1): the room evidence rule nearest_zone needs:
    ok(terminal, label, ring) -> (state, reason), state "yes" | "propose" | "no".
    "yes" when walls were read near the unit (``wall_evidence_radius_m``) and either its own room (region of the space
    model) lies at least ``zone_room_overlap_min`` inside the ring, or no wall read lies on the straight line from the unit
    to its nearest point of the ring. "no" when a read wall lies on that line. "propose" when no walls were read near
    the unit, or the floor has no room geometry: distance alone is not evidence, so the engineer decides."""
    from shapely import contains_xy
    from shapely.ops import nearest_points
    from shapely.geometry import Point
    from ..understand.rooms import line_of_sight
    st = snap_settings()
    lim = st["zone_room_overlap_min"] if min_overlap is None else min_overlap
    cells = {}

    def overlap(sp, reg, ring):
        k = int(str(reg.id)[1:])
        if (id(sp), k) not in cells:
            r, c = np.nonzero(sp.labels == k)
            cells[(id(sp), k)] = (sp.origin[0] + (c + 0.5) * sp.cell, sp.origin[1] + (r + 0.5) * sp.cell)
        xs, ys = cells[(id(sp), k)]
        return float(contains_xy(ring, xs, ys).mean()) if len(xs) else 0.0

    def ok(t, lab, ring):
        sp = (spaces or {}).get(t.floor)
        if sp is None:
            return "propose", "no room geometry on its floor: walls not read, distance alone is not evidence"
        if not walls_read_near(sp, t.xy, st["wall_evidence_radius_m"], f):
            return "propose", (f"walls not read within {st['wall_evidence_radius_m']:g} m of it: distance alone is not evidence "
                               "that it belongs to this group")
        reg = sp.region_at(*t.xy)
        if reg is not None:
            fr = overlap(sp, reg, ring)
            if fr >= lim:
                return "yes", f"its room {reg.id} lies {fr:.0%} inside the ring"
        q = nearest_points(ring.boundary, Point(t.xy))[0]
        if line_of_sight(sp, t.xy, (q.x, q.y)):
            return "yes", "no wall read between it and the ring"
        return "no", (f"a wall separates it from group {lab}" + (f" and its room {reg.id} is not inside that ring" if reg is not None else "")
                      + ": it may belong to a room the engineer did not ring")
    return ok


def same_room(spaces, a, b, floor, f=1.0):
    """Two points in the same room (review r2 N-4): "yes" (same region, or no wall read on the line between them, with
    walls read near them), "no" (a read wall between), "propose" (no walls read near them: not shown either way)."""
    sp = (spaces or {}).get(floor)
    if sp is None or not walls_read_near(sp, a, snap_settings()["wall_evidence_radius_m"], f):
        return "propose"
    from ..understand.rooms import line_of_sight
    ra, rb = sp.region_at(*a), sp.region_at(*b)
    if ra is not None and rb is not None and ra.id == rb.id:
        return "yes"
    return "yes" if line_of_sight(sp, a, b) else "no"


def centre(bb):
    return ((bb[0] + bb[2]) / 2.0, (bb[1] + bb[3]) / 2.0)


def floor_of(xy, floors):
    for fl in floors:
        b = fl.bbox
        if b[0] <= xy[0] <= b[2] and b[1] <= xy[1] <= b[3]:
            return fl.id
    return None


def zone_layer_tests(zone_layer=None):
    """(is ring layer, is label layer). v3.2: the accepted spellings are settings (config/conventions.json,
    zone_layer_patterns); an explicit ``zone_layer`` keeps the v3.1 meaning (that one name for both)."""
    import json, re
    from pathlib import Path
    if zone_layer:
        z = zone_layer.upper()
        return (lambda L: L.upper() == z), (lambda L: L.upper() == z)
    cfg = json.loads((Path(__file__).resolve().parent.parent / "config" / "conventions.json").read_text(encoding="utf-8")).get("zone_layer_patterns") or {}
    rx = lambda pats: re.compile("^(?:" + "|".join(pats or ["MG-ZONE"]) + ")$", re.I)
    ring, label = rx(cfg.get("rings")), rx(cfg.get("labels"))
    return (lambda L: bool(ring.match(L.strip()))), (lambda L: bool(label.match(L.strip())))


def scan_marks(path, f, zone_layer=None, max_riser_r_m=0.15):
    """One streaming pass over the modelspace: riser circles, zone polygons and zone labels."""
    from ezdxf.addons import iterdxf
    circles, rings, texts = [], [], []
    is_ring, is_label = zone_layer_tests(zone_layer)
    for e in iterdxf.modelspace(str(path)):
        t = e.dxftype(); layer = e.dxf.get("layer") or "0"
        if t == "CIRCLE" and vocab.gas_of_layer(layer) and e.dxf.radius * f <= max_riser_r_m:
            c = e.dxf.center
            circles.append((float(c[0]), float(c[1]), float(e.dxf.radius), vocab.gas_of_layer(layer)))
        elif t == "LWPOLYLINE" and is_ring(layer):
            pts = [(float(p[0]), float(p[1])) for p in e.get_points()]
            if len(pts) >= 3:
                rings.append(pts)
        elif t in ("TEXT", "MTEXT") and is_label(layer):
            s = (e.dxf.get("text") or "") if t == "TEXT" else (getattr(e, "text", "") or "")
            p = e.dxf.get("insert") or (0, 0)
            texts.append((s.strip(), float(p[0]), float(p[1])))
    return circles, rings, texts


def zones_from_marks(rings, texts, issues=None):
    """label -> shapely geometry. Parts with the same label form one group; a ring without a label gets ZP<n>.
    A label text inside one ring only names that ring; a text inside several rings (where rings overlap) names a ring
    only when that ring has no text of its own. A ring still holding several different labels is reported
    (zone_label_conflict) and not used."""
    from shapely.geometry import Point, Polygon
    from shapely.ops import unary_union
    polys = []
    for ring in rings:
        P = Polygon(ring)
        polys.append(P if P.is_valid else P.buffer(0))
    inside = [[i for i, P in enumerate(polys) if P.contains(Point(x, y))] for s, x, y in texts]
    parts = defaultdict(list); k = 0
    for i, P in enumerate(polys):
        own = {texts[j][0] for j, rs in enumerate(inside) if texts[j][0] and rs == [i]}
        shared = {texts[j][0] for j, rs in enumerate(inside) if texts[j][0] and i in rs and len(rs) > 1}
        labs = sorted(own or shared)
        if len(labs) > 1:
            if issues is not None:
                c = P.representative_point()
                issues.append({"kind": "zone_label_conflict", "id": "/".join(labs), "xy": (c.x, c.y), "floor": None,
                               "detail": f"one MG-ZONE ring holds labels {labs}: ring not used (draw one ring per group)"})
            continue
        if labs:
            parts[labs[0]].append(P)
        else:
            k += 1; parts[f"ZP{k}"].append(P)
    return {lab: unary_union(ps) for lab, ps in parts.items()}


def nearest_zone(xy, zones, f, snap):
    """engine 4.1, rule nearest_zone: (label, distance m, None) when one group is within ``zone_snap_m`` of the point and
    every other group is at least ``zone_snap_margin_ratio`` times farther; else (None, distance m or None, reason)."""
    from shapely.geometry import Point
    P = Point(xy)
    d = sorted((g.distance(P) * f, lab) for lab, g in zones.items())
    if not d:
        return None, None, None
    d1, lab = d[0]
    if d1 > snap["zone_snap_m"] + 1e-9:
        return None, d1, None
    if len(d) > 1 and (d[1][0] <= d1 + 1e-9 or d[1][0] < snap["zone_snap_margin_ratio"] * d1 - 1e-9):
        return None, d1, (f"{d1:.2f} m from group {lab} and {d[1][0]:.2f} m from group {d[1][1]}: not clearly nearer one "
                          f"(zone_snap_margin_ratio = {snap['zone_snap_margin_ratio']:g})")
    return lab, d1, None


def assign_zones(terminals, avsus, zones, avsu_label_points=(), f=None, snap=None, room_ok=None, declined=False, accepted=False):
    """Set ``zone`` on terminals and AVSUs; return (zones dict, issues). Pure function (tested).
    engine 4.1: with ``f`` and ``snap`` (snap_settings()) a terminal just outside one group is assigned to it, assumed,
    when ``room_ok`` (room_evidence) confirms it by its room or by no wall between (review I-2; without ``room_ok`` the
    geometry alone decides). ``declined``: the engineer declined the rule; such a terminal is left out (not assigned, not
    a fix item) and marked ``assumed["declined"]``. Review r2: where ``room_ok`` can only propose (walls not read), the
    terminal is left out as ``assumed["proposed"]`` unless ``accepted`` (the engineer accepted the proposals of the rule):
    then it is assigned and the reason says so."""
    from shapely.geometry import Point
    issues = []
    members = defaultdict(list); avsu_of = defaultdict(list)
    for t in terminals:
        hit = [lab for lab, g in zones.items() if g.contains(Point(t.xy))]
        if not hit and snap and f:
            lab, dist, why = nearest_zone(t.xy, zones, f, snap)
            room, state = None, "yes"
            if lab and room_ok is not None:
                state, room = room_ok(t, lab, zones[lab])
                state = {True: "yes", False: "no"}.get(state, state)
                if state == "no":
                    lab, why = None, f"{dist:.2f} m outside group {lab}, but {room}"
            if lab:
                proposed = state == "propose" and not accepted and not declined
                tail = (": left out (rule declined)" if declined else
                        ": proposed, left out until the engineer accepts it" if proposed else
                        "; accepted by the engineer: assigned to it" if state == "propose" else ": assigned to it")
                t.assumed = {"rule": "nearest_zone", "distance_m": round(dist, 3), "zone": lab, "declined": declined, "proposed": proposed,
                             "detail": f"{dist:.2f} m outside group {lab} (zone_snap_m = {snap['zone_snap_m']:g})"
                                       + (f"; {room}" if room else "") + tail}
                if not declined and not proposed:
                    t.zone = lab; members[lab].append(t.id)
                continue
            if why:
                issues.append({"kind": "no_zone", "id": t.id, "name": t.name, "xy": t.xy, "floor": t.floor,
                               "detail": f"terminal outside every MG-ZONE group: not routed (the engineer assigns it); {why}"})
                continue
        if len(hit) == 1:
            t.zone = hit[0]; members[hit[0]].append(t.id)
        elif not hit:
            issues.append({"kind": "no_zone", "id": t.id, "name": t.name, "xy": t.xy, "floor": t.floor,
                           "detail": "terminal outside every MG-ZONE group: not routed (the engineer assigns it)"})
        else:
            issues.append({"kind": "zone_overlap", "id": t.id, "name": t.name, "xy": t.xy, "floor": t.floor,
                           "detail": f"terminal inside several groups {hit}: not routed"})
    for a in avsus:
        hit = [lab for lab, g in zones.items() if g.contains(Point(a.xy))]
        if len(hit) != 1:     # outside every group, or where groups overlap: the group label written beside it decides
            reach = max(abs(a.bbox[2] - a.bbox[0]), abs(a.bbox[3] - a.bbox[1]), 1e-9) * 3
            near = sorted((math.dist(a.xy, (x, y)), s) for s, x, y in avsu_label_points if s in zones and (not hit or s in hit))
            hit = [near[0][1]] if near and near[0][0] <= reach and (len(near) == 1 or near[1][0] > near[0][0] or near[1][1] == near[0][1]) else []
        if len(hit) == 1:
            a.zone = hit[0]; avsu_of[hit[0]].append(a.id)
    out = {}
    size = {a.id: max(a.bbox[2] - a.bbox[0], a.bbox[3] - a.bbox[1], 1e-9) for a in avsus}
    a_by = {a.id: a for a in avsus}
    for lab in sorted(zones):
        av = avsu_of.get(lab, [])
        if len(av) > 1:      # the group label written beside its AVSU decides (an idle neighbour may stand inside)
            near = sorted({min(av, key=lambda a: math.dist(a_by[a].xy, (x, y))) for s, x, y in avsu_label_points
                           if s == lab and min(math.dist(a_by[a].xy, (x, y)) / (3 * size[a]) for a in av) <= 1.0})
            if len(near) == 1:
                for a in av:
                    if a != near[0]:
                        a_by[a].zone = None
                av = near
        if len(av) != 1:
            if members.get(lab):
                issues.append({"kind": "zone_avsu_count", "id": lab, "xy": None, "floor": None,
                               "detail": f"group {lab} has {len(av)} AVSUs (needs exactly one): its {len(members[lab])} terminals are not routed"})
            out[lab] = {"avsu": None, "terminals": members.get(lab, [])}
        else:
            out[lab] = {"avsu": av[0], "terminals": members.get(lab, [])}
    return out, issues


def pick_riser(circles, link):
    """Largest single-link cluster of riser circles (ties: more distinct gases, then lowest x, y)."""
    if not circles:
        return None
    n = len(circles); parent = list(range(n))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]; i = parent[i]
        return i
    for i in range(n):
        for j in range(i + 1, n):
            if math.dist(circles[i][:2], circles[j][:2]) <= link:
                parent[find(i)] = find(j)
    groups = defaultdict(list)
    for i in range(n):
        groups[find(i)].append(circles[i])
    best = min(groups.values(), key=lambda g: (-len(g), -len({c[3] for c in g}), min(c[0] for c in g), min(c[1] for c in g)))
    # v3.2: the circle the engineer drew for each gas is kept, so the pipe of that gas can end ON it. Two circles of
    # one gas in the row: the first in (x, y) order is used and the gas is reported, never chosen silently.
    by_gas, repeated = {}, []
    for c in sorted(best, key=lambda c: (c[0], c[1])):
        if not c[3]:
            continue
        if c[3] in by_gas:
            repeated.append(c[3])
        else:
            by_gas[c[3]] = (c[0], c[1])
    return {"xy": (sum(c[0] for c in best) / len(best), sum(c[1] for c in best) / len(best)),
            "circles": len(best), "gases": sorted({c[3] for c in best if c[3]}, key=vocab.GAS_ORDER.index),
            "by_gas": by_gas, "repeated_gases": sorted(set(repeated), key=vocab.GAS_ORDER.index)}


def read_equipment(path, drawing, floors, f, gas_overrides=(), assumptions_off=(), spaces=None, proposals_accepted=()):
    """gas_overrides: [(block-name regex, gases, rule id)] from the engineer's rule book (win over the vocabulary).
    assumptions_off: rules of 4.1 the engineer declined for this project ("nearest_zone", "non_gas_layer"): their units
    are left out of the run and listed once (review I-3), never items to fix. spaces: floor id -> FloorSpace (rooms and
    walls), the room evidence of rule nearest_zone and of duplicate symbols. proposals_accepted: rules whose proposals
    (made where walls were not read) the engineer accepted for this project ("nearest_zone", "duplicate_symbol")."""
    import re
    eq = Equipment()
    floors = [fl for fl in floors if not getattr(fl, "auxiliary", False)]
    unknown = []
    service = []                                    # 4.1: off-layer blocks that list gases but are not terminal-like
    off_layer = []                                  # terminal-unit blocks on a non-gas layer (checked against the groups below)
    plant = defaultdict(list)
    from . import definition as DEF
    definitions = DEF.read_definitions(path)        # v3.3: what each block definition itself says about its gases
    for b in drawing.blocks:
        if b.depth != 0:
            continue
        on_layer = vocab.is_equipment_layer(b.layer)
        dfn = DEF.lookup(definitions, b.name)
        role = vocab.role_of_block(b.name, dfn)
        attribs = getattr(b, "attribs", None) or {}
        # review I-1: attributes give the gases of a block that is already terminal-like (by its name or definition);
        # they never make a block a terminal (room tags and room-data blocks list the room's services the same way)
        if not on_layer:
            if role == "plant" and vocab.GAS_TOKEN.search(b.name or ""):
                plant[floor_of(centre(b.bbox), floors)].append((centre(b.bbox), b.name))
            elif role == "avsu":
                eq.ignored[f"{role} symbol on a non-gas layer"] += 1
            elif role == "terminal":
                off_layer.append((b, dfn))            # counted in ``ignored`` below unless rule non_gas_layer reads it
            elif role == "unknown" and vocab.gases_of_attributes(attribs):
                service.append(b)                     # review I-1: lists services, not a terminal: listed if in a group
            continue
        key = b.handle or b.id
        xy = centre(b.bbox)
        fl = floor_of(xy, floors)
        if role == "avsu":
            g, basis = vocab.avsu_gases(b.name, dfn)
            eq.avsus.append(Avsu(key, b.name, xy, b.bbox, fl, g, basis))
        elif role == "terminal":
            g, basis = unit_gases(b.name, dfn, attribs)
            t = Terminal(key, b.name, b.layer, xy, b.bbox, getattr(b, "obb", None), fl, g, basis)
            if basis == "block labels":
                t.outlets = dfn.outlets(b.name)
            elif "CONFLICT" in basis:
                src, _, other = basis.partition(" (CONFLICT: ")
                eq.issues.append({"kind": "gas_name_vs_labels", "id": key, "name": b.name, "xy": xy, "floor": fl,
                                  "detail": f"the block {'name' if src == 'name' else src} gives {', '.join(g)}; the "
                                            f"{other.rstrip(')')}: the {'name' if src == 'name' else src} is used; the engineer confirms"})
            eq.terminals.append(t)
        elif role == "plant":
            plant[fl].append((xy, b.name))
        elif role == "unknown":
            unknown.append(b)
        else:
            eq.ignored[role] += 1
    circles, rings, texts = scan_marks(path, f)
    zones = zones_from_marks(rings, texts, eq.issues)
    # a block with an unknown name counts as a terminal only when the engineer put it in an AVSU group
    from shapely.geometry import Point
    for b in unknown:
        xy = centre(b.bbox)
        if any(g.contains(Point(xy)) for g in zones.values()):
            g, basis = vocab.terminal_gases(b.name)
            eq.terminals.append(Terminal(b.handle or b.id, b.name, b.layer, xy, b.bbox, getattr(b, "obb", None),
                                         floor_of(xy, floors), g, "default (unknown block inside an AVSU group)"))
        else:
            eq.issues.append({"kind": "unknown_equipment", "id": b.handle or b.id, "name": b.name, "xy": xy, "floor": floor_of(xy, floors),
                              "detail": "block on a gas layer with an unknown name and no AVSU group: not used"})
    # engine 4.0: a terminal-unit block (same name/definition rules as above) on a non-gas layer inside an AVSU group
    # gets no gas; it is reported with its place so the engineer moves it to a gas layer (outside every group it stays
    # only counted in ``ignored``: an architect's own blocks can match the same words)
    # engine 4.1 (rule non_gas_layer): such a block whose own name or labels declare its gases is read with them, assumed;
    # never when a unit on a gas layer already stands there (the same unit drawn twice is not read twice)
    snap = snap_settings()
    off = set(assumptions_off or ())
    marked = list(eq.terminals)
    acc = set(proposals_accepted or ())
    note = lambda b, xy, rule, lab, detail, read=False, declined=False, proposed=False: eq.assumed.append(
        {"id": b.handle or b.id, "name": b.name, "floor": floor_of(xy, floors), "xy": xy, "zone": lab, "rule": rule,
         "read": read, "declined": declined, "proposed": proposed, "detail": detail})
    for b, dfn in off_layer:
        xy = centre(b.bbox)
        hit = sorted(lab for lab, g in zones.items() if g.contains(Point(xy)))
        why = "its name, attributes and labels do not declare its gases"
        if hit:
            # review I-4: the architect's own symbol beside a marked unit of the same room is a duplicate, never a second outlet;
            # r2 N-2: only when it declares no gas the marked unit lacks; r2 N-4: "same room" only where walls were read
            fl = floor_of(xy, floors)
            g0, basis0 = unit_gases(b.name, dfn, getattr(b, "attribs", None) or {})
            near = sorted((math.dist(xy, t.xy) * f, t.id) for t in marked if t.floor == fl)
            near = [i for d, i in near if d <= snap["duplicate_symbol_m"] + 1e-9]
            rooms = [(i, same_room(spaces, xy, next(t.xy for t in marked if t.id == i), fl, f)) for i in near]
            rooms = [(i, r) for i, r in rooms if r != "no"]
            if rooms:
                mid, room = rooms[0]
                mu = next(t for t in marked if t.id == mid)
                if basis0 in ASSUMED_DECLARED_BASES and not set(g0) <= set(mu.gases):
                    eq.ignored["terminal symbol on a non-gas layer"] += 1
                    eq.issues.append({"kind": "terminal_off_gas_layer", "id": b.handle or b.id, "name": b.name, "xy": xy, "floor": fl,
                                      "zone": hit[0], "detail": f"terminal block on layer {b.layer} (not a gas layer) inside AVSU group "
                                      f"{hit[0]}, {math.dist(xy, mu.xy) * f:.2f} m from marked unit {mid}: CONFLICT: it declares "
                                      f"{', '.join(g0)}, the marked unit has {', '.join(mu.gases)}: not read; a duplicate symbol or a "
                                      "second unit? Move it to a gas layer if it is a unit, or delete it"})
                    continue
                lim = f"within {snap['duplicate_symbol_m']:g} m of marked unit {mid}"
                if room == "yes":
                    note(b, xy, "duplicate_symbol", hit[0], f"block on layer {b.layer} {lim} in the same room: a duplicate symbol, "
                                                            "not read as a second outlet")
                elif "duplicate_symbol" in acc:
                    note(b, xy, "duplicate_symbol", hit[0], f"block on layer {b.layer} {lim}; walls not read near it, so a shared room "
                                                            "is not shown; accepted by the engineer as a duplicate: not read")
                else:
                    note(b, xy, "duplicate_symbol", hit[0], f"block on layer {b.layer} {lim}; walls not read near it, so a shared room "
                                                            "is not shown: proposed as a duplicate symbol, not read until "
                                                            "the engineer decides", proposed=True)
                continue
            g, basis = unit_gases(b.name, dfn, getattr(b, "attribs", None) or {})
            why = f"its own clues disagree ({basis})" if "CONFLICT" in basis else why
            if basis in ASSUMED_DECLARED_BASES and g and snap["read_declared_off_layer"]:
                src = {"name": "name declares", "block labels": "labels declare", "block attributes": "attributes declare"}[basis]
                detail = (f"block on layer {b.layer} (not a gas layer) inside group {hit[0]}: its {src} its gases ({', '.join(g)})")
                if "non_gas_layer" in off:
                    note(b, xy, "non_gas_layer", hit[0], detail + ": left out (rule declined)", declined=True)
                    continue
                key = b.handle or b.id
                t = Terminal(key, b.name, b.layer, xy, b.bbox, getattr(b, "obb", None), fl, g, basis)
                if basis == "block labels":
                    t.outlets = dfn.outlets(b.name)
                t.assumed = {"rule": "non_gas_layer", "layer": b.layer, "detail": detail + ": read with them"}
                eq.terminals.append(t)
                continue
        eq.ignored["terminal symbol on a non-gas layer"] += 1
        if hit:
            eq.issues.append({"kind": "terminal_off_gas_layer", "id": b.handle or b.id, "name": b.name, "xy": xy,
                              "floor": floor_of(xy, floors), "zone": hit[0],
                              "detail": f"terminal block on layer {b.layer} (not a gas layer) inside AVSU group {hit[0]}: "
                                        f"not read ({why}), so it gets no gas; move it to a gas layer"})
    for b in service:                                # review I-1: services listed by a room tag or a schedule, never an outlet
        xy = centre(b.bbox)
        hit = sorted(lab for lab, g in zones.items() if g.contains(Point(xy)))
        if hit:
            gs = vocab.gases_of_attributes(getattr(b, "attribs", None) or {})
            note(b, xy, "service_block", hit[0], f"block '{b.name}' on layer {b.layer} lists gases in its attributes ({', '.join(gs)}) "
                                                 "but neither its name nor its definition shows a terminal unit (a room tag or a "
                                                 "schedule?): not read as an outlet")
    for t in eq.terminals:
        for rx, gases, rid in gas_overrides:
            if re.search(rx, t.name or "", re.I):
                t.gases = [g for g in vocab.GAS_ORDER if g in gases]; t.gas_basis = f"engineer rule {rid}"
                break
    eq.zones, iss = assign_zones(eq.terminals, eq.avsus, zones, texts, f=f, snap=snap, room_ok=room_evidence(spaces, f),
                                 declined="nearest_zone" in off, accepted="nearest_zone" in acc)
    eq.issues += iss
    left_out = {t.id for t in eq.terminals if t.assumed and (t.assumed.get("declined") or t.assumed.get("proposed"))}
    eq.assumed = sorted(eq.assumed + [{"id": t.id, "name": t.name, "floor": t.floor, "xy": t.xy, "zone": t.zone or t.assumed.get("zone"),
                                       "rule": t.assumed["rule"], "read": t.id not in left_out,
                                       "declined": bool(t.assumed.get("declined")), "proposed": bool(t.assumed.get("proposed")),
                                       "detail": t.assumed["detail"]}
                                      for t in eq.terminals if t.assumed and (t.zone or t.id in left_out)],
                        key=lambda a: (str(a["floor"]), a["rule"], str(a["id"])))
    eq.terminals = [t for t in eq.terminals if t.id not in left_out]
    for t in eq.terminals:
        if t.floor is None:
            eq.issues.append({"kind": "floor", "id": t.id, "name": t.name, "xy": t.xy, "floor": None, "detail": "terminal outside every floor"})
    for lab, z in eq.zones.items():
        fls = Counter(t.floor for t in eq.terminals if t.zone == lab)
        z["floor"] = fls.most_common(1)[0][0] if fls else None
    by_floor = defaultdict(list)
    for c in circles:
        by_floor[floor_of(c[:2], floors)].append(c)
    for fid, cs in by_floor.items():
        if fid is None:
            continue
        r = pick_riser(cs, 1.0 / f)
        n_rows = len({id(c) for c in cs}) - (r["circles"] if r else 0)
        if r and n_rows > 0:
            eq.issues.append({"kind": "extra_riser_circles", "id": fid, "xy": r["xy"], "floor": fid,
                              "detail": f"{n_rows} riser circles outside the main row on this floor: not used (second shaft?)"})
        if r and r.get("repeated_gases"):
            eq.issues.append({"kind": "repeated_riser_gas", "id": fid, "xy": r["xy"], "floor": fid,
                              "detail": f"more than one riser circle for {', '.join(r['repeated_gases'])} in the row: the first is used"})
        if r:
            r["basis"] = f"marked riser: {r['circles']} circles ({', '.join(r['gases'])})"
            eq.risers[fid] = r
    for fid, items in plant.items():
        if fid is None:
            eq.issues.append({"kind": "plant_outside_floors", "id": ",".join(sorted({p[1] for p in items}))[:80], "xy": items[0][0], "floor": None,
                              "detail": "plant items outside every floor: not used as the source"})
            continue
        # cluster plant items (single link 6 m): the source is the largest plant room, never a point between rooms
        groups = []
        for xy, name in sorted(items):
            for g in groups:
                if any(math.dist(xy, q) * f <= 6.0 for q, _ in g):
                    g.append((xy, name)); break
            else:
                groups.append([(xy, name)])
        groups.sort(key=lambda g: (-len(g), g[0][0]))
        for gi, g in enumerate(groups):
            eq.sources.append({"floor": fid, "xy": (sum(p[0][0] for p in g) / len(g), sum(p[0][1] for p in g) / len(g)),
                               "names": sorted({p[1] for p in g}), "items": len(g), "rank_on_floor": gi})
    eq.sources.sort(key=lambda s: (s["rank_on_floor"], -s["items"]))
    for s_ in eq.sources[1:]:
        eq.issues.append({"kind": "extra_plant_group", "id": ",".join(s_["names"])[:80], "xy": s_["xy"], "floor": s_["floor"],
                          "detail": "another group of plant items: the source is taken at the largest group; the engineer confirms"})
    return eq
