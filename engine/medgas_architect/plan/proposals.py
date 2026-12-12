"""Block proposals of the legend mode (engine 5.0, design items 2, 3 and 5): what the engine proposes and asks.

    R = propose(state, recognised, answers)          # answers: the "legend" section of the answers file ({} = none)
    answers2 = recommended(R["cards"], answers)      # every card answered as suggested (tests and reports only)

Nothing proposed is used without an answer: ``R["units"]``, accepted valve boxes and risers hold only what the engineer
(or an exactly matching learned answer, engine ``learning.py``) settled. ``R["cards"]`` are the picture questions still
open, in order: pipes already drawn, sheet frames, look-alike legend blocks, unknown blocks that look like medical gas,
corridors per floor, the block of each room kind, capacity of
bridges and columns, the places per room kind, risers, valve boxes. Later questions depend on earlier answers (a valve
box needs confirmed corridors and accepted units), so the cards are asked in rounds.

Rules (general; settings in ``SETTINGS`` with their bases, all provisional):
  room kind       the first room text a legend room word reads (legend/rooms.json, several languages)
  block           the legend terminal units whose description row names that kind; several candidates = no suggestion
  count / place   one unit per drawn patient position, at its head wall ("bed head"); no position drawn: one unit on
                  the wall facing the room's corridor door, ASSUMED. Bridges and columns: positions / capacity (asked).
                  Pendants: one per drawn table, else one at the room's middle, ASSUMED.
  drawn blocks    a recognised legend terminal unit is a unit wherever it stands on a floor (basis "drawn legend block");
                  the room that holds one gets no proposal. Its department is the room kind's when the room reads as a
                  legend kind, else it is left to the reader of placed units (unit type, room text).
  unknown blocks  a block that is no legend block but looks like medical gas (recognise.py ``gas_clues``: its layer, its
                  name, outlet symbols or gas texts inside it) is ONE question per block name with every place marked:
                  a standard block, "not a medical-gas unit", or "plant or source equipment" (suggested only when the
                  name reads as plant). Never ignored. Blocks outside every floor are listed, not asked about.
  drawn pipes     lines drawn on gas layers that form a network (understand/drawn_pipes.py: length and units reached) are
                  asked about first: calculate only (the run stops and names the Calculation-only path), route anew (the
                  drawn pipes are ignored and listed), or stop. Other lines on gas layers are listed with their length.
  riser           candidates: legend shaft marks and shaft regions, taken at the nearest confirmed-corridor point; or
                  the point the engineer clicked on the floor picture (``{"kind": "riser", "floor", "point": [x, y]
                  drawing units, "source": "engineer-click"}``): refused when outside the building envelope or inside a
                  wall, else moved to the nearest confirmed-corridor cell within ``riser_click_snap_m`` (refused when
                  none); a refused point is listed (L-RISER-POINT) and the card is asked again with the reason
  valve box       drawn legend valve boxes are kept: each unit goes to the nearest drawn box of its floor that carries its
                  gases (asked on the same card, used only when accepted; a drawn box no unit goes to is listed). The
                  other units: grouped by calculation department and floor (single linkage ``zone_link_m`` between room doors,
                  at most ``max_zone_units``); the box stands in the corridor beside the door, of the group, nearest
                  the riser; block: the legend valve box with exactly the group's gases, else the smallest that holds them
Answers keys are stable for one drawing (floor names, centroids in metres, labels), not region numbers alone.
"""
from __future__ import annotations

import hashlib
import json
import math

import numpy as np

from ..legend import library
from ..understand import corridors as CO
from .. import answers as AN

SETTINGS = {
    "zone_link_m": 30.0, "max_zone_units": 16,          # the engine's existing zone rule (planner v1.0), unchanged
    "riser_reach_m": 3.0,                               # provisional: a shaft serves the corridor it touches
    "riser_click_snap_m": 3.0,                          # provisional, same basis: a clicked riser point (a shaft beside the
                                                        # corridor) is moved at most this far to the nearest corridor cell
    "riser_click_wall_m": 0.5,                          # provisional: the outer wall's thickness counted as the building
    "box_search_m": 1.5, "box_wall_m": 0.5,             # provisional: where a valve box stands beside a door
    "wall_search_m": 1.0,                               # the head wall is within this of a head point (demand.py)
    "example_rooms": 6,
    "marks_per_card": 60,
    "unit_room_snap_m": 1.0,                            # 5.2, provisional: a drawn unit on a wall line belongs to a room this near                               # places marked on one card's picture (the count is always whole)
}
GAS_ORDER = library.GAS_ORDER
SKIP_KINDS = ("outside", "exterior", "shaft")
CARD_ORDER = ["drawn_pipes", "sheet_frame", "floor_part", "legend_block", "unknown_block", "corridors", "room_block", "unit_capacity", "unit_place", "riser", "valve_box",
              "valve_box_place", "room_door", "branch_blocked", "corridor_split"]
TITLES = {"drawn_pipes": "This drawing already has pipes. What do you want?",
          "unknown_block": "Which standard block is this?",
          "floor_part": "Is what is drawn here part of the floor?",
          "sheet_frame": "Is this outline a sheet frame or the building?",
          "legend_block": "Is this block one of the standard blocks?",
          "corridors": "Which of the marked areas are corridors?",
          "room_block": "Which standard block serves these rooms?",
          "unit_capacity": "How many patients does one unit serve?",
          "unit_place": "Place the units as shown?",
          "riser": "Where does the riser serve this floor?",
          "valve_box": "Place the valve boxes as shown?",
          "valve_box_place": "The route finder could not reach this valve box. Where does it go?",
          "room_door": "How is this room entered from a corridor?",
          "branch_blocked": "The pipe to this unit found no way. Where is the door?",
          "corridor_split": "The confirmed corridors of this floor are separate pieces. How are they joined?"}
WRITES = {"floor_part": "floor_parts", "drawn_pipes": "drawn_pipes", "unknown_block": "legend_blocks", "sheet_frame": "frames", "legend_block": "legend_blocks", "corridors": "corridors", "room_block": "room_blocks",
          "unit_capacity": "unit_capacity", "unit_place": "unit_places", "riser": "risers", "valve_box": "valve_boxes",
          "valve_box_place": "valve_box_places", "room_door": "room_doors", "branch_blocked": "room_doors", "corridor_split": "corridor_links"}
REUSABLE = ("legend_block", "unknown_block", "room_block", "unit_capacity", "unit_place")     # evidence that does not belong to one drawing


def _hash(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"), default=str).encode()).hexdigest()[:16]


def _m(xy, f):
    return [round(float(xy[0]) * f, 2), round(float(xy[1]) * f, 2)]


def _card(kind, floor, subjects, picture, answers, suggestion, default, evidence, impact):
    cid = _hash([kind, floor, sorted(s["key"] for s in subjects)])
    return {"id": cid, "kind": kind, "stage": "legend", "title": TITLES[kind], "floor": floor, "subjects": subjects, "picture": picture,
            "image": f"questions/{cid}.png", "answers": answers,
            "suggestion": {"by": "engine", "answers": suggestion} if suggestion else None, "default": default,
            "writes": WRITES[kind], "impact": impact,
            "signature": {"kind": kind, "evidence": evidence, "reusable": kind in REUSABLE}}


def _room_kind_at(state, fid, at):
    """The legend room kind of the room a point stands in (its labels read by legend/rooms.json), or None."""
    sp = state["spaces"].get(fid) if fid else None
    reg = sp.region_at(at[0], at[1]) if sp is not None else None
    if reg is None:
        return None
    return next((k for k in (library.kind_of_text(t) for _, t in reg.labels) if k), None)


def unit_suggestion(name, room_kinds, lib, clues=()):
    """5.4 (owner, 2026-12-13): the standard block an unclear block most likely is, read from the block's own NAME, or
    None. {"block", "basis"}. Shape is not used (an unclear block is one whose shape matched no standard block).

    1. The name must say what kind of unit it is (legend/rooms.json ``unit_type_words``: bed head, bridge, pendant,
       column, wall trunk): the candidates are the standard terminal units of that kind. No such word: no suggestion.
       Words that also name structure, lights or furniture (every kind not in ``unit_type_name_alone``) count only with
       other evidence of medical gas: a clue besides the name (``clues``: gas layer, outlet symbols, gas texts) or
       gases or a gas count written in the name.
    2. Gases written in the name keep the candidates with exactly those gases (else those that have them all); a count
       written in the name ("3 GASES") keeps those whose own name carries the same count (else those with that many
       gases). A name that writes gases or a count no candidate has: no suggestion (the name contradicts them).
    3. Among several, the candidate the legend places in the kind of room most of the inserts with a read room stand
       in; that kind of room without such a candidate: no suggestion.
    4. Still several and no room read at all: the bed head unit of a ward (the legend's unit for daily patient use);
       any other kind: none.
    Deterministic: ties go to the legend's own order."""
    import re
    rc = library.rooms_config()
    cfg = rc.get("unit_type_words") or {}
    text = library.fold(re.sub(r"[_\-]+", " ", str(name or "")))
    utype = next((t for t, words in cfg.items() if any(re.search(library._plain(w), text, re.I) for w in words)), None)
    if utype is None:
        return None
    tokens = set(re.findall(r"[A-Z0-9]+", text))
    gases = {"SA7" if g == "MA7" else g for g in tokens & {"O2", "N2O", "MA4", "MA7", "SA7", "VAC", "AGSS", "CO2"}}
    count = re.search(r"(\d+)\s*GAS", text)
    if utype not in (rc.get("unit_type_name_alone") or []) and not (set(clues or ()) - {"name"} or gases or count):
        return None
    cands = [b for b in lib.blocks if b["role"] == "terminal_unit" and b.get("unit_type") == utype]
    if not cands:
        return None
    basis = [f"its name says {utype.replace('_', ' ')}"]
    if gases:
        same = [b for b in cands if set(b["gases"]) == gases]
        part = [b for b in cands if gases < set(b["gases"])]
        if same:
            cands, _ = same, basis.append("the same gases as written in its name")
        elif part:                                     # the name writes only some of its gases (e.g. "6 GASES CO2")
            cands, _ = part, basis.append("it has the gases written in its name")
        else:
            return None
    if count:
        same = [b for b in cands if re.search(rf"(?<!\d){count.group(1)}\s*GAS", library.fold(b["name"]))]
        same = same or [b for b in cands if len(b["gases"]) == int(count.group(1))]     # the legend's own name may not carry the count
        if not same:
            return None
        if len(same) < len(cands):
            basis.append(f"{count.group(1)} gases as written in its name")
        cands = same
    if len(cands) > 1:
        seen = [k for k in room_kinds if k]
        if seen:
            kind, n = sorted({k: seen.count(k) for k in set(seen)}.items(), key=lambda kv: (-kv[1], kv[0]))[0]
            cands = [b for b in cands if kind in (b.get("room_kinds") or [])]
            if not cands:
                return None
            basis.append(f"{n} of the {len(seen)} standing in a read room are in a room read as {kind.replace('_', ' ')}")
        elif utype == "bed_head":
            cands = [b for b in cands if "ward" in (b.get("room_kinds") or [])]
            if not cands:
                return None
            basis.append("no room is read: the bed head unit for daily patient use")
        else:
            return None
    return {"block": cands[0]["name"], "basis": "; ".join(basis)}


def _bbox_of(boxes, pad):
    return [round(min(b[0] for b in boxes) - pad, 3), round(min(b[1] for b in boxes) - pad, 3),
            round(max(b[2] for b in boxes) + pad, 3), round(max(b[3] for b in boxes) + pad, 3)]


def _region_sig(reg, floor_name, f):
    return AN.signature_of(reg, floor_name, f)


def _wall_normal(sp, xy, f):
    """Unit vector from the point to the nearest wall within wall_search_m (4 directions), or None."""
    r0, c0 = sp.cell_of(*xy)
    n = int(SETTINGS["wall_search_m"] / (sp.cell * f)) + 1
    best = None
    for dr, dc in ((0, 1), (1, 0), (0, -1), (-1, 0)):
        for k in range(0, n + 1):
            r, c = r0 + dr * k, c0 + dc * k
            if not (0 <= r < sp.shape[0] and 0 <= c < sp.shape[1]):
                break
            if sp.barrier[r, c]:
                if best is None or k < best[0]:
                    best = (k, (dc, dr))
                break
    return best[1] if best else None


def _unit_geometry(xy, normal, block, f):
    """(angle of the long axis in degrees, bbox, obb) of a unit of the legend's size standing at ``xy`` along its wall."""
    lo, sh = (v / f for v in block["fingerprint"]["size_m"])
    ax = (-normal[1], normal[0]) if normal else (1.0, 0.0)
    ang = math.degrees(math.atan2(ax[1], ax[0])) % 180.0
    hx, hy = (abs(ax[0]) * lo + abs(ax[1]) * sh) / 2, (abs(ax[1]) * lo + abs(ax[0]) * sh) / 2
    return ang, (xy[0] - hx, xy[1] - hy, xy[0] + hx, xy[1] + hy), (xy[0], xy[1], lo, sh, ang)


def _facing_wall(sp, opening, rid, f):
    """The point on the wall facing a door: from the opening's middle straight into the room to the first wall."""
    reg = sp.regions[rid]
    ox, oy = opening["xy"]
    if opening["horizontal"]:
        d = (0, 1 if reg.centroid[1] > oy else -1)
    else:
        d = (1 if reg.centroid[0] > ox else -1, 0)
    r, c = sp.cell_of(ox, oy)
    k = int(rid[1:])
    last, entered = None, False
    for _ in range(max(sp.shape)):
        r += d[1]; c += d[0]
        if not (0 <= r < sp.shape[0] and 0 <= c < sp.shape[1]):
            break
        if sp.barrier[r, c]:
            if entered:
                break
            continue
        if sp.labels[r, c] == k:
            entered, last = True, (r, c)
        elif entered:
            break
    if last is None:
        return None, None
    return sp.xy_of(*last), d


def _guess_place(sp, a, rid, f):
    """5.2 best guess for a unit of a room without a door onto a confirmed corridor: the wall facing any door of the room,
    else the free cell of the room nearest its middle. Returns (xy, wall direction, how) or (None, None, None)."""
    acc = a["access"].get(rid, {})
    for i in sorted(acc.get("other_doors") or []):
        o = a["openings"][i]
        xy, d = _facing_wall(sp, o, rid, f)
        if xy is not None:
            return xy, d, "on the wall facing a door of the room onto another room"
    k = int(rid[1:])
    rr, cc = np.nonzero((sp.labels == k) & ~sp.barrier)
    if not len(rr):
        return None, None, None
    cx, cy = sp.regions[rid].centroid
    xs = sp.origin[0] + (cc + 0.5) * sp.cell; ys = sp.origin[1] + (rr + 0.5) * sp.cell
    i = int(np.lexsort((cc, rr, np.round(np.hypot(xs - cx, ys - cy), 6)))[0])
    return (float(xs[i]), float(ys[i])), None, "at the middle of the room (no door of it was found)"


def _nearest_room(sp, xy, max_d):
    """5.2: the region (not outside, exterior or shaft) with a free cell nearest ``xy``, within ``max_d`` drawing units."""
    bad = [int(r[1:]) for r, g in sp.regions.items() if g.kind in ("outside", "exterior", "shaft")]
    r0, c0 = sp.cell_of(*xy)
    n = int(max_d / sp.cell) + 1
    sub = sp.labels[max(0, r0 - n):r0 + n + 1, max(0, c0 - n):c0 + n + 1]
    ok = (sub > 0) & ~np.isin(sub, bad)
    if not ok.any():
        return None
    rr, cc = np.nonzero(ok)
    rr = rr + max(0, r0 - n); cc = cc + max(0, c0 - n)
    i = int(np.lexsort((cc, rr, (rr - r0) ** 2 + (cc - c0) ** 2))[0])
    if math.hypot(rr[i] - r0, cc[i] - c0) * sp.cell > max_d:
        return None
    return sp.regions.get(f"R{int(sp.labels[rr[i], cc[i]])}")


def guess_riser(state, fid, found, lib, conf, f):
    """5.2 best guess for a floor's riser: a legend shaft mark, else a shaft region or a box drawn with both diagonals,
    else a stair or lift core, each nearest the floor's centroid; else the centroid. Taken at the nearest confirmed
    corridor cell, else the nearest free cell of a room. Returns (xy, basis) or (None, reason)."""
    import re
    sp = state["spaces"][fid]
    fl = next(x for x in state["floors"] if x.id == fid)
    inside = (sp.labels > 0) & ~sp.barrier
    outs = [int(r[1:]) for r, g in sp.regions.items() if g.kind in ("outside", "exterior")]
    inside &= ~np.isin(sp.labels, outs)
    rr, cc = np.nonzero(inside)
    if not len(rr):
        return None, "no free cell on the floor"
    xs = sp.origin[0] + (cc + 0.5) * sp.cell; ys = sp.origin[1] + (rr + 0.5) * sp.cell
    centre = (float(xs.mean()), float(ys.mean()))
    pick = lambda cands: min(cands, key=lambda c: (round(math.dist(c[1], centre), 6), c[1]))
    on = lambda xy: fl.bbox[0] <= xy[0] <= fl.bbox[2] and fl.bbox[1] <= xy[1] <= fl.bbox[3]
    marks = [("legend shaft mark " + r["block"], ((r["bbox"][0] + r["bbox"][2]) / 2, (r["bbox"][1] + r["bbox"][3]) / 2))
             for r in found if lib.by_name[r["block"]]["role"] == "shaft_mark"]
    marks = [m for m in marks if on(m[1])]
    shafts = [(f"shaft {rid}", tuple(g.centroid)) for rid, g in sp.regions.items() if g.kind == "shaft"]
    shafts += [("a box drawn with both diagonals", ((x[0] + x[2]) / 2, (x[1] + x[3]) / 2)) for x in (getattr(sp, "xmarks", None) or [])]
    core = re.compile(r"\b(STAIR\w*|LIFT\w*|ELEV\w*|ESCALIER|درج|سلم|مصعد)", re.I)
    cores = [(f"core {rid} ({next(t for _, t in g.labels if core.search(t))})", tuple(g.centroid)) for rid, g in sp.regions.items()
             if any(core.search(t) for _, t in g.labels)]
    src = next((pick(x) for x in (marks, shafts, cores) if x), ("the floor's centroid", centre))
    cm = None
    if conf:
        from ..understand import corridors as CO
        cm = CO.corridor_mask(sp, conf)
    m = cm if cm is not None and cm.any() else inside
    r2, c2 = np.nonzero(m)
    xs2 = sp.origin[0] + (c2 + 0.5) * sp.cell; ys2 = sp.origin[1] + (r2 + 0.5) * sp.cell
    i = int(np.lexsort((c2, r2, np.round(np.hypot(xs2 - src[1][0], ys2 - src[1][1]), 6)))[0])
    where = "the nearest confirmed corridor point" if m is cm else "the nearest free point"
    return (float(xs2[i]), float(ys2[i])), f"ASSUMED (best guess): {src[0]}, taken at {where}"


def _positions(state, fid, rid):
    from ..understand.classify import PATIENT_ROLES
    out = [x for x in state["demands"] if x.floor == fid and x.region == rid and x.position_type in PATIENT_ROLES and x.status != "unresolved"]
    return sorted(out, key=lambda x: (round(x.xy[0], 4), round(x.xy[1], 4), x.id))


def _confirmed(state, answers, names):
    """({floor: [region ids]} for floors whose corridor answers all match the reading, orphans, {floor: {region: bool}}
    earlier answers that still match, {floors asked again because an answer no longer matches})."""
    f = state["f"]
    conf, orphans = {}, []
    earlier, stale = {}, set()
    for a in answers.get("corridors") or []:
        fid = next((k for k, n in names.items() if n == a["signature"].get("floor_name")), None)
        sp = state["spaces"].get(fid) if fid else None
        hit = None
        if sp is not None:
            for rid, reg in sp.regions.items():
                if AN._orphan_reason(reg, a["signature"], f, names[fid]) is None:
                    hit = rid
                    break
        if hit is None:
            orphans.append({"what": "corridor answer", "label": a["signature"].get("label", ""), "where_m": a["signature"].get("centroid_m"),
                            "why": "no region of this drawing matches the answered signature", "floor": fid})
            continue
        conf.setdefault(fid, [])
        earlier.setdefault(fid, {})[hit] = bool(a.get("corridor"))
        if a.get("corridor"):
            conf[fid].append(hit)
    # 5.1: a floor holding an answer that no longer matches the reading (the reading changed) is asked again; the answers
    # that still match are its suggestion. Before, orphans left the floor "confirmed with no corridor": never asked again.
    for o in orphans:
        if o["floor"]:
            conf.pop(o["floor"], None)
            stale.add(o["floor"])
    return conf, orphans, earlier, stale


def _services(block, room_label, pendant_rule):
    """(services, gases, basis). A block whose legend row states no services (the pendant) takes them from the engineer's
    theatre pendant table when that rule is active; otherwise they stay unknown (None)."""
    if block["services"]:
        return dict(block["services"]), list(block["gases"]), "legend: " + block["services_basis"]
    if pendant_rule:
        from ..rules.pendants import pendant_gases
        got = pendant_gases(pendant_rule[1], block["name"], room_label or "")
        if got:
            gases, outlets, basis, review = got
            return dict(outlets), list(gases), f"engineer rule {pendant_rule[0]}: {basis}" + (" (to confirm)" if review else "")
    return None, [], "not stated in the legend: unknown"


def propose(state, recognised, answers, legend=None, frames=None, pendant_rule=None, visual=None):
    """``visual``: {floor id: proposals} of the visual reading (understand/visual.py, engine 5.1) or None. Its proposals
    only pre-select and annotate the cards; nothing of it is used without the engineer's answer."""
    lib = legend or library.load()
    answers = answers or {}
    visual = visual or {}
    carved = apply_corridor_polygons(state, answers)
    f = state["f"]
    floors = [fl for fl in state["floors"] if not fl.auxiliary and fl.id in state["spaces"]]
    names = {fl.id: fl.name for fl in floors}
    cards, items, why = [], [], []

    # ---- sheet frames the reading could not settle
    for q in (frames or {}).get("questions") or []:
        fid = next((fl.id for fl in floors if not (q["bbox"][2] < fl.bbox[0] or q["bbox"][0] > fl.bbox[2] or q["bbox"][3] < fl.bbox[1] or q["bbox"][1] > fl.bbox[3])), None)
        if fid is None:
            continue
        key = "|".join(str(v) for v in q["bbox_m"])
        cards.append(_card("sheet_frame", fid, [{"key": key, "bbox_m": q["bbox_m"], "reason": q["reason"]}],
                           {"floor": fid, "bbox": _bbox_of([q["bbox"]], 2.0 / f), "marks": [], "regions": [], "outline": list(q["bbox"])},
                           [{"value": "frame", "text": "sheet frame"}, {"value": "building", "text": "part of the building"}], None,
                           {"answer": "kept", "note": "kept as drawn and listed"}, {"bbox_m": q["bbox_m"], "reason": q["reason"]}, 1))

    # ---- line work a floor's region holds outside its sheet frame (understand/frames.py bound_floors): asked, with
    # "not part of the floor" suggested; until answered it stays part of the floor and its blocks wait for the answer
    waiting = []
    for o in (frames or {}).get("outside_sheets") or []:
        if o.get("answer") or o.get("floor_id") not in names:
            continue
        waiting.append(o["bbox"])
        cards.append(_card("floor_part", o["floor_id"],
                           [{"key": o["key"], "side": o["side"], "bbox_m": o["bbox_m"], "blocks": len(o["blocks"]), "segments": o["segments"],
                             "reason": "it is drawn outside the sheet frame that holds the floor's plan"}],
                           {"floor": o["floor_id"], "bbox": _bbox_of([o["bbox"]], 3.0 / f), "marks": [], "regions": [], "outline": list(o["bbox"])},
                           [{"value": "outside", "text": "not part of the floor (a detail beside the sheet)"}, {"value": "floor", "text": "part of the floor"}],
                           {o["key"]: "outside"},
                           {"answer": "floor", "note": "kept as part of the floor, as read; listed"},
                           {"floor": o["floor"], "bbox_m": o["bbox_m"]}, 2000))
    in_waiting = lambda xy: any(b[0] <= xy[0] <= b[2] and b[1] <= xy[1] <= b[3] for b in waiting)

    def floor_of(xy):
        return next((fl.id for fl in floors if fl.bbox[0] <= xy[0] <= fl.bbox[2] and fl.bbox[1] <= xy[1] <= fl.bbox[3]), None)

    # a block stands where its geometry is, not where its insertion point is (a block's base point can lie far off)
    recognised = [dict(r, at=((r["bbox"][0] + r["bbox"][2]) / 2, (r["bbox"][1] + r["bbox"][3]) / 2)) for r in recognised]

    # ---- pipes already drawn in the drawing (understand/drawn_pipes.py): asked first, never routed over silently
    from ..understand import drawn_pipes as DP
    stop = None
    dp = state.get("drawn_pipes")
    mid_of = lambda p: ((p[0] + p[2]) / 2, (p[1] + p[3]) / 2)
    # the pipes on the floors; those in an area still being asked about (part of the floor?) wait for that answer
    pipes_here = [p for p in state.get("drawn_pipe_segments") or [] if floor_of(mid_of(p)) and not in_waiting(mid_of(p))]
    if dp and pipes_here:
        placed = [r["bbox"] for r in recognised if (r["block"] or r["question"] or r.get("gas_clues")) and floor_of(r["at"]) and not in_waiting(r["at"])]
        network, metres, reached, by_gas = DP.is_network(pipes_here, placed, f)
        gases = ", ".join(f"{g} {v:g} m" for g, v in by_gas.items())
        a = (answers.get("drawn_pipes") or {}).get("drawing")
        if not network:
            items.append({"code": "L-GAS-LAYER-LINES", "level": "look",
                          "message": f"Lines drawn on gas layers inside the floors ({gases}) are not taken as a pipe network "
                                     f"({'under ' + format(dp['min_ask_m'], 'g') + ' m in all' if metres < dp['min_ask_m'] else 'they reach ' + str(reached) + ' placed unit(s)'}): "
                                     "they are left out of the wall reading and nothing is asked."})
        elif a == "route_anew":
            items.append({"code": "L-DRAWN-PIPES", "level": "confirm",
                          "message": f"The drawing already has pipes ({gases}; they reach {reached} placed units). As you answered, they are ignored and the "
                                     "pipes are routed anew: the drawn pipes are not in the calculation."})
        elif a in ("calculation_only", "stop"):
            stop = {"answer": a, "reason": ("The drawing already has pipes and you chose to calculate them as drawn: nothing is routed here. "
                                            "Open the drawing with the \"Calculation only\" button on the home page." if a == "calculation_only"
                                            else "The drawing already has pipes and you chose to stop: nothing is routed.")}
        else:
            per = {}
            for p in pipes_here:
                e = per.setdefault(floor_of(mid_of(p)), [0.0, [min(p[0], p[2]), min(p[1], p[3]), max(p[0], p[2]), max(p[1], p[3])]])
                e[0] += math.hypot(p[2] - p[0], p[3] - p[1])
                e[1] = [min(e[1][0], p[0], p[2]), min(e[1][1], p[1], p[3]), max(e[1][2], p[0], p[2]), max(e[1][3], p[1], p[3])]
            fid0 = max(sorted(per), key=lambda k: per[k][0])
            fl0 = {"id": fid0, "bbox": per[fid0][1]}
            why.append("the drawing already has pipes: decide what to do with them")
            cards.append(_card("drawn_pipes", fl0["id"],
                               [{"key": "drawing", "length_m": metres, "by_gas": by_gas,
                                 "units_reached": reached, "floors": sorted(names[k] for k in per)}],
                               {"floor": fl0["id"], "bbox": _bbox_of([fl0["bbox"]], 2.0 / f), "marks": [], "regions": [], "pipes": True},
                               [{"value": "calculation_only", "text": "calculate the drawn pipes only (the Calculation-only button)"},
                                {"value": "route_anew", "text": "ignore the drawn pipes and route anew"},
                                {"value": "stop", "text": "stop"}], None,
                               {"answer": "not answered", "note": "nothing is routed until this is answered"},
                               {"length_m": metres, "units_reached": reached}, 5000))

    # ---- legend blocks in the drawing
    lb = answers.get("legend_blocks") or {}
    found = []
    asked, unknown, plant, off_floor = {}, {}, {}, {}
    for r in recognised:
        block, ev = r["block"], r["evidence"]
        clues = r.get("gas_clues") or []
        if not block and not r["question"]:
            if not clues or r.get("role_by_name") == "annotation":
                continue
            if floor_of(r["at"]) is None:                   # outside every floor (a detail beside the sheets): listed
                off_floor.setdefault(r["name"], []).append(r)
                continue
            if in_waiting(r["at"]) and lb.get(r["name"]) is None:      # its area is being asked about first
                continue
        if r["question"] or clues:
            a = lb.get(r["name"])
            if a is None:
                (asked if r["question"] else unknown).setdefault(r["name"], []).append(r)
                continue
            if a == "plant":
                plant.setdefault(r["name"], []).append(r)
                continue
            if a == "none" or a not in lib.by_name:
                continue
            block, ev = a, "engineer"
        if block:
            found.append(dict(r, block=block, evidence=ev))

    def first_floor(rs):
        fid = next((x for x in (floor_of(r["at"]) for r in rs) if x), None)
        return fid or (floors[0].id if floors else None)

    def marks_of(rs, fid, name):
        here = [r for r in rs if floor_of(r["at"]) == fid] or rs[:1]
        here = sorted(here, key=lambda r: (r["xy"], r["handle"]))[:SETTINGS["marks_per_card"]]
        return here, [[round(r["at"][0], 3), round(r["at"][1], 3), name] for r in here]

    def per_floor(rs):
        out = {}
        for r in rs:
            n = names.get(floor_of(r["at"]), "outside the floors")
            out[n] = out.get(n, 0) + 1
        return dict(sorted(out.items()))

    for name in sorted(asked):
        rs = asked[name]
        r0 = rs[0]
        fid = first_floor(rs)
        cands = r0["question"]["candidates"]
        cards.append(_card("legend_block", fid, [{"key": name, "inserts": len(rs), "reason": r0["question"]["reason"], "floors": per_floor(rs)}],
                           {"floor": fid, "bbox": _bbox_of([r0["bbox"]], 1.5 / f), "marks": marks_of(rs, fid, name)[1], "regions": []},
                           [{"value": c, "text": c} for c in cands] + [{"value": "none", "text": "not a standard block"}],
                           {name: r0["suggested"]} if r0.get("suggested") in cands else None,
                           {"answer": "none", "note": "not read as a standard block; listed"},
                           {"candidates": cands, "reason": r0["question"]["reason"], "block_name": library.norm_name(name)}, len(rs)))
    for name in sorted(unknown):
        rs = unknown[name]
        fid = first_floor(rs)
        by_name = unit_suggestion(name, [_room_kind_at(state, floor_of(r["at"]), r["at"]) for r in rs], lib,
                                  clues={c for r in rs for c in r["gas_clues"]})
        here, marks = marks_of(rs, fid, name)
        clues = sorted({c for r in rs for c in r["gas_clues"]}, key=["layer", "name", "outlet symbols", "gas texts"].index)
        role = rs[0].get("role_by_name")
        near = rs[0].get("nearest") or []
        ranked = {n["block"] for n in near}
        fpid = rs[0].get("fingerprint_id")
        cards.append(_card("unknown_block", fid,
                           [{"key": name, "inserts": len(rs), "clues": clues, "role_by_name": role, "floors": per_floor(rs), "nearest": near,
                             "layers": sorted({r["layer"] for r in rs})}],
                           {"floor": fid, "bbox": _bbox_of([r["bbox"] for r in here[:1]], 1.5 / f), "marks": marks, "regions": []},
                           # the nearest legend blocks first, most alike first, each with why; then the rest of the legend
                           [{"value": n["block"], "text": n["block"], "description": lib.by_name[n["block"]]["description"],
                             "similarity": n["similarity"], "reason": n["reason"]} for n in near]
                           + [{"value": b["name"], "text": b["name"], "description": b["description"]} for b in lib.blocks if b["name"] not in ranked]
                           + [{"value": "none", "text": "not a medical-gas item"}, {"value": "plant", "text": "plant or source equipment"}],
                           {name: "plant"} if role == "plant" else ({name: by_name["block"]} if by_name else None),
                           {"answer": "none", "note": "not read as a unit; listed as not answered"},
                           {"fingerprint": fpid} if fpid else {"block_name": library.norm_name(name), "fingerprint": None}, len(rs)))
        if by_name and role != "plant":
            cards[-1]["subjects"][0]["suggested_by_name"] = by_name
        # learned by the block's content (its fingerprint): the same content on another drawing is not asked again, another
        # content under the same name is; a block too large to fingerprint is asked on every drawing
        cards[-1]["signature"]["reusable"] = bool(fpid)
    _visual_blocks(cards, asked, unknown, visual, lib)
    for name in sorted(plant):
        items.append({"code": "L-PLANT", "level": "look", "floor": names.get(floor_of(plant[name][0]["at"])), "where_m": _m(plant[name][0]["xy"], f),
                      "message": f"{name} ({len(plant[name])} placed): plant or source equipment as you answered; kept as drawn, no pipe is routed to it."})
    if off_floor:
        n = sum(len(v) for v in off_floor.values())
        items.append({"code": "L-OUTSIDE-FLOORS", "level": "look", "where_m": _m(next(iter(off_floor.values()))[0]["xy"], f),
                      "message": f"{n} block(s) that look like medical-gas equipment are drawn outside every floor (a detail beside the sheets): "
                                 "not part of a floor, nothing is routed to them: " + ", ".join(f"{k} x{len(v)}" for k, v in sorted(off_floor.items())) + "."})
    lost = [r for r in found if floor_of(r["at"]) is None]
    if lost:
        from collections import Counter
        items.append({"code": "L-OUTSIDE-FLOORS", "level": "confirm", "where_m": _m(lost[0]["at"], f),
                      "message": f"{len(lost)} standard block(s) are drawn outside every floor: not used: "
                                 + ", ".join(f"{k} x{v}" for k, v in sorted(Counter(r['block'] for r in lost).items())) + "."})

    # ---- corridors
    confirmed, orphans, earlier, stale = _confirmed(state, answers, names)
    refused_now = {}
    for x in (state.get("_corridor_polygons_refused") or {}).values():
        pl = [d for d in (answers.get("corridor_polygons") or {}).get(names.get(x["floor"], ""), [])
              if str(d.get("id")) == x["id"] and d.get("corridor") and d.get("polygon_m") == x["polygon_m"]]
        if not pl:
            continue                                    # answered again since (not a corridor, or another outline)
        refused_now.setdefault(x["floor"], []).append(x)
        confirmed.pop(x["floor"], None)
        stale.add(x["floor"])
        items.append({"code": "L-POLYGON-REFUSED", "level": "fix", "floor": names.get(x["floor"]),
                      "message": f"{names.get(x['floor'])}: the confirmed corridor area {x['id']} is not used: {x['reason']}. It is asked again."})
    for fname, v in sorted((answers.get("corridor_links") or {}).items()):   # 5.1: a click joins pieces: the region under it
        fid = next((k for k, n in names.items() if n == fname), None)
        if fid is None or fid not in confirmed:
            continue
        sp = state["spaces"][fid]
        for c_ in links_of(v):
            g = sp.region_at(*c_["point"]) if isinstance(c_, dict) and c_.get("point") else None
            if g is not None and g.kind not in ("outside", "exterior", "shaft") and g.id not in confirmed[fid]:
                confirmed[fid] = confirmed[fid] + [g.id]
    for fid, lst in carved.items():                      # 5.1: corridor polygons the engineer confirmed are corridors
        for x in lst:                                    # (answered by the polygon's own answer)
            earlier.setdefault(fid, {})[x["region"]] = True
        if fid in confirmed:
            confirmed[fid] = confirmed[fid] + [x["region"] for x in lst if x["region"] not in confirmed[fid]]
    items += [{"code": "L-ANSWER-ORPHAN", "level": "fix", "message": f"A corridor answer ({o['label'] or 'unnamed'}) matches no region of this drawing: not applied.",
               "where_m": o["where_m"]} for o in orphans]
    # a floor asked again for an orphan is settled by its matching answers after the analysis; its doors are applied
    # with those answers now (the door must exist before the analysis reads the openings)
    door_conf = dict(confirmed, **{fid: sorted((r for r, yes in earlier.get(fid, {}).items() if yes), key=lambda r: int(r[1:]))
                                   for fid in stale if earlier.get(fid)})
    doors_used = apply_room_doors(state, answers, door_conf, names)
    for key in state.get("_room_door_orphans") or []:     # 5.1 review: a door answer about a room the reading no longer has
        parts = key.split("|")
        items.append({"code": "L-ANSWER-ORPHAN", "level": "fix", "floor": parts[0],
                      "where_m": [float(parts[1]), float(parts[2])] if len(parts) == 3 else None,
                      "message": f"A room door answer ({parts[0]}, room at {', '.join(parts[1:])} m) matches no room of this drawing: not applied."})
    A = CO.analyse(state, confirmed)
    through_neighbour(state, A, answers, names)
    for fid in sorted(stale):                            # asked again until every corridor proposal of the floor is answered
        a = A.get(fid)
        if a is None or fid in refused_now or not all(p["region"] in earlier.get(fid, {}) for p in a["corridors"]):
            continue
        conf = sorted({r for r, yes in earlier[fid].items() if yes} | {x["region"] for x in carved.get(fid, [])}, key=lambda r: int(r[1:]))
        a["confirmed"] = conf
        a["access"] = CO.room_access(state["spaces"][fid], a["openings"], conf)
        stale.discard(fid)
    for fl in floors:
        a = A[fl.id]
        if a["confirmed"] is not None:
            continue
        sp = state["spaces"][fl.id]
        subs = [{"key": f"{fl.id}|{p['region']}", "floor": fl.id, "region": p["region"], "label": p["label"], "proposal": p["proposal"],
                 "evidence": p["evidence"], "area_m2": p["area_m2"], "signature": _region_sig(sp.regions[p["region"]], fl.name, f)}
                for p in a["corridors"]]
        vis = visual.get(fl.id) or {}
        vregions = vis.get("regions") or {}
        extra = sorted((set(earlier.get(fl.id, {})) | set(vis.get("corridors") or [])) - {s_["region"] for s_ in subs}, key=lambda r: int(r[1:]))
        for rid in extra:                                   # an earlier answer that still matches, or the visual reading's
            if rid not in sp.regions:
                continue
            reg = sp.regions[rid]
            subs.append({"key": f"{fl.id}|{rid}", "floor": fl.id, "region": rid, "label": " ".join(sorted(t for _, t in reg.labels)),
                         "proposal": "earlier answer" if rid in earlier.get(fl.id, {}) else "visual reading", "evidence": [],
                         "area_m2": round(float(reg.area_m2), 2), "signature": _region_sig(reg, fl.name, f)})
        for s_ in subs:
            v = vregions.get(s_["region"])
            if v:
                s_["visual"] = {"kind": v["kind"], "status": v["status"], "evidence": v["evidence"], "by": "visual reading", "provider": vis.get("provider")}
        for x in refused_now.get(fl.id, []):               # a stored corridor area the current reading refuses
            subs.append({"key": f"{fl.id}|{x['id']}", "floor": fl.id, "declared": x["id"], "label": "", "proposal": "earlier answer",
                         "evidence": [], "area_m2": round(_poly_area(x["polygon_m"]), 1), "polygon_m": x["polygon_m"], "floor_name": fl.name,
                         "refused": x["reason"]})
        for d in vis.get("declared_corridors") or []:       # corridor areas the reading did not close as a region
            if any(s_.get("declared") == d["id"] for s_ in subs):
                continue
            subs.append({"key": f"{fl.id}|{d['id']}", "floor": fl.id, "declared": d["id"], "label": "", "proposal": "visual reading",
                         "evidence": [d["evidence"]], "area_m2": d["checked"]["area_m2"], "polygon_m": d["polygon_m"], "floor_name": fl.name,
                         "visual": {"kind": "corridor", "status": d["status"], "evidence": d["evidence"], "by": "visual reading"},
                         "checked": d["checked"]})
            if d.get("overlaps_rooms"):                  # shown, never pre-selected: the engineer's explicit choice
                subs[-1]["warning"] = "overlaps a region read as a room (" + ", ".join(f"{o['name']}, {o['m2']:g} m2" for o in d["overlaps_rooms"][:4]) + ")"
        if not subs:
            if answers.get("_guess"):                   # 5.2: the floor is routed by the fallback, ASSUMED
                items.append({"code": "L-NO-CORRIDOR", "level": "look", "floor": fl.name,
                              "message": f"{fl.name}: no region reads as a corridor (no corridor word, no long narrow space with doors): "
                                         "its pipes are routed through rooms (ASSUMED routes); check them at the edit stage."})
                continue
            why.append(f"{fl.name}: no corridor could be proposed")
            items.append({"code": "L-NO-CORRIDOR", "level": "fix", "floor": fl.name,
                          "message": f"{fl.name}: no region reads as a corridor (no corridor word, no long narrow space with doors): nothing can be routed on this floor."})
            continue
        why.append(f"{fl.name}: corridors not confirmed")
        pre = set((vis.get("corridors") or []))
        pre_d = {d["id"] for d in vis.get("declared_corridors") or [] if d.get("preselect")}

        def suggested(s_):
            if s_.get("declared"):
                return "corridor" if s_["declared"] in pre_d and not s_.get("refused") else "not corridor"
            if s_["region"] in earlier.get(fl.id, {}):
                return "corridor" if earlier[fl.id][s_["region"]] else "not corridor"
            return "corridor" if s_["proposal"] == "corridor" or s_["region"] in pre else "not corridor"
        regs = [s_["region"] for s_ in subs if s_.get("region")]
        cards.append(_card("corridors", fl.id, subs,
                           {"floor": fl.id, "bbox": [round(v, 3) for v in fl.bbox], "regions": regs,
                            "marks": [[*sp.regions[s_["region"]].centroid, s_["region"]] for s_ in subs if s_.get("region")]
                                     + [[sum(p[0] for p in s_["polygon_m"]) / len(s_["polygon_m"]) / f, sum(p[1] for p in s_["polygon_m"]) / len(s_["polygon_m"]) / f, s_["declared"]]
                                        for s_ in subs if s_.get("declared")],
                            "polygons": [{"id": s_["declared"], "points": [[x / f, y / f] for x, y in s_["polygon_m"]], "by": "visual reading"}
                                         for s_ in subs if s_.get("declared")]},
                           [{"value": "corridor", "text": "corridor"}, {"value": "not corridor", "text": "not a corridor"}],
                           {s_["key"]: suggested(s_) for s_ in subs},
                           {"answer": "not confirmed", "note": "nothing is routed on this floor until the corridors are confirmed"},
                           {"floor": fl.name, "regions": [s_["signature"] for s_ in subs if s_.get("signature")],
                            "declared": [s_["polygon_m"] for s_ in subs if s_.get("declared")]}, len(subs) + 1000))
        if vis.get("corridors") or vis.get("declared_corridors"):
            cards[-1]["suggestion"]["by"] = "engine and visual reading"
        if fl.id in stale:
            cards[-1]["asked_again"] = "an earlier corridor answer of this floor no longer matches the reading (the drawing or the reading changed)"

    # ---- rooms and their blocks
    rb = answers.get("room_blocks") or {}
    cap = answers.get("unit_capacity") or {}
    places = answers.get("unit_places") or {}
    terminals_found = [r for r in found if lib.by_name[r["block"]]["role"] == "terminal_unit"]
    centre = lambda r: ((r["bbox"][0] + r["bbox"][2]) / 2, (r["bbox"][1] + r["bbox"][3]) / 2)
    drawn_in, no_room = {}, {}                   # (floor, region) -> the drawn legend units standing in it
    for r in terminals_found:
        fid = floor_of(r["at"])
        if fid is None:
            continue
        sp = state["spaces"][fid]
        g = sp.region_at(*centre(r)) or sp.region_at(*r["xy"])
        if (g is None or g.kind in ("outside", "exterior")) and answers.get("_guess"):
            g = _nearest_room(sp, centre(r), SETTINGS["unit_room_snap_m"] / f)     # 5.2: the room beside it, ASSUMED
            if g is not None:
                items.append({"code": "L-ASSUMED-UNIT-ROOM", "level": "look", "floor": names[fid], "where_m": _m(centre(r), f),
                              "block": r["block"], "room": g.labels[0][1] if g.labels else g.id,
                              "message": f"{names[fid]}: a drawn {r['block']} stands in no room the reading found (on a wall line?); it is taken "
                                         f"as a unit of the nearest room, {g.labels[0][1] if g.labels else g.id} (ASSUMED)."})
        if g is None or g.kind in ("outside", "exterior"):
            no_room.setdefault((fid, r["block"]), []).append(r)
            continue
        drawn_in.setdefault((fid, g.id), []).append(r)
    for (fid, block), rs in sorted(no_room.items()):     # one item per floor and block, every place listed
        items.append({"code": "L-UNIT-NO-ROOM", "level": "fix", "floor": names[fid], "where_m": _m(centre(rs[0]), f),
                      "places_m": [_m(centre(r), f) for r in sorted(rs, key=lambda r: (r["xy"], r["handle"]))],
                      "message": f"{names[fid]}: {len(rs)} drawn {block} stand in no room the reading found (on a wall line, or in a space read as "
                                 "outside the building): not used. Check the room's walls there."})
    rooms, by_kind = [], {}
    for fl in floors:
        sp = state["spaces"][fl.id]
        corr = set(A[fl.id]["confirmed"] or [])
        for rid in sorted(sp.regions, key=lambda r: int(r[1:])):
            reg = sp.regions[rid]
            if reg.kind in SKIP_KINDS or rid in corr:
                continue
            kind = next((k for k in (library.kind_of_text(t) for _, t in reg.labels) if k), None)
            if kind is None:
                continue
            cands = [b["name"] for b in lib.units_for_room_kind(kind)]
            if not cands:
                continue
            label = next(t for _, t in reg.labels if library.kind_of_text(t) == kind)
            room = {"floor": fl.id, "floor_name": fl.name, "region": rid, "label": label, "room_kind": kind, "candidates": cands,
                    "block": None, "access": A[fl.id]["access"].get(rid, {}).get("state"), "centroid": tuple(reg.centroid), "bbox": tuple(reg.bbox),
                    "positions": len(_positions(state, fl.id, rid))}
            rooms.append(room)
            if (fl.id, rid) in drawn_in:         # its units are drawn: nothing is proposed or asked for this room
                room["drawn_units"] = len(drawn_in[(fl.id, rid)])
                continue
            by_kind.setdefault(kind, []).append(room)
    for kind in sorted(by_kind):
        rs = by_kind[kind]
        a = rb.get(kind)
        if a is not None:
            for r in rs:
                r["block"] = a if a in lib.by_name else None
                r["answered"] = a
            continue
        cands = rs[0]["candidates"]
        ex = [r for r in rs if r["floor"] == rs[0]["floor"]][:SETTINGS["example_rooms"]]
        cards.append(_card("room_block", rs[0]["floor"],
                           [{"key": kind, "rooms": len(rs), "labels": sorted({r["label"] for r in rs})[:12],
                             "positions_drawn": sum(r["positions"] for r in rs)}],
                           {"floor": rs[0]["floor"], "bbox": _bbox_of([r["bbox"] for r in ex], 1.5 / f), "regions": [r["region"] for r in ex],
                            "marks": [[*r["centroid"], r["label"]] for r in ex]},
                           [{"value": c, "text": c, "description": lib.by_name[c]["description"]} for c in cands]
                           + [{"value": "none", "text": "no medical gas unit in these rooms"}],
                           {kind: cands[0]} if len(cands) == 1 else None,
                           {"answer": "none", "note": "no unit is placed in these rooms; they are listed"},
                           {"room_kind": kind, "candidates": cands}, len(rs)))

    # ---- units
    proposed, kept_ids = [], set()
    pending_cap = {}
    room_of = {(r["floor"], r["region"]): r for r in rooms}
    for (fid, rid) in sorted(drawn_in, key=lambda k: (k[0], int(k[1][1:]))):       # drawn legend units are units wherever they stand
        sp = state["spaces"][fid]
        reg = sp.regions[rid]
        room = room_of.get((fid, rid))
        label = room["label"] if room else (reg.labels[0][1] if reg.labels else "")
        kind = room["room_kind"] if room else None
        base = {"floor": fid, "floor_name": names[fid], "region": rid, "room_label": label, "room_kind": kind,
                "department": library.department_of_kind(kind) if kind else None, "access": A[fid]["access"].get(rid, {}).get("state")}
        for i, r in enumerate(sorted(drawn_in[(fid, rid)], key=lambda r: (r["xy"], r["handle"]))):
            b = lib.by_name[r["block"]]
            sv, gs, sb = _services(b, label, pendant_rule)
            proposed.append(dict(base, id=f"U-{fid}-{rid}-D{i + 1}", block=b["name"], xy=centre(r), angle=(r["obb"][4] if r["obb"] else 0.0),
                                 bbox=tuple(r["bbox"]), obb=r["obb"], basis="drawn legend block", assumed=False, evidence=r["evidence"],
                                 services=sv, gases=gs, services_basis=sb, unit_type=b["unit_type"], serves_positions=None,
                                 place_key=None, drawn=True, handle=r["handle"]))
            kept_ids.add(r["handle"])
    for room in rooms:
        if not room["block"] or room.get("drawn_units"):
            continue
        fid, rid = room["floor"], room["region"]
        sp = state["spaces"][fid]
        block = lib.by_name[room["block"]]
        base = {"floor": fid, "floor_name": room["floor_name"], "region": rid, "room_label": room["label"], "room_kind": room["room_kind"],
                "department": library.department_of_kind(room["room_kind"]), "access": room["access"]}
        pos = _positions(state, fid, rid)
        ut = block["unit_type"]
        groups = None
        if ut in ("bridge", "column"):
            c = cap.get(block["name"])
            if c is None:
                pending_cap.setdefault(block["name"], []).append(room)
                continue
            c = max(1, int(c))
            groups = [pos[i:i + c] for i in range(0, len(pos), c)] if pos else None
        elif pos:
            groups = [[p] for p in pos]
        pts = []
        if groups:
            for g in groups:
                xy = (sum(p.xy[0] for p in g) / len(g), sum(p.xy[1] for p in g) / len(g))
                pts.append((xy, _wall_normal(sp, xy, f), "bed head", False, len(g)))
        elif ut == "pendant":
            pts.append((tuple(sp.regions[rid].centroid), None, "ASSUMED: the middle of the room (no table is drawn)", True, None))
        else:
            acc = A[fid]["access"].get(rid, {})
            ops = [A[fid]["openings"][i] for i in acc.get("corridor_doors", [])]
            door = next((o for o in ops if o["kind"] == "door"), ops[0] if ops else None)
            xy, d = _facing_wall(sp, door, rid, f) if door else (None, None)
            if xy is None and answers.get("_guess"):
                # 5.2 (one round, always draw): a door of the room onto anything, else the room's middle; ASSUMED
                xy, d, how = _guess_place(sp, A[fid], rid, f)
                if xy is not None:
                    items.append({"code": "L-ASSUMED-PLACE", "level": "look", "floor": room["floor_name"], "where_m": _m(xy, f),
                                  "room": room["label"], "block": block["name"], "how": how,
                                  "message": f"{room['floor_name']}, {room['label']}: no door onto a confirmed corridor; its {block['name']} is placed "
                                             f"{how} (ASSUMED best guess). Move it at the edit stage if it stands elsewhere."})
                    pts.append((xy, d, f"ASSUMED (best guess): {how}", True, None))
            if xy is None:
                items.append({"code": "L-NO-PLACE", "level": "fix", "floor": room["floor_name"], "where_m": _m(room["centroid"], f),
                              "message": f"{room['floor_name']}, {room['label']}: no patient position is drawn and the room has no door onto a "
                                         f"confirmed corridor ({room['access'] or 'access unknown'}): no place is proposed for its {block['name']}."})
                continue
            if not pts:
                pts.append((xy, d, "ASSUMED: the wall facing the door (no patient position is drawn)", True, None))
        sv, gs, sb = _services(block, room["label"], pendant_rule)
        for i, (xy, normal, basis, assumed, serves) in enumerate(pts):
            ang, bbox, obb = _unit_geometry(xy, normal, block, f)
            proposed.append(dict(base, id=f"U-{fid}-{rid}-{i + 1}", block=block["name"], xy=(float(xy[0]), float(xy[1])), angle=ang, bbox=bbox, obb=obb,
                                 basis=basis, assumed=assumed, evidence="proposal", services=sv, gases=list(gs), services_basis=sb,
                                 unit_type=ut, serves_positions=serves, place_key=f"{room['room_kind']}|{'assumed' if assumed else 'bed head'}",
                                 drawn=False, handle=None))
    for name in sorted(pending_cap):
        rs = pending_cap[name]
        b = lib.by_name[name]
        ex = [r for r in rs if r["floor"] == rs[0]["floor"]][:SETTINGS["example_rooms"]]
        cards.append(_card("unit_capacity", rs[0]["floor"],
                           [{"key": name, "unit_type": b["unit_type"], "rooms": len(rs), "positions_drawn": sum(r["positions"] for r in rs),
                             "services": b["services"]}],
                           {"floor": rs[0]["floor"], "bbox": _bbox_of([r["bbox"] for r in ex], 1.5 / f), "regions": [r["region"] for r in ex],
                            "marks": [[*r["centroid"], r["label"]] for r in ex]},
                           [{"value": n, "text": f"{n} patient{'s' if n > 1 else ''} per unit"} for n in (1, 2, 3, 4)], {name: 1},
                           {"answer": "not placed", "note": "no unit of this kind is placed until the capacity is given"},
                           {"block": name, "services": b["services"]}, len(rs)))
        why.append(f"capacity of {name} not given")
    units = []
    by_place = {}
    for u in proposed:
        if u["drawn"]:
            units.append(u)
        else:
            by_place.setdefault(u["place_key"], []).append(u)
    for key in sorted(by_place):
        us = by_place[key]
        a = places.get(key)
        if a == "accept":
            units += us
            continue
        if a == "skip":
            items.append({"code": "L-PLACE-SKIPPED", "level": "confirm", "message": f"{len(us)} proposed unit(s) of {key.split('|')[0]} rooms were declined: none placed."})
            continue
        fid = us[0]["floor"]
        ex = [u for u in us if u["floor"] == fid][:4 * SETTINGS["example_rooms"]]
        kind, basis = key.split("|")
        cards.append(_card("unit_place", fid,
                           [{"key": key, "room_kind": kind, "basis": us[0]["basis"], "units": len(us), "rooms": len({(u["floor"], u["region"]) for u in us}),
                             "block": us[0]["block"], "assumed": us[0]["assumed"]}],
                           {"floor": fid, "bbox": _bbox_of([u["bbox"] for u in ex], 3.0 / f), "regions": sorted({u["region"] for u in ex}),
                            "marks": [[round(u["xy"][0], 3), round(u["xy"][1], 3), "unit"] for u in ex], "units": [list(u["bbox"]) for u in ex]},
                           [{"value": "accept", "text": "place them"}, {"value": "skip", "text": "do not place"}], {key: "accept"},
                           {"answer": "not placed", "note": "the units are not placed and are listed"},
                           {"room_kind": kind, "basis": "assumed" if us[0]["assumed"] else "bed head", "block": us[0]["block"]}, len(us)))
    units.sort(key=lambda u: (u["floor"], int(u["region"][1:]), u["id"]))
    rd = answers.get("room_doors") or {}
    if rd:                                               # 5.1: "I decide the way in at the edit stage"
        from .recovery import room_key
        for u in units:
            reg = state["spaces"][u["floor"]].regions.get(u["region"])
            if reg is not None and rd.get(room_key(u["floor_name"], reg, f)) == "edit_stage":
                u["edit_stage"] = True
    if not units and not any(c["kind"] in ("room_block", "unit_place", "unit_capacity", "corridors") for c in cards):
        why.append("no room of this drawing reads as a room kind of the legend: no unit is proposed")

    # ---- risers
    ra = answers.get("risers") or {}
    risers = {}
    unit_floors = sorted({u["floor"] for u in units})
    guess = bool(answers.get("_guess"))
    if guess:                                           # 5.2: a floor with no corridor to ask about is routed by the fallback
        for fl in floors:
            if A[fl.id]["confirmed"] is None and not any(c["kind"] == "corridors" and c["floor"] == fl.id for c in cards):
                A[fl.id]["confirmed"] = []
    for fl in floors:
        conf = A[fl.id]["confirmed"]
        if conf is None or fl.id not in unit_floors or (not conf and not guess):
            continue
        sp = state["spaces"][fl.id]
        a = ra.get(fl.name)
        rejected = None
        if isinstance(a, dict) and a.get("source") == "engineer-click" and a.get("point"):
            got = clicked_riser(sp, A[fl.id]["confirmed"], a["point"], f)
            if got["ok"]:
                risers[fl.id] = {"xy": got["xy"], "basis": got["basis"], "accepted": True, "provenance": "engineer",
                                 "source": "engineer-click", "clicked": [float(a["point"][0]), float(a["point"][1])]}
                continue
            rejected = {"point": [round(float(a["point"][0]), 3), round(float(a["point"][1]), 3)], "reason": got["reason"]}
            items.append({"code": "L-RISER-POINT", "level": "fix", "floor": fl.name, "where_m": _m(a["point"], f), "reason": got["reason"],
                          "message": f"{fl.name}: the riser point the engineer clicked is not used: {got['reason']}. Click again on the picture."})
        elif isinstance(a, dict) and a.get("xy_m"):
            risers[fl.id] = {"xy": (a["xy_m"][0] / f, a["xy_m"][1] / f), "basis": a.get("basis", "answered by the engineer"), "accepted": True,
                             "provenance": "assumed" if a.get("assumed") else "engineer"}
            continue
        if a == "none" and guess:                       # 5.2: one round, always draw: the riser is guessed, ASSUMED
            gxy, gbasis = guess_riser(state, fl.id, found, lib, conf, f)
            if gxy is not None:
                risers[fl.id] = {"xy": gxy, "basis": gbasis + " (the engineer chose none of the candidates)", "accepted": True, "provenance": "assumed"}
                items.append({"code": "L-ASSUMED-RISER", "level": "look", "floor": fl.name, "where_m": _m(gxy, f), "basis": gbasis,
                              "message": f"{fl.name}: no riser candidate was chosen; the riser is placed by the engine's best guess ({gbasis}). Move it at the edit stage."})
                continue
        if a == "none":
            why.append(f"{fl.name}: the engineer gave no riser")
            continue
        cmask = CO.corridor_mask(sp, conf)
        rr, cc = np.nonzero(cmask)
        cands = []
        if len(rr):
            cx = sp.origin[0] + (cc + 0.5) * sp.cell; cy = sp.origin[1] + (rr + 0.5) * sp.cell
            src = [("legend shaft mark " + r["block"], ((r["bbox"][0] + r["bbox"][2]) / 2, (r["bbox"][1] + r["bbox"][3]) / 2), r["bbox"])
                   for r in found if lib.by_name[r["block"]]["role"] == "shaft_mark" and floor_of(r["at"]) == fl.id]
            src += [(f"shaft {rid}" + (f" ({g.labels[0][1]})" if g.labels else ""), tuple(g.centroid), g.bbox)
                    for rid, g in sorted(sp.regions.items(), key=lambda kv: int(kv[0][1:])) if g.kind == "shaft"]
            for xm in sorted(getattr(sp, "xmarks", None) or []):       # a box with both diagonals too small to be a region
                c = ((xm[0] + xm[2]) / 2, (xm[1] + xm[3]) / 2)
                g = sp.region_at(*c)
                if g is None or g.kind != "shaft":
                    src.append(("shaft (a box drawn with both diagonals)", c, xm))
            for text, c, bb in src:
                dx = np.maximum(np.maximum(bb[0] - cx, cx - bb[2]), 0); dy = np.maximum(np.maximum(bb[1] - cy, cy - bb[3]), 0)
                dist = np.hypot(dx, dy)
                near = dist <= SETTINGS["riser_reach_m"] / f
                if not near.any():
                    continue
                d2 = np.where(near, np.hypot(cx - c[0], cy - c[1]), np.inf)
                i = int(np.lexsort((cc, rr, np.round(d2, 6)))[0])
                cands.append({"text": text, "xy": (float(cx[i]), float(cy[i])), "xy_m": _m((cx[i], cy[i]), f)})
        seen, uniq = set(), []
        for c in cands:
            if tuple(c["xy_m"]) not in seen:
                seen.add(tuple(c["xy_m"])); uniq.append(c)
        opts = [{"value": f"c{i}", "text": f"{c['text']}: the corridor point beside it", "xy_m": c["xy_m"]} for i, c in enumerate(uniq)]
        vr = ((visual.get(fl.id) or {}).get("riser") or {})
        vopt = None
        if vr.get("point"):                                 # 5.1: the visual reading's point, checked like a click
            got_v = clicked_riser(sp, conf, vr["point"], f)
            if got_v["ok"] and tuple(_m(got_v["xy"], f)) not in {tuple(c["xy_m"]) for c in uniq}:
                vopt = {"value": f"c{len(uniq)}", "text": "suggested by visual reading", "xy_m": _m(got_v["xy"], f), "by": "visual reading",
                        "evidence": vr.get("evidence"), "status": vr.get("status")}
                uniq.append({"text": "suggested by visual reading", "xy": got_v["xy"], "xy_m": _m(got_v["xy"], f)})
                opts.append(vopt)
            elif not got_v["ok"]:
                items.append({"code": "L-VISUAL-RISER", "level": "look", "floor": fl.name, "where_m": vr.get("point_m"),
                              "message": f"{fl.name}: the riser point of the visual reading is not offered: {got_v['reason']}."})
        gopt = None
        if guess and not uniq:                              # 5.2: a riser is guessed, ASSUMED, and offered as the suggestion
            gxy, gbasis = guess_riser(state, fl.id, found, lib, conf, f)
            if gxy is not None:
                gopt = {"value": "g", "text": gbasis, "xy_m": _m(gxy, f), "assumed": True}
                opts.append(gopt)
                uniq.append({"text": gbasis, "xy": gxy, "xy_m": _m(gxy, f)})
        why.append(f"{fl.name}: riser not settled")
        subj = {"key": fl.name, "candidates": len(uniq)}
        if rejected:
            subj["rejected"] = rejected
        cards.append(_card("riser", fl.id, [subj],
                           {"floor": fl.id, "bbox": [round(v, 3) for v in fl.bbox],    # the confirmed corridors, filled, so a
                            "regions": sorted(conf, key=lambda r: int(r[1:])),               # click lands where it is accepted
                            "marks": [[round(c["xy"][0], 3), round(c["xy"][1], 3), "g" if gopt and i == len(uniq) - 1 else f"c{i}"] for i, c in enumerate(uniq)]},
                           opts + [{"value": "none", "text": "none of these (click the riser on the picture)"}],
                           {fl.name: gopt["value"]} if gopt else ({fl.name: "c0"} if len(uniq) == 1 else ({fl.name: vopt["value"]} if vopt else None)),
                           {"answer": "no riser", "note": "nothing is routed on this floor: a riser is never invented"},
                           {"floor": fl.name, "candidates": [c["xy_m"] for c in uniq]}, 900))
        if vopt and (cards[-1]["suggestion"] or {}).get("answers", {}).get(fl.name) == vopt["value"]:
            cards[-1]["suggestion"]["by"] = "visual reading"
        cards[-1]["pick"] = {"kind": "point", "writes": "risers", "transform": f"questions/{cards[-1]['id']}.json",
                             "tolerance_m": SETTINGS["riser_click_snap_m"], "shows": "confirmed corridors (filled)"}
        if not uniq and not gopt:
            items.append({"code": "L-NO-RISER", "level": "fix", "floor": fl.name,
                          "message": f"{fl.name}: no shaft mark or shaft touches a confirmed corridor: click the riser on the floor picture "
                                     "(legend.risers); nothing is routed on this floor until then."})

    # ---- valve boxes
    va = answers.get("valve_boxes") or {}
    boxes = []
    for fl in floors:
        if fl.id not in risers:
            continue
        sp = state["spaces"][fl.id]
        conf = A[fl.id]["confirmed"]
        cmask = CO.corridor_mask(sp, conf)
        from scipy import ndimage
        clear = ndimage.distance_transform_edt(cmask) * sp.cell * f
        ops = A[fl.id]["openings"]
        mine = [u for u in units if u["floor"] == fl.id]

        def anchor(u):
            acc = A[fl.id]["access"].get(u["region"], {})
            ids = acc.get("corridor_doors") or []
            if ids:
                rx = risers[fl.id]["xy"]
                o = min((ops[i] for i in ids), key=lambda o: (round(math.dist(o["xy"], rx), 6), o["id"]))
                return o["xy"], True
            return tuple(sp.regions[u["region"]].centroid), False
        # valve boxes already drawn are kept: each unit goes to the nearest drawn box of its floor that carries its gases
        # (straight line from the unit's corridor door; a proposal, shown on the picture and used only when accepted);
        # units no drawn box can serve are grouped and given a proposed box as before
        boxable = {g for b in lib.blocks if b["role"] == "valve_box" for g in b["gases"]}
        drawn_boxes = sorted((r for r in found if lib.by_name[r["block"]]["role"] == "valve_box" and floor_of(r["at"]) == fl.id),
                             key=lambda r: (r["at"], r["handle"]))
        served, rest = {}, []
        for u in mine:
            need = {g for g in u["gases"] if g in boxable}
            cands = [r for r in drawn_boxes if need and need <= set(lib.by_name[r["block"]]["gases"])]
            if not cands:
                rest.append(u)
                continue
            a_ = anchor(u)[0]
            r = min(cands, key=lambda r: (round(math.dist(a_, r["at"]), 6), r["handle"]))
            served.setdefault(r["handle"], []).append(u)
        n_search = int(SETTINGS["box_search_m"] / (sp.cell * f)) + 1
        for di, r in enumerate(drawn_boxes):
            g = served.get(r["handle"])
            if not g:
                continue
            box = lib.by_name[r["block"]]
            r0, c0 = sp.cell_of(*r["at"])
            best = None
            for rr in range(max(0, r0 - n_search), min(sp.shape[0], r0 + n_search + 1)):
                for cc in range(max(0, c0 - n_search), min(sp.shape[1], c0 + n_search + 1)):
                    if cmask[rr, cc]:
                        p_ = sp.xy_of(rr, cc)
                        key_ = (clear[rr, cc] < SETTINGS["box_wall_m"], round(math.dist(p_, r["at"]), 6), rr, cc)   # a cell clear of the wall, as for a proposed box
                        if best is None or key_ < best[0]:
                            best = (key_, p_)
            gases = [x for x in GAS_ORDER if any(x in u["gases"] for u in g)]
            past = [x for x in gases if x not in box["gases"]]
            at_m = _m(r["at"], f)
            rec = {"key": f"{fl.name}|drawn|{at_m[0]}|{at_m[1]}", "floor": fl.id, "floor_name": fl.name,
                   "department": sorted({str(u["department"]) for u in g})[0] if len({u["department"] for u in g}) == 1 else None,
                   "units": [u["id"] for u in g], "rooms": sorted({u["room_label"] for u in g}), "gases": gases, "block": box["name"],
                   "block_basis": "drawn valve box, kept as placed", "xy": best[1] if best else tuple(r["at"]), "id": f"V-{fl.id}-D{di + 1}",
                   "accepted": False, "units_without_services": [], "box_gases": [x for x in gases if x in box["gases"]], "gases_past_box": past,
                   "drawn": True, "handle": r["handle"]}
            if best is None:
                items.append({"code": "L-DRAWN-BOX-OFF-CORRIDOR", "level": "confirm", "floor": fl.name, "where_m": at_m,
                              "message": f"{fl.name}: a drawn {box['name']} stands more than {SETTINGS['box_search_m']:g} m from every confirmed corridor: "
                                         "kept where it is drawn; its pipe may not reach it through a corridor."})
            if past:
                items.append({"code": "L-GAS-PAST-BOX", "level": "confirm", "floor": fl.name, "where_m": at_m,
                              "message": f"{fl.name}, {', '.join(rec['rooms'])}: the drawn {box['name']} does not carry {', '.join(past)}; "
                                         "its pipe runs past the box. Confirm how it is isolated."})
            boxes.append(rec)
        idle = {}
        for r in drawn_boxes:
            if r["handle"] not in served:
                idle.setdefault(r["block"], []).append(r)
        for name in sorted(idle):
            items.append({"code": "L-DRAWN-BOX-UNUSED", "level": "confirm", "floor": fl.name, "where_m": _m(idle[name][0]["at"], f),
                          "places_m": [_m(r["at"], f) for r in idle[name]],
                          "message": f"{fl.name}: {len(idle[name])} drawn {name} serve no unit: no unit of the floor has it as the nearest drawn box "
                                     "that carries its gases. Kept as drawn; no pipe is routed to it."})
        by_dep = {}
        for u in rest:
            by_dep.setdefault(u["department"], []).append(u)
        new = []
        for dep in sorted(by_dep, key=str):
            us = sorted(by_dep[dep], key=lambda u: (round(anchor(u)[0][0], 4), round(anchor(u)[0][1], 4), u["id"]))
            link = SETTINGS["zone_link_m"] / f
            groups = []
            for u in us:                                    # single linkage in sorted order, then the cap
                g = next((g for g in groups if any(math.dist(anchor(u)[0], anchor(v)[0]) <= link for v in g)), None)
                if g is None:
                    groups.append([u])
                else:
                    g.append(u)
            for g in groups:
                for k in range(0, len(g), SETTINGS["max_zone_units"]):
                    new.append((dep, g[k:k + SETTINGS["max_zone_units"]]))
        for gi, (dep, g) in enumerate(new):
            gases = [x for x in GAS_ORDER if any(x in u["gases"] for u in g)]
            unknown = [u["id"] for u in g if not u["gases"]]
            rx = risers[fl.id]["xy"]
            with_door = [u for u in g if anchor(u)[1]]
            a_xy = min((anchor(u)[0] for u in (with_door or g)), key=lambda p: (round(math.dist(p, rx), 6), p))
            r0, c0 = sp.cell_of(*a_xy)
            n = int(SETTINGS["box_search_m"] / (sp.cell * f)) + 1
            best = None
            for r in range(max(0, r0 - n), min(sp.shape[0], r0 + n + 1)):
                for c in range(max(0, c0 - n), min(sp.shape[1], c0 + n + 1)):
                    if not cmask[r, c]:
                        continue
                    p = sp.xy_of(r, c)
                    key = (clear[r, c] < SETTINGS["box_wall_m"], round(math.dist(p, rx), 6), r, c)
                    if best is None or key < best[0]:
                        best = (key, p)
            box_assumed = None
            if best is None and guess:                      # 5.2: no corridor cell beside the group: the nearest free cell, ASSUMED
                fr_ = (sp.labels > 0) & ~sp.barrier & ~np.isin(sp.labels, [int(r[1:]) for r, x in sp.regions.items() if x.kind in ("outside", "exterior", "shaft")])
                m_ = cmask if cmask.any() else fr_
                rr_, cc_ = np.nonzero(m_)
                if len(rr_):
                    xs_ = sp.origin[0] + (cc_ + 0.5) * sp.cell; ys_ = sp.origin[1] + (rr_ + 0.5) * sp.cell
                    i_ = int(np.lexsort((cc_, rr_, np.round(np.hypot(xs_ - a_xy[0], ys_ - a_xy[1]), 6)))[0])
                    best = (None, (float(xs_[i_]), float(ys_[i_])))
                    box_assumed = ("ASSUMED (best guess): the nearest confirmed corridor point to the group" if m_ is cmask
                                   else "ASSUMED (best guess): the nearest free point to the group (no confirmed corridor on the floor)")
            sig = _hash([fl.name, dep, sorted(_m(u["xy"], f) for u in g)])
            # a gas no valve box of the legend carries (scavenging) is not isolated at a box: it runs past it and is listed
            past = [g for g in gases if g not in boxable]
            in_box = [g for g in gases if g in boxable]
            exact, larger = lib.valve_boxes_for(in_box) if in_box else ([], [])
            pick = (exact or larger or [None])[0]
            rec = {"key": f"{fl.name}|{sig}", "floor": fl.id, "floor_name": fl.name, "department": dep, "units": [u["id"] for u in g],
                   "rooms": sorted({u["room_label"] for u in g}), "gases": gases, "block": pick["name"] if pick else None,
                   "block_basis": "the box with exactly these gases" if exact else ("the smallest box that holds these gases" if larger else "no box of the legend holds these gases"),
                   "xy": best[1] if best else None, "id": f"V-{fl.id}-{gi + 1}", "accepted": False, "units_without_services": unknown,
                   "box_gases": in_box, "gases_past_box": past}
            if box_assumed:
                rec["assumed_place"] = box_assumed
                items.append({"code": "L-ASSUMED-BOX", "level": "look", "floor": fl.name, "where_m": _m(best[1], f),
                              "rooms": ", ".join(rec["rooms"]), "how": box_assumed,
                              "message": f"{fl.name}, {', '.join(rec['rooms'])}: valve box placed {box_assumed[len('ASSUMED (best guess): '):]} (ASSUMED)."})
            if past and pick is not None:
                items.append({"code": "L-GAS-PAST-BOX", "level": "confirm", "floor": fl.name, "where_m": _m(best[1], f) if best else None,
                              "message": f"{fl.name}, {', '.join(rec['rooms'])}: no valve box of the legend carries {', '.join(past)}; "
                                         "its pipe runs past the box. Confirm how it is isolated."})
            if pick is None or best is None:
                items.append({"code": "L-NO-VALVE-BOX", "level": "fix", "floor": fl.name,
                              "message": f"{fl.name}: no valve box can be proposed for {', '.join(rec['rooms'])} ("
                                         + (("none of their rooms has a door onto a confirmed corridor" if not with_door else "no corridor cell beside their door") if best is None else
                                            ("their units state no services" if not gases else f"no legend box holds {', '.join(in_box)}")) + ")."})
            boxes.append(rec)
        for b in boxes:                                    # 5.1: the engineer's answer after a stop (recovery cards)
            if b["floor"] == fl.id:
                apply_box_place(state, b, answers, cmask, risers[fl.id]["xy"], items)
        if "edit_stage" in links_of((answers.get("corridor_links") or {}).get(fl.name)):
            from . import recovery as RC                   # boxes off the riser's piece of corridor: the edit stage
            g_, ok_, main_ = RC.network(state, fl.id, cmask, risers[fl.id]["xy"])
            for b in boxes:
                if b["floor"] == fl.id and b.get("xy") and not b.get("edit_stage"):
                    c_ = g_.nearest_free(*b["xy"], ok_, max_m=3.0)
                    if c_ is None or not main_[c_]:
                        b["edit_stage"] = True
                        b["place_answer"] = "not on the riser's piece of corridor: connected at the edit stage"
        ask = [b for b in boxes if b["floor"] == fl.id and b["block"] and b["xy"] and va.get(b["key"]) is None]
        for b in boxes:
            if b["floor"] == fl.id and b["block"] and b["xy"] and va.get(b["key"]) == "accept":
                b["accepted"] = True
        if ask:
            why.append(f"{fl.name}: valve boxes not confirmed")
            cards.append(_card("valve_box", fl.id,
                               [{"key": b["key"], "block": b["block"], "block_basis": b["block_basis"], "gases": b["gases"],
                                 "gases_past_box": b["gases_past_box"], "rooms": b["rooms"],
                                 "units": len(b["units"]), "xy_m": _m(b["xy"], f)} for b in ask],
                               {"floor": fl.id, "bbox": [round(v, 3) for v in fl.bbox],    # the confirmed corridors, filled, so a
                            "regions": sorted(conf, key=lambda r: int(r[1:])),               # click lands where it is accepted
                                "marks": [[round(b["xy"][0], 3), round(b["xy"][1], 3), b["id"]] for b in ask]},
                               [{"value": "accept", "text": "place it"}, {"value": "skip", "text": "do not place"}],
                               {b["key"]: "accept" for b in ask},
                               {"answer": "not placed", "note": "the rooms of a box that is not placed are not connected and are listed"},
                               {"floor": fl.name, "boxes": [[b["block"], _m(b["xy"], f)] for b in ask]}, 800))
    grouped = {i for b in boxes if b["accepted"] and not b.get("edit_stage") for i in b["units"]}
    if units and any(u["id"] not in grouped for u in units) and not any(c["kind"] in ("valve_box", "riser", "corridors") for c in cards):
        why.append("some accepted units have no accepted valve box")
    cards.sort(key=lambda c: (CARD_ORDER.index(c["kind"]), -c["impact"], c["floor"] or "", c["id"]))
    # what is settled is routed; a floor still waiting for its corridors, riser or valve boxes keeps its units, unrouted
    # and listed with the reason, and the run says INCOMPLETE (it never waits for every floor to route one)
    for u in units:
        if u["id"] in grouped:
            continue
        fname = u["floor_name"]
        if A[u["floor"]]["confirmed"] is None:
            u["not_routed_reason"] = f"the corridors of {fname} are not confirmed"
        elif u["floor"] not in risers:
            u["not_routed_reason"] = f"no riser is settled on {fname} (a riser is never invented)"
        else:
            u["not_routed_reason"] = "its valve box is not accepted, or none could be proposed"
    for b in boxes:
        if b.get("edit_stage"):
            for uid in b["units"]:
                u = next((u for u in units if u["id"] == uid), None)
                if u is not None:
                    u["not_routed_reason"] = "its valve box is kept where it is drawn: the engineer connects it at the edit stage"
                    u["edit_stage_box"] = True
    for u in units:
        if u.get("edit_stage"):
            u["not_routed_reason"] = "the engineer decides the way into the room at the edit stage"
    # integration 9: no answer is dropped silently: a room door answer whose room's units are all left to the edit stage
    # by their valve box (or that could not be applied) is listed with the reason
    from .recovery import room_key as _rk
    by_room = {}
    for u in units:
        reg = state["spaces"][u["floor"]].regions.get(u["region"])
        if reg is not None:
            by_room.setdefault(_rk(u["floor_name"], reg, f), []).append(u)
    not_applied = {}
    for key, v in sorted((answers.get("room_doors") or {}).items()):
        us = by_room.get(key) or []
        if us and all(u.get("edit_stage_box") for u in us):
            not_applied[key] = "its units' valve box was left to the edit stage (corridor pieces not joined, or the box kept)"
    for key, why in sorted((state.get("_room_doors_skipped") or {}).items()):
        not_applied.setdefault(key, why)
    for key, why in sorted(not_applied.items()):
        v = (answers.get("room_doors") or {}).get(key)
        items.append({"code": "L-ANSWER-NOT-APPLIED", "level": "look", "floor": key.split("|")[0],
                      "message": f"The room door answer for {key} ({'a clicked point' if isinstance(v, dict) else v}) is not used: {why}."})
    for c in cards:
        for s_ in c["subjects"]:
            if s_.get("key") in not_applied:
                s_["not_applied"] = not_applied[s_["key"]]
    ready = bool(grouped) and stop is None
    if stop is not None:                         # the engineer chose not to route this drawing here
        cards, why = [], [stop["reason"]]
    # the engineer's free text on a question he did not answer: the item is "described by the engineer"; nothing is
    # applied from the words, the question keeps its default, and it no longer counts as waiting
    desc = answers.get("descriptions") or {}
    described = []
    for c in cards:
        text = str(desc.get(c["id"]) or "").strip()
        if not text:
            continue
        c["described"] = text
        keys = ", ".join(str(s_["key"]) for s_ in c["subjects"][:3])
        described.append({"card": c["id"], "kind": c["kind"], "subject": keys, "text": text, "signature": c["signature"]})
        items.append({"code": "L-DESCRIBED", "level": "look", "floor": names.get(c["floor"]),
                      "message": f"{c['title']} ({keys}): described by the engineer, not applied automatically: \"{text}\". "
                                 f"Until it is answered: {c['default']['note']}."})
    return {"stop": stop, "described": described, "cards": cards, "rooms": rooms, "units": units, "proposed_units": proposed, "valve_boxes": boxes, "risers": risers,
            "items": items, "ready": ready, "why_not_ready": sorted(set(why)) if not ready else [], "plant": {k: len(v) for k, v in sorted(plant.items())}, "analysis": A,
            "found": found, "kept_handles": sorted(kept_ids),
            "summary": {"cards_by_kind": {k: sum(1 for c in cards if c["kind"] == k) for k in CARD_ORDER if any(c["kind"] == k for c in cards)},
                        "units": len(units), "valve_boxes": sum(1 for b in boxes if b["accepted"])}}


def _visual_blocks(cards, asked, unknown, visual, lib):
    """5.1: the visual reading's identity of a block asked about, shown first on its card with the reason. Its
    corrections are per insert (handle); the card is per block name: the identity most of its inserts received wins,
    ties by name. Only identities the card offers become its first option; the others are shown as text."""
    by_handle = {}
    for fid, v in sorted(visual.items()):
        for b in v.get("block_corrections") or []:
            by_handle.setdefault(b["handle"], b)
    if not by_handle:
        return
    to_value = {"not a medical-gas item": "none", "plant or source equipment": "plant"}
    for c in cards:
        if c["kind"] not in ("legend_block", "unknown_block"):
            continue
        name = c["subjects"][0]["key"]
        rs = (asked if c["kind"] == "legend_block" else unknown).get(name) or []
        got = [by_handle[r["handle"]] for r in rs if r["handle"] in by_handle]
        if not got:
            continue
        from collections import Counter
        votes = Counter(g["is"] for g in got)
        top = sorted(votes.items(), key=lambda kv: (-kv[1], kv[0]))[0][0]
        ev = next(g for g in got if g["is"] == top)
        value = top if top in lib.by_name else to_value.get(top)
        offered = [a for a in c["answers"] if a["value"] == value]
        c["visual"] = {"is": top, "value": value if offered else None, "inserts": votes[top], "of": len(rs), "status": ev["status"],
                       "evidence": ev["evidence"], "by": "visual reading"}
        if offered:
            c["answers"] = offered + [a for a in c["answers"] if a["value"] != value]
            c["answers"][0] = dict(c["answers"][0], suggested_by="visual reading", reason=ev["evidence"])
            if not c["suggestion"]:
                c["suggestion"] = {"by": "visual reading", "answers": {name: value}}


def links_of(v):
    """``legend.corridor_links[floor]`` as a list of answers (integration 9: a list keeps every answer; an older file may
    hold a single "edit_stage")."""
    return list(v) if isinstance(v, list) else ([v] if v else [])


def _poly_area(pts):
    return abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(pts, pts[1:] + pts[:1]))) / 2


def apply_box_place(state, b, answers, cmask, riser_xy, items):
    """``legend.valve_box_places[key]``: "move" (to the nearest point of the corridor network that reaches the riser,
    recomputed here exactly as the card showed it), "keep" (kept where it is; its units are connected by the engineer
    at the edit stage) or a clicked point (moved to the nearest cell of that network within ``point_snap_m``)."""
    from . import recovery as RC
    a = (answers.get("valve_box_places") or {}).get(b["key"])
    if a is None or not b.get("xy"):
        return
    f = state["f"]
    if a == "keep":
        b["edit_stage"] = True
        b["place_answer"] = "kept where it is; connected at the edit stage"
        return
    g, ok, main = RC.network(state, b["floor"], cmask, riser_xy)
    if a == "move":
        p, d = RC.nearest_on(g, main, b["xy"])
        how = "moved to the nearest point of the corridor network that reaches the riser"
    elif isinstance(a, dict) and a.get("point"):
        p, d = RC.nearest_on(g, main, tuple(a["point"]), max_m=RC.SETTINGS["point_snap_m"])
        how = "moved to the point the engineer clicked"
    else:
        return
    if p is None:
        items.append({"code": "L-BOX-PLACE", "level": "fix", "floor": b["floor_name"], "where_m": _m(b["xy"], f),
                      "message": f"{b['floor_name']}: the valve box {b['block']} could not be moved as answered: no cell of the corridor network "
                                 f"that reaches the riser lies within {RC.SETTINGS['point_snap_m']:g} m of the point. Answer again."})
        return
    b["xy"] = p
    b["place_answer"] = how


def apply_room_doors(state, answers, confirmed, names):
    """``legend.room_doors[room key]`` = "s<n>" (the n-th side toward a confirmed corridor that the recovery card offered)
    or a clicked point: an engineer-declared door is opened in the wall there (plan/recovery.py ``open_door``), once per
    state, so the reading finds the opening. "o<n>" (through a neighbour) is applied after the analysis
    (``through_neighbour``); "edit_stage" marks the room's units. Returns {room key: cells opened}."""
    from . import recovery as RC
    rd = answers.get("room_doors") or {}
    orphans = state.setdefault("_room_door_orphans", [])
    orphans.clear()
    if not rd:
        return {}
    f = state["f"]
    done = state.setdefault("_room_doors", {})
    by_name = {v: k for k, v in names.items()}
    out = {}
    for key in sorted(rd):
        v = rd[key]
        fname = key.split("|")[0]
        fid = by_name.get(fname)
        if fid is None or fid not in confirmed:
            state.setdefault("_room_doors_skipped", {})[key] = "the corridors of its floor are not confirmed yet"
            continue
        state.setdefault("_room_doors_skipped", {}).pop(key, None)
        sp = state["spaces"][fid]
        rid = next((r for r, g in sorted(sp.regions.items(), key=lambda kv: int(kv[0][1:])) if RC.room_key(fname, g, f) == key), None)
        if rid is None:
            orphans.append(key)
            continue
        point = None
        kind_, xy_ = RC.parse_pt(v, f) if isinstance(v, str) else (None, None)
        if kind_ in ("d", "s"):                             # integration 9: the place itself (stable between rounds)
            point = xy_
        elif kind_ == "o":
            point = None                                    # through a neighbour: after the analysis (through_neighbour)
        elif isinstance(v, str) and v.startswith("d"):      # older answers: a door at Python's opening n of the floor
            ops = state.setdefault("_openings_before_doors", {}).get(fid)
            if ops is None:
                from ..understand import corridors as CO_
                ops = state["_openings_before_doors"][fid] = CO_.find_openings(state["drawing"], sp, f)
            i = int(v[1:])
            point = tuple(ops[i]["xy"]) if i < len(ops) else None
        elif isinstance(v, str) and v.startswith("s"):
            sd = RC.sides(state, fid, rid, confirmed[fid])
            i = int(v[1:])
            point = sd[i][0] if i < len(sd) else None
        elif isinstance(v, dict) and v.get("point"):
            point = tuple(v["point"])
        if point is None:
            continue
        tag = f"{key}|{_hash(v)}"
        if tag not in done:
            done[tag] = RC.open_door(state, fid, point, rid)
        out[key] = done[tag]
    return out


def through_neighbour(state, A, answers, names):
    """``legend.room_doors[room key]`` = "o<n>": the room is entered through its opening n into a neighbour that has a
    corridor door. The room's access becomes "through neighbour" (its way: the neighbour's corridor doors, the
    neighbour, the opening); from_legend.corridor_masks lets the branch pass there and nowhere else."""
    from . import recovery as RC
    rd = answers.get("room_doors") or {}
    f = state["f"]
    for key, v in sorted(rd.items()):
        if not (isinstance(v, str) and v.startswith("o")):
            continue
        fid = next((k for k, n in names.items() if n == key.split("|")[0]), None)
        if fid is None or fid not in A:
            continue
        sp = state["spaces"][fid]
        rid = next((r for r, g in sorted(sp.regions.items(), key=lambda kv: int(kv[0][1:])) if RC.room_key(names[fid], g, f) == key), None)
        if rid is None or rid not in A[fid]["access"]:
            continue
        ops = A[fid]["openings"]
        kind_, xy_ = RC.parse_pt(v, f)
        if kind_ == "o":                                    # integration 9: the opening at that place, now
            near = [o for o in ops if rid in (o["a"], o["b"]) and math.dist(o["xy"], xy_) * f <= 0.75]
            if not near:
                state.setdefault("_room_doors_skipped", {})[key] = "no opening of the room lies at that place in the current reading"
                continue
            oid = min(near, key=lambda o: (math.dist(o["xy"], xy_), o["id"]))["id"]
        else:
            oid = int(v[1:])
        if oid >= len(ops) or rid not in (ops[oid]["a"], ops[oid]["b"]):
            continue
        nb = ops[oid]["b"] if ops[oid]["a"] == rid else ops[oid]["a"]
        na = A[fid]["access"].get(nb) or {}
        if not na.get("corridor_doors"):
            continue
        acc = A[fid]["access"][rid]
        acc.update(state="through neighbour", corridor_doors=list(na["corridor_doors"]), through={"opening": oid, "neighbour": nb})


def apply_corridor_polygons(state, answers):
    """Engine 5.1, item 2: ``legend.corridor_polygons`` = {floor name: [{"id", "polygon_m": [[x, y], ...] metres,
    "corridor": bool, "by"}]}. Each polygon the engineer confirmed (corridor true) becomes a corridor region of the
    reading (understand/visual.py ``carve_polygons``), once per state: free cells only, no wall opened, shafts kept.
    Returns {floor id: [{"id", "region", "cells", "opened"}]} of the polygons in force."""
    from shapely.geometry import Polygon
    from ..understand import visual as VI
    names = {fl.name: fl.id for fl in state["floors"] if not fl.auxiliary and fl.id in state["spaces"]}
    done = state.setdefault("_corridor_polygons", {})
    out = {}
    refused = state.setdefault("_corridor_polygons_refused", {})
    for fname, lst in sorted((answers.get("corridor_polygons") or {}).items()):
        fid = names.get(fname)
        if fid is None:
            continue
        for d in sorted(lst, key=lambda d: str(d.get("id"))):
            if not d.get("corridor") or not d.get("polygon_m") or len(d["polygon_m"]) < 3:
                continue
            key = f"{fid}|{d['id']}|{_hash(d['polygon_m'])}"
            if key not in done and key not in refused:      # 5.1 review: checked again against the current reading
                why = VI.check_stored(state, fid, Polygon(d["polygon_m"]).buffer(0))
                if why:
                    refused[key] = {"floor": fid, "id": str(d["id"]), "polygon_m": d["polygon_m"], "reason": why}
            if key in refused:
                continue
            if key not in done:
                sp = state["spaces"][fid]
                # shafts keep their cells; a room region the engineer chose to overlap (the card warned) gives its free
                # cells; no wall cell is ever opened (visual.carve_polygons)
                protect = [rid for rid, r in sp.regions.items() if r.kind == "shaft"]
                got = VI.carve_polygons(state, fid, [(str(d["id"]), Polygon(d["polygon_m"]).buffer(0))], protect=protect)
                done[key] = got.get(str(d["id"]))
            if done[key]:
                out.setdefault(fid, []).append(dict(done[key], id=str(d["id"])))
    return out


def clicked_riser(sp, confirmed, point, f):
    """Check a riser point the engineer clicked (drawing units) and move it to the nearest confirmed-corridor cell.

    Returns {"ok": True, "xy", "basis", "moved_m"} or {"ok": False, "reason"}. Refused: outside the floor's grid or its
    building outline (envelope and rooms not outside, inner walls filled, outer wall within ``riser_click_wall_m``); on a wall or structure cell, or on a cell of no room inside the envelope (the core
    of a wall drawn with two lines); no confirmed-corridor cell within ``riser_click_snap_m``. Ties: the nearest cell,
    then the lowest row, then the lowest column (deterministic)."""
    from scipy import ndimage
    x, y = float(point[0]), float(point[1])
    r, c = sp.cell_of(x, y)
    if not (0 <= r < sp.shape[0] and 0 <= c < sp.shape[1]):
        return {"ok": False, "reason": "outside the building outline of this floor"}
    # the building outline: the envelope and every room that is not outside, holes (inner walls) filled, grown by
    # ``riser_click_wall_m`` so that a click on the outer wall reads as a wall, not as outside
    outside = [int(k[1:]) for k, g in sp.regions.items() if g.kind in SKIP_KINDS[:2]]
    occ = sp.inside | ((sp.labels > 0) & ~np.isin(sp.labels, outside))
    grow = max(1, int(round(SETTINGS["riser_click_wall_m"] / (sp.cell * f))))
    building = ndimage.binary_dilation(ndimage.binary_fill_holes(occ), iterations=grow)
    if not bool(building[r, c]):
        return {"ok": False, "reason": "outside the building outline of this floor"}
    if bool(sp.barrier[r, c]) or bool(sp.structure[r, c]) or int(sp.labels[r, c]) == 0:
        return {"ok": False, "reason": "inside a wall (click in the shaft or the corridor beside it)"}
    tol = SETTINGS["riser_click_snap_m"]
    cmask = CO.corridor_mask(sp, confirmed or [])
    n = int(tol / (sp.cell * f)) + 1
    r0, r1, c0, c1 = max(0, r - n), min(sp.shape[0], r + n + 1), max(0, c - n), min(sp.shape[1], c + n + 1)
    rr, cc = np.nonzero(cmask[r0:r1, c0:c1])
    if len(rr):
        rr = rr + r0; cc = cc + c0
        cx = sp.origin[0] + (cc + 0.5) * sp.cell; cy = sp.origin[1] + (rr + 0.5) * sp.cell
        d = np.round(np.hypot(cx - x, cy - y) * f, 6)
        i = int(np.lexsort((cc, rr, d))[0])
        if d[i] <= tol:
            xy = (float(cx[i]), float(cy[i]))
            moved = float(d[i])
            basis = (f"clicked by the engineer at ({x * f:.2f}, {y * f:.2f}) m" +
                     (f", snapped {moved:.2f} m to the nearest corridor cell" if moved > sp.cell * f else ", in the corridor"))
            return {"ok": True, "xy": xy, "basis": basis, "moved_m": round(moved, 3)}
    return {"ok": False, "reason": f"no confirmed corridor within {tol:g} m of the point (provisional tolerance)"}


def recommended(cards, answers=None):
    """A copy of ``answers`` with every card answered as the engine suggests (cards without a suggestion stay open).
    For tests and reports: these are not the engineer's answers and every output of such a run says so."""
    out = json.loads(json.dumps(answers or {}))
    for c in cards:
        sug = (c.get("suggestion") or {}).get("answers")
        if not sug:
            continue
        w = c["writes"]
        if c["kind"] == "corridors":
            lst = out.setdefault(w, [])
            for s in c["subjects"]:
                if s.get("declared"):                      # 5.1: a corridor polygon of the visual reading
                    pl = out.setdefault("corridor_polygons", {}).setdefault(s["floor_name"], [])
                    pl[:] = [x for x in pl if x["id"] != s["declared"]]
                    pl.append({"id": s["declared"], "polygon_m": s["polygon_m"], "corridor": sug.get(s["key"]) == "corridor", "by": "visual reading"})
                    continue
                lst[:] = [x for x in lst if not (x["floor"] == s["floor"] and x["region"] == s["region"])]
                lst.append({"floor": s["floor"], "region": s["region"], "signature": s["signature"], "corridor": sug.get(s["key"]) == "corridor"})
        elif c["kind"] == "riser":
            for k, v in sug.items():
                opt = next(a for a in c["answers"] if a["value"] == v)
                out.setdefault(w, {})[k] = dict({"xy_m": opt["xy_m"], "basis": opt["text"]}, **({"assumed": True} if opt.get("assumed") else {}))
        elif c["kind"] == "sheet_frame":
            continue
        else:
            out.setdefault(w, {}).update(sug)
    return out
