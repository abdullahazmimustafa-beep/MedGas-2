"""Engineering Domain Model and the Engineering Demand Registry.

Interface: ``build_registry(drawing, f, floors, spaces, classes, programme, cfg) -> Registry``.

Domain distinctions (mission 7.3):
- ``PhysicalPosition``: one place where one patient is treated (bed, operating table, incubator, couch).
  It may have several graphical representations (a bed block, a headwall block, a pendant): they are kept as
  ``representations`` with their entity ids. Two symbols are merged into one position only when they are in the
  same room region AND the service symbol is at the bed's head end (within ``HEAD_REACH_M`` of the head-end
  point) AND nothing but wall separates them; distance alone never merges.
- ``Demand``: one required medical gas connection point for one position (or one room, where the counting basis
  is the room, e.g. one LDR unit per room). Its ``gases`` come from the department programme.

Statuses (never silently dropped):
  confirmed_required  symbol role confirmed (vocabulary, accepted agent/engineer decision) + clinical department
                      from a verified room region + approved gas programme for that department
  proposed            any one of: role from geometry only, room by line of sight, department or programme
                      not approved
  ambiguous           role confirmed but department unknown, or two departments in sight; B1: also a confirmed
                      patient role in a room whose name no vocabulary reads, or in a space read as circulation from
                      its shape alone (both unanswered)
  excluded            role confirmed, but placed in a non-clinical/circulation/prohibited region
                      (e.g. a parked stretcher); kept with its reason
  unresolved          role unknown / visual-only detection without vector support

Counting basis per formula is recorded on each demand (``counting_basis``): 'position' for beds/couches/cots,
'theatre' for operating tables (n = theatres the gas enters), 'room' for LDR.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field, asdict

import numpy as np

from .classify import PATIENT_ROLES, SERVICE_ROLES
from .rooms import associate, department_of_text

HEAD_REACH_M = 1.2        # a service symbol within this of a bed's head-end point represents that bed (assumption)
WALL_SEARCH_M = 1.0       # the head end is the short end with a barrier within this distance (assumption)
CONNECTION_SETBACK_M = 0.15


@dataclass
class Demand:
    id: str
    floor: str
    floor_name: str
    position_type: str
    representations: list          # [{"entity": id, "family": ..., "role": ..., "handle": ...}]
    xy: tuple                      # connection point (drawing units), at the head wall
    xy_basis: str
    region: str | None
    room_label: str | None
    containment: str
    department: str | None
    department_basis: str
    gases: list
    gases_basis: str
    counting_basis: str
    status: str
    reasons: list = field(default_factory=list)
    rule: str = ""
    needs_engineer: bool = False
    circuit: str | None = None
    zone: str | None = None
    confirmed_by: str = "rules"    # v2.1: rules | engineer | agent  (who made a confirmed_required demand confirmed)


def _head_end(space, b, f):
    """(head point, foot point, basis): the short end nearer a barrier (wall)."""
    cx, cy, L, S, ang = b.obb
    a = math.radians(ang)
    ux, uy = math.cos(a), math.sin(a)
    ends = [(cx + ux * L / 2, cy + uy * L / 2, (ux, uy)), (cx - ux * L / 2, cy - uy * L / 2, (-ux, -uy))]
    best = None
    for ex, ey, (dx, dy) in ends:
        dist = None
        steps = int(WALL_SEARCH_M / f / space.cell) + 1
        for k in range(steps + 1):
            px, py = ex + dx * k * space.cell, ey + dy * k * space.cell
            r, c = space.cell_of(px, py)
            # 3x3 window: an end lying exactly on a wall line may fall one cell either side of the rasterised line
            win = space.barrier[max(0, r - 1):r + 2, max(0, c - 1):c + 2]
            if win.size and win.any():
                dist = k * space.cell * f
                break
        if dist is not None and (best is None or dist < best[0]):
            best = (dist, (ex, ey), (dx, dy))
    if best is None:
        return (ends[0][0], ends[0][1]), "no wall within reach of either short end: head end unknown, end chosen by orientation"
    d_m, (ex, ey), (dx, dy) = best
    # walk from the wall face back into the room until the first free, room-labelled cell, then set back
    wx, wy = ex + dx * d_m / f, ey + dy * d_m / f
    for k in range(int(1.5 / f / space.cell)):
        px, py = wx - dx * k * space.cell, wy - dy * k * space.cell
        r, c = space.cell_of(px, py)
        if 0 <= r < space.shape[0] and 0 <= c < space.shape[1] and not space.barrier[r, c] and space.labels[r, c]:
            wx, wy = px - dx * CONNECTION_SETBACK_M / f, py - dy * CONNECTION_SETBACK_M / f
            break
    return (wx, wy), f"head end = short end {d_m:.2f} m from a wall; point {CONNECTION_SETBACK_M} m off the wall face"


def build_registry(d, f, floors, spaces, classes, programme, *, approved_programme=False):
    by_family_role = {fam: c for fam, c in classes.items()}
    demands = []
    k = 0
    floor_of = {}
    for fl in floors:
        for b in d.blocks:
            x, y = b.centre
            if fl.bbox[0] <= x <= fl.bbox[2] and fl.bbox[1] <= y <= fl.bbox[3]:
                floor_of.setdefault(b.id, fl)
    # Top-most classified instance only: a nested part of an already-classified block is not a second symbol.
    by_id = {b.id: b for b in d.blocks}

    def classified_ancestor(b):
        p = b.parent
        while p:
            pc = classes.get(by_id[p].family)
            if pc and pc.role and pc.status in ("confirmed", "candidate_geometry", "candidate_agent", "conflict"):
                return True
            p = by_id[p].parent
        return False

    patients, services = [], []
    for b in d.blocks:
        c = by_family_role.get(b.family)
        if not c or not c.role or c.status == "rejected" or b.id not in floor_of or classified_ancestor(b):
            continue
        if c.role in PATIENT_ROLES:
            patients.append((b, c))
        elif c.role in SERVICE_ROLES:
            services.append((b, c))
    used_services = set()
    rooms_for_ldr = {}
    for b, c in sorted(patients, key=lambda t: (floor_of[t[0].id].order, t[0].x, t[0].y)):
        fl = floor_of[b.id]; sp = spaces[fl.id]
        head, head_basis = _head_end(sp, b, f)
        reg, contain, label = associate(sp, head[0], head[1], f)
        if reg is None or contain == "unresolved":
            reg2, contain2, label2 = associate(sp, *b.centre, f)
            if contain2 != "unresolved":
                reg, contain, label = reg2, contain2, label2
        reps = [{"entity": b.id, "family": b.family, "role": c.role, "handle": b.handle, "basis": c.basis}]
        xy, xy_basis = head, head_basis
        # merge a service symbol only at the head end, same region, line of sight
        for sb, sc in services:
            if sb.id in used_services or floor_of[sb.id] is not fl:
                continue
            dd = math.dist(sb.centre, head) * f
            if dd <= HEAD_REACH_M and sp.region_at(*sb.centre) is sp.region_at(*head):
                reps.append({"entity": sb.id, "family": sb.family, "role": sc.role, "handle": sb.handle, "basis": sc.basis})
                used_services.add(sb.id)
                xy, xy_basis = sb.centre, f"service symbol {sb.id} at the head end ({dd:.2f} m): its centre is the connection point"
                break
        demands.append(_make(k := k + 1, fl, c.role, reps, xy, xy_basis, reg, label, contain, programme, approved_programme,
                             role_status=c.status))
    for sb, sc in services:
        if sb.id in used_services:
            continue
        fl = floor_of[sb.id]; sp = spaces[fl.id]
        reg, contain, label = associate(sp, *sb.centre, f)
        reps = [{"entity": sb.id, "family": sb.family, "role": sc.role, "handle": sb.handle, "basis": sc.basis}]
        demands.append(_make(k := k + 1, fl, sc.role, reps, sb.centre, "service symbol centre (no bed drawn at it)",
                             reg, label, contain, programme, approved_programme, role_status=sc.status))
    # Clinical rooms in which no patient symbol is drawn (typical: operating theatres drawn without a table,
    # bed rooms drawn empty). The demand is not assumed absent: one room-level demand is proposed at the room
    # centre and flagged for the engineer (counting basis 'room').
    occupied = {(x.floor, x.region) for x in demands}
    for fl in floors:
        sp = spaces[fl.id]
        for reg in sorted(sp.regions.values(), key=lambda r: (r.centroid[0], r.centroid[1])):
            if reg.kind != "clinical" or (fl.id, reg.id) in occupied or reg.area_m2 < 6.0:
                continue
            label = reg.labels[0][1] if reg.labels else f"[{reg.department} (answered)]"
            role = "operating_table" if reg.department == "theatre" else "room_without_symbol"
            dm = _make(k := k + 1, fl, role, [], reg.centroid, "room centre: no patient symbol drawn in this room",
                       reg, label, "verified_region", programme, approved_programme, role_status="inferred_from_room")
            dm.reasons.insert(0, f"clinical room '{label}' ({reg.area_m2} m2) has no patient symbol: one room-level position proposed")
            dm.counting_basis = "room"
            demands.append(dm)
    # counting basis: one LDR unit per room (Q5)
    for dm in demands:
        if dm.department == "ldr":
            dm.counting_basis = "room"
            key = (dm.floor, dm.region)
            if key in rooms_for_ldr:
                dm.reasons.append(f"second LDR position in room {dm.region}: counted once per room (Q5)")
                dm.counting_basis = "room (duplicate, not counted)"
            rooms_for_ldr.setdefault(key, dm.id)
        elif dm.position_type == "operating_table" or dm.department == "theatre":
            dm.counting_basis = "theatre"
    return demands


def _make(k, fl, role, reps, xy, xy_basis, reg, label, contain, programme, approved_programme, role_status):
    dept, word = department_of_text(label or "") if label else (None, None)
    reasons = []
    rkind = reg.kind if reg else None
    answered = reg is not None and str(reg.department_basis).startswith("answers: region override")
    if answered:                                   # the engineer's (or agent's) answer for this region outranks its label
        dept, word = reg.department, f"answered region ({reg.department_basis.rsplit('(', 1)[-1].rstrip(')')})" if reg.department else None
    if dept is None and role == "operating_table":
        dept, word = "theatre", "operating table symbol"
    if dept is None and role == "infant_cot_or_incubator":
        reasons.append("incubator/cot without a department label: newborn or NICU needs the room name")
    gases = list(programme.get(dept, [])) if dept else []
    status = "confirmed_required"
    if role_status != "confirmed":
        status = "proposed"; reasons.append(f"symbol role is {role_status}, not confirmed")
    if contain == "line_of_sight":
        status = "proposed" if status == "confirmed_required" else status
        reasons.append("room label associated by line of sight, not by a closed room boundary")
    from . import rooms as _RM
    # B1: two readings are not evidence enough to drop a patient position whose role is confirmed (vocabulary,
    # engineer or agent): a room name no vocabulary reads, and a corridor-like shape with no circulation text. Such a
    # position stays open and the engineer is asked (spec 6.1 item 2); an answered region is never reopened, and a
    # position of an unconfirmed role keeps the outcome it had before.
    confirmed_patient = role_status == "confirmed" and role in PATIENT_ROLES and bool(reps)
    has_note = lambda prefix: any(str(n).startswith(prefix) for n in (reg.notes if reg is not None else []))
    unread = confirmed_patient and not answered and rkind == "non_clinical" and has_note(_RM.NAME_NOT_RECOGNISED)
    by_shape = confirmed_patient and not answered and rkind == "circulation" and has_note(_RM.CIRC_BY_SHAPE)
    if dept is None and unread:
        status = "ambiguous"
        reasons.append(f"room name not recognised ('{label or '-'}'): no vocabulary reads it and neither the engineer "
                       "nor the agent decided it; the engineer is asked what the room is")
    elif dept is None and by_shape:
        status = "ambiguous"
        reasons.append(f"{_RM.BEDDED_NOT_CIRCULATION} the space was read as circulation from its shape alone (no "
                       "circulation text); a confirmed patient position stands in it, so the engineer is asked what it is")
    elif dept is None:
        if rkind in ("circulation", "non_clinical", "prohibited", "source_room", "shaft") or (answered and rkind == "exterior"):
            status = "excluded"
            reasons.append(f"position stands in a {rkind} space ('{label or '-'}'): no clinical demand assumed; engineer may override")
        else:
            status = "ambiguous" if role_status == "confirmed" else "unresolved"
            reasons.append("no clinical department could be established for this position")
    if dept and not approved_programme:
        if status == "confirmed_required":
            status = "proposed"
        reasons.append("department gas programme is the package default, not yet approved by the engineer")
    by = "rules"
    if answered and dept:
        by = "agent" if "(agent)" in reg.department_basis else "engineer"
    src = _RM.LABEL_SOURCE.get(_RM._norm(label)) if (label and word and str(word).startswith("decision for label")) else None
    if src:
        by = src[0]
        if src[0] == "agent" and src[1] != "high" and status == "confirmed_required":
            status = "proposed"
            reasons.append(f"department from the agent ({src[1]} confidence), not confirmed")
    if any(str(r.get("basis", "")).startswith("agent") for r in reps):
        by = "engineer" if by == "engineer" else "agent"
    if any(str(r.get("basis", "")).startswith("engineer") for r in reps) and by == "rules":
        by = "engineer"
    return Demand(id=f"D{k:04d}", floor=fl.id, floor_name=fl.name, position_type=role, representations=reps, xy=tuple(xy),
                  xy_basis=xy_basis, region=reg.id if reg else None, room_label=label, containment=contain,
                  department=dept, department_basis=f"room text '{word}'" if word else "",
                  gases=gases, gases_basis=("approved programme" if approved_programme else "default programme from approved flow formulas") if gases else "",
                  counting_basis="position", status=status, reasons=reasons,
                  rule="HTM 02-01 department programme via approved_rules.json", needs_engineer=status != "confirmed_required",
                  confirmed_by=by if status == "confirmed_required" else "")


def default_programme():
    """Department -> gases, derived from the approved flow formulas (a gas with a formula is supplied).
    CO2 is left out unless a project adds it (it exists only where the project has laparoscopy)."""
    from ..legacy.medgas import approved
    rules = approved.approved_rules()["flow"]
    out = {}
    for dept, gases in rules.items():
        out[dept] = sorted(g for g, v in gases.items() if isinstance(v, dict) and g != "CO2")
    return out


def registry_json(demands):
    return [asdict(x) for x in demands]


def summary(demands):
    from collections import Counter
    s = {"total": len(demands),
         "by_status": dict(Counter(x.status for x in demands)),
         "by_floor": dict(Counter(x.floor_name for x in demands)),
         "by_type": dict(Counter(x.position_type for x in demands)),
         "by_department": dict(Counter(x.department or "unknown" for x in demands)),
         "by_gas": {}}
    for x in demands:
        if x.status in ("confirmed_required", "proposed"):
            for g in x.gases:
                s["by_gas"][g] = s["by_gas"].get(g, 0) + 1
    return s
