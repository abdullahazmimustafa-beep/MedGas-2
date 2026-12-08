"""v2.1: validators read only the MGA-* entities of the exported DXF by streaming, so a 500 MB hospital drawing
does not have to be loaded whole (the held-out run was killed for memory at validation)."""
import ezdxf
from helpers import full_run
from medgas_architect.verify.mga_reader import load_mga


def test_streamed_mga_entities_equal_the_full_read():
    truth, r = full_run({"rooms_per_side": 3})
    full = ezdxf.readfile(str(r["dxf"])).modelspace()
    small = load_mga(str(r["dxf"])).modelspace()
    def sig(msp):
        out = []
        for e in msp:
            if not e.dxf.layer.startswith("MGA-"):
                continue
            t = e.dxftype()
            if t == "LINE": out.append((t, e.dxf.layer, round(e.dxf.start.x, 6), round(e.dxf.start.y, 6), round(e.dxf.end.x, 6), round(e.dxf.end.y, 6)))
            elif t == "CIRCLE": out.append((t, e.dxf.layer, round(e.dxf.center.x, 6), round(e.dxf.center.y, 6)))
            elif t == "TEXT": out.append((t, e.dxf.layer, e.dxf.text, round(e.dxf.insert.x, 6), round(e.dxf.insert.y, 6)))
            elif t == "POINT": out.append((t, e.dxf.layer, round(e.dxf.location.x, 6), round(e.dxf.location.y, 6)))
            elif t == "LWPOLYLINE": out.append((t, e.dxf.layer, tuple((round(p[0], 6), round(p[1], 6)) for p in e.get_points())))
        return sorted(out)
    a, b = sig(full), sig(small)
    assert a and a == b
    assert all(e.dxf.layer.startswith("MGA-") for e in small)


def test_resume_after_export_reproduces_the_full_run():
    import json, os
    from medgas_architect.pipeline import resume_after_export
    truth, r = full_run({"rooms_per_side": 3})
    out = os.path.dirname(str(r["dxf"]))
    before = json.load(open(os.path.join(out, "calculation.json")))
    rr = resume_after_export(os.path.join(os.path.dirname(out), "floor.dxf"), out, project={"programme": {"approved": True}}, maps=False)
    assert rr["validation"]["summary"]["connection_rate"] == r["validation"]["summary"]["connection_rate"]
    assert rr["independent"]["summary"] == r["independent"]["summary"]
    after = json.load(open(os.path.join(out, "calculation.json")))
    sig = lambda C: {g: sorted((r["from"], r["to"], r["flow_lpm"], r.get("diameter_mm"), r.get("drop")) for r in gv["rows"])
                     for g, gv in C["gases"].items()}
    assert sig(after) == sig(before)                       # same sections, flows, diameters and losses
    assert {g: (gv.get("worst_path") or {}).get("total") for g, gv in after["gases"].items()} == \
           {g: (gv.get("worst_path") or {}).get("total") for g, gv in before["gases"].items()}


def test_resume_from_plan_gives_the_same_design():
    import json, os
    from medgas_architect.pipeline import run
    truth, r = full_run({"rooms_per_side": 3})
    out = os.path.dirname(str(r["dxf"]))
    arch = os.path.join(os.path.dirname(out), "floor.dxf")
    before = open(os.path.join(out, "network.json")).read()
    pr = {"programme": {"approved": True, "source": "synthetic test"}, "source": {"floor": "F1", "xy": list(truth["source"])}}
    rr = run(arch, out, unit="m", project=pr, maps=False, resume_from="plan")
    assert open(os.path.join(out, "network.json")).read() == before
    assert rr["validation"]["summary"]["connection_rate"] == r["validation"]["summary"]["connection_rate"]
