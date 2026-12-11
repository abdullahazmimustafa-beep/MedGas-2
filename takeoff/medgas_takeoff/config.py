"""Settings of the takeoff reader and calculation (changeable; nothing here names a drawing).

Every threshold lives here with a one-line note, and EVIDENCE (end of file) says where its value comes from:
measured on drawings (how many, and the spread), taken from the engine's approved rules, or "provisional, unproven"
(inherited from the reference reader v2, which was developed on the four learning drawings without a recorded
spread). A test checks that every numeric setting has an EVIDENCE entry.

Lengths are in METRES of the building; the reader converts them with the drawing unit the engineer chose.
Word lists here are general vocabulary only. Block names or title spellings met in particular drawings are not
shipped: they live in a learned-symbols file (learned_symbols.json, empty in the bundle), filled by the engineer's
confirmations.
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

# ---------------------------------------------------------------- gas layers (proposed, then confirmed by the engineer)
# Gas id (engine ids) <- whole tokens of a layer name (general vocabulary: aliases used by engineers for each gas,
# e.g. Air4 / 4 bar air = medical air, Air7 / 7 bar air = surgical air). A name is split at spaces, '-', '_', '.', '/' and similar; a
# token like "VAC28" or "O2-22MM" is read as gas + diameter. Multi-word names are searched in the whole name first.
GAS_NAME_WORDS = [
    ("N2O", r"N2O|NITROUS(?: OXIDE)?"),
    ("SA7", r"MA7|SA7?|SURGICAL AIR|AIR ?7|7 ?BAR AIR"),
    ("MA4", r"MA4|MA|MED(?:ICAL)? ?AIR(?: ?4)?|AIR ?4|4 ?BAR AIR"),
    ("O2", r"O2|OXYGEN|OXY"),
    ("VAC", r"VAC|VACUUM|MV"),
    ("AGSS", r"AGSS?|AGS"),
    ("CO2", r"CO2"),
]
# Order in which gases are processed and reported (engine ids).
GAS_ORDER = ("O2", "N2O", "MA4", "SA7", "VAC", "AGSS", "CO2")
# Copper tube outside diameters, mm: the engine's own list (rules.sizing.TUBE_MM). A number in a layer name or a
# size text is a diameter only when it is one of these.
TUBE_MM = (12, 15, 22, 28, 35, 42, 54, 76, 108)
# A layer whose name gives no gas is still a CANDIDATE gas layer (proposed, never calculated until confirmed) when
# its line ends stand at gas symbols: terminal units, plant, riser marks, valve boxes (boxes are not required).
CANDIDATE_MIN_ENDS = 4             # at least this many line ends at gas symbols ...
CANDIDATE_MIN_END_SHARE = 0.20     # ... and at least this share of all its line ends
CANDIDATE_MIN_M = 3.0              # ... and at least this much line
CANDIDATE_MIN_JOINS = 2            # ... OR at least this many of its line ends meet confirmed pipes (within HEAL_MAX_M) or gas symbols, one at least a pipe
# Line colours: ACI 0 = BYBLOCK, 256 = BYLAYER. A line on a gas layer whose own colour is the colour of another gas
# layer (and not its own layer's) is a colour conflict: asked, those lines excluded, the gas blocked until answered.
COLOUR_BYBLOCK, COLOUR_BYLAYER = 0, 256

# ---------------------------------------------------------------- unit sanity and plan sheets
SCALE_CANDIDATES = (0.001, 0.01, 0.1, 1.0)   # metres per drawing unit that are checked: mm, cm, dm, m
SHEET_SPAN_MIN_M = 20.0     # the largest plan sheet of a building is at least this long ...
SHEET_SPAN_MAX_M = 300.0    # ... and at most this long ...
SHEET_SIDE_MIN_M = 8.0      # ... and at least this wide; outside these the chosen unit fails the sanity stop
SHEET_SHARE_MIN = 0.03      # a cluster holding less than this share of all pipe segments is not "the largest sheet"
SHEET_GAP_M = 12.0          # pipes further apart than this belong to different plan sheets
SHEET_CELL_M = 3.0          # grid cell of the sheet clustering
STRAY_SHEET_M = 3.0         # a pipe cluster shorter than this is a stray fragment, listed and ignored
TITLE_REACH_M = 60.0        # a floor title names the nearest sheet within this distance
TITLE_LEN = (3, 40)         # a floor title has between these many characters
SYMBOL_SHEET_MARGIN_M = 4.0  # a symbol this far outside a sheet's pipe extent still belongs to the sheet
SYMBOL_MAX_SIZE_M = 8.0     # a block larger than this is not a gas symbol (title block, building part)
RISER_SHEET_MARGIN_M = 2.0  # a riser circle this far outside a sheet's pipe extent still belongs to the sheet

# ---------------------------------------------------------------- pipe graph and gap repair
NODE_TOL_M = 0.003          # two pipe ends closer than this are one node; an end this close to a run is a tee
# Gap healing is limited to DRAFTING TOLERANCE: HEAL_MAX_M = 0.08 m. Measured: 62 gaps healed by snap or extend on
# the four learning drawings were all <= 0.050 m (median 0.005 m); the 29 gaps the reference reader bridged by
# "jump" were 0.088 to 0.858 m, i.e. pipe broken at a symbol or a text: a deviation to list, not a gap to heal.
HEAL_MAX_M = 0.08
SNAP_M = 0.03               # a free end this close to another node is joined to it (drafting gap)
RAY_M = HEAL_MAX_M          # a free end is extended (or pulled back) this far along its own direction onto a run
JUMP_M = HEAL_MAX_M         # two free ends facing each other in line within this distance are joined (no metre-scale jumps)
JUMP_LATERAL_FRACTION = 1.0 / 3.0   # ... when their lateral offset is within SNAP_M times this ...
JUMP_FACING_COS = -0.98     # ... and their directions are opposite within about 11 degrees
TOUCH_M = 0.30              # a pipe end this close to a strong gas symbol is attached to it (also: proven source at a plant symbol)
FREE_M = 0.12               # same for a weak symbol (an architect's exported family)
# Coordinator decision 2026-12-10, provisional: a terminal symbol that no pipe of any gas reaches is listed once with its
# place and makes the result INCOMPLETE (counted in the summary), but marks no gas's source flow partial (its gases are
# unknown). (calc._excluded_flow prices no item of gas None.)
MAIN_PLANT_RATIO = 1.5      # of several plant symbols at one gas's pipe ends, one this many times larger in area is the main plant (recommended source)
EQUIPMENT_LABEL_M = 0.30    # a text this close to a gas symbol labels the equipment (e.g. a maker's name), it is not a room name
ATTACH_NOTE_MAX_M = 0.30    # units attached between HEAL_MAX_M and this: ONE aggregated note per gas and floor (= TOUCH_M)
NEAR_UNIT_M = 1.00          # a pipe end beyond TOUCH_M but this close to a terminal unit it does not reach: question "attach?"
BED_TOUCH_M = 1.50          # a pipe end this close to a bed with no unit symbol counts as serving that bed
RISER_RADIUS_MAX_M = 0.08   # a circle on a gas layer no larger than this is a riser mark
RISER_CIRCLE_PAD_M = 0.03   # a pipe end within the circle plus this pad ends at the riser
BOX_INSIDE_M = 0.02         # a pipe node this close to a valve-box outline is inside the box
FREE_BOX_M = 0.60           # no snap or extend this close to a valve box (feed and return run centimetres apart there)
PORT_M = 0.15               # a pipe end this close to a valve box is one of its ports
UNIT_MERGE_M = 0.60         # open pipe ends of a zone standing this close together are one unmarked unit
OUTLET_SET_M = 1.0          # single-gas outlet symbols this close together are one unit

# ---------------------------------------------------------------- network of each gas
RISER_REACH_M = 0.15        # a pipe node this close to a riser circle (beyond its radius) is the riser node
RISER_MATCH_M = 1.0         # riser marks of two floors agree when they line up within this distance; beyond it no link (listed)
UNIT_REACH_M = 0.60         # an unmarked unit is fed by pipe nodes within this distance of its centre
SOURCE_REACH_M = 3.0        # a pipe end this close to a plant symbol (but beyond TOUCH_M) is a source CANDIDATE, not a source
UNTITLED_SHEET_MIN_PIPE_M = 30.0   # an untitled sheet with more pipe than this is reported as not linked to the building
FLOOR_ROOF_LEVEL = 90       # floor ids from this value up are order markers (roof), not storey counts

# ---------------------------------------------------------------- size texts (fallback when the layer gives no diameter)
# A size text is a TEXT, MTEXT or leader label "[GAS] nn mm" (or "Ø nn"); nn must be one of TUBE_MM. It sizes the pipe
# nearest to its point (a leader's arrow tip; the middle of a plain text). With a gas word, only pipes of that gas.
SIZE_TEXT_PATTERN = r"(?:(O2|N2O|MA4|MA7|SA7|VAC|AGSS?|CO2)\s*[:=]?\s*)?(?:\u00d8|\u2300|DN|OD)?\s*(\d{2,3})\s*mm\b"
SIZE_TEXT_DIAMETER_ONLY = r"(?:\u00d8|\u2300)\s*(\d{2,3})\b"
SIZE_TEXT_GAS = {"MA7": "SA7", "AGS": "AGSS"}   # gas word on a size text -> engine gas id
LABEL_REACH_M = 1.50        # a size text sizes a pipe within this distance of its point
LABEL_TIE_ABS_M = 0.03      # a second pipe within the nearest distance + this (drafting precision) makes the text ambiguous ...
LABEL_TIE_RATIO = 2.0       # ... or within this many times the nearest distance (ambiguity relative to the text's own distance)
RISER_LABEL_REACH_M = 3.0   # a text that sizes no drawn pipe, this close to a riser end, sizes the riser
TEXT_WIDTH_FACTOR = 0.6     # width of one character of a plain text, in text heights (to find the middle of the text)

# ---------------------------------------------------------------- groups and departments
ROOM_TEXT_REACH_M = 8.0     # room texts within this distance of a unit vote for the department of its group
ROOM_TEXTS_PER_UNIT = 2     # the nearest texts taken per unit
ROOM_TEXT_LEN = (2, 40)     # a room text has between these many characters
GROUP_WORDS_USED = 6        # the most frequent texts of a group that vote

# ---------------------------------------------------------------- vocabularies (block names; case-insensitive)
# General words only. Names of blocks met in particular drawings come from the learned-symbols file (see below).
RX_BOX = r"AVSU|ABSU|ZONE ?VALVE|VALVE ?BOX|\bZVB?\b"
RX_LINE_VALVE = r"^LVA|LINE ?VALVE|^LV\b|\bLVA\b"
RX_TERMINAL = r"BHU|BED ?HEAD|OUTLET|PENDANT|PENDENT|MODULE|BRIDGE|COLUMN|RAIL|TROLLEY"
RX_PLANT = r"MANI|CYLINDER|PLANT|PUMP|COMPRESS|TANK|DRYER|FILTER|GENERATOR|\bVIE\b|\bLOX\b|RECEIVER|REDUC"
RX_BED = r"^BED\b|PATIENT BED|INCUBATOR|STRETCHER|\bCOT\b|OPERATING TABLE|سرير"
RX_NOT_GAS = (r"COMMUNICATION|MATV|\bTV\b|TELEPHONE|DATA|SOCKET|POWER|SWITCH|NURSE|\bCALL\b|CURTAIN|SCREEN|TRACK|LOCKER|"
              r"CHAIR|DISPENSER|BRACKET|\bBINS?\b|LIGHT|LAMP|SINK|BASIN|DOOR|WINDOW|MONITOR")
RX_SINGLE_OUTLET = (r"^(OXYGEN|O2|VACUUM|SUCTION|VAC|MA4|MA7|N2O|AGSS?|CO2|MEDICAL AIR|AIR)\b|"
                    r"OUTLET - (OXYGEN|SUCTION|MEDICAL AIR)")
RX_GAS_TEXT = r"\b(O2|N2O|VAC|MA4|MA7|SA7|AGSS?|CO2|OXYGEN|VACUUM)\b"     # a block holding such a text is gas equipment

# Floor id <- words of a sheet title (English and Arabic). Misspellings met in drawings belong to the learned file.
FLOOR_WORDS = [
    (-1, r"BASEMENT|\bPIT\b|قبو|سرداب"),
    (0, r"GROUND|\bGR\b|\bG\.?F\b|ارضي|أرضي"),
    (1, r"FIRST|\b1 ?ST\b|الاول|الأول"),
    (2, r"SECOND|\b2 ?ND\b|الثاني"),
    (3, r"THIRD|\b3 ?RD\b|الثالث"),
    (4, r"FOURTH|\b4 ?TH\b|الرابع"),
    (5, r"FIFTH|\b5 ?TH\b|الخامس"),
    (6, r"SIXTH|\b6 ?TH\b|السادس"),
    (7, r"SEVENTH|\b7 ?TH\b|السابع"),
    (8, r"EIGHTH|\b8 ?TH\b|الثامن"),
    (90, r"ROOF|سطح"),
]
RX_FLOOR_WORD = r"FLOOR|PLAN|LEVEL|طابق|مسقط"

# Department <- words in a room text or a block name. First match in this order wins inside one text.
DEPARTMENT_WORDS = [
    ("nicu", r"\bNICU\b|NEONAT|PREMATURE"),
    ("newborn", r"NEW\s*BORN|NURSERY|WELL\s*BAB"),
    ("critical", r"\b(P?ICU|CCU|HDU|RCU)\b|INTENSIVE|ISOLATION"),
    ("recovery", r"RECOVERY|\bPACU\b|HOLDING|POST.?OP"),
    ("theatre", r"OPERAT|\bO\.?R\.?\b|\bOPR\b|THEAT(RE|ER)|SURGERY ROOM|CATH\s*LAB"),
    ("ldr", r"\bLDRP?\b|DELIVERY|LABOU?R"),
    ("emergency", r"TRA?UMA|RESUS|EMERGENCY|\bE\.?R\.?\b"),
    ("radiology", r"X\s*-?\s*RAY|\bCT\b|\bMRI\b|RADIOLOG|FLUORO|MAMMO|ANGIO"),
    ("treatment", r"TREATMENT|TRIAGE|EXAM|DRESSING|CLINIC|PROCEDURE|ENDOSCOP|DIALYSIS|OBSERVATION|INJECTION|PLASTER"),
    ("ward", r"WARD|BED\s*ROOM|PATIENT|\bROOM\b|SINGLE|DOUBLE|SUITE|\bVIP\b"),
]
GENERAL_DEPARTMENT = "ward"                 # read from a general word (ROOM, SINGLE ...): always shown for confirmation
N2O_DEPARTMENTS = ("theatre", "emergency", "ldr")   # nitrous oxide reaches these only (approved rules); used to choose between texts
UNEQUAL_COUNT_EXEMPT = ("theatre", "emergency")     # departments where O2/MA4/VAC counts may differ without a note
# Unit type <- words in the block name (the unit drop of the pressure calculation depends on it).
UNIT_TYPE_WORDS = [
    ("pendant", r"PEND|BRIDGE|COLUMN|BOOM|CEILING"),
    ("wall_outlet", r"OUTLET|WALL|MODULE"),
    ("bedhead", r"BHU|BED\s*HEAD"),
]
DEFAULT_UNIT_TYPE = "bedhead"               # used, and said, when no word of the block name tells the type
OPEN_END_IS_UNIT = False    # an open pipe end with no terminal symbol is a dead end (asked), never a unit by itself
SOURCE_OPTIONS_MAX = 10      # source candidates offered in one question (pipe ends near a plant, trunk ends)
SOURCE_OPEN_ENDS_MAX = 40    # with no candidate: open pipe ends offered, trunk ends first
PICTURE_PLACES_MAX = 30      # pictures per question: every place up to this many; the places beyond are listed with a note
DECLARED_UNIT_NAME = "engineer-declared unit"   # an open pipe end the engineer answered is a unit without a symbol (provenance: engineer)
DECLARED_UNIT_TYPES = ("bedhead", "wall_outlet", "pendant")   # asked with the answer: the unit's design length depends on it
DECLARED_END_M = 0.05       # an answered place is the open end within this distance of it
UNMARKED_UNIT_NAME = "unmarked pipe ends"   # the name the reader gives a unit drawn as bare pipe ends


# ---------------------------------------------------------------- learned symbols (filled by confirmation, not shipped)
LEARNED_SYMBOLS_FILE = Path(__file__).with_name("learned_symbols.json")
LEARNED_ENV = "MEDGAS_TAKEOFF_LEARNED"          # a development copy may be named by this environment variable
SYMBOL_KINDS = ("terminal", "plant", "bed", "box", "line_valve", "not_gas")
_KIND_RX = {"terminal": "RX_TERMINAL", "plant": "RX_PLANT", "bed": "RX_BED", "box": "RX_BOX", "line_valve": "RX_LINE_VALVE",
            "not_gas": "RX_NOT_GAS"}


def load_learned(path=None):
    """The learned-symbols data: ``path``, else $MEDGAS_TAKEOFF_LEARNED, else the bundle's file (empty lists)."""
    p = Path(path or os.environ.get(LEARNED_ENV) or LEARNED_SYMBOLS_FILE)
    data = json.loads(p.read_text(encoding="utf-8"))
    if data.get("format") != "medgas-takeoff-learned-symbols/1":
        raise ValueError("%s: format must be 'medgas-takeoff-learned-symbols/1'" % p)
    return data


def vocabulary(learned=None, symbol_answers=None):
    """Compiled vocabularies: the general words above + the learned patterns + the engineer's answers about exact block
    names ({block name: kind}, kind one of SYMBOL_KINDS or "unit_type:<type>")."""
    learned = learned if isinstance(learned, dict) else load_learned(learned)
    pats = learned.get("patterns", {})
    out = {}
    for kind, name in _KIND_RX.items():
        parts = [globals()[name]] + list(pats.get(kind, []))
        out[kind] = re.compile("|".join("(?:%s)" % p for p in parts if p), re.I)
    fam = list(pats.get("family", []))
    out["family"] = re.compile("|".join("(?:%s)" % p for p in fam)) if fam else None
    out["single_outlet"] = re.compile(RX_SINGLE_OUTLET, re.I)
    out["gas_text"] = re.compile(RX_GAS_TEXT, re.I)
    out["floor_word"] = re.compile(RX_FLOOR_WORD, re.I)
    extra_floor = learned.get("floor_words", {})
    out["floors"] = [(fid, rx + "".join("|" + x for x in extra_floor.get(str(fid), []))) for fid, rx in FLOOR_WORDS]
    extra_type = pats.get("unit_type", {})
    out["unit_types"] = [(t, rx + "".join("|" + x for x in extra_type.get(t, []))) for t, rx in UNIT_TYPE_WORDS]
    out["exact"] = {k: v for k, v in sorted((symbol_answers or {}).items())}
    return out


# ---------------------------------------------------------------- evidence of every numeric setting
_INHERITED = "provisional, unproven: inherited from the reference reader v2 (developed on the four learning drawings, no recorded spread)"
EVIDENCE = {
    "TUBE_MM": "engine rules.sizing.TUBE_MM (copper tube outside diameters of the approved sizing)",
    "CANDIDATE_MIN_ENDS": "measured, 4 drawings: 28 gas-named layers have 1 to 821 ends at gas symbols (27 of 28 >= 4); provisional",
    "CANDIDATE_MIN_END_SHARE": ("measured, 4 drawings, bundle vocabulary: 28 gas-named layers 0.117-0.786 (25 of 28 >= 0.20); 39 other layers with "
                                "an end at a symbol 0.001-0.839 (9 >= 0.20 become questions). Touch alone does not separate gas layers; it only "
                                "selects layers to ASK about. Provisional"),
    "CANDIDATE_MIN_M": "provisional, unproven: equals STRAY_SHEET_M",
    "CANDIDATE_MIN_JOINS": "provisional, unproven: a piece of pipe continuing a gas line meets it at both ends (reviewer's case: 2); one end alone may be a wall touching a pipe",
    "COLOUR_BYBLOCK": "DXF reference: ACI 0 = BYBLOCK", "COLOUR_BYLAYER": "DXF reference: ACI 256 = BYLAYER",
    "SCALE_CANDIDATES": "the four metric drawing units (mm, cm, dm, m)",
    "SHEET_SPAN_MIN_M": "measured, 4 drawings: largest sheet 60.8 to 120.1 m long; window inherited, provisional",
    "SHEET_SPAN_MAX_M": "measured, 4 drawings: largest sheet 60.8 to 120.1 m long; window inherited, provisional",
    "SHEET_SIDE_MIN_M": "measured, 4 drawings: largest sheet 20.7 to 37.1 m wide; inherited, provisional",
    "SHEET_SHARE_MIN": _INHERITED, "SHEET_GAP_M": _INHERITED, "SHEET_CELL_M": _INHERITED, "STRAY_SHEET_M": _INHERITED,
    "TITLE_REACH_M": _INHERITED, "TITLE_LEN": _INHERITED, "SYMBOL_SHEET_MARGIN_M": _INHERITED, "SYMBOL_MAX_SIZE_M": _INHERITED,
    "RISER_SHEET_MARGIN_M": _INHERITED, "NODE_TOL_M": _INHERITED,
    "HEAL_MAX_M": "measured, 4 drawings: 62 drafting gaps healed by snap/extend, all <= 0.050 m (median 0.005 m); 29 'jumps' of 0.088-0.858 m are no longer healed",
    "SNAP_M": "measured with HEAL_MAX_M: snap gaps n=11, 0.003-0.011 m; value inherited",
    "RAY_M": "= HEAL_MAX_M; extend gaps n=51, 0.003-0.050 m",
    "JUMP_M": "= HEAL_MAX_M (was 1.30 m: metre-scale, removed by the owner's decision of 2026-12-09)",
    "JUMP_LATERAL_FRACTION": _INHERITED, "JUMP_FACING_COS": _INHERITED, "TOUCH_M": _INHERITED, "FREE_M": _INHERITED,
    "BED_TOUCH_M": _INHERITED,
    "ATTACH_NOTE_MAX_M": "coordinator decision 2026-12-10, provisional: one aggregated item per gas and floor between 0.08 and 0.30 m (= TOUCH_M); beyond, the per-unit attach question",
    "OPEN_END_IS_UNIT": "coordinator decision 2026-12-11, provisional: integration test of abb69af, a tails layer answered not-gas left four open zone-main ends that were counted as units and gave a false COMPLETE; an open end is a unit only where a terminal symbol stands",
    "DECLARED_END_M": "coordinator decision 2026-12-11: the answered place is the open end's own coordinate as the question gave it; 0.05 m only absorbs node merging (NODE_TOL_M) and rounding to a drawing unit; no drawing-based spread",
    "SOURCE_OPTIONS_MAX": "a question a person can read at once (the cap that was 10 in the code); not measured on drawings",
    "SOURCE_OPEN_ENDS_MAX": "round 8, provisional: numbered tags a whole-floor picture can still show apart; not measured on drawings",
    "PICTURE_PLACES_MAX": "round 9, provisional: integration test of 1785163 on Al-Warith, the largest questions had 27 places (O2 12 mm size texts) and 22 (MA4 12 mm), 19 dead ends on one floor; 30 covers each with every place pictured; not measured on other drawings",
    "MAIN_PLANT_RATIO": "coordinator decision 2026-12-10, provisional: reviewer's case main plant 3.5 m2 vs reserve cylinder 0.95 m2; no drawing-based spread",
    "EQUIPMENT_LABEL_M": "coordinator decision 2026-12-10, provisional (= TOUCH_M): maker's labels beside outlets measured 0.1-0.2 m from the outlet symbols on one learning drawing (n=30)",
    "NEAR_UNIT_M": "provisional, unproven: chosen to catch an outlet drawn a little off its pipe end (reviewer's case: 0.35 m); only asks, never attaches by itself", "RISER_RADIUS_MAX_M": _INHERITED, "RISER_CIRCLE_PAD_M": _INHERITED, "BOX_INSIDE_M": _INHERITED,
    "FREE_BOX_M": _INHERITED, "PORT_M": _INHERITED, "UNIT_MERGE_M": _INHERITED, "OUTLET_SET_M": _INHERITED,
    "RISER_REACH_M": _INHERITED, "RISER_MATCH_M": _INHERITED, "UNIT_REACH_M": _INHERITED, "SOURCE_REACH_M": _INHERITED,
    "UNTITLED_SHEET_MIN_PIPE_M": _INHERITED, "FLOOR_ROOF_LEVEL": "convention of the floor words above (ROOF = 90)",
    "LABEL_REACH_M": _INHERITED, "LABEL_TIE_ABS_M": "= SNAP_M, the drafting precision; provisional",
    "LABEL_TIE_RATIO": "provisional, unproven: chosen so that a text twice as far from a second pipe as from the first is read; see round-2 measurement report",
    "RISER_LABEL_REACH_M": _INHERITED, "TEXT_WIDTH_FACTOR": "typical width of a CAD text character (about 0.6 of its height); provisional",
    "ROOM_TEXT_REACH_M": _INHERITED, "ROOM_TEXTS_PER_UNIT": _INHERITED, "ROOM_TEXT_LEN": _INHERITED, "GROUP_WORDS_USED": _INHERITED,
}
