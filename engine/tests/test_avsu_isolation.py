"""AVSU isolation (virtual valve closure) on synthetic floors with several zones per floor.
Root cause found on Royal (v1.0): zone branches re-used other networks' cells, so networks merged away from the
AVSU and closing an AVSU did not isolate its zone. These tests read the EXPORTED DXF through the independent verifier."""
from helpers import full_run


def _n3(r):
    return r["independent"]["summary"].get("N3_avsu_isolation", {})


def test_every_avsu_isolates_exactly_its_zone():
    truth, r = full_run({"rooms_per_side": 6, "beds_per_room": 2}, {"max_zone_positions": 4})
    s = _n3(r)
    assert s.get("PASS", 0) >= 4, s
    assert s.get("FAIL", 0) == 0, [i for i in r["independent"]["items"]["N3_avsu_isolation"] if i["status"] == "FAIL"]


def test_isolation_holds_with_three_departments_and_small_zones():
    truth, r = full_run({"rooms_per_side": 5, "beds_per_room": 2, "departments": ["ward", "critical", "theatre"]}, {"max_zone_positions": 3})
    s = _n3(r)
    assert s.get("FAIL", 0) == 0 and s.get("PASS", 0) >= 3, s
