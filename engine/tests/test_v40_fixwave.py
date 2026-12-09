"""Final fix wave (plan 2, before the Mac build): final review I1, I2, M4 and the Task 7t faults F1-F4.

Every rule here is general: no hospital name, no fixed coordinate; the values it uses are settings
(config/conventions.json, config/verification.json)."""
import json
import os
import sys
from pathlib import Path
from types import SimpleNamespace as NS

import ezdxf
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from synthetic import make_floor  # noqa: E402
from helpers import PROJECT  # noqa: E402


# ---- I1: text that is a zone mark (on the zone layer) is never a room-name candidate --------------------------------
def test_a_text_on_the_zone_layer_is_never_a_room_name():
    from medgas_architect.understand.rooms import is_room_name
    box = (0, 0, 100, 100)
    for layer in ("MG-ZONE", "mg_zones", "MG-ZONE-LABEL"):
        assert not is_room_name(NS(id="T1", text="Z01", layer=layer, x=5, y=5, owner=None), box)
        assert not is_room_name(NS(id="T2", text="WARD 3", layer=layer, x=5, y=5, owner=None), box)
    assert is_room_name(NS(id="T3", text="WARD 3", layer="A-TEXT", x=5, y=5, owner=None), box)


def test_a_zone_mark_in_a_room_gives_the_room_no_label(tmp_path):
    from medgas_architect.understand.engine import understand, load_state
    p = tmp_path / "floor.dxf"
    make_floor(str(p), {"rooms_per_side": 3})
    doc = ezdxf.readfile(str(p))
    msp = doc.modelspace()
    t = next(t for t in msp.query("TEXT") if t.dxf.text == "WARD 1")
    at = t.dxf.insert
    msp.delete_entity(t)
    doc.layers.add("MG-ZONE")
    msp.add_text("Z01", height=0.25, dxfattribs={"layer": "MG-ZONE"}).set_placement((at[0], at[1]))
    doc.saveas(str(p))
    understand(str(p), str(tmp_path / "u"), unit="m", project=PROJECT, maps=False)
    S = load_state(str(tmp_path / "u"))
    sp = next(iter(S["spaces"].values()))
    reg = sp.region_at(at[0], at[1])
    assert reg is not None and not any(txt == "Z01" for _, txt in reg.labels)
    assert not any(x.text == "Z01" for x in sp.room_texts)


# ---- M4: a region signature does not depend on the order the drawing stores its texts -------------------------------
def test_signature_labels_are_sorted_and_the_match_ignores_their_order():
    from medgas_architect.answers import signature_of, _orphan_reason
    a = NS(centroid=(10.0, 20.0), labels=[("T2", "WARD 3"), ("T1", "BED BAY")])
    b = NS(centroid=(10.0, 20.0), labels=[("T1", "BED BAY"), ("T2", "WARD 3")])
    assert signature_of(a, "GF", 1.0) == signature_of(b, "GF", 1.0)
    assert signature_of(a, "GF", 1.0)["label"] == "BED BAY WARD 3"
    old = {"floor_name": "GF", "centroid_m": [10.0, 20.0], "label": "WARD 3 BED BAY"}      # saved before the sort
    assert _orphan_reason(b, old, 1.0, "GF") is None
    assert _orphan_reason(a, dict(old, label="WARD 4 BED BAY"), 1.0, "GF") == "region label differs from the answered signature"


# ---- I2: an answer that no longer matches the drawing is listed for the engineer, with its place --------------------
def _orphan_answers(tmp_path):
    from medgas_architect.answers import signature_of
    from medgas_architect.understand.engine import understand, load_state
    p = tmp_path / "floor.dxf"
    truth = make_floor(str(p), {"rooms_per_side": 3})
    understand(str(p), str(tmp_path / "u0"), unit="m", project=PROJECT, maps=False)
    S0 = load_state(str(tmp_path / "u0"))
    fid, reg = next((f_, r) for f_, sp in S0["spaces"].items() for r in sp.regions.values() if "WARD 1" in " ".join(t for _, t in r.labels))
    name = next(fl.name for fl in S0["floors"] if fl.id == fid)
    sig = signature_of(reg, name, S0["f"])
    sig["centroid_m"][0] += 2.0                                  # the room moved since it was answered
    a = tmp_path / "answers.json"
    a.write_text(json.dumps({"format": "medgas-answers/1.0", "regions": [{"floor": fid, "region": reg.id, "signature": sig, "kind": "prohibited", "by": "engineer"}]}))
    return p, truth, a, fid, reg, sig


def test_an_orphan_carries_its_place_and_label(tmp_path):
    from medgas_architect.answers import load_answers, to_project
    from medgas_architect.understand.engine import understand
    p, _, a, fid, reg, sig = _orphan_answers(tmp_path)
    model = understand(str(p), str(tmp_path / "u1"), unit="m", project=to_project(load_answers(a), PROJECT), maps=False)
    o = model["answers"]["orphans"]
    assert len(o) == 1 and o[0]["floor"] == fid and o[0]["region"] == reg.id
    assert o[0]["where_m"] == sig["centroid_m"] and o[0]["label"] == sig["label"] and o[0]["answer"] == "prohibited"


def test_orphans_become_items_for_the_engineer():
    from medgas_architect.validate.invariants import orphan_items
    items = orphan_items([{"floor": "F1", "region": "R12", "why": "region centroid is more than 0.5 m from the answered signature",
                           "where_m": [3.0, 4.0], "label": "WARD 1", "answer": "ward", "by": "engineer"}])
    assert len(items) == 1
    it = items[0]
    assert it["code"] == "I-ORPHAN" and it["level"] == "confirm" and it["floor"] == "F1" and it["where_m"] == [3.0, 4.0]
    assert "no longer matches the drawing" in it["message"] and "WARD 1" in it["message"] and "ward" in it["message"]
    assert orphan_items([]) == [] and orphan_items(None) == []


def test_a_draw_lists_an_orphan_answer_and_marks_it(tmp_path):
    from medgas_architect.api import run_job
    p, truth, a, fid, reg, sig = _orphan_answers(tmp_path)
    r = run_job(p, tmp_path / "run", unit="m", answers_file=a, mode="auto-planned",
                project=dict(PROJECT, source={"floor": fid, "xy": list(truth["source"])}))
    orph = [x for x in r["for_engineer"] if x.get("code") == "I-ORPHAN"]
    assert len(orph) == 1 and orph[0]["where_m"] == sig["centroid_m"]
    doc = ezdxf.readfile(r["files"]["dxf"])
    assert any(t.dxf.text == "I-ORPHAN" for t in doc.modelspace().query("TEXT[layer=='MG-CHECK']"))


# ---- Task 7t F4: a shaft label makes a region a shaft only when the region is small (config cap) --------------------
def test_a_large_room_whose_labels_are_a_shaft_tag_and_zone_marks_is_not_a_shaft():
    """Task 7t F4, general form: a large room (12 x 10 m) carrying a riser tag plus the engineer's zone marks and a
    room name is not closed as a shaft; its overruled tag is an item with the room's place (a marker on MG-CHECK)."""
    from helpers import understand_spec
    from medgas_architect.understand.rooms import shaft_label_items
    for label in ("RISER", "RISER\\PSTAFF LOUNGE"):
        _, S, _ = understand_spec({"rooms_per_side": 3, "room_w": 12.0, "room_d": 10.0, "prohibited_label": label.replace("\\P", " / ")})
        sp = next(iter(S["spaces"].values()))
        (reg,) = [r for r in sp.regions.values() if any("RISER" in t for _, t in r.labels)]
        assert reg.area_m2 > 100 and reg.kind != "shaft", (label, reg.kind)
        items = [u for u in shaft_label_items(S["spaces"], S["f"]) if reg.id in u["id"]]
        assert len(items) == 1 and items[0]["where_m"] and items[0]["floor"] == reg.floor
        assert "region labelled as a shaft but larger than a shaft" == items[0]["decision"]


def test_a_small_room_with_only_a_shaft_label_stays_a_shaft():
    from helpers import understand_spec
    _, S, _ = understand_spec({"rooms_per_side": 4, "room_w": 4.0, "room_d": 5.0, "prohibited_label": "RISER"})
    sp = next(iter(S["spaces"].values()))
    (reg,) = [r for r in sp.regions.values() if any("RISER" in t for _, t in r.labels)]
    assert reg.area_m2 <= 30 and reg.kind == "shaft"


def test_the_cap_is_a_setting_justified_on_more_than_one_drawing():
    cfg = json.loads((Path(__file__).resolve().parent.parent / "medgas_architect" / "config" / "conventions.json").read_text(encoding="utf-8"))
    note = cfg["note_on_shaft_max_area_m2"]
    assert cfg["shaft_max_area_m2"] == 30
    assert "only when" in note and "whatever its size" not in note
