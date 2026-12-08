"""Rule-breaking campaign on a real run: plays an engineer who does NOT follow the drawing rules, on the real edit
file, with a CAD library (so the file holds what AutoCAD would write), then runs the whole recalculation and checks
the FINAL drawing with the bundle's own validator (which reads the drawn per-gas lines, not this package's data):
every outlet this package says has a pipe must reach the source in the final drawing.

    python tests/campaign.py <run_dir> <architect.dxf> <work_dir> [seeds]
"""
import json
import math
import os
import random
import shutil
import sys
import time
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent)); sys.path.insert(0, os.environ.get("MEDGAS_BUNDLE", "/home/claude/rx/MedGas-Architect-v3.1"))
os.environ.setdefault("MPLBACKEND", "Agg")

import ezdxf                                                       # noqa: E402
from medgas_recalc import config as C, project as PJ, run as RUN, dxf_io   # noqa: E402
from medgas_recalc.reader import build                             # noqa: E402

K = lambda p: (round(p[0], 3), round(p[1], 3))
F = [1.0]                                                          # metres per drawing unit of the sheet in hand


class Sheet:
    """The edit file open in the CAD library, with the tree of each floor (to pick branches like an engineer would)."""

    def __init__(self, edit, loaded):
        self.state, self.P, self.N, _ = loaded
        self.f = self.state["f"]; F[0] = self.f
        self.doc = ezdxf.readfile(str(edit)); self.msp = self.doc.modelspace()
        self.anchors = PJ.anchors_by_floor(self.state, self.P, self.N)
        floor_of = PJ.floor_finder(self.state)
        self.ent = {}
        byf = defaultdict(list)
        for e in self.msp.query("LINE"):
            if e.dxf.layer != C.ROUTE_LAYER:
                continue
            a, b = (e.dxf.start.x, e.dxf.start.y), (e.dxf.end.x, e.dxf.end.y)
            self.ent[frozenset((K(a), K(b)))] = e
            byf[floor_of(((a[0] + b[0]) / 2, (a[1] + b[1]) / 2))].append((a, b))
        self.branches = []                                         # (floor, outlet anchor, tee point, [exclusive pieces], piece above the tee)
        for fid, al in sorted(self.anchors.items()):
            r = build(byf.get(fid, []), al, self.f)
            up, kids = {}, defaultdict(list)
            for e in r["edges"]:
                if e["level"] == "terminal" and (K(e["pts"][0]), K(e["pts"][1])) in {(K(x["pts"][0]), K(x["pts"][1])) for x in r["edges"] if x["level"] != "terminal"}:
                    continue
                up[K(e["pts"][1])] = (K(e["pts"][0]), e)
                kids[K(e["pts"][0])].append(K(e["pts"][1]))
            boxes = {K(a.xy) for a in al if a.kind == "box"}
            outs = {K(a.xy): a for a in al if a.kind == "outlet"}
            for a in al:
                if a.kind != "outlet" or a.id not in r["connected"] or kids.get(K(a.xy)):
                    continue
                n, pieces = K(a.xy), []
                while n in up:
                    p, e = up[n]
                    pieces.append((p, n))
                    n = p
                    if len(kids[n]) != 1 or n in boxes or n in outs or n == K(self.N.risers[fid]["xy"]):
                        break
                above = up.get(n)
                if pieces and all(frozenset(x) in self.ent for x in pieces) and sum(math.dist(*x) for x in pieces) * self.f >= 0.6:
                    self.branches.append((fid, a, n, pieces, above[1] if above else None))

    def erase(self, pieces):
        for x in pieces:
            e = self.ent.pop(frozenset(x), None)
            if e is not None:
                self.msp.delete_entity(e)

    def line(self, a, b, **attr):
        self.msp.add_line(a, b, dxfattribs=dict({"layer": C.ROUTE_LAYER}, **attr))

    def pline(self, pts, **attr):
        self.msp.add_lwpolyline(pts, dxfattribs=dict({"layer": C.ROUTE_LAYER}, **attr))

    def save(self, path):
        self.doc.saveas(str(path))


def _unit(a, b):
    L = math.dist(a, b) or 1.0
    return ((b[0] - a[0]) / L, (b[1] - a[1]) / L)


def _path(tee, pieces):
    """The erased branch's own way from the tee to the outlet (pieces are listed from the outlet upward)."""
    pts = [tee]
    for p, n in reversed(pieces):
        pts.append(n)
    # someone redrawing a branch does not redraw its jogs of a few millimetres (the bundle's network has them)
    keep = [pts[0]]
    for q in pts[1:-1]:
        if math.dist(q, keep[-1]) * F[0] > 0.06 and math.dist(q, pts[-1]) * F[0] > 0.06:
            keep.append(q)
    return keep + [pts[-1]]


def _elbow(tee, out):
    """An L from the tee to the outlet (as someone clicking three points would draw it)."""
    c = (tee[0], out[1]) if abs(tee[0] - out[0]) > 1e-6 and abs(tee[1] - out[1]) > 1e-6 else None
    return [tee, c, out] if c else [tee, out]


# ---- behaviours. Each returns (expected status, expected change in connected outlets, note) ------------------------

def no_snap(sh, rnd, n=12):
    """Erases branches and redraws them with separate LINEs whose ends are 1-4 cm away from where they should be."""
    for fid, a, tee, pieces, above in rnd.sample(sh.branches, min(n, len(sh.branches))):
        sh.erase(pieces)
        pts = _path(tee, pieces)
        for p, q in zip(pts, pts[1:]):
            j = lambda pt: (pt[0] + rnd.uniform(-0.028, 0.028) / sh.f, pt[1] + rnd.uniform(-0.028, 0.028) / sh.f)
            sh.line(j(p), j(q))
    return "done", 0, "ends 1-4 cm off, separate lines"


def overshoot(sh, rnd, n=12):
    """Redraws branches too long: 2-4 cm past the pipe at one end and 2-4 cm past the outlet at the other."""
    for fid, a, tee, pieces, above in rnd.sample(sh.branches, min(n, len(sh.branches))):
        sh.erase(pieces)
        pts = _path(tee, pieces)
        u0, u1 = _unit(pts[1], pts[0]), _unit(pts[-2], pts[-1])
        d0, d1 = rnd.uniform(0.02, 0.04) / sh.f, rnd.uniform(0.02, 0.04) / sh.f
        pts = [(pts[0][0] + u0[0] * d0, pts[0][1] + u0[1] * d0)] + pts[1:-1] + [(pts[-1][0] + u1[0] * d1, pts[-1][1] + u1[1] * d1)]
        sh.pline(pts)
    return "done", 0, "overshoots of 2-4 cm at both ends, polylines"


def diagonal_onto_a_run(sh, rnd, n=12):
    """Erases branches and draws ONE slanted line from the outlet to the middle of the run above (no vertex there)."""
    done = 0
    for fid, a, tee, pieces, above in rnd.sample(sh.branches, len(sh.branches)):
        if done >= n or above is None or above["level"] == "terminal" or above["zone"] != a.zone or math.dist(*above["pts"]) * sh.f < 1.0:
            continue
        p, q = above["pts"]
        t = rnd.uniform(0.3, 0.7)
        m = (p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t)
        sh.erase(pieces)
        sh.line(m, tuple(a.xy), color=rnd.choice([1, 3, 5]))
        done += 1
    return "done", 0, f"{done} slanted lines ending on the middle of a run, odd colours"


def daisy_chain(sh, rnd, n=6):
    """Erases the branches of two outlets of one zone and feeds the second THROUGH the first with one polyline."""
    byz = defaultdict(list)
    for b in sh.branches:
        byz[(b[0], b[1].zone)].append(b)
    done = 0
    for key in rnd.sample(sorted(byz), len(byz)):
        bs = byz[key]
        if done >= n or len(bs) < 2:
            continue
        b1 = rnd.choice(bs)
        b2 = min((b for b in bs if b is not b1 and b[2] != K(b1[1].xy)), key=lambda b: math.dist(b[1].xy, b1[1].xy), default=None)
        if b2 is None or math.dist(b1[1].xy, b2[1].xy) * sh.f > 6 or set(b1[3]) & set(b2[3]) or b2[2] in {x[1] for x in b1[3]} or b1[2] in {x[1] for x in b2[3]}:
            continue
        sh.erase(b1[3]); sh.erase(b2[3])
        sh.pline(_elbow(b1[2], tuple(b1[1].xy)) + _elbow(tuple(b1[1].xy), tuple(b2[1].xy))[1:])
        done += 1
    return "done", 0, f"{done} pairs of outlets fed in a chain, the pipe running on through the first"


def many_clicks(sh, rnd, n=12):
    """Redraws branches as polylines with needless extra points and a small jog, ends 1-3 cm off."""
    for fid, a, tee, pieces, above in rnd.sample(sh.branches, min(n, len(sh.branches))):
        sh.erase(pieces)
        pts = _path(tee, pieces)
        dense = [pts[0]]
        for p, q in zip(pts, pts[1:]):
            k = rnd.randint(1, 3) if math.dist(p, q) * sh.f >= 0.5 else 0      # nobody clicks three times inside 2 cm
            for i in range(1, k + 1):
                t = i / (k + 1)
                w = rnd.uniform(-0.03, 0.03) / sh.f
                u = _unit(p, q)
                dense.append((p[0] + (q[0] - p[0]) * t - u[1] * w, p[1] + (q[1] - p[1]) * t + u[0] * w))
            dense.append(q)
        j = rnd.uniform(0.01, 0.03) / sh.f
        dense[0] = (dense[0][0] + j, dense[0][1] - j); dense[-1] = (dense[-1][0] - j, dense[-1][1] + j)
        sh.pline(dense)
    return "done", 0, "wobbly polylines with extra points, ends 1-3 cm off"


def connect_todo(sh, rnd, n=99):
    """Connects every outlet the application left without a pipe, sloppily (ends up to 3 cm off), to its own zone."""
    piped = {b[1].id for b in sh.branches}
    added = 0
    floor_of = PJ.floor_finder(sh.state)
    byf = defaultdict(list)
    for k in sh.ent:
        a, b = tuple(k)
        byf[floor_of(((a[0] + b[0]) / 2, (a[1] + b[1]) / 2))].append((a, b))
    for fid, al in sorted(sh.anchors.items()):
        r = build(byf.get(fid, []), al, sh.f)
        for a in al:
            if a.kind != "outlet" or a.id in r["connected"]:
                continue
            own = [e for e in r["edges"] if e["zone"] == a.zone and e["level"] == "zone"]
            if not own:
                continue
            node = min((p for e in own for p in e["pts"]), key=lambda p: math.dist(p, a.xy))
            pts = _elbow(node, tuple(a.xy))
            j = lambda pt: (pt[0] + rnd.uniform(-0.03, 0.03) / sh.f * 0.7, pt[1] + rnd.uniform(-0.03, 0.03) / sh.f * 0.7)
            sh.pline([j(pts[0])] + pts[1:-1] + [j(pts[-1])])
            added += 1
    return "done", added, f"{added} outlets connected by hand, ends up to 3 cm off"


def stretch_a_corner(sh, rnd, n=10):
    """Grip-moves corners: both lines meeting at a corner are dragged 20-40 cm (the route really changes)."""
    deg = defaultdict(list)
    for k in sh.ent:
        for p in k:
            deg[p].append(k)
    anchors = {K(a.xy) for al in sh.anchors.values() for a in al}
    corners = [p for p, ks in sorted(deg.items()) if len(ks) == 2 and p not in anchors]
    moved = 0
    for p in rnd.sample(corners, min(n * 3, len(corners))):
        if moved >= n:
            break
        ks = deg[p]
        if any(k not in sh.ent for k in ks):
            continue
        d = (rnd.choice([-1, 1]) * rnd.uniform(0.2, 0.4) / sh.f, rnd.choice([-1, 1]) * rnd.uniform(0.2, 0.4) / sh.f)
        new = (p[0] + d[0], p[1] + d[1])
        for k in ks:
            e = sh.ent.pop(k)
            o = next(x for x in k if x != p)
            if K((e.dxf.start.x, e.dxf.start.y)) == p:
                e.dxf.start = new
            else:
                e.dxf.end = new
            sh.ent[frozenset((K(new), o))] = e
        moved += 1
    return "done", 0, f"{moved} corners dragged 20-40 cm"


def big_gap(sh, rnd, n=1):
    """Leaves one branch 8-25 cm short of the pipe: must stop the calculation and point at the place."""
    fid, a, tee, pieces, above = rnd.choice(sh.branches)
    sh.erase(pieces)
    pts = _elbow(tee, tuple(a.xy))
    u = _unit(pts[0], pts[1]); d = rnd.uniform(0.14, 0.30) / sh.f
    sh.pline([(pts[0][0] + u[0] * d - u[1] * d, pts[0][1] + u[1] * d + u[0] * d)] + pts[1:])
    return "problems-or-joined", 0, f"one branch started {round(d * sh.f * 141)} cm away from its pipe (outlet {a.id})"


def fillet(sh, rnd, n=1):
    """Rounds a corner with an arc (FILLET): must stop the calculation."""
    fid, a, tee, pieces, above = rnd.choice(sh.branches)
    p = tuple(a.xy)
    sh.msp.add_arc(center=(p[0] + 0.3 / sh.f, p[1] + 0.3 / sh.f), radius=0.3 / sh.f, start_angle=180, end_angle=270, dxfattribs={"layer": C.ROUTE_LAYER})
    return "problems", None, "an arc on the route layer"


def erase_a_trunk_piece(sh, rnd, n=1):
    """Erases one piece of a run that feeds several outlets and forgets to redraw it: must stop the calculation."""
    cand = [b for b in sh.branches if b[4] is not None and b[4]["level"] != "terminal" and frozenset((K(b[4]["pts"][0]), K(b[4]["pts"][1]))) in sh.ent]
    b = rnd.choice(cand)
    sh.erase([(K(b[4]["pts"][0]), K(b[4]["pts"][1]))])
    return "problems", None, "a piece of a run erased and not redrawn"


def wrong_layer(sh, rnd, n=3):
    """Redraws branches on layer 0: they are not read; the outlets are listed as without a pipe, nothing is guessed."""
    bs = rnd.sample(sh.branches, min(n, len(sh.branches)))
    for fid, a, tee, pieces, above in bs:
        sh.erase(pieces)
        sh.msp.add_lwpolyline(_elbow(tee, tuple(a.xy)), dxfattribs={"layer": "0"})
    return "done", -len(bs), f"{len(bs)} branches redrawn on layer 0"


READ_ONLY = bool(os.environ.get("CAMPAIGN_READ_ONLY"))
ONLY = [x for x in os.environ.get("CAMPAIGN_ONLY", "").split(",") if x]
BEHAVIOURS = [no_snap, overshoot, diagonal_onto_a_run, daisy_chain, many_clicks, connect_todo, stretch_a_corner, wrong_layer, big_gap, fillet, erase_a_trunk_piece]


def main(run_dir, arch, work, seeds=(1, 2, 3)):
    work = Path(work); work.mkdir(parents=True, exist_ok=True)
    loaded = PJ.load_run(run_dir)
    state, P, N, book = loaded
    edit = work / "EDIT.dxf"
    if not edit.exists():
        dxf_io.export_edit(arch, edit, state["f"], N, PJ.anchors_by_floor(state, P, N))
    base, _ = RUN.read(run_dir, edit, loaded=loaded)
    rows, t00 = [], time.time()
    for beh in BEHAVIOURS:
        if ONLY and beh.__name__ not in ONLY:
            continue
        for seed in seeds:
            rnd = random.Random(seed * 1000 + len(beh.__name__))
            sh = Sheet(edit, loaded)
            want, delta, note = beh(sh, rnd)
            name = f"{beh.__name__}-{seed}"
            edited = work / f"{name}.dxf"
            sh.save(edited)
            out = work / name
            shutil.rmtree(out, ignore_errors=True)
            t = time.time()
            if want == "problems-or-joined":
                # the end may land on another pipe of the same zone (then it IS joined, and must be proven in the final
                # drawing like any other); otherwise the calculation must stop
                quick = RUN.read(run_dir, edited, loaded=loaded)[0]
                want = "problems" if quick["status"] == "problems" else "done"
            if READ_ONLY:
                rep = RUN.read(run_dir, edited, loaded=loaded)[0]
                rep["status"] = "done" if rep["status"] == "readable" else rep["status"]
                want_n = None if delta is None else base["outlets_with_pipe"] + delta
                ok = rep["status"] == want and (want == "problems" or want_n is None or rep["outlets_with_pipe"] == want_n)
                print(("PASS " if ok else "FAIL ") + json.dumps({"case": name, "what": note, "expected": want, "status": rep["status"], "with_pipe": rep["outlets_with_pipe"],
                                                               "blocking": rep["blocking_counts"], "notices": rep["notice_counts"]}, ensure_ascii=False), flush=True)
                rows.append({"ok": ok}); edited.unlink(); continue
            rep = RUN.recalc(run_dir, arch, edited, out, log=lambda *m: None)
            row = {"case": name, "what": note, "expected": want, "status": rep["status"], "with_pipe": rep["outlets_with_pipe"],
                   "base_with_pipe": base["outlets_with_pipe"], "blocking": rep["blocking_counts"], "notices": rep["notice_counts"], "s": round(time.time() - t)}
            ok = rep["status"] == want
            if want == "done" and ok:
                ok = rep["outlets_with_pipe"] == base["outlets_with_pipe"] + delta
                v = {x["demand"]: x for x in json.loads((out / "validation.json").read_text())["demands"]}
                net = json.loads((out / "network.json").read_text())
                piped = {e["demand"] for fn in net["floors"].values() for e in fn["edges"] if e["level"] == "terminal"}
                loose = sorted(d for d in piped if v[d]["final"] in ("unconnected", "blocked by a constraint"))
                row["final_drawing"] = {"outlets_drawn": len(piped), "not_reaching_the_source": len(loose),
                                        "crossing_structure_or_closed_space": sum(1 for d in piped if v[d]["final"] == "invalid connection")}
                row["workbook_agrees_with_drawing"] = rep["validation"].get("excel_dxf_consistency")
                ok = ok and not loose and len(piped) == rep["outlets_with_pipe"] and row["workbook_agrees_with_drawing"] is not False
            elif want == "problems" and ok:
                ok = not (out / "validation.json").exists()                 # nothing was calculated
            row["ok"] = ok
            rows.append(row)
            print(("PASS " if ok else "FAIL ") + json.dumps(row, ensure_ascii=False), flush=True)
            edited.unlink()
            for big in list(out.glob("*.dxf")) + list(out.glob("*.pkl")):
                big.unlink()
    summary = {"cases": len(rows), "passed": sum(r["ok"] for r in rows), "seconds": round(time.time() - t00), "rows": rows}
    (work / f"campaign{'-' + '-'.join(ONLY) if ONLY else ''}.json").write_text(json.dumps(summary, indent=1, ensure_ascii=False))
    print(f"{summary['passed']} of {summary['cases']} cases passed in {summary['seconds']} s")
    return 0 if summary["passed"] == summary["cases"] else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1], sys.argv[2], sys.argv[3], tuple(int(x) for x in sys.argv[4].split(",")) if len(sys.argv) > 4 else (1, 2, 3)))
