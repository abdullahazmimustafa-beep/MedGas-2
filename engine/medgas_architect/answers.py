"""The engineer's answers file (medgas-answers/1.0) and region-level overrides.

    answers = load_answers(path)                 # schema-validated; AnswersError names the failing JSON path
    project = to_project(answers, project)       # symbols -> family_decisions, labels -> room_label_departments,
                                                 # regions + crossing -> region_overrides
    orphans = apply_region_overrides(spaces, project["region_overrides"], f)     # called by understand()

A region answer is tied to the region it was given for by a signature (floor name, centroid in metres, label). When the
region id is missing, the centroid is more than ``ORPHAN_M`` away or the label differs, the answer is an orphan: it is
reported and never applied. The answers file never edits the input drawing.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

from .understand import rooms as RM

ORPHAN_M = 0.5
SCHEMA = Path(__file__).parent / "config" / "answers-1.0.schema.json"
NON_ROLES = ("furniture", "not_a_medical_gas_element")
DEPARTMENTS = ("ward", "treatment", "radiology", "critical", "recovery", "newborn", "nicu", "ldr", "emergency", "theatre")
KIND_STATE = {"corridor": ("circulation", None), "prohibited": ("prohibited", None),
              "non_clinical": ("non_clinical", None), "exterior": ("exterior", None)}


class AnswersError(ValueError):
    pass


def _path(err):
    out = ""
    for p in err.absolute_path:
        out += f"[{p}]" if isinstance(p, int) else (f".{p}" if out else str(p))
    return out or "(root)"


def load_answers(path):
    import jsonschema
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as ex:
        raise AnswersError(f"answers file cannot be read: {ex}")
    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
    errs = sorted(jsonschema.Draft202012Validator(schema).iter_errors(data), key=lambda e: [str(p) for p in e.absolute_path])
    if errs:
        e = errs[0]
        raise AnswersError(f"answers file invalid at {_path(e)}: {e.message}")
    return data


def _entry(item, kind):
    return {"kind": kind, "signature": item["signature"], "by": item.get("by", "engineer")}


def to_project(answers, project=None):
    """A copy of ``project`` carrying the answers. Engineer answers come after any override already in the project."""
    project = dict(project or {})
    if answers.get("symbols"):
        fd = dict(project.get("family_decisions", {}))
        for fam, role in answers["symbols"].items():
            fd[fam] = {"role": None if role in NON_ROLES else role, "decided_by": "engineer", "why": f"answers file: {role}"}
        project["family_decisions"] = fd
    if answers.get("labels"):
        project["room_label_departments"] = dict(project.get("room_label_departments", {}),
                                                         **{k: ("circulation" if v == "corridor" else v) for k, v in answers["labels"].items()})
    if answers.get("legend") is not None:                 # engine 5.0: the legend stage's answers (plan/proposals.py)
        project["legend_answers"] = dict(project.get("legend_answers") or {}, **answers["legend"])
        if answers["legend"].get("frames"):
            project["frame_answers"] = list(answers["legend"]["frames"])
        if answers["legend"].get("floor_parts"):          # what lies outside a floor's sheet frame (understand/frames.py)
            project["floor_part_answers"] = dict(answers["legend"]["floor_parts"])
    ov = []
    for r in answers.get("regions", []):
        ov.append({"floor": r["floor"], "region": r["region"], **_entry(r, r["kind"])})
    for c in answers.get("crossing", []):
        ov.append({"floor": c["floor"], "region": c["region"], **_entry(c, "corridor" if c["pass"] else "prohibited"), "crossing": True})
    if ov or "region_overrides" in project:
        by_floor = {fl: {rid: dict(v) for rid, v in regs.items()} for fl, regs in project.get("region_overrides", {}).items()}
        ov.sort(key=lambda o: o["by"] != "agent")           # agent entries first (stable): the engineer's always come last
        for o in ov:
            e = {k: o[k] for k in ("kind", "signature", "by")}
            cur = by_floor.get(o["floor"], {}).get(o["region"])
            if e["by"] == "agent" and cur and cur.get("by") == "engineer":
                continue                           # an agent answer never replaces the engineer's
            if o.get("crossing") and e["kind"] == "corridor":
                if cur and cur["kind"] in DEPARTMENTS:
                    continue                       # a pass answer never replaces a clinical kind
                e["crossing_pass"] = True
            by_floor.setdefault(o["floor"], {})[o["region"]] = e
        project["region_overrides"] = by_floor
    return project


def apply_region_overrides(spaces, overrides, f, floor_names=None):
    """Set kind and department of the regions named by ``overrides`` ({floor: {region: entry}}); return the orphans
    ([{"floor", "region", "why"}]). ``floor_names`` ({floor id: name}) lets the signature's floor name be checked."""
    orphans = []
    for floor, regs in sorted((overrides or {}).items()):
        sp = spaces.get(floor)
        for rid, e in regs.items():
            reg = sp.regions.get(rid) if sp is not None else None
            why = _orphan_reason(reg, e.get("signature") or {}, f, (floor_names or {}).get(floor)) if reg is not None \
                else "region not found on this floor"
            if why:
                # final review I2: the orphan keeps where and what was answered, so it is listed and marked for the engineer
                sig = e.get("signature") or {}
                c = sig.get("centroid_m")
                orphans.append({"floor": floor, "region": rid, "why": why,
                                "where_m": [round(float(v), 2) for v in c] if c and None not in c else None,
                                "label": sig.get("label", ""), "answer": e.get("kind"), "by": e.get("by", "engineer")})
                continue
            kind = e["kind"]
            if e.get("crossing_pass") and reg.kind == "clinical":
                reg.notes.append(f"answers: pipes may pass ({e.get('by', 'engineer')}); the room stays clinical")
                continue                           # passable, not a corridor: kind and department unchanged
            if kind in DEPARTMENTS:
                reg.kind, reg.department = "clinical", kind
            else:
                reg.kind, reg.department = KIND_STATE[kind][0], None
            reg.department_basis = f"answers: region override ({e.get('by', 'engineer')})"
            reg.notes = [n for n in reg.notes if not str(n).startswith((RM.CIRC_BY_SHAPE, RM.BEDDED_NOT_CIRCULATION))]
            reg.notes.append(f"answers: region answered as {kind} by {e.get('by', 'engineer')}")
    return orphans


def _orphan_reason(reg, sig, f, floor_name=None):
    if floor_name is not None and sig.get("floor_name") != floor_name:
        return "floor name differs from the answered signature"
    cx, cy = sig.get("centroid_m", (None, None))
    if cx is None or math.hypot(reg.centroid[0] * f - cx, reg.centroid[1] * f - cy) > ORPHAN_M:
        return "region centroid is more than 0.5 m from the answered signature"
    if label_key(" ".join(t for _, t in reg.labels)) != label_key(sig.get("label", "")):
        return "region label differs from the answered signature"
    return None


def label_key(label):
    """Final review M4: the words of a region's label, normalised and sorted, so that the order in which the drawing
    stores a room's texts (it changes when the DXF is saved again) never makes an answer an orphan. Signatures saved
    before the labels were sorted still match."""
    return sorted(RM._norm(label or "").split())


def signature_of(region, floor_name, f):
    """The signature a question about ``region`` carries (centroid in metres, rounded to 0.01 m)."""
    return {"floor_name": floor_name, "centroid_m": [round(region.centroid[0] * f, 2), round(region.centroid[1] * f, 2)],
            "label": " ".join(sorted(t for _, t in region.labels))}      # M4: independent of the drawing's text order
