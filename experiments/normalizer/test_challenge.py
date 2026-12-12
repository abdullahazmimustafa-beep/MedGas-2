"""Controls for design independence, geometry, scoring and repeatability."""
from collections import Counter
import math

import ezdxf
import pytest
from shapely.geometry import LineString, Point

from challenge import CASES, UNITS, draw, evaluate, match_openings, read, run


@pytest.mark.parametrize("case", CASES, ids=lambda c: c.name)
def test_exported_design(case, tmp_path):
    """Check the written CAD at every opening, decoy and room probe."""
    path = tmp_path / "design.dxf"
    keys = draw(case, path)
    doc = ezdxf.readfile(path)
    scale, code = UNITS[case.unit]
    assert doc.header["$INSUNITS"] == (code if case.header_override is None else case.header_override)
    model = doc.modelspace()
    walls = []
    for entity in model.query("LINE LWPOLYLINE"):
        if entity.dxf.layer not in ("A-WALL", "جدار", "A-GLAZ"):
            continue
        if entity.dxftype() == "LINE":
            walls.append(LineString([entity.dxf.start.xy, entity.dxf.end.xy]))
        else:
            walls.append(LineString(entity.get_points("xy")))
    arcs = list(model.query("ARC"))
    assert len(arcs) == sum(t["style"] in ("swing", "s") for t in keys["openings"] + keys["negatives"])
    for t in keys["openings"] + keys["negatives"]:
        p = Point(t["xy"])
        distance = min(w.distance(p) for w in walls)/scale
        expected = 0 if t["style"] in ("s", "w") else t["width_m"]/2
        assert distance == pytest.approx(expected, abs=1e-6)
        if t["style"] in ("swing", "s"):
            assert any(math.dist(tuple((a.dxf.center + a.start_point)/2)[:2], t["xy"])/scale < 1e-6
                       and a.dxf.radius/scale == pytest.approx(t["width_m"]) for a in arcs)
    for r in keys["rooms"].values():
        assert all(min(w.distance(Point(p)) for w in walls)/scale > 1 for p in r["probes"])


def test_link_requires_both_endpoints_and_unique_position():
    keys = dict(openings=[dict(xy=[0, 0], style="gap", pair="AB")],
                negatives=[dict(xy=[2200, 0], style="s", pair="AB")])
    owners = {("F", i): set(label) for i, label in enumerate(("A", "B", "C", "AB"))}
    links = [("F", dict(id=i, xy=[x, 0], a=0, b=b, evidence="gap"))
             for i, (x, b) in enumerate([(0, 2), (0, 3), (349, 1), (0, 1), (351, 1), (2200, 1)])]
    counts, _ = match_openings(keys, links, owners, .001)
    assert all(counts[k] == 1 for k in ("wrong_endpoints", "ambiguous_endpoints", "matched",
                                         "duplicate", "off_target", "decoy_hit"))
    keys["negatives"][0]["xy"] = [600, 0]
    with pytest.raises(ValueError, match="Ambiguous"):
        match_openings(keys, links, owners, .001)


def test_fresh_processes_and_controls(tmp_path):
    root = tmp_path / "challenge"
    run(root)
    records = read(root / "results.json")
    keys = read(root / "keys.json")
    assert len(records["cases"]) == 24
    for name, result in records["cases"].items():
        counts = Counter(result["counts"])
        assert counts["identical"] == 1
        assert counts["floors"] == 1
        assert counts["linked"] == counts["matched"] + counts["unverified_links"]
        assert counts["reference_openings"] == counts["matched"] + counts["missed"]
        for method in ("reader", "shadow"):
            assert counts["points"] == sum(counts[method + "_" + state]
                                           for state in ("correct", "wrong", "missing", "abstained"))
        if name.startswith("english_"):
            source = keys[name.removeprefix("english_")]
            for field in ("paths", "unit", "angle", "openings", "negatives"):
                assert source[field] == keys[name][field]
            for room, r in source["rooms"].items():
                twin = keys[name]["rooms"][room]
                assert (r["kind"], r["probes"], bool(r["label"])) == (
                    twin["kind"], twin["probes"], bool(twin["label"]))
    cases = records["cases"]
    assert cases["wrong_header"]["counts"]["units_conflict"] == 1
    assert cases["no_header_unit"]["counts"]["units_unknown"] == 1
    assert cases["partition"]["paths"]["xy"]["shadow"] == "found_path"
    assert cases["sealed"]["paths"]["xy"]["shadow"] == "no_path"
    assert cases["conflict"]["points"]["q"]["shadow"] == "prohibited"
    assert cases["conflict"]["paths"]["xy"]["shadow"] == "no_path"
    # A gated record cannot be promoted by a malformed observation.
    doc = read(root / "11" / "partition" / "observed.json")
    next(iter(doc["floors"].values()))["openings"][0]["confirmed_door"] = True
    with pytest.raises(ValueError, match="confirmation"):
        evaluate(doc, keys["partition"])
    with pytest.raises(FileExistsError):
        run(root)
