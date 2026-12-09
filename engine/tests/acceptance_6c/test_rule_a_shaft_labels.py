"""Rule A: a shaft/riser label marks a shaft only when nothing else says the space is circulation."""
from __future__ import annotations

import pytest
from conftest import load, regions_with, shaft_items
from gen_drawings import Frame, Spec

TR = {"O2": "+MEDİKAL GAZ O2 HATTI", "VAC": "+MEDİKAL GAZ VAC HATTI", "MA4": "+MEDİKAL GAZ MA4 HATTI"}
MG = {"O2": "MG_O2_HATTI", "VAC": "MG_VAC_HATTI", "MA4": "MG_MA4_HATTI"}
PLAIN = {"O2": "OXYGEN", "VAC": "VACUUM", "MA4": "MED_AIR"}
ROUTABLE = {"circulation", "non_clinical"}   # a corridor kept as circulation (by text) or by its corridor shape

# long corridor (2.6 m x 48 m) that carries a shaft label
CORRIDORS = {
    "tr_cm_rot37": dict(frame=Frame(100, 37, (1234.5, -876.2)), unit="cm", layers=TR, texts=("CORRIDOR",), label="RISER"),
    "ar_mm_rot90": dict(frame=Frame(1000, 90, (300, -40)), unit="mm", layers=MG, texts=("ممر",), label="شفت"),
    "tr_m_rot212": dict(frame=Frame(1, 212, (-55, 310)), unit="m", layers=PLAIN, texts=("KORİDOR",), label="CONDUCTO"),
    "shape_only_m": dict(frame=Frame(1, -25, (80, 20)), unit="m", layers=PLAIN, texts=(), label="DUCT"),   # no circulation text at all
}


@pytest.fixture(scope="module", params=list(CORRIDORS))
def corridor(request, runner):
    c = CORRIDORS[request.param]
    spec = Spec(request.param, c["frame"], gas_layers=c["layers"], corridor_texts=c["texts"], riser_label=c["label"],
                riser_label_at=(24.0, 0.0))
    dxf, info = runner.drawing("corr-" + request.param, spec)
    res = runner.run("draw", "corr-" + request.param, dxf, c["unit"])
    return dict(c, res=res, spec=spec, dxf=dxf, name=request.param)


def test_corridor_with_riser_label_stays_circulation(corridor):
    regs = regions_with(corridor["res"]["_out"], corridor["label"])
    assert len(regs) == 1, regs
    assert regs[0]["kind"] in ROUTABLE, f"corridor carrying only a riser label became {regs[0]['kind']}: {regs[0]['notes']}"
    assert regs[0]["area_m2"] > 100


def test_corridor_overruled_label_is_reported(corridor):
    res = corridor["res"]
    items = shaft_items(res)
    assert len(items) == 1, [x["id"] for x in res["for_engineer"]]
    assert corridor["label"] in items[0]["note"]
    # the same item is kept in the plan and the workbook audit sheet
    assert "P-SHAFTLABEL" in (res["_out"] / "plan.json").read_text(encoding="utf-8")
    import openpyxl
    wb = openpyxl.load_workbook(res["files"]["xlsx"], read_only=True)
    text = " ".join(str(c) for row in wb["Audit"].iter_rows(values_only=True) for c in row if c is not None)
    assert "P-SHAFTLABEL" in text


def test_pipes_run_through_the_corridor(corridor):
    res, spec = corridor["res"], corridor["spec"]
    assert res["status"] == "done", res["message"]
    assert res["outlets"]["routed"] > 0
    net = load(res["_out"], "network.json")
    f = spec.frame
    hw, xs1 = spec.corridor_w / 2, spec.rooms_per_side * spec.room_w
    inside = 0
    for e in net["floors"]["F1"]["edges"]:
        pts = [f.inv(*p) for p in e["pts"]]
        if all(0 <= x <= xs1 and abs(y) <= hw + 0.05 for x, y in pts):
            inside += 1
    assert inside >= 5, "no pipe section runs along the corridor"


def test_every_marked_outlet_is_routed_or_listed_with_a_reason(corridor):
    """Outlet accounting on a rotated/offset drawing: routed + listed-as-not-routed must equal marked."""
    o = corridor["res"]["outlets"]
    assert o["routed"] + len(o["not_routed"]) == o["marked"], \
        f"{corridor['name']}: {o['routed']} routed of {o['marked']} marked, but {len(o['not_routed'])} listed as not routed ({corridor['res']['message']})"
    assert all(x.get("reason") for x in o["not_routed"])


# ---- a small closed room that carries only a shaft label stays a shaft ------------------------------------------
SHAFTS = {
    "shaft_m": dict(frame=Frame(), unit="m", layers=PLAIN, label="SHAFT", size=2.2),
    "riser_cm_rot215": dict(frame=Frame(100, 215, (40, 12)), unit="cm", layers=TR, label="RISER", size=2.4),
    "duct_mm_rot90": dict(frame=Frame(1000, 90, (-12, 7.5)), unit="mm", layers=MG, label="DUCT", size=3.0),
    "conducto_m": dict(frame=Frame(1, 140, (5, -9)), unit="m", layers=PLAIN, label="CONDUCTO", size=2.5),
    "arabic_cm": dict(frame=Frame(100, 0, (0, 0)), unit="cm", layers=MG, label="شفت", size=2.2),
}


@pytest.fixture(scope="module", params=list(SHAFTS))
def shaft(request, runner):
    c = SHAFTS[request.param]
    spec = Spec(request.param, c["frame"], gas_layers=c["layers"], annex_w=c["size"], annex_h=c["size"],
                annex_texts=(c["label"],))
    dxf, info = runner.drawing("shaft-" + request.param, spec)
    res = runner.run("draw", "shaft-" + request.param, dxf, c["unit"])
    return dict(c, res=res, spec=spec, info=info)


def test_small_room_with_only_a_shaft_label_stays_a_shaft(shaft):
    regs = regions_with(shaft["res"]["_out"], shaft["label"])
    assert len(regs) == 1 and regs[0]["kind"] == "shaft", regs
    assert shaft_items(shaft["res"]) == []          # nothing was overruled


def test_no_pipe_enters_the_shaft(shaft):
    res, spec = shaft["res"], shaft["spec"]
    assert res["status"] == "done", res["message"]
    x0, y0, x1, y1 = shaft["info"]["annex_box"]
    net = load(res["_out"], "network.json")
    for e in net["floors"]["F1"]["edges"]:
        for p in e["pts"]:
            x, y = spec.frame.inv(*p)
            assert not (x0 + 0.1 < x < x1 - 0.1 and y0 + 0.1 < y < y1 - 0.1), f"pipe point {p} inside the shaft"


LANGS = ["SCHACHT", "GAINE TECHNIQUE", "ŞAFT", "Installationsschacht"]


@pytest.mark.parametrize("label", LANGS, ids=["de", "fr", "tr", "de-long"])
def test_shaft_label_in_other_languages(runner, label):
    """The rule says the label may be in any language: a shaft closet labelled in German/French/Turkish is a shaft."""
    spec = Spec("lang", Frame(), gas_layers=PLAIN, annex_w=2.2, annex_h=2.2, annex_texts=(label,))
    dxf, _ = runner.drawing(f"lang{LANGS.index(label)}", spec)
    res = runner.run("questions", f"lang{LANGS.index(label)}", dxf, "m", stage="reading")
    regs = regions_with(res["_out"], label)
    assert len(regs) == 1 and regs[0]["kind"] == "shaft", f"{label!r} -> {[r['kind'] for r in regs]}"


# ---- edge cases the rule implies --------------------------------------------------------------------------------
@pytest.mark.parametrize("other", ["LOBBY", "CORRIDOR", "WARD", "TREATMENT"])
def test_small_room_with_shaft_label_and_other_evidence_stays_a_shaft_and_is_listed(runner, other):
    """Originally: 'only when nothing else says otherwise': a SMALL space that also carries circulation text or a
    room/department name is not a shaft either; the overruled label is reported (P-SHAFTLABEL).

    Re-expressed in task M (owner decision 2026-12-09: no case-by-case engine fixes; never silently wrong): the engine
    keeps such a small room a shaft (shaft_max_area_m2). The test asserts that current decision and that it is visible:
    exactly one P-SHAFTLABEL item names the region's texts, says it was kept as a shaft, and carries its place. A later
    change of the rule shows up as a change of this test."""
    spec = Spec("mix", Frame(100, 17, (3, 4)), gas_layers=TR, annex_w=4.0, annex_h=4.0, annex_texts=("SHAFT", other))
    name = f"mix-{other}"
    dxf, _ = runner.drawing(name, spec)
    res = runner.run("draw", name, dxf, "cm")
    regs = regions_with(res["_out"], "SHAFT")
    assert len(regs) == 1 and regs[0]["kind"] == "shaft", [r["kind"] for r in regs]
    items = shaft_items(res)
    assert len(items) == 1, f"4x4 m room with SHAFT + {other!r}: items {items}"
    assert "kept as a shaft" in items[0]["question"] and other in items[0]["note"] and items[0].get("where_m"), items[0]


def test_overrule_is_reported_once_and_does_not_leak_to_a_real_shaft(runner):
    """Corridor with a riser label AND a real shaft closet in the same drawing: one item, the closet stays a shaft."""
    spec = Spec("both", Frame(100, 63, (500, 500)), gas_layers=MG, corridor_texts=("CORRIDOR",), riser_label="RISER",
                riser_label_at=(24.0, 0.0), annex_w=2.2, annex_h=2.2, annex_texts=("SHAFT",))
    dxf, _ = runner.drawing("both", spec)
    res = runner.run("draw", "both", dxf, "cm")
    items = shaft_items(res)
    assert len(items) == 1 and "RISER" in items[0]["note"]
    assert regions_with(res["_out"], "SHAFT")[0]["kind"] == "shaft"
    assert regions_with(res["_out"], "RISER")[0]["kind"] in ROUTABLE
    assert res["status"] == "done"


def test_same_input_same_items(runner):
    """Determinism: the same drawing run twice gives the same engineering results."""
    spec = Spec("det", Frame(100, 37, (10, 10)), gas_layers=TR, corridor_texts=("CORRIDOR",), riser_label="RISER")
    dxf, _ = runner.drawing("det", spec)
    a = runner.run("draw", "det", dxf, "cm", run_tag="a")
    b = runner.run("draw", "det", dxf, "cm", run_tag="b")
    for f in ("network.json", "calculation.json"):
        assert (a["_out"] / f).read_bytes() == (b["_out"] / f).read_bytes(), f
    assert [x["id"] for x in a["for_engineer"]] == [x["id"] for x in b["for_engineer"]]
