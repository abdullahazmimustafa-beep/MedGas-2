"""Recalculation carries decision provenance but recomputes route state."""

from medgas_recalc import run


def test_edit_preserves_unchanged_assumptions_without_claiming_a_new_line_is_strict():
    before = {"edges": [{"pts": [(0, 0), (1, 0)], "route": "wall"}],
              "routes": {"units": {"U": "wall"}, "crossings": [{"xy": [0.5, 0]}]}}
    after = {"edges": [{"pts": [(1, 0), (0, 0)], "demand": "U"},
                       {"pts": [(1, 0), (2, 0)], "demand": "V"}]}
    run.annotate_edit(before, after)
    assert after["edges"][0]["route"] == "wall"
    assert after["edges"][1]["route"] == "edited"
    assert after["routes"]["units"] == {"U": "wall", "V": "edited"}
    assert before["routes"]["units"] == {"U": "wall"}


def test_old_crossing_is_not_carried_onto_a_replacement_route():
    before = {"edges": [{"pts": [(0, 0), (1, 0)], "route": "wall"}],
              "routes": {"units": {"U": "wall"}, "crossings": [{"xy": [0.5, 0]}]}}
    after = {"edges": [{"pts": [(0, 1), (1, 1)], "demand": "U"}]}
    run.annotate_edit(before, after)
    assert after["routes"]["crossings"] == []
    assert after["routes"]["units"]["U"] == "edited"
