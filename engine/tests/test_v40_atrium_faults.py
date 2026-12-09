"""engine 4.0: three general faults first seen on a large test drawing (nothing from that drawing is used here).

A. A shaft label makes only a small region a shaft; a large region keeps the kind it has without that label, and
   a run that routes none of its planned outlets is never "done".
B. Pressure upsizing chooses among the sections of the worst path that can still grow; it stops only when none can.
C. Terminal-unit blocks on a non-gas layer inside an AVSU group are reported with where they are (they get no gas).
All drawings are synthetic (tests/synthetic.py) or built in the test.
"""
import json
import os
import tempfile
from types import SimpleNamespace as NS

import ezdxf
import pytest

from helpers import understand_spec, full_run
from synthetic import make_floor

# a corridor 4 m wide stays one connected region of about 93 m2 (several times a shaft)
WIDE = {"rooms_per_side": 4, "corridor_w": 4.0}
RISER_IN_CORRIDOR = dict(WIDE, extra_texts=[("RISER", 14.0, 8.0)])


def _space(spec):
    _, S, _ = understand_spec(spec)
    return next(iter(S["spaces"].values()))


# ---- A. shaft size
def test_a_riser_label_in_a_large_corridor_does_not_make_it_a_shaft():
    sp = _space(RISER_IN_CORRIDOR)
    reg = sp.region_at(14.0, 8.0)
    assert reg is not None and reg.area_m2 > 30
    assert reg.kind == "circulation"
    assert any("RISER" in n and "shaft" in n for n in reg.notes), reg.notes       # the label is reported, not lost


def test_routes_reach_every_outlet_when_a_riser_label_stands_in_the_corridor():
    _, r = full_run(RISER_IN_CORRIDOR)
    routed, _, planned = r["validation"]["summary"]["connection_rate"].partition("/")
    assert int(planned) > 0 and routed == planned


def test_an_overruled_shaft_label_is_one_item_for_the_engineer_with_floor_region_label_and_area():
    _, r = full_run(RISER_IN_CORRIDOR)
    items = [u for u in r["plan"]["unresolved"] if u["id"].startswith("P-SHAFTLABEL-")]
    assert len(items) == 1
    (u,) = items
    assert u["id"].startswith("P-SHAFTLABEL-F1-R")
    assert "RISER" in u["proposal"] and "m2" in u["proposal"] and "circulation" in u["proposal"]


def test_a_marked_drawing_lists_the_overruled_shaft_label_too():
    from types import SimpleNamespace as NS2
    import numpy as np
    from medgas_architect.equipment.read import Equipment, Terminal, Avsu
    from medgas_architect.plan.from_equipment import plan_from_equipment
    from medgas_architect.understand.rooms import SHAFT_OVERRULED
    lab = np.ones((100, 100), int)
    reg = NS2(id="R1", labels=[("t", "CORRIDOR"), ("u", "RISER")], kind="circulation", area_m2=93.0,
              notes=[f"{SHAFT_OVERRULED} 'RISER' in a region of 93 m2 (shaft_max_area_m2 = 30) that is circulation by other evidence: kept as circulation"])
    sp = NS2(origin=(0.0, 0.0), cell=0.1, labels=lab, regions={"R1": reg}, barrier=np.zeros((100, 100), bool),
             structure=np.zeros((100, 100), bool), inside=np.ones((100, 100), bool))
    state = {"f": 1.0, "floors": [NS2(id="F1", name="GROUND", bbox=(0, 0, 10, 10), auxiliary=False, level_index=1)], "spaces": {"F1": sp}}
    eq = Equipment()
    eq.terminals = [Terminal("T1", "BHU 3 GASES", "O2", (5.0, 5.0), (4.2, 4.9, 5.8, 5.1), None, "F1", ["O2", "MA4", "VAC"], "count:3", zone="Z1")]
    eq.avsus = [Avsu("A1", "AVSU 3 GASES", (1.0, 1.0), (0.8, 0.9, 1.2, 1.1), "F1", ["O2", "MA4", "VAC"], "count:3", zone="Z1")]
    eq.zones = {"Z1": {"avsu": "A1", "terminals": ["T1"], "floor": "F1"}}
    eq.risers = {"F1": {"xy": (3.0, 3.0), "basis": "marked"}}
    eq.sources = [{"floor": "F1", "xy": (2.0, 2.0), "names": ["O2 MANIFOLD"], "items": 1, "rank_on_floor": 0}]
    P, _ = plan_from_equipment(state, eq, {})
    assert [u["id"] for u in P["unresolved"] if u["id"].startswith("P-SHAFTLABEL-")] == ["P-SHAFTLABEL-F1-R1"]


def test_a_small_room_labelled_as_a_shaft_is_still_a_shaft():
    # rooms 4 x 5 m = 20 m2: a riser room of that size stays an impassable shaft
    sp = _space({"rooms_per_side": 4, "room_w": 4.0, "room_d": 5.0, "prohibited_label": "RISER SHAFT"})
    (reg,) = [r for r in sp.regions.values() if any("RISER SHAFT" in t for _, t in r.labels)]
    assert reg.area_m2 <= 30 and reg.kind == "shaft"


def test_a_large_room_whose_only_evidence_is_a_shaft_label_is_not_a_shaft_and_is_listed():
    # fix wave (Task 7t F4, ruling): a shaft label makes a region a shaft only when the region is no larger than
    # shaft_max_area_m2. Rooms 6 x 6 m = 36 m2 named only as a shaft keep the kind they have without the label, and the
    # overruled label is an item for the engineer with the region's place (a marker on MG-CHECK), never silent.
    _, S, _ = understand_spec({"rooms_per_side": 4, "prohibited_label": "LIFT SHAFT"})
    sp = next(iter(S["spaces"].values()))
    (reg,) = [r for r in sp.regions.values() if any("LIFT SHAFT" in t for _, t in r.labels)]
    assert reg.area_m2 > 30 and reg.kind != "shaft"
    from medgas_architect.understand.rooms import shaft_label_items
    items = [u for u in shaft_label_items(S["spaces"], S["f"]) if reg.id in u["id"]]
    assert len(items) == 1 and "LIFT SHAFT" in items[0]["proposal"] and items[0]["where_m"]


def test_no_engineer_item_when_no_shaft_label_is_overruled():
    _, r = full_run(WIDE)
    assert not [u for u in r["plan"]["unresolved"] if u["id"].startswith("P-SHAFTLABEL-")]


def test_the_shaft_size_limit_is_a_setting_with_its_reason():
    from pathlib import Path
    cfg = json.loads((Path(__file__).resolve().parent.parent / "medgas_architect" / "config" / "conventions.json").read_text(encoding="utf-8"))
    assert cfg["shaft_max_area_m2"] > 0
    assert "shaft" in cfg["note_on_shaft_max_area_m2"]


# ---- A. a run that routes nothing is not done
def _fake_run(connection_rate, failures):
    def run(drawing, out, **k):
        from pathlib import Path
        out = Path(out); out.mkdir(parents=True, exist_ok=True)
        return {"mode": "auto-planned", "dxf": out / "x.dxf", "xlsx": out / "x.xlsx",
                "validation": {"summary": {"connection_rate": connection_rate, "pressure_within_limit": {}}},
                "plan": {"unresolved": []}, "network": NS(floors={"F1": {"failures": failures}})}
    return run


def _job(monkeypatch, connection_rate, failures):
    import medgas_architect.pipeline as PL
    from medgas_architect.api import run_job
    monkeypatch.setattr(PL, "run", _fake_run(connection_rate, failures))
    d = tempfile.mkdtemp(); p = os.path.join(d, "a.dxf"); open(p, "w").write("0\nEOF\n")
    return run_job(p, os.path.join(d, "job"), unit="m")


def test_a_run_that_routes_none_of_its_outlets_is_stopped_with_the_reason(monkeypatch):
    fails = [{"demand": f"D{i}", "floor": "F1", "reason": "no passable route (blocked by structure, envelope or prohibited spaces)"} for i in range(3)]
    res = _job(monkeypatch, "0/3", fails)
    assert res["status"] == "stopped"
    assert "0 of 3" in res["message"] and "no passable route" in res["message"]
    assert res["outlets"]["routed"] == 0 and len(res["outlets"]["not_routed"]) == 3       # the detail is kept


def test_a_run_that_routes_some_outlets_is_still_done(monkeypatch):
    res = _job(monkeypatch, "2/3", [{"demand": "D1", "floor": "F1", "reason": "x"}])
    assert res["status"] == "done"


def test_a_run_with_nothing_planned_is_not_called_a_zero_routing_stop(monkeypatch):
    res = _job(monkeypatch, "0/0", [])
    assert res["status"] == "done"


# ---- B. upsizing past a section already at the largest table diameter
def _chain(q1, L1, q2, L2):
    """source -> S1 (no terminal) -> S2 (terminal D1): S1 carries a large flow over a short length."""
    from medgas_architect.calc.calculate import _size
    from medgas_architect.legacy.medgas import approved as AP
    root, n1, t = ("SRC",), ("F1", (0.0, 0.0)), ("F1", (1.0, 0.0))
    common = {"demands": ["D1"], "n": 1, "departments": ["ward"], "theatres": 0}
    s1 = dict(common, id="VAC-S001", _start=root, _end=n1, flow_lpm=q1, design_m=L1, terminal=None)
    s2 = dict(common, id="VAC-S002", _start=n1, _end=t, flow_lpm=q2, design_m=L2, terminal="D1")
    g = {"terminals": []}
    _size("VAC", None, [s1, s2], {n1: s1, t: s2}, {"D1": t}, AP.approved_project(), g, root, None, 0)
    return s1, s2, g


def test_upsizing_continues_on_a_section_that_can_still_grow():
    # S1 reaches the largest vacuum table diameter and still has the steepest loss per metre; S2 can grow
    s1, s2, g = _chain(12000, 20, 150, 150)
    from medgas_architect.legacy.medgas import approved as AP, pressure as PR
    p = AP.approved_project()
    largest = int(PR._table(PR.system_of("VAC", p), p)["diameters_mm"][-1])
    assert s1["diameter_mm"] == largest
    assert g["worst_path"]["within_limit"] is True and g["worst_path"]["total"] <= g["limit"]
    assert not g.get("sizing_failures")


def test_upsizing_stops_with_a_failure_only_when_no_section_of_the_worst_path_can_grow():
    s1, s2, g = _chain(10000, 20, 10000, 60)
    assert s1["diameter_mm"] == s2["diameter_mm"]
    assert g["worst_path"]["within_limit"] is False
    assert g.get("sizing_failures") and "largest table diameter" in g["sizing_failures"][0]


def test_sizing_is_unchanged_where_no_section_reaches_the_table_maximum():
    # nothing maxed: the chosen sections and diameters are those of the earlier rule (steepest loss per metre first)
    s1, s2, g = _chain(150, 60, 150, 100)
    assert (s1["diameter_mm"], s2["diameter_mm"]) == (28, 28) and not g.get("sizing_failures")


# ---- C. terminal blocks on a non-gas layer inside an AVSU group
def test_terminal_blocks_on_a_non_gas_layer_inside_a_group_are_reported_with_their_place(tmp_path):
    from medgas_architect.equipment.read import read_equipment
    doc = ezdxf.new("R2018"); msp = doc.modelspace()
    msp.add_lwpolyline([(0, 0), (10, 0), (10, 10), (0, 10)], close=True, dxfattribs={"layer": "MG-ZONE"})
    msp.add_text("Z1", dxfattribs={"layer": "MG-ZONE", "insert": (5, 5)})
    p = tmp_path / "in.dxf"; doc.saveas(p)
    blk = lambda n, layer, x, y, h: NS(name=n, layer=layer, depth=0, handle=h, id=h, bbox=(x - 0.5, y - 0.1, x + 0.5, y + 0.1), obb=None)
    drawing = NS(blocks=[blk("BHU 3 GASES", "O2", 2, 2, "H1"),              # on a gas layer: read
                         blk("BHU 3 GASES", "A-FURN", 4, 4, "H2"),          # non-gas layer, inside the group: lost gas
                         blk("BHU 3 GASES", "A-FURN", 6, 6, "H3"),
                         blk("BHU 3 GASES", "A-FURN", 40, 40, "H4"),        # non-gas layer, outside every group
                         blk("AVSU 3 GASES", "MED-GAS", 1, 1, "H5")])
    floors = [NS(id="F1", name="F1", bbox=(-100, -100, 100, 100), auxiliary=False)]
    eq = read_equipment(p, drawing, floors, f=1.0)
    assert [t.id for t in eq.terminals] == ["H1"]
    got = [i for i in eq.issues if i["kind"] == "terminal_off_gas_layer"]
    assert [(i["id"], i["floor"], i["zone"]) for i in got] == [("H2", "F1", "Z1"), ("H3", "F1", "Z1")]
    assert all(i["xy"] and i["name"] == "BHU 3 GASES" and "A-FURN" in i["detail"] for i in got)
    assert eq.ignored["terminal symbol on a non-gas layer"] == 3        # the count of every such block is unchanged
