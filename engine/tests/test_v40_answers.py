"""4.0: the engineer's answers file and region-level overrides."""
import json
import ezdxf
import pytest
from helpers import PROJECT
from synthetic import make_floor
from medgas_architect.answers import AnswersError, load_answers, to_project, signature_of
from medgas_architect.pipeline import run
from medgas_architect.understand.engine import understand, load_state

SPEC = {"rooms_per_side": 3}


def _drawing(tmp_path, spec=SPEC, rename=None):
    """A synthetic floor; ``rename`` = {old text: new text or None (delete)} edits the drawing text."""
    p = tmp_path / "floor.dxf"
    truth = make_floor(str(p), spec)
    if rename:
        doc = ezdxf.readfile(str(p))
        for t in list(doc.modelspace().query("TEXT")):
            if t.dxf.text in rename:
                if rename[t.dxf.text] is None:
                    doc.modelspace().delete_entity(t)
                else:
                    t.dxf.text = rename[t.dxf.text]
        doc.saveas(str(p))
    return p, truth


def _understand(p, out, project=None):
    pr = dict(PROJECT, **(project or {}))
    model = understand(str(p), str(out), unit="m", project=pr, maps=False)
    return model, load_state(out)


def _region_by_label(state, text):
    for fid, sp in state["spaces"].items():
        for r in sp.regions.values():
            if text in " ".join(t for _, t in r.labels):
                return fid, r
    raise AssertionError(text)


def _room_with_bed(state, region_id):
    return [x for x in state["demands"] if x.region == region_id and x.position_type == "patient_bed"]


def _answer(state, fid, reg, name, **kw):
    return dict(floor=fid, region=reg.id, signature=signature_of(reg, name, state["f"]), **kw)


def test_region_override_settles_an_unnamed_room(tmp_path):
    p, truth = _drawing(tmp_path, rename={"WARD 1": None})
    _, S0 = _understand(p, tmp_path / "u0")
    bed_rooms = {x.region for x in S0["demands"] if x.status in ("unresolved", "ambiguous")}
    assert bed_rooms, "removing a label must leave beds without a department"
    fid, reg = next((f_, r) for f_, sp in S0["spaces"].items() for r in sp.regions.values() if r.id in bed_rooms)
    assert all(x.status in ("unresolved", "ambiguous") for x in _room_with_bed(S0, reg.id))
    name = next(fl.name for fl in S0["floors"] if fl.id == fid)
    answers = {"format": "medgas-answers/1.0", "regions": [_answer(S0, fid, reg, name, kind="ward", by="engineer")]}
    a = tmp_path / "answers.json"; a.write_text(json.dumps(answers))
    model, S1 = _understand(p, tmp_path / "u1", to_project(load_answers(a), {}))
    beds = _room_with_bed(S1, reg.id)
    assert beds and all(x.status in ("proposed", "confirmed_required") and x.department == "ward" for x in beds)
    assert model["answers"] == {"applied": 1, "orphans": []}


def test_prohibited_region_blocks_the_route(tmp_path):
    # a store room (no clinical name) on the corridor; the engineer answers that pipes may not pass through it
    p, truth = _drawing(tmp_path, spec={"rooms_per_side": 3, "prohibited_room": 1}, rename={"WC": "STORE"})
    _, S0 = _understand(p, tmp_path / "u0")
    fid, store = _region_by_label(S0, "STORE")
    name = next(fl.name for fl in S0["floors"] if fl.id == fid)
    answers = {"format": "medgas-answers/1.0", "crossing": [_answer(S0, fid, store, name, **{"pass": False, "by": "engineer"})]}
    a = tmp_path / "answers.json"; a.write_text(json.dumps(answers))
    project = to_project(load_answers(a), dict(PROJECT, source={"floor": fid, "xy": list(truth["source"])}))
    r = run(str(p), tmp_path / "run", unit="m", project=project, maps=False)
    S = load_state(tmp_path / "run")
    sp = S["spaces"][fid]
    assert sp.regions[store.id].kind == "prohibited"
    k = int(store.id[1:])
    pts = 0
    for fn in r["network"].floors.values():
        for e in fn["edges"]:
            for (x0, y0), (x1, y1) in zip(e["pts"], e["pts"][1:]):
                for t in [i / 20 for i in range(21)]:
                    pts += 1
                    assert int(sp.labels[sp.cell_of(x0 + (x1 - x0) * t, y0 + (y1 - y0) * t)]) != k
    assert pts > 0


def test_orphan_answer_is_reported_not_applied(tmp_path):
    p, _ = _drawing(tmp_path)
    _, S0 = _understand(p, tmp_path / "u0")
    fid, reg = _region_by_label(S0, "WARD 1")
    name = next(fl.name for fl in S0["floors"] if fl.id == fid)
    ans = _answer(S0, fid, reg, name, kind="prohibited", by="engineer")
    ans["signature"]["centroid_m"][0] += 2.0
    a = tmp_path / "answers.json"; a.write_text(json.dumps({"format": "medgas-answers/1.0", "regions": [ans]}))
    model, S1 = _understand(p, tmp_path / "u1", to_project(load_answers(a), {}))
    assert model["answers"]["applied"] == 0
    assert [o["region"] for o in model["answers"]["orphans"]] == [reg.id]
    assert S1["spaces"][fid].regions[reg.id].kind == reg.kind == "clinical"
    saved = json.loads((tmp_path / "u1" / "understanding.json").read_text())
    assert saved["answers"]["orphans"][0]["floor"] == fid


def test_label_and_symbol_answers_reach_the_engine():
    answers = {"format": "medgas-answers/1.0", "symbols": {"BED A": "patient_bed", "CHAIR": "furniture"},
               "labels": {"SIDE ROOM": "ward", "ANNEX": "non_clinical"}}
    project = to_project(answers, {"hospital_beds": 10})
    assert project["room_label_departments"] == answers["labels"]
    assert {k: v["role"] for k, v in project["family_decisions"].items()} == {"BED A": "patient_bed", "CHAIR": None}
    assert project["hospital_beds"] == 10 and "region_overrides" not in project


def test_pass_answer_never_replaces_a_clinical_kind_and_engineer_comes_last():
    sig = {"floor_name": "F", "centroid_m": [1.0, 2.0], "label": "X"}
    agent = {"F1": {"R3": {"kind": "ward", "signature": sig, "by": "agent"}}}
    answers = {"format": "medgas-answers/1.0",
               "crossing": [{"floor": "F1", "region": "R3", "signature": sig, "pass": True, "by": "engineer"}],
               "regions": [{"floor": "F1", "region": "R4", "signature": sig, "kind": "corridor", "by": "engineer"}]}
    ov = to_project(answers, {"region_overrides": agent})["region_overrides"]["F1"]
    assert ov["R3"]["kind"] == "ward" and ov["R4"]["kind"] == "corridor" and ov["R4"]["by"] == "engineer"


def test_invalid_answers_file_stops_with_its_path(tmp_path):
    sig = {"floor_name": "F", "centroid_m": [1.0, 2.0], "label": "X"}
    a = tmp_path / "answers.json"
    a.write_text(json.dumps({"format": "medgas-answers/1.0",
                             "regions": [{"floor": "F1", "region": "R1", "signature": sig, "kind": "spaceship"}]}))
    with pytest.raises(AnswersError) as ex:
        load_answers(a)
    assert "regions[0].kind" in str(ex.value)


# ---- review round 1 ----
def _write(tmp_path, answers, name="answers.json"):
    a = tmp_path / name
    a.write_text(json.dumps(dict({"format": "medgas-answers/1.0"}, **answers)))
    return a


def test_corridor_label_answer_becomes_circulation_not_a_department(tmp_path):
    p, _ = _drawing(tmp_path, rename={"WC": "ROOM Q"})
    a = _write(tmp_path, {"labels": {"ROOM Q": "corridor"}})
    project = to_project(load_answers(a), {})
    assert project["room_label_departments"] == {"ROOM Q": "circulation"}
    _, S = _understand(p, tmp_path / "u", project)
    fid, reg = _region_by_label(S, "ROOM Q")
    assert reg.kind == "circulation" and reg.department is None
    assert all(x.department != "corridor" for x in S["demands"])


def test_pass_answer_on_a_labelled_clinical_room_keeps_its_demands(tmp_path):
    p, _ = _drawing(tmp_path)
    _, S0 = _understand(p, tmp_path / "u0")
    fid, reg = _region_by_label(S0, "WARD 1")
    before = [(x.id, x.status, x.department) for x in _room_with_bed(S0, reg.id)]
    assert before and all(d == "ward" for _, _, d in before)
    name = next(fl.name for fl in S0["floors"] if fl.id == fid)
    a = _write(tmp_path, {"crossing": [_answer(S0, fid, reg, name, **{"pass": True, "by": "engineer"})]})
    _, S1 = _understand(p, tmp_path / "u1", to_project(load_answers(a), {}))
    r1 = S1["spaces"][fid].regions[reg.id]
    assert r1.kind == "clinical" and r1.department == "ward"
    assert [(x.id, x.status, x.department) for x in _room_with_bed(S1, reg.id)] == before


@pytest.mark.parametrize("agent_first", [True, False])
def test_engineer_answer_wins_over_agent_in_either_order(agent_first):
    sig = {"floor_name": "F", "centroid_m": [1.0, 2.0], "label": "X"}
    eng = {"floor": "F1", "region": "R3", "signature": sig, "kind": "prohibited", "by": "engineer"}
    ag = {"floor": "F1", "region": "R3", "signature": sig, "kind": "ward", "by": "agent"}
    regions = [ag, eng] if agent_first else [eng, ag]
    ov = to_project({"format": "medgas-answers/1.0", "regions": regions})["region_overrides"]["F1"]["R3"]
    assert ov["kind"] == "prohibited" and ov["by"] == "engineer"
    # an engineer entry already in the project is not replaced by an agent entry of the file either
    ov = to_project({"format": "medgas-answers/1.0", "regions": [ag]},
                    {"region_overrides": {"F1": {"R3": {"kind": "prohibited", "signature": sig, "by": "engineer"}}}})
    assert ov["region_overrides"]["F1"]["R3"]["kind"] == "prohibited"


def test_exterior_named_room_without_answers_keeps_its_status(tmp_path):
    p, _ = _drawing(tmp_path, rename={"WARD 1": "ROOF TERRACE"})
    _, S = _understand(p, tmp_path / "u")
    fid, reg = _region_by_label(S, "ROOF TERRACE")
    assert reg.kind == "exterior"
    beds = _room_with_bed(S, reg.id)
    assert beds and all(x.status in ("ambiguous", "unresolved") for x in beds)


def test_run_job_takes_an_answers_file_and_reports_an_invalid_one(tmp_path):
    from medgas_architect.api import run_job
    p, _ = _drawing(tmp_path)
    _, S0 = _understand(p, tmp_path / "u0")
    fid, reg = _region_by_label(S0, "WARD 1")
    name = next(fl.name for fl in S0["floors"] if fl.id == fid)
    a = _write(tmp_path, {"regions": [_answer(S0, fid, reg, name, kind="ward", by="engineer")]})
    res = run_job(p, tmp_path / "job", unit="m", answers_file=a)
    saved = json.loads((tmp_path / "job" / "understanding.json").read_text())
    assert saved["answers"] == {"applied": 1, "orphans": []} and res["status"] in ("done", "stopped")
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps({"format": "medgas-answers/1.0", "labels": {"X": "spaceship"}}))
    res = run_job(p, tmp_path / "job2", unit="m", answers_file=bad)
    assert res["status"] == "error" and "labels.X" in res["message"]
    assert json.loads((tmp_path / "job2" / "job-result.json").read_text())["status"] == "error"


def test_engineer_notes_are_valid_and_change_nothing(tmp_path):
    """The app keeps the engineer's free text and "not sure" per card in notes; the engine reads past them."""
    f = tmp_path / "answers.json"
    data = {"format": "medgas-answers/1.0", "symbols": {"BED-A": "patient_bed"},
            "notes": [{"card": "c0ffee0000000001", "kind": "crossing", "text": "the store is a shaft"},
                      {"card": "c0ffee0000000002", "kind": "symbol_role", "not_sure": True}]}
    f.write_text(json.dumps(data), encoding="utf-8")
    loaded = load_answers(f)
    without = dict(loaded)
    del without["notes"]
    assert to_project(loaded) == to_project(without)
    bad = dict(data, notes=[{"card": "c0ffee0000000001", "command": "reroute"}])
    f.write_text(json.dumps(bad), encoding="utf-8")
    with pytest.raises(AnswersError, match=r"notes\[0\]"):
        load_answers(f)
