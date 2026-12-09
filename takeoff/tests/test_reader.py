"""Reader tests on the synthetic hospital. Every expected value is stated from the fixture's own constants."""
import hashlib
import math

import pytest

import synthetic as S
from medgas_takeoff import reader
from medgas_takeoff.reader import pipes

U = 0.001      # the fixture is written in millimetres


@pytest.fixture(scope="module")
def base(tmp_path_factory):
    path = S.build(str(tmp_path_factory.mktemp("syn") / "base.dxf"), U)
    model, nets, _ = S.read_confirmed(path, U)
    return path, model, nets


def variant(tmp_path, name, unit=U):
    path = S.build(str(tmp_path / (name + ".dxf")), unit, variant=name)
    model, nets, _ = S.read_confirmed(path, unit)
    return model, nets


def edges_at(net, x_m, y_m, tol_m=0.01):
    """Edges of one gas whose drawn segment passes through the point (metres)."""
    out = []
    for e in net["edges"]:
        if e["kind"] != "pipe":
            continue
        a, b = (net["nodes"][e[k]]["xy"] for k in ("a", "b"))
        ax, ay, bx, by = a[0] * U, a[1] * U, b[0] * U, b[1] * U
        dx, dy = bx - ax, by - ay
        t = max(0.0, min(1.0, ((x_m - ax) * dx + (y_m - ay) * dy) / (dx * dx + dy * dy)))
        if math.hypot(x_m - ax - t * dx, y_m - ay - t * dy) <= tol_m:
            out.append(e)
    return out


def test_model_keys_and_scale(base):
    _, model, _ = base
    for key in ("scale", "sheets", "symbols", "units", "gases", "issues"):
        assert key in model
    assert model["scale"] == U


def test_sheets_and_floors(base):
    _, model, _ = base
    assert [(sh["name"], sh["floors"]) for sh in model["sheets"]] == [("GROUND FLOOR PLAN", [0]), ("FIRST FLOOR PLAN", [1])]


def test_unit_and_box_counts(base):
    _, model, _ = base
    boxes = [r for r in model["symbols"] if r["kind"] == "box"]
    assert len(boxes) == 2
    assert len(model["units"]) == 6
    per_box = {}
    for u in model["units"]:
        assert sorted(u["gas"]) == ["O2", "VAC"]
        for gas, entries in u["gas"].items():
            assert [e["role"] for e in entries] == ["zone"]
            per_box.setdefault((entries[0]["boxes"][0], gas), set()).add(u["h"])
    assert sorted(len(v) for v in per_box.values()) == [3, 3, 3, 3]
    assert {b for b, _ in per_box} == {b["h"] for b in boxes}


def test_gases_table(base):
    _, model, _ = base
    assert sorted(model["gases"]) == ["O2", "VAC"]
    assert model["gases"]["O2"]["layers"] == ["O2"]
    # O2 drawn length: ground source run + 2 x (header + zone main + three 2 m tails)
    zone = S.ZONE_END_X - S.BOX_X[1]
    expected = S.SOURCE_RUN_M["O2"] + 2 * (S.HEADER_M + zone + 3 * (S.MAIN_Y["O2"] - S.TAIL_END_Y))
    assert model["gases"]["O2"]["pipe_m"] == pytest.approx(expected, abs=0.01)
    assert model["layer_questions"] == []


def test_groups_and_departments(base):
    _, model, _ = base
    groups = model["groups"]
    assert len(groups) == 2
    assert [g["units"] for g in groups] == [{"O2": 3, "VAC": 3}, {"O2": 3, "VAC": 3}]
    assert [g["department"] for g in groups] == ["ward", "critical"]
    assert all(g["unit_type"] == "bedhead" for g in groups)


def test_department_unread_is_none(tmp_path):
    model, _ = variant(tmp_path, "no_room_text")
    by_floor = {g["floor"]: g for g in model["groups"]}
    assert by_floor["GROUND FLOOR PLAN"]["department"] == "ward"
    assert by_floor["FIRST FLOOR PLAN"]["department"] is None
    assert by_floor["FIRST FLOOR PLAN"]["department_state"] == "unknown"


def test_connectivity_per_gas(base):
    _, model, nets = base
    for gas in ("O2", "VAC"):
        net = nets[gas]
        assert net["source"] is not None
        assert len(net["terminals"]) == 6
        assert net["unconnected"] == [] and net["isolated"] == [] and "virtual" not in net
    # farthest O2 unit: first floor, x = 22: source run + header + zone main + tail (riser adds no drawn length)
    far = S.SOURCE_RUN_M["O2"] + S.HEADER_M + (S.ZONE_END_X - S.BOX_X[1]) + (S.MAIN_Y["O2"] - S.TAIL_END_Y)
    assert max(t["path_m"] for t in nets["O2"]["terminals"]) == pytest.approx(far, abs=0.01)


def test_riser_link(base):
    _, model, nets = base
    for gas in ("O2", "VAC"):
        risers = nets[gas]["risers"]
        assert len(risers) == 1
        assert (risers[0]["lower_sheet"], risers[0]["upper_sheet"], risers[0]["floors"]) == (0, 1, 1)
        assert risers[0]["provenance"] == "read" and risers[0]["marks"] == ["circle", "circle"]
        kinds = [e for e in nets[gas]["edges"] if e["kind"] == "riser"]
        assert len(kinds) == 1 and kinds[0]["drawn_m"] == 0.0 and kinds[0]["floors"] == 1


def test_edge_fields(base):
    _, _, nets = base
    for e in nets["O2"]["edges"]:
        assert set(("id", "a", "b", "drawn_m", "sheet", "written_mm", "label_state")) <= set(e)
        assert e["label_state"] in ("read", "none", "ambiguous")
        assert (e["written_mm"] is not None) == (e["label_state"] == "read")


def test_label_states(base):
    _, _, nets = base
    o2, vac = nets["O2"], nets["VAC"]
    read = lambda net, x, y: {(e["written_mm"], e["label_state"]) for e in edges_at(net, x, y)}
    assert read(o2, 6.0, 5.0) == {(28, "read")}                  # ground header
    assert read(o2, 4.0, 5.0) == {(28, "read")}                  # same pipe, away from the tip
    assert read(o2, 12.0, 5.0) == {(22, "read")}                 # ground zone main up to the first tee
    assert read(o2, 14.0, 4.0) == {(12, "read")}                 # tail of the first unit
    assert read(o2, 16.0, 5.0) == {(None, "none")}               # zone main after the first tee: no label
    assert read(o2, 18.0, 4.0) == {(None, "none")}               # second tail: no label
    assert read(vac, 6.0, 5.5) == {(42, "read")}
    assert read(o2, S.SHEET_DX + 6.0, 5.0) == {(22, "read")}     # first-floor header
    assert read(o2, S.SHEET_DX + 16.0, 5.0) == {(12, "read")}    # first-floor zone main between the tees
    assert read(vac, S.SHEET_DX + 6.0, 5.5) == {(12, "read")}
    assert read(vac, S.SHEET_DX + 12.0, 5.5) == {(None, "none")}
    assert sorted(lb["state"] for lb in o2["labels"]) == ["read"] * 5


def test_focus1_wrong_unit_stops(tmp_path):
    path = S.build(str(tmp_path / "mm.dxf"), 0.001)
    with pytest.raises(reader.UnitSanityError):
        reader.read(path, 1.0)                                    # drawn in mm, declared as metres
    path_m = S.build(str(tmp_path / "m.dxf"), 1.0)
    with pytest.raises(reader.UnitSanityError):
        reader.read(path_m, 0.001)                                # drawn in metres, declared as mm
    assert reader.read(path_m, 1.0)["scale"] == 1.0


def test_focus2_crossing_is_not_a_connection(tmp_path):
    model, nets = variant(tmp_path, "crossing")
    net = nets["O2"]
    cross = edges_at(net, 16.0, 6.0)
    assert len(cross) == 1 and cross[0]["reached"] is False
    assert len(net["isolated"]) == 1
    assert net["isolated"][0]["length_m"] == pytest.approx(7.0 - 4.2, abs=0.01)
    # the zone main it crosses is not split at x = 16: one edge still spans the first to the second tee
    main = [e for e in edges_at(net, 16.0, 5.0) if e["reached"]]
    assert len(main) == 1 and main[0]["drawn_m"] == pytest.approx(4.0, abs=0.01)
    assert len(net["terminals"]) == 6


def test_focus3_label_near_two_pipes_is_ambiguous(tmp_path):
    model, nets = variant(tmp_path, "ambiguous_label")
    net = nets["O2"]
    for x, y in ((16.0, 5.0), (20.0, 5.0), (18.0, 4.0)):         # main before the tee, main after it, the tail
        assert {(e["written_mm"], e["label_state"]) for e in edges_at(net, x, y)} == {(None, "ambiguous")}
    amb = [lb for lb in net["labels"] if lb["state"] == "ambiguous"]
    assert len(amb) == 1 and amb[0]["mm"] == 15
    assert any("15" in r and "ambiguous" in r for r in net["review"])
    # the clearly read labels are untouched
    assert {(e["written_mm"], e["label_state"]) for e in edges_at(net, 12.0, 5.0)} == {(22, "read")}


def test_focus4_gas_without_source_is_listed(tmp_path):
    model, nets = variant(tmp_path, "no_source")
    assert nets["VAC"]["source"] is None
    assert nets["VAC"]["terminals"] == []
    assert len(nets["VAC"]["unconnected"]) == 6
    assert any("VAC" in r and "source" in r for r in nets["VAC"]["review"])
    assert nets["O2"]["source"] is not None and len(nets["O2"]["terminals"]) == 6


def test_focus5_unknown_layer_is_a_question(tmp_path):
    model, nets = variant(tmp_path, "unknown_layer")
    q = model["layer_questions"]
    assert [x["layer"] for x in q] == ["GAS-X"]
    assert q[0]["gas"] is None and q[0]["state"] == "unconfirmed" and q[0]["confidence"] == "low"
    # per floor: header and zone main each end at the box (2 x 2), three tails end at bed-head units (2 x 3)
    assert (q[0]["touch"]["boxes"], q[0]["touch"]["units"], q[0]["touch"]["ends"]) == (4, 6, 20)
    # drawn length = 2 x (7.6 + 12.0 + 3 x 3.0)
    assert q[0]["length_m"] == pytest.approx(2 * (7.6 + 12.0 + 9.0), abs=0.01)
    assert sorted(model["gases"]) == ["O2", "VAC"] and sorted(nets) == ["O2", "VAC"]
    assert any("GAS-X" in i for i in model["issues"])
    assert len(model["units"]) == 6


def test_input_file_is_not_modified(tmp_path):
    path = S.build(str(tmp_path / "in.dxf"), U)
    digest = lambda: hashlib.sha256(open(path, "rb").read()).hexdigest()
    before = digest()
    S.read_confirmed(path, U)
    assert digest() == before
