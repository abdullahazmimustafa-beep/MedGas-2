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

CODES = ("I-OUTLETS", "I-ENVELOPE", "I-PRESSURE", "I-ANSWERS", "I-ORPHAN")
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
        if nc:
            mid = nc[0].get("_mid")
            items.append(item("I-PRESSURE", f"{gas}-NC", "fix",
                              f"{gas}: pressure drop not calculated for {len(nc)} section(s) ({', '.join(str(r['id']) for r in nc[:8])}"
                              f"{', ...' if len(nc) > 8 else ''}): the pressure table has no value at their flow and diameter. "
                              "The gas's total is unknown (not zero); reduce the flow per branch or split the network.",
                              title="pressure drop not calculated", gas=gas, floor=(mid[0] if mid else nc[0].get("floor")),
                              where_m=_m(mid[1], f) if mid else None))
            continue
        total = wp.get("total")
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
def _states(V, registry):
    final = {x["demand"]: x.get("final") for x in V.get("demands", []) if x.get("demand")}
    out = []
    for d in sorted(registry, key=lambda d: str(d["id"])):
        fin, st = final.get(d["id"]), d.get("status")
        if fin and fin != AWAITING:
            state = ("settled" if st == "confirmed_required" else "assumed") if fin == CONNECTED else "failed"
            basis = fin if fin != CONNECTED or st == "confirmed_required" else f"connected; position {st}"
        elif st == "excluded":
            state, basis = "settled", "not an outlet (excluded)"
        else:
            state, basis = "unknown", f"not planned ({st})"
        out.append({"id": d["id"], "floor": d.get("floor"), "state": state, "basis": basis})
    counts = {k: sum(1 for x in out if x["state"] == k) for k in STATES}
    return out, counts


def check_run(V, P, N, C, registry, floors, f, orphans=None):
    """{"items", "not_routed" (with where_m), "positions" (id, floor, state, basis), "state_counts"}. ``orphans``: the
    answers the reading could not apply (understanding.json answers.orphans), listed as I-ORPHAN items."""
    reg = {d["id"]: d for d in registry or []}
    nr = not_routed(V, N, P)
    items = _outlets(V, nr, reg, f) + _envelope(V, floors, f) + _pressure(C, reg, f) + orphan_items(orphans)
    positions, counts = _states(V, registry or [])
    return {"items": items, "not_routed": nr, "positions": positions, "state_counts": counts}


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
