"""The engineer's answers, keyed by question id (questions.py), turned into the reader's and calculation's answers.

File: {"format": "medgas-takeoff-answers/1", "answers": {question id: {"value": ..., "targets": [...]}}}.
``targets`` are copied from the question (layer names, text handles, symbol handles, node ids ...): an answer is
applied to exactly those. An answer is applied only when THIS run asks its question (same id) and its value is one of
the question's options (run.py settles that in passes: answering the layer table makes the next questions appear).
Every other answer is listed as not applied, with the reason; it changed nothing.
"""
from __future__ import annotations

import json
from pathlib import Path

FORMAT = "medgas-takeoff-answers/1"


def load(path):
    if not path:
        return {"format": FORMAT, "answers": {}}
    doc = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(doc, dict) or doc.get("format") != FORMAT:
        raise ValueError("%s: format must be %r" % (path, FORMAT))
    if not isinstance(doc.get("answers"), dict) or not all(isinstance(a, dict) for a in doc["answers"].values()):
        raise ValueError("answers must be a dictionary of answer records")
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


def priority(kind):
    """Topology and selected sources must settle before local end and section decisions."""
    return {"layer_gas": 0, "colour_conflict": 1, "gas_conflict": 1, "symbol": 1,
            "source": 2, "source_choice": 2, "attach": 2, "department": 3, "dead_end": 3,
            "ambiguous_label": 4, "diameter_conflict": 5, "text_conflict": 5, "size_differs": 6}.get(kind, 6)


def check_answer(question, answer, given_hash, drawing_hash):
    """A decision from a different drawing or target set cannot move to a new place."""
    if given_hash is not None and given_hash != drawing_hash:
        return "answers belong to a different drawing revision"
    targets = answer.get("targets")
    if (not isinstance(targets, list) or not all(isinstance(t, str) for t in targets)
            or sorted(targets) != sorted(question["targets"])):
        return "answer targets do not match this question in the current drawing"
    return check_value(question, answer.get("value"))


def bind(question, answer):
    """Take endpoint identities only from the validated current request."""
    bound = {"targets": list(answer["targets"]), "value": answer["value"]}
    if question["kind"] == "dead_end" and isinstance(answer["value"], dict):
        selected = set(answer["value"]["units"])
        bound["ends"] = [(question["gas"], c["sheet"], c["key"])
                         for p in question["places"] for c in p["marks"]["candidates"] if c["key"] in selected]
    return bound


def apply(doc):
    """{question id: answer} -> the answers dict reader.read / pipes.networks / calc.calculate take."""
    a = {"layers": {}, "conflicts": {}, "line_gas": {}, "label_use": {}, "attach": {}, "sources": {}, "symbols": {},
         "departments_by_box": {}, "diameters": {}, "ignore_pipes": [], "declared_units": {}, "text_choice": {}}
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
        elif kind == "text_conflict":                # two different size texts on one section: "text:<handle>" | "computed"
            a["text_choice"][key] = v
        elif kind == "ambiguous_label":
            if isinstance(v, dict):                    # an answer per size text
                for h, use in sorted((v.get("per_place") or {}).items()):
                    a["label_use"][h] = use
            else:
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
        elif kind == "dead_end":
            a.setdefault("ignore_pipes", [])
            if isinstance(v, dict):                    # places declared units without a symbol; the rest ignored only if said
                if "ends" in ans:
                    for end in ans["ends"]:
                        a["declared_units"][end] = v["unit_type"]
                else:
                    for key in v.get("units") or []:
                        a["declared_units"][key] = v["unit_type"]
                if v.get("rest"):
                    a["ignore_pipes"].extend(targets)
            else:
                a["ignore_pipes"].extend(targets)
        elif kind == "size_differs":
            if v == "use_computed":
                for t in targets:
                    _, row, mm = t.split(":")
                    a["diameters"][row] = int(mm)
    return a


def check_value(question, value):
    """None when ``value`` is an answer the question offers, else the reason it is not."""
    if question["kind"] == "layer_gas":
        from . import config as C
        if value == "not_gas":
            return None
        if isinstance(value, dict) and value.get("gas") in C.GAS_ORDER and (value.get("diameter_mm") is None or value.get("diameter_mm") in C.TUBE_MM):
            return None
        return "the value is not a gas of %s with a tube diameter of %s, nor \"not_gas\"" % ("/".join(C.GAS_ORDER), "/".join(map(str, C.TUBE_MM)))
    if question["kind"] == "dead_end" and isinstance(value, dict):
        # {"units": [place keys], "unit_type": type, "rest": None | "ignore" | "remove"}: those places are units without
        # a symbol (engineer-declared); the unit type is part of the answer
        from . import config as C
        keys = {c.get("key") for p in question["places"] for c in p.get("marks", {}).get("candidates", [])}
        units = value.get("units")
        if not isinstance(units, list) or not units or not all(isinstance(u, str) for u in units) or not set(units) <= keys:
            return "\"units\" must list places of this question (%s)" % ", ".join(sorted(k for k in keys if k))
        if value.get("unit_type") not in C.DECLARED_UNIT_TYPES:
            return "the unit type %r is not one of %s" % (value.get("unit_type"), "/".join(C.DECLARED_UNIT_TYPES))
        if value.get("rest") not in (None, "ignore", "remove"):
            return "\"rest\" must be ignore, remove or nothing"
        return None
    if question.get("per_place") and isinstance(value, dict):
        # {"per_place": {target: option}}: an answer for some or all of the question's places
        per = value.get("per_place")
        if not isinstance(per, dict) or not per or set(value) != {"per_place"}:
            return "\"per_place\" must give an option for at least one place"
        if not set(per) <= set(question["targets"]):
            return "a place answered is not a place of this question"
        if not all(not isinstance(x, (dict, list)) and x in question["options"] for x in per.values()):
            return "an option given for a place is not one of %s" % question["options"]
        return None
    if isinstance(value, (dict, list)):
        return "the value %r is not one of the offered options %s" % (value, question["options"])
    if value in question["options"]:
        return None
    return "the value %r is not one of the offered options %s" % (value, question["options"])
