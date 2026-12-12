"""Plan from the equipment the engineer marked (v3.0).

Builds the same plan the router, calculator and exporter consume, without guessing any position:
zones = the engineer's AVSU groups; risers = his riser marks per floor (no mark, no riser: P-RISER-<floor>);
source = his plant items (none: P-SOURCE, provisional source at the lowest riser). Each terminal gets a
connection point on its block's centre line and an approach point in front of it (learned rule: the drop
reaches the unit perpendicular to its wall, from the room side, about 0.6 m long).
"""
from __future__ import annotations

import math
from collections import Counter, defaultdict

import numpy as np

from ..equipment import vocab
from ..understand.demand import Demand
from ..understand.rooms import department_of_text

# a department written in the unit's name comes first (a "NICU column" is NICU); then the unit type (a pendant or
# column is a theatre unit, a bridge a resuscitation unit); then the room's name. Where the type and the room's name
# disagree the type stands and the conflict is shown: on the engineer's own drawing, columns fed with surgical air
# stand in a region whose only department text is NICU (v3.1).
DEPARTMENT_IN_NAME = [(r"NICU|INCUBAT", "nicu"), (r"\bICU\b|CCU", "critical"), (r"LDR", "ldr")]
DEPARTMENT_OF_TYPE = [(r"PENDANT|COLUMN", "theatre"), (r"BRIDGE|TRAUMA|RESUS", "emergency")]
# v3.2: the shape of the equipment and the function of the room are two facts. A pendant or column says "theatre"
# on its own only when it carries a gas that is used in theatres and not at a bed (anaesthetic gas, its scavenging,
# surgical air, CO2). A column with bed gases only, standing in a room that names another department, is that
# department's unit (a ceiling column in an ICU). A unit whose gases are not known keeps the v3.1 reading.
THEATRE_ONLY_GASES = {"N2O", "AGSS", "SA7", "CO2"}


def _space_cell(sp, xy):
    c = int((xy[0] - sp.origin[0]) // sp.cell); r = int((xy[1] - sp.origin[1]) // sp.cell)
    return (r, c) if 0 <= r < sp.labels.shape[0] and 0 <= c < sp.labels.shape[1] else None


def _clearance(sp, cache):
    if id(sp) not in cache:
        from scipy import ndimage
        blocked = sp.barrier | sp.structure | ~sp.inside
        cache[id(sp)] = ndimage.distance_transform_edt(~blocked) * sp.cell
    return cache[id(sp)]


def approach(t, sp, f, cache, drop_m=0.6, free_unit_m=1.0):
    """(connection xy, approach xy, basis). The unit's long axis comes from its oriented box; the approach point
    lies drop_m in front of the unit, on the side with more clearance (the room side). A unit standing free of
    any wall (a ceiling pendant) is fed from above: approach = connection."""
    cx, cy = t.xy
    if t.obb:
        _, _, L, S, ang = t.obb
        a = math.radians(ang)
        u = (math.cos(a), math.sin(a)) if L >= S else (-math.sin(a), math.cos(a))
    else:
        w, h = t.bbox[2] - t.bbox[0], t.bbox[3] - t.bbox[1]
        u = (1.0, 0.0) if w >= h else (0.0, 1.0)
    n = (-u[1], u[0])
    D = _clearance(sp, cache)
    rc = _space_cell(sp, (cx, cy))
    if rc is not None and D[rc] * f > free_unit_m:
        return (cx, cy), (cx, cy), "free-standing unit: fed from above"
    d = drop_m / f
    best = None
    for s in (1, -1):
        p = (cx + s * n[0] * d, cy + s * n[1] * d)
        c = _space_cell(sp, p)
        clr = float(D[c]) if c is not None else -1.0
        if best is None or clr > best[0]:
            best = (clr, p)
    if best[0] <= 0:
        return (cx, cy), (cx, cy), "no free side in front of the unit"
    # snap the approach to the routing grid in RoutingGrid units later; the drop stays perpendicular
    return (cx, cy), best[1], f"drop {drop_m:.2f} m perpendicular to the unit, room side"


def department_of(t, sp):
    import re
    for rx, dep in DEPARTMENT_IN_NAME:
        if re.search(rx, t.name or "", re.I):
            return dep, f"unit name '{t.name}'"
    room = None
    rc = _space_cell(sp, t.xy) if sp is not None else None
    if rc is not None:
        rid = int(sp.labels[rc])
        reg = sp.regions.get(f"R{rid}")
        for _, text in (reg.labels if reg else []):
            dep, w = department_of_text(text)
            if dep:
                room = (dep, text)
                break
    for rx, dep in DEPARTMENT_OF_TYPE:
        if re.search(rx, t.name or "", re.I):
            if room is None:
                return dep, f"unit type '{t.name}' (room not named)"
            if room[0] == dep:
                return dep, f"unit type '{t.name}', room text agrees ('{room[1]}')"
            gases = getattr(t, "gases", None)
            if dep == "theatre" and gases and not (set(gases) & THEATRE_ONLY_GASES):
                return room[0], (f"room text '{room[1]}'; unit type '{t.name}' carries bed gases only "
                                 f"({'/'.join(gases)}), so the room's department stands")
            return dep, f"unit type '{t.name}'; CONFLICT: room text says {room[0]} ('{room[1]}')"
    if room:
        return room[0], f"room text '{room[1]}'"
    return "ward", "default: bed-head unit, room not named"


def nothing_routable(plan, eq):
    """Reason to stop when no AVSU group can be routed (otherwise the checks would pass with nothing drawn)."""
    if plan["zones"]:
        floors = sorted({str(z.get("floor")) for z in plan["zones"]})
        if not any(f in eq.risers for f in floors):          # v3.3: groups exist but no floor has a riser mark
            return (f"No riser is marked on any of the {len(floors)} floor(s) that hold AVSU groups, so nothing can be routed "
                    "(a riser is never invented). Mark the riser on every floor it serves: one small circle per gas "
                    "(radius 0.15 m or less) on that gas's layer, in a row (docs/INPUT_CONVENTIONS.md).")
        return None
    from collections import Counter
    kinds = Counter(i["kind"] for i in eq.issues)
    return ("No AVSU group can be routed: the drawing needs terminal-unit and AVSU blocks on gas layers and one closed "
            "polyline per AVSU group on layer MG-ZONE (docs/INPUT_CONVENTIONS.md). Found "
            f"{len(eq.terminals)} terminals, {len(eq.avsus)} AVSUs, {len(eq.zones)} groups; issues {dict(kinds)}; "
            f"not read: {dict(eq.ignored)}.")


def gases_not_in_box(zone_gases, avsu_gases, avsu_basis):
    """v3.3: gases the group's units need that the valve box does not list among its valves. Only a box whose gases
    were read from its own labels can show this; a count taken from a name proves nothing."""
    if avsu_basis != "block labels" or not avsu_gases:
        return []
    return [g for g in zone_gases if g not in avsu_gases]


def review_flags(gas_basis, dep_basis, appr_basis):
    """(needs_engineer, reasons): values the package filled in by default are shown as needing his check."""
    reasons = []
    if str(gas_basis).startswith("default"):
        reasons.append(f"gases by default ({gas_basis})")
    if str(dep_basis).startswith("default"):
        reasons.append(f"department by default ({dep_basis})")
    if appr_basis.startswith("no free side"):
        reasons.append("no free side in front of the unit: pipe ends at the unit centre")
    return bool(reasons), reasons


def terminal_kind(t):
    """Map only documented delivery types. A bridge or column has no implicit drop allowance."""
    import re
    kind = getattr(t, "unit_type", None)
    if kind:
        return {"bed_head": "bedhead", "wall_trunk": "wall_outlet", "pendant": "pendant"}.get(kind)
    words = re.sub(r"[_-]", " ", t.name or "")
    labels = (("bedhead", r"\b(?:BHU|BED *HEAD|HEAD *WALL)\b"),
              ("wall_outlet", r"\bWALL *(?:TRUNK(?:ING)?|OUTLET)\b"),
              ("pendant", r"\bPENDANT\b"))
    hits = [k for k, pattern in labels if re.search(pattern, words, re.I)]
    return hits[0] if len(hits) == 1 else None


def plan_from_equipment(state, eq, project, drop_m=0.6, pendant_rule=None):
    """(plan, demands). Same keys as the v2.1 planner so routing, calculation, export and checks are unchanged.
    ``pendant_rule``: (rule id, params) of the engineer's theatre pendant table (rules.pendants), or None."""
    from ..rules.pendants import pendant_gases
    pend = {"applied": 0, "flagged": 0, "dropped": 0}
    f = state["f"]; spaces = state["spaces"]
    floors = [fl for fl in state["floors"] if not fl.auxiliary]
    fl_by = {fl.id: fl for fl in floors}
    level = {fl.id: (getattr(fl, "level_index", None) if getattr(fl, "level_index", None) is not None else 10**6, i) for i, fl in enumerate(floors)}
    cache = {}
    demands = []
    t_by = {t.id: t for t in eq.terminals}
    zones = []; unresolved = []
    for lab, z in sorted(eq.zones.items()):
        if not z["avsu"] or not z["terminals"]:
            continue
        av = next(a for a in eq.avsus if a.id == z["avsu"])
        ts = [t_by[i] for i in z["terminals"] if t_by[i].floor == av.floor]
        for i in z["terminals"]:
            if t_by[i].floor != av.floor:
                unresolved.append({"id": f"P-ZONEFLOOR-{i}", "decision": "terminal on another floor than its AVSU", "proposal": f"this terminal of group {lab} is not routed"})
        if not ts or av.floor not in spaces:
            continue
        sp = spaces[av.floor]
        rooms = defaultdict(list); deps = Counter()
        for t in ts:
            conn, appr, basis = approach(t, sp, f, cache, drop_m=drop_m)
            dep, dbasis = department_of(t, sp)
            if getattr(t, "department", None):          # 5.0: a legend unit carries the department of its room kind
                dep, dbasis = t.department, t.department_basis
            rc = _space_cell(sp, t.xy)
            rid = f"R{int(sp.labels[rc])}" if rc is not None and sp.labels[rc] > 0 else None
            reg = sp.regions.get(rid) if rid else None
            outlets = None; extra = []
            if pendant_rule and dep == "theatre":
                got = pendant_gases(pendant_rule[1], t.name, " ".join(x for _, x in (reg.labels if reg else [])))
                if got:
                    gases, outlets, pbasis, review = got
                    pend["applied"] += 1
                    if (str(t.gas_basis).startswith("name") or "+name" in str(t.gas_basis) or str(t.gas_basis).startswith("engineer rule")
                            or str(t.gas_basis) == "block labels"):      # v3.3: labels inside the block are written gases too
                        if set(gases) != set(t.gases):     # gases written on the block itself stay; the difference is shown
                            extra.append(f"block name gives {','.join(t.gases)}; rule {pendant_rule[0]} ({pbasis}) gives {','.join(gases)}")
                            pend["flagged"] += 1
                        outlets = {g: n for g, n in outlets.items() if g in t.gases}
                    else:
                        have = set((eq.risers.get(av.floor) or {}).get("gases") or [])
                        # a gas the unit already had is never taken away on the strength of the riser reading (which
                        # can be incomplete); only a gas the table ADDS needs its riser on this floor
                        missing = [g for g in gases if g not in t.gases and have and g not in have]
                        if missing:
                            pend["dropped"] += len(missing)
                            unresolved.append({"id": f"P-PENDANTGAS-{t.id}", "decision": "gas of a theatre pendant without a riser",
                                               "proposal": f"rule {pendant_rule[0]} ({pbasis}) gives {','.join(missing)}, but no riser of "
                                                           f"that gas is marked on this floor: not routed (mark the riser, or name the theatre's speciality)"})
                        t.gases = [g for g in vocab.GAS_ORDER if (g in gases and g not in missing)]
                        outlets = {g: n for g, n in outlets.items() if g not in missing}
                        t.gas_basis = f"rule {pendant_rule[0]}: {pbasis}"
                        if review:
                            extra.append("pendant role (surgeon / anaesthetist) not written in the block name: both pendants' gases given")
                            pend["flagged"] += 1
                        if dbasis.startswith("unit type") and "room text agrees" not in dbasis:
                            extra.append(f"theatre taken from the unit type ({dbasis.split('; ')[-1] if 'CONFLICT' in dbasis else 'room not named'}): "
                                         "confirm that this pendant stands in an operating theatre")
                            pend["flagged"] += 1
            d = Demand(id=t.id, floor=av.floor, floor_name=fl_by[av.floor].name, position_type="terminal_unit",
                       representations=[{"entity": t.id, "family": t.name, "role": "terminal", "handle": t.id}],
                       xy=conn, xy_basis="marked unit, on its centre line", region=rid,
                       room_label=(reg.labels[0][1] if reg and reg.labels else None), containment="marked by the engineer",
                       department=dep, department_basis=dbasis, gases=list(t.gases), gases_basis=t.gas_basis,
                       counting_basis="unit", status="confirmed_required", rule="engineer marking", zone=lab,
                       confirmed_by="engineer")
            d.unit_kind = terminal_kind(t)
            d.approach = appr; d.approach_basis = basis
            d.needs_engineer, d.reasons = review_flags(t.gas_basis, dbasis, basis)
            if t.assumed:                       # engine 4.1: a slip settled by a general rule; listed as I-ASSUMED
                d.needs_engineer = True; d.reasons = list(d.reasons) + [f"assumed ({t.assumed['rule']}): {t.assumed['detail']}"]
            d.outlets = outlets if outlets is not None else getattr(t, "outlets", None)
            if extra:
                d.needs_engineer = True; d.reasons = list(d.reasons) + extra
            demands.append(d)
            rooms[rid or f"noregion-{t.id}"].append(t.id); deps[dep] += 1
        if len(deps) > 1:
            unresolved.append({"id": f"P-ZONEDEPT-{lab}", "decision": "group mixes departments",
                               "proposal": f"departments {dict(deps)}: flows use '{deps.most_common(1)[0][0]}' for the whole group; the engineer confirms"})
        zones.append({"id": lab, "floor": av.floor, "floor_name": fl_by[av.floor].name, "department": deps.most_common(1)[0][0],
                      "demands": [t.id for t in ts], "avsu_xy": av.xy, "avsu_basis": f"marked AVSU '{av.name}'",
                      "avsu_name": av.name, "avsu_gases": av.gases,
                      "rooms": [{"region": k, "demands": v} for k, v in sorted(rooms.items())],
                      "gases": [g for g in vocab.GAS_ORDER if any(g in t.gases for t in ts)]})
        gap = gases_not_in_box(zones[-1]["gases"], av.gases, av.gas_basis)
        if gap:
            zones[-1]["gases_past_box"] = gap
            unresolved.append({"id": f"P-AVSUGAS-{lab}", "decision": "group gas not listed by its valve box",
                               "proposal": f"the units of the group need {', '.join(gap)}, but valve box '{av.name}' lists only "
                                           f"{', '.join(av.gases)}: the pipe is drawn past the box; the engineer confirms how this gas is isolated"})
    served = sorted({z["floor"] for z in zones}, key=lambda k: level[k])
    # source
    if eq.sources:
        s0 = eq.sources[0]
        source = {"floor": s0["floor"], "xy": s0["xy"], "basis": "marked plant: " + ", ".join(s0["names"][:6])}
    else:
        low = min(eq.risers, key=lambda k: level[k]) if eq.risers else (served[0] if served else None)
        source = {"floor": low, "xy": eq.risers[low]["xy"] if low in eq.risers else None,
                  "provisional": True, "scope": "riser_reference",
                  "basis": "PROVISIONAL: no verified plant connection; reference at the riser foot (plant-to-riser loss not included)"}
        unresolved.append({"id": "P-SOURCE", "decision": "source location", "proposal": source["basis"]})
    risers = {}
    for fid in sorted(set(served) | ({source["floor"]} if source["floor"] else set()), key=lambda k: level[k]):
        if fid in eq.risers:
            risers[fid] = {"xy": eq.risers[fid]["xy"], "basis": eq.risers[fid]["basis"],
                           "by_gas": {g: list(p) for g, p in (eq.risers[fid].get("by_gas") or {}).items()}}
        elif fid == source["floor"] and source["xy"]:
            risers[fid] = {"xy": source["xy"], "basis": "no riser mark on the source floor: riser assumed at the plant"}
            if len(eq.risers) > 0:
                unresolved.append({"id": f"P-RISER-{fid}", "decision": "riser on the plant floor",
                                   "proposal": "no riser mark on the plant floor: the riser is assumed at the plant, so the plant-to-shaft "
                                               "main on that floor is not drawn and its length is not in the pressure loss"})
        else:
            unresolved.append({"id": f"P-RISER-{fid}", "decision": "riser on this floor", "proposal": "no riser mark: this floor is not routed (no riser is invented)"})
    gases = [g for g in vocab.GAS_ORDER if any(g in z["gases"] for z in zones)]
    circuits = {g: [{"id": f"{g}-1", "zones": [z["id"] for z in zones if g in z["gases"]], "basis": "one circuit per gas (default)"}] for g in gases}
    ref = source["floor"] if source["floor"] in eq.risers else (min(eq.risers, key=lambda k: level[k]) if eq.risers else None)
    align = {fid: {"dx": (eq.risers[ref]["xy"][0] - r["xy"][0]) if ref else None, "dy": (eq.risers[ref]["xy"][1] - r["xy"][1]) if ref else None,
                   "column_votes": None} for fid, r in eq.risers.items()}
    for i in eq.issues:
        unresolved.append({"id": f"E-{i['kind'].upper()}-{i['id']}", "decision": i["kind"], "proposal": i["detail"]})
    from ..understand.rooms import shaft_label_items
    unresolved += shaft_label_items(spaces, state["f"])                    # engine 4.0: shaft labels overruled by size and evidence
    plan = {"version": "architect-3.3", "mode": "equipment", "pendant_table": dict(pend, rule=pendant_rule[0] if pendant_rule else None),
            "hospital_beds": project.get("hospital_beds"), "alignment": {k: "marked riser" for k in eq.risers},
            "source": source, "floor_alignment": align, "risers": risers, "zones": zones, "circuits": circuits,
            "served_floors": served, "not_planned": [i["id"] for i in eq.issues if i["kind"] in ("no_zone", "zone_overlap")],
            "unresolved": unresolved, "assumed_terminals": [dict(a, xy=list(a["xy"])) for a in eq.assumed], "hierarchy": ["source", "riser", "backbone", "zone (AVSU)", "room branch", "terminal"]}
    return plan, demands
