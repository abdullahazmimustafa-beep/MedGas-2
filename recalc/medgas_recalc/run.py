"""MedGas Recalc.

    python -m medgas_recalc.run export-edit <run_dir> <architect.dxf> <edit.dxf>
    python -m medgas_recalc.run recalc      <run_dir> <architect.dxf> <edited.dxf> <out_dir>

``export-edit`` writes the file the engineer edits. ``recalc`` reads it back and, when it can be read without
guessing, writes a complete new run in <out_dir> (drawing, workbook, validation), never changing a route and
never touching <run_dir>. When it cannot, it writes only the report and stops.
"""
from __future__ import annotations

import argparse
import copy
import json
import shutil
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

from . import VERSION, config as C
from . import dxf_io, project as PJ
from .reader import build

KEEP_OUT = ("job-result.json", "validation.json", "independent-verification.json", "rules-report.json", "calculation.json")


def export_edit(run_dir, arch, out_dxf, project=None, log=print):
    import gc
    state, P, N, book = PJ.load_run(run_dir, project)
    anchors, f = PJ.anchors_by_floor(state, P, N), state["f"]
    del state; gc.collect()                                     # a whole-hospital drawing is about to be loaded: free the run's own copy first
    r = dxf_io.export_edit(arch, out_dxf, f, N, anchors)
    log(f"edit file written: {r['route_lines']} route lines, {r['outlets']} outlets, {r['todo']} still without a pipe")
    return r


def read(run_dir, edited, project=None, heal_m=None, near_m=None, loaded=None):
    """Read the edited drawing against the run. Returns (report, parts) where parts holds what a calculation needs."""
    loaded = loaded or PJ.load_run(run_dir, project)
    routes, marks = dxf_io.read_edit_file(edited)
    return analyse(loaded, routes, marks, heal_m, near_m, run_dir=run_dir, edited=edited)


def analyse(loaded, routes, marks, heal_m=None, near_m=None, run_dir=None, edited=None):
    """The reading itself, on what was taken from the drawing: routes = {"segments", "offences"}, marks = {layer: points}."""
    state, P, N, book = loaded
    f = state["f"]
    heal_m = C.HEAL_M if heal_m is None else heal_m
    near_m = C.NEAR_M if near_m is None else near_m
    anchors = PJ.anchors_by_floor(state, P, N)
    floor_of = PJ.floor_finder(state)
    fname = {x.id: x.name for x in state["floors"]}
    blocking, notices = [], []
    for o in routes["offences"]:
        blocking.append({"code": "NOT_A_STRAIGHT_LINE", "floor": fname.get(floor_of(o["xy"]) if o["xy"] else None), "xy": o["xy"], "what": o["type"],
                         "text": f"a {o['type']} is drawn on {C.ROUTE_LAYER}: only straight lines are read"})
    # markers: every point the application put on the marker layers must still be exactly there
    want = defaultdict(set)
    layer_of = {"outlet": C.OUTLET_LAYER, "box": C.BOX_LAYER, "riser": C.RISER_LAYER, "source": C.SOURCE_LAYER}
    for fid, al in anchors.items():
        for a in al:
            want[layer_of[a.kind]].add((round(a.xy[0] * f, 3), round(a.xy[1] * f, 3)))
    have = {L: {(round(x * f, 3), round(y * f, 3)) for x, y in pts} for L, pts in marks.items()}
    if not any(have.get(L) for L in want):
        blocking.append({"code": "NOT_THE_EDIT_FILE", "floor": None, "xy": None,
                         "text": "the marker layers are missing: this is not the edit file the application exported for this project"})
    else:
        for L in sorted(want):
            missing, extra = want[L] - have.get(L, set()), have.get(L, set()) - want[L]
            if missing or extra:
                blocking.append({"code": "MARKERS_CHANGED", "floor": None, "xy": None, "layer": L, "missing": len(missing), "not_expected": len(extra),
                                 "text": f"markers on {L} were moved, deleted or added ({len(missing)} missing, {len(extra)} not expected): "
                                         "the drawing no longer matches the project (also happens when it was saved in another unit or moved)"})
    by_floor = defaultdict(list)
    outside = 0
    for a, b in routes["segments"]:
        fid = floor_of(((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)) or floor_of(a) or floor_of(b)
        if fid is None:
            outside += 1
        else:
            by_floor[fid].append((a, b))
    if outside:
        notices.append({"code": "OUTSIDE_EVERY_FLOOR", "floor": None, "xy": None, "pieces": outside, "text": f"{outside} piece(s) lie outside every floor frame: ignored"})
    results = {}
    for fid in sorted(set(anchors) | set(by_floor)):
        r = build(by_floor.get(fid, []), anchors.get(fid, []), f, heal_m, near_m, C.MIN_PIECE_M)
        results[fid] = r
        for x in r["blocking"]:
            blocking.append(dict(x, floor=fname.get(fid, fid)))
        for x in r["notices"]:
            notices.append(dict(x, floor=fname.get(fid, fid)))
    outlets = sum(1 for al in anchors.values() for a in al if a.kind == "outlet")
    connected = sum(len(r["connected"]) for r in results.values())
    before = {e["demand"] for fn in N.floors.values() for e in fn["edges"] if e["level"] == "terminal" and e.get("demand")}
    now = {d for r in results.values() for d in r["connected"]}
    report = {"package": VERSION, "run": str(run_dir), "run_mode": "equipment" if book is not None else "auto-planned", "edited": str(edited), "joining_tolerance_m": heal_m, "near_miss_up_to_m": near_m,
              "route_pieces_read": len(routes["segments"]), "outlets": outlets, "outlets_with_pipe": connected,
              "outlets_without_pipe": outlets - connected, "connected_by_the_engineer": len(now - before), "disconnected_by_the_engineer": len(before - now),
              "blocking": blocking, "notices": notices,
              "notice_counts": dict(Counter(x["code"] for x in notices)), "blocking_counts": dict(Counter(x["code"] for x in blocking)),
              "status": "problems" if blocking else "readable"}
    return report, {"state": state, "P": P, "N": N, "book": book, "results": results, "anchors": anchors}


def to_network(parts):
    """The hand-drawn tree as the bundle's own network: same structure, the engineer's geometry."""
    state, P, N0, results, anchors = parts["state"], parts["P"], parts["N"], parts["results"], parts["anchors"]
    dem = {x.id: x for x in state["demands"]}
    N = copy.copy(N0)
    N.floors = {}
    for fid in sorted(set(N0.floors) | set(results)):
        r = results.get(fid)
        edges = []
        for e in (r["edges"] if r else []):
            d = e["demand"]
            edges.append({"pts": [tuple(p) for p in e["pts"]], "level": e["level"], "zone": e["zone"] if e["zone"] is not None else "backbone",
                          "region": None, "demand": d, "gases": list(dem[d].gases) if d else []})
        got = r["connected"] if r else set()
        fails = [{"floor": fid, "zone": a.zone, "demand": a.id, "what": "terminal", "reason": "no pipe drawn to this outlet by the engineer"}
                 for a in anchors.get(fid, []) if a.kind == "outlet" and a.id not in got]
        N.floors[fid] = {"edges": edges, "failures": fails}
    return N


def recalc(run_dir, arch, edited, out, project=None, log=print, heal_m=None, near_m=None):
    run_dir, out = Path(run_dir), Path(out)
    out.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    report, parts = read(run_dir, edited, project, heal_m, near_m)
    mode = report["run_mode"]
    log(f"read: {report['route_pieces_read']} pieces; {report['outlets_with_pipe']} of {report['outlets']} outlets have a pipe; "
        f"{len(report['blocking'])} blocking problem(s), {len(report['notices'])} notice(s)")
    if report["status"] == "readable":
        from medgas_architect.generate.router import assign_gases, network_json
        from medgas_architect.calc.calculate import calculate
        from medgas_architect.export.dxf_out import export_dxf
        from medgas_architect.rules import sizing as SZ
        from medgas_architect.understand.engine import _slug
        from medgas_architect import pipeline
        import gc
        state, P, book = parts["state"], copy.deepcopy(parts["P"]), parts["book"]
        N = to_network(parts)
        for fn_ in run_dir.iterdir():
            if fn_.is_file() and fn_.suffix.lower() not in (".dxf", ".xlsx") and fn_.name not in KEEP_OUT:
                shutil.copy2(fn_, out / fn_.name)
        dem = {x.id: x for x in state["demands"]}
        assign_gases(N, dem, P)
        dump = lambda o: o.tolist() if hasattr(o, "tolist") else str(o)
        (out / "network.json").write_text(json.dumps(network_json(N), indent=1, default=dump))
        (out / "plan.json").write_text(json.dumps(P, indent=1, ensure_ascii=False, default=dump))
        # the sizing path the engine used for this run's mode (pipeline.run): rule-book sizing for a marked drawing, none otherwise
        Cc = calculate(state, P, N, sizing=SZ.rules_of(book) if mode == "equipment" else None)
        dxf_out = out / f"{_slug(Path(arch).stem) or 'drawing'}-MGA.dxf"
        state["drawing"] = None; parts.clear(); gc.collect()
        export_dxf(arch, dxf_out, state, P, N, Cc)
        del state; gc.collect()
        log("drawing written; validating and writing the workbook")
        r = pipeline.resume_after_export(arch, out, project=dict(project or {}), maps=False)
        v = r["validation"]["summary"]
        report["outputs"] = {"dxf": str(dxf_out), "xlsx": str(dxf_out.with_suffix(".xlsx"))}
        report["validation"] = v
        report["calculation_issues"] = r["calculation"].get("issues", [])
        report["status"] = "done"
    report["seconds"] = round(time.time() - t0)
    (out / "recalc-report.json").write_text(json.dumps(report, indent=1, ensure_ascii=False, default=str))
    (out / "recalc-report.md").write_text(markdown(report), encoding="utf-8")
    return report


def markdown(r):
    head = {"done": "DONE: recalculated; no route was changed", "problems": "NOT CALCULATED: the drawing has problems that must be fixed first",
            "readable": "READABLE"}[r["status"]]
    L = [f"# Recalculation report — {r['package']}", "", f"**{head}**", "",
         f"- Route pieces read: {r['route_pieces_read']}", f"- Outlets with a pipe: {r['outlets_with_pipe']} of {r['outlets']} (without: {r['outlets_without_pipe']})",
         f"- Connected by the engineer since the run: {r['connected_by_the_engineer']} · disconnected: {r['disconnected_by_the_engineer']}",
         f"- Gaps joined by the code (up to {r['joining_tolerance_m'] * 100:.0f} cm): {r['notice_counts'].get('GAP_JOINED', 0)}", ""]
    if r.get("validation"):
        v = r["validation"]
        L += ["## Result", "", f"- Connection rate (bundle validator): {v.get('connection_rate')}", f"- Pressure within limit: {v.get('pressure_within_limit')}",
              f"- Workbook agrees with the drawing: {v.get('excel_dxf_consistency')}", f"- Files: {r.get('outputs')}", ""]
    def table(title, items):
        if not items:
            return []
        T = [f"## {title} ({len(items)})", "", "| Code | Floor | Where (drawing units) | What |", "|---|---|---|---|"]
        for x in items:
            xy = x.get("xy")
            T.append(f"| {x['code']} | {x.get('floor') or ''} | {'' if not xy else f'{xy[0]:.1f}, {xy[1]:.1f}'} | {x.get('ref', '') and str(x.get('ref')) + ': '}{x.get('text', '')} |")
        return T + [""]
    L += table("Problems that stop the calculation", r["blocking"])
    L += table("Notices", r["notices"])
    return "\n".join(L) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(prog="medgas_recalc")
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("export-edit"); a.add_argument("run_dir"); a.add_argument("arch"); a.add_argument("out_dxf")
    b = sub.add_parser("recalc"); b.add_argument("run_dir"); b.add_argument("arch"); b.add_argument("edited"); b.add_argument("out")
    x = ap.parse_args(argv)
    if x.cmd == "export-edit":
        export_edit(x.run_dir, x.arch, x.out_dxf)
        return 0
    r = recalc(x.run_dir, x.arch, x.edited, x.out)
    print(json.dumps({k: r.get(k) for k in ("status", "outlets", "outlets_with_pipe", "blocking_counts", "notice_counts", "outputs")}, indent=1, default=str))
    return 0 if r["status"] == "done" else 2


if __name__ == "__main__":
    sys.exit(main())
