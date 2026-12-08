"""Symbol-family classification: what each drawn block represents physically.

Interface: ``classify_families(drawing, f, decisions) -> {family: FamilyClass}``.

Classification is done once per **family** (all instances of one symbol), never per instance, which keeps
agent calls proportional to the number of distinct symbols, not to the number of beds.

Evidence order (each result records its basis):
1. ``vocabulary``: the family name (then the layer name) matches the configurable symbol vocabulary.
2. ``gas_count``: the name states a number of gases (e.g. "... 3 GASES") -> a terminal unit carrying that many.
3. ``geometry``: an unread family whose footprint is patient-sized (bed, incubator, couch) becomes a
   *candidate* patient position. Geometry alone never confirms: status ``candidate_geometry``.
4. ``agent``: a validated, cached decision of the agent task ``classify_symbol_families`` (see
   agent/contract) confirms or rejects a candidate, or classifies an unread family. Python validates the
   reply (known family, allowed role, consistent footprint) before accepting it.
5. ``engineer``: an engineer decision overrides all of the above for that family in this project.
"""
from __future__ import annotations

import re
import statistics
from dataclasses import dataclass, field

from .extract import conventions
from .rooms import symbol_role

PATIENT_ROLES = ("patient_bed", "operating_table", "infant_cot_or_incubator", "delivery_bed", "examination_couch")
SERVICE_ROLES = ("headwall_unit", "ceiling_pendant", "terminal_outlet")

# Footprint windows in metres (long side, short side). General furniture dimensions, documented assumptions:
# adult hospital beds and stretchers 1.8–2.6 x 0.75–1.35; infant cots/incubators 0.6–1.3 x 0.4–0.9;
# examination couches 1.6–2.2 x 0.5–0.9.
FOOTPRINTS = {"patient_bed": ((1.8, 2.6), (0.75, 1.35)),
              "infant_cot_or_incubator": ((0.6, 1.3), (0.4, 0.9)),
              "examination_couch": ((1.6, 2.2), (0.5, 0.9))}


@dataclass
class FamilyClass:
    family: str
    count: int
    role: str | None
    basis: str
    status: str                 # confirmed | candidate_geometry | conflict | rejected | unread
    gas_count: int | None = None
    footprint_m: tuple = ()
    sample_ids: list = field(default_factory=list)
    names: list = field(default_factory=list)
    notes: list = field(default_factory=list)


def fits(role, long_m, short_m):
    (l0, l1), (s0, s1) = FOOTPRINTS[role]
    return l0 <= long_m <= l1 and s0 <= short_m <= s1


def _rx_not_patient(cfg):
    words = cfg.get("not_patient_vocabulary", [])
    return re.compile("|".join(f"(?:{w})" for w in words), re.I) if words else re.compile(r"(?!x)x")


def classify_families(d, f, decisions=None, *, include_nested=True):
    cfg = conventions()
    gas_rx = re.compile(cfg["gas_count_in_name"], re.I)
    decisions = decisions or {}
    groups = {}
    for b in d.blocks:
        if b.depth > 0 and not include_nested:
            continue
        groups.setdefault(b.family, []).append(b)
    out = {}
    for fam in sorted(groups):
        bs = groups[fam]
        longs = [b.obb[2] * f for b in bs]; shorts = [b.obb[3] * f for b in bs]
        fp = (round(statistics.median(longs), 3), round(statistics.median(shorts), 3))
        names = sorted({b.name for b in bs})[:5]
        role = symbol_role(fam, cfg)
        basis, status, gc, notes = "", "unread", None, []
        m = gas_rx.search(fam)
        if m:
            gc = int(m.group(1))
        if role is None and gc:
            role, basis, status = "terminal_outlet", f"name states {gc} gases", "confirmed"
        elif role is not None:
            basis, status = f"vocabulary on name ('{fam}')", "confirmed"
        else:
            lrole = symbol_role(bs[0].layer, cfg)
            if lrole in PATIENT_ROLES + SERVICE_ROLES + ("avsu", "source_plant"):
                role, basis, status = lrole, f"vocabulary on layer '{bs[0].layer}'", "confirmed"
        veto = _rx_not_patient(cfg).search(fam)
        if veto and role in PATIENT_ROLES:
            notes.append(f"name says '{veto.group(0)}': furniture/sanitary/equipment, not a patient position")
            role, basis, status = None, f"not-patient vocabulary on name ('{veto.group(0)}')", "rejected"
        if role is None and fam != "*anonymous" and not veto:
            for cand in ("patient_bed", "examination_couch", "infant_cot_or_incubator"):
                if fits(cand, *fp):
                    role, basis, status = cand, f"geometry: footprint {fp[0]}x{fp[1]} m fits {cand}", "candidate_geometry"
                    break
        if role in PATIENT_ROLES and status == "confirmed" and role in FOOTPRINTS and not fits(role, *fp):
            notes.append(f"named {role} but footprint {fp[0]}x{fp[1]} m is outside the {role} window")
            status = "conflict"
            basis += "; name and footprint disagree"
        dec = decisions.get(fam)
        if dec:
            role = dec.get("role")
            status = "confirmed" if role else "rejected"
            basis = f"{dec.get('decided_by', 'agent')} decision: {dec.get('why', '')}".strip()
            if dec.get("gas_count"):
                gc = int(dec["gas_count"])
        out[fam] = FamilyClass(fam, len(bs), role, basis, status, gc, fp, [b.id for b in bs[:3]], names, notes)
    return out


def needs_agent(classes):
    """Families the agent should classify: geometry candidates, and unread families that are repeated
    (>= 2 instances) with a footprint between 0.2 m and 3 m (equipment-sized). Others are reported only."""
    out = []
    for c in classes.values():
        if c.status in ("candidate_geometry", "conflict"):
            out.append(c)
        elif c.status == "unread" and c.family != "*anonymous" and c.count >= 2 and 0.2 <= c.footprint_m[0] <= 3.0:
            out.append(c)
    return sorted(out, key=lambda c: (-c.count, c.family))
