"""Counting what would be left for the engineer, under the spec's grouping (one answer per kind of thing)."""
from __future__ import annotations

import re


def norm_label(text: str) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip().casefold()


def count_questions(unknown: list[dict]) -> int:
    """One question per distinct normalised label; every unnamed region is its own question."""
    labels = {norm_label(u.get("label")) for u in unknown}
    named = len(labels - {""})
    unnamed = sum(1 for u in unknown if not norm_label(u.get("label")))
    return named + unnamed


def summarise(work, names):
    """One row per drawing from work/<name>/trial.json and the two understanding.json files (code only / with the
    engine's own agent tasks)."""
    import collections
    import json
    from pathlib import Path
    clinical = set(json.loads((Path(__file__).resolve().parent / "kinds.json").read_text(encoding="utf-8"))["clinical"])
    rows = []
    for name in names:
        w = Path(work) / name
        t = json.loads((w / "trial.json").read_text(encoding="utf-8"))
        live = json.loads((w / "live" / "understanding.json").read_text(encoding="utf-8"))
        base = json.loads((w / "u" / "understanding.json").read_text(encoding="utf-8")) if (w / "u" / "understanding.json").exists() else None
        ag = live["agent"]
        answers = [a for f in t["floors"] for a in f["answers"].values()]
        matter = [a for a in answers if (a["kind"] in clinical or a["kind"] == "prohibited") and a["confidence"] < 0.8]
        labels = ag.get("accepted_room_label_decisions", {})
        fams = ag.get("accepted_family_decisions", {})
        left_fams = sum(1 for v in live["families"].values() if v["status"] in ("unread", "candidate_geometry", "candidate_agent", "conflict") and v["count"] >= 2)
        rows.append({
            "drawing": name, "floors": len(t["floors"]), "regions": sum(f["regions"] for f in t["floors"]),
            "unnamed_asked": sum(f["asked"] for f in t["floors"]), "tiles": sum(f["tiles"] for f in t["floors"]),
            "picture_confident": sum(f["agent_confident"] for f in t["floors"]),
            "picture_says_unknown": sum(1 for a in answers if a["kind"] == "unknown"),
            "picture_rejected_items": sum(f["rejected_items"] for f in t["floors"]), "api_errors": len(t["errors"]),
            "unnamed_that_matter_unsure": len(matter),
            "labels_asked": len(labels), "labels_cannot_tell": sum(1 for v in labels.values() if v.get("decision") == "cannot_tell"),
            "labels_high": sum(1 for v in labels.values() if v.get("confidence") == "high" and v.get("decision") != "cannot_tell"),
            "families_asked": len(fams), "families_high": sum(1 for v in fams.values() if v.get("confidence") == "high"),
            "families_left_repeated": left_fams,
            "symbols_unread_before": (base or {}).get("preflight", {}).get("symbol_instances_by_status", {}).get("unread"),
            "symbols_unread_after": live["preflight"]["symbol_instances_by_status"].get("unread", 0),
            "demands_unresolved_before": (base or {}).get("preflight", {}).get("demands_by_status", {}).get("unresolved"),
            "demands_unresolved_after": live["preflight"]["demands_by_status"].get("unresolved", 0),
            "engine_agent_calls": ag.get("live_calls"), "engine_agent_rejected": sum(len(e.get("rejected") or []) for e in ag["log"]),
            "questions_estimate": len(matter) + sum(1 for v in labels.values() if v.get("decision") == "cannot_tell" or v.get("confidence") != "high") + left_fams,
        })
    return rows


if __name__ == "__main__":
    import json
    import sys
    from pathlib import Path
    for r in summarise(Path(__file__).resolve().parent / "work", sys.argv[1:]):
        print(json.dumps(r, ensure_ascii=False))
