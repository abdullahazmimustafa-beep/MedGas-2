"""Engine 5.0: a synthetic two-floor hospital through the command line, with answers; determinism in two processes."""
import hashlib
import json
import os
import subprocess
import sys

import ezdxf
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ENGINE = os.path.dirname(HERE)
sys.path.insert(0, ENGINE); sys.path.insert(0, HERE)
from synthetic_e5 import make_e5                                  # noqa: E402
from medgas_architect import legend_mode as LM                    # noqa: E402

FLOORS = [
    {"title": "FIRST FLOOR PLAN", "corridor_label": "CORRIDOR",
     "bottom": [{"label": "WARD 1", "beds": 2}, {"label": "WARD 2", "beds": 2}, {"label": "STORE"}, {"label": "DELIVERY ROOM", "beds": 1}],
     "top": [{"label": "ICU", "beds": 2}, {"label": "X-RAY"}, {"label": "RECOVERY", "beds": 2}, {"label": "NURSE STATION"}]},
    {"title": "SECOND FLOOR PLAN", "corridor_label": None,
     "bottom": [{"label": "OPERATING ROOM 1", "w": 8.0}, {"label": "ANAESTHETIC ROOM"}, {"label": "ENDOSCOPY"}, {"label": "WC"}],
     "top": [{"label": "NICU", "beds": 3, "w": 8.0}, {"label": "PLASTER ROOM"}, {"label": "WARD 5", "beds": 1}, {"label": "OFFICE"}]},
]
BHU5 = "Anesthetic room BHU 5 GASES"


@pytest.fixture(scope="module")
def hospital(tmp_path_factory):
    d = tmp_path_factory.mktemp("e5")
    p = str(d / "hospital.dxf")
    make_e5(p, FLOORS)
    project = {"programme": {"approved": True, "source": "synthetic test"}}
    (d / "project.json").write_text(json.dumps(project))
    ans = LM.settle_recommended(p, d / "q", unit="m", project=project)
    ans.pop("_recommended")
    ans["room_blocks"]["anaesthetic_room"] = BHU5              # two legend blocks serve it: the engineer chooses
    ans = LM_resettle(p, d, ans, project)
    (d / "answers.json").write_text(json.dumps({"format": "medgas-answers/1.0", "legend": ans}))
    return d, p


def LM_resettle(p, d, ans, project):
    """After the engineer's choice, the questions it opens (places, valve boxes) are answered as suggested."""
    from medgas_architect.plan import proposals as PR
    from medgas_architect.understand.engine import load_state
    state = load_state(d / "q")
    rec = LM._recognise(p, state["f"])
    model = json.loads((d / "q" / "understanding.json").read_text())
    for _ in range(6):
        R = PR.propose(state, rec, ans, frames=model.get("frames"), pendant_rule=LM._pendant_rule(project))
        more = PR.recommended(R["cards"], ans)
        if more == ans:
            break
        ans = more
    return ans


def cli(d, p, out, seed):
    env = dict(os.environ, PYTHONHASHSEED=str(seed), PYTHONPATH=ENGINE)
    r = subprocess.run([sys.executable, "-m", "medgas_architect.pipeline", p, str(d / out), "--unit", "m", "--legend", "--no-maps",
                        "--project", str(d / "project.json"), "--answers", str(d / "answers.json")], capture_output=True, text=True, env=env, cwd=ENGINE)
    assert r.returncode == 0, r.stderr[-2000:]
    return r.stdout


def drawing_content(path):
    doc = ezdxf.readfile(str(path))
    rows = []
    for e in doc.modelspace():
        t = e.dxftype()
        key = [t, e.dxf.layer]
        if t == "LINE":
            key += [round(v, 4) for v in (e.dxf.start.x, e.dxf.start.y, e.dxf.end.x, e.dxf.end.y)]
        elif t == "INSERT":
            key += [e.dxf.name, round(e.dxf.insert.x, 4), round(e.dxf.insert.y, 4), round(e.dxf.rotation, 3)]
        elif t in ("TEXT", "MTEXT"):
            key += [e.dxf.insert.x.__round__(4), e.dxf.insert.y.__round__(4), e.dxf.text if t == "TEXT" else e.text]
        elif t in ("CIRCLE", "POINT"):
            c = e.dxf.center if t == "CIRCLE" else e.dxf.location
            key += [round(c.x, 4), round(c.y, 4)]
        rows.append(json.dumps(key, ensure_ascii=False))
    return hashlib.sha256("\n".join(sorted(rows)).encode()).hexdigest(), len(rows)


@pytest.fixture(scope="module")
def runs(hospital):
    d, p = hospital
    return d, cli(d, p, "run1", 1), cli(d, p, "run2", 2)


def _assert_pending_checks(d):
    # The benchmark connects all outlets. Treatment still needs three flow
    # formulas, and AGSS isolation has no supporting valve in two boxes.
    result = json.loads((d / "legend-result.json").read_text())
    comp = result["completeness"]
    assert result["status"] == comp["status"] == "INCOMPLETE", result["headline"]
    assert comp["complete"] == comp["units"] == 18
    assert result["violations"]["valid_routes"] == "18 of 18"
    fixes = [item for item in comp["other_items"] if item["level"] == "fix"]
    assert {item["gas"] for item in fixes if item["code"] == "I-PRESSURE"} == {"CO2", "N2O", "SA7"}
    gaps = [item for item in fixes if item["code"].startswith("P-AVSUGAS-")]
    assert len(gaps) == 2 and all("AGSS" in item["message"] for item in gaps)


def test_the_run_says_complete_or_incomplete_first_and_serves_six_room_kinds(runs):
    d, out1, _ = runs
    assert out1.splitlines()[0].startswith("INCOMPLETE")
    res = json.loads((d / "run1" / "legend-result.json").read_text())
    plan = json.loads((d / "run1" / "plan.json").read_text())
    units = plan["legend"]["units"]
    kinds = {u["room_kind"] for u in units}
    assert len(kinds) >= 6 and {"ward", "critical", "theatre", "nicu", "endoscopy", "plaster"} <= kinds
    assert {u["floor_name"] for u in units} == {"FIRST FLOOR PLAN", "SECOND FLOOR PLAN"}
    _assert_pending_checks(d / "run1")
    assert res["completeness"]["route_levels"] is None  # legacy recovery mode keeps its strict routing protocol
    assert res["completeness"]["units"] == len(units) == res["completeness"]["complete"]
    ot = [u for u in units if u["room_kind"] == "theatre"]
    assert ot and all(u["services"] and "engineer rule" in u["services_basis"] for u in ot)      # the legend states none for the pendant
    assert all((d / "run1" / n).exists() for n in ("questions.json", "legend-stage.json", "hospital-MGA.dxf", "hospital-MGA.xlsx"))
    calc = json.loads((d / "run1" / "calculation.json").read_text())
    assert {"O2", "MA4", "VAC", "N2O", "AGSS", "SA7", "CO2"} <= set(calc["gases"])


def test_two_processes_with_different_hash_seeds_give_identical_results(runs):
    d, _, _ = runs
    for name in ("network.json", "calculation.json", "questions.json", "plan.json"):
        a = (d / "run1" / name).read_text().replace(str(d / "run1"), "RUN")
        b = (d / "run2" / name).read_text().replace(str(d / "run2"), "RUN")
        assert a == b, name
    la, lb = (json.loads((d / r / "legend-result.json").read_text()) for r in ("run1", "run2"))
    assert la["completeness"] == lb["completeness"] and la["export"] == lb["export"]
    assert drawing_content(d / "run1" / "hospital-MGA.dxf") == drawing_content(d / "run2" / "hospital-MGA.dxf")


def test_the_application_entry_point_runs_the_legend_mode(hospital):
    from medgas_architect.api import run_job
    d, p = hospital
    res = run_job(p, d / "job0", unit="m", mode="legend")
    assert res["status"] == "stopped" and res["message"].startswith("INCOMPLETE") and res["legend"]["open_questions"] >= 2
    assert os.path.exists(res["legend"]["questions"])
    res = run_job(p, d / "job1", unit="m", mode="legend", answers_file=d / "answers.json", project={"programme": {"approved": True}})
    assert res["status"] == "done" and res["message"].startswith("INCOMPLETE") and res["legend"]["status"] == "INCOMPLETE"
    _assert_pending_checks(d / "job1")
    assert res["outlets"]["routed"] == res["outlets"]["marked"] == 18
