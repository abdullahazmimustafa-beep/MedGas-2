"""Engine 5.0, item 1: the legend library (legend.json built from the engineer's legend) and its recognition."""
import math
import os
import random
import sys

import ezdxf
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from medgas_architect.legend import library                      # noqa: E402
from medgas_architect.legend.recognise import recognise          # noqa: E402

LIB = library.load()
BHU3, REC6, BR12 = "Patient BHU 3 GASES", "Recovery BHU 6 GASES", "Bridge 12 GASES O2. MA4. VAC"
PLASTER = "Wall trunk 6 GASES O2. N2O. MA4. MA7. VAC. AGSS"


def test_the_library_holds_the_38_placed_blocks_with_their_roles():
    from collections import Counter
    assert len(LIB.blocks) == 38
    assert Counter(b["role"] for b in LIB.blocks) == {"terminal_unit": 13, "valve_box": 7, "line_valve": 8, "plant": 7,
                                                       "shaft_mark": 2, "panel": 1}
    assert LIB.data["problems"] == [] and LIB.data["fingerprint_twins"] == []


def test_services_carry_counts_and_unknown_is_not_zero():
    assert LIB.by_name[REC6]["services"] == {"O2": 2, "MA4": 2, "VAC": 2}
    assert LIB.by_name["LDR BHU 4 GASES"]["services"] == {"O2": 1, "MA4": 1, "VAC": 2}
    assert LIB.by_name[BR12]["services"] == {"O2": 4, "MA4": 4, "VAC": 4}
    assert LIB.by_name["Pendant"]["services"] is None            # the legend states none: unknown, never an empty set
    assert LIB.by_name[BR12]["unit_type"] == "bridge" and LIB.by_name["Pendant"]["unit_type"] == "pendant"


def test_description_conflicts_are_recorded_and_the_block_content_wins():
    conflicts = {b["name"]: b["description_conflict"] for b in LIB.blocks if b.get("description_conflict")}
    assert sorted(conflicts) == sorted(["AVSU 6 GASES O2. N2O. MA4. MA7. VAC. CO2",
                                        "Wall trunk 6 gases O2. N2O. MA4. VAC. CO2. AGSS", PLASTER])
    assert sum(1 for c in conflicts.values() if c["description_stated_total"] == 5 and len(c["description_kinds"]) == 6) == 2
    assert LIB.by_name[PLASTER]["services"]["SA7"] == 1 and "SA7" not in conflicts[PLASTER]["description_kinds"]
    assert all(c["content_supports_name"] for c in conflicts.values())


def test_rooms_served_are_read_from_the_rows():
    assert LIB.by_name[BR12]["room_kinds"] == ["critical"]
    assert LIB.by_name["Wall Trunk 2 GASES O2. VAC"]["room_kinds"] == ["imaging", "examination", "general_purpose"]
    assert [b["name"] for b in LIB.units_for_room_kind("nicu")] == ["3-6 GASES COlomn O2. MA4. VAC"]
    assert len(LIB.units_for_room_kind("anaesthetic_room")) == 2          # two blocks serve it: a question, not a guess
    assert library.kind_of_text("غرفة العمليات 3") == "theatre" and library.kind_of_text("Yoğun Bakım") == "critical"
    assert library.kind_of_text("STORE") is None
    assert library.kind_of_text("Laboratory") is None and library.kind_of_text("LABOR ROOM") == "ldr"      # a word, not a part of one


def _drawing(tmp_path, unit="mm", seed=0):
    """A drawing made from the legend file: blocks renamed, then inserted turned, mirrored and scaled."""
    doc = ezdxf.readfile(str(library.dxf_path()))
    doc.modelspace().delete_all_entities()
    s = {"mm": 1.0, "m": 0.001}[unit]
    doc.blocks.rename_block(REC6, "A$C5F2D11B7")
    doc.blocks.rename_block(BR12, "equipment-77")
    blk = doc.blocks.new("LOOKALIKE")                 # same size as the 3-gas bed head, other content
    blk.add_lwpolyline([(0, 0), (1500, 0), (1500, 252), (0, 252)], close=True)
    for i in range(6):
        blk.add_circle((200 + 200 * i, 126), 40)
    msp = doc.modelspace()
    ents = [("A$C5F2D11B7", (10000, 0), {"rotation": 37.0, "xscale": s, "yscale": s}),
            ("A$C5F2D11B7", (20000, 0), {"rotation": 200.0, "xscale": -s, "yscale": s}),
            ("equipment-77", (30000, 0), {"rotation": 90.0, "xscale": 2 * s, "yscale": 2 * s}),
            (BHU3, (40000, 0), {"xscale": s, "yscale": s}),
            ("LOOKALIKE", (50000, 0), {"xscale": s, "yscale": s})]
    random.Random(seed).shuffle(ents)
    for name, at, attr in ents:
        msp.add_blockref(name, (at[0] * s, at[1] * s), dxfattribs=attr)
    return doc


def _by_x(found, unit_scale=1.0):
    return {round(r["xy"][0] / unit_scale / 10000): r for r in found}


def test_renamed_turned_mirrored_and_scaled_blocks_are_recognised_by_fingerprint(tmp_path):
    got = _by_x(recognise(_drawing(tmp_path), 0.001))
    assert (got[1]["block"], got[1]["evidence"]) == (REC6, "fingerprint")
    assert (got[2]["block"], got[2]["evidence"], got[2]["mirrored"]) == (REC6, "fingerprint", True)
    # drawn at twice the legend's size: the content is the block's, the size is not; a question with that block only
    assert (got[3]["block"], got[3]["evidence"], got[3]["candidates"]) == (None, "fingerprint", [BR12])
    assert got[3]["size_agrees"] is False and got[3]["size_ratio"] == pytest.approx(2.0, rel=0.01)
    assert got[3]["question"]["candidates"] == [BR12] and "size" in got[3]["question"]["reason"]
    assert got[1]["size_agrees"] is True
    assert (got[4]["block"], got[4]["evidence"]) == (BHU3, "name")


def test_a_block_of_similar_size_that_is_not_in_the_legend_is_not_recognised(tmp_path):
    got = _by_x(recognise(_drawing(tmp_path), 0.001))
    assert got[5]["block"] is None and got[5]["evidence"] == "none" and got[5]["question"] is None


def test_a_drawing_in_metres_gives_the_same_reading(tmp_path):
    got = _by_x(recognise(_drawing(tmp_path, unit="m"), 1.0), 0.001)
    assert [got[k]["block"] or got[k]["candidates"] for k in (1, 2, 3, 4, 5)] == [REC6, REC6, [BR12], BHU3, []]
    assert got[1]["size_agrees"] is True


def test_a_normalised_name_is_weaker_than_the_exact_name(tmp_path):
    doc = ezdxf.readfile(str(library.dxf_path()))
    doc.modelspace().delete_all_entities()
    doc.blocks.rename_block(BHU3, "patient  bhu-3 gases")
    doc.modelspace().add_blockref("patient  bhu-3 gases", (0, 0))
    r = recognise(doc, 0.001)[0]
    assert (r["block"], r["evidence"]) == (BHU3, "normalised name")


def test_a_near_match_is_a_question_never_a_decision(tmp_path):
    doc = ezdxf.readfile(str(library.dxf_path()))
    doc.modelspace().delete_all_entities()
    doc.blocks.rename_block(REC6, "X1")
    blk = doc.blocks.get("X1")
    n = 0
    for e in list(blk):                               # a few primitives removed: no longer the legend's content
        if e.dxftype() == "CIRCLE" and n < 3:
            blk.delete_entity(e); n += 1
    doc.modelspace().add_blockref("X1", (0, 0))
    r = recognise(doc, 0.001)[0]
    assert r["block"] is None and r["evidence"] == "none"
    assert r["question"]["kind"] == "legend_block" and REC6 in r["question"]["candidates"]


def test_recognition_does_not_depend_on_entity_order(tmp_path):
    a = recognise(_drawing(tmp_path, seed=1), 0.001)
    b = recognise(_drawing(tmp_path, seed=2), 0.001)
    key = lambda rs: sorted((round(r["xy"][0]), r["block"], r["evidence"], r["mirrored"]) for r in rs)
    assert key(a) == key(b) and len(a) == 5


def test_the_bundle_ships_the_legend_as_product_data(tmp_path):
    import zipfile
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools"))
    from build_bundle import build_bundle
    engine = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    build_bundle(engine, tmp_path / "b.zip")
    names = zipfile.ZipFile(tmp_path / "b.zip").namelist()
    v = open(os.path.join(engine, "VERSION")).read().strip()
    assert v.startswith("5.")                      # 5.0 and later carry the legend (5.1: test_v51_bundle)
    for f in ("legend/legend.json", "legend/legend.dxf", "legend/rooms.json", "legend/aliases.json", "config/corridors.json", "learning.py"):
        assert f"medgas-architect-v{v}/medgas_architect/{f}" in names
    assert f"medgas-architect-v{v}/docs/LEARNING_STORE.md" in names


# ---- fix round of 2026-12-11 (first real drawing prepared with the legend): old names of the engineer's own blocks

def _old_name_drawing(changes=(), look_alike=False):
    """Blocks under the old names the legend file itself holds for them, defined at another scale and inserted scaled
    back, turned and mirrored (as the engineer's older drawings insert them)."""
    from ezdxf.math import Matrix44
    doc = ezdxf.readfile(str(library.dxf_path()))
    doc.modelspace().delete_all_entities()
    old_bhu, old_pen = LIB.by_name[BHU3]["aliases"][0], LIB.by_name["Pendant"]["aliases"][0]
    for name, new, k in ((BHU3, old_bhu, 0.1), ("Pendant", old_pen, 1 / 15)):
        doc.blocks.rename_block(name, new)
        for e in doc.blocks.get(new):
            if e.dxftype() != "INSERT":
                e.transform(Matrix44.scale(k, k, 1))
            else:
                e.dxf.insert = (e.dxf.insert.x * k, e.dxf.insert.y * k)
                e.dxf.xscale = e.dxf.get("xscale", 1.0) * k; e.dxf.yscale = e.dxf.get("yscale", 1.0) * k
    if look_alike:
        doc.blocks.delete_block(old_pen, safe=False)
        blk = doc.blocks.new(old_pen)
        blk.add_lwpolyline([(0, 0), (140, 0), (140, 45), (0, 45)], close=True)
    for fn in changes:
        fn(doc, old_bhu, old_pen)
    msp = doc.modelspace()
    msp.add_blockref(old_bhu, (10000, 0), dxfattribs={"rotation": 90.0, "xscale": 10, "yscale": 10})
    msp.add_blockref(old_pen, (20000, 0), dxfattribs={"rotation": 33.0, "xscale": -15, "yscale": 15})
    msp.add_blockref(old_pen, (30000, 0), dxfattribs={"rotation": 270.0, "xscale": 15, "yscale": 15})
    return doc


def test_the_legend_records_the_old_names_of_its_own_blocks():
    # product data from the engineer's own legend file: definitions that are the same block under an older name
    al = {b["name"]: b["aliases"] for b in LIB.blocks}
    assert "pen1" in al["Pendant"] and "hb1-doğum" in al[BHU3] and "LDRP BHU 4 GASES" in al["LDR BHU 4 GASES"]
    names = [a for v in al.values() for a in v]
    assert len(names) == len(set(names)) and not set(names) & set(al)          # one block each; never a standard name
    assert not [a for a in names if a.startswith(("A$C", "*"))]                # exporter names are not names
    assert LIB.data["ambiguous_aliases"] == {}


def test_old_names_scaled_turned_and_mirrored_are_recognised_as_their_standard_block():
    got = _by_x(recognise(_old_name_drawing(), 0.001))
    assert (got[1]["block"], got[1]["evidence"], got[1]["size_agrees"]) == (BHU3, "alias name", True)
    assert (got[2]["block"], got[2]["evidence"], got[2]["mirrored"], got[2]["size_agrees"]) == ("Pendant", "alias name", True, True)
    assert (got[3]["block"], got[3]["evidence"], got[3]["mirrored"]) == ("Pendant", "alias name", False)
    assert all(got[k]["question"] is None and got[k]["fingerprint_agrees"] is True for k in (1, 2, 3))


def test_an_old_name_on_a_slightly_different_drawing_of_the_block_is_asked_with_that_block_suggested():
    def older(doc, old_bhu, old_pen):                    # an older variant: a few primitives fewer, same proportions
        blk, n = doc.blocks.get(old_bhu), 0
        for e in list(blk):
            if e.dxftype() == "CIRCLE" and n < 4:
                blk.delete_entity(e); n += 1
    got = _by_x(recognise(_old_name_drawing([older]), 0.001))
    assert (got[1]["block"], got[1]["evidence"], got[1]["candidates"], got[1]["suggested"]) == (None, "alias name", [BHU3], BHU3)
    assert got[1]["content"] == "close" and "old name" in got[1]["question"]["reason"] and "99%" in got[1]["question"]["reason"]
    assert got[2]["block"] == "Pendant"                   # the other block is not affected


def test_a_block_that_is_no_legend_block_carries_its_nearest_legend_blocks_ranked_with_the_reason(tmp_path):
    got = _by_x(recognise(_drawing(tmp_path), 0.001))
    near = got[5]["nearest"]                              # the look-alike: a rectangle and six circles
    assert 1 <= len(near) <= 5 and [n["similarity"] for n in near] == sorted((n["similarity"] for n in near), reverse=True)
    assert all(n["block"] in LIB.by_name and "primitives in common" in n["reason"] for n in near)
    assert got[5]["fingerprint_id"] and got[5]["fingerprint_id"] == _by_x(recognise(_drawing(tmp_path, seed=3), 0.001))[5]["fingerprint_id"]


def test_an_old_name_on_other_content_is_a_question_with_that_block_only():
    got = _by_x(recognise(_old_name_drawing(look_alike=True), 0.001))
    assert got[2]["block"] is None and got[2]["question"]["candidates"] == ["Pendant"]
    assert "content differs" in got[2]["question"]["reason"]


def test_a_size_that_differs_from_the_legend_is_a_question_never_none():
    def bigger(doc, old_bhu, old_pen):
        from ezdxf.math import Matrix44
        for e in doc.blocks.get(old_pen):
            e.transform(Matrix44.scale(1.47, 1.47, 1))
    got = _by_x(recognise(_old_name_drawing([bigger]), 0.001))
    assert got[2]["block"] is None and got[2]["evidence"] == "alias name" and got[2]["candidates"] == ["Pendant"]
    assert got[2]["size_ratio"] == pytest.approx(1.47, rel=0.01) and "size" in got[2]["question"]["reason"]
    assert got[1]["block"] == BHU3                         # the other block is not affected


def test_an_old_name_equal_to_several_standard_blocks_is_a_question_listing_only_those():
    import copy
    data = copy.deepcopy(LIB.data)
    data["ambiguous_aliases"] = {"old bed head": [BHU3, "LDR BHU 4 GASES"]}
    doc = ezdxf.readfile(str(library.dxf_path()))
    doc.modelspace().delete_all_entities()
    doc.blocks.rename_block(BHU3, "old bed head")
    doc.modelspace().add_blockref("old bed head", (0, 0))
    r = recognise(doc, 0.001, legend=library.Legend(data))[0]
    assert r["block"] is None and r["question"]["candidates"] == sorted([BHU3, "LDR BHU 4 GASES"])


def test_the_build_tool_finds_aliases_by_fingerprint_inside_the_legend_file():
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools"))
    import build_legend as BL
    doc = ezdxf.readfile(str(library.dxf_path()))
    for new in ("old trunk", "A$C0123ABCD"):              # the same definition under an older name, and an exporter's copy
        blk = doc.blocks.new(new)
        for e in doc.blocks.get(PLASTER):
            blk.add_entity(doc.entitydb.duplicate_entity(e))
    blocks = [{"name": b["name"], "fingerprint": b["fingerprint"]} for b in LIB.blocks]
    aliases, ambiguous = BL.find_aliases(doc, blocks)
    assert aliases[PLASTER] == ["old trunk"] and ambiguous == {}
    twin = [dict(b) for b in blocks] + [{"name": "TWIN", "fingerprint": LIB.by_name[PLASTER]["fingerprint"]}]
    aliases, ambiguous = BL.find_aliases(doc, twin)
    assert ambiguous == {"old trunk": sorted([PLASTER, "TWIN"])} and aliases[PLASTER] == []


def test_a_hatch_drawn_in_a_mirrored_plane_does_not_move_the_block():
    # Cause found on a real drawing: hatches with the extrusion (0, 0, -1) inside a block were read without their own
    # coordinate system, so the block's box reached to the mirror image of its place (-195 m for a block at +196 m) and
    # the block fell outside its floor.
    doc = ezdxf.new()
    blk = doc.blocks.new("U")
    blk.add_lwpolyline([(0, 0), (2.5, 0), (2.5, 0.2), (0, 0.2)], close=True)
    h = blk.add_hatch()
    h.dxf.extrusion = (0, 0, -1)
    h.paths.add_polyline_path([(-0.5, 0.05), (-1.0, 0.05), (-1.0, 0.15), (-0.5, 0.15)], is_closed=True)     # OCS: x is mirrored
    doc.modelspace().add_blockref("U", (196.0, 50.0), dxfattribs={"rotation": 180.0})
    from medgas_architect.legend import fingerprint as FP
    pts = FP.geometry_points(list(doc.modelspace()))
    assert min(p[0] for p in pts) == pytest.approx(193.5) and max(p[0] for p in pts) == pytest.approx(196.0)
    fp = FP.of_block(doc, "U")
    assert fp["size"] == [2.5, 0.2]
