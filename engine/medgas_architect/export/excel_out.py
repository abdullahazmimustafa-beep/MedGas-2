"""One Excel workbook: flow rates and pressure drops of the generated network, plus the demand registry and audit.

Sheets: Summary, Flow (per zone and gas), Pressure-<GAS> (index path, with a live SUM total), Sections (every
section of every gas), Demand (registry with status), Audit (method, assumptions, provenance), Items to check (task M). Results that rest
on unconfirmed inputs are labelled PROVISIONAL with the reason in the same row.
"""
from __future__ import annotations

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.utils import get_column_letter

HDR = PatternFill("solid", fgColor="1F4E78")
WARN = PatternFill("solid", fgColor="FFF2CC")
BAD = PatternFill("solid", fgColor="F8CBAD")
GOOD = PatternFill("solid", fgColor="E2EFDA")


def _sheet(wb, title, header, rows, widths=None):
    ws = wb.create_sheet(title)
    ws.append(header)
    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF"); c.fill = HDR; c.alignment = Alignment(wrap_text=True, vertical="top")
    for r in rows:
        ws.append(r)
    for i, w in enumerate(widths or [], 1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.freeze_panes = "A2"
    return ws


def export_excel(path, state, plan, net, calc, validation, meta):
    from ..legacy.medgas import approved as AP
    wb = Workbook(); wb.remove(wb.active)
    dem = {x.id: x for x in state["demands"]}
    provisional = meta.get("provisional_reasons", [])
    # Summary
    rows = [["Package", meta.get("package")], ["Input drawing", meta.get("input")], ["Run", meta.get("run")],
            ["Status", "PROVISIONAL — engineer approval required" if provisional else "calculated"],
            ["Why provisional", "; ".join(provisional) or "-"], [], ["Gas", "Index path length (m)", "Index path loss", "Worst path loss", "Limit", "Unit", "Within limit", "Sections", "Connected terminals"]]
    ws = _sheet(wb, "Summary", ["Item", "Value", "", "", "", "", "", "", ""], rows, [22, 24, 16, 16, 10, 8, 14, 10, 14])
    for g, gv in calc["gases"].items():
        ip, wp = gv.get("index_path") or {}, gv.get("worst_path") or {}
        within = (wp.get("total") is not None and gv["limit"] is not None and wp["total"] <= gv["limit"]) if gv["pressure"] else None
        ws.append([g, ip.get("length_m"), ip.get("total"), wp.get("total"), gv["limit"], gv["unit"],
                   "n/a (flow only, Q12)" if not gv["pressure"] else ("YES" if within else "NO"), len(gv["rows"]),
                   len(gv.get("terminals", [])) if gv["pressure"] else "-"])
        if gv["pressure"]:
            ws.cell(ws.max_row, 7).fill = GOOD if within else BAD
    ws.append([])
    iv = validation.get("independent")
    if iv:
        ws.append(["Independent verification (v2.0: original vector geometry + exported DXF)", iv["verdict"]])
        ws.cell(ws.max_row, 2).fill = GOOD if iv["verdict"] == "PASS" else BAD
        ws.append(["Check", "PASS / FAIL / UNVERIFIED  (UNVERIFIED is never counted as passed)"])
        for k, v in iv["summary"].items():
            if any(v.values()):
                ws.append([k, f"{v['PASS']} / {v['FAIL']} / {v['UNVERIFIED']}"])
        ws.append(["Not checked", "; ".join(iv["coverage"]["not_checked"])])
        ws.append([])
    vs = validation["summary"]
    ws.append(["Routing-raster checks (v1.0 validator; uses the router's own space classification)", ""])
    for k, v in vs.items():
        ws.append([k, str(v)])
    # Flow
    frows = []
    totals = {}
    for z in plan["zones"]:
        for g in z["gases"]:
            n = _zone_n(z, g, dem)
            try:
                q = AP.approved_flow(z["department"], g, n)
                rule = AP.approved_rule(z["department"], g)
                formula = _formula_text(rule)
                prov = "provisional formula" if rule.get("status") == "provisional" else ""
            except KeyError as e:
                q, formula, prov = None, "no approved formula", str(e)
            totals[g] = totals.get(g, 0) + (q or 0)
            frows.append([z["floor_name"], z["id"], z["department"], g, n, formula, q,
                          "; ".join(x for x in [prov, "demands proposed, not confirmed" if any(dem[d_].status != "confirmed_required" for d_ in z["demands"]) else ""] if x)])
    ws = _sheet(wb, "Flow", ["Floor", "Zone (AVSU)", "Department", "Gas", "n (units the gas reaches)", "Formula (L/min)", "Design flow (L/min)", "Note"],
                frows, [14, 10, 12, 6, 12, 30, 14, 40])
    for row in ws.iter_rows(min_row=2):
        if row[7].value:
            row[7].fill = WARN
    ws.append([]); ws.append(["", "", "", "Plant total per gas = sum of zone flows (Mohammed's method)"])
    for g, t in sorted(totals.items()):
        ws.append(["", "", "", g, "", "", round(t, 2)])
    # Pressure per gas (index path) and Sections
    for g, gv in calc["gases"].items():
        if not gv["pressure"] or not gv.get("index_path"):
            continue
        ids = gv["index_path"]["rows"]
        byid = {r["id"]: r for r in gv["rows"]}
        prow = [[byid[i]["id"], byid[i]["from"], byid[i]["to"], byid[i]["floor"], byid[i]["drawn_m"], byid[i]["floors_crossed"],
                 byid[i]["unit_kind"] or ("NOT INCLUDED" if byid[i].get("terminal") else ""), byid[i]["design_m"], byid[i]["flow_lpm"], byid[i]["diameter_mm"], byid[i]["drop"]] for i in ids]
        ws = _sheet(wb, f"Pressure-{g}", ["Section", "From", "To", "Floor", "Drawn length (m)", "Floors crossed", "Unit drop", "Design length (m)",
                                          "Flow (L/min)", "Diameter (mm)", f"Loss ({gv['unit']})"], prow, [10, 22, 22, 6, 12, 9, 10, 12, 11, 11, 11])
        n = ws.max_row
        ws.append(["TOTAL", f"index path to {gv['index_path']['demand']}", "", "", "", "", "", f"=SUM(H2:H{n})", "", "", f"=SUM(K2:K{n})"])
        ws.append(["LIMIT", "", "", "", "", "", "", "", "", "", gv["limit"]])
        ws.append(["WORST PATH", gv["worst_path"]["demand"], "", "", "", "", "", gv["worst_path"]["length_m"], "", "", gv["worst_path"]["total"]])
        for c in ws[n + 1]:
            c.font = Font(bold=True)
    srows = []
    for g, gv in calc["gases"].items():
        for r in gv["rows"]:
            srows.append([g, r["id"], r["floor"], r["level"], r["from"], r["to"], r["drawn_m"], r["floors_crossed"], r["design_m"],
                          r["flow_lpm"], r["flow_basis"], r.get("diameter_mm"), r.get("drop"), ",".join(r["demands"][:12]) + ("…" if len(r["demands"]) > 12 else ""),
                          r.get("min_mm"), r.get("min_rule") or ("approved minimum" if r.get("min_mm") else "")])
    _sheet(wb, "Sections", ["Gas", "Section", "Floor", "Level", "From", "To", "Drawn (m)", "Floors crossed", "Design (m)", "Flow (L/min)", "Flow basis",
                            "Diameter (mm)", "Loss", "Demands downstream", "Minimum (mm)", "Minimum set by"], srows,
           [6, 10, 6, 9, 20, 20, 9, 8, 9, 10, 40, 10, 9, 40, 9, 16])
    # Demand
    vstat = {x["demand"]: x for x in validation["demands"]}
    drows = [[x.id, x.floor_name, x.position_type, x.room_label, x.department, "/".join(x.gases), x.status,
              vstat.get(x.id, {}).get("final", "not planned"), "; ".join(x.reasons)[:250],
              ", ".join(f"{g}x{n}" for g, n in (getattr(x, "outlets", None) or {}).items()), x.gases_basis] for x in state["demands"]]
    ws = _sheet(wb, "Demand", ["Demand", "Floor", "Position type", "Room label", "Department", "Gases", "Registry status", "Final status (validator)", "Reasons",
                               "Outlets (engineer's table)", "Gases from"],
                drows, [8, 12, 18, 20, 12, 18, 18, 20, 80])
    for row in ws.iter_rows(min_row=2):
        st = row[7].value or ""
        row[7].fill = GOOD if st == "correctly connected" else (BAD if st in ("unconnected", "invalid connection", "blocked by a constraint") else WARN)
    # Audit
    arows = [[k, v] for k, v in meta.get("audit", [])]
    if any(r.get("terminal") and not r.get("unit_kind") for gv in calc["gases"].values() for r in gv["rows"]):
        # v3.2: an unknown drop is said, not shown as an empty cell that reads like zero
        arows.append(["Drop to the outlets", "NOT INCLUDED in the design lengths of the sections that end at a unit marked 'NOT INCLUDED' "
                      "(Pressure sheets, column 'Unit drop'): the pipe level and the outlet level of this project are not set. "
                      "The pressure margin shown is therefore larger than the real one; the engineer adds the drop or sets the levels."])
    _sheet(wb, "Audit", ["Item", "Detail"], arows, [32, 120])
    from .dxf_out import _plan_code
    chk = meta.get("check")
    if chk is not None:                     # task M: what the run could not settle, one row per item (validate/invariants.py)
        rows = [[i["code"], i["level"], i.get("gas") or "", i.get("floor") or "",
                 ", ".join(f"{v:g}" for v in i["where_m"]) if i.get("where_m") else "", i["message"]] for i in chk.get("items") or []]
        rows += [[_plan_code(u["id"], u.get("floor")), "confirm", "", u.get("floor") or "", ", ".join(f"{v:g}" for v in u["where_m"]),
                  f"{u.get('decision')}: {u.get('proposal')}"] for u in plan.get("unresolved") or [] if u.get("where_m")]
        rows += [["NOT ROUTED", "fix", "", x.get("floor") or "", ", ".join(f"{v:g}" for v in x["where_m"]) if x.get("where_m") else "",
                  f"outlet {x['id']}: {x.get('reason')}"] for x in chk.get("not_routed") or []]
        sc = chk.get("state_counts") or {}
        rows += [[], ["Position states", "", "", "", "", ", ".join(f"{k} {v}" for k, v in sc.items())]] if sc else []
        rows += marked_place_rows(chk)
        ws = _sheet(wb, "Items to check", ["Code", "Level", "Gas", "Floor", "Where (m)", "Message"],
                    rows or [["(none)", "", "", "", "", "Every invariant of this run holds: no item to check."]], [14, 8, 6, 8, 16, 120])
        for row in ws.iter_rows(min_row=2):
            if row[1].value == "fix":
                row[1].fill = BAD
            elif row[1].value == "confirm":
                row[1].fill = WARN
    wb.save(str(path))
    return path


def marked_place_rows(chk):
    """Fix wave: the rows of "Marked places" on the sheet "Items to check": every place marked on the output drawing for
    an aggregated item, with its level and the layer it is on (re-review N1: confirm-level places are on the muted layer
    of their kind, MG-CHECK-WALL / -OPEN / -ENVELOPE; fix-level ones on MG-CHECK)."""
    from .dxf_out import _marker_text, marker_layer
    mk = [m for m in (chk or {}).get("markers") or [] if m.get("where_m")]
    if not mk:
        return []
    return ([[], ["Marked places", "", "", "", "", "each place below is a marker on the output drawing, on the layer named "
                  "(MG-CHECK: needs action; MG-CHECK-WALL, MG-CHECK-OPEN, MG-CHECK-ENVELOPE, MG-CHECK-ASSUMED: to confirm, grey, can be frozen)"]]
            + [[m["code"], m.get("level") or "", "", m.get("floor") or "", ", ".join(f"{v:g}" for v in m["where_m"]),
                f"{_marker_text(m)} on layer {marker_layer(m)}" + (f": {m['detail']}" if m.get("detail") else "")] for m in mk])


def _zone_n(z, g, dem):
    from ..calc.calculate import _count
    return _count([d_ for d_ in z["demands"] if g in dem[d_].gases], dem)


def _formula_text(rule):
    k = rule["kind"]
    if k == "linear":
        return f"{rule['a']:g} + (n-1)×{rule['step'][0]:g}/{rule['step'][1]:g}"
    if k == "per_unit":
        return f"{rule['a']:g}×n"
    if k == "ma7":
        return f"{rule['a']:g} + (n-1)×{rule['step_up_to_4'][0]:g}/{rule['step_up_to_4'][1]:g} (n≤4), ×{rule['step_above_4'][0]:g}/{rule['step_above_4'][1]:g} above"
    return k
