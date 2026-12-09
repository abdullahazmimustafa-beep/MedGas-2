"""The engineer's answers, keyed by question id (questions.py), turned into the reader's and calculation's answers.

File: {"format": "medgas-takeoff-answers/1", "answers": {question id: {"value": ..., "targets": [...]}}}.
``targets`` are copied from the question (layer names, text handles, symbol handles, node ids ...): an answer is
applied to exactly those. After the run, ``not_applied`` lists every answer whose targets no longer exist in the
drawing (the question no longer exists): it changed nothing.
"""
from __future__ import annotations

import json
from pathlib import Path

FORMAT = "medgas-takeoff-answers/1"


def load(path):
    if not path:
        return {"format": FORMAT, "answers": {}}
    doc = json.loads(Path(path).read_text(encoding="utf-8"))
    if doc.get("format") != FORMAT:
        raise ValueError("%s: format must be %r" % (path, FORMAT))
    return doc


def from_questions(questions, choose="recommended"):
    """An answers document answering the given questions with their recommended option (development and tests)."""
    out = {}
    for q in questions:
        v = q.get(choose)
        if v is None:
            continue
        out[q["id"]] = {"value": v, "targets": list(q["targets"])}
    return {"format": FORMAT, "answers": out}


def apply(doc):
    """{question id: answer} -> the answers dict reader.read / pipes.networks / calc.calculate take."""
    a = {"layers": {}, "conflicts": {}, "line_gas": {}, "label_use": {}, "attach": {}, "sources": {}, "symbols": {},
         "departments_by_box": {}, "diameters": {}}
    for qid, ans in sorted(doc.get("answers", {}).items()):
        kind, _, key = qid.partition("|")
        v, targets = ans.get("value"), ans.get("targets") or []
        if kind == "layer_gas":
            for layer in targets:
                a["layers"][layer] = None if v == "not_gas" else {"gas": v["gas"], "diameter_mm": v.get("diameter_mm")}
        elif kind == "colour_conflict":
            for cid in targets:
                a["conflicts"][cid] = v
        elif kind == "gas_conflict":
            for t in targets:
                if t.startswith("line:"):
                    if v != "layer":
                        a["line_gas"][t[5:]] = v
                else:
                    a["conflicts"][t] = v
        elif kind == "diameter_conflict":
            for h in targets:
                a["label_use"][h] = "ignore" if v == "layer" else "text"
        elif kind == "ambiguous_label":
            for h in targets:
                a["label_use"][h] = v
        elif kind == "attach":
            for h in targets:
                a["attach"][h] = v == "attach"
        elif kind in ("source", "source_choice"):
            a["sources"][key] = v
        elif kind == "symbol":
            for name in targets:
                a["symbols"][name] = v
        elif kind == "department":
            for box in targets:
                a["departments_by_box"][box] = v
        elif kind == "size_differs":
            if v == "use_computed":
                for t in targets:
                    _, row, mm = t.split(":")
                    a["diameters"][row] = int(mm)
    return a


def not_applied(doc, model, networks, calc):
    """Answers whose targets do not exist in this run: listed, they changed nothing."""
    layers = set(model.get("layers", {}))
    conflicts = {c["id"] for c in model.get("conflicts", [])} | {c["id"] for n in networks.values() for c in n.get("conflicts", [])}
    lines = {e.get("handle") for n in networks.values() for e in n.get("edges", [])} | {h for c in model.get("conflicts", []) for h in c.get("handles", [])}
    texts = set(model.get("size_text_handles", []))
    symbols = {r["h"] for r in model.get("symbols", [])}
    names = {r["n"] for r in model.get("symbols", [])} | {u["name"] for u in model.get("unknown_symbols", [])}
    boxes = {g.get("box_key") for g in model.get("groups", [])}
    rows = {r["id"] for g in calc.get("gases", {}).values() for r in g.get("rows", [])}
    out = []
    for qid, ans in sorted(doc.get("answers", {}).items()):
        kind, _, key = qid.partition("|")
        targets = ans.get("targets") or []
        if kind == "layer_gas":
            ok = any(t in layers for t in targets)
        elif kind == "colour_conflict":
            ok = any(t in conflicts for t in targets)
        elif kind == "gas_conflict":
            ok = any(t in conflicts or t[5:] in lines for t in targets)
        elif kind in ("diameter_conflict", "ambiguous_label"):
            ok = any(t in texts for t in targets)
        elif kind == "attach":
            ok = any(t in symbols for t in targets)
        elif kind in ("source", "source_choice"):
            v = str(ans.get("value") or "")
            ok = key in networks and (v[5:] if v.startswith("cand:") else v) in networks[key].get("nodes", {})
        elif kind == "symbol":
            ok = any(t in names for t in targets)
        elif kind == "department":
            ok = any(t in boxes for t in targets)
        elif kind == "size_differs":
            ok = any(t.split(":")[1] in rows for t in targets)
        else:
            ok = False
        if not ok:
            out.append({"id": qid, "value": ans.get("value"), "reason": "the question no longer exists in this drawing; the answer was not applied"})
    return out
