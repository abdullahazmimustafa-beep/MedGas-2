"""An untouched one-round drawing keeps its routing provenance through recalculation."""
import copy
import json
from pathlib import Path
import sys

import pytest

from medgas_recalc import run


def test_reader_coordinates_keep_unedited_connections():
    before = {"edges": [{"pts": [(2.6, .2), (2.5500000000000003, .15)], "route": "strict"},
                        {"pts": [(15., 14.2), (14.95, 14.350000000000001)], "route": "direct"}]}
    after = {"edges": [{"pts": [(2.6, .2), (2.55, .15)], "demand": "A"},
                       {"pts": [(15., 14.2), (14.95, 14.35)], "demand": "B"},
                       {"pts": [(2.6, .2), (2.5501, .15)], "demand": "C"}]}
    run.annotate_edit(before, after)
    assert after["routes"]["units"] == {"A": "strict", "B": "direct", "C": "edited"}


def test_route_equivalence_checks_gases_demands_root_and_topology():
    floor = {"root": (0, 0), "edges": [
        {"pts": [(0, 0), (0, 1)], "level": "zone", "gases": ["O2"]},
        {"pts": [(0, 1), (1, 1)], "level": "terminal", "zone": "Z", "demand": "A", "gases": ["O2"]}]}
    read = copy.deepcopy(floor)
    read["edges"][0]["pts"].reverse()
    assert run._same_routes(floor, read)
    for field, changed in [("gases", ["MA4"]), ("zone", "Y"), ("demand", "B"),
                           ("pts", [(0, 1), (.5, 1.1), (1, 1)])]:
        different = copy.deepcopy(read)
        different["edges"][-1][field] = changed
        assert not run._same_routes(floor, different)
    assert not run._same_routes(floor, dict(read, root=(0, 1)))
    assert not run._same_routes(floor, dict(read, edges=read["edges"][1:]))


def _load(where, name):
    return json.loads((where / (name + ".json")).read_text(encoding="utf-8"))


def test_unedited_routes_keep_status_and_recalculate_capacity(tmp_path):
    import medgas_architect
    engine_tests = Path(medgas_architect.__file__).resolve().parents[1] / "tests"
    if not (engine_tests / "synthetic_e5.py").is_file():
        pytest.skip("needs engine 5.2.1 synthetic drawing generator")
    from medgas_architect import pipeline
    from medgas_architect.plan.proposals import recommended
    sys.path.insert(0, str(engine_tests))
    try:
        from synthetic_e5 import make_e5
    finally:
        sys.path.pop(0)
    drawing = tmp_path / "wards.dxf"
    rooms = [{"label": "WARD", "w": w} for w in (5., 7.2, 5.5)]
    make_e5(drawing, [{"title": "GROUND FLOOR PLAN", "corridor_label": "CORRIDOR",
                       "bottom": rooms, "top": rooms, "shaft": True}], door_style="gap")
    source, page, result = tmp_path / "draw", tmp_path / "page", tmp_path / "result"
    project = dict(one_round=True, question_pictures=False, hospital_beds=60)
    pipeline.run(str(drawing), page, unit="m", maps=False, legend=True, project=project)
    cards = _load(page, "questions")["cards"]
    answers = dict(recommended(cards, {}), _round_done=True, _round_cards=[c["id"] for c in cards])
    pipeline.run(str(drawing), source, unit="m", maps=False, legend=True, project=dict(project, legend_answers=answers))
    original = _load(source, "legend-result")["completeness"]
    assert original["route_levels"]["strict"] == original["units"] == 6
    assert _load(source, "calculation")["hospital_beds"]["value"] == 60
    edit = tmp_path / "edit.dxf"
    run.export_edit(source, drawing, edit)
    report = run.recalc(source, drawing, edit, result, project={"hospital_beds": 140})
    assert report["status"] == "done"
    assert _load(result, "calculation")["hospital_beds"]["value"] == 140
    assert _load(result, "plan")["hospital_beds"] == 140
    assert _load(result, "network") == _load(source, "network")
    refreshed = _load(result, "legend-result")["completeness"]
    assert refreshed["route_levels"] == original["route_levels"]
    assert refreshed["status"] == original["status"]
    assert not any(item["code"] == "L-EDITED" for item in refreshed["other_items"])
