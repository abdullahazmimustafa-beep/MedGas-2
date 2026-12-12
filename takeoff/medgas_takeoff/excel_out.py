"""The calculation workbook (openpyxl): Summary, Flow, one pressure sheet per gas, Items to check, Audit.

Unknown values are written as the word "unknown", never 0 or blank. Every number carries its unit in its column
header. Nothing is read back from the workbook: it is a report of the calculation result.
"""
from __future__ import annotations

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill

from . import config as C

UNKNOWN = "unknown"
BOLD = Font(bold=True)
HEAD = PatternFill("solid", fgColor="DDDDDD")
DIFF = PatternFill("solid", fgColor="FFE699")
BAD = PatternFill("solid", fgColor="F8CBAD")
GOOD = PatternFill("solid", fgColor="C6EFCE")


def v(x):
    """A cell value: None -> "unknown"."""
    return UNKNOWN if x is None else x


def _header(ws, row, names):
    for c, n in enumerate(names, 1):
        cell = ws.cell(row, c, n)
        cell.font, cell.fill = BOLD, HEAD
    return row + 1


def _widths(ws, widths):
    for i, w in enumerate(widths):
        ws.column_dimensions[chr(65 + i) if i < 26 else "A" + chr(65 + i - 26)].width = w


def export(path, model, networks, calc, questions, items, meta):
    wb = Workbook()
    _summary(wb.active, calc, questions, meta)
    _flow(wb.create_sheet("Flow"), model, calc)
    for gas, g in calc["gases"].items():
        if g["pressure"]:
            _pressure(wb.create_sheet("Pressure %s" % gas), gas, g, calc)
    _paths(wb.create_sheet("Terminal paths"), calc)
    _items(wb.create_sheet("Items to check"), model, calc, questions, items, meta)
    _audit(wb.create_sheet("Audit"), calc, meta, model)
    wb.save(path)
    return path


def _summary(ws, calc, questions, meta):
    ws.title = "Summary"
    sm = calc["summary"]
    ws["A1"] = calc["status"]
    status = sm["pressure_verdict"]
    safe = calc["status"] == "COMPLETE" and status in ("within limit", "flow only")
    ws["A1"].font = Font(bold=True, size=20, color="006100" if safe else "9C0006")
    ws["B1"] = "Pressure — %s | %d path(s) over limit" % (status, sm["paths_over_limit"])
    ws["B1"].font = BOLD
    ws["B1"].fill = GOOD if safe else BAD
    ws.merge_cells("B1:H1")
    ws.row_dimensions[1].height = 30
    beds = calc["hospital_beds"]
    ws["A4"] = "Hospital beds — %s (%s)" % (beds["value"], beds["basis"])
    ws["A2"] = ("Units excluded (counted per gas): %d | metres of pipe excluded: %.1f m | open questions: %d | terminal symbols without a pipe: %d"
                % (sm["units_excluded"], sm["metres_excluded"], sm["questions_open"],
                   sm.get("terminal_symbols_without_pipe", 0)))
    ws["A3"] = "Drawing: %s | unit %s m per drawing unit | run status: %s" % (meta["drawing"], meta["unit_m"], meta["status"])
    r = _header(ws, 5, ["Gas", "Status", "Source flow (L/min)", "Source flow partial", "Excluded flow (L/min)", "Units counted",
                        "Units on the network", "Index path (m)", "Index path drop", "Limit", "Unit", "Verdict", "Paths judged", "Paths not judged",
                        "Not judged because", "Source flow basis", "Paths over limit", "Worst terminal", "Worst path drop",
                        "Index path verdict"])
    for gas, g in calc["gases"].items():
        units = sum(x["n"] for x in calc.get("group_flows", []) if x["gas"] == gas)
        idx = g.get("index_path")
        worst = g.get("worst_path")
        judged = sum(1 for t in g["terminals"] if t.get("within_limit") is not None)
        row = [gas, g["status"], v(g["source_flow_lpm"]), "yes" if g.get("source_flow_partial") else "no" if g.get("source_flow_partial") is False else UNKNOWN,
               v(g.get("excluded_flow_lpm")), units, g.get("units_on_network", 0),
               v(idx["length_m"]) if idx else UNKNOWN, _drop_cell(idx),
               v(g["limit"]) if g["pressure"] else "no pressure table (flow only)", v(g["unit"]) if g["pressure"] else "-",
               g["pressure_verdict"],
               judged, len(g["terminals"]) - judged, "; ".join(g.get("not_judged_because") or []) or "none",
               g.get("source_flow_basis") or ("at the source" if g["source_flow_lpm"] is not None else "-"),
               g["paths_over_limit"], worst["demand"] if worst else "-", _drop_cell(worst) if g["pressure"] else "-",
               idx["verdict"] if idx else "-"]
        for c, val in enumerate(row, 1):
            ws.cell(r, c, val)
        verdict = ws.cell(r, 12)
        verdict.fill = GOOD if verdict.value == "within limit" else BAD if verdict.value in ("over limit", "not judged") else PatternFill()
        r += 1
    r += 1
    ws.cell(r, 1, "Notes").font = BOLD
    r += 1
    for n in calc.get("notes", []):
        ws.cell(r, 1, n["text"])
        r += 1
    _widths(ws, [22, 16, 18, 18, 20, 14, 18, 14, 22, 12, 8, 16, 14, 18, 60, 40, 18, 20, 22, 22])
    ws.freeze_panes = "B6"


def _flow(ws, model, calc):
    from medgas_architect.legacy.medgas import network as N
    ws["A1"] = "Flow per valve-box group (approved formulas of the engine; n = units downstream of the box for the gas)"
    ws["A1"].font = BOLD
    r = _header(ws, 3, ["Floor", "Group", "Valve box", "Department", "Department from", "Gas", "n", "Formula", "Flow L/min"])
    groups = {g["id"]: g for g in model["groups"]}
    rows = sorted(calc.get("group_flows", []), key=lambda x: (str(x["floor"]), x["group"], C.GAS_ORDER.index(x["gas"]) if x["gas"] in C.GAS_ORDER else 99))
    for x in rows:
        g = groups.get(x["group"], {})
        try:
            formula = N.formula_text(x["department"], x["gas"]) if x["department"] else UNKNOWN
        except KeyError:
            formula = "no approved formula"
        vals = [x["floor"], x["group"], g.get("box", ""), v(x["department"]), g.get("department_state", ""), x["gas"], x["n"], formula, v(x["flow_lpm"])]
        for c, val in enumerate(vals, 1):
            ws.cell(r, c, val)
        r += 1
    r += 1
    ws.cell(r, 1, "Floor totals (direct sum of group flows)").font = BOLD
    r = _header(ws, r + 1, ["Floor", "Gas", "Flow L/min", "Known part L/min", "Groups with unknown flow"])
    for x in sorted(calc.get("floor_flows", []), key=lambda x: (str(x["floor"]), x["gas"])):
        for c, val in enumerate([x["floor"], x["gas"], v(x["flow_lpm"]), x["known_lpm"], ", ".join(x["unknown_groups"]) or "none"], 1):
            ws.cell(r, c, val)
        r += 1
    r += 1
    ws.cell(r, 1, "Building totals (direct sum of group flows, no diversity between groups)").font = BOLD
    r = _header(ws, r + 1, ["Gas", "Flow L/min", "Known part L/min", "Groups with unknown flow"])
    for gas, x in calc.get("building_flows", {}).items():
        for c, val in enumerate([gas, v(x["flow_lpm"]), x["known_lpm"], x["unknown_groups"]], 1):
            ws.cell(r, c, val)
        r += 1
    _widths(ws, [26, 10, 28, 12, 14, 7, 5, 40, 12])


def _pressure(ws, gas, g, calc):
    ws["A1"] = "%s pressure drop: index path from the farthest unit to the source first, then every other section. Drops in %s; limit %s %s" % (
        gas, v(g["unit"]), v(g["limit"]), v(g["unit"]))
    ws["A1"].font = BOLD
    idx = g.get("index_path")
    ws["A2"] = "%s — %d path(s) over limit. See Terminal paths for all outlets." % (g["pressure_verdict"], g["paths_over_limit"])
    ws["A2"].font = BOLD
    ws.merge_cells("A2:G2")
    if g["pressure_verdict"] != "within limit":
        ws["A2"].fill = BAD
    ws["A3"] = ("Index path — %s m, %s %s, %s" % (v(idx["length_m"]), v(idx["total"]), v(g["unit"]), idx["verdict"])) if idx else "Index path unknown"
    r = _header(ws, 4, ["Section", "From", "To", "Floor", "Drawn m", "Floors crossed", "Design m", "Flow L/min", "Written mm", "Computed mm",
                        "Used mm", "Size source", "Written differs", "Drop (%s)" % v(g["unit"]), "Cumulative drop (%s)" % v(g["unit"]), "Notes"])
    rows = {x["id"]: x for x in g["rows"]}
    order = list(reversed(idx["rows"])) if idx else []
    rest = [x["id"] for x in g["rows"] if x["id"] not in set(order)]
    cum = 0.0
    for i, rid in enumerate(order + rest):
        x = rows[rid]
        on_index = i < len(order)
        if on_index:
            d = x.get("drop_exact", x["drop"])
            cum = None if (cum is None or d is None) else cum + d                # sums of unrounded drops, rounded for display
        differs = x["written_mm"] is not None and x["computed_mm"] is not None and x["written_mm"] != x["computed_mm"]
        notes = "; ".join(filter(None, [x.get("flow_basis"), x.get("estimated_basis"), x.get("length_basis"),
                                        x.get("computed_table_error"), *x.get("table_warnings", []), "label %s" % x["label_state"] if x["label_state"] in ("ambiguous", "conflict") else "",
                                        "provenance %s" % x["provenance"] if x.get("provenance") == "inferred" else ""] + x.get("notes", [])))
        vals = [rid, x["from"], x["to"], x["floor"], round(x["drawn_m"], 12), x["floors_crossed"], x["design_m"], v(x["flow_lpm"]),
                v(x["written_mm"]), v(x["computed_mm"]), v(x["used_mm"]), x["size_source"],
                ("written %+d mm" % (x["written_mm"] - x["computed_mm"])) if differs else ("no" if x["written_mm"] is not None and x["computed_mm"] is not None else UNKNOWN),
                v(x["drop"]), (round(cum, 4) if cum is not None else UNKNOWN) if on_index else "-", notes]
        if on_index and i == len(order) - 1:
            vals[14] = v(idx["total"])
        for c, val in enumerate(vals, 1):
            ws.cell(r, c, val)
        if differs:
            for c in (9, 10, 11, 13):
                ws.cell(r, c).fill = DIFF
        r += 1
    _widths(ws, [10, 26, 26, 20, 9, 8, 9, 10, 10, 11, 9, 11, 14, 10, 14, 70])


def _paths(ws, calc):
    """One verdict per terminal. Failures precede unknowns and passes."""
    row = _header(ws, 1, ["Gas", "Terminal", "Floor", "Design m", "Drop", "Limit", "Unit", "Verdict",
                          "Source to terminal sections", "Reason if not judged"])
    paths = [(gas, g, t) for gas, g in calc["gases"].items() for t in g["terminals"]]
    order = {"over limit": 0, "not judged": 1, "within limit": 2}
    floors = {r["id"]: r.get("floor") for g in calc["gases"].values() for r in g["rows"]}
    for gas, g, path in sorted(paths, key=lambda x: (order[x[2]["verdict"]], x[0], x[2]["demand"])):
        dest = path["rows"][-1] if path["rows"] else None
        values = [gas, path["demand"], v(floors.get(dest)), v(path["length_m"]), v(path["total"]),
                  v(g["limit"]), v(g["unit"]), path["verdict"], " > ".join(path["rows"]),
                  "; ".join(path["not_judged_because"]) or "-"]
        for col, value in enumerate(values, 1):
            ws.cell(row, col, value)
        ws.cell(row, 8).fill = GOOD if path["within_limit"] is True else BAD
        row += 1
    ws.freeze_panes = "C2"
    ws.auto_filter.ref = ws.dimensions
    _widths(ws, [10, 24, 26, 14, 19, 12, 10, 18, 60, 75])


def _drop_cell(idx):
    """The index path's drop: a number only when the path is judged. Not judged: words, with the estimate on the
    computed sizes apart, so that no figure reads as a judged drop."""
    if not idx:
        return UNKNOWN
    if idx.get("verdict") != "not judged":
        return v(idx["total"])
    est = idx.get("total_computed")
    return "not judged (estimate %s with computed sizes)" % est if isinstance(est, (int, float)) else "not judged"


def item_rows(model, calc, items, meta=None):
    """The rows of the "Items to check" sheet, in order: everything left out, the gases not judged, the answers not
    applied, the questions beyond the cap, the listed narrow sizes. run.py counts them for takeoff.json
    (summary.items_to_check_rows), so the number the app shows is the sheet's own row count."""
    rows = []
    put = rows.append
    s = model["scale"]
    floor = {sh["id"]: sh["name"] for sh in model["sheets"]}
    for x in calc["excluded"]:
        if x["kind"] == "unit_not_on_network" and x.get("places") and len(x["places"]) == x["units"]:   # one row per unit, at its place
            for p in x["places"]:
                at = p.get("at")
                put([x["kind"], floor.get(p.get("sheet"), UNKNOWN), round(at[0] * s, 2), round(at[1] * s, 2), x.get("gas") or "any", 1, 0.0,
                     "%s: %s" % (p.get("symbol"), x["reason"]), _action(x["kind"])])
            continue
        if x["kind"] == "terminal_symbol_without_pipe" and x.get("places"):      # one row per symbol, at its place
            for p in x["places"]:
                at = p.get("at")
                put([x["kind"], floor.get(p.get("sheet"), UNKNOWN), round(at[0] * s, 2) if at else UNKNOWN, round(at[1] * s, 2) if at else UNKNOWN,
                     "any", 1, 0.0, "%s (%s): %s" % (p.get("name"), p.get("symbol"), x["reason"]), _action(x["kind"])])
            continue
        sheet, at = _first_place(x)
        if sheet is None and at:
            sheet = _sheet_at(model, at)
        put([x["kind"], x.get("floor") or floor.get(sheet, UNKNOWN), round(at[0] * s, 2) if at else UNKNOWN, round(at[1] * s, 2) if at else UNKNOWN,
             x.get("gas") or "any", x["units"], x["metres"], x["reason"], _action(x["kind"])])
    for gas, g in calc["gases"].items():
        sections = {r["id"]: r for r in g["rows"]}
        for path in g["terminals"]:
            if path["within_limit"] is not False:
                continue
            tail = sections[path["rows"][-1]]
            x, y = tail["to_xy"]
            put(["over limit", tail.get("floor") or UNKNOWN, round(x * s, 2), round(y * s, 2), gas, 1, 0.0,
                 "Terminal %s — %s %s exceeds %s %s" % (path["demand"], path["total"], g["unit"], g["limit"], g["unit"]),
                 "Review this path and its diameters in Terminal paths"])
    for nj in calc.get("not_judged", []):                 # every gas whose paths are not judged, with the reasons
        pl = nj.get("places") or []               # the first place and the count; every place is in the Audit sheet
        at = pl[0]["at"] if pl else None
        put(["paths not judged", floor.get(pl[0].get("sheet"), UNKNOWN) if pl else "all", round(at[0] * s, 2) if at else UNKNOWN, round(at[1] * s, 2) if at else UNKNOWN,
             nj["gas"], 0, 0.0, ("; ".join(nj["reasons"]) or "see the questions") + (" (%d places; all in the Audit sheet)" % len(pl) if pl else ""),
             "settle the reasons listed; the verdict follows"])
    for a in (meta or {}).get("answers_not_applied_list", []):
        put(["answer not applied", "-", "-", "-", "any", 0, 0.0, "%s: %s" % (a["id"], a["reason"]), "check the answer; it changed nothing"])
    for q in items:
        p = q["places"][0] if q["places"] else {}
        put(["question: " + q["kind"], p.get("floor") or UNKNOWN, p.get("xy_m", [UNKNOWN])[0], p.get("xy_m", [UNKNOWN, UNKNOWN])[1], q.get("gas") or "any",
             q["blocks"].get("units", 0), 0, q["text"], "answer question %s (options: %s)" % (q["id"], ", ".join(map(str, q["options"][:6])))])
    for gas, g in calc["gases"].items():
        for q in calc.get("questions", []):
            if q["kind"] == "narrow_written" and q.get("gas") == gas:
                put(["listed: narrow written size", UNKNOWN, UNKNOWN, UNKNOWN, gas, 0, 0, q["text"], "check the size text of %s" % q["row"]])
    return rows


def _items(ws, model, calc, questions, items, meta=None):
    ws["A1"] = "Items to check: everything left out of the calculation, questions beyond the first %d, listed items" % len(questions)
    ws["A1"].font = BOLD
    r = _header(ws, 3, ["Kind", "Floor", "Place x (m)", "Place y (m)", "Gas", "Units", "Metres", "Reason", "Action for the engineer"])
    for vals in item_rows(model, calc, items, meta):
        for c, val in enumerate(vals, 1):
            ws.cell(r, c, val)
        r += 1
    _widths(ws, [30, 22, 11, 11, 7, 7, 9, 80, 50])


ACTIONS = {"layer_unconfirmed": "confirm the layer's gas and diameter (layer table)", "colour_conflict": "say which gas the lines are",
           "gas_blocked": "answer the conflict that blocks the gas", "unit_not_on_network": "draw or connect the unit's pipe, or answer why it is left out",
           "isolated_pipe": "connect the piece to the network or remove it", "pipe_in_no_section": "remove the dead end or draw the unit it feeds",
           "unknown_flow": "give the group's department", "terminal_symbol_without_pipe": "draw its pipes, or confirm it is not a unit",
           "unit_without_group": "draw its valve box, or say which group it belongs to", "unit_near_pipe_end": "answer: attach the unit to the pipe end?",
           "unit_not_attached": "none (the engineer said it is not fed)",
           "layer_excluded_by_answer": "confirm the layer as a gas layer (layer table), or redraw the units' pipes on a gas layer",
           "unit_missing_gas": "draw the unit's pipe of this gas, or correct the block",
           "source_not_in_drawing": "none for the flows; for the pressure drop, calculate with the drawing that holds the source"}


def _sheet_at(model, xy):
    for sh in model.get("sheets", []):
        b = sh["bbox"]
        if b[0] <= xy[0] <= b[2] and b[1] <= xy[1] <= b[3]:
            return sh["id"]
    return None


def _first_place(x):
    """(sheet or None, [x, y] or None) of an excluded item."""
    if x.get("places"):
        p = x["places"][0]
        return p.get("sheet"), p.get("at")
    at = x.get("at")
    if isinstance(at, list) and at:
        return None, (at[0] if isinstance(at[0], list) else at)
    return None, None


def _action(kind):
    return ACTIONS.get(kind, "check")


def _audit(ws, calc, meta, model=None):
    ws["A1"] = "Audit"
    ws["A1"].font = BOLD
    rows = [("Drawing file", meta["drawing"]), ("Drawing SHA-256", meta["sha256"]), ("Drawing unit (m per unit)", meta["unit_m"]),
            ("Hospital beds", calc["hospital_beds"]["value"]), ("Hospital beds basis", calc["hospital_beds"]["basis"]),
            ("Answers file", meta.get("answers_file") or "none"), ("Answers applied", meta.get("answers_applied", 0)),
            ("Answers not applied", meta.get("answers_not_applied", 0)),
            ("Bundle version", meta["bundle_version"]), ("Engine version", meta["engine_version"]), ("Engineer rule book", meta["rule_book"]),
            ("Learned symbols", meta.get("learned") or "bundle (empty)"), ("", ""),
            ("Provenance: read from the drawing", "pipe lengths, units, valve boxes, riser marks, written diameters (layer names, size texts)"),
            ("Provenance: calculated", "flows (approved formulas), design lengths, computed diameters (engine sizing), pressure drops (HTM tables)"),
            ("Provenance: inferred", "departments from room texts, unit types from block names, risers from open pipe ends, plant-room level"),
            ("Provenance: engineer", "layer table, answers to questions (listed in takeoff.json)"), ("", ""), ("Threshold", "Evidence")]
    r = 1
    for k, val in rows:
        r += 1
        ws.cell(r, 1, k).font = BOLD if k in ("Threshold",) else Font()
        ws.cell(r, 2, val)
    for k in sorted(C.EVIDENCE):
        r += 1
        ws.cell(r, 1, "%s = %s" % (k, getattr(C, k, "")))
        ws.cell(r, 2, C.EVIDENCE[k])
    if model is not None:                           # every place of the paths not judged (Items to check gives the first and the count)
        s = model["scale"]
        floor = {sh["id"]: sh["name"] for sh in model["sheets"]}
        for nj in calc.get("not_judged", []):
            for p in nj.get("places") or []:
                r += 1
                ws.cell(r, 1, "place: paths not judged %s" % nj["gas"])
                ws.cell(r, 2, "%s, x %.2f m, y %.2f m (%s)" % (floor.get(p.get("sheet"), UNKNOWN), p["at"][0] * s, p["at"][1] * s, p.get("symbol")))
    for c in ws["B"]:
        c.alignment = Alignment(wrap_text=False)
    _widths(ws, [48, 120])
