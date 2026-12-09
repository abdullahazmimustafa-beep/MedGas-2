"""v3.0: the engineer's rule book is applied strictly (review-focus case 5 and the rule semantics)."""
import json
import pytest
from medgas_architect.rules import load_rules, RuleError


def _book(tmp_path, rules):
    p = tmp_path / "rules.json"
    p.write_text(json.dumps({"format": "medgas-engineer-rules/1", "rules": rules}), encoding="utf-8")
    return p


def R(**k):
    base = {"id": "ENG-9", "status": "active", "statement": "نص القاعدة", "type": "route.wall_offset", "params": {"min_m": 0.5, "max_m": 1.0}}
    base.update(k)
    return base


def test_the_shipped_rule_book_loads():
    book = load_rules()
    assert [r.id for r in book.active][:3] == ["ENG-001", "ENG-002", "ENG-003"]


def test_unknown_rule_type_stops_the_run(tmp_path):                               # review focus 5
    with pytest.raises(RuleError, match="ENG-9.*not supported"):
        load_rules(_book(tmp_path, [R(type="route.never_heard_of")]))


def test_missing_or_invalid_parameter_stops_the_run(tmp_path):
    with pytest.raises(RuleError, match="max_m"):
        load_rules(_book(tmp_path, [R(params={"min_m": 0.5})]))
    with pytest.raises(RuleError, match="min_m must be below"):
        load_rules(_book(tmp_path, [R(params={"min_m": 1.5, "max_m": 1.0})]))
    with pytest.raises(RuleError, match="unknown or invalid parameter"):
        load_rules(_book(tmp_path, [R(params={"min_m": 0.5, "max_m": 1.0, "colour": 3})]))


def test_a_draft_rule_of_an_unknown_type_is_kept_but_not_applied(tmp_path):
    book = load_rules(_book(tmp_path, [R(type="route.future", status="draft")]))
    assert book.active == [] and book.rules[0].status == "draft"


def test_duplicate_ids_and_disagreeing_rules_stop_the_run(tmp_path):
    with pytest.raises(RuleError, match="duplicate"):
        load_rules(_book(tmp_path, [R(), R()]))
    with pytest.raises(RuleError, match="disagree"):
        load_rules(_book(tmp_path, [R(id="A"), R(id="B", params={"min_m": 0.2, "max_m": 0.9})]))


def test_rules_change_what_they_name(tmp_path):
    from medgas_architect.plan.grid import Prefs
    book = load_rules(_book(tmp_path, [R(), {"id": "ENG-2", "statement": "x", "type": "route.forbidden_rooms", "params": {"room_text_regex": "ELEC"}},
                                       {"id": "ENG-3", "statement": "x", "type": "drawing.gas_layer", "params": {"gas": "O2", "layer": "OXY", "color": 4}},
                                       {"id": "ENG-4", "statement": "x", "type": "terminal.gases", "params": {"block_name_regex": "^XYZ", "gases": ["O2", "VAC"]}}]))
    p = book.apply_prefs(Prefs())
    assert p.corridor_band_m == (0.5, 1.0) and p.band_everywhere and p.rule_forbidden == ["ELEC"]
    st = book.apply_style({})
    assert st["rule_layers"]["O2"] == ("OXY", 4) and st["rule_terminal_gases"] == [("^XYZ", ["O2", "VAC"])]


def test_pipeline_stops_before_reading_the_drawing_when_a_rule_is_invalid(tmp_path):
    from medgas_architect.pipeline import run
    bad = _book(tmp_path, [R(type="nope")])
    r = run(tmp_path / "does-not-exist.dxf", tmp_path / "out", project={"rules_file": str(bad)})
    assert r["stopped"]["stage"] == "rules" and "ENG-9" in (tmp_path / "out" / "STOPPED.md").read_text()


def test_forbidden_room_check_reports_each_pipe_inside_it():
    from types import SimpleNamespace as NS
    import numpy as np
    from medgas_architect.rules.book import RuleBook, Rule
    from medgas_architect.rules.checks import check_rules
    lab = np.zeros((20, 20), int); lab[:, 10:] = 1
    sp = NS(origin=(0, 0), cell=1.0, labels=lab, barrier=np.zeros((20, 20), bool), regions={"R1": NS(labels=[("t", "ELECTRICAL ROOM")])})
    net = NS(floors={"F1": {"edges": [{"level": "zone", "pts": [(2, 5), (15, 5)]}]}})
    book = RuleBook([Rule("ENG-2", "route.forbidden_rooms", {"room_text_regex": "ELEC"}, "x")])
    res = check_rules(book, {"f": 1.0, "spaces": {"F1": sp}}, {}, net)
    assert res[0]["status"] == "FAIL" and len(res[0]["locations"]) >= 9


def _verifier_rule():
    from medgas_architect.rules.book import RuleBook, Rule
    return RuleBook([Rule("ENG-001", "check.verifier", {"check": "G1_exterior"}, "x")])


def test_unverified_items_are_not_a_pass():                       # review finding: unknown counted as PASS
    from medgas_architect.rules.checks import check_rules
    iv = {"items": {"G1_exterior": [{"status": "UNVERIFIED"}] * 3}}
    r = check_rules(_verifier_rule(), {"f": 1.0, "spaces": {}}, {}, type("N", (), {"floors": {}})(), iv)[0]
    assert r["status"] == "UNVERIFIED" and "3 UNVERIFIED" in r["measured"]
    r = check_rules(_verifier_rule(), {"f": 1.0, "spaces": {}}, {}, type("N", (), {"floors": {}})(), {"items": {"G1_exterior": []}})[0]
    assert r["status"] == "NOT CHECKED"


def test_a_named_rule_file_that_does_not_exist_stops_the_run(tmp_path):   # review finding: typo disabled every rule
    with pytest.raises(RuleError, match="not found"):
        load_rules(tmp_path / "typo.json")


def test_verifier_rule_counts_from_the_full_summary_not_the_capped_item_list():   # review: items capped at 400
    from medgas_architect.rules.checks import check_rules
    iv = {"items": {"N1_required_terminals": [{"status": "PASS"}] * 400},
          "summary": {"N1_required_terminals": {"PASS": 420, "FAIL": 10, "UNVERIFIED": 0}}}
    from medgas_architect.rules.book import RuleBook, Rule
    book = RuleBook([Rule("ENG-003", "check.verifier", {"check": "N1_required_terminals"}, "x")])
    r = check_rules(book, {"f": 1.0, "spaces": {}}, {}, type("N", (), {"floors": {}})(), iv)[0]
    assert r["status"] == "FAIL" and r["measured"].startswith("10 FAIL")


def test_scoped_rules_are_refused_until_scope_is_supported(tmp_path):            # review: scope silently ignored
    with pytest.raises(RuleError, match="scope"):
        load_rules(_book(tmp_path, [R(scope={"departments": ["theatre"]})]))


def test_disagreeing_label_rules_stop_the_run(tmp_path):
    a = {"id": "L1", "statement": "x", "type": "drawing.label", "params": {"text_height_m": 0.09}}
    b = {"id": "L2", "statement": "x", "type": "drawing.label", "params": {"text_height_m": 0.12}}
    with pytest.raises(RuleError, match="disagree"):
        load_rules(_book(tmp_path, [a, b]))


def test_project_preferences_beat_the_learned_style_and_rules_beat_both():       # review: order of precedence
    from medgas_architect.plan.grid import Prefs
    p = Prefs.from_style({"router_preferences": {"cost_wall_cross": 40.0}, "wall_offset_m": {"p25": 0.55, "p75": 1.15}},
                         project={"cost_wall_cross": 12.0})
    assert p.cost_wall_cross == 12.0 and p.corridor_band_m == (0.55, 1.15)
