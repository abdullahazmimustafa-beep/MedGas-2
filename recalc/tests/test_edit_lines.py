"""One editable LINE per physical piece, including runs through an outlet."""
from types import SimpleNamespace

import ezdxf

from medgas_recalc import dxf_io, reader
from medgas_recalc.reader import Anchor


def _export(tmp_path, floors, anchors):
    arch, edit = tmp_path / "input.dxf", tmp_path / "edit.dxf"
    ezdxf.new("R2010").saveas(arch)
    info = dxf_io.export_edit(arch, edit, 1.0, SimpleNamespace(floors=floors), anchors)
    routes, _ = dxf_io.read_edit_file(edit)
    assert info["route_lines"] == len(routes["segments"])
    return info, routes["segments"]


def test_erasing_one_line_before_an_inline_outlet_disconnects_both_outlets(tmp_path):
    root, box, first, last = (0., 0.), (3., 0.), (3., 4.), (3., 7.)
    anchors = [Anchor("riser", "F1", root, None), Anchor("box", "Z", box, "Z"),
               Anchor("outlet", "A", first, "Z"), Anchor("outlet", "B", last, "Z")]
    edges = [{"level": "backbone", "pts": [root, box]},
             {"level": "terminal", "pts": [box, first], "demand": "A"},
             {"level": "terminal", "pts": [first, last], "demand": "B"}]
    info, lines = _export(tmp_path, {"F1": {"edges": edges}}, {"F1": anchors})
    assert info["outlets"] == 2 and info["todo"] == 0
    before = reader.build(lines, anchors, 1.0)
    assert before["connected"] == {"A", "B"} and not before["blocking"]
    # Both records matter to calculation even though CAD needs just one line.
    assert {(e["level"], e["demand"]) for e in before["edges"] if e["pts"] == [box, first]} == {
        ("terminal", "A"), ("zone", None)}
    lines.remove((box, first))
    after = reader.build(lines, anchors, 1.0)
    assert after["connected"] == set()
    lost = {ref for issue in after["blocking"] if issue["code"] == "NOT_JOINED_TO_RISER" for ref in issue["refs"]}
    assert lost == {"A", "B"}
    assert lines == [(root, box), (first, last)]


def test_export_keeps_first_direction_and_separate_floors_without_rounding(tmp_path, monkeypatch):
    # Exercise the writer boundary independently of the reader's own snapping.
    a, b, c = (4., 0.), (1., 0.), (1., .0001)
    records = [{"pts": [a, b]}, {"pts": [b, a]}, {"pts": [a, c]}]
    monkeypatch.setattr(reader, "build", lambda *_: {"notices": [], "edges": records})
    floors = {"F1": {"edges": []}, "F2": {"edges": []}}
    _, lines = _export(tmp_path, floors, {})
    assert lines == [(a, b), (a, c), (a, b), (a, c)]
