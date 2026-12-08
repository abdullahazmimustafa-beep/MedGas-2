"""v2.1 reading fixes, written before the code (TDD). Failure found on an unseen drawing: room names existed only
as attributes of a text-only tag block, so every department was unknown; and furniture-sized objects were read
as patient positions. All rules are general: no block, layer or hospital names in the code."""
import json, os, tempfile
import ezdxf
from hypothesis import given, settings, strategies as st, HealthCheck
from helpers import understand_spec, matched, make_floor
from medgas_architect.understand import rooms as RM
from medgas_architect.understand.extract import extract


def _confirmed(S):
    return [x for x in S["demands"] if x.status == "confirmed_required"]


def test_room_names_inside_tag_blocks_are_read_like_plain_text():
    plain_truth, plain, _ = understand_spec({"rooms_per_side": 4})
    tag_truth, tag, _ = understand_spec({"rooms_per_side": 4, "label_style": "tag"})
    assert len(_confirmed(plain)) == len(plain_truth["positions"])          # reference behaviour
    assert len(_confirmed(tag)) == len(_confirmed(plain))
    assert {x.department for x in _confirmed(tag)} == {x.department for x in _confirmed(plain)}


def test_tag_reading_does_not_depend_on_the_block_name():
    t1, a, _ = understand_spec({"rooms_per_side": 3, "label_style": "tag", "tag_block": "SPACE_LABEL"})
    t2, b, _ = understand_spec({"rooms_per_side": 3, "label_style": "tag", "tag_block": "X17"})
    assert len(_confirmed(a)) == len(_confirmed(b)) == len(t1["positions"])


@settings(max_examples=60, deadline=None)
@given(st.from_regex(r"[A-Z]{1,3}[0-9]{1,3}(\.[0-9]{1,2})?[a-z]?|[0-9]+(\.[0-9]+)?m²|[A-Z]{2,4}[0-9]-L[0-9]{2}-[A-Z]{2,5}-[0-9]{3}|TYPE[0-9]", fullmatch=True))
def test_codes_areas_and_finish_marks_are_never_room_names(code):
    assert not RM.looks_like_name(code)


@settings(max_examples=40, deadline=None)
@given(st.sampled_from(["Patient Room", "Sterile Hall", "Bedroom, Medical/Surgical-4", "Double Bedroom-1", "ICU",
                        "Recovery", "Operating Room 2", "WC", "Corridor", "Nurse Station 1", "OR"]))
def test_words_are_room_names(name):
    assert RM.looks_like_name(name)


def _with_block(spec, name, size, at_beds=True):
    """a floor whose beds are drawn, plus one extra furniture block per room of the given footprint"""
    d = tempfile.mkdtemp(); p = os.path.join(d, "f.dxf")
    truth = make_floor(p, spec)
    doc = ezdxf.readfile(p); msp = doc.modelspace(); blk = doc.blocks.new(name=name)
    L, W = size
    for a, b in [((0, 0), (L, 0)), ((L, 0), (L, W)), ((L, W), (0, W)), ((0, W), (0, 0))]:
        blk.add_line(a, b)
    for r in truth["rooms"]:
        if r["dept"]:
            xs = [q[0] for q in r["poly"]]; ys = [q[1] for q in r["poly"]]
            msp.add_blockref(name, ((min(xs) + max(xs)) / 2 - L / 2, (min(ys) + max(ys)) / 2), dxfattribs={"layer": "A-FURN"})
    doc.saveas(p)
    from medgas_architect.understand.engine import understand, load_state
    understand(p, os.path.join(d, "u"), unit="m", project={"programme": {"approved": True}}, maps=False)
    return truth, load_state(os.path.join(d, "u"))


def test_over_bed_table_is_not_a_patient_bed():
    truth, S = _with_block({"rooms_per_side": 3}, "Over bed table 1", (2.0, 0.9))
    fams = {r["family"] for x in S["demands"] if x.position_type == "patient_bed" for r in x.representations}
    assert "Over bed table 1" not in fams
    assert len([x for x in S["demands"] if x.position_type == "patient_bed"]) == len(truth["positions"])


def test_sink_sized_like_a_cot_is_not_a_patient_position():
    truth, S = _with_block({"rooms_per_side": 3}, "LAVABO 60", (1.2, 0.6))
    assert not [x for x in S["demands"] if any(r["family"] == "LAVABO 60" for r in x.representations)]


def test_preflight_profile_reports_where_names_live():
    import json, os
    for style, expect_tags in ((None, False), ("tag", True)):
        spec = {"rooms_per_side": 3}
        if style: spec["label_style"] = style
        truth, S, d = understand_spec(spec)
        pf = json.load(open(os.path.join(d, "u", "preflight.json")))
        assert (pf["room_names_from_tags"] > 0) == expect_tags
        assert pf["texts_total"] >= pf["texts_in_blocks"] >= 0
        assert 0.0 <= pf["named_regions_fraction"] <= 1.0
        assert pf["warnings"] == [] or all(isinstance(w, str) for w in pf["warnings"])


def test_an_equipment_arm_named_column_is_a_pendant_not_structure():
    for name in ("A1122 - Column_ Equipment Arm_", "Surgical Column - Equipment Arm", "Medical Supply Column"):
        assert RM.symbol_role(name) != "column", name
    assert RM.symbol_role("A1122 - Column_ Equipment Arm_") == "ceiling_pendant"
    for name in ("M_Concrete-Rectangular-Column - 300 x 500mm", "COLUMN C1", "KOLON 40x40"):
        assert RM.symbol_role(name) == "column", name


def test_conjunction_or_inside_a_phrase_is_not_an_operating_room():
    """'OR' as an English conjunction (a legend line) must not make a theatre; 'OR 2', 'OR' alone, 'MAIN OR' must."""
    from medgas_architect.understand.rooms import department_of_text
    assert department_of_text("MAIN DISTRIBUTION BOARD OR SUB MAIN DISTRIBUTION BOARD")[0] is None
    assert department_of_text("CABLE TRAY OR DUCT")[0] is None
    for t in ("OR", "OR 2", "OR-3", "O.R.", "MAIN OR", "OR #1"):
        assert department_of_text(t)[0] == "theatre", t
