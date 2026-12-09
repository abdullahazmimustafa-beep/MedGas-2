"""Blind acceptance tests of medgas-recalc 0.3 through the runner (job.py) only: no product code is imported.

Drawings are made by gen_drawings.py (unmarked hospitals with own layouts and names). Needs ezdxf and the bundles zips.
"""
import json
import math
import shutil
import subprocess
import sys
from pathlib import Path

import ezdxf
import pytest

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
sys.path.insert(0, str(HERE))
import gen_drawings as gen  # noqa: E402

JOB = REPO / "app" / "runner" / "job.py"
BUNDLE_PY = REPO / "app" / "runner" / "bundle.py"
SAMPLE = REPO / "app" / "build" / "ci" / "sample-8-outlets.dxf"
TOL = 1e-6


# ------------------------------------------------------------------ plumbing
@pytest.fixture(scope="session")
def bundles(tmp_path_factory):
    root = tmp_path_factory.mktemp("bundles")
    for z in ("medgas-architect-v4.0", "medgas-recalc-0.3", "medgas-recalc-0.2"):
        p = subprocess.run([sys.executable, str(BUNDLE_PY), "install", str(REPO / "bundles" / (z + ".zip")), str(root)],
                           capture_output=True, text=True)
        assert p.returncode == 0 and '"ok": true' in p.stdout, p.stdout + p.stderr
    return {"arch": root / "medgas-architect" / "4.0", "r03": root / "medgas-recalc" / "0.3", "r02": root / "medgas-recalc" / "0.2"}


class Runner:
    def __init__(self, work, bundles):
        self.work, self.b, self.n = Path(work), bundles, 0

    def job(self, kind, out, drawing, unit, **extra):
        self.n += 1
        spec = {"kind": kind, "bundle_dir": str(self.b["arch"]), "drawing": str(drawing), "out": str(out), "unit": unit,
                "beds": None, "agent": "none", "cache_dir": str(self.work / "cache"), "app_version": "acc",
                "run_id": f"acc{self.n}"}
        spec.update(extra)
        sp = self.work / f"spec{self.n}.json"
        sp.write_text(json.dumps(spec))
        p = subprocess.run([sys.executable, str(JOB), str(sp)], capture_output=True, text=True)
        last = p.stdout.strip().splitlines()[-1] if p.stdout.strip() else ""
        assert last.startswith("MEDGAS-RESULT "), f"no result line:\n{p.stdout[-1500:]}\n{p.stderr[-1500:]}"
        res = json.loads(last[len("MEDGAS-RESULT "):])
        assert json.loads((Path(out) / "job-result.json").read_text())["status"] == res["status"]
        return res

    def draw(self, drawing, out, unit):
        return self.job("draw", out, drawing, unit)

    def edit(self, drawing, from_out, out, unit, helper="r03", name="edit.dxf"):
        return self.job("edit", out, drawing, unit, helper_dir=str(self.b[helper]), from_out=str(from_out), edit_name=name)

    def recalc(self, drawing, from_out, edited, out, unit, helper="r03"):
        return self.job("recalc", out, drawing, unit, helper_dir=str(self.b[helper]), from_out=str(from_out), edited=str(edited))


def calc_signature(run_dir):
    """Per gas: sorted (demands, flow, diameter); the room/zone label is left out (README: a room branch reads back as a zone branch) of every pipe section, and total drawn length."""
    c = json.loads((Path(run_dir) / "calculation.json").read_text())
    sig, length = {}, {}
    for gas, g in c["gases"].items():
        rows = g["rows"]
        sig[gas] = sorted((tuple(sorted(r["demands"])), r["flow_lpm"], r.get("diameter_mm")) for r in rows)
        length[gas] = sum(r["drawn_m"] for r in rows)
    return sig, length


def fed_demands(run_dir):
    c = json.loads((Path(run_dir) / "calculation.json").read_text())
    out = {}
    for gas, g in c["gases"].items():
        out[gas] = sorted({d for r in g["rows"] for d in r["demands"]})
    return out


def report(run_dir):
    return json.loads((Path(run_dir) / "recalc-report.json").read_text())


# ------------------------------------------------------------------ drawings and runs
DRAWINGS = {
    "hospital_a_m": (gen.make_hospital_a, "m"),
    "hospital_b_mm": (gen.make_hospital_b_mm, "mm"),
    "hospital_c_two_floors": (gen.make_hospital_c_two_floors, "m"),
}


@pytest.fixture(scope="session")
def work(tmp_path_factory):
    return tmp_path_factory.mktemp("acc")


@pytest.fixture(scope="session")
def runner(work, bundles):
    return Runner(work, bundles)


@pytest.fixture(scope="session")
def runs(work, runner):
    """draw + edit for each generated drawing."""
    out = {}
    for name, (make, unit) in DRAWINGS.items():
        dxf = work / f"{name}.dxf"
        make(dxf)
        d = runner.draw(dxf, work / f"{name}_draw", unit)
        out[name] = {"dxf": dxf, "unit": unit, "draw": d, "draw_dir": work / f"{name}_draw"}
        if d["status"] == "done":
            e = runner.edit(dxf, work / f"{name}_draw", work / f"{name}_edit", unit)
            out[name]["edit"] = e
            out[name]["edit_file"] = work / f"{name}_edit" / "edit.dxf"
    return out


# ------------------------------------------------------------------ edit-file helpers (ezdxf only)
def _pts(doc, layer):
    return [tuple(e.dxf.location)[:2] for e in doc.modelspace() if e.dxf.layer == layer and e.dxftype() == "POINT"]


def _lines(doc):
    return [e for e in doc.modelspace() if e.dxftype() == "LINE" and e.dxf.layer == "MG-ROUTE"]


def _near(a, b, eps):
    return math.hypot(a[0] - b[0], a[1] - b[1]) <= eps


def _scale(doc, fallback_unit):
    """drawing units per metre"""
    u = doc.units
    return {6: 1.0, 4: 1000.0, 5: 100.0}.get(u, 1000.0 if fallback_unit == "mm" else 1.0)


def _ends(l):
    return tuple(l.dxf.start)[:2], tuple(l.dxf.end)[:2]


def _touching(lines, p, eps, skip=None):
    return [m for m in lines if m is not skip and any(_near(e, p, eps) for e in _ends(m))]


def find_stub(doc, eps):
    """An outlet with exactly one route line ending on it (its connection stub); returns (outlet, joint end, line)."""
    lines = _lines(doc)
    for o in sorted(_pts(doc, "MG-OUTLET")):
        ls = _touching(lines, o, eps)
        if len(ls) != 1:
            continue
        s, e = _ends(ls[0])
        a = e if _near(s, o, eps) else s
        if _touching(lines, a, eps, skip=ls[0]):
            return o, a, ls[0]
    return None


def find_dead_branch(doc, eps):
    """An outlet fed by a branch of two pieces (its stub, then one piece) that ends at a joint of the network and carries nothing else.
    Returns (outlet, [the two lines])."""
    lines = _lines(doc)
    outs = _pts(doc, "MG-OUTLET")
    for o in sorted(outs):
        ls = _touching(lines, o, eps)
        if len(ls) != 1:
            continue
        stub = ls[0]
        s, e = _ends(stub)
        a = e if _near(s, o, eps) else s
        nxt = _touching(lines, a, eps, skip=stub)
        if len(nxt) != 1:
            continue
        m = nxt[0]
        ms, me = _ends(m)
        b = me if _near(ms, a, eps) else ms
        if len(_touching(lines, b, eps, skip=m)) < 2:
            continue
        # nothing else may hang on the piece: no other outlet along it (one at its far joint stays fed from there)
        kk = eps / 0.001
        busy = any(p != o and _dist_seg(p, ms, me) < 0.3 * kk and math.dist(p, b) > 0.3 * kk for p in outs)
        if not busy and math.dist(ms, me) > 0.5 * (eps / 0.001):
            return o, [stub, m]
    return None


def _dist_seg(p, a, b):
    ax, ay = a
    bx, by = b
    dx, dy = bx - ax, by - ay
    t = max(0.0, min(1.0, ((p[0] - ax) * dx + (p[1] - ay) * dy) / (dx * dx + dy * dy)))
    return math.hypot(p[0] - ax - t * dx, p[1] - ay - t * dy)


def find_long_piece(doc, eps, min_len):
    """The longest route piece whose two ends both join other pieces (a piece in the middle of the network)."""
    best = None
    for l in _lines(doc):
        s, e = _ends(l)
        n = math.dist(s, e)
        if n < min_len or not _touching(_lines(doc), s, eps, skip=l) or not _touching(_lines(doc), e, eps, skip=l):
            continue
        key = (n, -s[0], -s[1])
        if best is None or key > best[0]:
            best = (key, l, s, e)
    return best and (best[1], best[2], best[3])


def total_len(doc):
    return sum(math.dist(tuple(l.dxf.start)[:2], tuple(l.dxf.end)[:2]) for l in _lines(doc))


def copy_edit(src, dst):
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy(src, dst)
    return ezdxf.readfile(dst)


def add_route(doc, p, q):
    doc.modelspace().add_line((p[0], p[1], 0), (q[0], q[1], 0), dxfattribs={"layer": "MG-ROUTE"})


def ok_runs(runs, names=None):
    names = names or list(DRAWINGS)
    return [n for n in names if runs[n]["draw"]["status"] == "done"]


# ------------------------------------------------------------------ tests
def test_draw_is_auto_planned_and_all_drawings_work(runs):
    for n, r in runs.items():
        assert r["draw"]["status"] == "done", (n, r["draw"].get("message"))
        assert r["draw"]["mode"] == "auto-planned", n
        assert r["draw"]["outlets"]["routed"] >= 3, (n, r["draw"]["outlets"])


@pytest.mark.parametrize("name", list(DRAWINGS))
def test_edit_file_written_for_auto_planned_run(runs, name):
    r = runs[name]
    assert r["draw"]["status"] == "done"
    e = r["edit"]
    assert e["status"] == "edit-ready", e
    doc = ezdxf.readfile(r["edit_file"])
    assert len(_lines(doc)) > 0 and len(_pts(doc, "MG-OUTLET")) == r["draw"]["outlets"]["marked"]
    assert len(_pts(doc, "MG-RISER")) >= 1 and len(_pts(doc, "MG-SOURCE")) >= 1 and len(_pts(doc, "MG-BOX")) >= 1
    for l in ("MG-OUTLET", "MG-BOX", "MG-RISER", "MG-SOURCE"):
        assert doc.layers.get(l).is_locked(), l
    assert not doc.layers.get("MG-ROUTE").is_locked()


@pytest.mark.parametrize("name", list(DRAWINGS))
def test_untouched_edit_recalc_equals_draw(runs, runner, work, name):
    r = runs[name]
    assert r["draw"]["status"] == "done"
    out = work / f"{name}_untouched"
    res = runner.recalc(r["dxf"], r["draw_dir"], r["edit_file"], out, r["unit"])
    assert res["status"] == "done", res.get("message")
    rep = report(out)
    d_out = r["draw"]["outlets"]
    assert rep["blocking"] == []
    assert rep["outlets_without_pipe"] == d_out["marked"] - d_out["routed"]   # the draw's own unrouted outlets stay reported
    assert rep["connected_by_the_engineer"] == 0 and rep["disconnected_by_the_engineer"] == 0
    s0, l0 = calc_signature(r["draw_dir"])
    s1, l1 = calc_signature(out)
    assert s1 == s0
    for g in l0:
        assert l1[g] == pytest.approx(l0[g], abs=0.05), g
    assert res["outlets"] == r["draw"]["outlets"] or res["outlets"]["routed"] == r["draw"]["outlets"]["routed"]
    assert res["pressure_within_limit"] == r["draw"]["pressure_within_limit"]


def test_recalc_is_repeatable(runs, runner, work):
    n = ok_runs(runs)[0]
    r = runs[n]
    a = runner.recalc(r["dxf"], r["draw_dir"], r["edit_file"], work / "rep1", r["unit"])
    b = runner.recalc(r["dxf"], r["draw_dir"], r["edit_file"], work / "rep2", r["unit"])
    assert (work / "rep1" / "calculation.json").read_bytes() == (work / "rep2" / "calculation.json").read_bytes()
    assert a["status"] == b["status"] == "done"


def detour(doc, k, metres=1.2):
    """Erase the longest mid-network piece and draw a bent route between the same two joints."""
    found = find_long_piece(doc, 0.001 * k, 1.5 * k)
    assert found, "no suitable piece in the generated edit file (test setup)"
    old, a, b = found
    dx, dy = b[0] - a[0], b[1] - a[1]
    L = math.hypot(dx, dy)
    m = (a[0] + dx / 2 - dy / L * metres * k, a[1] + dy / 2 + dx / L * metres * k)
    doc.modelspace().delete_entity(old)
    add_route(doc, a, m)
    add_route(doc, m, b)
    return a, b


@pytest.mark.parametrize("name", ["hospital_a_m", "hospital_b_mm", "hospital_c_two_floors"])
def test_engineer_reroute_changes_length_and_keeps_outlets_fed(runs, runner, work, name):
    r = runs[name]
    f = work / f"{name}_rr" / "edit-rr.dxf"
    doc = copy_edit(r["edit_file"], f)
    k = _scale(doc, r["unit"])
    before = total_len(doc)
    detour(doc, k)
    assert total_len(doc) > before
    doc.saveas(f)
    out = work / f"{name}_rr_out"
    res = runner.recalc(r["dxf"], r["draw_dir"], f, out, r["unit"])
    assert res["status"] == "done", (res.get("message"), res.get("recalc", {}).get("blocking"))
    rep = report(out)
    d_out = r["draw"]["outlets"]
    assert rep["outlets_without_pipe"] == d_out["marked"] - d_out["routed"]
    s0, l0 = calc_signature(r["draw_dir"])
    s1, l1 = calc_signature(out)
    assert sum(l1.values()) > sum(l0.values()) + 0.5          # lengths follow his longer route
    assert fed_demands(out) == fed_demands(r["draw_dir"])      # every outlet is still fed, on every gas it had
    assert rep["outlets_with_pipe"] == d_out["routed"]


def test_reroute_ending_in_the_middle_of_a_pipe(runs, runner, work):
    """The engineer erases an outlet's stub and redraws it to a point in the middle of the neighbouring pipe (no vertex there)."""
    r = runs["hospital_a_m"]
    f = work / "tmid" / "edit.dxf"
    doc = copy_edit(r["edit_file"], f)
    k = _scale(doc, r["unit"])
    o, a, old = find_stub(doc, 0.001 * k)
    nb = max((m for m in _touching(_lines(doc), a, 0.001 * k, skip=old)), key=lambda m: math.dist(*_ends(m)))
    s, e = _ends(nb)
    far = e if _near(s, a, 0.001 * k) else s
    t = min(0.5 * k / math.dist(a, far), 0.5)
    p = (a[0] + (far[0] - a[0]) * t, a[1] + (far[1] - a[1]) * t)
    before = total_len(doc)
    doc.modelspace().delete_entity(old)
    add_route(doc, o, p)
    doc.saveas(f)
    res = runner.recalc(r["dxf"], r["draw_dir"], f, work / "tmid_out", r["unit"])
    rep = report(work / "tmid_out")
    assert res["status"] == "done", (res.get("message"), rep.get("blocking"))
    assert rep["outlets_without_pipe"] == r["draw"]["outlets"]["marked"] - r["draw"]["outlets"]["routed"]
    assert fed_demands(work / "tmid_out") == fed_demands(r["draw_dir"])
    assert calc_signature(work / "tmid_out")[1] != calc_signature(r["draw_dir"])[1]   # his (different) stub length counts


@pytest.mark.parametrize("name", ["hospital_a_m", "hospital_b_mm", "hospital_c_two_floors"])
def test_outlet_left_unconnected_is_reported_not_fed(runs, runner, work, name):
    r = runs[name]
    f = work / f"{name}_un" / "edit-un.dxf"
    doc = copy_edit(r["edit_file"], f)
    k = _scale(doc, r["unit"])
    found = find_dead_branch(doc, 0.001 * k)
    if not found:
        pytest.skip("no outlet on a private branch in this generated run (test setup)")
    o, olds = found
    for old in olds:
        doc.modelspace().delete_entity(old)
    doc.saveas(f)
    out = work / f"{name}_un_out"
    res = runner.recalc(r["dxf"], r["draw_dir"], f, out, r["unit"])
    assert res["status"] == "done", (res.get("message"), res.get("recalc", {}).get("blocking"))
    rep = report(out)
    d_out = r["draw"]["outlets"]
    assert rep["outlets_without_pipe"] == d_out["marked"] - d_out["routed"] + 1
    assert rep["disconnected_by_the_engineer"] == 1
    assert rep["notices"] or rep["notice_counts"], "the missing connection is not listed in the notices"
    assert "disconnected" in res["message"].lower() or "without" in res["message"].lower() or "no pipe" in res["message"].lower() \
        or "1 disconnected" in res["message"].lower() or "disconnect" in json.dumps(res).lower()
    before, after = fed_demands(r["draw_dir"]), fed_demands(out)
    lost = sum(len(set(before[g]) - set(after.get(g, []))) for g in before)
    assert lost >= 1                                                    # the outlet is not counted as fed...
    assert all(not (set(after.get(g, [])) - set(before[g])) for g in before)   # ...and nothing new appears
    assert res["outlets"]["routed"] == d_out["routed"] - 1
    assert sum(calc_signature(out)[1].values()) < sum(calc_signature(r["draw_dir"])[1].values())


def _short_gap(runs, runner, work, tag, gap_m, name="hospital_a_m"):
    """Erase the longest mid-network piece and redraw it so that it stops gap_m short of the joint it should reach."""
    r = runs[name]
    f = work / tag / "edit.dxf"
    doc = copy_edit(r["edit_file"], f)
    k = _scale(doc, r["unit"])
    old, a, b = find_long_piece(doc, 0.001 * k, 1.5 * k)
    L = math.dist(a, b)
    end = (b[0] - (b[0] - a[0]) / L * gap_m * k, b[1] - (b[1] - a[1]) / L * gap_m * k)
    doc.modelspace().delete_entity(old)
    add_route(doc, a, end)
    doc.saveas(f)
    res = runner.recalc(r["dxf"], r["draw_dir"], f, work / (tag + "_out"), r["unit"])
    return r, res, report(work / (tag + "_out"))


def test_line_stopping_5cm_short_is_joined(runs, runner, work):
    r, res, rep = _short_gap(runs, runner, work, "gap5", 0.05)
    assert res["status"] == "done", (res.get("message"), rep.get("blocking"))
    d_out = r["draw"]["outlets"]
    assert rep["outlets_without_pipe"] == d_out["marked"] - d_out["routed"]
    assert fed_demands(work / "gap5_out") == fed_demands(r["draw_dir"])
    assert rep["notices"], "the joined gap should be logged"


def test_line_stopping_30cm_short_is_never_silently_fed(runs, runner, work):
    r, res, rep = _short_gap(runs, runner, work, "gap30", 0.30)
    if res["status"] == "done":
        # acceptable only if what lost its gas is reported as not connected
        assert rep["outlets_without_pipe"] > r["draw"]["outlets"]["marked"] - r["draw"]["outlets"]["routed"]
        assert fed_demands(work / "gap30_out") != fed_demands(r["draw_dir"])
    else:
        assert rep["blocking"], "stopped without telling why"
        assert any("NEAR_MISS" in json.dumps(x) for x in rep["blocking"]), rep["blocking"]


def test_edit_file_saved_in_another_folder_and_version(runs, runner, work):
    r = runs["hospital_a_m"]
    dst = work / "Another folder (copy)" / "الملف المعدل.dxf"
    doc = copy_edit(r["edit_file"], dst)
    res = runner.recalc(r["dxf"], r["draw_dir"], dst, work / "elsewhere_out", r["unit"])
    assert res["status"] == "done", (res.get("message"), res.get("recalc", {}).get("blocking"))
    s0, _ = calc_signature(r["draw_dir"])
    s1, _ = calc_signature(work / "elsewhere_out")
    assert s0 == s1
    assert (r["edit_file"]).exists()          # the original edit file is untouched
    assert (r["draw_dir"] / "calculation.json").exists()


def test_edit_file_resaved_by_cad_as_r2000_still_reads(runs, runner, work):
    r = runs["hospital_a_m"]
    f = work / "r2000" / "edit.dxf"
    doc = copy_edit(r["edit_file"], f)
    doc.header["$ACADVER"] = "AC1015"
    doc.dxfversion = "AC1015"
    f2 = work / "r2000" / "edit2000.dxf"
    try:
        doc.saveas(f2)
    except Exception as ex:   # the CAD downgrade is not possible with this library: test setup, not product
        pytest.skip(f"cannot downgrade with ezdxf: {ex}")
    res = runner.recalc(r["dxf"], r["draw_dir"], f2, work / "r2000_out", r["unit"])
    assert res["status"] == "done", (res.get("message"), res.get("recalc", {}).get("blocking"))
    assert calc_signature(work / "r2000_out")[0] == calc_signature(r["draw_dir"])[0]


def test_moved_outlet_marker_is_refused_not_guessed(runs, runner, work):
    """MG-OUTLET markers are locked; if one is moved by a tool that ignores the lock the result must stop, not guess."""
    r = runs["hospital_a_m"]
    f = work / "moved" / "edit.dxf"
    doc = copy_edit(r["edit_file"], f)
    k = _scale(doc, r["unit"])
    for e in doc.modelspace():
        if e.dxftype() == "POINT" and e.dxf.layer == "MG-OUTLET":
            x, y, z = e.dxf.location
            e.dxf.location = (x + 0.5 * k, y, z)
            break
    doc.saveas(f)
    res = runner.recalc(r["dxf"], r["draw_dir"], f, work / "moved_out", r["unit"])
    assert res["status"] != "done", "a moved outlet marker was accepted"


@pytest.mark.parametrize("rr", [False, True])
def test_marked_sample_0_3_equals_0_2(runner, work, rr, bundles):
    sample = work / "sample.dxf"
    if not sample.exists():
        shutil.copy(SAMPLE, sample)
    d = work / "sample_draw"
    if not d.exists():
        res = runner.draw(sample, d, "m")
        assert res["status"] == "done" and res["mode"] == "equipment", res.get("message")
    outs = {}
    for h in ("r02", "r03"):
        e = work / f"sample_edit_{h}_{rr}"
        er = runner.edit(sample, d, e, "m", helper=h)
        assert er["status"] == "edit-ready"
        f = e / "edit.dxf"
        if rr:
            doc = ezdxf.readfile(f)
            k = _scale(doc, "m")
            detour(doc, k, 0.8)
            f = e / "edit-rr.dxf"
            doc.saveas(f)
        out = work / f"sample_rc_{h}_{rr}"
        res = runner.recalc(sample, d, f, out, "m", helper=h)
        outs[h] = (res, out)
    for fn in ("calculation.json", "network.json", "plan.json", "validation.json"):
        assert (outs["r02"][1] / fn).read_bytes() == (outs["r03"][1] / fn).read_bytes(), fn
    for key in ("status", "outlets", "pressure_within_limit", "message"):
        assert outs["r02"][0].get(key) == outs["r03"][0].get(key), key
    a, b = report(outs["r02"][1]), report(outs["r03"][1])
    for key in ("route_pieces_read", "outlets", "outlets_with_pipe", "outlets_without_pipe", "blocking", "notices", "validation"):
        assert a[key] == b[key], key


def test_reroute_drawn_as_one_polyline_and_run_folder_untouched(runs, runner, work):
    """CAD users draw the new route as one polyline; the draw's own run folder must not change."""
    import hashlib
    r = runs["hospital_a_m"]
    snap = lambda: {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(r["draw_dir"].iterdir()) if p.is_file()}
    before_files = snap()
    f = work / "poly" / "edit.dxf"
    doc = copy_edit(r["edit_file"], f)
    k = _scale(doc, r["unit"])
    old, a, b = find_long_piece(doc, 0.001 * k, 1.5 * k)
    dx, dy = b[0] - a[0], b[1] - a[1]
    L = math.hypot(dx, dy)
    m = (a[0] + dx / 2 - dy / L * 1.0 * k, a[1] + dy / 2 + dx / L * 1.0 * k)
    doc.modelspace().delete_entity(old)
    doc.modelspace().add_lwpolyline([a, m, b], dxfattribs={"layer": "MG-ROUTE"})
    doc.saveas(f)
    res = runner.recalc(r["dxf"], r["draw_dir"], f, work / "poly_out", r["unit"])
    rep = report(work / "poly_out")
    assert res["status"] == "done", (res.get("message"), rep.get("blocking"))
    assert fed_demands(work / "poly_out") == fed_demands(r["draw_dir"])
    assert sum(calc_signature(work / "poly_out")[1].values()) > sum(calc_signature(r["draw_dir"])[1].values()) + 0.5
    assert snap() == before_files
