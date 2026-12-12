"""Independent regression checks for the one-round engine and its persistent caches."""
import json
import shutil
from types import SimpleNamespace

import ezdxf
import pytest
from openpyxl import load_workbook

from medgas_architect import learning, legend_mode, pipeline, stagecache
from medgas_architect.understand import engine, visual
from synthetic_e5 import make_e5


def _read(folder, filename="legend-stage.json"):
    return json.loads((folder / filename).read_text(encoding="utf-8"))


@pytest.fixture
def floor(tmp_path):
    drawing = tmp_path / "wards.dxf"
    rooms = [{"label": "WARD", "w": 5.0}, {"label": "WARD", "w": 7.0}, {"label": "WARD", "w": 6.5}]
    make_e5(drawing, [{"title": "FIRST FLOOR PLAN", "bottom": rooms, "top": rooms,
                       "shaft": False, "corridor_label": "CORRIDOR"}], door_style="gap")
    return drawing


def _run(path, name, answers=None, **settings):
    out = path.parent / name
    project = dict(one_round=True, legend_answers=answers or {}, question_pictures=False, **settings)
    result = pipeline.run(str(path), out, unit="m", maps=False, cache_dir=path.parent / "cache",
                          project=project, legend=True)
    return result, _read(out), _read(out, "questions.json")["cards"]


def test_notes_on_all_cards_are_recorded_without_choosing_an_answer(floor):
    store = floor.parent / "store.json"
    _, _, page = _run(floor, "page", learning_store=str(store))
    ids = [card["id"] for card in page]
    assert {"room_block", "unit_place", "riser", "valve_box", "corridors"} <= {card["kind"] for card in page}
    notes = {cid: f"Review {cid}" for cid in ids}
    result, stage, cards = _run(floor, "notes", {"_round_done": True, "_round_cards": ids, "descriptions": notes},
                                learning_store=str(store))
    assert result.get("dxf") and result["dxf"].is_file() and not cards
    record = stage["one_round"]
    assert record["answered"] == 0 and record["skipped"] == len(ids)
    assert set(notes.values()) == {row["answers"][0] for row in learning.Store.load(store).listing()}
    assert set(notes.values()) == {note["text"] for note in stage["described"]}
    assert all(a["on_page"] for a in record["assumptions"])
    assert all("one_round_default" in card for card in page)
    assert all("not asked" not in item["message"] for item in stage["items"] if item["code"] == "L-ASSUMED")
    control, _, _ = _run(floor, "skip", {"_round_done": True, "_round_cards": ids})
    assert result["legend"]["completeness"]["units"] == control["legend"]["completeness"]["units"] > 0
    assert _read(floor.parent / "notes", "network.json") == _read(floor.parent / "skip", "network.json")


def test_learned_units_and_disputes_survive_regeneration(floor):
    _, _, page = _run(floor, "page")
    card = next(c for c in page if c["kind"] == "room_block")
    store = learning.Store(floor.parent / "store.json")
    store.record(card, card["answers"][0]["value"], "another.dxf", "2026-01-01")
    store.save()
    result, stage, _ = _run(floor, "draw", {"_round_done": True}, learning_store=str(store.path))
    assert len(stage["learned"]["applied"]) == 1
    units = result["plan"]["legend"]["units"]
    assert units and all(u["learned"] for u in units)
    doc = ezdxf.readfile(result["dxf"])
    assert sum("LEARNED" in e.dxf.text for e in doc.modelspace().query("TEXT")) == len(units)
    workbook = load_workbook(result["xlsx"], read_only=True)
    assert sum("learned answer" in str(row) for row in workbook["Completeness"].values) == len(units)
    workbook.close()
    store.record(card, "none", "different.dxf", "2026-01-02")
    store.save()
    _, stage, page = _run(floor, "dispute", learning_store=str(store.path))
    conflict = next(c for c in page if c["kind"] == "room_block")
    assert not stage["learned"]["applied"]
    assert len(conflict["earlier_answers"]["answers"]) == 2


def test_a_note_remains_inactive_when_edited(tmp_path):
    store = learning.Store(tmp_path / "store.json")
    card = {"subjects": [{"key": "A"}], "signature": {"kind": "riser", "evidence": {"floor": "A"}}}
    sid = store.describe(card, "Review this", "new.dxf", "2026-01-01")
    store.settle(sid, "Edited text", "2026-01-02")
    assert store.entries[sid]["state"] == "described"
    assert store.entries[sid]["answers"][0]["source"] == "new.dxf"


def test_renamed_input_restores_the_right_output_paths(floor):
    answers = {"_round_done": True}
    _run(floor, "first", answers)
    renamed = floor.with_name("renamed.dxf")
    shutil.copyfile(floor, renamed)
    r, _, _ = _run(renamed, "second", answers)
    assert r["dxf"].is_file() and r["xlsx"].is_file()
    assert r["dxf"].name == "renamed-MGA.dxf"
    assert not (floor.parent / "second" / "wards-MGA.dxf").exists()
    assert "reading" in r["stage_cache"]["reused"]


def test_extraction_obeys_version_and_recovers_truncation(tmp_path, monkeypatch):
    path = tmp_path / "test.dxf"
    path.write_bytes(b"unchanged")
    calls = []
    def extract(source):
        calls.append(source)
        return {"read": len(calls)}
    monkeypatch.setattr(engine.X, "extract", extract)
    assert engine._cached_extract(path, tmp_path) == engine._cached_extract(path, tmp_path) == {"read": 1}
    next(tmp_path.glob("extract-*.pkl")).write_bytes(b"")
    assert engine._cached_extract(path, tmp_path) == {"read": 2}
    monkeypatch.setattr(stagecache, "_IDENTITY", "new build")
    assert engine._cached_extract(path, tmp_path) == {"read": 3}


def test_model_prompt_and_failure_are_not_stale(floor, monkeypatch):
    provider = SimpleNamespace(label="visual", model="first")
    q = dict(schema=visual.SCHEMA_ID, drawing_sha16="a"*16, floor={"id": "F1"}, geometry={}, legend_blocks=[])
    before = visual.cache_key(q, provider)
    provider.model = "second"
    assert before != visual.cache_key(q, provider)
    calls = []
    def stage(*args, **kwargs):
        calls.append((visual.prompt(), provider.model))
        status = "failed" if len(calls) == 1 else "read"
        return {"status": "run", "reason": None, "floors": {"F1": {"status": status}}}, {}
    monkeypatch.setattr(legend_mode, "visual_stage", stage)
    _run(floor, "setup")
    out = floor.parent / "setup"
    def read():
        sc = stagecache.StageCache(floor.parent / "cache", floor, "stable")
        legend_mode.run_stage(floor, out, pipeline.load_state(out), _read(out, "understanding.json"), {},
                              pictures=False, provider=provider, recognised=[], stage_cache=sc, reading_key="same")
    read()
    read()
    read()
    assert len(calls) == 2
    monkeypatch.setattr(visual, "prompt", lambda: "revised")
    read()
    assert len(calls) == 3
    provider.model = "third"
    read()
    assert len(calls) == 4


def test_visual_riser_and_polygon_need_explicit_confirmation(floor, monkeypatch):
    point = [2.0, 7.2]
    area = [[1, 6.1], [5, 6.1], [5, 8.3], [1, 8.3]]
    data = {"F1": {"riser": {"point": point, "point_m": point, "status": "inferred", "evidence": "candidate"},
                   "declared_corridors": [{"id": "D1", "polygon_m": area, "checked": {"area_m2": 8.8},
                                           "status": "inferred", "evidence": "candidate", "preselect": True}]}}
    monkeypatch.setattr(legend_mode, "visual_stage", lambda *a, **kw: ({"status": "run", "floors": {}}, data))
    _, _, page = _run(floor, "open")
    riser = next(c for c in page if c["kind"] == "riser")
    candidate = next(o for o in riser["answers"] if o.get("by") == "visual reading")
    _, stage, _ = _run(floor, "ignored", {"_round_done": True})
    assert stage["risers"]["F1"]["xy_m"] != candidate["xy_m"]
    assert stage["risers"]["F1"]["provenance"] == "assumed"
    assert not any(p.get("corridor") for polygons in stage["answers_used"].get("corridor_polygons", {}).values() for p in polygons)
    assert not any(a["basis"].endswith("visual reading") for a in stage["one_round"]["assumptions"])
    name = riser["subjects"][0]["key"]
    _, chosen, _ = _run(floor, "selected", {"_round_done": True, "risers": {name: {"xy_m": candidate["xy_m"]}}})
    assert chosen["risers"]["F1"]["xy_m"] == candidate["xy_m"]
    assert chosen["risers"]["F1"]["provenance"] == "engineer"


def test_final_review_carries_rules_demand_failures_and_pressure_scope():
    floor = {"id": "F1", "name": "GROUND", "bbox": [0, 0, 20000, 10000]}
    rules = [{"id": "RULE-A", "type": "check.gas_rooms", "status": "FAIL", "measured": "wrong room",
              "locations": [{"id": "unit-b", "floor": "F1", "xy": [9000, 5000]}]}]
    validator = {"demands": [{"demand": "unit-a", "final": "unconnected", "detail": "no path"}]}
    checks = {"items": [{"code": "I-PRESSURE", "level": "fix", "gas": gas, "message": "requires review"}
                        for gas in ("O2", "VAC")]}
    calc = {"gases": {"O2": {"source_provisional": True, "pressure_scope_only": True, "not_judged_because": ["provisional source, plant-to-riser loss not established"]},
                      "VAC": {"not_judged_because": ["unknown flow"]}}}
    result = legend_mode.violation_items(validator, {}, [floor], .001, rules=rules, checks=checks, calc=calc)
    items = result["items"]
    assert any(i["code"] == "V-RULE" and i["where_m"] == [9., 5.] and "RULE-A" in i["message"] for i in items)
    assert any(i["code"] == "V-DEMAND" and "unit-a" in i["message"] for i in items)
    assert next(i for i in items if i.get("gas") == "O2")["level"] == "look"
    assert next(i for i in items if i.get("gas") == "VAC")["level"] == "fix"


def test_skipped_existing_pipes_have_explicit_default_and_assumption(floor):
    from test_v50_proposals import _with_pipes
    doc = ezdxf.readfile(floor)
    _with_pipes(doc)
    doc.saveas(floor)
    _, _, page = _run(floor, "page")
    card = next(c for c in page if c["kind"] == "drawn_pipes")
    assert card["one_round_default"]["answers"] == {"drawing": "route_anew"}
    _, stage, _ = _run(floor, "draw", {"_round_done": True, "_round_cards": [c["id"] for c in page]})
    assert next(i for i in stage["items"] if i["code"] == "L-DRAWN-PIPES")["message"].startswith("ASSUMED")
    assert next(a for a in stage["one_round"]["assumptions"] if a["kind"] == "drawn_pipes")["on_page"]


def test_scope_and_lower_bounds_never_imply_pressure_approval():
    calc = {"gases": {
        "O2": {"pressure": True, "pressure_state": "incomplete", "source_provisional": True,
               "pressure_lower_bound_only": True, "not_judged_because": ["Unknown drop"]},
        "VAC": {"pressure": True, "pressure_state": "complete", "terminals": [{"within_limit": False}]},
        "MA4": {"pressure": True, "pressure_state": "complete", "terminals": [{"within_limit": True}]}}}
    result = legend_mode.pressure_notice({"status": "COMPLETE-WITH-ASSUMPTIONS", "headline": "Routing"}, calc)
    assert result["pressure_review"]["O2"]["state"] == "not judged"
    assert result["pressure_review"]["VAC"]["state"] == "failed"
    assert "MA4" not in result["pressure_review"]
    assert "Pressure not approved" in result["headline"]
    assert "terminal" in result["headline"]
