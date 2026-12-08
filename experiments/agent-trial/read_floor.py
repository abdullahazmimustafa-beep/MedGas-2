"""Trial runner: read a drawing with the engine, then ask the agent about the rooms the code could not name.

    python read_floor.py <name> [--live]      # work/<name>.dxf -> work/<name>/{u,live,tiles,cache}/, work/<name>/trial.json

--live runs the engine's own agent tasks (symbol families, room labels) first; needs ANTHROPIC_API_KEY.
Throwaway code: no thresholds here are product decisions.
"""
from __future__ import annotations

import collections
import json
import pickle
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
WORK = HERE / "work"
sys.path.insert(0, str(next((WORK / "engine").glob("medgas-architect-*"))))

import ask_agent as A          # noqa: E402
import render_floor as RF      # noqa: E402
from score import count_questions, norm_label      # noqa: E402

MIN_AREA_M2 = 4.0
MAX_REGIONS = 40
CONFIDENT = 0.8


def read(name: str, live: bool) -> dict:
    from medgas_architect.understand.engine import understand
    out = WORK / name / ("live" if live else "u")
    if not (out / "state.pkl").exists():
        provider = None
        if live:
            from medgas_architect.agent import providers
            provider = providers.from_name("anthropic")
        understand(str(WORK / f"{name}.dxf"), str(out), provider=provider, maps=False)
    state = pickle.loads((out / "state.pkl").read_bytes())
    state["understanding"] = json.loads((out / "understanding.json").read_text(encoding="utf-8"))
    return state


def symbols_in_regions(state, floor_id):
    """region id -> {role or 'unread': count} for top-level symbols whose centre lies in the region."""
    space = state["spaces"][floor_id]; classes = state["classes"]; out = collections.defaultdict(collections.Counter)
    for b in state["drawing"].blocks:
        if b.depth:
            continue
        cx, cy = b.obb[0], b.obb[1]
        r = space.region_at(cx, cy)
        rid = getattr(r, "id", r)
        if rid:
            c = classes.get(b.family)
            out[rid][(c.role if c and c.role and c.status != "rejected" else None) or "other symbol"] += 1
    return out


def main(name: str, live: bool):
    t0 = time.time()
    state = read(name, live)
    d, f, kinds = state["drawing"], state["f"], A.load_kinds()
    res = {"drawing": name, "live_engine_agent": live, "floors": [], "errors": []}
    for fl in state["floors"]:
        if str(getattr(fl, "auxiliary", "False")) == "True" or fl.id not in state["spaces"]:
            continue
        space = state["spaces"][fl.id]
        regs = {i: r for i, r in space.regions.items() if r.area_m2 >= MIN_AREA_M2 and r.kind != "outside"}
        ask_ids = [i for i, r in regs.items() if r.kind == "unlabelled"]
        syms = symbols_in_regions(state, fl.id)
        tiles = RF.make_tiles(fl.bbox, MAX_REGIONS, [(i, *regs[i].centroid) for i in ask_ids])
        answers, rejected = {}, 0
        for n, tile in enumerate(tiles):
            png = WORK / name / "tiles" / f"{fl.id}-{n:02d}.png"; png.parent.mkdir(parents=True, exist_ok=True)
            if not png.exists():
                RF.render(tile, d, space, f, png)
            table = [{"region": i, "area_m2": round(regs[i].area_m2, 1), "symbols_inside": dict(syms.get(i, {}))} for i in tile["regions"]]
            reply = A.ask(png, table, kinds, A.MODEL, WORK / name / "cache")
            if isinstance(reply, dict) and "error" in reply:
                res["errors"].append({"floor": fl.id, "tile": n, "error": reply["error"]}); continue
            ok, bad = A.validate_reply(reply, {i: 1 for i in tile["regions"]}, kinds)
            rejected += len(bad)
            answers.update({it["region"]: it for it in ok})
        by = collections.Counter(r.kind for r in regs.values())
        conf = {i: a for i, a in answers.items() if a["kind"] != "unknown" and a["confidence"] >= CONFIDENT}
        left = [{"region": i, "label": ""} for i in ask_ids if i not in conf]
        res["floors"].append({"floor": fl.id, "name": fl.name, "regions": len(regs), "code_kinds": dict(by),
                              "asked": len(ask_ids), "tiles": len(tiles), "answered": len(answers), "rejected_items": rejected,
                              "agent_confident": len(conf), "agent_kinds": dict(collections.Counter(a["kind"] for a in conf.values())),
                              "left_unnamed": len(left), "answers": answers})
    u = state["understanding"]
    res["families_by_status"] = dict(collections.Counter(v["status"] for v in u["families"].values()))
    res["symbol_instances_by_status"] = u["preflight"]["symbol_instances_by_status"]
    res["unknown_room_labels"] = u["agent"].get("unknown_room_labels")
    res["engine_agent_log"] = [{k: (len(v) if isinstance(v, list) else v) for k, v in e.items()} for e in u["agent"]["log"]]
    res["seconds_this_run"] = round(time.time() - t0, 1)
    (WORK / name / "trial.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    for fl in res["floors"]:
        print(fl["floor"], fl["name"], "regions", fl["regions"], "asked", fl["asked"], "confident", fl["agent_confident"],
              "left", fl["left_unnamed"], "rejected", fl["rejected_items"], fl["agent_kinds"])
    print("errors", len(res["errors"]), "seconds", res["seconds_this_run"])


if __name__ == "__main__":
    main(sys.argv[1], "--live" in sys.argv)
