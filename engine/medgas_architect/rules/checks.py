"""Checks of the engineer's active rules on the routed network (the same centre lines the exporter draws)."""
from __future__ import annotations

import math
import re

import numpy as np


def _samples(net, step):
    for fid, fn in net.floors.items():
        for e in fn["edges"]:
            if e["level"] == "terminal":
                continue
            for p, q in zip(e["pts"], e["pts"][1:]):
                L = math.dist(p, q)
                n = max(1, int(L / step))
                for k in range(n):
                    t = (k + 0.5) / n
                    yield fid, (p[0] + t * (q[0] - p[0]), p[1] + t * (q[1] - p[1])), L / n


def _cell(sp, xy):
    c = int((xy[0] - sp.origin[0]) // sp.cell); r = int((xy[1] - sp.origin[1]) // sp.cell)
    return (r, c) if 0 <= r < sp.labels.shape[0] and 0 <= c < sp.labels.shape[1] else None


def _get(d, k, default=None):
    return d.get(k, default) if isinstance(d, dict) else getattr(d, k, default)


def check_gas_rules(book, demands):
    """Results of the check.gas_companion and check.gas_rooms rules on the terminal units (dicts or Demand objects).
    Each result also carries ``gas``. A unit in a room with no readable name is counted as unknown, not as a breach."""
    out = []
    for r in book.active:
        if r.type not in ("check.gas_companion", "check.gas_rooms"):
            continue
        gas = r.params["gas"]
        res = {"id": r.id, "type": r.type, "gas": gas, "statement": r.statement, "status": "PASS", "measured": None, "locations": []}
        have = [d for d in demands if gas in (_get(d, "gases") or [])]
        unknown = 0
        if r.type == "check.gas_companion":
            bad = [d for d in have if r.params["requires"] not in (_get(d, "gases") or [])]
        else:
            rx = re.compile(r.params["room_text_regex"], re.I) if r.params.get("room_text_regex") else None
            deps = set(r.params.get("departments") or [])
            bad = []
            for d in have:
                label = _get(d, "room_label")
                basis = str(_get(d, "department_basis") or "")
                typed = basis.startswith("unit type")
                if _get(d, "department") in deps and not basis.startswith("default") and (not typed or "room text agrees" in basis):
                    continue                    # a department read from the room's name (or decided) proves the room
                if typed and _get(d, "department") in deps:
                    unknown += 1                # the unit's type says so, the room's name does not: for the engineer
                    continue
                if label and rx is not None and rx.search(label):
                    continue
                if not label:
                    unknown += 1
                else:
                    bad.append(d)
        res["locations"] = [{"id": _get(d, "id"), "floor": _get(d, "floor"), "xy": tuple(_get(d, "xy"))} for d in bad]
        strict = r.type == "check.gas_companion" or r.params.get("strict")
        if not have:
            res.update(status="NOT CHECKED", measured=f"no terminal unit with {gas} in the drawing")
        else:
            res["measured"] = f"{len(bad)} of {len(have)} units with {gas} outside the rule" + (f"; {unknown} placed by unit type or in rooms without a readable name" if unknown else "")
            res["status"] = ("FAIL" if strict else "REVIEW") if bad else ("PASS" if not unknown else "UNVERIFIED")
        out.append(res)
    return out


def check_rules(book, state, plan, net, iv=None, calc=None):
    """[{id, type, statement, status: PASS|FAIL|APPLIED|PREFERENCE, measured, locations}] for every active rule."""
    from scipy import ndimage
    f = state["f"]; spaces = state["spaces"]
    edt = {}
    out = []
    for r in book.active:
        res = {"id": r.id, "type": r.type, "statement": r.statement, "status": "APPLIED", "measured": None, "locations": []}
        if r.type == "route.wall_offset":
            lo, hi = r.params["min_m"], r.params["max_m"]; need = r.params.get("min_share", 0.6)
            ok = tot = 0.0
            for fid, xy, w in _samples(net, 0.25 / f):
                sp = spaces[fid]
                if fid not in edt:
                    edt[fid] = ndimage.distance_transform_edt(~sp.barrier) * sp.cell * f
                c = _cell(sp, xy)
                if c is None:
                    continue
                tot += w; ok += w if lo <= edt[fid][c] <= hi else 0.0
            share = ok / tot if tot else None
            if share is None:
                res.update(status="NOT CHECKED", measured="no pipe sample inside a floor grid")
            else:
                res.update(measured=round(share, 3), status="PASS" if share >= need else "FAIL")
        elif r.type == "route.forbidden_rooms":
            from .spaces import forbidden_mask
            rx = re.compile(r.params["room_text_regex"], re.I)
            label_xy = {t.id: (t.x, t.y) for t in state["drawing"].texts} if state.get("drawing") is not None else {}
            units = [tuple(_get(x, "xy")) for x in state.get("demands") or []]
            masks = {fid: forbidden_mask(sp, [r.params["room_text_regex"]], label_xy, units) for fid, sp in spaces.items()}
            for fid, xy, w in _samples(net, 0.5 / f):
                c = _cell(spaces[fid], xy)
                if c is not None and masks[fid][0][c]:
                    res["locations"].append({"floor": fid, "xy": xy})
            named = any(rx.search(t) for sp in spaces.values() for reg in sp.regions.values() for _, t in reg.labels)
            und = sum(len(m[1]) for m in masks.values())
            if res["locations"]:
                res["status"] = "FAIL"; res["measured"] = len(res["locations"])
            elif not named:
                res["status"] = "NOT CHECKED"; res["measured"] = "no room name in the drawing matches the rule"
            elif und:
                res["status"] = "UNVERIFIED"; res["measured"] = f"0 crossings; {und} rooms share a region with other rooms and could not be divided"
            else:
                res["status"] = "PASS"; res["measured"] = 0
        elif r.type == "route.max_wall_crossings_per_100m":
            worst = 0.0
            for fid, fn in net.floors.items():
                sp = spaces[fid]; n = 0; L = 0.0
                for e in fn["edges"]:
                    for p, q in zip(e["pts"], e["pts"][1:]):
                        L += math.dist(p, q) * f
                        k = max(2, int(math.dist(p, q) / (sp.cell * 0.5)))
                        w = [bool(sp.barrier[c]) if (c := _cell(sp, (p[0] + t * (q[0] - p[0]), p[1] + t * (q[1] - p[1])))) else False
                             for t in np.linspace(0, 1, k)]
                        n += sum(1 for a, b in zip(w, w[1:]) if b and not a)
                if L > 1:
                    worst = max(worst, 100.0 * n / L)
            res.update(measured=round(worst, 1), status="PASS" if worst <= r.params["value"] else "FAIL")
        elif r.type == "check.verifier":
            items = ((iv or {}).get("items") or {}).get(r.params["check"])
            summ = ((iv or {}).get("summary") or {}).get(r.params["check"])
            if summ:                                     # the item list is capped; the summary counts every row
                nf, nu, n_all = summ.get("FAIL", 0), summ.get("UNVERIFIED", 0), sum(summ.values())
                res.update(status="FAIL" if nf else ("UNVERIFIED" if nu else ("PASS" if n_all else "NOT CHECKED")),
                           measured=f"{nf} FAIL, {nu} UNVERIFIED of {n_all}")
            elif iv is not None and "summary" in iv:
                res.update(status="NOT CHECKED", measured="the independent check produced no row for this check")
            elif items is None:
                res.update(status="NOT CHECKED", measured="independent check not run yet")
            elif not items:
                res.update(status="NOT CHECKED", measured="the independent check had nothing to examine")
            else:
                nf = sum(1 for i in items if i.get("status") == "FAIL"); nu = sum(1 for i in items if i.get("status") == "UNVERIFIED")
                res.update(status="FAIL" if nf else ("UNVERIFIED" if nu else "PASS"),
                           measured=f"{nf} FAIL, {nu} UNVERIFIED of {len(items)}")
        elif r.type == "route.room_cost":
            res["status"] = "PREFERENCE"
        elif r.type == "route.forbidden_fixtures":
            boxes = [b for b in book.fixture_boxes(state["drawing"], f) if b[4] == r.id]
            if not boxes:
                res.update(status="NOT CHECKED", measured="no block in the drawing matches the rule")
            else:
                q = 2.0 / f
                index = {}
                for b in boxes:
                    for i in range(int(b[0] // q), int(b[2] // q) + 1):
                        for j in range(int(b[1] // q), int(b[3] // q) + 1):
                            index.setdefault((i, j), []).append(b)
                for fid, xy, w in _samples(net, 0.2 / f):
                    if any(b[0] <= xy[0] <= b[2] and b[1] <= xy[1] <= b[3] for b in index.get((int(xy[0] // q), int(xy[1] // q)), ())):
                        res["locations"].append({"floor": fid, "xy": xy})
                res.update(status="FAIL" if res["locations"] else "PASS", measured=f"{len(res['locations'])} pipe samples over {len(boxes)} fixtures")
        elif r.type in ("check.gas_companion", "check.gas_rooms"):
            g = next(x for x in check_gas_rules(book, state["demands"]) if x["id"] == r.id)
            res.update(status=g["status"], measured=g["measured"], locations=g["locations"] if g["status"] == "FAIL" else [])
            res["review_items"] = [l["id"] for l in g["locations"]] if g["status"] == "REVIEW" else []
        elif r.type == "note.design":
            res.update(status="NOT CHECKABLE", measured="installation / coordination rule: a plan drawing cannot show it; for the engineer and the site")
        elif r.type in ("sizing.start_diameter", "sizing.min_diameter"):
            if calc is None:
                res.update(status="NOT CHECKED", measured="calculation not available")
            else:
                gases = r.params["gas"] if isinstance(r.params["gas"], list) else [r.params["gas"]]
                rows = [x for g_ in gases for x in (calc["gases"].get(g_) or {}).get("rows", [])]
                if not rows:
                    res.update(status="NOT CHECKED", measured=f"no {'/'.join(gases)} section in this drawing")
                elif r.type == "sizing.start_diameter":
                    small = [x["id"] for x in rows if x.get("diameter_mm") and x["diameter_mm"] < r.params["diameter_mm"]]
                    res.update(status="FAIL" if small else "PASS", measured=f"{len(small)} of {len(rows)} sections below {r.params['diameter_mm']} mm")
                else:
                    gov = [x for x in rows if x.get("min_rule") == r.id]
                    small = [x["id"] for x in gov if x.get("diameter_mm") and x["diameter_mm"] < r.params["diameter_mm"]]
                    over = [x["id"] for x in rows if x.get("expected_max_rule") == r.id and x.get("diameter_mm") is not None and x.get("expected_max_mm") is not None and x["diameter_mm"] > x["expected_max_mm"]]
                    st = "FAIL" if small else ("REVIEW" if over else ("PASS" if gov else "NOT CHECKED"))
                    note = ""
                    hb = calc.get("hospital_beds") or {}
                    if ("hospital_beds_gt" in r.params or "hospital_beds_ge" in r.params) and str(hb.get("basis", "")).startswith("ESTIMATE"):
                        note = f"; hospital size is an ESTIMATE ({hb.get('value')} marked units outside theatres): set hospital_beds in the project file"
                        if st in ("PASS", "NOT CHECKED"):
                            st = "UNVERIFIED"
                    res.update(status=st, measured=(f"sets the minimum of {len(gov)} sections" if gov else "no section meets the rule's conditions")
                               + (f"; {len(over)} sections larger than the expected {r.params['expected_max_mm']} mm (pressure sizing)" if over else "") + note)
                unavailable = sum(x.get("diameter_mm") is None for x in rows)
                if unavailable and res["status"] != "FAIL":
                    res.update(status="UNVERIFIED", measured=f"{unavailable} of {len(rows)} sections have no verified diameter")
        elif r.type == "terminal.theatre_pendants":
            pt = plan.get("pendant_table") or {}
            if not pt.get("applied"):
                res.update(status="NOT CHECKED", measured="no pendant in an operating theatre in this drawing")
            else:
                res.update(status="REVIEW" if (pt.get("flagged") or pt.get("dropped")) else "PASS",
                           measured=f"{pt['applied']} pendants; {pt.get('flagged', 0)} need the engineer (role or conflict); "
                                    f"{pt.get('dropped', 0)} gases not routed (no riser of that gas on the floor)")
        out.append(res)
    return out
