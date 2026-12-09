"""Equipment vocabulary (v3.0). Gas ids are the package's (surgical air = SA7; drawn on layer MA7): general tokens only. Gas sets per terminal type come from the engineer's
drawings (config/learned_style.json, with evidence) and the room-gas table; nothing names one drawing."""
from __future__ import annotations

import json
import re
import unicodedata
from functools import lru_cache
from pathlib import Path

CONFIG = Path(__file__).resolve().parent.parent / "config"
GAS_ORDER = ["O2", "N2O", "MA4", "SA7", "VAC", "AGSS", "CO2"]   # package ids (surgical air = SA7)
ALIASES = {"O2": ["O2", "OXYGEN"], "N2O": ["N2O", "NITROUSOXIDE"], "MA4": ["MA4", "MEDAIR", "MEDICALAIR"],
           "SA7": ["SA7", "MA7", "SURGICALAIR"], "VAC": ["VAC", "VACUUM", "SUCTION"], "AGSS": ["AGSS", "AGS"], "CO2": ["CO2"]}
EQUIPMENT_LAYER = re.compile(r"GAZ|MED\W*GAS|MEDICAL\W*GAS|^MG[-_]", re.I)
ROLES = [("avsu", r"A[VB]SU|ZONE\s*VALVE|VALVE\s*BOX|\bZVB\b"),
         ("line_valve", r"\bLVA|VANA|LINE\s*VALVE|ISOLAT|BALL\s*VALVE|\bLV\s*\d+\s*MM\b"),      # v3.3: "LV 28 mm" = line valve with its size
         ("plant", r"MANI[A-Z]*D|MANIFOLD|TANK|PUMP|CYLINDER|COMPRESS|DRYER|FILTER|PLANT|REFRIG|\bVIE\b|\bPSA\b|GENERATOR"),
         ("annotation", r"LOGO|ARROW|NORTH|TITLE|LEGEND|FLOWMETER"),
         ("terminal", r"OUTLET|BHU|BED\s*HEAD|PENDANT|BRIDGE|COLUMN|MODULE|GASES|\bGAS\b|\d\s*GAS|TERMINAL|HEADWALL|TRUNKING")]
BASE_GAS_TOKENS = ["O2", "N2O", "MA4", "MA7", "SA7", "VAC", "AGSS", "AGS", "CO2", "OXYGEN", "VACUUM", "SUCTION"]


def _token_rx(alternatives):
    return re.compile(r"(?<![A-Z0-9])(" + "|".join(alternatives) + r")(?![A-Z0-9])", re.I)


GAS_TOKEN = _token_rx(BASE_GAS_TOKENS)
COUNT = re.compile(r"(?<![A-Z0-9])(\d+)\s*-?\s*G(?:AS\w*)?\b", re.I)      # v3.3: GASESS, GASES2 are still a count
THEATRE = ["O2", "N2O", "MA4", "SA7", "VAC", "AGSS"]
RESUS = ["O2", "N2O", "MA4", "VAC", "AGSS"]
BED = ["O2", "MA4", "VAC"]


def norm(name: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", (name or "").upper())


UNAMBIGUOUS_GAS_TOKENS = {"N2O", "MA4", "MA7", "SA7", "AGSS", "OXYGEN"}   # no other building service uses these words
MEDICAL_SIGNAL = re.compile(r"GAZ|MED\W*GAS|MEDICAL\W*GAS|^MG[-_]|MGPS|\bGAS(ES)?\b", re.I)


def _fold(s):
    s = str(s or "")
    if s.isascii():
        return s
    return "".join(ch for ch in unicodedata.normalize("NFKD", s) if not unicodedata.combining(ch))


def _layer_words():
    """task M: further gas words for layer names, from config/conventions.json "gas_layer_words" (configuration only)."""
    try:
        cfg = json.loads((CONFIG / "conventions.json").read_text(encoding="utf-8")).get("gas_layer_words", {})
    except (OSError, ValueError):
        cfg = {}
    words = {norm(_fold(w["word"])): (w["gas"], bool(w.get("alone")), bool(w.get("generic")), _fold(w["word"]).upper())
             for w in cfg.get("words", [])}
    ctx = cfg.get("medical_context") or []
    return words, (re.compile("|".join(f"(?:{_fold(x)})" for x in ctx), re.I) if ctx else re.compile(r"(?!x)x"))


LAYER_WORDS, MEDICAL_CONTEXT = _layer_words()
# phrases first, then longer words, so that SURGICAL AIR is read before AIR; the package's own tokens keep their order
_EXTRA = sorted({v[3] for v in LAYER_WORDS.values()}, key=lambda w: (-len(w.split()), -len(w), w))
LAYER_GAS_TOKEN = _token_rx([r"\s*".join(map(re.escape, w.split())) for w in _EXTRA] + BASE_GAS_TOKENS)


def _layer_canon(tok):
    k = norm(_fold(tok))
    return LAYER_WORDS[k][0] if k in LAYER_WORDS else _canon(tok)


def gas_of_layer(name: str):
    """The gas a layer carries: the whole name is a gas alias, or exactly one gas token appears in it as a word
    ("+MEDİKAL GAZ O2 HATTI", "MEDICAL GAS VACUUM LINE"). Words other services also use (O2, CO2, VAC, VACUUM,
    SUCTION, AGS: fire CO2, pump suction, vacuum cleaning, O2 sensors) count only in a name that also says medical
    gas. Two different gases in one name: None (ambiguous). task M: the further words of config/conventions.json
    "gas_layer_words" (other languages; case and diacritics ignored) follow the same rule, except that a word other
    services use (alone=false) needs a medical-gas name ("medical_context"), not a plain GAS or GAZ; a generic word
    (AIR) yields to a specific gas id in the same name."""
    n = norm(name)
    for g, al in ALIASES.items():
        if n in al:
            return g
    up = _fold(name).upper()
    nf = norm(up)
    if nf in LAYER_WORDS and LAYER_WORDS[nf][1]:
        return LAYER_WORDS[nf][0]
    toks = [m.group(1) for m in LAYER_GAS_TOKEN.finditer(up)]
    # a configured word other services use (AIR, VIDE...) needs a medical-gas name, not just GAS / GAZ (fuel gas)
    toks = [t for t in toks if not (norm(t) in LAYER_WORDS and not LAYER_WORDS[norm(t)][1]) or MEDICAL_CONTEXT.search(up)]
    alone = lambda t: t in UNAMBIGUOUS_GAS_TOKENS or (norm(t) in LAYER_WORDS and LAYER_WORDS[norm(t)][1])
    if not toks or not (MEDICAL_SIGNAL.search(up) or all(alone(t) for t in toks)):
        return None
    specific = {_layer_canon(t) for t in toks if not (norm(t) in LAYER_WORDS and LAYER_WORDS[norm(t)][2])}
    found = specific or {_layer_canon(t) for t in toks}
    return found.pop() if len(found) == 1 else None


def is_equipment_layer(name: str) -> bool:
    return gas_of_layer(name) is not None or bool(EQUIPMENT_LAYER.search(name or ""))


def role_of_block(name: str, definition=None) -> str:
    """v3.3: a block whose name says nothing but whose definition carries gas labels is a terminal unit. A role the
    name does give is never overridden."""
    for role, rx in ROLES:
        if re.search(rx, name or "", re.I):
            return role
    return "terminal" if definition else "unknown"


def _canon(tok: str) -> str:
    t = norm(tok)
    for g, al in ALIASES.items():
        if t in al:
            return g
    return t


@lru_cache(maxsize=1)
def learned():
    p = CONFIG / "learned_style.json"
    return json.loads(p.read_text()) if p.exists() else {}


def terminal_gases(name: str, definition=None):
    """(gases in GAS_ORDER, basis). Gases the engineer wrote in the name win; then (v3.3) the gas labels inside the
    block definition; then the unit type; then the outlet count; else the bed-head default. Basis tells which
    (``name`` / ``block labels`` / ``type:<t>`` / ``count:<n>`` / ``default``). When the name and the labels both
    give a full set and differ, the name stays and the basis says CONFLICT: it is shown, not settled."""
    up = (name or "").upper()
    explicit = {_canon(m.group(1)) for m in GAS_TOKEN.finditer(up)}
    m = COUNT.search(up)
    n = int(m.group(1)) if m else None
    labelled = list(definition.services) if definition else []
    if explicit and (n is None or len(explicit) >= n):          # the gases written in the name win
        gases = [g for g in GAS_ORDER if g in explicit]
        if labelled and set(labelled) != set(gases):
            return gases, f"name (CONFLICT: labels inside the block give {','.join(labelled)})"
        return gases, "name"
    if labelled:
        return labelled, "block labels"
    if re.search(r"PENDANT|COLUMN", up):
        base, basis = list(THEATRE), "type:theatre pendant"
    elif re.search(r"BRIDGE|TRAUMA|RESUS", up):
        base, basis = list(RESUS), "type:resuscitation"
    elif re.search(r"MODULE", up) and n is not None and n >= 5:
        base, basis = list(RESUS), f"type:{n}-gas module"
    elif n == 2 or re.search(r"\b2\s*GAS", up):
        base, basis = ["O2", "VAC"], "count:2"
    elif n is not None and n >= 5:
        base, basis = list(RESUS), f"count:{n}"
    elif n in (3, 4) or re.search(r"BHU|BED\s*HEAD|ICU|NICU|LDR", up):
        base, basis = list(BED), f"count:{n}" if n else "type:bed head"
    elif explicit:
        return [g for g in GAS_ORDER if g in explicit], "name"
    else:
        base, basis = list(BED), "default"
    gases = set(base) | explicit
    return [g for g in GAS_ORDER if g in gases], basis + ("+name" if explicit - set(base) else "")


def avsu_gases(name: str, definition=None):
    """v3.3: the valves a box lists inside its block definition are its gases; the count in the name is the fallback."""
    if definition:
        return list(definition.services), "block labels"
    up = (name or "").upper()
    explicit = {_canon(m.group(1)) for m in GAS_TOKEN.finditer(up)}
    m = re.search(r"(\d+)\s*-\s*(\d+)\s*G|(\d+)\s*G", up)
    n = int(m.group(2) or m.group(3)) if m else None
    base = {2: ["O2", "VAC"], 3: BED, 4: ["O2", "N2O", "MA4", "VAC"], 5: RESUS, 6: THEATRE}.get(n)
    if base is None:
        return None, "unknown"
    gases = set(base) | explicit
    return [g for g in GAS_ORDER if g in gases], f"count:{n}"


_ATTR_SPLIT = re.compile(r"\s*(?:[,;/+&|]|\s)\s*")
_YES = re.compile(r"^\s*(?:[1-9]\d*|YES|Y|TRUE|X|ON)\s*$", re.I)


def gases_of_attributes(attribs):
    """engine 4.1: the gases a block's own attributes declare (per insert, like the labels of its definition):
    a value that is a gas label ("O2"), a value listing only gases ("O2, VAC, MA4"; "O2/VAC"), or a tag that is a gas
    label with a positive count or yes ("O2" = "2"). Anything else in the attributes says nothing. [] when none."""
    from .definition import label_gas
    found = set()
    for tag, value in sorted((attribs or {}).items()):
        v = str(value or "").strip()
        g = label_gas(v)
        if g:
            found.add(g); continue
        toks = [t for t in _ATTR_SPLIT.split(v) if t]
        gs = [label_gas(t) or (_canon(t) if GAS_TOKEN.fullmatch(t) else None) for t in toks]
        if toks and all(gs):
            found.update(gs); continue
        tg = label_gas(str(tag or ""))
        if tg and _YES.match(v):
            found.add(tg)
    return [g for g in GAS_ORDER if g in found]
