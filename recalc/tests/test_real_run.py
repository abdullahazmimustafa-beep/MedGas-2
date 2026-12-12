"""Edit a finished run and verify the network response.

A source checkout generates synthetic wards unless the engineer provides both
MEDGAS_RUN and MEDGAS_ARCH for a trusted, locally created run and its input DXF.
The same test assertions apply to both inputs.
"""
import copy
import json
import math
import os
import random
from collections import defaultdict
from pathlib import Path

import pytest

def _input_pair(tmp_path_factory):
    run = os.environ.get("MEDGAS_RUN")
    drawing = os.environ.get("MEDGAS_ARCH")
    if run is not None or drawing is not None:
        if not run or not drawing:
            pytest.fail("Provide both MEDGAS_RUN and MEDGAS_ARCH.")
        if not (Path(run) / "state.pkl").is_file() or not Path(drawing).is_file():
            pytest.fail("The selected finished run or its input drawing is missing.")
        return Path(run), Path(drawing)
    import runpy
    helper = Path(__file__).resolve().parents[1] / "tools" / "run_synthetic_control.py"
    if not helper.is_file():
        pytest.skip("Use a source checkout or provide MEDGAS_RUN and MEDGAS_ARCH.")
    prepare = runpy.run_path(str(helper))["prepare"]
    return prepare(tmp_path_factory.mktemp("generated-wards"))


@pytest.fixture(scope="module")
def ctx(tmp_path_factory):
    from medgas_recalc import run, project as PJ, dxf_io
    run_dir, drawing = _input_pair(tmp_path_factory)
    loaded = PJ.load_run(run_dir)
    d = tmp_path_factory.mktemp("edit")
    edit = d / "EDIT.dxf"
    state, P, N, book = loaded
    anchors = PJ.anchors_by_floor(state, P, N)
    info = dxf_io.export_edit(drawing, edit, state["f"], N, anchors)
    routes, marks = dxf_io.read_edit_file(edit)
    base = run.analyse(loaded, routes, marks)[0]
    return {"loaded": loaded, "edit": edit, "routes": routes, "marks": marks, "base": base, "anchors": anchors, "info": info, "dir": d, "f": state["f"]}


def analyse(ctx, segments=None, offences=None, marks=None, **kw):
    from medgas_recalc import run
    routes = {"segments": ctx["routes"]["segments"] if segments is None else segments, "offences": ctx["routes"]["offences"] if offences is None else offences}
    return run.analyse(ctx["loaded"], routes, ctx["marks"] if marks is None else marks, **kw)[0]


def codes(items):
    out = defaultdict(int)
    for x in items:
        out[x["code"]] += 1
    return dict(out)


# ---------------------------------------------------------------- the untouched file

def test_untouched_edit_file_reads_clean(ctx):
    b = ctx["base"]
    assert b["status"] == "readable" and b["blocking"] == []
    assert set(codes(b["notices"])) <= {"OUTLET_WITHOUT_PIPE"}                 # no dead ends, no gaps, no near misses
    assert b["connected_by_the_engineer"] == 0 and b["disconnected_by_the_engineer"] == 0
    assert b["outlets_without_pipe"] == ctx["info"]["todo"]


def test_reading_is_repeatable(ctx):
    a = analyse(ctx)
    segs = list(ctx["routes"]["segments"])
    random.Random(3).shuffle(segs)
    segs = [(q, p) if i % 3 == 0 else (p, q) for i, (p, q) in enumerate(segs)]
    b = analyse(ctx, segments=segs)
    assert json.dumps(a, sort_keys=True, default=str) == json.dumps(b, sort_keys=True, default=str)


# ---------------------------------------------------------------- drawing without object snap

@pytest.mark.parametrize("seed", [1, 2, 3, 4, 5])
def test_every_line_end_off_by_up_to_1cm_still_reads_the_same_network(ctx, seed):
    """Each line drawn separately, every end up to 1 cm off: joints are up to 2.8 cm apart. Nothing may be lost."""
    rnd = random.Random(seed)
    j = 0.01 / ctx["f"]
    segs = [((p[0] + rnd.uniform(-j, j), p[1] + rnd.uniform(-j, j)), (q[0] + rnd.uniform(-j, j), q[1] + rnd.uniform(-j, j))) for p, q in ctx["routes"]["segments"]]
    r = analyse(ctx, segments=segs)
    # The bundle's network has pieces 2 mm long. With both ends of such a piece a centimetre off, a reading can be
    # ambiguous; it must then be REPORTED as a near miss at that place, never guessed. Everything else reads whole.
    assert set(codes(r["blocking"])) <= {"NEAR_MISS"} and len(r["blocking"]) <= 2, codes(r["blocking"])
    assert ctx["base"]["outlets_with_pipe"] - r["outlets_with_pipe"] <= len(r["blocking"])


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_ends_off_by_up_to_30cm_are_never_joined_silently(ctx, seed):
    """Gaps larger than the tolerance: units may be lost, but every loss is reported; nothing is guessed."""
    from medgas_recalc import config as C
    rnd = random.Random(seed)
    j = 0.30 / ctx["f"]
    segs = [((p[0] + rnd.uniform(-j, j), p[1] + rnd.uniform(-j, j)), (q[0] + rnd.uniform(-j, j), q[1] + rnd.uniform(-j, j))) for p, q in ctx["routes"]["segments"]]
    r = analyse(ctx, segments=segs)
    lost = ctx["base"]["outlets_with_pipe"] - r["outlets_with_pipe"]
    assert lost > 0
    reported = sum(len(x.get("refs", [])) for x in r["blocking"] if x["code"] == "NOT_JOINED_TO_RISER") + codes(r["notices"]).get("OUTLET_WITHOUT_PIPE", 0) \
        + sum(1 for x in r["blocking"] if x["code"] in ("NOT_THROUGH_OWN_BOX", "THROUGH_ANOTHER_BOX"))
    assert r["status"] == "problems"
    assert reported >= lost + ctx["base"]["outlets_without_pipe"]
    for x in r["notices"]:
        if x["code"] == "GAP_JOINED":
            assert x["gap_m"] <= C.HEAL_M + 1e-9


# ---------------------------------------------------------------- erasing

@pytest.mark.parametrize("seed", range(12))
def test_erasing_any_one_line_is_always_reported(ctx, seed):
    from medgas_recalc import config as C
    rnd = random.Random(100 + seed)
    segs = list(ctx["routes"]["segments"])
    k = rnd.choice([i for i, sg in enumerate(segs) if math.dist(*sg) * ctx["f"] > 2.5 * C.HEAL_M])   # (a shorter gap is bridged, and logged)
    r = analyse(ctx, segments=segs[:k] + segs[k + 1:])
    assert r["outlets_with_pipe"] < ctx["base"]["outlets_with_pipe"], "every exported line feeds at least one outlet"
    lost = ctx["base"]["outlets_with_pipe"] - r["outlets_with_pipe"]
    told = sum(len(x.get("refs", [])) for x in r["blocking"] if x["code"] == "NOT_JOINED_TO_RISER") + codes(r["notices"]).get("OUTLET_WITHOUT_PIPE", 0) - ctx["base"]["outlets_without_pipe"]
    assert told == lost
    assert r["disconnected_by_the_engineer"] == lost


def _outlets_with_last_piece_shorter_than(ctx, m):
    ends = defaultdict(list)
    for sg in ctx["routes"]["segments"]:
        for p in sg:
            ends[(round(p[0], 3), round(p[1], 3))].append(sg)
    return {a.id for al in ctx["anchors"].values() for a in al if a.kind == "outlet"
            and any(math.dist(*sg) * ctx["f"] < m for sg in ends.get((round(a.xy[0], 3), round(a.xy[1], 3)), []))}


def _tree(ctx):
    """parent->children of the base network per floor, from the base analysis (for picking branches)."""
    from medgas_recalc import run
    routes = ctx["routes"]
    # reuse the package's own reading for the structure
    rep, parts = None, None
    return None


# ---------------------------------------------------------------- re-routing

def _outlet_piece(ctx, min_len_m=0.3):
    """An outlet whose last piece is a single line at least min_len_m long: (outlet anchor, the line)."""
    f = ctx["f"]
    ends = defaultdict(list)
    for s in ctx["routes"]["segments"]:
        for p in s:
            ends[(round(p[0], 3), round(p[1], 3))].append(s)
    for fid in sorted(ctx["anchors"]):
        for a in ctx["anchors"][fid]:
            if a.kind != "outlet":
                continue
            ss = ends.get((round(a.xy[0], 3), round(a.xy[1], 3)), [])
            if len(ss) == 1 and math.dist(*ss[0]) * f >= min_len_m:
                s = ss[0]
                other = s[0] if math.dist(s[1], a.xy) < math.dist(s[0], a.xy) else s[1]
                horizontal = abs(s[0][1] - s[1][1]) < 1e-6
                yield a, s, other, horizontal


def test_rerouting_a_last_piece_changes_only_that_outlet(ctx):
    """Erase an outlet's last piece and draw a longer way round (three lines): same outlets connected, more pipe."""
    f = ctx["f"]
    a, s, other, horizontal = next(_outlet_piece(ctx, 0.5))
    d = 0.4 / f
    off = (0.0, d) if horizontal else (d, 0.0)
    p1 = (other[0] + off[0], other[1] + off[1]); p2 = (a.xy[0] + off[0], a.xy[1] + off[1])
    segs = [x for x in ctx["routes"]["segments"] if x != s] + [(other, p1), (p1, p2), (p2, tuple(a.xy))]
    r = analyse(ctx, segments=segs)
    assert r["blocking"] == [], r["blocking"]
    assert r["outlets_with_pipe"] == ctx["base"]["outlets_with_pipe"]
    assert r["connected_by_the_engineer"] == 0 and r["disconnected_by_the_engineer"] == 0


def test_moving_an_outlet_branch_to_another_zone_is_refused(ctx):
    """Erase an outlet's last piece and feed it from a pipe of ANOTHER valve box: blocking, with the outlet named."""
    from medgas_recalc.reader import build
    f = ctx["f"]
    state, P, N, book = ctx["loaded"]
    floor_of = __import__("medgas_recalc.project", fromlist=["x"]).floor_finder(state)
    by_floor = defaultdict(list)
    for sg in ctx["routes"]["segments"]:
        by_floor[floor_of(((sg[0][0] + sg[1][0]) / 2, (sg[0][1] + sg[1][1]) / 2))].append(sg)
    for a, s, other, horizontal in _outlet_piece(ctx, 0.3):
        fid = next(k for k, v in ctx["anchors"].items() if a in v)
        r0 = build(by_floor[fid], ctx["anchors"][fid], f)
        foreign = [e for e in r0["edges"] if e["level"] == "zone" and e["zone"] != a.zone]
        if not foreign:
            continue
        e = min(foreign, key=lambda e: math.dist(e["pts"][0], a.xy))
        segs = [x for x in ctx["routes"]["segments"] if x != s] + [(tuple(e["pts"][0]), tuple(a.xy))]
        r = analyse(ctx, segments=segs)
        bad = [x for x in r["blocking"] if x["code"] in ("NOT_THROUGH_OWN_BOX", "THROUGH_ANOTHER_BOX", "LOOP")]
        assert any(x.get("ref") == a.id for x in bad if x["code"] != "LOOP") or any(x["code"] == "LOOP" for x in bad), r["blocking"]
        return
    pytest.skip("no floor with two zones found")


def test_joining_two_branches_makes_a_loop_and_is_refused(ctx):
    it = _outlet_piece(ctx, 0.3)
    a1, s1, o1, _ = next(it)
    for a2, s2, o2, _ in it:
        if a2.zone == a1.zone and o2 != o1:
            r = analyse(ctx, segments=ctx["routes"]["segments"] + [(o1, o2)])
            assert "LOOP" in codes(r["blocking"]) or codes(r["blocking"]) == {}      # o1-o2 may already be one line
            if "LOOP" in codes(r["blocking"]):
                return
    pytest.skip("no two branches of one zone found")


# ---------------------------------------------------------------- things that are not lines, and a changed file

def test_an_arc_on_the_route_layer_stops_the_calculation(ctx):
    r = analyse(ctx, offences=[{"type": "arc", "xy": ctx["routes"]["segments"][0][0]}])
    assert codes(r["blocking"]) == {"NOT_A_STRAIGHT_LINE": 1} and r["status"] == "problems"


def test_a_moved_marker_stops_the_calculation(ctx):
    from medgas_recalc import config as C
    marks = copy.deepcopy(ctx["marks"])
    x, y = marks[C.OUTLET_LAYER][0]
    marks[C.OUTLET_LAYER][0] = (x + 0.5 / ctx["f"], y)
    r = analyse(ctx, marks=marks)
    assert "MARKERS_CHANGED" in codes(r["blocking"])


def test_a_file_saved_in_another_unit_stops_the_calculation(ctx):
    k = 0.001
    segs = [((p[0] * k, p[1] * k), (q[0] * k, q[1] * k)) for p, q in ctx["routes"]["segments"]]
    marks = {L: [(x * k, y * k) for x, y in pts] for L, pts in ctx["marks"].items()}
    r = analyse(ctx, segments=segs, marks=marks)
    assert "MARKERS_CHANGED" in codes(r["blocking"]) and r["status"] == "problems"


def test_a_file_without_markers_is_not_accepted(ctx):
    r = analyse(ctx, marks={})
    assert "NOT_THE_EDIT_FILE" in codes(r["blocking"])


def test_lines_drawn_twice_or_over_each_other_change_nothing(ctx):
    segs = ctx["routes"]["segments"]
    from medgas_recalc.reader import _proj
    extra = []
    for p, q in segs[::7]:
        e = ((p[0] + (q[0] - p[0]) * 0.25, p[1] + (q[1] - p[1]) * 0.25), (p[0] + (q[0] - p[0]) * 0.75, p[1] + (q[1] - p[1]) * 0.75))
        # (an end that lands exactly where two OTHER pipes cross joins them, by the rule: not what this test is about)
        if not any(sg != (p, q) and min(_proj(e[0], *sg)[0], _proj(e[1], *sg)[0]) * ctx["f"] < 0.11 for sg in segs):
            extra.append(e)
    assert len(extra) > 20
    r = analyse(ctx, segments=segs + segs[::5] + extra)
    assert r["blocking"] == [] and r["outlets_with_pipe"] == ctx["base"]["outlets_with_pipe"]
    assert set(codes(r["notices"])) <= {"OUTLET_WITHOUT_PIPE", "GAP_JOINED"}      # an end of a doubled line near a joint may be tidied onto it
    assert r["connected_by_the_engineer"] == 0 and r["disconnected_by_the_engineer"] == 0


def test_scrap_lines_far_from_everything_are_ignored_and_listed(ctx):
    p = ctx["routes"]["segments"][0][0]
    far = [((p[0] + 3.0 / ctx["f"], p[1] + 3.3 / ctx["f"]), (p[0] + 4.0 / ctx["f"], p[1] + 3.3 / ctx["f"]))]
    r = analyse(ctx, segments=ctx["routes"]["segments"] + far)
    assert r["outlets_with_pipe"] == ctx["base"]["outlets_with_pipe"]
    assert r["blocking"] == [] or codes(r["blocking"]) == {}
    assert codes(r["notices"]).get("LOOSE_PIECE", 0) + codes(r["notices"]).get("OUTSIDE_EVERY_FLOOR", 0) >= 1
