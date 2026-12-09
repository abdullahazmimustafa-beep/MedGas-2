"""4.0: the picture task, what kind of room is each numbered region (fake provider, no network)."""
import json
import ezdxf
from hypothesis import given, settings, strategies as st
from helpers import PROJECT
from synthetic import make_floor
from medgas_architect.agent.exchange import validate_reply, Exchange
from medgas_architect.agent import providers as PV
from medgas_architect.understand import region_pictures as RP
from medgas_architect.understand.engine import understand, load_state

SPEC = {"rooms_per_side": 3}


class PictureProvider:
    """Answers the picture task: 'ward' for every region, with the confidence given per region id (default 0.95)."""
    def __init__(self, conf=None, kind="ward"):
        self.conf, self.kind, self.calls = conf or {}, kind, []

    def __call__(self, task, prompt, request):
        self.calls.append((task, prompt, request))
        if task != "region_kind":
            return {"contract": "1.0", "task": task, "request_id": request["request_id"],
                    "items": [{"ref": it["id"], "decision": "cannot_tell", "confidence": "low", "why": "test"} for it in request["items"]]}
        return {"contract": "1.0", "task": task, "request_id": request["request_id"],
                "items": [{"ref": it["id"], "decision": self.kind, "confidence": self.conf.get(it["id"], 0.95), "why": "test"}
                          for it in request["items"]]}


def _drawing(tmp_path, drop=("WARD 1", "WARD 3")):
    p = tmp_path / "floor.dxf"
    make_floor(str(p), SPEC)
    doc = ezdxf.readfile(str(p))
    for t in list(doc.modelspace().query("TEXT")):
        if t.dxf.text in drop:
            doc.modelspace().delete_entity(t)
    doc.saveas(str(p))
    return p


def _run(p, out, provider=None, project=None):
    pr = dict(PROJECT, **(project or {}))
    model = understand(str(p), str(out), unit="m", project=pr, provider=provider, maps=False)
    return model, load_state(out)


def _unsettled(S0):
    return sorted({x.region for x in S0["demands"] if x.status in ("unresolved", "ambiguous")})


# ---- reply contract ----
def _reply(**kw):
    item = dict({"ref": "R1", "decision": "ward", "confidence": 0.9, "why": "test"}, **kw)
    return {"contract": "1.0", "task": "region_kind", "request_id": "abcdefgh", "items": [item]}


def test_reply_with_unknown_region_kind_or_confidence_is_rejected():
    assert list(validate_reply("region_kind", "k", _reply(), {"R1"})[0]) == ["R1"]
    for bad in (_reply(decision="spaceship"), _reply(confidence=1.7), _reply(confidence=-0.1),
                _reply(confidence="high"), _reply(confidence=True)):
        acc, rej = validate_reply("region_kind", "k", bad, {"R1"})
        assert acc == {} and rej, bad
    acc, rej = validate_reply("region_kind", "k", _reply(ref="R9"), {"R1"})
    assert acc == {} and "unknown ref" in rej[0]["reason"]
    # a number is not a confidence for the other tasks
    other = _reply(); other["task"] = "room_department"; other["items"][0]["decision"] = "ward"
    assert validate_reply("room_department", "k", other, {"R1"})[0] == {}


def test_contract_kinds_match_the_engine_kinds():
    from medgas_architect.agent.exchange import SCHEMA
    assert SCHEMA["x-allowed-decisions"]["region_kind"] == RP.KINDS
    assert "number 0 to 1" in PV.system_prompt("region_kind", RP.PROMPT)


# ---- the task inside understand ----
def test_confident_answer_becomes_an_agent_override_and_weak_one_only_a_suggestion(tmp_path):
    p = _drawing(tmp_path)
    _, S0 = _run(p, tmp_path / "u0")
    ids = _unsettled(S0)
    assert len(ids) >= 2
    weak = ids[-1]
    fp = PictureProvider({weak: 0.5})
    model, S1 = _run(p, tmp_path / "u1", fp)
    assert [c[0] for c in fp.calls].count("region_kind") >= 1
    fid = next(iter(S1["spaces"]))
    reg = S1["spaces"][fid].regions
    pics = {x["region"]: x for x in model["pictures"]}
    assert set(pics) >= set(ids)
    assert all(set(x) == {"floor", "region", "kind", "confidence", "reason", "applied"} for x in model["pictures"])
    confident = [i for i in ids if i != weak]
    for i in confident:
        assert pics[i]["applied"] is True and reg[i].kind == "clinical" and reg[i].department == "ward"
        assert "agent" in reg[i].department_basis
    assert pics[weak]["applied"] is False and pics[weak]["kind"] == "ward" and pics[weak]["confidence"] == 0.5
    assert reg[weak].kind == S0["spaces"][fid].regions[weak].kind == "unlabelled"
    # demands were recomputed once with the answers
    assert [x for x in S1["demands"] if x.region == confident[0] and x.status != "unresolved"]
    assert (tmp_path / "u1" / "vision" / "regions" / f"{fid}-00.png").exists()
    saved = json.loads((tmp_path / "u1" / "understanding.json").read_text())
    assert saved["pictures"] == model["pictures"]


def test_unknown_answer_is_kept_but_not_applied(tmp_path):
    p = _drawing(tmp_path)
    model, S = _run(p, tmp_path / "u", PictureProvider(kind="unknown"))
    assert model["pictures"] and all(x["kind"] == "unknown" and x["applied"] is False for x in model["pictures"])


def test_replay_uses_cache_without_provider(tmp_path):
    p = _drawing(tmp_path)
    m1, _ = _run(p, tmp_path / "u1", PictureProvider({"R1": 0.4}))
    assert m1["pictures"]
    run2 = tmp_path / "u2"; run2.mkdir()
    (run2 / "agent-decisions.json").write_text((tmp_path / "u1" / "agent-decisions.json").read_text())
    m2, _ = _run(p, run2, None)
    assert m2["pictures"] == m1["pictures"]
    assert m2["agent"]["live_calls"] == 0
    assert m2["registry_summary"] == m1["registry_summary"]


def test_without_provider_nothing_changes_and_the_request_is_recorded(tmp_path):
    p = _drawing(tmp_path)
    m0, S0 = _run(p, tmp_path / "u0")
    asked = _unsettled(S0)
    assert [x["region"] for x in m0["pictures"]] == asked and asked
    assert all(x["kind"] is None and x["confidence"] is None and x["reason"] is None and x["applied"] is False
               for x in m0["pictures"])
    assert list((tmp_path / "u0" / "agent-requests").glob("region_kind-*.json"))


def test_engineer_answer_wins_over_the_agent(tmp_path):
    from medgas_architect.answers import signature_of
    p = _drawing(tmp_path)
    _, S0 = _run(p, tmp_path / "u0")
    fid = next(iter(S0["spaces"])); name = next(fl.name for fl in S0["floors"] if fl.id == fid)
    rid = _unsettled(S0)[0]
    eng = {fid: {rid: {"kind": "prohibited", "by": "engineer", "signature": signature_of(S0["spaces"][fid].regions[rid], name, S0["f"])}}}
    model, S1 = _run(p, tmp_path / "u1", PictureProvider(), {"region_overrides": eng})
    assert S1["spaces"][fid].regions[rid].kind == "prohibited"
    assert rid not in {x["region"] for x in model["pictures"]}


def test_weak_answers_are_replayed_too_and_agent_calls_are_one_per_picture(tmp_path):
    p = _drawing(tmp_path)
    fp = PictureProvider()
    _run(p, tmp_path / "u", fp)
    assert sum(1 for c in fp.calls if c[0] == "region_kind") == 1
    assert fp.calls[-1][2]["image"]["media_type"] == "image/png"
    _, imgs = PV.split_images(fp.calls[-1][2])
    assert len(imgs) == 1


# ---- tiles ----
@settings(max_examples=60, deadline=None)
@given(st.lists(st.tuples(st.floats(-500, 500), st.floats(-500, 500)), min_size=0, max_size=300),
       st.floats(0.5, 20))
def test_tiles_hold_at_most_40_regions_and_ratio_at_most_3(centres, margin):
    regs = [(f"R{i}", x, y) for i, (x, y) in enumerate(centres)]
    tiles = RP.make_tiles(regs, margin=margin)
    assert sorted(i for t in tiles for i in t["regions"]) == sorted(r[0] for r in regs)
    by_id = {r[0]: r for r in regs}
    for t in tiles:
        assert 0 < len(t["regions"]) <= 40
        xs = [by_id[i][1] for i in t["regions"]]; ys = [by_id[i][2] for i in t["regions"]]
        w, h = max(xs) - min(xs) + 2 * margin, max(ys) - min(ys) + 2 * margin
        assert max(w, h) / min(w, h) <= 3.0 + 1e-9 or len(t["regions"]) == 1
    assert tiles == RP.make_tiles(list(reversed(regs)), margin=margin)


def test_tiles_end_for_degenerate_input():
    same = [(f"R{i}", 5.0, 5.0) for i in range(130)]
    tiles = RP.make_tiles(same, margin=1.0)
    assert sum(len(t["regions"]) for t in tiles) == 130 and all(len(t["regions"]) <= 40 for t in tiles)
    assert [t["regions"] for t in RP.make_tiles([("R1", 0, 0)])] == [["R1"]]
    assert RP.make_tiles([]) == []
    line = [(f"R{i}", float(i), 0.0) for i in range(100)]          # a thin strip: cut until it is no longer long and thin
    assert all(len(t["regions"]) <= 40 for t in RP.make_tiles(line, margin=0.0))


# ---- review round 1 ----
def test_every_asked_region_has_an_entry_even_when_the_reply_leaves_it_out(tmp_path):
    p = _drawing(tmp_path)
    _, S0 = _run(p, tmp_path / "u0")
    asked = _unsettled(S0)

    class Partial(PictureProvider):
        def __call__(self, task, prompt, request):
            r = super().__call__(task, prompt, request)
            if task == "region_kind":
                r["items"] = r["items"][:1]
            return r
    model, _ = _run(p, tmp_path / "u1", Partial())
    assert sorted(x["region"] for x in model["pictures"]) == asked
    assert sorted(x["kind"] is None for x in model["pictures"]) == [False, True]


def test_invalid_recalled_answer_is_skipped_and_never_applied(tmp_path):
    p = _drawing(tmp_path)
    m1, S1 = _run(p, tmp_path / "u1", PictureProvider())
    cache = json.loads((tmp_path / "u1" / "agent-decisions.json").read_text())
    cache = {"_items": cache["_items"]}                # only the per-region memory is left; no cached reply to re-ask
    mem = cache["_items"]["region_kind"]
    keys = sorted(mem)
    mem[keys[0]]["item"]["decision"] = "cannot_tell"
    for k in keys[1:]:
        mem[k]["item"]["confidence"] = "high"
    run2 = tmp_path / "u2"; run2.mkdir()
    (run2 / "agent-decisions.json").write_text(json.dumps(cache))
    m2, S2 = _run(p, run2, None)                       # must not raise
    assert m2["pictures"] and all(x["kind"] is None and x["applied"] is False for x in m2["pictures"])
    fid = next(iter(S2["spaces"]))
    assert all(S2["spaces"][fid].regions[x["region"]].kind == "unlabelled" for x in m2["pictures"])
    assert [e for e in m2["agent"]["log"] if e.get("task") == "region_kind" and e.get("status") == "recalled_item_rejected"]


def test_tiles_of_boxes_hold_at_most_40_regions_and_ratio_at_most_3():
    box = st.tuples(st.floats(-500, 500), st.floats(-500, 500), st.floats(0, 40), st.floats(0, 40))

    @settings(max_examples=60, deadline=None)
    @given(st.lists(box, min_size=0, max_size=250), st.floats(0.5, 20))
    def prop(boxes, margin):
        regs = [(f"R{i}", x, y, x + w, y + h) for i, (x, y, w, h) in enumerate(boxes)]
        tiles = RP.make_tiles(regs, margin=margin)
        assert sorted(i for t in tiles for i in t["regions"]) == sorted(r[0] for r in regs)
        by_id = {r[0]: r for r in regs}
        for t in tiles:
            rs = [by_id[i] for i in t["regions"]]
            assert 0 < len(rs) <= 40
            w = max(r[3] for r in rs) - min(r[1] for r in rs) + 2 * margin
            h = max(r[4] for r in rs) - min(r[2] for r in rs) + 2 * margin
            assert max(w, h) / min(w, h) <= 3.0 + 1e-9 or len(rs) == 1
            assert tuple(t["bbox"]) == (min(r[1] for r in rs) - margin, min(r[2] for r in rs) - margin,
                                        max(r[3] for r in rs) + margin, max(r[4] for r in rs) + margin)
    prop()


def test_regions_that_fit_one_picture_are_not_split():
    grid = [(f"R{i}", (i % 6) * 10.0, (i // 6) * 10.0, (i % 6) * 10.0 + 5, (i // 6) * 10.0 + 5) for i in range(36)]
    tiles = RP.make_tiles(grid, margin=1.0)
    assert len(tiles) == 1 and len(tiles[0]["regions"]) == 36
    assert len(RP.make_tiles(grid + [(f"X{i}", 20.0, 20.0, 25.0, 25.0) for i in range(5)], margin=1.0)) >= 2


def test_a_picture_that_cannot_be_drawn_does_not_stop_understand(tmp_path, monkeypatch):
    p = _drawing(tmp_path)
    def boom(*a, **k):
        raise RuntimeError("odd geometry")
    monkeypatch.setattr(RP, "render", boom)
    fp = PictureProvider()
    model, S = _run(p, tmp_path / "u", fp)
    assert model["pictures"] and all(x["kind"] is None and x["applied"] is False for x in model["pictures"])
    assert not [c for c in fp.calls if c[0] == "region_kind"]
    fails = [e for e in model["agent"]["log"] if e.get("task") == "region_kind" and e.get("status") == "render_failed"]
    assert fails and fails[0]["floor"] and "odd geometry" in fails[0]["error"] and "tile" in fails[0]


def test_apply_picture_answers_needs_the_unit_factor(tmp_path):
    import inspect
    assert inspect.signature(RP.apply_picture_answers).parameters["f"].default is inspect.Parameter.empty
