"""Round 2: the organised drawing (Amendment 1) and the review findings on bdeccae (Amendment 2).

Every expectation is stated from the fixture's constants or from direct engine calls, never from the reader."""
import json
from pathlib import Path

import pytest

import synthetic as S
from medgas_architect.legacy.medgas import approved as AP
from medgas_takeoff import calc, config as C
from medgas_takeoff.reader import layers as L

U = 0.001


@pytest.fixture(scope="module")
def org(tmp_path_factory):
    d = tmp_path_factory.mktemp("org")
    cache = {}

    def get(variant=None, answers=None, skip=()):
        key = (variant, json.dumps(answers, sort_keys=True), tuple(skip))
        if key not in cache:
            path = str(d / ("%s.dxf" % (variant or "base")))
            if not Path(path).exists():
                S.build_organised(path, U, variant)
            model, nets, merged = S.read_confirmed(path, U, answers, skip_layers=skip)
            cache[key] = (model, nets, calc.calculate(model, nets, merged))
        return cache[key]
    return get


def rows_of(result, gas):
    return result["gases"][gas]["rows"]


# ---------------------------------------------------------------- item 2: the layer table
@pytest.mark.parametrize("name,gas,mm", [("O2-22", "O2", 22), ("VAC 28mm", "VAC", 28), ("MA4_15", "MA4", 15), ("MG-OXYGEN-22MM", "O2", 22),
                                         ("VAC28", "VAC", 28), ("O2", "O2", None), ("Surgical Air", "SA7", None), ("MA7", "SA7", None),
                                         ("N2O 12", "N2O", 12), ("O2-VAC", None, None), ("A-WALL-22", None, 22), ("O2-22-28", "O2", None),
                                         ("O2-23", "O2", None), ("walls", None, None)])
def test_layer_name_parsing(name, gas, mm):
    g, d, _ = L.parse_name(name)
    assert (g, d) == (gas, mm)


def test_layer_proposals_of_the_organised_drawing(org):
    model, nets, result = org()
    props = model["layers"]
    expect = {S.org_layer(g, mm): (g, mm) for g in S.ORG_GASES for mm in S.ORG_MM[g]}
    for layer, (g, mm) in expect.items():
        p = props[layer]
        assert (p["gas"], p["diameter_mm"], p["confidence"], p["state"]) == (g, mm, "high" if mm != S.ORG_MM[g][1] else p["confidence"], "confirmed")
        assert p["colour"] == S.ORG_COLOUR[g]
    # tails end at units, headers at riser marks and plant: their evidence includes the touch
    assert props[S.org_layer("O2", 15)]["touch"]["units"] == 6
    assert props[S.org_layer("O2", 28)]["touch"]["risers"] >= 2 and props[S.org_layer("O2", 28)]["touch"]["plant"] == 1


def test_one_gas_on_several_diameter_layers_is_one_network(org):
    model, nets, result = org()
    for gas in S.ORG_GASES:
        net = nets[gas]
        assert sorted(net["layers"]) == sorted(S.org_layer(gas, mm) for mm in S.ORG_MM[gas])
        assert len(net["terminals"]) == 6 and net["unconnected"] == [] and net["isolated"] == []
        by_layer = {e["layer"]: e["written_mm"] for e in net["edges"] if e["kind"] == "pipe"}
        assert by_layer == {S.org_layer(gas, mm): mm for mm in S.ORG_MM[gas]}
        assert all(e["size_from"] == "layer" for e in net["edges"] if e["kind"] in ("pipe", "riser"))
        # a riser drawn as circles on the header layer carries the header diameter
        assert [e["written_mm"] for e in net["edges"] if e["kind"] == "riser"] == [S.ORG_MM[gas][0]]
    # sections break where the layer (diameter) changes: per floor header, box->tee1, tee1->tee2, tee2->end (main
    # layer), three tails (tail layer) = 7, plus the source run and the riser = 16
    assert all(len(rows_of(result, g)) == 16 for g in S.ORG_GASES)
    assert all(len(r["layers"]) <= 1 for g in S.ORG_GASES for r in rows_of(result, g))
    assert result["status"] == "COMPLETE" and result["excluded"] == [] and result["not_judged"] == []


def test_written_diameters_come_from_the_layers(org):
    model, nets, result = org()
    for gas in S.ORG_GASES:
        rows = rows_of(result, gas)
        assert all(r["size_source"] == "written" and r["size_from"] == "layer" for r in rows if r["drawn_m"] > 0 or r["floors_crossed"])
        assert {r["used_mm"] for r in rows if r["terminal"]} == {S.ORG_MM[gas][2]}


def test_size_text_is_the_fallback_when_the_layer_gives_none(org):
    model, nets, result = org("text_only")
    assert model["layers"]["O2"]["diameter_mm"] is None
    tails = [r for r in rows_of(result, "O2") if r["terminal"]]
    assert len(tails) == 6
    assert all((r["written_mm"], r["size_from"], r["size_source"]) == (15, "text", "written") for r in tails)
    # each text is 0.10 m from its O2 tail and 0.30 m from the VAC tail: read, not ambiguous
    texts = [x for x in nets["O2"]["labels"] if x["kind"] == "text"]
    assert len(texts) == 6 and {x["state"] for x in texts} == {"read"} and {x["distance_m"] for x in texts} == {0.1}


def test_layer_diameter_and_text_disagreeing_is_a_question_and_neither_is_used(org):
    model, nets, result = org("disagree")
    bad = [e for e in nets["O2"]["edges"] if e["label_state"] == "conflict"]
    assert len(bad) == 1 and bad[0]["layer"] == S.org_layer("O2", 22) and bad[0]["written_mm"] is None
    row = next(r for r in rows_of(result, "O2") if bad[0]["id"] in r["edges"])
    assert (row["written_mm"], row["label_state"], row["size_source"]) == (None, "conflict", "estimated")
    assert any(q["kind"] == "diameter_conflict" and q["row"] == row["id"] for q in result["questions"])


def test_unconfirmed_layer_is_excluded_and_listed(org):
    skip = S.org_layer("MA4", 15)
    model, nets, result = org(skip=(skip,))
    assert [p["layer"] for p in model["layer_questions"]] == [skip]
    assert skip not in nets["MA4"]["layers"]
    # MA4 tails are 3.0 m (main at y = 6.0 down to 3.0): 2 floors x 3 tails
    x = next(e for e in result["excluded"] if e["kind"] == "layer_unconfirmed")
    assert (x["layer"], x["metres"]) == (skip, pytest.approx(18.0, abs=0.01))
    assert result["status"] == "INCOMPLETE"
    assert result["gases"]["O2"]["status"] == "calculated" and len(result["gases"]["O2"]["terminals"]) == 6


def test_a_layer_without_a_gas_name_is_a_candidate_without_valve_boxes(org):
    # finding 4: MA4 tails on 'PIPE-T': their ends stand at units only (no valve box), colour of the MA4 layers
    model, nets, result = org("unnamed_tails")
    p = model["layers"]["PIPE-T"]
    assert p["candidate"] and p["touch"]["boxes"] == 0 and p["touch"]["units"] == 6 and p["touch"]["ends"] == 12
    assert (p["gas"], p["confidence"], p["state"]) == ("MA4", "low", "unconfirmed")
    assert "PIPE-T" in [q["layer"] for q in model["layer_questions"]]
    # confirmed by the engineer, it joins the MA4 network
    model2, nets2, result2 = org("unnamed_tails", {"layers": {"PIPE-T": {"gas": "MA4", "diameter_mm": 15}}})
    assert len(nets2["MA4"]["terminals"]) == 6 and result2["status"] == "COMPLETE"


# ---------------------------------------------------------------- finding 1: gas identity is not the layer name alone
def test_colour_conflict_blocks_the_gas_until_answered(org):
    model, nets, result = org("colour_conflict")
    c = model["conflicts"]
    assert [(x["layer"], x["colour"], x["layer_gas"], x["colour_gas"], x["lines"]) for x in c] == [(S.org_layer("O2", 15), S.ORG_COLOUR["VAC"], "O2", "VAC", 1)]
    assert result["gases"]["O2"]["status"] == "blocked" and rows_of(result, "O2") == []
    assert any(q["kind"] == "colour_conflict" for q in result["questions"])
    assert result["status"] == "INCOMPLETE"
    # the VAC unit whose tail is on the O2 layer is not on the VAC network: listed, VAC paths not judged
    assert any(x["kind"] == "unit_not_on_network" and x["gas"] == "VAC" for x in result["excluded"])
    assert {t["verdict"] for t in result["gases"]["VAC"]["terminals"]} == {"not judged"}
    # answered: the lines are VAC
    model2, nets2, result2 = org("colour_conflict", {"conflicts": {c[0]["id"]: "VAC"}})
    assert result2["gases"]["O2"]["status"] == "calculated" and len(nets2["VAC"]["terminals"]) == 6
    assert result2["status"] == "COMPLETE"


def test_size_text_naming_another_gas_on_a_pipe_blocks_that_gas(org):
    model, nets, result = org("gas_conflict")
    assert nets["O2"]["blocked"] and nets["O2"]["conflicts"][0]["text_gas"] == "N2O"
    assert result["gases"]["O2"]["status"] == "blocked"
    assert result["gases"]["VAC"]["status"] == "calculated"
    cid = nets["O2"]["conflicts"][0]["id"]
    model2, nets2, result2 = org("gas_conflict", {"conflicts": {cid: "layer"}})
    assert result2["gases"]["O2"]["status"] == "calculated"


# ---------------------------------------------------------------- finding 2: no verdict when anything is left out
def test_no_verdict_when_units_are_off_the_network_or_pipe_is_isolated(org):
    model, nets, result = org("deviation")
    o2 = result["gases"]["O2"]
    assert len(nets["O2"]["unconnected"]) == 3 and len(nets["O2"]["isolated"]) == 1
    assert o2["terminals"] and all(t["within_limit"] is None and t["verdict"] == "not judged" for t in o2["terminals"])
    assert set(o2["not_judged_because"]) == {"unit(s) of this gas are not on the network", "pipe of this gas is not connected to the source",
                                             "pipe of this gas is in no section (dead end or loop)"}
    for gas in ("VAC", "MA4"):
        assert {t["verdict"] for t in result["gases"][gas]["terminals"]} <= {"within limit", "over limit"}


def test_crossing_pipe_isolated_means_not_judged(tmp_path):
    model, nets, merged = S.read_confirmed(S.build(str(tmp_path / "x.dxf"), U, variant="crossing"), U)
    result = calc.calculate(model, nets, merged)
    assert all(t["verdict"] == "not judged" for t in result["gases"]["O2"]["terminals"])
    # VAC has no isolated pipe: its paths are not held back for that reason (the first-floor VAC header carries a
    # written 12 mm the table cannot serve, so those paths have no total; see test_calc)
    assert all("pipe of this gas is not connected to the source" not in t["not_judged_because"] for t in result["gases"]["VAC"]["terminals"])


# ---------------------------------------------------------------- item 4: completeness status
def test_completeness_status_counts_what_is_left_out(org):
    # the engineer said layer '0' is not a gas layer (since review 3 its line, continuing an O2 pipe, is asked about)
    model, nets, result = org("deviation", {"layers": {"0": None}})
    assert result["status"] == "INCOMPLETE"
    # three first-floor O2 units; isolated: zone main 10.4 -> 22.0 plus three 2 m tails; dead end: riser -> x = 6
    assert result["summary"]["units_excluded"] == 3
    kinds = {(x["kind"], x["gas"]): x for x in result["excluded"]}
    assert kinds[("isolated_pipe", "O2")]["metres"] == pytest.approx(11.6 + 3 * 2.0, abs=0.01)
    assert kinds[("pipe_in_no_section", "O2")]["metres"] == pytest.approx(6.0 - 2.0, abs=0.01)
    # round 6: the layer answered not-gas continues an O2 pipe, so its own 4 m are listed as excluded by the answer
    assert kinds[("layer_excluded_by_answer", "O2")]["metres"] == pytest.approx(4.0, abs=0.01)
    assert result["summary"]["metres_excluded"] == pytest.approx(17.6 + 4.0 + 4.0, abs=0.01)
    assert all(x["reason"] for x in result["excluded"])


# ---------------------------------------------------------------- finding 3: every terminal symbol accounted for
def test_every_terminal_symbol_is_accounted_for(org):
    model, nets, result = org("extra_symbols")
    acc = model["symbol_accounting"]
    assert len(acc) == len({a["h"] for a in acc}) == 6 + 3          # six units on the two floors + three extra symbols
    states = {}
    for a in acc:
        states.setdefault((a["n"], a["state"]), []).append(a["reason"])
    assert len(states[("BED HEAD UNIT", "unit")]) == 6
    assert states[("BED HEAD UNIT", "unconnected")] == ["terminal symbol: no line of a confirmed gas layer reaches it"]
    assert states[("GAS PANEL", "not_a_unit")] == ["block holds a gas text but no gas line reaches it"]
    assert states[("BED HEAD UNIT", "not_a_unit")] == ["outside every plan sheet"]
    x = [x for x in result["excluded"] if x["kind"] == "terminal_symbol_without_pipe"]
    # decision b (2026-12-10): listed once with its place, counted in the summary, no gas marked partial
    assert len(x) == 1 and x[0]["units"] == 1 and len(x[0]["places"]) == 1 and x[0]["gas"] is None
    assert result["summary"]["units_excluded"] >= 1 and result["summary"]["terminal_symbols_without_pipe"] == 1
    assert all(g["source_flow_partial"] is False for g in result["gases"].values())
    assert result["status"] == "INCOMPLETE"


# ---------------------------------------------------------------- finding 5: ambiguity relative to the text's distance; narrow written sizes
def test_label_ambiguity_is_relative_to_its_own_distance(tmp_path):
    model, nets, merged = S.read_confirmed(S.build(str(tmp_path / "x.dxf"), U, variant="far_label"), U)
    rec = next(x for x in nets["O2"]["labels"] if x["mm"] == 15 and x["point"][0] == pytest.approx((S.SHEET_DX + 14.55) / U))
    assert rec["state"] == "ambiguous" and rec["distance_m"] == pytest.approx(0.55, abs=0.005)
    # with the old fixed margin the second pipe (1.00 m) would not have counted
    assert 1.00 > 0.55 + C.LABEL_TIE_ABS_M and 1.00 <= C.LABEL_TIE_RATIO * 0.55


def test_written_size_narrower_than_both_neighbours_is_listed(org):
    model, nets, result = org("narrow")
    rows = {r["id"]: r for r in rows_of(result, "O2")}
    q = [x for x in result["questions"] if x["kind"] == "narrow_written" and x["gas"] == "O2"]
    assert len(q) == 1 and rows[q[0]["row"]]["used_mm"] == 12 and rows[q[0]["row"]]["floor"] == "FIRST FLOOR PLAN"


# ---------------------------------------------------------------- finding 6: estimated never below written downstream
def test_estimated_diameter_is_never_smaller_than_written_downstream(org):
    model, nets, result = org("estimated_header")
    head = [r for r in rows_of(result, "O2") if r["size_source"] == "estimated"]
    assert len(head) == 1 and head[0]["floor"] == "FIRST FLOOR PLAN"
    assert head[0]["computed_mm"] < S.ORG_MM["O2"][1]
    assert head[0]["used_mm"] == S.ORG_MM["O2"][1] and "raised" in head[0]["estimated_basis"]


# ---------------------------------------------------------------- finding 7: no proven source
def test_no_source_lists_candidates_and_still_gives_group_and_floor_flows(org):
    model, nets, result = org("no_plant")
    for gas in S.ORG_GASES:
        assert nets[gas]["source"] is None
        cands = nets[gas]["source_candidates"]
        # the only open end of a trunk that feeds nothing: the end of the source run at x = SOURCE_X
        assert len(cands) == 1 and nets[gas]["nodes"][cands[0]["node"]]["xy"][0] == pytest.approx(S.SOURCE_X / U)
        assert result["gases"][gas]["status"] == "no_source"
    gf = {(r["group"], r["gas"]): r for r in result["group_flows"]}
    for g in model["groups"]:
        for gas in S.ORG_GASES:
            assert gf[(g["id"], gas)]["flow_lpm"] == AP.approved_flow(g["department"], gas, 3)
    ff = {(r["floor"], r["gas"]): r["flow_lpm"] for r in result["floor_flows"]}
    assert ff[("FIRST FLOOR PLAN", "O2")] == AP.approved_flow("critical", "O2", 3)
    assert result["building_flows"]["O2"]["flow_lpm"] == AP.approved_flow("ward", "O2", 3) + AP.approved_flow("critical", "O2", 3)
    # answered: the engineer points at the candidate
    model2, nets2, result2 = org("no_plant", {"sources": {gas: nets[gas]["source_candidates"][0]["id"] for gas in S.ORG_GASES}})
    assert all(result2["gases"][g]["status"] == "calculated" and len(nets2[g]["terminals"]) == 6 for g in S.ORG_GASES)


def test_unknown_block_at_a_pipe_end_is_a_question_and_its_answer_is_used(org):
    model, nets, result = org("unknown_plant")
    assert [u["name"] for u in model["unknown_symbols"]] == ["QX-17"]
    assert any(q["kind"] == "symbol" and q["block"] == "QX-17" for q in result["questions"])
    model2, nets2, result2 = org("unknown_plant", {"symbols": {"QX-17": "plant"}})
    assert all(nets2[g]["source"] is not None for g in S.ORG_GASES) and result2["status"] == "COMPLETE"


# ---------------------------------------------------------------- item 5: evidence and learned symbols
def test_every_numeric_setting_has_its_evidence():
    numeric = lambda v: (isinstance(v, (int, float)) and not isinstance(v, bool)) or (isinstance(v, tuple) and v and all(isinstance(x, (int, float)) for x in v))
    missing = [k for k, v in vars(C).items() if k.isupper() and numeric(v) and k not in C.EVIDENCE and not k.startswith("_")]
    assert missing == []
    assert all(v.strip() for v in C.EVIDENCE.values())


def test_shipped_learned_symbols_are_empty():
    data = json.loads(C.LEARNED_SYMBOLS_FILE.read_text(encoding="utf-8"))
    assert all(v == [] or v == {} for v in data["patterns"].values()) and data["floor_words"] == {}
    v = C.vocabulary(data)
    for name in ("hb1-x", "pen1", "BR"):
        assert not v["terminal"].search(name)
    assert not v["plant"].search("GMED 5-11") and not v["plant"].search("GA 3")
    learned = dict(data, patterns=dict(data["patterns"], plant=["^GMED"]))
    assert C.vocabulary(learned)["plant"].search("GMED 5-11")


# ---------------------------------------------------------------- item 6: healing limited to drafting tolerance
def test_drafting_gap_is_healed_and_a_half_metre_gap_is_not(org):
    model, nets, result = org("gap_small")
    assert len(nets["O2"]["terminals"]) == 6 and 0 < model["repair_max_gap_m"] <= C.HEAL_MAX_M
    model2, nets2, result2 = org("gap_large")
    # the main breaks between the tees: the last two first-floor units hang on a piece tied to no valve box
    assert len(nets2["O2"]["terminals"]) == 4
    assert model2["repair_max_gap_m"] <= C.HEAL_MAX_M
    # (their VAC and MA4 lines tie them to the group, so they stay units of it; for O2 they are left out, said)
    assert any(x["kind"] == "unit_not_on_network" and x["gas"] == "O2" and x["units"] == 2 for x in result2["excluded"])
    assert {t["verdict"] for t in result2["gases"]["O2"]["terminals"]} == {"not judged"}
    assert result2["status"] == "INCOMPLETE"


def test_f1_pipe_in_no_section_blocks_the_verdict_of_its_gas(org):
    model, nets, result = org("stub")
    x = [e for e in result["excluded"] if e["kind"] == "pipe_in_no_section"]
    assert [(e["gas"], round(e["metres"], 2)) for e in x] == [("O2", 2.0)]
    assert all(t["verdict"] == "not judged" for t in result["gases"]["O2"]["terminals"])
    assert any("in no section" in w for w in result["gases"]["O2"]["not_judged_because"])
    assert all(t["verdict"] != "not judged" for t in result["gases"]["VAC"]["terminals"])


def test_f2_a_plant_named_for_another_gas_is_not_a_source(org):
    # the only plant symbol is a vacuum pump: it is the VAC source, never the O2 or MA4 source
    model, nets, result = org("wrong_plant")
    assert nets["VAC"]["source"] is not None and result["gases"]["VAC"]["status"] == "calculated"
    for gas in ("O2", "MA4"):
        assert nets[gas]["source"] is None and result["gases"][gas]["status"] == "no_source"
        assert all("VACUUM PUMP" not in c["why"] for c in nets[gas]["source_candidates"])


def test_f6_source_flow_is_marked_partial_with_the_known_excluded_flow(org):
    # three first-floor O2 units (critical care) are cut off by the deviation: their flow is known by the formula
    model, nets, result = org("deviation", {"layers": {"0": None}})
    o2 = result["gases"]["O2"]
    assert o2["source_flow_lpm"] == AP.approved_flow("ward", "O2", 3)
    assert o2["source_flow_partial"] is True
    assert o2["excluded_flow_lpm"] == AP.approved_flow("critical", "O2", 3)
    vac = result["gases"]["VAC"]
    assert vac["source_flow_partial"] is False and vac["excluded_flow_lpm"] == 0.0


@pytest.mark.parametrize("name,gas", [("Air4 15mm", "MA4"), ("AIR 4", "MA4"), ("4 bar air", "MA4"), ("Medical Air", "MA4"), ("MA4", "MA4"),
                                      ("Air7", "SA7"), ("Air 7 22", "SA7"), ("7 bar air", "SA7"), ("SA7", "SA7"), ("MA7", "SA7"),
                                      ("Surgical Air", "SA7"), ("Vac", "VAC"), ("Vacuum 28", "VAC"), ("N2O", "N2O"), ("Nitrous", "N2O"),
                                      ("Nitrous Oxide 12", "N2O"), ("AGSS", "AGSS"), ("AGS", "AGSS"), ("CO2", "CO2"), ("Air", None)])
def test_gas_aliases_in_layer_names(name, gas):
    assert L.parse_name(name)[0] == gas


def test_a_layer_continuing_a_gas_pipe_to_a_valve_box_is_asked(org):
    # layer '0' carries 4 m of the first-floor O2 header: one end meets an O2 pipe, the other stands at the valve box
    model, nets, result = org("deviation")
    p = model["layers"]["0"]
    assert p["candidate"] and p["joins"] == {"O2": 1} and p["touch"]["boxes"] == 1 and p["gas"] == "O2" and p["state"] == "unconfirmed"
    assert result["gases"]["O2"]["excluded_flow_lpm"] == "unknown"           # an unconfirmed O2 layer may carry anything
