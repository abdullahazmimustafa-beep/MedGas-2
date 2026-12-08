"""The engineer's rule book (v3.0): his rules, applied strictly.

``rules/engineer-rules.json`` holds each rule in his own words (any language) plus its machine form: a ``type``
from SUPPORTED and its ``params``. Strict means:
  * a rule of an unknown type, with a missing or invalid parameter, a duplicate id, or two active rules of the
    same type that disagree, STOPS the run before anything is read (RuleError); nothing is skipped silently;
  * every active rule changes the behaviour it names (routing, drafting, equipment reading) and, where the
    drawing can show it, is checked on the exported network; a violation is drawn in red on MG-CHECK-FAIL and
    listed in the Excel sheet "Engineer rules";
  * engineer rules override the learned style (config/learned_style.json), which overrides package defaults.
Status: ``active`` (applied), ``draft`` (listed, not applied), ``retired`` (kept for history, not applied).
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from .sizing import TUBE_MM, SECTIONS

DEFAULT_PATH = Path(__file__).resolve().parents[2] / "rules" / "engineer-rules.json"


class RuleError(ValueError):
    """An engineer rule the package cannot apply exactly as written: the run must stop."""


def _num(v, lo=None, hi=None):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and (lo is None or v >= lo) and (hi is None or v <= hi)


GASES = {"O2", "N2O", "MA4", "SA7", "VAC", "AGSS", "CO2"}
# type -> (required params with validators, optional params with validators, what it changes, how it is checked)
SUPPORTED = {
    "route.wall_offset": ({"min_m": lambda v: _num(v, 0), "max_m": lambda v: _num(v, 0)}, {"min_share": lambda v: _num(v, 0, 1)},
                          "router keeps runs between min_m and max_m from the wall they follow (every space)",
                          "share of pipe length within the band >= min_share (default 0.6)"),
    "route.forbidden_rooms": ({"room_text_regex": lambda v: isinstance(v, str) and _regex_ok(v)}, {},
                              "rooms whose name matches are closed to pipes", "no pipe inside such a room (each crossing marked)"),
    "route.room_cost": ({"room_text_regex": lambda v: isinstance(v, str) and _regex_ok(v), "factor": lambda v: _num(v, 1)}, {},
                        "routing through rooms whose name matches costs factor x", "not checkable on the drawing (preference)"),
    "route.max_wall_crossings_per_100m": ({"value": lambda v: _num(v, 0)}, {}, "a wall crossing costs more until met",
                                          "wall crossings per 100 m of pipe on each floor <= value"),
    "drawing.bundle_spacing_m": ({"value": lambda v: _num(v, 0.01, 1)}, {}, "spacing between parallel gases", "exported spacing"),
    "drawing.gas_layer": ({"gas": lambda v: v in GASES, "layer": lambda v: isinstance(v, str) and v.strip() != ""},
                          {"color": lambda v: isinstance(v, int) and 0 < v < 256}, "layer (and colour) of a gas", "exported layer"),
    "drawing.label": ({}, {"layer": lambda v: isinstance(v, str) and v.strip() != "", "text_height_m": lambda v: _num(v, 0.01, 2),
                           "font": lambda v: isinstance(v, str)}, "diameter label layer / height / font", "exported labels"),
    "drawing.lineweight_by_diameter": ({"enabled": lambda v: isinstance(v, bool)}, {}, "line weight grows with diameter", "exported lineweights"),
    "terminal.gases": ({"block_name_regex": lambda v: isinstance(v, str) and _regex_ok(v),
                        "gases": lambda v: isinstance(v, list) and v and set(v) <= GASES}, {},
                       "gases of terminal units whose block name matches", "terminals read with these gases"),
    "terminal.drop_m": ({"value": lambda v: _num(v, 0, 3)}, {}, "length of the drop in front of a wall unit", "exported drops"),
    "route.forbidden_fixtures": ({"block_name_regex": lambda v: isinstance(v, str) and _regex_ok(v)}, {"clearance_m": lambda v: _num(v, 0, 2)},
                                 "the plan area of fixtures whose block name matches (basins, sinks) is closed to pipes",
                                 "no pipe over such a fixture (each crossing marked)"),
    "sizing.start_diameter": ({"gas": lambda v: v in GASES, "diameter_mm": lambda v: v in TUBE_MM}, {},
                              "smallest tube of a gas (replaces the calculation engine's minimum for that gas)",
                              "no section of the gas is smaller"),
    "sizing.min_diameter": ({"gas": lambda v: v in GASES or (isinstance(v, list) and v and set(v) <= GASES),
                             "diameter_mm": lambda v: v in TUBE_MM},
                            {"section": lambda v: v in SECTIONS, "departments": lambda v: isinstance(v, list) and v and all(isinstance(x, str) for x in v),
                             "units_gt": lambda v: _num(v, 0), "theatres_gt": lambda v: _num(v, 0), "tail_length_gt_m": lambda v: _num(v, 0),
                             "path_length_gt_m": lambda v: _num(v, 0), "hospital_beds_gt": lambda v: _num(v, 0),
                             "hospital_beds_ge": lambda v: _num(v, 0), "expected_max_mm": lambda v: v in TUBE_MM},
                            "a section meeting the conditions is never smaller than this (pressure sizing may enlarge it)",
                            "sections governed by the rule; larger than expected_max_mm is listed for review"),
    "terminal.theatre_pendants": ({"pendant_block_regex": lambda v: isinstance(v, str) and _regex_ok(v),
                                   "surgeon_regex": lambda v: isinstance(v, str) and _regex_ok(v),
                                   "anaesthetist_regex": lambda v: isinstance(v, str) and _regex_ok(v),
                                   "default": lambda v: isinstance(v, str), "specialities": lambda v: _specialities_ok(v)}, {},
                                  "gases and outlet counts of pendants in operating theatres, by theatre speciality and pendant role",
                                  "pendants read with these gases; a gas with no riser on the floor is listed, not invented"),
    "check.gas_companion": ({"gas": lambda v: v in GASES, "requires": lambda v: v in GASES}, {},
                            "nothing is drawn differently", "every terminal unit with the gas also has the required gas"),
    "check.gas_rooms": ({"gas": lambda v: v in GASES, "strict": lambda v: isinstance(v, bool)},
                        {"room_text_regex": lambda v: isinstance(v, str) and _regex_ok(v),
                         "departments": lambda v: isinstance(v, list) and all(isinstance(x, str) for x in v)},
                        "nothing is drawn differently",
                        "terminal units with the gas stand in the named rooms or departments (strict: FAIL; otherwise REVIEW)"),
    "note.design": ({}, {"topic": lambda v: isinstance(v, str)},
                          "nothing: an installation or coordination rule a plan drawing cannot show",
                          "not checkable on a plan (listed for the engineer and the site)"),
    "check.verifier": ({"check": lambda v: isinstance(v, str) and v in VERIFIER_CHECKS}, {},
                       "names an existing independent check that enforces the rule", "that check must have no FAIL"),
}
VERIFIER_CHECKS = {"G1_exterior", "G2_exterior_space", "G3_void_candidate", "G4_restricted_space", "G5_prohibited_room",
                   "G6_structure", "G7_wall_crossing", "N1_required_terminals", "N2_gas_correctness", "N3_avsu_isolation",
                   "N4_circuits", "N5_unresolved"}


def _specialities_ok(v):
    def table(t):
        return isinstance(t, dict) and t and set(t) <= GASES and all(isinstance(n, int) and not isinstance(n, bool) and n > 0 for n in t.values())
    return (isinstance(v, list) and v and all(isinstance(s, dict) and isinstance(s.get("name"), str) and table(s.get("surgeon"))
                                             and table(s.get("anaesthetist")) and ("room_text_regex" not in s or _regex_ok(s["room_text_regex"]))
                                             for s in v))


def _regex_ok(s):
    try:
        re.compile(s)
        return True
    except re.error:
        return False


@dataclass
class Rule:
    id: str
    type: str
    params: dict
    statement: str
    statement_en: str = ""
    status: str = "active"
    source: dict = field(default_factory=dict)
    scope: dict = field(default_factory=dict)


@dataclass
class RuleBook:
    rules: list
    path: str = ""

    @property
    def active(self):
        return [r for r in self.rules if r.status == "active"]

    def of(self, typ):
        return [r for r in self.active if r.type == typ]

    # ---- apply
    def apply_prefs(self, prefs):
        for r in self.of("route.wall_offset"):
            prefs.corridor_band_m = (float(r.params["min_m"]), float(r.params["max_m"])); prefs.band_everywhere = True
        for r in self.of("route.max_wall_crossings_per_100m"):
            prefs.cost_wall_cross = max(prefs.cost_wall_cross, 12.0)
        prefs.rule_room_cost = [(r.params["room_text_regex"], float(r.params["factor"])) for r in self.of("route.room_cost")]
        prefs.rule_forbidden = [r.params["room_text_regex"] for r in self.of("route.forbidden_rooms")]
        return prefs

    def fixture_boxes(self, drawing, f):
        """[(x0, y0, x1, y1, rule id)] in drawing units: the plan boxes (plus clearance) of the blocks the
        route.forbidden_fixtures rules name. Blocks larger than 3 m are not fixtures and are left out."""
        out = []
        for r in self.of("route.forbidden_fixtures"):
            rx = re.compile(r.params["block_name_regex"], re.I); c = float(r.params.get("clearance_m", 0.0)) / f
            for b in drawing.blocks:
                if rx.search(b.name or "") and max(b.bbox[2] - b.bbox[0], b.bbox[3] - b.bbox[1]) * f <= 3.0:
                    out.append((b.bbox[0] - c, b.bbox[1] - c, b.bbox[2] + c, b.bbox[3] + c, r.id))
        return sorted(out)

    def apply_style(self, style):
        style = dict(style or {})
        for r in self.of("drawing.gas_layer"):
            style.setdefault("rule_layers", {})[r.params["gas"]] = (r.params["layer"], r.params.get("color"))
        for r in self.of("drawing.label"):
            style.setdefault("rule_label", {}).update(r.params)
        for r in self.of("drawing.lineweight_by_diameter"):
            style["rule_lineweight_by_diameter"] = r.params["enabled"]
        for r in self.of("drawing.bundle_spacing_m"):
            style["rule_bundle_spacing_m"] = float(r.params["value"])
        for r in self.of("terminal.drop_m"):
            style["rule_drop_m"] = float(r.params["value"])
        style["rule_terminal_gases"] = [(r.params["block_name_regex"], list(r.params["gases"])) for r in self.of("terminal.gases")]
        return style


def load_rules(path=None) -> RuleBook:
    """Read and validate the rule book. Any problem raises RuleError naming the rule and the reason."""
    p = Path(path) if path else DEFAULT_PATH
    if not p.exists():
        if path:                               # a named rule book that is missing must not silently disable every rule
            raise RuleError(f"rule book not found: {p}")
        return RuleBook([], str(p))
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except json.JSONDecodeError as ex:
        raise RuleError(f"{p.name}: not valid JSON ({ex})") from ex
    if data.get("format") != "medgas-engineer-rules/1":
        raise RuleError(f"{p.name}: format must be 'medgas-engineer-rules/1'")
    rules, seen = [], set()
    for i, raw in enumerate(data.get("rules", [])):
        rid = raw.get("id") or f"#{i + 1}"
        if rid in seen:
            raise RuleError(f"rule {rid}: duplicate id")
        seen.add(rid)
        st = raw.get("status", "active")
        if st not in ("active", "draft", "retired"):
            raise RuleError(f"rule {rid}: status must be active, draft or retired (got {st!r})")
        if not (raw.get("statement") or "").strip():
            raise RuleError(f"rule {rid}: the engineer's statement is required")
        typ = raw.get("type")
        if st == "active":
            if typ not in SUPPORTED:
                raise RuleError(f"rule {rid}: type {typ!r} is not supported by this version, so the rule cannot be applied "
                                f"exactly; supported: {', '.join(sorted(SUPPORTED))}")
            req, opt, *_ = SUPPORTED[typ]
            params = raw.get("params") or {}
            for k, ok in req.items():
                if k not in params or not ok(params[k]):
                    raise RuleError(f"rule {rid} ({typ}): parameter {k!r} missing or invalid ({params.get(k)!r})")
            for k, v in params.items():
                if k not in req and (k not in opt or not opt[k](v)):
                    raise RuleError(f"rule {rid} ({typ}): unknown or invalid parameter {k!r}={v!r}")
            if raw.get("scope"):
                raise RuleError(f"rule {rid}: 'scope' is not supported by this version (rules apply to every project, "
                                f"floor and department); remove the scope or keep the rule as draft")
            if typ == "route.wall_offset" and params["min_m"] >= params["max_m"]:
                raise RuleError(f"rule {rid}: min_m must be below max_m")
            if typ == "terminal.theatre_pendants" and params["default"] not in [s_["name"] for s_ in params["specialities"]]:
                raise RuleError(f"rule {rid}: default speciality {params['default']!r} is not in the table")
        rules.append(Rule(rid, typ, raw.get("params") or {}, raw["statement"], raw.get("statement_en", ""), st,
                          raw.get("source") or {}, raw.get("scope") or {}))
    book = RuleBook(rules, str(p))
    single = ("route.wall_offset", "drawing.bundle_spacing_m", "drawing.lineweight_by_diameter", "terminal.drop_m",
              "route.max_wall_crossings_per_100m")
    for typ in single:
        rs = book.of(typ)
        if len({json.dumps(r.params, sort_keys=True) for r in rs}) > 1:
            raise RuleError(f"rules {', '.join(r.id for r in rs)} ({typ}) disagree: retire one of them")
    st = {}
    for r in book.of("sizing.start_diameter"):
        if r.params["gas"] in st and st[r.params["gas"]][0] != r.params["diameter_mm"]:
            raise RuleError(f"rules {st[r.params['gas']][1]} and {r.id} (sizing.start_diameter) disagree on {r.params['gas']}: retire one of them")
        st[r.params["gas"]] = (r.params["diameter_mm"], r.id)
    if len(book.of("terminal.theatre_pendants")) > 1:
        raise RuleError("more than one active terminal.theatre_pendants rule: keep one table")
    gl = {}
    for r in book.of("drawing.gas_layer"):
        key = (r.params["layer"], r.params.get("color"))
        if r.params["gas"] in gl and gl[r.params["gas"]] != key:
            raise RuleError(f"rules disagree on the layer or colour of {r.params['gas']}")
        gl[r.params["gas"]] = key
    lab = {}
    for r in book.of("drawing.label"):
        for k, v in r.params.items():
            if k in lab and lab[k] != v:
                raise RuleError(f"drawing.label rules disagree on {k} ({lab[k]!r} vs {v!r})")
            lab[k] = v
    return book
