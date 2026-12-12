"""engine 4.0, task B1: three reading faults found by a blind tester (general rules; nothing here is fitted to a drawing).

1. Room shape measures do not depend on how the drawing is turned: the same plan drawn at any angle gives the same
   region kinds and the same reading questions. A room holding a patient position is never read as circulation by
   its shape alone: a position of a confirmed patient role in a space read as circulation from its shape only stays
   open and is asked (the space keeps its routing kind); an answered region is never reopened.
2. Every planned outlet that is not routed is listed with its reason (never an empty list when routed < planned);
   on a turned drawing the outlets are routed as on the upright one.
3. A room whose name no vocabulary reads, and that neither the engineer nor the agent decided, keeps its patient
   positions of a confirmed role unsettled ("room name not recognised"), so the engineer is asked about the label. A recognised
   non-clinical name is unchanged. Marked (equipment-mode) drawings give the same results as before.
All drawings are synthetic (tests/synthetic.py) or copies of the CI sample changed in the test.
"""
import hashlib
import json
import math
import os
import tempfile
from pathlib import Path

import ezdxf
import pytest

from helpers import PROJECT, understand_spec, full_run
from synthetic import make_floor
from medgas_architect import questions as Q
from medgas_architect.understand import rooms as RM
from medgas_architect.understand.engine import understand, load_state

SAMPLE = Path(__file__).resolve().parents[2] / "app" / "build" / "ci" / "sample-8-outlets.dxf"

# 7.5 x 6 m bed rooms, three of them drawn without a name (beds stay in them)
PLAN = {"rooms_per_side": 4, "room_w": 7.5, "room_d": 6.0, "corridor_w": 2.0,
        "room_labels": {"0,2": None, "1,0": None, "1,3": None}}
ANGLES = [0, 15, 20, 27, 30, 35, 45, 60, 90, 180, -15]


def _reading(spec, project=None):
    d = tempfile.mkdtemp()
    p = os.path.join(d, "floor.dxf")
    truth = make_floor(p, spec)
    understand(p, os.path.join(d, "u"), unit=spec.get("unit", "m"), project=dict(PROJECT, **(project or {})), maps=False)
    S = load_state(os.path.join(d, "u"))
    model = json.loads(Path(d, "u", "understanding.json").read_text(encoding="utf-8"))
    return truth, S, model


def _kind_at(S, xy):
    sp = next(iter(S["spaces"].values()))
    reg = sp.region_at(*xy)
    return reg.kind if reg else None


def _card_shape(cards):
    return sorted((c["kind"], len(c["subjects"]), sum(s.get("positions", 0) for s in c["subjects"])) for c in cards)


# ---- 1. rotation ---------------------------------------------------------------------------------------------------
@pytest.fixture(scope="module")
def upright():
    truth, S, model = _reading(PLAN)
    return truth, S, model, Q.build_cards("reading", S, model)


@pytest.mark.parametrize("angle", ANGLES)
def test_region_kinds_of_every_position_do_not_depend_on_drawing_rotation(upright, angle):
    truth0, S0, _, _ = upright
    truth, S, _ = _reading(dict(PLAN, rotate_deg=angle, offset=(37.0, -11.0)))
    k0 = [_kind_at(S0, p["connection"]) for p in truth0["positions"]]
    k = [_kind_at(S, p["connection"]) for p in truth["positions"]]
    assert None not in k0 and "circulation" not in k0
    assert k == k0


@pytest.mark.parametrize("angle", ANGLES)
def test_reading_questions_do_not_depend_on_drawing_rotation(upright, angle):
    *_, cards0 = upright
    _, S, model = _reading(dict(PLAN, rotate_deg=angle, offset=(37.0, -11.0)))
    cards = Q.build_cards("reading", S, model)
    assert _card_shape(cards) == _card_shape(cards0)
    assert any(c["kind"] == "room_kind_unnamed" for c in cards0)


def test_oriented_extents_are_rotation_invariant():
    import numpy as np
    for angle in (0, 13, 27, 45, 61, 90):
        a = math.radians(angle)
        yy, xx = np.mgrid[0:300, 0:300]
        u = (xx - 150) * math.cos(a) + (yy - 150) * math.sin(a)
        v = -(xx - 150) * math.sin(a) + (yy - 150) * math.cos(a)
        rr, cc = np.nonzero((abs(u) <= 37.5) & (abs(v) <= 30))       # a 75 x 60 cell rectangle, turned
        L, B = RM.oriented_extents(rr, cc)
        assert L == pytest.approx(75, abs=2.5) and B == pytest.approx(60, abs=2.5)


BEDDED_LONG = {"rooms_per_side": 2, "room_w": 10.0, "room_d": 3.0, "corridor_w": 2.0, "room_labels": {"1,0": None, "1,1": None}}


def test_a_bedded_space_is_never_settled_as_circulation_by_its_shape_alone():
    # two unnamed rooms 10 x 3 m: long and narrow like a corridor, but each holds beds of a confirmed role
    _, S, model = _reading(BEDDED_LONG)
    sp = next(iter(S["spaces"].values()))
    open_ = [d for d in S["demands"] if d.status in ("ambiguous", "unresolved")]
    assert open_ and not [d for d in S["demands"] if d.status == "excluded"]
    for d in open_:
        reg = sp.regions[d.region]
        assert reg.kind == "circulation"                                 # routing kind unchanged
        assert any(n.startswith(RM.BEDDED_NOT_CIRCULATION) for n in reg.notes), reg.notes
        assert any(r.startswith(RM.BEDDED_NOT_CIRCULATION) for r in d.reasons)
    # the full card set of this floor: one unnamed-room card for the two bedded regions, nothing else. The bed that
    # sees "WC" through an opening is asked in its own region's card, not under that other room's label.
    cards = Q.build_cards("reading", S, model)
    assert [(c["kind"], len(c["subjects"]), sum(x["positions"] for x in c["subjects"])) for c in cards] == \
        [("room_kind_unnamed", 2, len(open_))]
    assert {x["region"] for x in cards[0]["subjects"]} == {d.region for d in open_}


def test_an_answered_corridor_is_not_reopened_by_the_shape_rule():
    from medgas_architect import answers as AN
    _, S, model = _reading(BEDDED_LONG)
    (card,) = [c for c in Q.build_cards("reading", S, model) if c["kind"] == "room_kind_unnamed"]
    regions = [dict(floor=x["floor"], region=x["region"], signature=x["signature"], kind="corridor", by="engineer")
               for x in card["subjects"]]
    project = AN.to_project({"format": "medgas-answers/1.0", "regions": regions}, {})
    _, S2, model2 = _reading(BEDDED_LONG, project=project)
    assert model2["answers"]["applied"] == len(regions) and not model2["answers"]["orphans"]
    sp = next(iter(S2["spaces"].values()))
    for x in card["subjects"]:
        reg = sp.regions[x["region"]]
        assert reg.kind == "circulation"
        assert not any(n.startswith((RM.CIRC_BY_SHAPE, RM.BEDDED_NOT_CIRCULATION)) for n in reg.notes)
        mine = [d for d in S2["demands"] if d.region == x["region"]]
        assert mine and not any(d.status in ("ambiguous", "unresolved") for d in mine)
        assert all(d.status == "excluded" for d in mine if d.department is None)
    assert Q.build_cards("reading", S2, model2) == []


def test_a_position_of_an_unconfirmed_role_keeps_the_old_outcome_in_a_shape_corridor():
    # the same floor with a bed symbol no vocabulary names: its role is only a geometry candidate
    _, S, _ = _reading(dict(BEDDED_LONG, bed_block="XQ17"))
    sp = next(iter(S["spaces"].values()))
    in_shape = [d for d in S["demands"] if d.region and d.department is None
                and any(n.startswith(RM.CIRC_BY_SHAPE) for n in sp.regions[d.region].notes)]
    assert in_shape and all(d.status == "excluded" for d in in_shape)
    assert not any(n.startswith(RM.BEDDED_NOT_CIRCULATION) for r in sp.regions.values() for n in r.notes)


def test_envelope_clearance_does_not_change_an_upright_floor():
    """M5: on an upright floor the clearance changes nothing in the routed network."""
    from medgas_architect.generate.router import network_json
    spec = {"rooms_per_side": 4, "room_w": 7.5, "room_d": 6.0, "corridor_w": 2.0}
    _, on = full_run(spec)
    _, off = full_run(spec, project={"routing_preferences": {"envelope_clearance": False}})
    assert json.dumps(network_json(on["network"]), sort_keys=True) == json.dumps(network_json(off["network"]), sort_keys=True)


def test_an_empty_long_narrow_unnamed_space_is_still_circulation():
    sp = next(iter(understand_spec({"rooms_per_side": 4, "room_labels": {"0,0": None}})[1]["spaces"].values()))
    corr = sp.region_at(12.0, 7.2)
    assert corr.kind == "circulation"


# ---- 2. outlets not routed -----------------------------------------------------------------------------------------
@pytest.mark.parametrize("angle", [27, 35, -15])
def test_a_turned_floor_routes_every_planned_outlet(angle):
    spec = {"rooms_per_side": 4, "room_w": 7.5, "room_d": 6.0, "corridor_w": 2.0, "rotate_deg": angle, "offset": (250.0, -90.0)}
    _, r = full_run(spec)
    routed, _, planned = r["validation"]["summary"]["connection_rate"].partition("/")
    assert int(planned) > 0 and routed == planned, [x for x in r["validation"]["demands"] if x["final"] != "correctly connected"]


def test_every_outlet_not_routed_is_listed_with_its_reason():
    from types import SimpleNamespace as NS
    from medgas_architect.api import not_routed
    V = {"demands": [{"demand": "D1", "final": "correctly connected", "detail": ""},
                     {"demand": "D2", "final": "invalid connection", "detail": "path crosses a constraint for VAC"},
                     {"demand": "D3", "final": "blocked by a constraint", "detail": "no path"},
                     {"demand": "D4", "final": "unconnected", "detail": "no terminal at the demand's connection point in the DXF"},
                     {"demand": "D5", "final": "awaiting engineering clarification", "detail": "ambiguous"}]}
    N = NS(floors={"F1": {"failures": [{"demand": "D3", "floor": "F1", "reason": "no path"}],
                          "edges": [{"demand": d, "level": "terminal"} for d in ("D1", "D2", "D4")] + [{"demand": None}]}})
    out = not_routed(V, N)
    assert [x["id"] for x in out] == ["D2", "D3", "D4"]
    assert all(x["reason"] and x["floor"] == "F1" for x in out)
    assert "VAC" in out[0]["reason"] and out[1]["reason"] == "no path"


def test_outlets_on_a_floor_the_router_skipped_carry_the_floor_reason():
    from types import SimpleNamespace as NS
    from medgas_architect.api import not_routed
    V = {"demands": [{"demand": "D7", "final": "unconnected", "detail": "no terminal at the demand's connection point in the DXF"}]}
    N = NS(floors={"F2": {"edges": [], "failures": [{"floor": "F2", "what": "riser", "reason": "no riser planned for this floor"}]}})
    P = {"zones": [{"floor": "F2", "demands": ["D7"]}]}
    assert not_routed(V, N, P) == [{"id": "D7", "floor": "F2", "reason": "riser: no riser planned for this floor"}]


# ---- 3. unknown room names -----------------------------------------------------------------------------------------
@pytest.mark.parametrize("name", ["Zorvex", "غرفة زورفكس"])
def test_a_bedded_room_with_an_unknown_name_is_asked_not_dropped(name):
    spec = {"rooms_per_side": 4, "room_labels": {"1,2": name}}
    truth, S, model = _reading(spec)
    mine = [d for d in S["demands"] if d.room_label == name]
    assert mine and all(d.status == "ambiguous" for d in mine), [(d.status, d.reasons) for d in mine]
    assert all(any("room name not recognised" in r for r in d.reasons) for d in mine)
    cards = Q.build_cards("reading", S, model)
    lab = [c for c in cards if c["kind"] == "room_kind_label"]
    assert [c["subjects"][0]["label"] for c in lab] == [name]


def test_an_unknown_name_with_positions_of_an_unconfirmed_role_keeps_the_old_outcome():
    _, S, _ = _reading({"rooms_per_side": 4, "room_labels": {"1,2": "Zorvex"}, "bed_block": "XQ17"})
    mine = [d for d in S["demands"] if d.room_label == "Zorvex"]
    assert mine and all(d.status == "excluded" for d in mine)
    assert not any("room name not recognised" in r for d in mine for r in d.reasons)


def test_an_unknown_name_answered_as_a_ward_settles_its_positions():
    spec = {"rooms_per_side": 4, "room_labels": {"1,2": "Zorvex"}}
    _, S, model = _reading(spec, project={"room_label_departments": {"zorvex": "ward"}})
    mine = [d for d in S["demands"] if d.room_label == "Zorvex"]
    assert mine and all(d.status not in ("ambiguous", "unresolved", "excluded") and d.department == "ward" for d in mine)
    assert not [c for c in Q.build_cards("reading", S, model) if c["kind"] == "room_kind_label"]


def test_an_unknown_name_answered_non_clinical_is_excluded_and_not_asked_again():
    spec = {"rooms_per_side": 4, "room_labels": {"1,2": "Zorvex"}}
    _, S, model = _reading(spec, project={"room_label_departments": {"Zorvex": "non_clinical"}})
    mine = [d for d in S["demands"] if d.room_label == "Zorvex"]
    assert mine and all(d.status == "excluded" for d in mine)
    assert not [c for c in Q.build_cards("reading", S, model) if c["kind"] == "room_kind_label"]


def test_a_recognised_non_clinical_name_still_excludes_its_positions():
    spec = {"rooms_per_side": 4, "room_labels": {"1,2": "STORE"}}
    _, S, model = _reading(spec)
    mine = [d for d in S["demands"] if d.room_label == "STORE"]
    assert mine and all(d.status == "excluded" for d in mine)
    assert not any("room name not recognised" in r for d in mine for r in d.reasons)


# ---- equipment mode is unchanged -----------------------------------------------------------------------------------
def _sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()[:16]


def test_marked_sample_gives_the_same_engineering_results_as_before_b1(tmp_path):
    """Keep the original network and check sizing and outlet drops against the current calculation contract."""
    from medgas_architect.api import run_job
    r = run_job(SAMPLE, tmp_path / "job", unit="m", mode="auto")
    assert r["mode"] == "equipment" and r["outlets"]["routed"] == r["outlets"]["marked"] == 8
    assert _sha(tmp_path / "job" / "network.json") == "46c4d4a6104ca62a"
    from test_corrected_calcs_sample import assert_marked_calculation
    assert_marked_calculation(tmp_path / "job" / "calculation.json")


def test_marked_drawing_with_unknown_room_names_gives_the_same_results_as_before_b1(tmp_path):
    """The CI sample with its bed rooms renamed to words no vocabulary reads, pinned before the B1 change (engine 4.0
    at 06ced95). In equipment mode the units are the engineer's marks; an unknown room name must not change the
    network. Verify the documented ward fallback and the corrected terminal drops."""
    from medgas_architect.api import run_job
    doc = ezdxf.readfile(str(SAMPLE))
    for e in doc.modelspace().query("TEXT"):
        if e.dxf.text.startswith(("WARD", "ICU")):
            e.dxf.text = "ZORVEX " + e.dxf.text.split()[-1]
    renamed = tmp_path / "renamed.dxf"
    doc.saveas(str(renamed))
    r = run_job(renamed, tmp_path / "job", unit="m", mode="auto")
    assert r["mode"] == "equipment" and r["outlets"]["routed"] == r["outlets"]["marked"] == 8
    assert _sha(tmp_path / "job" / "network.json") == "46c4d4a6104ca62a"
    from test_corrected_calcs_sample import assert_marked_calculation
    assert_marked_calculation(tmp_path / "job" / "calculation.json", renamed=True)
