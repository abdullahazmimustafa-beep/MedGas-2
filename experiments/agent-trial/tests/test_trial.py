"""Tests of the trial's pure parts. No drawing and no API call is needed."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ask_agent import load_kinds, validate_reply      # noqa: E402
from render_floor import make_tiles                   # noqa: E402
from score import count_questions                     # noqa: E402


def test_validate_reply_rejects_unknown_region_and_kind():
    regions = {"R1": {}, "R2": {}}
    reply = [{"region": "R1", "kind": "ward", "confidence": 0.9, "reason": "beds"},
             {"region": "R9", "kind": "ward", "confidence": 0.9, "reason": "x"},
             {"region": "R2", "kind": "spaceship", "confidence": 0.9, "reason": "x"}]
    ok, rejected = validate_reply(reply, regions, load_kinds())
    assert [r["region"] for r in ok] == ["R1"] and len(rejected) == 2


def test_validate_reply_rejects_a_reply_that_is_not_a_list():
    ok, rejected = validate_reply("sorry, I cannot", {"R1": {}}, load_kinds())
    assert ok == [] and len(rejected) == 1


def test_group_questions_one_per_distinct_label():
    unknown = [{"region": "R1", "label": "STORE"}, {"region": "R2", "label": "store "}, {"region": "R3", "label": ""}]
    assert count_questions(unknown) == 2          # one for the label, one for the unnamed region


def test_tiles_cover_floor_without_gaps():
    tiles = make_tiles((0, 0, 100, 60), max_regions=40, regions=[(i, i % 100, i % 60) for i in range(120)])
    assert sum(len(t["regions"]) for t in tiles) == 120 and all(len(t["regions"]) <= 40 for t in tiles)
    assert sorted(r for t in tiles for r in t["regions"]) == list(range(120))
