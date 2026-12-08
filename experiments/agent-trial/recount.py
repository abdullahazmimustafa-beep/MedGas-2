"""Recount under the focused rule (owner, 2026-12-09): ask only what changes the result.

    python recount.py royal warith karbala      # needs work/<name>/{live,route}/ and work/<name>/trial.json
"""
import json
import pickle
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
W = HERE / "work"
sys.path.insert(0, str(next((W / "engine").glob("medgas-architect-*"))))
from score import crossed_regions, focused_questions     # noqa: E402


def recount(name):
    w = W / name
    reg = json.loads((w / "live" / "demand-registry.json").read_text(encoding="utf-8"))
    fam = json.loads((w / "live" / "understanding.json").read_text(encoding="utf-8"))["families"]
    trial = json.loads((w / "trial.json").read_text(encoding="utf-8"))
    pics = {(f["floor"], r): a for f in trial["floors"] for r, a in f["answers"].items()}
    state = pickle.loads((w / "route" / "state.pkl").read_bytes())
    net = json.loads((w / "route" / "network.json").read_text(encoding="utf-8"))
    crossed = crossed_regions(net, state["spaces"], kinds=("unlabelled",))
    q = focused_questions(reg, fam, pics, crossed)
    open_positions = sum(1 for d in reg if d.get("status") in ("ambiguous", "unresolved"))
    return {"drawing": name, "positions": len(reg), "open_positions": open_positions,
            "unnamed_rooms_crossed": sum(len(v) for v in crossed.values()),
            "answers": {"symbols": len(q["symbols"]), "department_labels": len(q["department_labels"]),
                        "department_unnamed_rooms": len(q["department_unnamed_rooms"]), "crossed_rooms": len(q["crossed_rooms"])},
            "cards": q["cards"], "symbols": q["symbols"], "labels": q["department_labels"]}


if __name__ == "__main__":
    rows = [recount(n) for n in sys.argv[1:]]
    (W / "recount.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    for r in rows:
        print(json.dumps({k: v for k, v in r.items() if k not in ("symbols", "labels")}, ensure_ascii=False))
        print("   symbols:", r["symbols"][:12]); print("   labels:", r["labels"][:20])
