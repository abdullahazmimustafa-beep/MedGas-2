"""Property-based and metamorphic tests (Hypothesis). Each example is a whole synthetic floor, so examples are few."""
import math
from hypothesis import given, settings, strategies as st, HealthCheck
from helpers import understand_spec, full_run, matched

SET = settings(max_examples=6, deadline=None, suppress_health_check=list(HealthCheck))
specs = st.fixed_dictionaries({
    "rooms_per_side": st.integers(2, 5),
    "beds_per_room": st.integers(1, 3),
    "room_w": st.sampled_from([6.0, 7.5]),
    "unit": st.sampled_from(["m", "mm"]),
    "rotate_deg": st.sampled_from([0, 90]),
    "offset": st.tuples(st.floats(-500, 500), st.floats(-500, 500)),
    "shuffle": st.integers(0, 10**6),
    "bed_style": st.sampled_from(["named", "nested"]),
})


@SET
@given(specs)
def test_understanding_invariant_under_unit_rotation_translation_order_and_nesting(spec):
    """Metamorphic: every truth position is found at its head wall whatever the unit, rotation, offset, entity order
    or block nesting; counts equal the truth (no merge, no duplicate)."""
    truth, S, _ = understand_spec(spec)
    pos = [x for x in S["demands"] if x.position_type == "patient_bed"]
    assert len(pos) == len(truth["positions"])
    assert matched(truth, pos, S["f"]) == len(truth["positions"])
    assert {x.department for x in pos} <= {"ward", "critical"}


@SET
@given(specs)
def test_generated_networks_connect_everything_without_violations(spec):
    """Invariants checked by the independent validator on the exported DXF: every planned demand connected,
    no structure/prohibited/outside crossing, pressure within limit."""
    truth, r = full_run(spec)
    v = r["validation"]["summary"]
    assert v["correctly_connected"] == v["planned_demands (denominator)"] == len(truth["positions"])
    assert v["constraint_violations (segments)"] == 0
    assert all(x is True for x in v["pressure_within_limit"].values())


@SET
@given(specs)
def test_routes_are_orthogonal(spec):
    truth, r = full_run(spec)
    f = r["network"].f
    for fn in r["network"].floors.values():
        for e in fn["edges"]:
            if e["level"] == "terminal":
                continue
            (x0, y0), (x1, y1) = e["pts"][0], e["pts"][-1]
            assert min(abs(x0 - x1), abs(y0 - y1)) * f < 1e-6


def test_routes_never_cross_structure():
    truth, r = full_run({"rooms_per_side": 5, "beds_per_room": 2})
    assert r["validation"]["summary"]["violations_by_type"] == {}


def test_deterministic_repeat():
    import json
    a = full_run({"rooms_per_side": 4, "shuffle": 7})[1]
    b = full_run({"rooms_per_side": 4, "shuffle": 7})[1]
    ja = json.dumps(a["calculation"]["gases"], sort_keys=True, default=str)
    jb = json.dumps(b["calculation"]["gases"], sort_keys=True, default=str)
    assert ja == jb


def test_entity_order_does_not_change_the_design():
    import json
    a = full_run({"rooms_per_side": 3, "shuffle": 1})[1]
    b = full_run({"rooms_per_side": 3, "shuffle": 99})[1]
    key = lambda r: json.dumps({g: [(x["flow_lpm"], x.get("diameter_mm"), x["design_m"]) for x in v["rows"]] for g, v in r["calculation"]["gases"].items()}, sort_keys=True)
    assert key(a) == key(b)


def test_impossible_route_is_reported_not_hidden():
    # source placed outside the building: nothing can connect; every demand must carry an explicit failure status
    truth, r = full_run({"rooms_per_side": 2}, project={"source": {"floor": "F1", "xy": [-50.0, -50.0]}})
    v = r["validation"]["summary"]
    assert v["correctly_connected"] == 0 and v["planned_demands (denominator)"] == len(truth["positions"])


def test_regression_terminal_connector_shares_the_rounded_network_node():
    """Hypothesis counterexample (2026-11-29): with offset y = 89.8405... the terminal connector started 0.5 mm from
    the rounded network node, so the validator's 1 mm snap split them."""
    truth, r = full_run({"rooms_per_side": 2, "beds_per_room": 1, "room_w": 6.0, "unit": "m", "rotate_deg": 0,
                         "offset": (0.0, 89.84050514441549), "shuffle": 0, "bed_style": "named"})
    v = r["validation"]["summary"]
    assert v["correctly_connected"] == v["planned_demands (denominator)"] == len(truth["positions"])
