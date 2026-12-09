"""Acceptance tests for the MedGas 2 runner flow (check, reading questions, draw
with answers, crossing questions). Black-box: they only use job.py and the files
it writes."""
import json
import re
from pathlib import Path

import pytest

from conftest import write_answers

NORM = lambda s: re.sub(r"[\W_]+", "", s or "").lower()


# ---------------------------------------------------------------- check
@pytest.mark.parametrize("key,unit", [("mm", "mm"), ("m_arabic_bed", "m"), ("m_twin", "m")])
def test_check_unmarked_drawing_is_ready_and_auto_planned(run, dxf, key, unit):
    r = run("check", dxf[key], unit)
    assert r.result and r.result["check"]["ready"] is True
    assert r.result["check"]["mode"] == "auto-planned"
    assert (r.out / "job-result.json").exists()
    assert json.loads((r.out / "job-result.json").read_text())["check"]["mode"] == "auto-planned"


def test_check_marked_drawing_reports_equipment_mode(run, dxf):
    r = run("check", dxf["marked"], "mm")
    assert r.result["check"]["mode"] == "equipment"


def test_check_unreadable_file_is_not_ready_and_does_not_crash(run, tmp_path):
    bad = tmp_path / "broken.dxf"
    bad.write_bytes(b"this is not a drawing \x00\x01\x02")
    r = run("check", bad, "mm")
    assert r.result is not None, r.proc.stderr[-500:]
    assert "Traceback" not in r.proc.stderr
    assert (r.result.get("check") or {}).get("ready") is not True


# ---------------------------------------------------------------- questions: reading
def _cards(out):
    q = json.loads((out / "questions.json").read_text())
    return q, q["cards"]


def test_reading_questions_structure(run, dxf):
    r = run("questions", dxf["mm"], "mm", stage="reading")
    assert r.result["status"] == "questions"
    q, cards = _cards(r.out)
    assert q["format"] == "medgas-questions/1.0" and q["stage"] == "reading"
    s = q["summary"]
    assert s["cards"] == len(cards) == r.result["cards"]
    assert sum(s["by_kind"].values()) == len(cards)
    assert s["without_suggestion"] == len(cards)  # no key => no suggestions
    for c in cards:
        assert (r.out / c["image"]).is_file() and (r.out / c["image"]).stat().st_size > 100
        assert (r.out / c["image"]).read_bytes()[:4] == b"\x89PNG"
        assert not c.get("suggestion")
    assert len({c["id"] for c in cards}) == len(cards)
    assert len(list((r.out / "questions").glob("*.png"))) == len(cards)


def test_reading_questions_unnamed_rooms_one_card_per_floor(run, dxf):
    r = run("questions", dxf["mm"], "mm", stage="reading")
    _, cards = _cards(r.out)
    unnamed = [c for c in cards if c["kind"] == "room_kind_unnamed"]
    floors = [c["floor"] for c in unnamed]
    assert len(floors) == len(set(floors)) == 2  # two floors drawn side by side
    # every unnamed subject carries what an answer needs
    for c in unnamed:
        for s in c["subjects"]:
            assert s["floor"] == c["floor"] and s["region"] and s["signature"]


def test_reading_questions_symbol_family_card_lists_custom_block(run, dxf):
    r = run("questions", dxf["mm"], "mm", stage="reading")
    _, cards = _cards(r.out)
    sym = [c for c in cards if c["kind"] == "symbol_role"]
    assert len(sym) == 1
    assert sym[0]["subjects"][0]["family"] == "PT_BED_01"


def test_reading_questions_label_cards_one_per_normalised_label(run, dxf):
    """Label variants (case / spaces / punctuation) must be ONE card."""
    r = run("questions", dxf["mm"], "mm", stage="reading")
    _, cards = _cards(r.out)
    labels = [s.get("label") for c in cards if c["kind"] not in ("symbol_role", "room_kind_unnamed")
              for s in c["subjects"]]
    norm = [NORM(l) for l in labels]
    assert len(norm) == len(set(norm)), labels


def test_reading_questions_none_when_nothing_changes_the_result(run, dxf):
    """The Arabic bed block is a known patient bed, so no symbol question is
    asked. Amended by controller ruling (task B1 review, round 1, M1): the plan
    holds unnamed bed rooms and a name no vocabulary reads, and those positions
    change the result (see test_answer_region_department_settles_unnamed_room_positions),
    so unnamed-room and label cards are asked, as on the upright drawing."""
    r = run("questions", dxf["m_arabic_bed"], "m", stage="reading")
    assert r.result["status"] == "questions"
    q, cards = _cards(r.out)
    kinds = {c["kind"] for c in cards}
    assert "symbol_role" not in kinds
    assert "room_kind_unnamed" in kinds and "room_kind_label" in kinds
    assert q["summary"]["cards"] == len(cards)


def test_reading_questions_same_for_metres_and_millimetres(run, dxf):
    a = run("questions", dxf["mm"], "mm", stage="reading")
    b = run("questions", dxf["m_twin"], "m", stage="reading")
    assert a.result["summary"]["by_kind"] == b.result["summary"]["by_kind"]


@pytest.mark.parametrize("key,unit", [("mm_rot27", "mm"), ("m_rot30_arabic", "m")])
def test_reading_questions_unaffected_by_drawing_rotation(run, dxf, key, unit):
    """The same hospital drawn at an angle must raise the same questions."""
    base = run("questions", dxf["mm"], "mm", stage="reading")
    rot = run("questions", dxf[key], unit, stage="reading")
    assert rot.result["summary"]["by_kind"] == base.result["summary"]["by_kind"]


@pytest.mark.parametrize("key,unit", [("mm_rot27", "mm")])
def test_draw_routes_every_position_when_drawing_is_rotated(run, dxf, key, unit):
    base = run("draw", dxf["mm"], "mm")
    rot = run("draw", dxf[key], unit)
    assert rot.result["outlets"]["routed"] == rot.result["outlets"]["marked"]
    assert rot.result["outlets"]["marked"] == base.result["outlets"]["marked"]


# ---------------------------------------------------------------- draw with answers
def _outlets(r):
    assert r.result["status"] == "done", r.result
    return r.result["outlets"]["marked"]


def test_draw_unmarked_reports_auto_planned_and_files(run, dxf):
    r = run("draw", dxf["mm"], "mm")
    assert r.result["mode"] == "auto-planned"
    for f in ("network.json", "calculation.json", "understanding.json"):
        assert (r.out / f).is_file()
    assert Path(r.result["files"]["dxf"]).is_file()
    assert Path(r.result["files"]["xlsx"]).is_file()


def test_draw_marked_drawing_uses_the_engineers_marks(run, dxf):
    r = run("draw", dxf["marked"], "mm")
    assert r.result["mode"] == "equipment"
    assert r.result["status"] == "done"
    assert r.result["outlets"]["marked"] == 102 and r.result["outlets"]["routed"] == 102


def test_answer_label_prohibited_removes_positions(run, dxf, tmp_path):
    base = _outlets(run("draw", dxf["mm"], "mm"))
    a = write_answers(tmp_path / "a.json", labels={"ICU": "prohibited"})
    ans = run("draw", dxf["mm"], "mm", answers=a)
    assert _outlets(ans) < base


def test_answer_label_non_clinical_removes_positions(run, dxf, tmp_path):
    base = _outlets(run("draw", dxf["mm"], "mm"))
    a = write_answers(tmp_path / "a.json", labels={"Ward 1": "non_clinical"})
    assert _outlets(run("draw", dxf["mm"], "mm", answers=a)) < base


def test_answer_label_written_two_ways_hits_every_spelling(run, dxf, tmp_path):
    """The drawing writes the room as 'ICU' and 'icu.'; one answer covers both
    spellings, and a differently spelled answer key does the same."""
    base = _outlets(run("draw", dxf["mm"], "mm"))
    a1 = write_answers(tmp_path / "a1.json", labels={"ICU": "prohibited"})
    a2 = write_answers(tmp_path / "a2.json", labels={"icu": "prohibited"})
    n1 = _outlets(run("draw", dxf["mm"], "mm", answers=a1))
    n2 = _outlets(run("draw", dxf["mm"], "mm", answers=a2))
    icu_positions = 3 + 3 + 2  # ICU ground, ICU first, 'icu.' ground
    assert base - n1 == icu_positions
    assert n1 == n2


def test_answer_region_department_settles_unnamed_room_positions(run, dxf, tmp_path):
    base = _outlets(run("draw", dxf["mm"], "mm"))
    q = run("questions", dxf["mm"], "mm", stage="reading")
    _, cards = _cards(q.out)
    regions = [dict(floor=s["floor"], region=s["region"], signature=s["signature"],
                    kind="ward", by="engineer")
               for c in cards if c["kind"] == "room_kind_unnamed" for s in c["subjects"]]
    a = write_answers(tmp_path / "a.json", regions=regions)
    ans = run("draw", dxf["mm"], "mm", answers=a)
    assert _outlets(ans) == base + 8  # 4 unnamed rooms x 2 beds
    und = json.loads((ans.out / "understanding.json").read_text())
    assert und["answers"]["applied"] == 4 and und["answers"]["orphans"] == []


def test_answers_change_engineering_files(run, dxf, tmp_path):
    base = run("draw", dxf["mm"], "mm")
    a = write_answers(tmp_path / "a.json", labels={"ICU": "prohibited"})
    ans = run("draw", dxf["mm"], "mm", answers=a)
    assert (base.out / "calculation.json").read_bytes() != (ans.out / "calculation.json").read_bytes()
    assert (base.out / "network.json").read_bytes() != (ans.out / "network.json").read_bytes()


def test_stale_answers_for_an_earlier_revision_are_reported_not_applied(run, dxf, tmp_path):
    q = run("questions", dxf["mm"], "mm", stage="reading")
    _, cards = _cards(q.out)
    regions = [dict(floor=s["floor"], region=s["region"], signature=s["signature"],
                    kind="ward", by="engineer")
               for c in cards if c["kind"] == "room_kind_unnamed" for s in c["subjects"]]
    a = write_answers(tmp_path / "a.json", regions=regions)
    base_rev = _outlets(run("draw", dxf["mm_revised"], "mm"))
    r = run("draw", dxf["mm_revised"], "mm", answers=a)
    assert r.result["status"] == "done"
    und = json.loads((r.out / "understanding.json").read_text())
    orphans = und["answers"]["orphans"]
    assert len(orphans) >= 1, und["answers"]  # the room that now has a name
    assert und["answers"]["applied"] == len(regions) - len(orphans)
    # orphaned answers add nothing; the applied ones do
    assert _outlets(r) == base_rev + 2 * und["answers"]["applied"]


def test_empty_answers_content_is_a_no_op(run, dxf, tmp_path):
    base = run("draw", dxf["mm"], "mm")
    a = write_answers(tmp_path / "a.json")  # format line only
    ans = run("draw", dxf["mm"], "mm", answers=a)
    assert ans.result["status"] == "done"
    assert (base.out / "network.json").read_bytes() == (ans.out / "network.json").read_bytes()
    assert (base.out / "calculation.json").read_bytes() == (ans.out / "calculation.json").read_bytes()


@pytest.mark.parametrize("content", ["", "{", "[]", '{"format": "something-else/9"}', "null"])
def test_invalid_answers_file_gives_an_error_result_not_a_crash(run, dxf, tmp_path, content):
    bad = tmp_path / "bad.json"
    bad.write_text(content)
    r = run("draw", dxf["mm"], "mm", answers=str(bad))
    assert r.result is not None, (r.proc.stdout[-300:], r.proc.stderr[-600:])
    assert "Traceback" not in r.proc.stderr
    assert r.result["status"] in ("error", "failed", "stopped")
    assert r.result.get("message")


def test_missing_answers_file_gives_an_error_result(run, dxf, tmp_path):
    r = run("draw", dxf["mm"], "mm", answers=str(tmp_path / "nope.json"))
    assert r.result is not None and r.result["status"] in ("error", "failed", "stopped")
    assert "Traceback" not in r.proc.stderr


def test_same_drawing_and_answers_give_identical_engineering_results(run, dxf, tmp_path):
    a = write_answers(tmp_path / "a.json", labels={"Ward 1": "non_clinical"})
    r1 = run("draw", dxf["mm"], "mm", answers=a)
    r2 = run("draw", dxf["mm"], "mm", answers=a)
    for f in ("network.json", "calculation.json"):
        assert (r1.out / f).read_bytes() == (r2.out / f).read_bytes(), f


# ---------------------------------------------------------------- crossing
def test_crossing_questions_follow_a_draw_run(run, dxf):
    d = run("draw", dxf["mm"], "mm")
    assert d.result["status"] == "done"
    c = run("questions", dxf["mm"], "mm", stage="crossing", from_run=str(d.out))
    assert c.result["status"] in ("questions", "none")
    q = json.loads((c.out / "questions.json").read_text())
    assert q["format"] == "medgas-questions/1.0" and q["stage"] == "crossing"
    floors = [x["floor"] for x in q["cards"]]
    assert len(floors) == len(set(floors))
    assert q["summary"]["cards"] == len(q["cards"])
    for x in q["cards"]:
        assert (c.out / x["image"]).is_file()
