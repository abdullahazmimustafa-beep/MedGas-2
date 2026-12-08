"""The focused question rule: ask only what changes the result (owner's choice, 2026-12-09)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from score import focused_questions     # noqa: E402


def dem(i, status, family, label=None, floor="F1", region="R1"):
    return {"id": i, "status": status, "floor": floor, "region": region, "room_label": label,
            "representations": [{"family": family}]}


CLASSES = {"BED": {"status": "candidate_geometry"}, "BHU": {"status": "confirmed"}, "DOOR": {"status": "unread"}}


def test_symbol_question_only_for_unconfirmed_families_that_make_positions():
    q = focused_questions([dem("D1", "ambiguous", "BED"), dem("D2", "proposed", "BHU")], CLASSES, {}, {})
    assert q["symbols"] == ["BED"]              # DOOR makes no position: never asked


def test_department_one_question_per_distinct_label():
    ds = [dem("D1", "ambiguous", "BHU", "Store "), dem("D2", "unresolved", "BHU", "store"), dem("D3", "proposed", "BHU", "ICU")]
    assert focused_questions(ds, CLASSES, {}, {})["department_labels"] == ["store"]


def test_unnamed_room_with_positions_is_skipped_when_the_picture_is_confident():
    ds = [dem("D1", "unresolved", "BHU", None, "F1", "R5"), dem("D2", "unresolved", "BHU", None, "F1", "R6")]
    pic = {("F1", "R5"): {"kind": "ward", "confidence": 0.9}, ("F1", "R6"): {"kind": "unknown", "confidence": 0.9}}
    q = focused_questions(ds, CLASSES, pic, {})
    assert q["department_unnamed_rooms"] == [("F1", "R6")]
    assert q["cards"]["department_unnamed"] == 1          # one card per floor


def test_crossed_rooms_one_card_per_floor_and_confident_rooms_dropped():
    crossed = {"F1": ["R7", "R8"], "F2": ["R9"], "F3": []}
    pic = {("F1", "R7"): {"kind": "corridor", "confidence": 0.85}}
    q = focused_questions([], CLASSES, pic, crossed)
    assert q["crossed_rooms"] == [("F1", "R8"), ("F2", "R9")] and q["cards"]["crossed"] == 2


def test_total_cards_adds_the_groups():
    ds = [dem("D1", "ambiguous", "BED", "Store")]
    q = focused_questions(ds, CLASSES, {}, {"F1": ["R2"]})
    assert q["cards"]["total"] == 1 + 1 + 0 + 1


class FakeSpace:
    """Regions are vertical bands 10 units wide: x 0-10 -> R1, 10-20 -> R2, 20-30 -> R3."""
    cell = 0.5
    def __init__(self, kinds):
        self.regions = {k: type("R", (), {"id": k, "kind": v})() for k, v in kinds.items()}
    def region_at(self, x, y):
        return self.regions.get(f"R{int(x // 10) + 1}")


def test_crossed_regions_keeps_only_unsettled_kinds_in_path_order():
    from score import crossed_regions
    space = FakeSpace({"R1": "circulation", "R2": "unlabelled", "R3": "unlabelled"})
    net = {"floors": {"F1": {"edges": [{"pts": [[1, 5], [29, 5]]}]}}}
    assert crossed_regions(net, {"F1": space}, kinds=("unlabelled",)) == {"F1": ["R2", "R3"]}


def test_crossed_regions_ignores_floors_without_space():
    from score import crossed_regions
    assert crossed_regions({"floors": {"F9": {"edges": [{"pts": [[1, 1], [2, 1]]}]}}}, {}, kinds=("unlabelled",)) == {}
