"""Shadow-only semantic and integrity controls, independent of routing."""
import pytest
from shadow import classify, inspect_answer, scale_status, pack_mask, unpack_mask
import numpy as np


def test_mixed_evidence_blocks_circulation_and_protects_prohibited_areas():
    assert classify("clinical", "ward", "corridor", []) == ("unknown", "conflict")
    assert classify("prohibited", None, "corridor", []) == ("prohibited", "conflict")
    assert classify("unlabelled", None, "possible", []) == ("unknown", "review")
    assert classify("circulation", None, "corridor", ["clinical"]) == ("unknown", "conflict")
    assert classify("circulation", None, "corridor", []) == ("corridor", "proposal")


def test_native_scale_disagreement_is_not_a_route_authorization():
    assert scale_status(4, 0.01) == "conflict"
    assert scale_status(4, 0.001) == "consistent"
    assert scale_status(0, 0.001) == "unknown"


def test_region_boundaries_include_holes_and_touching_labels():
    x = np.array([[1,1,1,2,2],[1,0,1,2,2],[1,1,1,0,0]], dtype=np.int32)
    assert np.array_equal(x, unpack_mask(x.shape, pack_mask(x)))


def test_identity_and_coverage_gate_precedes_any_use_of_proposals():
    with pytest.raises(ValueError):
        inspect_answer("new-request", {"request_id":"old-request"}, {"R5"})
    with pytest.raises(ValueError):
        inspect_answer("new-request", {"request_id":"new-request", "contract":"1.0", "task":"region_kind", "items":[]}, {"R5"})

def test_openings_with_missing_or_identical_regions_cannot_be_doors(monkeypatch):
    import shadow
    from types import SimpleNamespace as NS
    region = NS(kind="clinical", department="ward", labels=[], bbox=(0,0,1,1),
                centroid=(0.5,0.5), area_m2=2)
    sp = NS(labels=np.array([[1,2]]), regions={1:region, 2:region}, origin=(7,2), cell=.1)
    group = [{"a":1,"b":7}, {"a":1,"b":1}, {"a":1,"b":2}]
    monkeypatch.setattr(shadow.corridors, "analyse",
                        lambda state: {"F":{"corridors":[], "openings":group}})
    doc = shadow.snapshot({"spaces":{"F":sp},"f":1}, "test", 6)
    floor = doc["floors"]["F"]
    assert [x["evidence"] for x in floor["unresolved_openings"]] == group[:2]
    assert floor["openings"] == [{"evidence":group[-1], "confirmed_door":False}]
    assert not doc["routing_authorized"]


def test_header_ignores_strings_outside_the_header(tmp_path):
    from shadow import read_units
    f = tmp_path/"plan.dxf"
    f.write_bytes(b"0\nSECTION\n2\nHEADER\n9\n$INSUNITS\n 70\n4\n0\nENDSEC\n")
    assert read_units(f) == 4
    f.write_bytes(b"0\nSECTION\n2\nENTITIES\n9\n$INSUNITS\n70\n6\n0\nENDSEC\n")
    assert read_units(f) == 0

