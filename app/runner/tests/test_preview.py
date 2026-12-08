"""Show the problem on the drawing (app 0.3.5): geometry index of a run's drawing and the preview of one item.

Synthetic drawings only: the rules must hold for any hospital. Coordinates are in drawing units (here cm, f = 0.01).
"""
import json
import sys
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import geomindex as G
import preview as P


def block(handle, name, layer, bbox, depth=0):
    return NS(handle=handle, id="B" + handle, name=name, layer=layer, bbox=bbox, depth=depth)


def state():
    segs = []
    # floor F1 frame 0..10000 x 0..6000 cm: a corridor wall grid
    for x in range(0, 10001, 500):
        segs.append((x, 0, x, 6000, "A-WALL", None))
    for y in range(0, 6001, 500):
        segs.append((0, y, 10000, y, "A-WALL", None))
    # an MG-ZONE ring 1000..3000 x 1000..3000
    ring = [(1000, 1000), (4000, 1000), (4000, 3000), (1000, 3000), (1000, 1000)]
    segs += [(a[0], a[1], b[0], b[1], "MG-ZONE", None) for a, b in zip(ring, ring[1:])]
    # block interiors of the two units (inner line work)
    segs += [(5000, 2000, 5060, 2060, "MED GAS", "B1"), (5100, 2000, 5160, 2060, "MED GAS", "B2")]
    # floor F2 at 20000..30000, and line work far outside every floor
    segs += [(20000 + x, 0, 20000 + x, 6000, "A-WALL", None) for x in range(0, 10001, 1000)]
    segs += [(-90000, -90000, -89000, -90000, "A-WALL", None)]
    blocks = [block("1A", "BHU 3 GASES", "MED GAS", (5000, 2000, 5060, 2060)),        # outside the zone ring
              block("1B", "BHU 3 GASES", "MED GAS", (5100, 2000, 5160, 2060)),        # its neighbour, 40 cm away
              block("1C", "BHU 3 GASES", "MED GAS", (1500, 1500, 1560, 1560)),        # inside the ring
              block("2A", "LOX TANK", "0", (-89500, -89900, -89400, -89800))]         # outside every floor
    texts = [NS(x=2000, y=2500, height=30, text="ICU 2", layer="A-ANNO", owner=None), NS(x=5000, y=2100, height=10, text="O2", layer="X", owner="B1")]
    d = NS(source="/x/hospital.dxf", insunits=5, extents=(-90000, -90000, 30000, 6000), segments=segs, blocks=blocks, texts=texts)
    floors = [NS(id="F1", name="Ground", bbox=(0, 0, 10000, 6000), auxiliary=False), NS(id="F2", name="First", bbox=(20000, 0, 30000, 6000), auxiliary=False)]
    return {"drawing": d, "floors": floors, "f": 0.01}


CLS = lambda L: "zone" if L == "MG-ZONE" else ("gas:O2" if L == "O2" else "arch")


@pytest.fixture
def index(tmp_path):
    G.build_index(state(), tmp_path / "idx", classify=CLS)
    return tmp_path / "idx"


# ---------- index ----------
def test_index_splits_line_work_by_floor_and_keeps_what_is_outside(index):
    ix = json.loads((index / "index.json").read_text())
    assert [f["id"] for f in ix["floors"]] == ["F1", "F2"]
    assert ix["files"]["F2"] == 11 and ix["files"][G.REST] == 1
    assert ix["layer_class"][ix["layers"].index("MG-ZONE")] == "zone"
    assert ix["f"] == 0.01


def test_index_keeps_blocks_by_handle_and_only_free_room_texts(index):
    f1 = json.loads((index / "F1.json").read_text())
    assert [b[0] for b in f1["blocks"]] == ["1A", "1B", "1C"]
    assert [t[3] for t in f1["texts"]] == ["ICU 2"]
    rest = json.loads((index / "_rest.json").read_text())
    assert [b[0] for b in rest["blocks"]] == ["2A"]


def test_index_is_shared_by_the_drawing_file_and_skipped_when_present(tmp_path, monkeypatch):
    dwg = tmp_path / "h.dxf"; dwg.write_text("0\nEOF\n")
    out = tmp_path / "run"; out.mkdir()
    import pickle
    (out / "state.pkl").write_bytes(pickle.dumps(state()))
    monkeypatch.setattr(G, "_classifier", lambda: CLS)
    ref = G.ensure_index(out, dwg, tmp_path / "geom")
    assert ref["sha256"] == G.sha256_file(dwg)
    assert json.loads((out / "geom-ref.json").read_text())["dir"] == ref["dir"]
    (out / "state.pkl").unlink()                      # a second run of the same file needs no state any more
    out2 = tmp_path / "run2"; out2.mkdir()
    assert G.ensure_index(out2, dwg, tmp_path / "geom")["dir"] == ref["dir"]


def test_no_state_and_no_index_means_no_reference(tmp_path):
    dwg = tmp_path / "h.dxf"; dwg.write_text("x")
    assert G.ensure_index(tmp_path, dwg, tmp_path / "geom") is None


# ---------- preview ----------
def spec(index, item, **kw):
    return dict({"index_dir": str(index), "unit": "cm", "item": item, "source": "input"}, **kw)


def test_a_unit_outside_the_zones_is_found_by_its_handle_and_framed_with_the_nearest_boundary(index):
    r = P.build(spec(index, {"kind": "no_zone", "id": "1A", "floor": "F1", "xy": [5030, 2030]}))
    assert r["ok"] and r["verified"]
    assert r["located_by"] == "handle"
    assert r["target"]["bbox"] == [5000, 2000, 5060, 2060]
    fx0, fy0, fx1, fy1 = r["frame"]
    assert fx0 <= 4000 and fx1 >= 5060                         # the zone edge (x = 4000, 10 m away) is in the frame with the unit
    assert any(c["id"] == "zone_in_frame" and c["ok"] for c in r["checks"])
    assert "<svg" in r["svg"] and "MG-ZONE" not in r["svg"]    # styled by class, no layer names leaked into the picture


def test_the_marker_is_on_the_named_unit_not_on_its_neighbour(index):
    r = P.build(spec(index, {"kind": "no_zone", "id": "1B", "floor": "F1", "xy": [5130, 2030]}))
    assert r["target"]["bbox"] == [5100, 2000, 5160, 2060]
    assert r["verified"]


def test_without_a_handle_a_point_on_two_units_cannot_be_settled(index):
    r = P.build(spec(index, {"kind": "no_zone", "id": None, "floor": "F1", "xy": [5080, 2030]}))   # between and touching neither
    assert r["located_by"] == "coordinates"
    r2 = P.build(spec(index, {"kind": "no_zone", "id": "ZZZ", "floor": "F1", "xy": [5030, 2030]}))
    assert r2["located_by"] == "coordinates"                   # handle not in this drawing: the point is used, and said so
    assert any(c["id"] == "handle_found" and not c["ok"] for c in r2["checks"])


def test_two_units_at_the_point_are_reported_as_not_settled(tmp_path):
    st = state()
    st["drawing"].blocks.append(block("1D", "BHU 3 GASES", "MED GAS", (5000, 2000, 5060, 2060)))   # a copy on top of 1A
    G.build_index(st, tmp_path / "i", classify=CLS)
    r = P.build(spec(tmp_path / "i", {"kind": "no_zone", "id": None, "floor": "F1", "xy": [5030, 2030]}))
    assert not r["verified"]
    assert any(c["id"] == "single_element" and not c["ok"] for c in r["checks"])


def test_a_unit_outside_every_floor_is_shown_from_the_line_work_outside_the_floors(index):
    r = P.build(spec(index, {"kind": "outside_floor", "id": "2A", "floor": None, "xy": [-89450, -89850]}))
    assert r["ok"] and r["floor"]["id"] == G.REST
    assert r["target"]["bbox"] == [-89500, -89900, -89400, -89800]


def test_the_frame_always_contains_the_whole_element_and_is_not_blank(index):
    r = P.build(spec(index, {"kind": "point", "id": None, "floor": "F1", "xy": [9990, 5990]}))
    x0, y0, x1, y1 = r["frame"]
    assert x0 <= 9990 <= x1 and y0 <= 5990 <= y1
    assert any(c["id"] == "not_blank" and c["ok"] for c in r["checks"])


def test_a_point_with_nothing_drawn_around_it_is_not_verified(index):
    r = P.build(spec(index, {"kind": "point", "id": None, "floor": None, "xy": [-500000, 900000]}))
    assert r["ok"] and not r["verified"]
    assert any(c["id"] == "not_blank" and not c["ok"] for c in r["checks"])


def test_no_location_at_all_says_so(index):
    r = P.build(spec(index, {"kind": "rule", "id": None, "floor": None, "xy": None}))
    assert not r["ok"] and r["reason"] == "no_location"


def test_the_place_in_cad_is_given_in_drawing_units(index):
    r = P.build(spec(index, {"kind": "no_zone", "id": "1A", "floor": "F1", "xy": [5030, 2030]}))
    assert r["cad"]["centre"] == [5030.0, 2030.0]
    assert r["cad"]["command"].startswith("ZOOM C 5030,2030 ")
    assert r["cad"]["handle"] == "1A"


def test_the_floor_map_and_the_drawing_map_show_where_the_frame_is(index):
    r = P.build(spec(index, {"kind": "no_zone", "id": "1A", "floor": "F1", "xy": [5030, 2030]}))
    assert 'class="here"' in r["floor_map"] and 'class="here"' in r["drawing_map"]
    assert r["floor"] == {"id": "F1", "name": "Ground", "bbox": [0, 0, 10000, 6000]}


def test_pipes_of_the_run_are_drawn_when_given(index, tmp_path):
    calc = {"gases": {"O2": {"rows": [{"id": "O2-S1", "_segments": [["F1", [5030, 2030], [5030, 3500]]]}]}}}
    (tmp_path / "calculation.json").write_text(json.dumps(calc))
    r = P.build(spec(index, {"kind": "not_routed", "id": "1A", "floor": "F1", "xy": [5030, 2030], "gases": ["O2"]}, run_out=str(tmp_path), source="draw"))
    assert 'class="pipe O2"' in r["svg"]


def test_the_cache_key_changes_with_the_drawing_the_item_and_the_method(index):
    a = P.cache_key({"sha256": "aa"}, "R1", {"kind": "no_zone", "id": "1A", "xy": [1, 2]})
    assert a == P.cache_key({"sha256": "aa"}, "R1", {"kind": "no_zone", "id": "1A", "xy": [1, 2]})
    assert a != P.cache_key({"sha256": "bb"}, "R1", {"kind": "no_zone", "id": "1A", "xy": [1, 2]})
    assert a != P.cache_key({"sha256": "aa"}, "R2", {"kind": "no_zone", "id": "1A", "xy": [1, 2]})
    assert a != P.cache_key({"sha256": "aa"}, "R1", {"kind": "no_zone", "id": "1B", "xy": [1, 2]})


def test_a_unit_far_from_every_group_is_still_shown_and_the_missing_boundary_is_noted(index):
    r = P.build(spec(index, {"kind": "no_zone", "id": "1B", "floor": "F1", "xy": [5130, 2030]}))
    z = next(c for c in r["checks"] if c["id"] == "zone_in_frame")
    assert z["ok"] is True and z["nearest_m"] == 11.3
    st = state()
    G.build_index(st, Path(index).parent / "far", classify=CLS)
    r2 = P.build(spec(Path(index).parent / "far", {"kind": "no_zone", "id": None, "floor": "F1", "xy": [9500, 5500]}))
    z2 = next(c for c in r2["checks"] if c["id"] == "zone_in_frame")
    assert z2["ok"] is False and r2["verified"]                 # informative: the unit is simply far from every group


def test_large_blocks_around_a_point_do_not_make_it_ambiguous(tmp_path):
    st = state()
    st["drawing"].blocks.append(block("9R", "ROOM FRAME", "0", (0, 0, 10000, 6000)))          # a whole-floor block
    G.build_index(st, tmp_path / "i", classify=CLS)
    r = P.build(spec(tmp_path / "i", {"kind": "point", "id": None, "floor": "F1", "xy": [5030, 2030]}))
    assert next(c for c in r["checks"] if c["id"] == "single_element")["ok"]


def test_a_point_just_outside_a_floor_frame_is_shown_with_that_floor_and_what_lies_outside(tmp_path):
    st = state()
    st["drawing"].segments += [(10200 + x, 1000, 10200 + x, 1400, "A-WALL", None) for x in range(0, 400, 100)]
    st["drawing"].blocks.append(block("3M", "MANIFOLD", "0", (10250, 1100, 10350, 1300)))
    G.build_index(st, tmp_path / "i", classify=CLS)
    r = P.build(spec(tmp_path / "i", {"kind": "outside_floor", "id": "3M", "floor": None, "xy": [10300, 1200]}))
    assert r["ok"] and r["verified"]
    assert r["floor"]["id"] == "F1"
    assert any(c["id"] == "outside_floor_frame" for c in r["checks"])


def test_the_engineers_route_lines_are_kept_for_a_recalculation_preview(tmp_path):
    import ezdxf
    doc = ezdxf.new()
    msp = doc.modelspace()
    msp.add_line((0, 0), (100, 0), dxfattribs={"layer": "MG-ROUTE"})
    msp.add_lwpolyline([(100, 0), (100, 50), (150, 50)], dxfattribs={"layer": "mg-route"})
    msp.add_line((0, 0), (0, 100), dxfattribs={"layer": "A-WALL"})
    doc.saveas(tmp_path / "e.dxf")
    n = G.route_lines(tmp_path / "e.dxf", tmp_path)
    lines = json.loads((tmp_path / "route-lines.json").read_text())
    assert n == 3 and lines == [[0, 0, 100, 0], [100, 0, 100, 50], [100, 50, 150, 50]]


def test_route_lines_of_the_run_are_drawn(index, tmp_path):
    (tmp_path / "route-lines.json").write_text(json.dumps([[5030, 2030, 5030, 2500]]))
    r = P.build(spec(index, {"kind": "NEAR_MISS", "id": None, "floor": "F1", "xy": [5030, 2500]}, run_out=str(tmp_path), source="recalc"))
    assert 'class="route"' in r["svg"]


def test_a_preview_is_kept_and_reused_for_the_same_drawing_run_and_item(index, tmp_path, capsys):
    ref = {"sha256": "aa", "dir": str(index)}
    s = spec(index, {"kind": "no_zone", "id": "1A", "floor": "F1", "xy": [5030, 2030]}, ref=ref, run_id="R1", cache_dir=str(tmp_path / "pv"))
    sf = tmp_path / "s.json"; sf.write_text(json.dumps(s))
    P.main(["x", str(sf)])
    first = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert first["ok"] and not first.get("cached")
    P.main(["x", str(sf)])
    second = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert second["cached"] and second["svg"] == first["svg"]
    s["run_id"] = "R2"; sf.write_text(json.dumps(s))
    P.main(["x", str(sf)])
    assert not json.loads(capsys.readouterr().out.strip().splitlines()[-1]).get("cached")
