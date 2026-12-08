"""The finished run a recalculation starts from: the bundle's state, plan and network, and the fixed markers
(riser, source, valve boxes, outlets) of every floor, exactly where the bundle put them."""
from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path

from .reader import Anchor


MODES = ("equipment", "auto-planned")


def run_mode(run_dir):
    """How the engine made the run: "equipment" (routed from the engineer's marks) or "auto-planned" (planned by the engine).
    Read from the run, never guessed: plan.json says "equipment" only for a marked drawing (the automatic planner writes no
    mode there, as in the engine's own resume step), and job-result.json["mode"], when the run has one, must agree."""
    run_dir = Path(run_dir)
    P = json.loads((run_dir / "plan.json").read_text())
    jr = run_dir / "job-result.json"
    recorded = None
    if jr.is_file():
        try:
            recorded = json.loads(jr.read_text(encoding="utf-8")).get("mode")
        except (OSError, ValueError):
            recorded = None
    planned = P.get("mode")
    if planned is not None and planned not in MODES:
        raise RuntimeError(f"unknown run mode {planned!r} in plan.json (expected one of {', '.join(MODES)})")
    mode = planned or "auto-planned"
    if recorded in MODES and recorded != mode:
        raise RuntimeError(f"the run's files contradict each other about how it was made: plan.json says {mode}, job-result.json says {recorded}")
    return mode


def load_run(run_dir, project=None):
    """(state, plan, network, rule book) of a finished run, rebuilt as the bundle itself rebuilds them.
    The rule book is None for an auto-planned run: that run was sized without one, and so is its recalculation."""
    from medgas_architect.understand.engine import load_state
    from medgas_architect.generate.router import Network
    from medgas_architect.rules import load_rules
    run_dir = Path(run_dir); project = dict(project or {})
    state = load_state(run_dir)
    P = json.loads((run_dir / "plan.json").read_text())
    nj = json.loads((run_dir / "network.json").read_text())
    tup = lambda v: tuple(v) if isinstance(v, list) else v
    N = Network(floors=nj["floors"], risers={k: dict(v, xy=tuple(v["xy"])) for k, v in nj["risers"].items()},
                gas_offsets={k: tuple(v) for k, v in nj["gas_offsets"].items()}, f=nj["f"],
                source={k: tup(v) for k, v in nj["source"].items()})
    for fn in N.floors.values():
        for e in fn["edges"]:
            e["pts"] = [tuple(p) for p in e["pts"]]
        if fn.get("root"):
            fn["root"] = tuple(fn["root"])
    if run_mode(run_dir) != "equipment":
        return state, P, N, None
    book = load_rules(project.get("rules_file"))
    was = (P.get("rule_book") or {}).get("active")
    if was is not None and was != [r.id for r in book.active]:
        raise RuntimeError("the rule book differs from the one the run used; recalculate with the same bundle and rules")
    return state, P, N, book


def anchors_by_floor(state, P, N):
    """{floor id: [Anchor]}: every planned outlet at its connection point, every valve box at its point on the
    network, the floor's riser, and the source on its floor."""
    dem = {x.id: x for x in state["demands"]}
    out = defaultdict(list)
    for z in P["zones"]:
        fid = z["floor"]
        xy = z.get("avsu_cell_xy") or z.get("avsu_xy")
        if xy:
            out[fid].append(Anchor("box", z["id"], (float(xy[0]), float(xy[1])), z["id"]))
        for d in z["demands"]:
            x = dem[d]
            out[fid].append(Anchor("outlet", d, (float(x.xy[0]), float(x.xy[1])), z["id"]))
    for fid, r in N.risers.items():
        out[fid].append(Anchor("riser", fid, (float(r["xy"][0]), float(r["xy"][1])), None))
    sf = (P.get("source") or {}).get("floor")
    if sf and N.source.get("cell_xy"):
        s = N.source["cell_xy"]
        out[sf].append(Anchor("source", "SOURCE", (float(s[0]), float(s[1])), None))
    return {k: sorted(v, key=lambda a: (a.kind, str(a.id))) for k, v in out.items()}


def floor_finder(state):
    """point -> floor id (the bundle's own rule: the floor whose frame holds the point), or None."""
    floors = [x for x in state["floors"] if not (x.auxiliary is True or x.auxiliary == "True") and x.id in state["spaces"]]

    def floor_of(p):
        for fl in floors:
            if fl.bbox[0] <= p[0] <= fl.bbox[2] and fl.bbox[1] <= p[1] <= fl.bbox[3]:
                return fl.id
        return None
    return floor_of
