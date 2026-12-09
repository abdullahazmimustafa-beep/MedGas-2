"""4.0: the question builder, the focused rule (spec 6.1): only what changes the result is asked."""
import copy
import json
from types import SimpleNamespace as NS

import ezdxf
import pytest
from helpers import PROJECT
from synthetic import make_floor
from medgas_architect import questions as Q
from medgas_architect.understand.engine import understand, load_state


# ---- fakes: demands as the engine writes them, regions as vertical bands 10 units wide -----------------------------
def dem(i, status, family, label=None, floor="F1", region="R1"):
    return NS(id=i, status=status, floor=floor, region=region, room_label=label, floor_name="Floor " + floor,
              representations=[{"family": family}])


class FakeSpace:
    """x 0-10 -> R1, 10-20 -> R2, 20-30 -> R3 (all strips 10 high)."""
    cell = 0.5

    def __init__(self, kinds, labels=None):
        labels = labels or {}
        self.regions = {k: NS(id=k, kind=v, centroid=(10 * int(k[1:]) - 5, 5.0), bbox=(10 * (int(k[1:]) - 1), 0, 10 * int(k[1:]), 10),
                              labels=[("T", labels[k])] if k in labels else [], area_m2=100.0, department=None)
                        for k, v in kinds.items()}

    def region_at(self, x, y):
        return self.regions.get(f"R{int(x // 10) + 1}")


def fake_state(demands, spaces=None):
    spaces = spaces or {"F1": FakeSpace({f"R{i}": "unlabelled" for i in range(1, 10)})}
    return {"demands": demands, "spaces": spaces, "f": 1.0,
            "floors": [NS(id=k, name="Floor " + k) for k in spaces]}


def fake_model(families=None, pictures=None, agent=None):
    return {"families": {k: {"status": v} for k, v in (families or {}).items()}, "pictures": pictures or [],
            "agent": agent or {"accepted_family_decisions": {}, "accepted_room_label_decisions": {}}}


FAMS = {"BED": "candidate_geometry", "BHU": "confirmed", "DOOR": "unread"}


def of_kind(cards, kind):
    return [c for c in cards if c["kind"] == kind]


# ---- the five rules of the trial ----------------------------------------------------------------------------------
def test_symbol_question_only_for_unconfirmed_families_that_make_positions():
    st = fake_state([dem("D1", "ambiguous", "BED"), dem("D2", "proposed", "BHU")])
    cards = Q.build_cards("reading", st, fake_model(FAMS))
    sym = of_kind(cards, "symbol_role")
    assert [c["subjects"][0]["key"] for c in sym] == ["BED"] and sym[0]["writes"] == "symbols"   # DOOR makes no position: never asked


def test_department_one_card_per_distinct_label():
    ds = [dem("D1", "ambiguous", "BHU", "Store "), dem("D2", "unresolved", "BHU", "store"), dem("D3", "proposed", "BHU", "ICU")]
    cards = of_kind(Q.build_cards("reading", fake_state(ds), fake_model(FAMS)), "room_kind_label")
    assert len(cards) == 1 and [s["key"] for s in cards[0]["subjects"]] == ["STORE"] and cards[0]["writes"] == "labels"
    assert cards[0]["subjects"][0]["positions"] == 2


def test_unnamed_room_is_skipped_when_the_picture_is_confident_and_one_card_per_floor():
    ds = [dem("D1", "unresolved", "BHU", None, "F1", "R5"), dem("D2", "unresolved", "BHU", None, "F1", "R6")]
    pics = [{"floor": "F1", "region": "R5", "kind": "ward", "confidence": 0.9, "reason": "x", "applied": True},
            {"floor": "F1", "region": "R6", "kind": "unknown", "confidence": 0.9, "reason": "x", "applied": False}]
    cards = of_kind(Q.build_cards("reading", fake_state(ds), fake_model(FAMS, pics)), "room_kind_unnamed")
    assert len(cards) == 1 and cards[0]["floor"] == "F1" and [s["region"] for s in cards[0]["subjects"]] == ["R6"]
    assert cards[0]["writes"] == "regions"


def test_unnamed_rooms_of_two_floors_give_two_cards():
    sp = {f: FakeSpace({"R1": "unlabelled", "R2": "unlabelled"}) for f in ("F1", "F2")}
    ds = [dem("D1", "unresolved", "BHU", None, "F1", "R1"), dem("D2", "ambiguous", "BHU", None, "F2", "R2"),
          dem("D3", "ambiguous", "BHU", None, "F2", "R1")]
    cards = of_kind(Q.build_cards("reading", fake_state(ds, sp), fake_model(FAMS)), "room_kind_unnamed")
    assert [(c["floor"], [s["region"] for s in c["subjects"]]) for c in cards] == [("F1", ["R1"]), ("F2", ["R1", "R2"])]


def test_crossing_card_per_floor_holds_every_unsettled_crossed_room():
    sp = {"F1": FakeSpace({"R1": "circulation", "R2": "unlabelled", "R3": "unlabelled"}),
          "F2": FakeSpace({"R1": "unlabelled"}), "F3": FakeSpace({"R1": "unlabelled"})}
    net = {"floors": {"F1": {"edges": [{"pts": [[1, 5], [29, 5]]}]}, "F2": {"edges": [{"pts": [[1, 5], [9, 5]]}]},
                      "F3": {"edges": []}}}
    pics = [{"floor": "F1", "region": "R2", "kind": "corridor", "confidence": 0.85, "reason": "x", "applied": True}]
    cards = Q.build_cards("crossing", fake_state([], sp), fake_model(FAMS, pics), net)
    assert [(c["kind"], c["floor"], [s["region"] for s in c["subjects"]]) for c in cards] == \
           [("crossing", "F1", ["R3"]), ("crossing", "F2", ["R1"])]
    assert Q.build_cards("crossing", fake_state([], sp), fake_model(FAMS), None) == []


def test_total_cards_adds_the_groups():
    ds = [dem("D1", "ambiguous", "BED", "Store")]
    sp = {"F1": FakeSpace({"R1": "unlabelled", "R2": "unlabelled"})}
    st = fake_state(ds, sp)
    net = {"floors": {"F1": {"edges": [{"pts": [[11, 5], [12, 5]]}]}}}
    reading = Q.build_cards("reading", st, fake_model(FAMS))
    crossing = Q.build_cards("crossing", st, fake_model(FAMS), net)
    assert len(reading) + len(crossing) == 1 + 1 + 0 + 1


def test_a_region_settled_by_the_engineer_or_an_agent_override_is_not_asked_again():
    ds = [dem("D1", "unresolved", "BHU", None, "F1", "R1")]
    pics = []
    sp = {"F1": FakeSpace({"R1": "clinical"})}               # an override already changed its kind
    assert of_kind(Q.build_cards("reading", fake_state(ds, sp), fake_model(FAMS, pics)), "room_kind_unnamed")[0]["subjects"][0]["region"] == "R1"
    # the demand is the authority: a settled demand is not in the open set, so nothing is asked
    ds[0].status = "confirmed_required"
    assert Q.build_cards("reading", fake_state(ds, sp), fake_model(FAMS, pics)) == []


# ---- crossed_unsettled (port of the trial's crossed_regions) --------------------------------------------------------
def test_crossed_unsettled_keeps_only_unlabelled_kinds_in_path_order():
    space = FakeSpace({"R1": "circulation", "R2": "unlabelled", "R3": "unlabelled"})
    net = {"floors": {"F1": {"edges": [{"pts": [[1, 5], [29, 5]]}]}}}
    assert Q.crossed_unsettled(net, {"F1": space}) == {"F1": ["R2", "R3"]}


def test_crossed_unsettled_ignores_floors_without_space():
    assert Q.crossed_unsettled({"floors": {"F9": {"edges": [{"pts": [[1, 1], [2, 1]]}]}}}, {}) == {}


# ---- card content ---------------------------------------------------------------------------------------------------
def test_card_ids_are_stable_across_runs():
    ds = [dem("D1", "ambiguous", "BED", "Store"), dem("D2", "unresolved", "BHU", None, "F1", "R3")]
    a = Q.build_cards("reading", fake_state(ds), fake_model(FAMS))
    b = Q.build_cards("reading", fake_state(list(reversed(copy.deepcopy(ds)))), fake_model(FAMS))
    assert [c["id"] for c in a] == [c["id"] for c in b] and len({c["id"] for c in a}) == len(a) == 3
    assert all(len(c["id"]) == 16 and c["image"] == f"questions/{c['id']}.png" for c in a)
    assert a == b


def test_without_a_key_cards_have_no_suggestion():
    ds = [dem("D1", "ambiguous", "BED", "Store"), dem("D2", "unresolved", "BHU", None, "F1", "R3")]
    sp = {"F1": FakeSpace({"R1": "unlabelled", "R2": "unlabelled", "R3": "unlabelled"})}
    net = {"floors": {"F1": {"edges": [{"pts": [[11, 5], [12, 5]]}]}}}
    st = fake_state(ds, sp)
    cards = Q.build_cards("reading", st, fake_model(FAMS)) + Q.build_cards("crossing", st, fake_model(FAMS), net)
    assert {c["kind"] for c in cards} == {"symbol_role", "room_kind_label", "room_kind_unnamed", "crossing"}
    assert all(c["suggestion"] is None for c in cards)


def test_suggestions_come_from_the_agents_replies_that_were_not_confident_enough():
    ds = [dem("D1", "ambiguous", "BED", "Store"), dem("D2", "unresolved", "BHU", None, "F1", "R3")]
    agent = {"accepted_family_decisions": {"BED": {"decision": "patient_bed", "confidence": "medium", "why": "bed shape"}},
             "accepted_room_label_decisions": {"Store": {"decision": "non_clinical", "confidence": "high", "why": "a store"}}}
    pics = [{"floor": "F1", "region": "R3", "kind": "ward", "confidence": 0.5, "reason": "beds", "applied": False}]
    cards = {c["kind"]: c for c in Q.build_cards("reading", fake_state(ds), fake_model(FAMS, pics, agent))}
    assert cards["symbol_role"]["suggestion"]["answers"] == {"BED": "patient_bed"}
    assert cards["symbol_role"]["suggestion"]["by"] == "agent"
    assert cards["room_kind_label"]["suggestion"]["answers"] == {"STORE": "non_clinical"}
    assert cards["room_kind_unnamed"]["suggestion"]["answers"] == {"F1|R3": "ward"}
    assert cards["room_kind_unnamed"]["suggestion"]["reasons"] == {"F1|R3": "beds"}


def test_cannot_tell_and_unknown_replies_are_no_suggestion():
    ds = [dem("D1", "ambiguous", "BED", "Store"), dem("D2", "unresolved", "BHU", None, "F1", "R3")]
    agent = {"accepted_family_decisions": {"BED": {"decision": "cannot_tell", "confidence": "low", "why": "?"}},
             "accepted_room_label_decisions": {}}
    pics = [{"floor": "F1", "region": "R3", "kind": "unknown", "confidence": 0.3, "reason": "?", "applied": False}]
    assert all(c["suggestion"] is None for c in Q.build_cards("reading", fake_state(ds), fake_model(FAMS, pics, agent)))


def test_label_card_offers_not_a_patient_position_and_every_card_carries_its_default():
    ds = [dem("D1", "ambiguous", "BED", "Store"), dem("D2", "unresolved", "BHU", "Store", "F1", "R2"),
          dem("D3", "unresolved", "BHU", None, "F1", "R3")]
    sp = {"F1": FakeSpace({"R1": "unlabelled", "R2": "unlabelled", "R3": "unlabelled"})}
    st = fake_state(ds, sp)
    cards = {c["kind"]: c for c in Q.build_cards("reading", st, fake_model(FAMS))}
    lab = {a["value"]: a["text"] for a in cards["room_kind_label"]["answers"]}
    assert lab["non_clinical"] == "not a patient position here" and "ward" in lab and "theatre" in lab
    assert cards["room_kind_label"]["default"] == {"answer": "unknown", "note": "left unresolved and listed", "listed": ["D1", "D2"]}
    assert cards["room_kind_unnamed"]["default"] == {"answer": "unknown", "note": "left unresolved and listed", "listed": ["D3"]}
    assert cards["symbol_role"]["default"]["answer"] == "keep"
    assert {a["value"] for a in cards["symbol_role"]["answers"]} >= {"patient_bed", "furniture", "not_a_medical_gas_element"}
    assert {a["value"] for a in cards["room_kind_unnamed"]["answers"]} >= {"ward", "corridor", "prohibited", "non_clinical", "exterior"}
    assert "unknown" not in {a["value"] for a in cards["room_kind_unnamed"]["answers"]}


def test_crossing_card_offers_pass_no_pass_all_as_suggested_and_defaults_to_pass():
    sp = {"F1": FakeSpace({"R1": "unlabelled", "R2": "unlabelled"})}
    net = {"floors": {"F1": {"edges": [{"pts": [[1, 5], [19, 5]]}]}}}
    pics = [{"floor": "F1", "region": "R2", "kind": "prohibited", "confidence": 0.4, "reason": "toilet", "applied": False},
            {"floor": "F1", "region": "R1", "kind": "ward", "confidence": 0.4, "reason": "beds", "applied": False}]
    (c,) = Q.build_cards("crossing", fake_state([], sp), fake_model({}, pics), net)
    assert [a["value"] for a in c["answers"]] == ["pass", "no pass", "all_as_suggested"]
    assert c["default"] == {"answer": "pass", "note": "the route stays and the room is listed", "listed": ["R1", "R2"]}
    assert c["suggestion"]["answers"] == {"F1|R2": "no pass"}            # a ward gives no pass suggestion
    assert c["writes"] == "crossing" and c["floor"] == "F1"


def test_region_subjects_carry_the_signature_task_6_writes_into_answers_json():
    from medgas_architect.answers import signature_of
    sp = {"F1": FakeSpace({"R1": "unlabelled"}, {"R1": "Odd Room"})}
    st = fake_state([dem("D1", "unresolved", "BHU", None, "F1", "R1")], sp)
    (c,) = of_kind(Q.build_cards("reading", st, fake_model(FAMS)), "room_kind_unnamed")
    assert c["subjects"][0]["signature"] == signature_of(sp["F1"].regions["R1"], "Floor F1", 1.0)
    assert c["subjects"][0]["floor"] == "F1"


def test_card_order_is_kind_then_floor_then_id():
    sp = {f: FakeSpace({"R1": "unlabelled"}) for f in ("F2", "F1")}
    ds = [dem("D1", "unresolved", "BHU", None, "F2", "R1"), dem("D2", "unresolved", "BHU", None, "F1", "R1"),
          dem("D3", "ambiguous", "BED", "Store"), dem("D4", "ambiguous", "BED", "Annex")]
    cards = Q.build_cards("reading", fake_state(ds, sp), fake_model(FAMS))
    assert [(c["kind"], c["floor"]) for c in cards] == [("symbol_role", None), ("room_kind_label", None), ("room_kind_label", None),
                                                        ("room_kind_unnamed", "F1"), ("room_kind_unnamed", "F2")]
    labels = [c["subjects"][0]["key"] for c in cards if c["kind"] == "room_kind_label"]
    assert len(labels) == 2 and [c["id"] for c in cards[1:3]] == sorted(c["id"] for c in cards[1:3])


def test_a_card_has_at_most_max_marks_marks_and_the_stage_is_checked():
    sp = {"F1": FakeSpace({f"R{i}": "unlabelled" for i in range(1, 10)})}
    ds = [dem(f"D{i}", "unresolved", "BHU", None, "F1", f"R{i}") for i in range(1, 10)]
    (c,) = Q.build_cards("reading", fake_state(ds, sp), fake_model(FAMS))
    assert len(c["subjects"]) == 9 and len(c["picture"]["marks"]) == 9 and c["picture"]["floor"] == "F1"
    assert all(len(m) == 3 for m in c["picture"]["marks"])
    with pytest.raises(ValueError):
        Q.build_cards("later", fake_state([]), fake_model())


# ---- real drawings: the picture file and questions.json -------------------------------------------------------------
def _real(tmp_path):
    p = tmp_path / "floor.dxf"
    make_floor(str(p), {"rooms_per_side": 3})
    doc = ezdxf.readfile(str(p))
    for t in list(doc.modelspace().query("TEXT")):
        if t.dxf.text == "WARD 1":
            doc.modelspace().delete_entity(t)
    doc.saveas(str(p))
    model = understand(str(p), str(tmp_path / "u"), unit="m", project=PROJECT, maps=False)
    st = load_state(tmp_path / "u")
    return model, st


def _real_cards(tmp_path):
    model, st = _real(tmp_path)
    model = copy.deepcopy(model)
    model["families"]["PATIENT BED"]["status"] = "candidate_geometry"       # so that a symbol card exists
    ic = next(x for x in st["demands"] if x.room_label == "ICU 1")           # and a department card
    ic.status = "unresolved"
    fid = next(iter(st["spaces"]))
    reg = st["spaces"][fid].regions
    # a drafted route along the first corridor-to-room line through the unnamed room
    r2 = reg[next(x.region for x in st["demands"] if x.room_label is None and x.status == "ambiguous")]
    cx, cy = r2.centroid
    net = {"floors": {fid: {"edges": [{"pts": [[cx - 1, cy], [cx + 1, cy]]}]}}}
    return model, st, net


def test_every_card_png_exists_and_is_not_blank(tmp_path):
    from PIL import Image
    model, st, net = _real_cards(tmp_path)
    cards = Q.build_cards("reading", st, model) + Q.build_cards("crossing", st, model, net)
    assert {c["kind"] for c in cards} == {"symbol_role", "room_kind_label", "room_kind_unnamed", "crossing"}
    out = tmp_path / "q"
    Q.write_questions(cards, out, state=st)
    for c in cards:
        png = out / "questions" / f"{c['id']}.png"
        assert png.exists() and png.parent == out / "questions", c["kind"]
        im = Image.open(png).convert("RGB")
        w, h = im.size
        inner = im.crop((4, 4, w - 4, h - 4))                              # outside the frame
        assert len(inner.getcolors(maxcolors=1 << 24)) >= 3, c["kind"]
        thumb = im.crop((0, 0, min(w, 280), min(h, 200)))                  # the floor thumbnail sits top left
        assert len(thumb.getcolors(maxcolors=1 << 24)) >= 3, c["kind"]


def test_questions_json_has_format_stage_and_the_cards(tmp_path):
    model, st, net = _real_cards(tmp_path)
    cards = Q.build_cards("crossing", st, model, net)
    out = tmp_path / "q"
    Q.write_questions(cards, out, state=st, stage="crossing")
    doc = json.loads((out / "questions.json").read_text())
    assert doc["format"] == "medgas-questions/1.0" and doc["stage"] == "crossing"
    assert doc["cards"] == json.loads(json.dumps(cards)) and len(cards) == 1
    Q.write_questions([], tmp_path / "empty", state=st)
    assert json.loads((tmp_path / "empty" / "questions.json").read_text()) == {"format": "medgas-questions/1.0", "stage": "reading",
                                                                                 "summary": {"cards": 0, "by_kind": {}, "without_suggestion": 0}, "cards": []}


def test_png_bytes_are_the_same_on_a_second_run(tmp_path):
    model, st, net = _real_cards(tmp_path)
    cards = Q.build_cards("reading", st, model)
    Q.write_questions(cards, tmp_path / "a", state=st); Q.write_questions(cards, tmp_path / "b", state=st)
    for c in cards:
        assert (tmp_path / "a" / c["image"]).read_bytes() == (tmp_path / "b" / c["image"]).read_bytes()


# ---- review round 1 ------------------------------------------------------------------------------------------------
def test_label_suggestion_uses_the_values_the_card_offers():
    ds = [dem("D1", "ambiguous", "BHU", "Hall"), dem("D2", "ambiguous", "BHU", "Odd")]
    agent = {"accepted_family_decisions": {},
             "accepted_room_label_decisions": {"HALL": {"decision": "circulation", "confidence": "high", "why": "a hall"},
                                                "ODD": {"decision": "spaceship", "confidence": "high", "why": "?"}}}
    cards = {c["subjects"][0]["key"]: c for c in of_kind(Q.build_cards("reading", fake_state(ds), fake_model(FAMS, None, agent)), "room_kind_label")}
    assert cards["HALL"]["suggestion"]["answers"] == {"HALL": "corridor"}
    assert cards["ODD"]["suggestion"] is None
    for c in cards.values():
        offered = {a["value"] for a in c["answers"]}
        assert all(v in offered for v in (c["suggestion"] or {"answers": {}})["answers"].values())


def test_positions_without_a_region_still_give_cards_and_pictures(tmp_path):
    model, st, net = _real_cards(tmp_path)
    for x in st["demands"]:
        if x.status in ("ambiguous", "unresolved"):
            x.region = None
    cards = Q.build_cards("reading", st, model)
    assert {c["kind"] for c in cards} == {"symbol_role", "room_kind_label"}
    assert all(c["picture"]["floor"] == "F1" and c["picture"]["marks"] == [] for c in cards)
    Q.write_questions(cards, tmp_path / "q", state=st)
    assert (tmp_path / "q" / "questions.json").exists()
    assert all((tmp_path / "q" / c["image"]).exists() for c in cards)


def test_questions_json_has_a_summary(tmp_path):
    model, st, net = _real_cards(tmp_path)
    cards = Q.build_cards("reading", st, model)
    Q.write_questions(cards, tmp_path / "q", state=st)
    doc = json.loads((tmp_path / "q" / "questions.json").read_text())
    assert doc["summary"] == {"cards": 3, "by_kind": {"room_kind_label": 1, "room_kind_unnamed": 1, "symbol_role": 1}, "without_suggestion": 3}
    pics = [{"floor": "F1", "region": "R2", "kind": "ward", "confidence": 0.5, "reason": "b", "applied": False}]
    model["pictures"] = pics
    cards = Q.build_cards("reading", st, model)
    Q.write_questions(cards, tmp_path / "q2", state=st)
    assert json.loads((tmp_path / "q2" / "questions.json").read_text())["summary"]["without_suggestion"] == 2
    Q.write_questions([], tmp_path / "q3")
    assert json.loads((tmp_path / "q3" / "questions.json").read_text())["summary"] == {"cards": 0, "by_kind": {}, "without_suggestion": 0}


def test_all_as_suggested_is_offered_only_when_a_subject_has_a_suggestion():
    sp = {"F1": FakeSpace({"R1": "unlabelled", "R2": "unlabelled"})}
    ds = [dem("D1", "unresolved", "BHU", None, "F1", "R1"), dem("D2", "unresolved", "BHU", None, "F1", "R2")]
    (bare,) = of_kind(Q.build_cards("reading", fake_state(ds, sp), fake_model(FAMS)), "room_kind_unnamed")
    assert "all_as_suggested" not in {a["value"] for a in bare["answers"]} and "all_as_suggested_scope" not in bare
    pics = [{"floor": "F1", "region": "R2", "kind": "ward", "confidence": 0.5, "reason": "b", "applied": False}]
    (c,) = of_kind(Q.build_cards("reading", fake_state(ds, sp), fake_model(FAMS, pics)), "room_kind_unnamed")
    assert "all_as_suggested" in {a["value"] for a in c["answers"]}
    assert c["all_as_suggested_scope"] == "subjects_with_suggestion"
    net = {"floors": {"F1": {"edges": [{"pts": [[1, 5], [19, 5]]}]}}}
    (x,) = Q.build_cards("crossing", fake_state([], sp), fake_model(FAMS), net)
    assert [a["value"] for a in x["answers"]] == ["pass", "no pass"] and x["suggestion"] is None


def test_label_variants_the_engine_treats_as_one_key_are_one_card():
    ds = [dem("D1", "ambiguous", "BHU", "Store-1"), dem("D2", "ambiguous", "BHU", "store 1"), dem("D3", "ambiguous", "BHU", "STORE  1.")]
    (c,) = of_kind(Q.build_cards("reading", fake_state(ds), fake_model(FAMS)), "room_kind_label")
    assert c["subjects"][0]["key"] == "STORE 1" and c["subjects"][0]["positions"] == 3
    assert c["default"]["listed"] == ["D1", "D2", "D3"]


def test_every_suggestion_is_keyed_by_the_subject_key():
    ds = [dem("D1", "ambiguous", "BED", "Store"), dem("D2", "unresolved", "BHU", None, "F1", "R3")]
    agent = {"accepted_family_decisions": {"BED": {"decision": "patient_bed", "confidence": "low", "why": "w"}},
             "accepted_room_label_decisions": {"STORE": {"decision": "non_clinical", "confidence": "low", "why": "w"}}}
    pics = [{"floor": "F1", "region": "R3", "kind": "ward", "confidence": 0.5, "reason": "b", "applied": False}]
    sp = {"F1": FakeSpace({"R1": "unlabelled", "R2": "unlabelled", "R3": "unlabelled"})}
    net = {"floors": {"F1": {"edges": [{"pts": [[21, 5], [22, 5]]}]}}}
    st = fake_state(ds, sp)
    cards = Q.build_cards("reading", st, fake_model(FAMS, pics, agent)) + Q.build_cards("crossing", st, fake_model(FAMS, [dict(pics[0], kind="prohibited")], agent), net)
    assert len(cards) == 4
    for c in cards:
        keys = {s["key"] for s in c["subjects"]}
        assert c["suggestion"] and set(c["suggestion"]["answers"]) <= keys
        for part in ("reasons", "confidences"):
            assert set(c["suggestion"].get(part, {})) <= keys
