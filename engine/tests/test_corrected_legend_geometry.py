"""Independent recognition and registration controls. Lengths are in mm unless otherwise noted."""
from types import SimpleNamespace

import ezdxf
import numpy as np
import pytest

from medgas_architect.legend import library
from medgas_architect.legend.recognise import recognise
from medgas_architect.plan.planner import wall_align
from medgas_architect.understand.extract import extract


def symbol(doc, name, radius=20, spacing=800):
    b = doc.blocks.new(name)
    b.add_line((0, 0), (1000, 0))
    b.add_line((0, 250), (1000, 250))
    b.add_circle((100, 100), radius)
    b.add_circle((100 + spacing, 100), radius)
    return b


def test_grid_and_individuals_give_six_distinct_traceable_units(tmp_path):
    doc = ezdxf.new()
    symbol(doc, "BHU grid")
    e = doc.modelspace().add_blockref("BHU grid", (12000, 13000), dxfattribs={"rotation": 90})
    e.grid(size=(2, 3), spacing=(2000, 4000))
    expected = {(12000 - j * 2000, 13000 + i * 4000) for j in range(2) for i in range(3)}
    source = tmp_path / "grid.dxf"
    doc.saveas(source)
    rr = recognise(ezdxf.readfile(source), 0.001)
    assert len(rr) == len(expected) and {r["xy"] for r in rr} == expected
    assert len({r["handle"] for r in rr}) == 6
    assert all(r["handle"].startswith(e.dxf.handle) for r in rr)
    blocks = extract(source).blocks
    assert {(b.x, b.y) for b in blocks} == expected
    assert {b.handle for b in blocks} == {r["handle"] for r in rr}


def test_mirrored_vertices_and_insert_ocs_are_world_coordinates(tmp_path):
    doc = ezdxf.new()
    b = doc.blocks.new("BHU panel")
    b.add_lwpolyline([(0, 0), (1200, 0), (1200, 180), (0, 180)], close=True)
    b.add_solid([(200, 0), (400, 0), (200, 100), (400, 100)])
    doc.modelspace().add_blockref(b.name, (-7000, 8000), dxfattribs={"extrusion": (0, 0, -1)})
    source = tmp_path / "mirror.dxf"
    doc.saveas(source)
    r = recognise(doc, .001)[0]
    assert r["bbox"] == pytest.approx((5800, 8000, 7000, 8180))
    b = extract(source).blocks[0]
    assert (b.x, b.y) == r["xy"] == (7000, 8000)
    assert b.bbox == pytest.approx(r["bbox"])


def test_nested_unknowns_keep_their_occurrences_even_with_no_standard_sibling(tmp_path):
    doc = ezdxf.new()
    symbol(doc, "X1")
    p = doc.blocks.new("Plan")
    p.add_line((0, 0), (28000, 25000))
    child = p.add_blockref("X1", (5000, 10000), dxfattribs={"layer": "MG-O2"})
    child.grid(size=(2, 1), spacing=(3100, 0))
    for x in (60000, 120000):
        doc.modelspace().add_blockref("Plan", (x, 50000), dxfattribs={"xscale": -2, "yscale": 2})
    expected = {(x - 10000, y) for x in (60000, 120000) for y in (70000, 76200)}
    rr = recognise(doc, .001)
    leaves = [r for r in rr if r.get("gas_clues")]
    assert {r["xy"] for r in leaves} == expected
    assert len({r["handle"] for r in leaves}) == 4
    source = tmp_path / "nested.dxf"
    doc.saveas(source)
    bs = [b for b in extract(source).blocks if b.name == "X1"]
    assert {(b.x, b.y) for b in bs} == expected
    assert {b.handle for b in bs} == {r["handle"] for r in leaves}


def test_nested_affine_shear_reports_ambiguous_equipment_with_its_world_location():
    doc = ezdxf.readfile(library.dxf_path())
    ms = doc.modelspace()
    ms.delete_all_entities()
    p = doc.blocks.new("Floor shell")
    p.add_line((0, 0), (30000, 18000))
    n = "Patient BHU 3 GASES"
    p.add_blockref(n, (2000, 4000), dxfattribs={"rotation": 35})
    ms.add_blockref(p.name, (5000, 1500), dxfattribs={"xscale": 2})
    found = [r for r in recognise(doc, .001) if r.get("gas_clues") or r["block"] or r["question"]]
    assert len(found) == 1
    r = found[0]
    assert r["xy"] == pytest.approx((9000, 5500))
    assert r["block"] is None and n in r["question"]["candidates"] and r["handle"]


def test_group_size_and_name_conflicts_are_pending_even_with_an_exact_name():
    doc = ezdxf.readfile(library.dxf_path())
    ms = doc.modelspace()
    ms.delete_all_entities()
    true_name = "LDR BHU 4 GASES"
    conflicting = "Patient BHU 3 GASES"
    doc.blocks.delete_block(conflicting, safe=False)
    for k, name in enumerate((conflicting, "hb1-doğum", "_PATIENT-BHU-3-GASES", "Unlabelled")):
        b = doc.blocks.new(name)
        for e in doc.blocks[true_name]:
            b.add_entity(e.copy())
        ms.add_blockref(name, (8000, 5000 + k * 2000))
    valve = "AVSu 3 GASES O2. MA4. VAC"
    for k, factor in enumerate((1, 2)):
        e = ms.add_blockref(valve, (18000, 5000 + k * 2000), dxfattribs={"xscale": factor, "yscale": factor})
        doc.groups.new(name=f"assembly{k}").set_data(list(e.explode()))
    by = {r["name"]: r for r in recognise(doc, .001)}
    assert by["Unlabelled"]["block"] == true_name
    assert by["group assembly0"]["block"] == valve
    assert by["group assembly1"]["block"] is None
    assert by["group assembly1"]["question"]["candidates"] == [valve]
    for name in (conflicting, "hb1-doğum", "_PATIENT-BHU-3-GASES"):
        r = by[name]
        assert r["block"] is None and r["question"]["candidates"] == [true_name, conflicting]
        assert r["suggested"] != conflicting


def test_unknown_learning_distinguishes_layout_and_service_but_ignores_renaming():
    doc = ezdxf.new()
    for i, (n, r, s, layer) in enumerate([("A1", 20, 800, "MG-O2"), ("A2", 20, 800, "MG-O2"),
                                           ("A3", 20, 300, "MG-O2"), ("A4", 20, 800, "MG-VAC"),
                                           ("A5", 75, 800, "MG-O2")]):
        symbol(doc, n, r, s)
        doc.modelspace().add_blockref(n, (1500 * i, 0), dxfattribs={"layer": layer})
    ids = [r["fingerprint_id"] for r in recognise(doc, .001)]
    assert ids[0] and ids[0] == ids[1] and len(set(ids)) == 4


def test_unknown_medical_clues_survive_for_review_without_automatic_identity():
    doc = ezdxf.new()
    for i, layer in enumerate(("MGPS", "الغازات الطبية", "0", "0")):
        b = symbol(doc, f"Z{i}")
        if i == 2:
            b.add_text("O2", dxfattribs={"insert": (0, 0), "height": 40})
        doc.modelspace().add_blockref(b.name, (i * 2000, 0), dxfattribs={"layer": layer})
    rr = recognise(doc, .001)
    assert all(r.get("gas_clues") and r["block"] is None for r in rr[:3])
    assert not rr[-1].get("gas_clues")


def test_wall_raster_refines_inside_an_accepted_peak_and_never_exceeds_unity():
    def space(shift, origin):
        mask = np.zeros((160, 230), dtype=bool)
        mask[11:135, 40 + shift] = True
        mask[52:142, 125 + shift] = True
        mask[35, 20 + shift:168 + shift] = True
        mask[90, 70 + shift:195 + shift] = True
        return SimpleNamespace(origin=origin, barrier=mask, structure=np.zeros_like(mask), cell=.1)
    a, b = space(0, (5., 9.)), space(3, (45., -6.))
    x, y, score = wall_align(a, b, 1.)
    assert (x, y) == pytest.approx((-40.3, 15.))
    assert 0 < score <= 1
    assert wall_align(b, a, 1.)[:2] == pytest.approx((40.3, -15.))


def test_three_level_plan_keeps_its_unit_array_and_its_unidentified_sibling():
    """An outer plan must not inherit the central block's outlet text as its own identity."""
    doc = ezdxf.readfile(library.dxf_path())
    ms = doc.modelspace()
    ms.delete_all_entities()
    symbol(doc, "Custom BHU")
    a = doc.blocks.new("Floor part")
    a.add_line((0, 0), (40000, 20000))
    a.add_blockref("Patient BHU 3 GASES", (4000, 3000)).grid(size=(1, 2), spacing=(0, 8000))
    a.add_blockref("Custom BHU", (8000, 3000), dxfattribs={"layer": "MG-O2"})
    b = doc.blocks.new("Floor plan")
    b.add_blockref(a.name, (2000, 1000))
    ms.add_blockref(b.name, (1000, 5000))
    rr = recognise(doc, .001)
    assert [(r["name"], r["xy"]) for r in rr] == [
        ("Patient BHU 3 GASES", (7000, 9000)), ("Custom BHU", (11000, 9000)),
        ("Patient BHU 3 GASES", (15000, 9000))]
    assert all(r["depth"] == 2 for r in rr)


def test_one_custom_terminal_is_not_split_into_outlet_symbols():
    doc = ezdxf.new()
    symbol(doc, "Oxygen Outlet")
    b = doc.blocks.new("Panel")
    b.add_line((0, 0), (3100, 300))
    b.add_blockref("Oxygen Outlet", (50, 0), dxfattribs={"layer": "O2"})
    b.add_blockref("Oxygen Outlet", (1800, 0), dxfattribs={"layer": "O2"})
    doc.modelspace().add_blockref(b.name, (7000, 6000))
    rr = recognise(doc, .001)
    assert len(rr) == 1 and rr[0]["name"] == b.name and "outlet symbols" in rr[0]["gas_clues"]


def test_millimetre_overlay_keeps_the_axis_supplied_by_grid_labels():
    mask = np.zeros((100, 150), dtype=bool)
    mask[10:90, 14] = True
    mask[21:85, 89] = True
    mask[15, 35:137] = True
    def floor(x):
        return SimpleNamespace(origin=(x, 0.), barrier=mask, structure=np.zeros_like(mask), cell=100.)
    x, y, score = wall_align(floor(0.), floor(30000.), .001, fix_dx=-30005.)
    assert (x, y) == (-30005., 0.) and score == 1
