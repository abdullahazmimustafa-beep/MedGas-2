"""engine 4.0 (task M): the run is never silently wrong.

    check = check_run(V, P, N, C, registry, floors, f)      # at the end of every draw run (pipeline), after validation
    items = check_answers(cards, answers)                   # on the questions stage

A pure function of the run's own outputs (validation, plan, network, calculation, demand registry); it re-routes and
re-sizes nothing. Every breach of an invariant becomes one item for the engineer:

    {"id", "question", "note",                          the fields every for_engineer item has (app unchanged)
     "code", "level": "fix" | "confirm", "gas", "floor", "where_m": [x, y] in metres or None, "message"}

  I-OUTLETS   routed + listed not routed == planned; every outlet not routed has an id, floor, position (m) and reason
  I-ENVELOPE  no pipe point outside the building envelope: the validator's own segment test ("outside the building
              envelope", "outside every floor", "outside the floor raster"); one item per connected run of offending
              segments of one gas
  I-PRESSURE  every gas with a pressure calculation meets its limit, or one item names the gas, the worst terminal and
              the drop against the limit; sections with no table value ("not calculated") are one item per gas
  I-ANSWERS   no question card asks about a subject the engineer or the agent already answered (answers-file signature)
  I-STOPPED   (fix wave) a floor whose planned outlets are all not routed names its cause: the router's failure for the
              floor, the region the riser or the source stands in when no pipe may pass it, or the most frequent
              reasons; one item per floor, marked at the riser
  I-POSITIONS (fix wave, Task 7t F1) positions left open (state unknown: awaiting the engineer) are listed, one item per
              floor, and each is marked on the output drawing
  I-WALLS     (fix wave, Task 7t F2) wall crossings the independent verifier finds needing the engineer's authorisation
              (G7 UNVERIFIED) or breaking the penetration policy (G7 FAIL): one item per floor and status, one marker per
              crossing
  I-ENVELOPE  also (fix wave, Task 7t F3) pipe the independent verifier cannot prove inside the building (G1 UNVERIFIED;
              and G1 FAIL when the validator found none): one item per floor and status, one marker per run of segments
  I-ASSUMED   (engine 4.1, task Z) terminals of a marked drawing that a general rule settled (equipment/read.py: assigned
              to the nearest group, or read from a non-gas layer by the gases their block declares): one confirm item per
              floor and rule, one grey marker per terminal on MG-CHECK-ASSUMED
  I-ORPHAN    (final review I2) every answer that no longer matches the drawing (its region moved, was renamed or is
              gone) is listed, with the place it was given for: it was not applied

Every position of the registry also gets a state: settled (confirmed and, when planned, correctly connected; or
decided not to be an outlet), assumed (connected, but the position itself was proposed by the program), unknown
(open: awaiting the engineer), failed (planned and not correctly connected). The counts always carry all four keys,
so an unknown count is never confused with a missing zero.

Order is deterministic: items by code (the order above), then gas, floor, position and id.
"""
from __future__ import annotations

import math

CODES = ("I-STOPPED", "I-OUTLETS", "I-POSITIONS", "I-ENVELOPE", "I-WALLS", "I-PRESSURE", "I-ANSWERS", "I-ASSUMED", "I-ORPHAN")
BLOCKED_KINDS = ("shaft", "prohibited", "outside", "exterior")     # region kinds no pipe may pass (plan/grid.py)
LIST_IDS = 20                                                       # ids written out in one aggregated item
ENVELOPE = ("outside the building envelope", "outside every floor", "outside the floor raster")
STATES = ("settled", "assumed", "unknown", "failed")
AWAITING = "awaiting engineering clarification"
CONNECTED = "correctly connected"


def _m(xy, f):
    return [round(float(xy[0]) * f, 2), round(float(xy[1]) * f, 2)] if xy is not None else None


def item(code, key, level, message, *, title, gas=None, floor=None, where_m=None):
    return {"id": f"{code}-{key}", "question": title, "note": message, "code": code, "level": level, "gas": gas,
            "floor": floor, "where_m": where_m, "message": message}


def not_routed(V, N, P=None):
    """B1: every planned outlet that the independent check does not find correctly connected, with its floor and
    reason. The reason is, in this order: the router's failure for that outlet; the router's failure for the whole
    floor (e.g. no riser on a floor that could not be aligned); the check's own finding (unconnected, or a path
    crossing a constraint). Positions never planned (awaiting the engineer) are not outlets and are not listed.
    Ordered by demand id. Before B1 only the router's per-outlet failures were listed, so an outlet routed but found
    invalid by the check, or one on a floor without a riser, was counted as not routed and yet missing from the list."""
    failure, floor_failure, floor_of = {}, {}, {}
    for z in (P or {}).get("zones", []):
        for d_ in z.get("demands", []):
            floor_of.setdefault(d_, z.get("floor"))
    for fid in sorted(N.floors):
        for e in N.floors[fid].get("edges", []):
            if e.get("demand"):
                floor_of.setdefault(e["demand"], fid)
        for x in N.floors[fid]["failures"]:
            if x.get("demand"):
                failure.setdefault(x["demand"], (x.get("floor") or fid, x.get("reason")))
            else:
                floor_failure.setdefault(fid, f"{x.get('what') or 'floor'}: {x.get('reason')}")
    final = {x["demand"]: x for x in V.get("demands", []) if x.get("demand")}
    ids = {d_ for d_, x in final.items() if x.get("final") not in (CONNECTED, AWAITING)}
    ids |= {d_ for d_ in failure if (final.get(d_) or {}).get("final") != CONNECTED}
    out = []
    for d_ in ids:
        x = final.get(d_) or {}
        fl, why = failure.get(d_, (floor_of.get(d_), None))
        why = why or floor_failure.get(fl) or f"{x.get('final')}: {x.get('detail') or 'no detail'}"
        out.append({"id": d_, "floor": fl, "reason": why})
    return sorted(out, key=lambda x: str(x["id"]))


# ---- I-OUTLETS -----------------------------------------------------------------------------------------------------
def _outlets(V, nr, reg, f):
    items = []
    s = V.get("summary") or {}
    routed, _, planned = str(s.get("connection_rate", "0/0")).partition("/")
    routed, planned = int(routed or 0), int(planned or 0)
    if routed + len(nr) != planned:
        items.append(item("I-OUTLETS", "COUNT", "fix",
                          f"routed {routed} + listed not routed {len(nr)} = {routed + len(nr)}, but {planned} outlets were "
                          f"planned: {abs(planned - routed - len(nr))} outlet(s) are not accounted for. Compare the Demand sheet "
                          "(final status) with the drawing before using the result.",
                          title="outlets not accounted for"))
    for x in nr:
        x["where_m"] = _m((reg.get(x["id"]) or {}).get("xy"), f)
        missing = [k for k, v in (("floor", x.get("floor")), ("position", x.get("where_m")), ("reason", x.get("reason"))) if not v]
        if missing:
            items.append(item("I-OUTLETS", x["id"], "fix",
                              f"outlet {x['id']} is not routed and its {', '.join(missing)} is unknown: find it on the "
                              "Demand sheet and connect it by hand.", title="outlet not routed, incompletely described",
                              floor=x.get("floor"), where_m=x.get("where_m")))
    return items


# ---- I-ENVELOPE ----------------------------------------------------------------------------------------------------
def _floor_at(xy_m, floors, f):
    x, y = xy_m[0] / f, xy_m[1] / f
    for fl in floors:
        b = fl["bbox"]
        if b[0] <= x <= b[2] and b[1] <= y <= b[3]:
            return fl["id"]
    return None


def _envelope(V, floors, f):
    segs = {}
    for v in V.get("violations") or []:
        if v.get("violation") in ENVELOPE:
            a, b = tuple(v["from_m"]), tuple(v["to_m"])
            segs.setdefault(v["gas"], set()).add((min(a, b), max(a, b), v["violation"]))
    items, listed = [], 0
    for gas in sorted(segs):
        S = sorted(segs[gas])
        listed += len(S)
        parent = list(range(len(S)))

        def root(i):
            while parent[i] != i:
                parent[i] = parent[parent[i]]
                i = parent[i]
            return i
        at = {}
        for i, (a, b, _) in enumerate(S):
            for p in (a, b):
                if p in at:
                    parent[root(i)] = root(at[p])
                else:
                    at[p] = i
        runs = {}
        for i in range(len(S)):
            runs.setdefault(root(i), []).append(S[i])
        found = []
        for run in runs.values():
            longest = max(run, key=lambda s: (math.dist(s[0], s[1]), [-c for c in s[0]]))
            mid = [round((longest[0][0] + longest[1][0]) / 2, 2), round((longest[0][1] + longest[1][1]) / 2, 2)]
            found.append((mid, run))
        for k, (mid, run) in enumerate(sorted(found, key=lambda t: (t[0], len(t[1]))), 1):
            L = sum(math.dist(a, b) for a, b, _ in run)
            why = sorted({w for _, _, w in run})
            items.append(item("I-ENVELOPE", f"{gas}-{k}", "fix",
                              f"{gas} pipe: {L:.2f} m in {len(run)} segment(s) {' / '.join(why)} near ({mid[0]}, {mid[1]}) m. "
                              "Redraw this part inside the building (MG-ROUTE) and recalculate, or confirm the wall line.",
                              title="pipe outside the building", gas=gas, floor=_floor_at(mid, floors, f), where_m=mid))
    total = sum(int(n) for k, n in ((V.get("summary") or {}).get("violations_by_type") or {}).items() if k in ENVELOPE)
    if total > listed:
        items.append(item("I-ENVELOPE", "MORE", "fix",
                          f"{total - listed} further segment(s) outside the building were found but not listed (validation.json "
                          "keeps the first 500 violations): check the whole drawing.", title="more pipe outside the building"))
    return items


# ---- I-PRESSURE ----------------------------------------------------------------------------------------------------
def _pressure(C, reg, f):
    items = []
    for gas in sorted((C or {}).get("gases") or {}):
        gv = C["gases"][gas]
        if not gv.get("pressure"):
            continue
        nc = sorted((r for r in gv.get("rows") or [] if r.get("drop") is None), key=lambda r: str(r["id"]))
        wp = gv.get("worst_path") or {}
        lim, unit = gv.get("limit"), gv.get("unit") or ""
        if gv.get("pressure_state") == "incomplete":
            reasons = list(gv.get("not_judged_because") or [])
            why = ", ".join(map(str, reasons)) or "incomplete sizing inputs or supply scope"
            items.append(item("I-PRESSURE", f"{gas}-NC", "fix",
                              f"{gas}: pressure assessment incomplete ({why}). Check the affected inputs before approval.",
                              title="pressure assessment incomplete", gas=gas))
            failed = [t for t in gv.get("terminals", []) if t.get("within_limit") is False]
            if not failed:
                continue
            wp = max(failed, key=lambda t: t.get("total_exact") or t.get("total") or 0)
            nc = []
        if nc:
            mid = nc[0].get("_mid")
            items.append(item("I-PRESSURE", f"{gas}-NC", "fix",
                              f"{gas}: pressure drop not calculated for {len(nc)} section(s) ({', '.join(str(r['id']) for r in nc[:8])}"
                              f"{', ...' if len(nc) > 8 else ''}): the pressure table has no value at their flow and diameter. "
                              "The gas's total is unknown (not zero); reduce the flow per branch or split the network.",
                              title="pressure drop not calculated", gas=gas, floor=(mid[0] if mid else nc[0].get("floor")),
                              where_m=_m(mid[1], f) if mid else None))
            continue
        total = wp.get("total_exact", wp.get("total"))
        if total is None or lim is None:
            items.append(item("I-PRESSURE", f"{gas}-NC", "fix",
                              f"{gas}: pressure drop not calculated (worst path total {total}, limit {lim} {unit}).",
                              title="pressure drop not calculated", gas=gas))
            continue
        if total > lim + 1e-9:
            d = reg.get(wp.get("demand")) or {}
            fails = gv.get("sizing_failures") or []
            # the sizing's own claim is not taken on trust: name the sections of the worst path that are still below
            # the largest diameter this gas uses anywhere (read from the calculation, nothing is re-sized here)
            byid = {r["id"]: r for r in gv.get("rows") or []}
            top = max((r.get("diameter_mm") or 0 for r in byid.values()), default=0)
            small = [byid[i] for i in wp.get("rows") or [] if i in byid and (byid[i].get("diameter_mm") or 0) < top]
            grow = (f" Sections of this path still below {top} mm: " + ", ".join(f"{r['id']} ({r.get('diameter_mm')} mm)" for r in small[:12])
                    + (", ..." if len(small) > 12 else "") + ".") if small else ""
            items.append(item("I-PRESSURE", gas, "fix",
                              f"{gas}: worst terminal {wp.get('demand')} has a pressure drop of {total:g} {unit} over the limit of "
                              f"{lim:g} {unit}" + (f" ({'; '.join(fails)})" if fails else "") + "." + grow +
                              " Shorten or split the path, or enlarge sections on it, and recalculate.",
                              title="pressure drop over the limit", gas=gas, floor=d.get("floor"), where_m=_m(d.get("xy"), f)))
    return items


# ---- states --------------------------------------------------------------------------------------------------------
def _states(V, registry, assumed=None):
    final = {x["demand"]: x.get("final") for x in V.get("demands", []) if x.get("demand")}
    assumed = assumed or {}
    out = []
    for d in sorted(registry, key=lambda d: str(d["id"])):
        fin, st = final.get(d["id"]), d.get("status")
        if fin and fin != AWAITING:
            mine = st == "confirmed_required" and d["id"] not in assumed
            state = ("settled" if mine else "assumed") if fin == CONNECTED else "failed"
            basis = (fin if fin != CONNECTED or mine else
                     f"connected; {assumed[d['id']]}" if d["id"] in assumed else f"connected; position {st}")
        elif st == "excluded":
            state, basis = "settled", "not an outlet (excluded)"
        else:
            state, basis = "unknown", f"not planned ({st})"
        out.append({"id": d["id"], "floor": d.get("floor"), "state": state, "basis": basis})
    counts = {k: sum(1 for x in out if x["state"] == k) for k in STATES}
    return out, counts


def check_run(V, P, N, C, registry, floors, f, orphans=None, IV=None, spaces=None):
    """{"items", "not_routed" (with where_m), "positions" (id, floor, state, basis), "state_counts", "markers"}.
    ``orphans``: the answers the reading could not apply (understanding.json answers.orphans), listed as I-ORPHAN items.
    ``IV``: the independent verification (its G7 and G1 items). ``spaces``: the floors' regions (to name the region a
    stopped floor's riser stands in). "markers" are the places of the aggregated items, one per position, crossing or
    run of pipe: {"code", "id", "floor", "where_m", "level"}; the output drawing marks each (export/dxf_out.py): level
    "fix" on MG-CHECK with the items that need action, level "confirm" on a muted layer of its kind."""
    reg = {d["id"]: d for d in registry or []}
    nr = not_routed(V, N, P)
    A = (P or {}).get("assumed_terminals") or []
    positions, counts = _states(V, registry or [], {a["id"]: f"assumed ({a['rule']})" for a in A if a.get("read", True)})
    as_items, as_marks = assumed_items(A, f)
    open_items, open_marks = _open_positions(positions, reg, f)
    wall_items, wall_marks = _walls(IV, f)
    env = _envelope(V, floors, f)
    iv_items, iv_marks = _verifier_envelope(IV, f, validator_found=bool(env))
    items = (_stopped(V, P, N, nr, reg, spaces, f) + _outlets(V, nr, reg, f) + open_items + env + iv_items + wall_items
             + _pressure(C, reg, f) + as_items + orphan_items(orphans))
    return {"items": items, "not_routed": nr, "positions": positions, "state_counts": counts,
            "markers": open_marks + iv_marks + wall_marks + as_marks}


# ---- I-STOPPED (fix wave) -------------------------------------------------------------------------------------------
def _stopped(V, P, N, nr, reg, spaces, f):
    """One item per floor whose planned outlets are all not routed, naming the cause the run itself recorded."""
    floor_of = {}
    for z in (P or {}).get("zones", []):
        for d_ in z.get("demands", []):
            floor_of.setdefault(d_, z.get("floor"))
    planned = {}
    for d_, fl in floor_of.items():
        planned[fl] = planned.get(fl, 0) + 1
    routed = {}
    for x in V.get("demands") or []:
        if x.get("final") == CONNECTED and x.get("demand") in floor_of:
            fl = floor_of[x["demand"]]
            routed[fl] = routed.get(fl, 0) + 1
    items = []
    for fl in sorted((k for k in planned if k is not None), key=str):
        if routed.get(fl, 0) or not planned[fl]:
            continue
        causes, where = [], None
        fn = (getattr(N, "floors", None) or {}).get(fl) or {}
        for x in fn.get("failures") or []:
            if not x.get("demand"):
                causes.append(f"{x.get('what') or 'floor'}: {x.get('reason')}")
        sp = (spaces or {}).get(fl)
        pts = []
        r = ((P or {}).get("risers") or {}).get(fl)
        if r and r.get("xy") is not None:
            pts.append(("riser", r["xy"]))
        src = (P or {}).get("source") or {}
        if src.get("floor") == fl and src.get("xy") is not None:
            pts.append(("source", src["xy"]))
        for what, xy in pts:
            reg_ = sp.region_at(float(xy[0]), float(xy[1])) if sp is not None else None
            if reg_ is not None and reg_.kind in BLOCKED_KINDS:
                labs = ", ".join(repr(t) for _, t in (reg_.labels or [])[:6])
                causes.append(f"no route from the {what}: it stands in region {reg_.id}, read as {reg_.kind} "
                              f"({float(reg_.area_m2):.0f} m2{', labels ' + labs if labs else ''}), where no pipe may pass")
                where = where or _m(xy, f)
        if not causes:
            why = {}
            for x in nr:
                if x.get("floor") == fl:
                    why[str(x.get("reason") or "no reason given")] = why.get(str(x.get("reason") or "no reason given"), 0) + 1
            causes = [f"{n} x {w}" for w, n in sorted(why.items(), key=lambda t: (-t[1], t[0]))[:3]] or ["no reason was recorded"]
        if where is None and pts:
            where = _m(pts[0][1], f)
        items.append(item("I-STOPPED", fl, "fix",
                          f"floor {fl}: none of its {planned[fl]} planned outlet(s) is routed. Cause: {'; '.join(causes)}. "
                          "Answer the region's kind (questions) or correct the drawing, then run again.",
                          title="nothing routed on this floor", floor=fl, where_m=where))
    return items


# ---- I-POSITIONS (fix wave, Task 7t F1) -----------------------------------------------------------------------------
def _ids(ids):
    ids = list(ids)
    return ", ".join(ids[:LIST_IDS]) + (f", ... ({len(ids) - LIST_IDS} more)" if len(ids) > LIST_IDS else "")


def _open_positions(positions, reg, f):
    by = {}
    for x in positions:
        if x["state"] == "unknown":
            by.setdefault(x.get("floor"), []).append(x)
    items, marks = [], []
    for fl in sorted(by, key=lambda k: (k is None, str(k))):
        xs = sorted(by[fl], key=lambda x: str(x["id"]))
        items.append(item("I-POSITIONS", fl, "confirm",
                          f"{len(xs)} position(s) on floor {fl} left open, awaiting the engineer: {_ids(x['id'] for x in xs)}. "
                          "They are not planned, routed or calculated; each is marked OPEN on layer MG-CHECK-OPEN. Answer their cards (room kind, symbol role) and run "
                          "again, or confirm they need no outlet.",
                          title="positions left open", floor=fl))
        for x in xs:
            w = _m((reg.get(x["id"]) or {}).get("xy"), f)
            if w:
                marks.append({"code": "I-POSITIONS", "id": x["id"], "floor": fl, "where_m": w, "level": "confirm"})
    return items, marks


# ---- I-WALLS (fix wave, Task 7t F2) ---------------------------------------------------------------------------------
def _walls(IV, f):
    rows = [x for x in ((IV or {}).get("items") or {}).get("G7_wall_crossing") or [] if x.get("status") in ("UNVERIFIED", "FAIL")]
    by = {}
    for x in rows:
        by.setdefault((x.get("floor"), x["status"]), []).append(x)
    items, marks = [], []
    for (fl, st) in sorted(by, key=lambda k: (k[0] is None, str(k[0]), k[1] != "UNVERIFIED")):
        xs = sorted(by[(fl, st)], key=lambda x: (list(x.get("xy") or []), x.get("gases") or []))
        gases = sorted({g for x in xs for g in x.get("gases") or []})
        whys = sorted({str(x.get("why") or "") for x in xs} - {""})
        what = "need the engineer's authorisation" if st == "UNVERIFIED" else "break the penetration policy"
        items.append(item("I-WALLS", f"{fl}-{st}", "confirm" if st == "UNVERIFIED" else "fix",
                          f"{len(xs)} wall crossing(s) on floor {fl} {what} (gases {', '.join(gases) or 'unknown'}): "
                          f"{'; '.join(whys) or 'no reason given'}. Each is marked WALL on layer "
                          f"{'MG-CHECK-WALL' if st == 'UNVERIFIED' else 'MG-CHECK'} of the output drawing: authorise it "
                          "or reroute the pipe (MG-ROUTE) and recalculate.",
                          title="wall crossings to authorise" if st == "UNVERIFIED" else "wall crossings against the policy",
                          gas=", ".join(gases) or None, floor=fl))
        for k, x in enumerate(xs, 1):
            if x.get("xy") is not None:
                marks.append({"code": "I-WALLS", "id": f"{fl}-{st}-{k}", "floor": fl, "where_m": _m(x["xy"], f),
                              "level": "confirm" if st == "UNVERIFIED" else "fix"})
    return items, marks


# ---- I-ENVELOPE from the independent verifier (fix wave, Task 7t F3) ------------------------------------------------
def _runs_of(segs):
    """Connected runs of segments ((a, b) pairs of points): lists of segments, in a deterministic order."""
    S = sorted(segs)
    parent = list(range(len(S)))

    def root(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    at = {}
    for i, (a, b) in enumerate(S):
        for p in (a, b):
            if p in at:
                parent[root(i)] = root(at[p])
            else:
                at[p] = i
    runs = {}
    for i in range(len(S)):
        runs.setdefault(root(i), []).append(S[i])
    return sorted(runs.values())


def _verifier_envelope(IV, f, validator_found):
    keep = ("UNVERIFIED",) if validator_found else ("UNVERIFIED", "FAIL")
    rows = [x for x in ((IV or {}).get("items") or {}).get("G1_exterior") or [] if x.get("status") in keep]
    by = {}
    for x in rows:
        by.setdefault((x.get("floor"), x["status"]), []).append(x)
    items, marks = [], []
    for (fl, st) in sorted(by, key=lambda k: (k[0] is None, str(k[0]), k[1] != "UNVERIFIED")):
        xs = by[(fl, st)]
        gases = sorted({str(x.get("gas")) for x in xs})
        L = sum(float(x.get("len_m") or 0) for x in xs)
        whys = sorted({str(x.get("why") or "") for x in xs} - {""})
        segs = {}
        for x in xs:
            a, b = tuple(map(float, x["seg"][0])), tuple(map(float, x["seg"][1]))
            segs.setdefault(str(x.get("gas")), set()).add((min(a, b), max(a, b)))
        n_runs = 0
        for gas in sorted(segs):
            for run in _runs_of(segs[gas]):
                n_runs += 1
                a, b = max(run, key=lambda s: (math.dist(s[0], s[1]), [-c for c in s[0]]))
                marks.append({"code": "I-ENVELOPE", "id": f"{fl}-{st}-{n_runs}", "floor": fl,
                              "where_m": _m(((a[0] + b[0]) / 2, (a[1] + b[1]) / 2), f),
                              "level": "confirm" if st == "UNVERIFIED" else "fix"})
        items.append(item("I-ENVELOPE", f"VERIFY-{fl}-{st}", "confirm" if st == "UNVERIFIED" else "fix",
                          f"{L:.1f} m of {', '.join(gases)} pipe on floor {fl} in {len(xs)} segment(s), {n_runs} run(s), "
                          f"{'cannot be proved inside the building' if st == 'UNVERIFIED' else 'is outside the building'} "
                          f"(independent verification): {'; '.join(whys) or 'no reason given'}. Each run is marked ENVELOPE "
                          f"on layer {'MG-CHECK-ENVELOPE' if st == 'UNVERIFIED' else 'MG-CHECK'} of the output drawing: " + ("confirm it is inside, or close the floor's outline and run again."
                                                       if st == "UNVERIFIED" else "redraw it inside the building (MG-ROUTE) "
                                                       "and recalculate, or confirm the wall line."),
                          title="pipe not proved inside the building" if st == "UNVERIFIED" else "pipe outside the building",
                          gas=", ".join(gases), floor=fl))
    return items, marks


# ---- I-ANSWERS -----------------------------------------------------------------------------------------------------
def check_answers(cards, answers):
    """One item per card subject that the answers file already answers: a symbol family, a room label (normalised),
    or a region whose signature matches an answered one (floor name, label, centroid within answers.ORPHAN_M). Such a
    card means the answer did not take effect (for example the room changed since it was answered)."""
    if not answers or not cards:
        return []
    from ..answers import ORPHAN_M, label_key
    from ..understand.rooms import _norm
    symbols = answers.get("symbols") or {}
    labels = {_norm(k): v for k, v in (answers.get("labels") or {}).items()}
    regions = [(r, r.get("kind") if "kind" in r else ("corridor" if r.get("pass") else "prohibited"))
               for r in (answers.get("regions") or []) + (answers.get("crossing") or [])]

    def region_answer(sig):
        for r, kind in regions:
            s = r.get("signature") or {}
            c, d = s.get("centroid_m") or [None, None], sig.get("centroid_m") or [None, None]
            if (s.get("floor_name") == sig.get("floor_name") and label_key(s.get("label", "")) == label_key(sig.get("label", ""))
                    and None not in c and None not in d and math.hypot(c[0] - d[0], c[1] - d[1]) <= ORPHAN_M):
                return r.get("by", "engineer"), kind
        return None
    items = []
    for c in cards:
        for s in c.get("subjects") or []:
            hit, where = None, None
            if c["kind"] == "symbol_role" and s.get("family") in symbols:
                hit = ("engineer", symbols[s["family"]])
            elif c["kind"] == "room_kind_label" and s.get("key") in labels:
                hit = ("engineer", labels[s["key"]])
            elif s.get("signature"):
                hit = region_answer(s["signature"])
                where = [round(float(v), 2) for v in s["signature"].get("centroid_m")] if hit else None
            if hit:
                items.append(item("I-ANSWERS", f"{c['id']}-{s.get('key')}", "confirm",
                                  f"card {c['id']} ({c['kind']}) asks again about {s.get('label') or s.get('key')}, already answered "
                                  f"'{hit[1]}' by the {hit[0]}: the answer did not take effect (the room may have changed since). "
                                  "Answer it again or check the drawing.",
                                  title="question already answered", floor=c.get("floor") or s.get("floor"), where_m=where))
    return sorted(items, key=lambda i: i["id"])


# ---- I-ASSUMED (engine 4.1, task Z) --------------------------------------------------------------------------------
ASSUMED_RULES = (
    ("nearest_zone", False, "ZONE", "assigned to the nearest zone",
     "Each was outside every MG-ZONE polygon but close to one group only (zone_snap_m), in a room of that group or with no wall "
     "read between (the item of each unit says which, or that you accepted it); it is drawn and calculated in that group. Confirm the group, or redraw the polygon around the unit and run again.",
     "ASSUMED {id}"),
    ("non_gas_layer", False, "LAYER", "read from a non-gas layer by their block gases",
     "Each block stands inside a group on a layer that is not a gas layer; its own name, attributes or labels declare its gases, "
     "so it is drawn and calculated with them. Confirm, or move the blocks to a gas layer.", "ASSUMED {id}"),
    ("nearest_zone", True, "XZONE", "left out: outside their zone (you declined assigning them to the nearest zone)",
     "They are not drawn or calculated. Restore the proposal on the check screen to include them, or ring them and run again.",
     "EXCLUDED {id}"),
    ("non_gas_layer", True, "XLAYER", "left out: on a non-gas layer (you declined reading them by their block gases)",
     "They are not drawn or calculated. Restore the proposal on the check screen to include them, or move them to a gas layer.",
     "EXCLUDED {id}"),
    ("nearest_zone", "proposed", "PZONE", "proposed for the nearest zone: walls were not read near them",
     "Each is outside every MG-ZONE polygon, close to one group only, but walls were not read near it, so distance alone "
     "decides nothing: it is left out (not drawn, not calculated) until you accept the proposal on the check screen.",
     "PROPOSED {id}"),
    ("duplicate_symbol", "proposed", "PDUP", "proposed as duplicate symbols: walls were not read near them",
     "Each is an off-layer unit symbol within duplicate_symbol_m of a marked unit, but walls were not read near it, so the same "
     "room is not shown. It is not read; accept the proposal, or move it to a gas layer if it is a second unit.", "PROPOSED {id}"),
    ("duplicate_symbol", False, "DUP", "ignored as duplicate symbols beside a marked unit of the same room",
     "Each is an off-layer unit symbol within duplicate_symbol_m of a unit marked on a gas layer: it is not a second outlet. "
     "If it is a real second unit, move it to a gas layer.", "DUPLICATE {id}"),
    ("service_block", False, "TAG", "not read: blocks that list gases but are not terminal units (room tags, schedules?)",
     "Their attributes name gases, but neither their names nor their definitions show a terminal unit, so they are not outlets. "
     "Look at them; if one is an outlet, mark it on a gas layer.", "NOT READ {id}"),
)


def assumed_items(assumed, f):
    """(items, markers): one confirm-level item per floor and kind for the elements a general rule settled
    (plan["assumed_terminals"], from equipment/read.py): read and assumed, left out by the engineer's decision, ignored as
    duplicate symbols, or not read as blocks that only list services; one marker per element (layer MG-CHECK-ASSUMED).
    The same list feeds the drawing check (app runner), so both show the same groups."""
    items, marks = [], []
    floors = sorted({a.get("floor") for a in assumed or []}, key=lambda k: (k is None, str(k)))
    for fl in floors:
        for rule, state, tag, what, how, mark in ASSUMED_RULES:
            kind = lambda a: "proposed" if a.get("proposed") else bool(a.get("declined"))
            xs = sorted((a for a in assumed if a.get("floor") == fl and a.get("rule") == rule and kind(a) == state),
                        key=lambda a: str(a["id"]))
            if not xs:
                continue
            groups = sorted({str(a.get("zone")) for a in xs})
            items.append(item("I-ASSUMED", f"{tag}-{fl}", "confirm",
                              f"{len(xs)} terminal(s) on floor {fl} {what} (groups {', '.join(groups[:12])}"
                              f"{', ...' if len(groups) > 12 else ''}): {_ids(str(a['id']) for a in xs)}. {how} "
                              f"Each is marked {mark.split()[0]} on layer MG-CHECK-ASSUMED (grey); the list is under Marked places.",
                              title=f"terminals {what}", floor=fl))
            for a in xs:
                w = _m(a.get("xy"), f)
                if w:
                    marks.append({"code": "I-ASSUMED", "id": str(a["id"]), "floor": fl, "where_m": w, "level": "confirm",
                                  "rule": rule, "detail": a.get("detail"), "text": mark.format(id=a["id"])})
    return items, marks


# ---- I-ORPHAN (final review I2) -------------------------------------------------------------------------------------
def orphan_items(orphans):
    """One item per answer the engine did not apply because its region no longer matches the drawing
    (answers.apply_region_overrides): floor, region, place (the answered centroid, metres) and the answer itself. It is
    local, so it is marked on the output drawing; the question it answered is asked again on the next questions run."""
    items = []
    for o in sorted(orphans or [], key=lambda o: (str(o.get("floor")), len(str(o.get("region"))), str(o.get("region")))):
        lab = f" '{o['label']}'" if o.get("label") else ""
        items.append(item("I-ORPHAN", f"{o.get('floor')}-{o.get('region')}", "confirm",
                          f"answer no longer matches the drawing: region {o.get('region')}{lab} on floor {o.get('floor')} was "
                          f"answered '{o.get('answer')}' by the {o.get('by', 'engineer')}, but {o.get('why')}. The answer was not "
                          "applied; answer the room again on the questions page.",
                          title="answer no longer matches the drawing", floor=o.get("floor"), where_m=o.get("where_m")))
    return items
