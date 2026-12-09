"""The questions job: the picture cards the engineer answers, before a draw (reading) or after it (crossing).

    reading   the engine reads the drawing (nothing is planned or drawn) and asks about what it could not settle;
    crossing  from a draw run (spec "from_run"): the rooms its drafted pipes cross that nobody has named. The picture task
              is asked for those rooms first, so that only what is still open becomes a card.

Cards and pictures are written into this job's own run folder (questions.json, questions/<id>.png); the draw run it
starts from is only read. The agent follows the spec's "agent" field like a draw; its key and model come from the
environment only.
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path

STAGES = ("reading", "crossing")


def _project(spec):
    project = {"hospital_beds": int(spec["beds"])} if spec.get("beds") else {}
    if spec.get("answers"):
        from medgas_architect.answers import load_answers, to_project
        project = to_project(load_answers(spec["answers"]), project)
    return project


def _pending(out):
    req = Path(out) / "agent-requests"
    return len(list(req.glob("*.json"))) if req.exists() else 0


def _reading(spec, out, provider, project):
    from medgas_architect import questions as Q
    from medgas_architect.pipeline import run
    from medgas_architect.understand.engine import load_state
    r = run(str(spec["drawing"]), out, unit=spec["unit"], project=project, provider=provider, stop_after="understand",
            cache_dir=spec.get("cache_dir") or None, maps=False, equipment=False)
    model = r["understanding"]
    state = load_state(out)
    if _marked(spec, state, project):
        # final review I1: a marked drawing is routed from its marks (the draw decides the mode the same way), so a
        # reading card could change nothing: none is built
        return [], state, int((model.get("agent") or {}).get("live_calls") or 0), MARKED, model
    cards = Q.build_cards("reading", state, model)
    return cards, state, int((model.get("agent") or {}).get("live_calls") or 0), None, model


MARKED = "The drawing is marked: positions come from the marks, so there is nothing to ask before the draw."


def _marked(spec, state, project):
    """True when the draw will route this drawing in equipment mode: the engine's own test (pipeline, mode "auto"), a
    terminal unit on a gas layer read by the equipment reader with the rule book's gas overrides."""
    from medgas_architect.pipeline import _read_marks
    from medgas_architect.rules import load_rules
    return bool(_read_marks(str(spec["drawing"]), state, load_rules(project.get("rules_file"))).terminals)


def _crossing(spec, out, provider, project):
    from medgas_architect import questions as Q
    from medgas_architect.understand.engine import ask_pictures, load_state
    src = Path(spec["from_run"])
    if not (src / "network.json").is_file() or not (src / "state.pkl").is_file():
        raise FileNotFoundError(f"{src} is not a finished draw run (network.json or state.pkl is missing)")
    if (src / "agent-decisions.json").is_file() and not (out / "agent-decisions.json").exists():
        shutil.copyfile(src / "agent-decisions.json", out / "agent-decisions.json")      # earlier answers are replayed, not paid for again
    state = load_state(src)
    model = json.loads((src / "understanding.json").read_text(encoding="utf-8"))
    network = json.loads((src / "network.json").read_text(encoding="utf-8"))
    res = ask_pictures(state, Q.crossed_unsettled(network, state["spaces"]), out, provider=provider, project=project)
    asked = {(e["floor"], e["region"]) for e in res["entries"]}
    model["pictures"] = [p for p in model.get("pictures") or [] if (p["floor"], p["region"]) not in asked] + res["entries"]
    return Q.build_cards("crossing", state, model, network), state, res["calls"], None, model


def run_questions(spec, out):
    from medgas_architect import questions as Q
    from medgas_architect.api import _provider
    stage = spec.get("stage")
    if stage not in STAGES:
        raise ValueError(f"unknown stage {stage!r}; expected one of {', '.join(STAGES)}")
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    provider, note = _provider(spec.get("agent") or "none")
    project = _project(spec)
    cards, state, calls, why_none, model = (_reading if stage == "reading" else _crossing)(spec, out, provider, project)
    Q.write_questions(cards, out, state=state, stage=stage)
    try:
        (out / "state.pkl").unlink()                  # the working state is not part of the result
    except OSError:
        pass
    doc = json.loads((out / "questions.json").read_text(encoding="utf-8"))
    agent = {"used": provider is not None, "calls": calls, "pending_requests": _pending(out)}
    if note:
        agent["note"] = note
    res = {"status": "questions" if cards else "none", "stage": stage, "cards": len(cards), "file": "questions.json",
           "summary": doc["summary"], "agent": agent,
           "message": f"{len(cards)} question(s) to answer." if cards else (why_none or "Nothing to ask: every position could be settled from the drawing.")}
    items = _answered_again(cards, spec)
    if items is not None:
        res["for_engineer"] = items
        if items:
            res["message"] += f" {len(items)} item(s) to check: a card asks again about something already answered."
    orphans = _orphans(model)
    if orphans:                                   # final review I2: answers that no longer match the drawing are shown
        res["for_engineer"] = (res.get("for_engineer") or []) + orphans
        res["message"] += f" {len(orphans)} answer(s) no longer match the drawing and were not applied."
    return res


def _orphans(model):
    """Final review I2: I-ORPHAN items for the answers the reading did not apply (engine 4.0 and later; none before)."""
    try:
        from medgas_architect.validate.invariants import orphan_items
    except ImportError:
        return []
    return orphan_items(((model or {}).get("answers") or {}).get("orphans"))


def _answered_again(cards, spec):
    """Engine 4.0 task M (I-ANSWERS): items for the cards that ask about a subject the answers file already answers.
    None with an engine that has no such check (older bundles)."""
    try:
        from medgas_architect.validate.invariants import check_answers
    except ImportError:
        return None
    answers = None
    if spec.get("answers"):
        from medgas_architect.answers import load_answers
        answers = load_answers(spec["answers"])
    return check_answers(cards, answers)
