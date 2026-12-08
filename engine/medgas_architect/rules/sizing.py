"""Starting and minimum diameters from the engineer's rule book (v3.1).

The engineer states where each gas starts and when a line may not be smaller than a size (by beds served, by
theatres, by department, by length, by hospital size). These are minimums: the pressure-loss sizing of the
calculation engine (HTM 02-01 tables) still enlarges any section that needs it, as he requires ("the final diameter
stays subject to flow and pressure-drop calculation").

``rules_of(book)`` -> {"start": {gas: (mm, rule id)}, "min": [(gas, mm, conditions, rule id)]}
``minimum_for(gas, ctx, rules)`` -> (mm, rule id) or (None, None) when the book says nothing about the gas.
ctx: departments (set of the departments served downstream), tail (the section ends at a terminal unit), main (the
section carries every terminal of the gas), units (counting units downstream), theatres (theatres downstream),
tail_length_m (design length of a tail), path_length_m (longest source-to-terminal design length through the
section), hospital_beds.
"""
from __future__ import annotations

TUBE_MM = (12, 15, 22, 28, 35, 42, 54, 76, 108)
SECTIONS = ("any", "tail", "not_tail", "main")


def rules_of(book):
    out = {"start": {}, "min": []}
    if book is None:
        return out
    for r in book.of("sizing.start_diameter"):
        out["start"][r.params["gas"]] = (int(r.params["diameter_mm"]), r.id)
    for r in book.of("sizing.min_diameter"):
        gases = r.params["gas"] if isinstance(r.params["gas"], list) else [r.params["gas"]]
        cond = {k: v for k, v in r.params.items() if k not in ("gas", "diameter_mm")}
        for g in gases:
            out["min"].append((g, int(r.params["diameter_mm"]), cond, r.id))
    return out


def _holds(cond, ctx):
    sec = cond.get("section", "any")
    if sec == "tail" and not ctx.get("tail"):
        return False
    if sec == "not_tail" and ctx.get("tail"):
        return False
    if sec == "main" and not ctx.get("main"):
        return False
    if "departments" in cond and not (set(cond["departments"]) & set(ctx.get("departments") or ())):
        return False
    if "units_gt" in cond and not ctx.get("units", 0) > cond["units_gt"]:
        return False
    if "theatres_gt" in cond and not ctx.get("theatres", 0) > cond["theatres_gt"]:
        return False
    if "tail_length_gt_m" in cond and not (ctx.get("tail_length_m") is not None and ctx["tail_length_m"] > cond["tail_length_gt_m"]):
        return False
    if "path_length_gt_m" in cond and not ctx.get("path_length_m", 0.0) > cond["path_length_gt_m"]:
        return False
    if "hospital_beds_gt" in cond and not (ctx.get("hospital_beds") or 0) > cond["hospital_beds_gt"]:
        return False
    if "hospital_beds_ge" in cond and not (ctx.get("hospital_beds") or 0) >= cond["hospital_beds_ge"]:
        return False
    return True


def minimum_for(gas, ctx, rules):
    start = rules["start"].get(gas)
    mins = [m for m in rules["min"] if m[0] == gas]
    if start is None and not mins:
        return None, None
    best = start or (None, None)
    for _, mm, cond, rid in mins:
        if _holds(cond, ctx) and (best[0] is None or mm > best[0]):
            best = (mm, rid)
    return best


def expected_max(gas, ctx, rules):
    """[(max mm, rule id)] of the matching rules that state an expected upper size (reported, never enforced)."""
    return [(cond["expected_max_mm"], rid) for g, _, cond, rid in rules["min"] if g == gas and "expected_max_mm" in cond and _holds(cond, ctx)]
