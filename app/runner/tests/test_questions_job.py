"""Engine 4.0 in the runner: the questions job, answers passed to the draw, and the mode of a drawing (marked or not)."""
import json
import subprocess
import sys
from pathlib import Path

import ezdxf
import pytest

HERE = Path(__file__).resolve().parent
RUNNER = HERE.parent
REPO = RUNNER.parent.parent
ENGINE = REPO / "engine"
SAMPLE = REPO / "app" / "build" / "ci" / "sample-8-outlets.dxf"
sys.path.insert(0, str(RUNNER))
sys.path.insert(0, str(ENGINE))
sys.path.insert(0, str(ENGINE / "tests"))
sys.path.insert(0, str(ENGINE / "tools"))

import bundle as B                       # noqa: E402
import check as C                        # noqa: E402
import job as J                          # noqa: E402
from synthetic import make_floor         # noqa: E402


@pytest.fixture(scope="module")
def unmarked(tmp_path_factory):
    """A synthetic floor with one room name removed, so that one position cannot be read from a name."""
    p = tmp_path_factory.mktemp("dwg") / "floor.dxf"
    make_floor(str(p), {"rooms_per_side": 3})
    doc = ezdxf.readfile(str(p))
    for t in list(doc.modelspace().query("TEXT")):
        if t.dxf.text == "WARD 1":
            doc.modelspace().delete_entity(t)
    doc.saveas(str(p))
    return p


@pytest.fixture(scope="module")
def installed(tmp_path_factory):
    """The engine bundle (4.0 or later), built from engine/ and installed the way the application installs one."""
    from build_bundle import build_bundle
    root = tmp_path_factory.mktemp("bundles")
    v = (Path(ENGINE) / "VERSION").read_text().strip()
    z = root / f"medgas-architect-v{v}.zip"
    build_bundle(ENGINE, z)
    res = B.install(z, root / "installed")
    assert res["ok"], res
    return root / "installed" / "medgas-architect" / v


def spec_for(drawing, out, **kw):
    return dict({"kind": "questions", "stage": "reading", "drawing": str(drawing), "out": str(out), "unit": "m", "beds": None, "agent": "none"}, **kw)


# ---- the questions job ----------------------------------------------------------------------------------------------
def test_questions_job_on_a_synthetic_floor(unmarked, tmp_path):
    from PIL import Image
    res = J._questions(spec_for(unmarked, tmp_path / "q"), tmp_path / "q")
    assert res["status"] == "questions" and res["stage"] == "reading" and res["file"] == "questions.json"
    doc = json.loads((tmp_path / "q" / "questions.json").read_text())
    assert res["cards"] == len(doc["cards"]) >= 1 and res["summary"] == doc["summary"]
    for c in doc["cards"]:
        assert Image.open(tmp_path / "q" / c["image"]).size[0] > 100
    assert res["agent"] == {"used": False, "calls": 0, "pending_requests": res["agent"]["pending_requests"]}


def test_a_drawing_with_nothing_to_ask_gives_none(tmp_path):
    p = tmp_path / "clean.dxf"
    make_floor(str(p), {"rooms_per_side": 3})
    res = J._questions(spec_for(p, tmp_path / "q"), tmp_path / "q")
    assert res["status"] == "none" and res["cards"] == 0
    assert json.loads((tmp_path / "q" / "questions.json").read_text())["cards"] == []


def _draw_run(drawing, out):
    from medgas_architect.api import run_job
    r = run_job(drawing, out, unit="m")
    assert r["status"] == "done", r
    return Path(out)


def _make_pipe_cross_the_unnamed_room(run):
    """The drafted pipes of this drawing avoid its unnamed rooms: put one edge through the first of them."""
    from medgas_architect.understand.engine import load_state
    st = load_state(run)
    fid = next(iter(st["spaces"]))
    rid = sorted(r for r, x in st["spaces"][fid].regions.items() if x.kind == "unlabelled" and x.area_m2 >= 4)[0]
    cx, cy = st["spaces"][fid].regions[rid].centroid
    net = json.loads((run / "network.json").read_text())
    net["floors"][fid]["edges"].append({"pts": [[cx - 1, cy], [cx + 1, cy]]})
    (run / "network.json").write_text(json.dumps(net))
    return fid, rid


def test_crossing_questions_come_from_the_draw_run_and_do_not_touch_it(unmarked, tmp_path):
    run = _draw_run(unmarked, tmp_path / "draw")
    fid, rid = _make_pipe_cross_the_unnamed_room(run)
    before = {p.name: p.read_bytes() for p in run.iterdir() if p.is_file()}
    res = J._questions(spec_for(unmarked, tmp_path / "cross", stage="crossing", from_run=str(run)), tmp_path / "cross")
    assert res["status"] == "questions" and res["stage"] == "crossing"
    doc = json.loads((tmp_path / "cross" / "questions.json").read_text())
    assert doc["stage"] == "crossing" and [s["region"] for c in doc["cards"] for s in c["subjects"]] == [rid]
    assert (tmp_path / "cross" / doc["cards"][0]["image"]).exists()
    assert {p.name: p.read_bytes() for p in run.iterdir() if p.is_file()} == before          # the draw run is as it was


def test_crossing_asks_the_picture_task_first_and_a_confident_answer_removes_the_card(unmarked, tmp_path, monkeypatch):
    run = _draw_run(unmarked, tmp_path / "draw")
    _make_pipe_cross_the_unnamed_room(run)
    calls = []

    def provider(task, prompt, request):
        calls.append(task)
        return {"contract": "1.0", "task": task, "request_id": request["request_id"],
                "items": [{"ref": it["id"], "decision": "ward", "confidence": 0.95, "why": "test"} for it in request["items"]]}
    import medgas_architect.api as api
    monkeypatch.setattr(api, "_provider", lambda agent: (provider, None))
    res = J._questions(spec_for(unmarked, tmp_path / "cross", stage="crossing", from_run=str(run), agent="anthropic"), tmp_path / "cross")
    assert "region_kind" in calls and res["status"] == "none" and res["agent"]["used"] is True and res["agent"]["calls"] >= 1
    n = len(calls)
    again = J._questions(spec_for(unmarked, tmp_path / "cross", stage="crossing", from_run=str(run), agent="anthropic"), tmp_path / "cross")
    assert len(calls) == n and again["status"] == "none"                          # replayed from the saved answers


def test_reading_and_crossing_questions_never_overwrite_each_other(unmarked, tmp_path):
    run = _draw_run(unmarked, tmp_path / "draw")
    _make_pipe_cross_the_unnamed_room(run)
    J._questions(spec_for(unmarked, tmp_path / "r"), tmp_path / "r")
    J._questions(spec_for(unmarked, tmp_path / "c", stage="crossing", from_run=str(run)), tmp_path / "c")
    assert json.loads((tmp_path / "r" / "questions.json").read_text())["stage"] == "reading"
    assert json.loads((tmp_path / "c" / "questions.json").read_text())["stage"] == "crossing"


def test_an_unknown_stage_is_refused(unmarked, tmp_path):
    with pytest.raises(ValueError):
        J._questions(spec_for(unmarked, tmp_path / "q", stage="later"), tmp_path / "q")


def test_the_job_through_the_installed_bundle_stamps_the_stage(unmarked, installed, tmp_path):
    spec = spec_for(unmarked, tmp_path / "q", bundle_dir=str(installed), app_version="t", run_id="r1")
    (tmp_path / "spec.json").write_text(json.dumps(spec))
    p = subprocess.run([sys.executable, str(RUNNER / "job.py"), str(tmp_path / "spec.json")], capture_output=True, text=True, timeout=600)
    line = [x for x in p.stdout.splitlines() if x.startswith("MEDGAS-RESULT ")][-1]
    res = json.loads(line[len("MEDGAS-RESULT "):])
    assert res["status"] == "questions" and res["stage"] == "reading" and res["kind"] == "questions" and res["stamp"]["stage"] == "0b questions"
    assert res["stamp"]["bundle"] == "medgas-architect " + (ENGINE / "VERSION").read_text().strip()
    assert (tmp_path / "q" / "job-result.json").exists()


# ---- answers reach the draw -----------------------------------------------------------------------------------------
def test_draw_passes_answers_file(tmp_path, monkeypatch):
    import medgas_architect.api as api
    seen = {}
    def fake(drawing, out, *, unit, hospital_beds=None, agent="none", project=None, cache_dir=None, rules_file=None, answers_file=None, mode="auto"):
        seen.update(answers_file=answers_file, mode=mode)
        return {"status": "done"}
    monkeypatch.setattr(api, "run_job", fake)
    J._draw({"drawing": "x.dxf", "unit": "m", "answers": "/a/answers.json"}, tmp_path)
    assert seen["answers_file"] == "/a/answers.json" and seen["mode"] == "auto"
    J._draw({"drawing": "x.dxf", "unit": "m"}, tmp_path)
    assert seen["answers_file"] is None


# ---- the mode: marked or not --------------------------------------------------------------------------------------
def test_unmarked_drawing_uses_auto_mode(unmarked, tmp_path):
    res = J._draw({"drawing": str(unmarked), "unit": "m", "agent": "none"}, tmp_path / "d")
    assert res["mode"] == "auto-planned" and json.loads((tmp_path / "d" / "job-result.json").read_text())["mode"] == "auto-planned"


def test_marked_drawing_uses_equipment_mode(tmp_path):
    res = J._draw({"drawing": str(SAMPLE), "unit": "m", "agent": "none"}, tmp_path / "d")
    assert res["mode"] == "equipment" and res["status"] == "done"


def test_the_check_of_an_unmarked_drawing_reads_only_and_is_ready(unmarked, tmp_path):
    res = C.run_check({"drawing": str(unmarked), "unit": "m", "beds": None}, tmp_path)
    assert res["status"] == "checked" and res["check"]["mode"] == "auto-planned"
    assert res["check"]["ready"] is True and not [i for i in res["check"]["items"] if i["level"] == "fix"]
    assert res["check"]["counts"]["units"] > 0 and not (tmp_path / "network.json").exists() and not list(tmp_path.glob("*.dxf"))


def test_the_check_of_a_marked_drawing_is_unchanged(tmp_path):
    res = C.run_check({"drawing": str(SAMPLE), "unit": "m", "beds": None}, tmp_path)
    assert res["check"]["mode"] == "equipment" and res["check"]["counts"]["units"] == 8
    assert (tmp_path / "equipment.json").exists()


def test_bundle_list_orders_versions_numerically(tmp_path):
    for v in ("3.3", "10.0", "9.0", "4.0", "3.10"):
        d = tmp_path / "medgas-architect" / v
        d.mkdir(parents=True)
        (d / "bundle.json").write_text(json.dumps({"name": "medgas-architect", "version": v}))
    assert [b["version"] for b in B.listing(tmp_path)["bundles"]] == ["3.3", "3.10", "4.0", "9.0", "10.0"]


# ---- fix round 1 ----------------------------------------------------------------------------------------------------
def test_draw_runs_on_an_installed_pre_4_0_bundle(tmp_path):
    """3.3's run_job has neither answers_file nor mode: the draw must still run on it (projects on older engines keep working)."""
    z = REPO / "bundles" / "medgas-architect-v3.3.zip"
    res = B.install(z, tmp_path / "installed")
    assert res["ok"], res
    spec = {"kind": "draw", "bundle_dir": str(tmp_path / "installed" / "medgas-architect" / "3.3"), "drawing": str(SAMPLE), "out": str(tmp_path / "d"),
            "unit": "m", "beds": None, "agent": "none", "answers": str(tmp_path / "a.json"), "app_version": "t", "run_id": "r"}
    (tmp_path / "spec.json").write_text(json.dumps(spec))
    p = subprocess.run([sys.executable, str(RUNNER / "job.py"), str(tmp_path / "spec.json")], capture_output=True, text=True, timeout=900)
    line = [x for x in p.stdout.splitlines() if x.startswith("MEDGAS-RESULT ")][-1]
    out = json.loads(line[len("MEDGAS-RESULT "):])
    assert out["status"] == "done", out.get("message")


def test_a_draw_replays_the_agent_replies_of_the_reading_run(unmarked, tmp_path, monkeypatch):
    import medgas_architect.api as api
    calls = []

    def provider(task, prompt, request):
        calls.append(task)
        return {"contract": "1.0", "task": task, "request_id": request["request_id"],
                "items": [{"ref": it["id"], "decision": "ward", "confidence": 0.95, "why": "test"} for it in request["items"]]}
    monkeypatch.setattr(api, "_provider", lambda agent: (provider, None))
    J._questions(spec_for(unmarked, tmp_path / "r", agent="anthropic"), tmp_path / "r")
    assert "region_kind" in calls
    saved = (tmp_path / "r" / "agent-decisions.json").read_bytes()
    n = len(calls)
    res = J._draw({"drawing": str(unmarked), "unit": "m", "agent": "anthropic", "decisions_from": str(tmp_path / "r")}, tmp_path / "d")
    assert res["status"] == "done" and len(calls) == n                                  # nothing asked twice
    assert (tmp_path / "r" / "agent-decisions.json").read_bytes() == saved             # the source run is as it was
    assert (tmp_path / "d" / "agent-decisions.json").exists()


# ---- final review I1: a marked drawing gets no reading card (its marks answer them) -----------------------------------
def test_the_reading_job_on_a_marked_drawing_gives_no_card(tmp_path):
    res = J._questions(spec_for(SAMPLE, tmp_path / "q"), tmp_path / "q")
    assert res["status"] == "none" and res["cards"] == 0
    assert "marked" in res["message"]
    assert json.loads((tmp_path / "q" / "questions.json").read_text())["cards"] == []


# ---- final review I2: answers that no longer match the drawing are listed on the questions result -------------------
def test_the_reading_job_lists_an_answer_that_no_longer_matches_the_drawing(unmarked, tmp_path):
    from medgas_architect.understand.engine import load_state
    J._questions(spec_for(unmarked, tmp_path / "q0"), tmp_path / "q0")
    doc = json.loads((tmp_path / "q0" / "questions.json").read_text())
    card = next(c for c in doc["cards"] if any(s.get("signature") for s in c["subjects"]))
    s = next(s for s in card["subjects"] if s.get("signature"))
    sig = dict(s["signature"], centroid_m=[s["signature"]["centroid_m"][0] + 3.0, s["signature"]["centroid_m"][1]])
    ans = tmp_path / "answers.json"
    ans.write_text(json.dumps({"format": "medgas-answers/1.0", "regions": [{"floor": s["floor"], "region": s["region"], "signature": sig, "kind": "ward", "by": "engineer"}]}))
    res = J._questions(spec_for(unmarked, tmp_path / "q1", answers=str(ans)), tmp_path / "q1")
    orph = [x for x in res["for_engineer"] if x["code"] == "I-ORPHAN"]
    assert len(orph) == 1 and orph[0]["where_m"] == sig["centroid_m"] and "no longer match" in res["message"]
