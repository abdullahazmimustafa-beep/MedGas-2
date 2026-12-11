"""Engine 5.1, integration test of bdab454 in the application on the first real legend drawing (data/integ8): what kept
the run from settling, reproduced on synthetic floors (no drawing-specific rule)."""
import copy
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_v51_recovery import run_with, again                                  # noqa: E402
from test_v50_corridor_routing import floor                                    # noqa: E402

SPLIT = [floor(grid_lines=[{"x": 9.0, "layer": "A-WALL"}])]                    # a wall across the corridor


def cards(d, name):
    return json.load(open(os.path.join(d, name, "questions.json")))["cards"]


def test_1_a_valve_box_kept_for_the_edit_stage_is_not_asked_again_and_counts_as_the_engineers_decision():
    truth, r, q, ans, d, p = run_with(SPLIT)
    vc = [c for c in q["cards"] if c["kind"] == "valve_box_place"]
    assert vc
    a2 = copy.deepcopy(ans)
    for c in vc:
        a2.setdefault("valve_box_places", {})[c["subjects"][0]["key"]] = "keep"
    r2 = again(p, d, a2, "run2")
    assert not [c for c in cards(d, "run2") if c["kind"] == "valve_box_place"], "a box kept for the edit stage is asked again"
    comp = r2["legend"]["completeness"]
    kept = [row for row in comp["rows"] if row["state"] == "EDIT STAGE"]
    assert kept and all(i["level"] == "decided" for i in comp["items"] if i.get("code") == "C-UNIT" and i["unit"] in {k["unit"] for k in kept})
    assert "left to the edit stage by the engineer" in comp["headline"]
