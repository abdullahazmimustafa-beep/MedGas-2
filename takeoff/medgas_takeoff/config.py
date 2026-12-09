"""Settings of the takeoff reader and calculation (changeable; nothing here names a drawing).

Every tolerance of the reader lives here with a one-line note. Lengths are in METRES of the building; the reader
converts them with the drawing unit the engineer chose. The values are those of the reference reader this bundle was
ported from (reference package v1.27, reader v2), which was developed on four drawings; they are evidence-based
defaults, not fitted constants of one drawing. The vocabularies are word lists (data), extendable without touching
the logic.
"""

# ---------------------------------------------------------------- gas layers
# Gas id -> pattern the WHOLE layer name must match (case-insensitive). Evidence of varying strength: a layer that
# matches nothing is never guessed (see SUSPECT_LAYER_MIN_BOXES).
GAS_LAYER_PATTERNS = [
    ("O2", r"(O2|OXYGEN|OXY)"),
    ("N2O", r"(N2O|NITROUS( OXIDE)?)"),
    ("MA4", r"(MA4|MA|MED(ICAL)?[ _-]?AIR([ _-]?4)?)"),
    ("MA7", r"(MA7|SA7?|SURGICAL[ _-]?AIR)"),
    ("VAC", r"(VAC|VACUUM|MV)"),
    ("AGSS", r"(AGSS?|AGS)"),
    ("CO2", r"(CO2)"),
]
# Reader gas id -> the engine's gas id (the engine calls surgical air SA7).
ENGINE_GAS = {"MA7": "SA7"}
# Order in which gases are processed and reported (engine ids).
GAS_ORDER = ("O2", "N2O", "MA4", "SA7", "VAC", "AGSS", "CO2")
# When a gas has no readable riser between two sheets, the riser position is borrowed from the first of these
# gases that has one (engine ids, fixed order = fixed tie-break).
RISER_REFERENCE_ORDER = ("MA4", "VAC", "O2", "N2O", "SA7", "CO2")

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
SNAP_M = 0.03               # a free end this close to another node is joined to it (drafting gap)
RAY_M = 0.08                # a free end is extended (or pulled back) this far along its own direction onto a run
JUMP_M = 1.30               # two free ends facing each other in line within this distance are joined (pipe broken for a symbol or text)
JUMP_LATERAL_FRACTION = 1.0 / 3.0   # ... when their lateral offset is within SNAP_M times this ...
JUMP_FACING_COS = -0.98     # ... and their directions are opposite within about 11 degrees
TOUCH_M = 0.30              # a pipe end this close to a strong gas symbol is attached to it
FREE_M = 0.12               # same for a weak symbol (an architect's exported family)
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
RISER_MATCH_M = 1.0         # riser marks of two floors agree when they line up within this distance
UNIT_REACH_M = 0.60         # an unmarked unit is fed by pipe nodes within this distance of its centre
SOURCE_REACH_M = 3.0        # the source is the pipe end nearest a plant symbol, within this distance
STUB_REACH_M = 4.0          # a riser stub drawn beside the main is joined to the main across at most this gap
UNTITLED_SHEET_MIN_PIPE_M = 30.0   # an untitled sheet with more pipe than this is reported as not linked to the building
FLOOR_ROOF_LEVEL = 90       # floor ids from this value up are order markers (roof), not storey counts

# ---------------------------------------------------------------- size labels
# A size label is a leader text naming a gas and a diameter; group 1 = gas, group 2 = millimetres.
SIZE_LABEL_PATTERN = r"(O2|N2O|MA4|MA7|SA7|VAC|AGSS?|CO2)\s*[:=]?\s*(\d{2,3})\s*mm"
SIZE_LABEL_GAS = {"MA7": "SA7", "AGS": "AGSS"}   # gas word on a label -> engine gas id
LABEL_REACH_M = 1.50        # a leader tip sizes a pipe of its gas within this distance
LABEL_TIE_M = 0.03          # two pipes whose distances to the tip differ by no more than this cannot be told apart: ambiguous (= SNAP_M, the drafting precision)
RISER_LABEL_REACH_M = 3.0   # a label that sizes no drawn pipe, this close to a riser end, sizes the riser

# ---------------------------------------------------------------- groups and departments
ROOM_TEXT_REACH_M = 8.0     # room texts within this distance of a unit vote for the department of its group
ROOM_TEXTS_PER_UNIT = 2     # the nearest texts taken per unit
ROOM_TEXT_LEN = (2, 40)     # a room text has between these many characters
GROUP_WORDS_USED = 6        # the most frequent texts of a group that vote

# ---------------------------------------------------------------- a layer that may be a gas but matches none
# A layer is asked about (never guessed, never dropped silently) when its lines behave like pipes, all three:
SUSPECT_LAYER_MIN_BOXES = 2        # its lines enter and leave (two ends within PORT_M) at least this many valve boxes
SUSPECT_LAYER_MIN_END_SHARE = 0.2  # at least this share of its line ends stand at valve boxes or terminal units (synthetic pipe layer: 0.5; walls and dimensions pass by symbols, they rarely end at them)
# ... and it holds at least STRAY_SHEET_M of line.

# ---------------------------------------------------------------- vocabularies (block names; case-insensitive)
RX_BOX = r"AVSU|ABSU|ZONE ?VALVE|VALVE ?BOX|\bZVB?\b"
RX_LINE_VALVE = r"^LVA|LINE ?VALVE|^LV\b|\bLVA\b"
RX_TERMINAL = r"BHU|BED ?HEAD|OUTLET|PENDANT|PENDENT|MODULE|\bBR\b|BRIDGE|^hb\d|^pen\d|COLUMN|RAIL|TROLLEY"
RX_PLANT = (r"MANI|CYLINDER|PLANT|PUMP|COMPRESS|TANK|DRYER|DRUER|FILTER|GENERATOR|\bVIE\b|\bLOX\b|RECEIVER|REDUC|"
            r"^GA ?\d|^[GB]MED|COAL")
RX_BED = r"^BED\b|PATIENT BED|INCUBATOR|STRETCHER|\bCOT\b|OPERATING TABLE|TABLE_ OPERATING|سرير"
RX_NOT_GAS = (r"COMMUNICATION|MATV|\bTV\b|TELEPHONE|DATA|SOCKET|POWER|SWITCH|NURSE|\bCALL\b|CURTAIN|SCREEN|TRACK|LOCKER|"
              r"CHAIR|DISPENSER|BRACKET|\bBINS?\b|LIGHT|LAMP|SINK|BASIN|DOOR|WINDOW|MONITOR")
RX_FAMILY = r"-\d{5,7}-|-V\d+-"          # architect's exported families (name-id-view): weak evidence
RX_SINGLE_OUTLET = (r"^(OXYGEN|O2|VACUUM|SUCTION|VAC|MA4|MA7|N2O|AGSS?|CO2|MEDICAL AIR|AIR)\b|"
                    r"OUTLET - (OXYGEN|SUCTION|MEDICAL AIR)")
RX_GAS_TEXT = r"\b(O2|N2O|VAC|MA4|MA7|SA7|AGSS?|CO2|OXYGEN|VACUUM)\b"     # a block holding such a text is gas equipment

# Floor id <- words of a sheet title (English and Arabic, with the misspellings met in drawings).
FLOOR_WORDS = [
    (-1, r"BA[ES]{1,2}M[AE]NT|\bPIT\b|قبو|سرداب"),
    (0, r"GROUND|\bGR\b|\bG\.?F\b|ارضي|أرضي"),
    (1, r"FIRST|\b1 ?ST\b|الاول|الأول"),
    (2, r"SECOND|\b2 ?ND\b|\b2 ?ST\b|الثاني"),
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
    ("pendant", r"PEND|\bPEN\d*\b|BRIDGE|COLUMN|\bBR\b|BOOM|CEILING"),
    ("wall_outlet", r"OUTLET|WALL|MODULE"),
    ("bedhead", r"BHU|\bHB\d*\b|BED\s*HEAD|\bBU\b"),
]
DEFAULT_UNIT_TYPE = "bedhead"               # used, and said, when no word of the block name tells the type
UNMARKED_UNIT_NAME = "unmarked pipe ends"   # the name the reader gives a unit drawn as bare pipe ends
