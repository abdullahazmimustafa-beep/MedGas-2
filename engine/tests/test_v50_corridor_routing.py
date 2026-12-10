"""Engine 5.0, item 3 (routing side): the bundle lives in confirmed corridors, a branch enters a room by its corridor
door, no wall is crossed; a unit that cannot be reached so is left with its reason."""
import json
import os
import sys
import tempfile

import pytest
from shapely.geometry import LineString, box

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from synthetic_e5 import make_e5, WARD_FLOOR                                  # noqa: E402
from medgas_architect.pipeline import run                                     # noqa: E402
from medgas_architect import legend_mode as LM                                # noqa: E402

PROJECT = {"programme": {"approved": True, "source": "synthetic test"}}


def floor(with_rooms=None, **kw):
    f = {k: ([dict(r) for r in v] if isinstance(v, list) else v) for k, v in WARD_FLOOR.items()}
    for (side, i), ch in (with_rooms or {}).items():
        f[side][i].update(ch)
    f.update(kw)
    return f


def routed(floors=None, unit="m", door_style="arc"):
    d = tempfile.mkdtemp()
    p = os.path.join(d, "h.dxf")
    truth = make_e5(p, floors, unit=unit, door_style=door_style)
    ans = LM.settle_recommended(p, os.path.join(d, "q"), unit=unit, project=PROJECT)
    r = run(p, os.path.join(d, "run"), unit=unit, project=dict(PROJECT, legend_answers=ans), maps=False, legend=True)
    return truth, r, d


def segments(net, levels=None):
    for fid, fn in net.floors.items():
        for e in fn["edges"]:
            if levels and e["level"] not in levels:
                continue
            for a, b in zip(e["pts"], e["pts"][1:]):
                yield e, a, b


def wall_crossings(truth, net, tol):
    out = []
    walls = [LineString([(w[0], w[1]), (w[2], w[3])]) for T in truth["floors"] for w in T["walls"]]
    for e, a, b in segments(net):
        s = LineString([a, b])
        if s.length <= tol:
            continue
        for w in walls:
            if s.crosses(w) and s.intersection(w).distance(LineString([a, a])) > tol and s.intersection(w).distance(LineString([b, b])) > tol:
                out.append((e["level"], a, b))
    return out


@pytest.mark.parametrize("unit,style", [("m", "arc"), ("mm", "gap")])
def test_the_bundle_stays_in_the_corridor_and_no_wall_is_crossed(unit, style):
    truth, r, _ = routed(unit=unit, door_style=style)
    net, T, f = r["network"], truth["floors"][0], truth["metres_per_unit"]
    tol = 0.02 / f
    corr = box(*T["corridor"]).buffer(tol)
    back = list(segments(net, ("backbone",)))
    assert back and all(corr.contains(LineString([a, b])) for _, a, b in back)
    assert wall_crossings(truth, net, tol) == []
    # every other piece is in the corridor or in the room it serves
    rooms = [box(min(p[0] for p in rm["poly"]), min(p[1] for p in rm["poly"]), max(p[0] for p in rm["poly"]), max(p[1] for p in rm["poly"])).buffer(tol)
             for rm in T["rooms"]]
    for e, a, b in segments(net, ("zone", "room", "terminal")):
        s = LineString([a, b])
        outside = s.difference(corr)
        assert outside.is_empty or sum(1 for rm in rooms if rm.buffer(0.3 / f).contains(outside)) >= 1, (e["level"], a, b)
    assert r["legend"]["completeness"]["status"] == "COMPLETE"
    assert sum(len(v["failures"]) for v in net.floors.values()) == 0


def test_a_unit_behind_another_room_is_left_with_a_marker_and_the_reason():
    truth, r, d = routed([floor({("bottom", 1): {"behind": True}})])
    net, T = r["network"], truth["floors"][0]
    assert wall_crossings(truth, net, 0.02) == []
    comp = r["legend"]["completeness"]
    assert comp["status"] == "INCOMPLETE"
    bad = [i for i in comp["items"] if i["code"] == "C-UNIT"]
    assert len(bad) == 2 and all(i["room"] == "WARD 2" and i["missing"] == ["O2", "MA4", "VAC"] for i in bad)
    assert all("no door onto a confirmed corridor" in i["reason"] and "WARD 1" in i["reason"] for i in bad)
    import ezdxf
    doc = ezdxf.readfile(str(r["dxf"]))
    marks = [e for e in doc.modelspace().query('CIRCLE[layer=="MG-CHECK-FAIL"]')]
    assert len(marks) >= 2
    # the other rooms are served
    assert comp["complete"] == comp["units"] - 2


def test_a_run_without_answers_stops_at_the_questions_and_routes_nothing():
    d = tempfile.mkdtemp()
    p = os.path.join(d, "h.dxf")
    make_e5(p)
    r = run(p, os.path.join(d, "run"), unit="m", project=PROJECT, maps=False, legend=True)
    assert "network" not in r and r["stopped"]["stage"] == "legend questions"
    q = json.loads(open(os.path.join(d, "run", "questions.json")).read())
    assert q["stage"] == "legend" and q["summary"]["cards"] >= 2
    assert all(os.path.exists(os.path.join(d, "run", c["image"])) for c in q["cards"])


def test_outputs_carry_completeness_first_blocks_and_clean_labels():
    import ezdxf
    from openpyxl import load_workbook
    truth, r, d = routed([floor({("bottom", 1): {"behind": True}})])
    wb = load_workbook(r["xlsx"])
    ws = wb["Summary"]
    assert ws.cell(2, 1).value == "Completeness" and ws.cell(2, 2).value.startswith("INCOMPLETE: 2 of 10 units")
    assert "TEST RUN" in ws.cell(3, 2).value                      # recommended answers are never passed off as the engineer's
    rows = list(wb["Completeness"].iter_rows(min_row=3, values_only=True))
    assert len(rows) == 10 and sum(1 for x in rows if x[6] == "INCOMPLETE") == 2
    assert all(x[9] for x in rows if x[6] == "INCOMPLETE")
    ex = r["legend"]["export"]
    ov = lambda a, b: a[0] < b[2] - 1e-9 and b[0] < a[2] - 1e-9 and a[1] < b[3] - 1e-9 and b[1] < a[3] - 1e-9
    L, B = ex["label_boxes"], ex["block_boxes"]
    assert L and not [(i, j) for i in range(len(L)) for j in range(i + 1, len(L)) if ov(L[i], L[j])]
    assert not [1 for a in L for b in B if ov(a, b)]
    assert ex["labels"]["placed"] + ex["labels"]["omitted"] == ex["labels"]["sections"]
    doc = ezdxf.readfile(str(r["dxf"]))
    msp = doc.modelspace()
    assert len(msp.query('MTEXT[layer=="MG-LABEL"]')) == ex["labels"]["placed"]
    assert len(msp.query('MULTILEADER')) == 0                     # the 4.x leader labels are replaced, not doubled
    units = msp.query('INSERT[layer=="MG-UNIT"]')
    assert len(units) == 10 and {u.dxf.name for u in units} <= {"Patient BHU 3 GASES", "Bridge 12 GASES O2. MA4. VAC", "Recovery BHU 6 GASES", "Wall Trunk 2 GASES O2. VAC"}
    assert all(u.get_xdata("MEDGAS") for u in units)
    assert len(msp.query('INSERT[layer=="MG-VALVE-BOX"]')) == 4
    assert len(msp.query('TEXT[layer=="MG-CHECK-ASSUMED"]')) == 1      # the X-ray unit's place was assumed
