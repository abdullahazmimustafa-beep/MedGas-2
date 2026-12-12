"""Physical checks for the synthetic eight-outlet sample used by the equipment tests."""
import json
import math
from pathlib import Path

import pytest


def assert_marked_calculation(path, *, renamed=False):
    """Check approved counts, lengths and pressure semantics independently of JSON formatting."""
    calc = json.loads(Path(path).read_text(encoding="utf-8"))
    # One eight-bed box. The original sample uses the critical-care formula.
    # The renamed sample has no recognised department and uses the recorded ward default.
    q = {"MA4": 20 + 7 * 2.5 if renamed else 80 + 7 * 40,
         "O2": 10 + 7 * (1.5 if renamed else 4.5), "VAC": 40 + 7 * 10}
    assert set(calc["gases"]) == set(q)
    for gas, gv in calc["gases"].items():
        rows = {r["id"]: r for r in gv["rows"]}
        assert gv["pressure_state"] == "complete" and not gv["unconnected"]
        assert len(gv["terminals"]) == 8
        assert [r["flow_lpm"] for r in rows.values() if r["from"] == "SOURCE"] == [q[gas]]
        for t in gv["terminals"]:
            path_rows = [rows[key] for key in t["rows"]]
            assert path_rows[0]["from"] == "SOURCE"
            assert all(a["to"] == b["from"] and a["diameter_mm"] >= b["diameter_mm"]
                       for a, b in zip(path_rows, path_rows[1:]))
            assert [r["terminal"] for r in path_rows if r["terminal"]] == [t["demand"]]
            assert path_rows[-1]["unit_kind"] == "bedhead"
            lengths = [math.ceil(round(1.1*r["drawn_m"] + (2.5 if r["terminal"] else 0), 6))
                       for r in path_rows]
            assert [r["design_m"] for r in path_rows] == lengths
            assert sum(lengths) == t["length_m"]
            assert t["total_exact"] == pytest.approx(math.fsum(r["drop_exact"] for r in path_rows))
            assert t["within_limit"] is True and 0 < t["total_exact"] <= gv["limit"]
