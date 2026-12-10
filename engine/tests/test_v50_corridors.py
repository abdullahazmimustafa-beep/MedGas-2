"""Engine 5.0, item 3 (reading side): door openings of each room, which open onto a corridor, corridor proposals."""
import math
import os
import sys
import tempfile

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from synthetic_e5 import make_e5, WARD_FLOOR                                  # noqa: E402
from medgas_architect.understand.engine import understand, load_state         # noqa: E402
from medgas_architect.understand import corridors as CO                       # noqa: E402

PROJECT = {"programme": {"approved": True, "source": "synthetic test"}, "door_swings": True}


def read(floors=None, unit="m", door_style="arc"):
    d = tempfile.mkdtemp()
    p = os.path.join(d, "h.dxf")
    truth = make_e5(p, floors, unit=unit, door_style=door_style)
    understand(p, os.path.join(d, "u"), unit=unit, project=PROJECT, maps=False)
    S = load_state(os.path.join(d, "u"))
    return truth, S, CO.analyse(S)


def rid(S, fid, xy):
    r = S["spaces"][fid].region_at(*xy)
    return r.id if r is not None else None


def floor(with_rooms=None, **kw):
    f = {k: ([dict(r) for r in v] if isinstance(v, list) else v) for k, v in WARD_FLOOR.items()}
    for (side, i), ch in (with_rooms or {}).items():
        f[side][i].update(ch)
    f.update(kw)
    return f


@pytest.mark.parametrize("style,unit", [("arc", "m"), ("gap", "m"), ("block", "m"), ("arc", "mm")])
def test_double_loaded_corridor_every_room_has_its_corridor_door(style, unit):
    truth, S, A = read(unit=unit, door_style=style)
    T, f = truth["floors"][0], S["f"]
    fid = S["floors"][0].id
    corr = rid(S, fid, T["corridor_centre"])
    props = {p["region"]: p for p in A[fid]["corridors"]}
    assert props[corr]["proposal"] == "corridor" and any("text" in e for e in props[corr]["evidence"])
    rooms = {rid(S, fid, r["centre"]) for r in T["rooms"]}
    assert len(rooms) == 8 and corr not in rooms
    assert not [r for r in rooms if props.get(r, {}).get("proposal") == "corridor"]
    for r in T["rooms"]:
        acc = A[fid]["access"][rid(S, fid, r["centre"])]
        assert acc["state"] == "corridor door", (r["label"], acc)
        assert len(acc["corridor_doors"]) == 1
        o = A[fid]["openings"][acc["corridor_doors"][0]]
        assert math.dist(o["xy"], r["doors"][0]) * f <= 0.3
        assert 0.7 <= o["width_m"] <= 1.3


def test_a_corridor_without_a_name_is_proposed_by_its_shape_and_doors():
    truth, S, A = read([floor(corridor_label=None)])
    fid = S["floors"][0].id
    corr = rid(S, fid, truth["floors"][0]["corridor_centre"])
    p = {x["region"]: x for x in A[fid]["corridors"]}[corr]
    assert p["proposal"] == "corridor" and p["doors"] == 8 and not any("text" in e for e in p["evidence"])


def test_a_room_behind_another_room_has_no_corridor_door():
    truth, S, A = read([floor({("bottom", 1): {"behind": True}})])
    T = truth["floors"][0]; fid = S["floors"][0].id
    w1, w2 = (rid(S, fid, T["rooms"][i]["centre"]) for i in (0, 1))
    acc = A[fid]["access"][w2]
    assert acc["state"] == "no corridor door" and acc["corridor_doors"] == []
    assert acc["opens_to"] == [w1]
    assert A[fid]["access"][w1]["state"] == "corridor door"


def test_a_room_with_two_doors_has_two_corridor_doors():
    truth, S, A = read([floor({("top", 0): {"doors": 2}})])
    T = truth["floors"][0]; fid = S["floors"][0].id
    icu = next(r for r in T["rooms"] if r["label"] == "ICU")
    acc = A[fid]["access"][rid(S, fid, icu["centre"])]
    assert len(acc["corridor_doors"]) == 2
    got = sorted(A[fid]["openings"][i]["xy"][0] for i in acc["corridor_doors"])
    assert got == pytest.approx(sorted(d[0] for d in icu["doors"]), abs=0.3)


def test_an_open_plan_bay_is_open_to_the_corridor_without_a_door():
    truth, S, A = read([floor({("top", 0): {"open": True}})])
    T = truth["floors"][0]; fid = S["floors"][0].id
    icu = next(r for r in T["rooms"] if r["label"] == "ICU")
    bay, corr = rid(S, fid, icu["centre"]), rid(S, fid, T["corridor_centre"])
    acc = A[fid]["access"][bay]
    assert bay != corr and acc["state"] == "open to corridor"
    o = A[fid]["openings"][acc["corridor_doors"][0]]
    assert o["kind"] == "wide opening" and o["evidence"] == "gap"
    props = {x["region"]: x for x in A[fid]["corridors"]}
    assert props[corr]["proposal"] == "corridor"
    assert props[bay]["proposal"] == "possible" and "open bay" in props[bay]["evidence"][-1]   # the engineer decides
    # the corridor is read in pieces beside a bay: every unnamed piece is proposed, none is left out
    pieces = [r.id for r in S["spaces"][fid].regions.values() if r.kind != "outside" and not r.labels and r.area_m2 > 5]
    assert pieces and all(props[p]["proposal"] == "corridor" for p in pieces)


def test_the_engineer_s_answer_decides_which_regions_are_corridors():
    truth, S, A0 = read()
    T = truth["floors"][0]; fid = S["floors"][0].id
    corr = rid(S, fid, T["corridor_centre"])
    A = CO.analyse(S, confirmed={fid: []})                      # he declined the proposal
    assert all(a["state"] != "corridor door" for a in A[fid]["access"].values())
    assert A[fid]["confirmed"] == [] and A0[fid]["confirmed"] is None
    A = CO.analyse(S, confirmed={fid: [corr]})
    assert sum(1 for a in A[fid]["access"].values() if a["state"] == "corridor door") == 8
