"""Acceptance test on the reviewer's organised drawing (organised_fixture.py, expected.py: his, not derived from the
bundle). The bundle's sections, flows, design lengths, used diameters, drops and path totals must equal the values he
computed with direct engine calls. Same comparison as his compare.py."""
import pytest

import expected as X
import organised_fixture as F
from medgas_takeoff import api, calc, reader


def run(tmp_path, variant=None, extra=None):
    path = str(tmp_path / ("organised_%s.dxf" % (variant or "base")))
    F.build(path, variant)
    ans = F.answers(variant)
    ans.update(extra or {})
    model, nets = api.read_drawing(path, F.UNIT_M, answers=ans)
    return model, nets, calc.calculate(model, nets, ans)


def mismatches(variant, nets, res, paths=True):
    out = []
    for gas in F.GASES:
        e = X.expected(gas, variant)
        rows = res["gases"][gas]["rows"]
        nodes = nets[gas]["nodes"]
        xy = lambda nid: tuple(round(c * F.UNIT_M, 3) for c in nodes[nid]["xy"])
        got = {(xy(r["from_node"]), xy(r["to_node"])): r for r in rows}
        want = {(tuple(round(c, 3) for c in r["from"]), tuple(round(c, 3) for c in r["to"])): r for r in e["rows"]}
        if set(got) != set(want):
            out.append((gas, "section sets differ", sorted(set(got) ^ set(want))))
        for k in sorted(set(got) & set(want)):
            g, w = got[k], want[k]
            if abs(g["drawn_m"] - w["drawn_m"]) > 0.011 or g["floors_crossed"] != w["floors"] or g["flow_lpm"] is None \
                    or abs(g["flow_lpm"] - w["flow_lpm"]) > 0.01 or g["design_m"] != w["design_m"] or g["used_mm"] != w["mm"] \
                    or g["size_source"] != "written" or (g["drop"] is None) != (w["drop"] is None) \
                    or (g["drop"] is not None and abs(g["drop"] - w["drop"]) > 1e-4):
                out.append((gas, k, g["drawn_m"], g["flow_lpm"], g["design_m"], g["used_mm"], g["drop"], w))
        term_xy = {t["unit"]: xy(t["node"]) for t in nets[gas]["terminals"]}
        gp = {term_xy[t["demand"]]: t for t in res["gases"][gas]["terminals"]}
        for p in (e["paths"] if paths else []):
            t = gp.get(tuple(round(c, 3) for c in p["terminal"]))
            if t is None or abs(t["total"] - p["total"]) > 1e-3 or abs(t["length_m"] - p["length_m"]) > 0.05 \
                    or t["verdict"] != ("within limit" if p["within"] else "over limit"):
                out.append((gas, "path", p, t and (t["total"], t["length_m"], t["verdict"])))
        if abs(res["gases"][gas]["source_flow_lpm"] - e["source_flow"]) > 0.01:
            out.append((gas, "source flow", res["gases"][gas]["source_flow_lpm"], e["source_flow"]))
    return out


def test_clean_organised_drawing_has_zero_mismatches(tmp_path):
    model, nets, res = run(tmp_path)
    assert mismatches(None, nets, res) == []
    assert res["status"] == "COMPLETE" and res["questions"] == []
    assert sum(len(X.expected(g)["rows"]) for g in F.GASES) == sum(len(res["gases"][g]["rows"]) for g in F.GASES)


def test_f4_same_diameter_on_two_layers_gives_the_same_sections_and_drops(tmp_path):
    # O2 and VAC ground headers split over two layers of the SAME diameter: identical to one layer
    _, nets_a, res_a = run(tmp_path / "a" if (tmp_path / "a").mkdir() is None else tmp_path)
    _, nets_b, res_b = run(tmp_path / "b" if (tmp_path / "b").mkdir() is None else tmp_path, "split_same_dia")
    for gas in ("O2", "VAC"):
        key = lambda nets, r: (tuple(nets[gas]["nodes"][r["from_node"]]["xy"]), tuple(nets[gas]["nodes"][r["to_node"]]["xy"]))
        a = {key(nets_a, r): (r["drawn_m"], r["design_m"], r["flow_lpm"], r["used_mm"], r["drop"]) for r in res_a["gases"][gas]["rows"]}
        b = {key(nets_b, r): (r["drawn_m"], r["design_m"], r["flow_lpm"], r["used_mm"], r["drop"]) for r in res_b["gases"][gas]["rows"]}
        assert a == b
        assert [t["total"] for t in res_a["gases"][gas]["terminals"]] == [t["total"] for t in res_b["gases"][gas]["terminals"]]
    assert mismatches("split_same_dia", nets_b, res_b) == []


def test_f3_unanswered_diameter_conflict_is_incomplete_and_not_judged(tmp_path):
    # a size text says O2 28 mm on the ground O2 header between the tees, whose layer says 35 mm
    model, nets, res = run(tmp_path, "text_contradicts")
    rows = res["gases"]["O2"]["rows"]
    bad = [r for r in rows if r["label_state"] == "conflict"]
    assert len(bad) == 1
    r = bad[0]
    # the conflicting diameters are used for nothing: the section keeps its computed (estimated) size, not raised
    assert (r["written_mm"], r["size_source"]) == (None, "estimated")
    assert r["used_mm"] == r["computed_mm"] and "estimated_basis" not in r
    assert any(q["kind"] == "diameter_conflict" and q["row"] == r["id"] for q in res["questions"])
    assert res["status"] == "INCOMPLETE"
    through = [t for t in res["gases"]["O2"]["terminals"] if r["id"] in t["rows"]]
    assert through and all(t["verdict"] == "not judged" for t in through)
    assert all(any("diameter" in w for w in t["not_judged_because"]) for t in through)
    # paths that do not pass it are still judged
    assert all(t["verdict"] != "not judged" for t in res["gases"]["O2"]["terminals"] if r["id"] not in t["rows"])


def test_f1_outlet_beyond_touch_is_a_question_and_blocks_the_verdicts(tmp_path):
    # one bed-head unit stands 0.35 m beyond its three pipe ends (TOUCH_M is 0.30 m)
    model, nets, res = run(tmp_path, "outlet_035")
    ask = [q for q in res["questions"] if q["kind"] == "attach"]
    assert len(ask) == 1 and sorted(ask[0]["gases"]) == sorted(F.GASES) and ask[0]["gap_m"] == pytest.approx(0.35, abs=0.005)
    assert res["status"] == "INCOMPLETE"
    for gas in F.GASES:
        assert all(t["verdict"] == "not judged" for t in res["gases"][gas]["terminals"]), gas
        assert any("near a pipe end" in w for w in res["gases"][gas]["not_judged_because"]), gas
    # answered "attach": the unit joins every gas and the drawing matches the reviewer's values
    model2, nets2, res2 = run(tmp_path / "x" if (tmp_path / "x").mkdir() is None else tmp_path, "outlet_035",
                              {"attach": {ask[0]["symbol"]: True}})
    assert mismatches("outlet_035", nets2, res2) == []
    assert res2["gases"]["VAC"]["source_flow_lpm"] == X.expected("VAC", "outlet_035")["source_flow"]
    # an attachment the engineer answered beyond TOUCH_M is listed per unit
    assert any(n["kind"] == "attached_by_answer" and n["gap_m"] == pytest.approx(0.35, abs=0.005) for n in res2["notes"])


def test_f1_attachment_beyond_drafting_tolerance_gets_a_note(tmp_path):
    model, nets, res = run(tmp_path, "outlet_030")
    assert mismatches("outlet_030", nets, res) == []
    # coordinator decision 2026-12-10: ONE aggregated item per gas and floor for attachments between drafting tolerance
    # and TOUCH_M. Ground floor: the six units of each gas (the reviewer draws units 0.10 m off; one at 0.30 m); the
    # plant 0.20 m off the source run is not a unit and is not counted (review 3, item 3); first floor: six at 0.10 m.
    notes = [n for n in res["notes"] if n["kind"] == "attached_beyond_drafting"]
    assert len(notes) == len(F.GASES) * 2
    ground = {n["gas"]: n for n in notes if n["floor"] == "GROUND FLOOR PLAN"}
    assert sorted(ground) == sorted(F.GASES)
    assert all(n["count"] == 6 and n["largest_m"] == pytest.approx(0.30, abs=0.005) for n in ground.values())
    first = [n for n in notes if n["floor"] == "FIRST FLOOR PLAN"]
    assert all(n["count"] == 6 and n["largest_m"] == pytest.approx(0.10, abs=0.005) for n in first)
    # the text gives the measured range, not the band
    assert ground["O2"]["text"] == "6 units attached 0.10-0.30 m from their O2 pipe end on GROUND FLOOR PLAN"   # round 6: the floor is named
    assert first[0]["text"].startswith("6 units attached 0.10-0.10 m")
    assert res["status"] == "COMPLETE"


def test_f2_two_plant_symbols_on_one_gas_are_a_question(tmp_path):
    # a reserve oxygen cylinder 0.05 m from a stub of the ground O2 header; the main plant 0.20 m from the source run
    model, nets, res = run(tmp_path, "second_plant")
    q = [x for x in res["questions"] if x["kind"] == "source_choice"]
    assert len(q) == 1 and q[0]["gas"] == "O2" and len(q[0]["candidates"]) == 2
    assert res["status"] == "INCOMPLETE"
    assert all(t["verdict"] == "not judged" for t in res["gases"]["O2"]["terminals"])
    assert any("source" in w for w in res["gases"]["O2"]["not_judged_because"])
    assert not any(x["kind"] == "source_choice" and x["gas"] != "O2" for x in res["questions"])
    # answered: the main plant; the O2 sections and flows are the reviewer's (the stub stays a dead end, listed)
    main = next(c for c in q[0]["candidates"] if c["plant"] == "MEDICAL GAS PLANT")
    model2, nets2, res2 = run(tmp_path / "x" if (tmp_path / "x").mkdir() is None else tmp_path, "second_plant", {"sources": {"O2": main["id"]}})
    assert not [x for x in res2["questions"] if x["kind"] == "source_choice"]
    assert mismatches("second_plant", nets2, res2, paths=False) == []


def test_f5_unnamed_layer_meeting_gas_pipes_is_a_layer_question(tmp_path):
    # the ground O2 header between the two tees is drawn on 'MG-PIPE-X' (no gas word); both its ends meet O2 pipes
    model, nets, res = run(tmp_path, "unconfirmed_unnamed")
    q = [p for p in model["layer_questions"] if p["layer"] == "MG-PIPE-X"]
    assert len(q) == 1
    assert q[0]["joins"] == {"O2": 2} and q[0]["gas"] == "O2" and q[0]["state"] == "unconfirmed"
    assert any(x["kind"] == "layer_gas" and x["layer"] == "MG-PIPE-X" for x in res["questions"])
    assert res["status"] == "INCOMPLETE"


def test_f6_source_flow_partial_with_unknown_excluded_flow(tmp_path):
    # the unit beside the pipe ends belongs to no group yet: its flow cannot be known, the source flow is partial
    model, nets, res = run(tmp_path, "outlet_035")
    vac = res["gases"]["VAC"]
    assert vac["source_flow_partial"] is True and vac["excluded_flow_lpm"] == "unknown"
