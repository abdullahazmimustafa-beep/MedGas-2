"""Final fix wave (plan 2, before the Mac build): final review I1, I2, M4 and the Task 7t faults F1-F4.

Every rule here is general: no hospital name, no fixed coordinate; the values it uses are settings
(config/conventions.json, config/verification.json)."""
import json
import os
import sys
from pathlib import Path
from types import SimpleNamespace as NS

import ezdxf
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from synthetic import make_floor  # noqa: E402
from helpers import PROJECT  # noqa: E402


# ---- I1: text that is a zone mark (on the zone layer) is never a room-name candidate --------------------------------
def test_a_text_on_the_zone_layer_is_never_a_room_name():
    from medgas_architect.understand.rooms import is_room_name
    box = (0, 0, 100, 100)
    for layer in ("MG-ZONE", "mg_zones", "MG-ZONE-LABEL"):
        assert not is_room_name(NS(id="T1", text="Z01", layer=layer, x=5, y=5, owner=None), box)
        assert not is_room_name(NS(id="T2", text="WARD 3", layer=layer, x=5, y=5, owner=None), box)
    assert is_room_name(NS(id="T3", text="WARD 3", layer="A-TEXT", x=5, y=5, owner=None), box)


def test_a_zone_mark_in_a_room_gives_the_room_no_label(tmp_path):
    from medgas_architect.understand.engine import understand, load_state
    p = tmp_path / "floor.dxf"
    make_floor(str(p), {"rooms_per_side": 3})
    doc = ezdxf.readfile(str(p))
    msp = doc.modelspace()
    t = next(t for t in msp.query("TEXT") if t.dxf.text == "WARD 1")
    at = t.dxf.insert
    msp.delete_entity(t)
    doc.layers.add("MG-ZONE")
    msp.add_text("Z01", height=0.25, dxfattribs={"layer": "MG-ZONE"}).set_placement((at[0], at[1]))
    doc.saveas(str(p))
    understand(str(p), str(tmp_path / "u"), unit="m", project=PROJECT, maps=False)
    S = load_state(str(tmp_path / "u"))
    sp = next(iter(S["spaces"].values()))
    reg = sp.region_at(at[0], at[1])
    assert reg is not None and not any(txt == "Z01" for _, txt in reg.labels)
    assert not any(x.text == "Z01" for x in sp.room_texts)


# ---- M4: a region signature does not depend on the order the drawing stores its texts -------------------------------
def test_signature_labels_are_sorted_and_the_match_ignores_their_order():
    from medgas_architect.answers import signature_of, _orphan_reason
    a = NS(centroid=(10.0, 20.0), labels=[("T2", "WARD 3"), ("T1", "BED BAY")])
    b = NS(centroid=(10.0, 20.0), labels=[("T1", "BED BAY"), ("T2", "WARD 3")])
    assert signature_of(a, "GF", 1.0) == signature_of(b, "GF", 1.0)
    assert signature_of(a, "GF", 1.0)["label"] == "BED BAY WARD 3"
    old = {"floor_name": "GF", "centroid_m": [10.0, 20.0], "label": "WARD 3 BED BAY"}      # saved before the sort
    assert _orphan_reason(b, old, 1.0, "GF") is None
    assert _orphan_reason(a, dict(old, label="WARD 4 BED BAY"), 1.0, "GF") == "region label differs from the answered signature"


# ---- I2: an answer that no longer matches the drawing is listed for the engineer, with its place --------------------
def _orphan_answers(tmp_path):
    from medgas_architect.answers import signature_of
    from medgas_architect.understand.engine import understand, load_state
    p = tmp_path / "floor.dxf"
    truth = make_floor(str(p), {"rooms_per_side": 3})
    understand(str(p), str(tmp_path / "u0"), unit="m", project=PROJECT, maps=False)
    S0 = load_state(str(tmp_path / "u0"))
    fid, reg = next((f_, r) for f_, sp in S0["spaces"].items() for r in sp.regions.values() if "WARD 1" in " ".join(t for _, t in r.labels))
    name = next(fl.name for fl in S0["floors"] if fl.id == fid)
    sig = signature_of(reg, name, S0["f"])
    sig["centroid_m"][0] += 2.0                                  # the room moved since it was answered
    a = tmp_path / "answers.json"
    a.write_text(json.dumps({"format": "medgas-answers/1.0", "regions": [{"floor": fid, "region": reg.id, "signature": sig, "kind": "prohibited", "by": "engineer"}]}))
    return p, truth, a, fid, reg, sig


def test_an_orphan_carries_its_place_and_label(tmp_path):
    from medgas_architect.answers import load_answers, to_project
    from medgas_architect.understand.engine import understand
    p, _, a, fid, reg, sig = _orphan_answers(tmp_path)
    model = understand(str(p), str(tmp_path / "u1"), unit="m", project=to_project(load_answers(a), PROJECT), maps=False)
    o = model["answers"]["orphans"]
    assert len(o) == 1 and o[0]["floor"] == fid and o[0]["region"] == reg.id
    assert o[0]["where_m"] == sig["centroid_m"] and o[0]["label"] == sig["label"] and o[0]["answer"] == "prohibited"


def test_orphans_become_items_for_the_engineer():
    from medgas_architect.validate.invariants import orphan_items
    items = orphan_items([{"floor": "F1", "region": "R12", "why": "region centroid is more than 0.5 m from the answered signature",
                           "where_m": [3.0, 4.0], "label": "WARD 1", "answer": "ward", "by": "engineer"}])
    assert len(items) == 1
    it = items[0]
    assert it["code"] == "I-ORPHAN" and it["level"] == "confirm" and it["floor"] == "F1" and it["where_m"] == [3.0, 4.0]
    assert "no longer matches the drawing" in it["message"] and "WARD 1" in it["message"] and "ward" in it["message"]
    assert orphan_items([]) == [] and orphan_items(None) == []


def test_a_draw_lists_an_orphan_answer_and_marks_it(tmp_path):
    from medgas_architect.api import run_job
    p, truth, a, fid, reg, sig = _orphan_answers(tmp_path)
    r = run_job(p, tmp_path / "run", unit="m", answers_file=a, mode="auto-planned",
                project=dict(PROJECT, source={"floor": fid, "xy": list(truth["source"])}))
    orph = [x for x in r["for_engineer"] if x.get("code") == "I-ORPHAN"]
    assert len(orph) == 1 and orph[0]["where_m"] == sig["centroid_m"]
    doc = ezdxf.readfile(r["files"]["dxf"])
    assert any(t.dxf.text == "I-ORPHAN" for t in doc.modelspace().query("TEXT[layer=='MG-CHECK']"))


# ---- Task 7t F4: a shaft label makes a region a shaft only when the region is small (config cap) --------------------
def test_a_large_room_whose_labels_are_a_shaft_tag_and_zone_marks_is_not_a_shaft():
    """Task 7t F4, general form: a large room (12 x 10 m) carrying a riser tag plus the engineer's zone marks and a
    room name is not closed as a shaft; its overruled tag is an item with the room's place (a marker on MG-CHECK)."""
    from helpers import understand_spec
    from medgas_architect.understand.rooms import shaft_label_items
    for label in ("RISER", "RISER\\PSTAFF LOUNGE"):
        _, S, _ = understand_spec({"rooms_per_side": 3, "room_w": 12.0, "room_d": 10.0, "prohibited_label": label.replace("\\P", " / ")})
        sp = next(iter(S["spaces"].values()))
        (reg,) = [r for r in sp.regions.values() if any("RISER" in t for _, t in r.labels)]
        assert reg.area_m2 > 100 and reg.kind != "shaft", (label, reg.kind)
        items = [u for u in shaft_label_items(S["spaces"], S["f"]) if reg.id in u["id"]]
        assert len(items) == 1 and items[0]["where_m"] and items[0]["floor"] == reg.floor
        assert "region labelled as a shaft but larger than a shaft" == items[0]["decision"]


def test_a_small_room_with_only_a_shaft_label_stays_a_shaft():
    from helpers import understand_spec
    _, S, _ = understand_spec({"rooms_per_side": 4, "room_w": 4.0, "room_d": 5.0, "prohibited_label": "RISER"})
    sp = next(iter(S["spaces"].values()))
    (reg,) = [r for r in sp.regions.values() if any("RISER" in t for _, t in r.labels)]
    assert reg.area_m2 <= 30 and reg.kind == "shaft"


def test_the_cap_is_a_setting_justified_on_more_than_one_drawing():
    cfg = json.loads((Path(__file__).resolve().parent.parent / "medgas_architect" / "config" / "conventions.json").read_text(encoding="utf-8"))
    note = cfg["note_on_shaft_max_area_m2"]
    assert cfg["shaft_max_area_m2"] == 30
    assert "only when" in note and "whatever its size" not in note


# ---- Task 7t F1-F3 and the stopped-run cause: what was silent becomes items (per floor) and markers -----------------
from medgas_architect.validate import invariants as INV  # noqa: E402

FLOORS = [{"id": "F1", "bbox": (0, 0, 100, 100)}, {"id": "F2", "bbox": (200, 0, 300, 100)}]
NET = NS(floors={"F1": {"edges": [], "failures": []}, "F2": {"edges": [], "failures": []}})


def _V(finals, planned=None):
    dem = [{"demand": d, "final": f, "detail": f} for d, f in finals]
    ok = sum(1 for _, f in finals if f == "correctly connected")
    n = planned if planned is not None else sum(1 for _, f in finals if f != "awaiting engineering clarification")
    return {"summary": {"connection_rate": f"{ok}/{n}", "violations_by_type": {}}, "demands": dem, "violations": []}


def _reg(i, xy, status="confirmed_required", floor="F1"):
    return {"id": i, "floor": floor, "xy": list(xy), "status": status}


def _IV(g7=(), g1=()):
    return {"summary": {}, "items": {"G7_wall_crossing": list(g7), "G1_exterior": list(g1)}}


def test_open_positions_are_one_item_per_floor_and_one_marker_each():
    V = _V([("D1", "correctly connected"), ("D2", "awaiting engineering clarification"), ("D3", "awaiting engineering clarification")])
    reg = [_reg("D1", (10, 10)), _reg("D2", (20, 10), "ambiguous"), _reg("D3", (30, 10), "unresolved"), _reg("D4", (210, 10), "unresolved", "F2"),
           _reg("D5", (220, 10), "excluded", "F2")]
    out = INV.check_run(V, {"zones": [{"floor": "F1", "demands": ["D1"]}]}, NET, {"gases": {}}, reg, FLOORS, 1.0)
    it = [i for i in out["items"] if i["code"] == "I-POSITIONS"]
    assert [i["floor"] for i in it] == ["F1", "F2"]
    assert "2 position(s)" in it[0]["message"] and "D2" in it[0]["message"] and "D3" in it[0]["message"]
    assert it[0]["level"] == "confirm" and it[0]["where_m"] is None
    marks = [m for m in out["markers"] if m["code"] == "I-POSITIONS"]
    assert [(m["id"], m["where_m"]) for m in marks] == [("D2", [20.0, 10.0]), ("D3", [30.0, 10.0]), ("D4", [210.0, 10.0])]


def test_wall_penetrations_needing_approval_are_items_per_floor_with_a_marker_per_crossing():
    V = _V([("D1", "correctly connected")])
    reg = [_reg("D1", (10, 10))]
    g7 = [{"status": "UNVERIFIED", "floor": "F1", "xy": [5.0, 6.0], "gases": ["O2"], "why": "partition penetration: needs engineer authorisation (policy conditional)"},
          {"status": "UNVERIFIED", "floor": "F1", "xy": [7.0, 6.0], "gases": ["VAC"], "why": "partition penetration: needs engineer authorisation (policy conditional)"},
          {"status": "PASS", "floor": "F1", "xy": [9.0, 6.0], "gases": ["O2"]},
          {"status": "FAIL", "floor": "F2", "xy": [205.0, 6.0], "gases": ["O2"], "why": "wall penetration forbidden by policy"}]
    out = INV.check_run(V, {"zones": [{"floor": "F1", "demands": ["D1"]}]}, NET, {"gases": {}}, reg, FLOORS, 0.5, IV=_IV(g7=g7))
    it = [i for i in out["items"] if i["code"] == "I-WALLS"]
    assert [(i["floor"], i["level"]) for i in it] == [("F1", "confirm"), ("F2", "fix")]
    assert "2 wall crossing(s)" in it[0]["message"] and "authorisation" in it[0]["message"]
    marks = [m["where_m"] for m in out["markers"] if m["code"] == "I-WALLS"]
    assert marks == [[2.5, 3.0], [3.5, 3.0], [102.5, 3.0]]


def test_pipe_the_verifier_cannot_prove_inside_is_an_item_per_floor():
    V = _V([("D1", "correctly connected")])
    reg = [_reg("D1", (10, 10))]
    why = "the drawing does not close this floor's perimeter: inside/outside not provable (within the structural grid)"
    g1 = [{"status": "UNVERIFIED", "gas": "O2", "floor": "F1", "seg": [[0, 0], [10, 0]], "len_m": 10.0, "why": why},
          {"status": "UNVERIFIED", "gas": "O2", "floor": "F1", "seg": [[10, 0], [10, 5]], "len_m": 5.0, "why": why},
          {"status": "UNVERIFIED", "gas": "VAC", "floor": "F1", "seg": [[50, 50], [60, 50]], "len_m": 10.0, "why": why}]
    out = INV.check_run(V, {"zones": [{"floor": "F1", "demands": ["D1"]}]}, NET, {"gases": {}}, reg, FLOORS, 1.0, IV=_IV(g1=g1))
    it = [i for i in out["items"] if i["code"] == "I-ENVELOPE"]
    assert len(it) == 1 and it[0]["floor"] == "F1" and it[0]["level"] == "confirm"
    assert "25.0 m" in it[0]["message"] and "O2" in it[0]["message"] and "VAC" in it[0]["message"] and "not provable" in it[0]["message"]
    marks = [m for m in out["markers"] if m["code"] == "I-ENVELOPE"]
    assert len(marks) == 2                                         # one per connected run of segments


def test_a_floor_with_nothing_routed_names_its_cause():
    from medgas_architect.understand.rooms import Region
    import numpy as np
    big = Region("R9", "F1", "shaft", [("t", "RISER")], None, "", 4700.0, (0, 0, 100, 100), (50.0, 50.0), None, [])
    sp = NS(regions={"R9": big}, region_at=lambda x, y: big)
    V = _V([("D1", "unconnected"), ("D2", "unconnected")])
    reg = [_reg("D1", (10, 10)), _reg("D2", (20, 10))]
    net = NS(floors={"F1": {"edges": [], "failures": [{"demand": "D1", "floor": "F1", "reason": "no passable route"},
                                                        {"demand": "D2", "floor": "F1", "reason": "no passable route"}]}})
    P = {"zones": [{"floor": "F1", "demands": ["D1", "D2"]}], "risers": {"F1": {"xy": [40.0, 40.0]}}, "source": {"floor": "F1", "xy": [41.0, 40.0]}}
    out = INV.check_run(V, P, net, {"gases": {}}, reg, FLOORS, 1.0, spaces={"F1": sp})
    it = [i for i in out["items"] if i["code"] == "I-STOPPED"]
    assert len(it) == 1 and it[0]["floor"] == "F1" and it[0]["level"] == "fix" and it[0]["where_m"] == [40.0, 40.0]
    assert "none of its 2 planned outlet(s)" in it[0]["message"] and "R9" in it[0]["message"] and "shaft" in it[0]["message"]
    # a floor that routes some of its outlets has no such item
    V2 = _V([("D1", "correctly connected"), ("D2", "unconnected")])
    out2 = INV.check_run(V2, P, net, {"gases": {}}, reg, FLOORS, 1.0, spaces={"F1": sp})
    assert not [i for i in out2["items"] if i["code"] == "I-STOPPED"]


def test_markers_are_drawn_for_the_new_items(tmp_path):
    from medgas_architect.export.dxf_out import check_marks
    chk = {"items": [], "not_routed": [], "markers": [{"code": "I-WALLS", "id": "F1-1", "floor": "F1", "where_m": [1.0, 2.0]},
                                                      {"code": "I-POSITIONS", "id": "D7", "floor": "F1", "where_m": [3.0, 4.0]}]}
    assert check_marks(chk) == [("WALL", [1.0, 2.0]), ("OPEN D7", [3.0, 4.0])]


def test_a_stopped_run_names_the_cause_in_its_message(monkeypatch, tmp_path):
    import medgas_architect.pipeline as PL
    from medgas_architect.api import run_job
    cause = {"id": "I-STOPPED-F1", "code": "I-STOPPED", "level": "fix", "floor": "F1", "where_m": [1.0, 2.0], "question": "nothing routed on this floor",
             "note": "x", "gas": None,
             "message": "floor F1: none of its 3 planned outlet(s) is routed. Cause: no route from the riser: it stands in region R99, read as shaft."}

    def run(drawing, out, **k):
        out = Path(out); out.mkdir(parents=True, exist_ok=True)
        return {"mode": "auto-planned", "dxf": out / "x.dxf", "xlsx": out / "x.xlsx",
                "validation": {"summary": {"connection_rate": "0/3", "pressure_within_limit": {}}},
                "plan": {"unresolved": []}, "network": NS(floors={"F1": {"failures": []}}),
                "check": {"items": [cause], "not_routed": [{"id": "D1", "floor": "F1", "reason": "no passable route"}], "state_counts": {}}}
    monkeypatch.setattr(PL, "run", run)
    p = tmp_path / "a.dxf"; p.write_text("0\nEOF\n")
    res = run_job(p, tmp_path / "job", unit="m")
    assert res["status"] == "stopped" and "region R99" in res["message"] and "I-STOPPED" in res["message"]
    assert any(x["code"] == "I-STOPPED" for x in res["for_engineer"])


# ---- re-review N1: the high-volume markers have their own muted layers; MG-CHECK keeps what needs action ------------
def test_each_marker_kind_lands_on_its_layer_and_clear_removes_exactly_these(tmp_path):
    from medgas_architect.export.dxf_out import add_check_markers, check_marks_on_layers, MARKER_LAYERS
    chk = {"items": [{"code": "I-ORPHAN", "where_m": [9.0, 9.0]}], "not_routed": [{"id": "D1", "where_m": [8.0, 8.0]}],
           "markers": [{"code": "I-WALLS", "id": "F1-UNVERIFIED-1", "floor": "F1", "where_m": [1.0, 2.0], "level": "confirm"},
                       {"code": "I-WALLS", "id": "F1-FAIL-1", "floor": "F1", "where_m": [1.5, 2.0], "level": "fix"},
                       {"code": "I-POSITIONS", "id": "D7", "floor": "F1", "where_m": [3.0, 4.0], "level": "confirm"},
                       {"code": "I-ENVELOPE", "id": "F1-UNVERIFIED-1", "floor": "F1", "where_m": [5.0, 6.0], "level": "confirm"}]}
    got = check_marks_on_layers(chk)
    assert got == [("MG-CHECK", "I-ORPHAN", [9.0, 9.0]), ("MG-CHECK", "NOT ROUTED D1", [8.0, 8.0]),
                   ("MG-CHECK-WALL", "WALL", [1.0, 2.0]), ("MG-CHECK", "WALL", [1.5, 2.0]),
                   ("MG-CHECK-OPEN", "OPEN D7", [3.0, 4.0]), ("MG-CHECK-ENVELOPE", "ENVELOPE", [5.0, 6.0])]
    p = tmp_path / "out.dxf"
    doc = ezdxf.new()
    doc.layers.add("MG-CHECK-FAIL", color=1)
    doc.modelspace().add_line((0, 0), (1, 1), dxfattribs={"layer": "MG-CHECK-FAIL"})
    doc.saveas(str(p))
    add_check_markers(p, chk, 1.0, clear=True)
    d = ezdxf.readfile(str(p))
    assert d.layers.get("MG-CHECK").color == 1
    for lay in ("MG-CHECK-WALL", "MG-CHECK-OPEN", "MG-CHECK-ENVELOPE"):
        assert d.layers.get(lay).color == MARKER_LAYERS[lay] and MARKER_LAYERS[lay] not in (1, 7)
        assert len(d.modelspace().query(f"CIRCLE[layer=='{lay}']")) == 1
    assert len(d.modelspace().query("CIRCLE[layer=='MG-CHECK']")) == 3
    add_check_markers(p, chk, 1.0, clear=True)                          # written again: replaced, not added
    d = ezdxf.readfile(str(p))
    assert len(d.modelspace().query("CIRCLE[layer=='MG-CHECK-WALL']")) == 1
    add_check_markers(p, {"items": [], "not_routed": []}, 1.0, clear=True)
    d = ezdxf.readfile(str(p))
    assert not [e for e in d.modelspace() if e.dxf.layer.startswith("MG-CHECK") and e.dxf.layer != "MG-CHECK-FAIL"]
    assert len(d.modelspace().query("LINE[layer=='MG-CHECK-FAIL']")) == 1      # never touched


def test_markers_carry_their_level():
    V = _V([("D1", "correctly connected")])
    g7 = [{"status": "UNVERIFIED", "floor": "F1", "xy": [5.0, 6.0], "gases": ["O2"], "why": "x"},
          {"status": "FAIL", "floor": "F1", "xy": [7.0, 6.0], "gases": ["O2"], "why": "y"}]
    out = INV.check_run(V, {"zones": [{"floor": "F1", "demands": ["D1"]}]}, NET, {"gases": {}}, [_reg("D1", (10, 10))], FLOORS, 1.0, IV=_IV(g7=g7))
    assert [m["level"] for m in out["markers"]] == ["confirm", "fix"]


def test_the_workbook_names_the_layer_of_each_marked_place():
    from medgas_architect.export.excel_out import marked_place_rows
    chk = {"markers": [{"code": "I-WALLS", "id": "F1-UNVERIFIED-1", "floor": "F1", "where_m": [1.0, 2.0], "level": "confirm"},
                       {"code": "I-WALLS", "id": "F1-FAIL-1", "floor": "F1", "where_m": [1.5, 2.0], "level": "fix"},
                       {"code": "I-POSITIONS", "id": "D7", "floor": "F2", "where_m": [3.0, 4.0], "level": "confirm"}]}
    rows = marked_place_rows(chk)
    assert rows[1][0] == "Marked places" and "layer" in rows[1][5]
    assert rows[2:] == [["I-WALLS", "confirm", "", "F1", "1, 2", "WALL on layer MG-CHECK-WALL"],
                        ["I-WALLS", "fix", "", "F1", "1.5, 2", "WALL on layer MG-CHECK"],
                        ["I-POSITIONS", "confirm", "", "F2", "3, 4", "OPEN D7 on layer MG-CHECK-OPEN"]]
    assert marked_place_rows({}) == []
