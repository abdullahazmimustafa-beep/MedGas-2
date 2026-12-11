"""Layer table: which layer carries which gas and which diameter.

The engineer names his layers. The reader PROPOSES, for every layer that holds lines, a gas and a diameter with the
evidence behind them; the engineer CONFIRMS once (the answers are kept for later projects). A layer that is not
confirmed is never calculated: its lines are excluded and listed.

Evidence, strongest first:
  * name: a whole token of the layer name names a gas ("O2-22", "VAC 28mm", "MA4_15", "OXYGEN"); a token that is a
    tube diameter (config.TUBE_MM) gives the diameter. Two gases or two diameters in one name: no proposal from the name;
  * touch: the layer's line ends stand at gas symbols (terminal units, plant, riser marks, valve boxes; boxes are not
    required). This makes a layer a candidate, it does not tell the gas;
  * colour: the layer has the colour of exactly one gas layer named by its name (weak).
Strength of a proposal (``strength``): strong = the name tells the gas; medium = the colour and the confirmed pipes the
lines continue tell the same gas; weak = the colour alone or the pipes alone; none = no gas proposed. Only strong and
medium proposals are recommended; a weak one is shown and the engineer chooses.

Answers: ``answers["layers"] = {layer name: {"gas": "O2", "diameter_mm": 22 or None} | None}`` (None = not a gas
layer). ``answers["conflicts"] = {conflict id: gas | "layer"}`` settles colour conflicts.
"""
from __future__ import annotations

import re
from collections import Counter, defaultdict

from .. import config as C
from . import geom

PIPE_TYPES = ("LINE", "LWPOLYLINE", "POLYLINE")
_SPLIT = re.compile(r"[^A-Z0-9]+")
_GAS_RX = [(g, re.compile(r"^(?:%s)$" % rx)) for g, rx in C.GAS_NAME_WORDS]
_MULTI = [(g, re.compile(r"(?<![A-Z0-9])(?:%s)(?![A-Z0-9])" % rx)) for g, rx in C.GAS_NAME_WORDS if " " in rx]
_ALL_GAS = "|".join("(?:%s)" % rx for _, rx in C.GAS_NAME_WORDS if " " not in rx)
_GAS_NUM = re.compile(r"^(%s)(\d{2,3})(?:MM)?$" % _ALL_GAS)
_NUM = re.compile(r"^(?:DN|OD|D)?(\d{2,3})(?:MM)?$")


def gases_in(text):
    """Every gas a text names (block names, texts inside a block), whole tokens only."""
    name = (text or "").upper()
    spaced = " ".join(t for t in _SPLIT.split(name) if t)
    out = set()
    for g, rx in _MULTI:
        if rx.search(spaced):
            out.add(g)
            spaced = rx.sub(" ", spaced)
    for tok in spaced.split():
        g = next((g for g, rx in _GAS_RX if rx.match(tok)), None)
        if g is None:
            m = _GAS_NUM.match(tok)
            g = next((g for g, rx in _GAS_RX if rx.match(m.group(1))), None) if m else None
        if g:
            out.add(g)
    return out


def parse_name(layer):
    """(gas or None, diameter_mm or None, [evidence notes]) from a layer name alone."""
    name = (layer or "").upper()
    spaced = " ".join(t for t in _SPLIT.split(name) if t)
    gases, dias, notes = [], [], []
    for g, rx in _MULTI:
        if rx.search(spaced):
            gases.append(g)
            spaced = rx.sub(" ", spaced)
    for tok in spaced.split():
        g = next((g for g, rx in _GAS_RX if rx.match(tok)), None)
        if g:
            gases.append(g)
            continue
        m = _GAS_NUM.match(tok)
        if m:
            gases.append(next(g for g, rx in _GAS_RX if rx.match(m.group(1))))
            dias.append(int(m.group(2)))
            continue
        m = _NUM.match(tok)
        if m:
            dias.append(int(m.group(1)))
    gases = sorted(set(gases), key=C.GAS_ORDER.index)
    gas = gases[0] if len(gases) == 1 else None
    if len(gases) > 1:
        notes.append("name names more than one gas (%s): no gas proposed from the name" % ", ".join(gases))
    tubes = sorted({d for d in dias if d in C.TUBE_MM})
    other = sorted({d for d in dias if d not in C.TUBE_MM})
    dia = tubes[0] if len(tubes) == 1 else None
    if len(tubes) > 1:
        notes.append("name holds more than one tube diameter (%s mm): no diameter from the name" % ", ".join(map(str, tubes)))
    if other and gas:
        notes.append("number(s) %s in the name are not tube diameters" % ", ".join(map(str, other)))
    if gas:
        notes.insert(0, "name gives gas %s" % gas + (" and diameter %d mm" % dia if dia else ""))
    return gas, dia, notes


def line_layers(ents):
    """{layer: {"runs", "length_units", "colours": Counter of explicit entity colours}} of layers holding open lines."""
    out = {}
    for e in ents:
        if e["t"] in PIPE_TYPES and e.get("p") and len(e["p"]) >= 2:
            rec = out.setdefault(e["l"], {"runs": 0, "length_units": 0.0, "colours": Counter(), "at": list(e["p"][0][:2])})
            rec["runs"] += 1
            pts = e["p"] + ([e["p"][0]] if e.get("closed") and len(e["p"]) > 2 else [])
            rec["length_units"] += sum(geom.seg_len(a, b) for a, b in zip(pts, pts[1:]))
            rec["colours"][e.get("c", C.COLOUR_BYLAYER)] += 1
    return out


def propose_names(ents, layer_colours):
    """First pass, from names and colours only: {layer: proposal}."""
    held = line_layers(ents)
    props = {}
    for layer in sorted(held):
        gas, dia, notes = parse_name(layer)
        props[layer] = {"layer": layer, "gas": gas, "diameter_mm": dia, "colour": layer_colours.get(layer),
                        "runs": held[layer]["runs"], "length_units": held[layer]["length_units"],
                        "evidence": notes, "from_name": gas is not None, "touch": None, "confidence": "medium" if gas else "none",
                        "at": held[layer]["at"]}
    by_colour = defaultdict(set)
    for p in props.values():
        if p["from_name"] and p["colour"] is not None:
            by_colour[p["colour"]].add(p["gas"])
    for p in props.values():
        if p["from_name"] or p["colour"] is None:
            continue
        gs = by_colour.get(p["colour"], set())
        if len(gs) == 1:
            p["colour_gas"] = next(iter(gs))
            p["evidence"].append("colour %s is the colour of the %s layer(s)" % (p["colour"], p["colour_gas"]))
    return props


def add_touch_evidence(props, touch, unit_m, joins=None, joins_proposed=None):
    """Second pass: line ends at gas symbols. ``touch``: {layer: {"ends", "units", "plant", "risers", "boxes"}}.
    ``joins``: {layer: {gas: line ends that meet a confirmed pipe of that gas}} (layers not confirmed only)."""
    joins = joins or {}
    joins_proposed = joins_proposed or {}
    for layer, p in props.items():
        p["joins"] = dict(sorted(joins.get(layer, {}).items()))
        # line ends that meet pipes of layers whose NAME proposes a gas but that the engineer has not confirmed yet: enough
        # to ask about this layer in the first round, never enough to recommend a gas
        p["joins_proposed"] = dict(sorted(joins_proposed.get(layer, {}).items()))
        t = touch.get(layer, {"ends": 0, "units": 0, "plant": 0, "risers": 0, "boxes": 0})
        p["touch"] = t
        at = t["units"] + t["plant"] + t["risers"] + t["boxes"]
        share = at / t["ends"] if t["ends"] else 0.0
        p["length_m"] = round(p.pop("length_units") * unit_m, 2)
        p["end_share"] = round(share, 3)
        if at:
            p["evidence"].append("%d of %d line ends at gas symbols (units %d, plant %d, riser marks %d, valve boxes %d)"
                                 % (at, t["ends"], t["units"], t["plant"], t["risers"], t["boxes"]))
        touches = at >= C.CANDIDATE_MIN_ENDS and share >= C.CANDIDATE_MIN_END_SHARE and p["length_m"] >= C.CANDIDATE_MIN_M
        # a line that continues a confirmed pipe at one end and stands at a gas pipe or symbol at the other is pipe-like
        met = sum(p["joins"].values()) + sum(p["joins_proposed"].values())
        joined = met >= 1 and met + at >= C.CANDIDATE_MIN_JOINS
        if p["joins"]:
            p["evidence"].append("line ends meet confirmed pipes: %s" % ", ".join("%s %d" % kv for kv in p["joins"].items()))
        if p["joins_proposed"]:
            p["evidence"].append("line ends meet pipes of layers proposed (not yet confirmed): %s" % ", ".join("%s %d" % kv for kv in p["joins_proposed"].items()))
        p["candidate"] = p["from_name"] or touches or joined
        if p["from_name"]:
            p["confidence"] = "high" if touches else "medium"
            if p.get("gas") and not p["diameter_mm"]:
                p["evidence"].append("no diameter in the name: size texts beside the pipes are used")
        elif touches or joined:
            both = sorted(set(p["joins"]) | set(p["joins_proposed"]))
            only = both if len(both) == 1 else []
            p["gas"] = p.get("colour_gas") or (only[0] if only else None)
            p["confidence"] = "low"
            p["evidence"].append("name gives no gas: the engineer says which gas, if any" + (" (colour suggests %s)" % p["gas"] if p["gas"] else ""))
        # how strong the proposal is, for the layer table: the name tells the gas = strong; the layer colour and the
        # confirmed pipes its lines continue tell the same one gas = medium; the colour alone, or the pipes alone, = weak
        p["strength"] = ("strong" if p["from_name"] and p.get("gas") else "none" if not p.get("gas")
                         else "medium" if p.get("colour_gas") and list(p["joins"]) == [p["colour_gas"]] else "weak")
        # only the colour of a gas, standing at no unit and continuing no gas pipe (grid lines, centre lines ...): listed
        # as an "other layer (not used)", answerable, never a blocking question and never counted as excluded pipe
        p["other"] = bool(p["strength"] == "weak" and not p["joins"] and not p["joins_proposed"] and not t.get("units"))
    return props


def confirm(props, answers):
    """{layer: {"gas", "diameter_mm"}} of the confirmed layers; sets each proposal's "state"."""
    given = (answers or {}).get("layers") or {}
    table = {}
    for layer, p in sorted(props.items()):
        if layer in given:
            a = given[layer]
            if a is None or not a.get("gas"):
                p["state"] = "not_gas"
                continue
            dia = a.get("diameter_mm")
            if dia is not None and int(dia) not in C.TUBE_MM:
                raise ValueError("answer for layer %r: %s mm is not a tube diameter %s" % (layer, dia, C.TUBE_MM))
            table[layer] = {"gas": a["gas"], "diameter_mm": int(dia) if dia is not None else None}
            p["state"] = "confirmed"
            p["confirmed_gas"], p["confirmed_mm"] = a["gas"], table[layer]["diameter_mm"]
        else:
            p["state"] = "unconfirmed" if p.get("candidate") else "not_candidate"
    return table


def accept_proposals(props, levels=("high", "medium")):
    """Answers that accept every proposal of the given confidence levels as it stands. For development and tests
    only (it stands in for the engineer's confirmation); the application asks."""
    return {"layers": {k: {"gas": p["gas"], "diameter_mm": p["diameter_mm"]} for k, p in sorted(props.items())
                       if p.get("candidate", p.get("from_name")) and p["gas"] and p["confidence"] in levels}}


def colour_conflicts(ents, table, layer_colours, answers):
    """Lines on a confirmed gas layer whose own colour is the colour of a DIFFERENT confirmed gas's layer (and not
    their own layer's colour). Returns ([conflict], {handle: gas or None}): None = excluded until answered."""
    colour_gas = defaultdict(set)
    for layer, t in table.items():
        c = layer_colours.get(layer)
        if c is not None:
            colour_gas[c].add(t["gas"])
    given = (answers or {}).get("conflicts") or {}
    groups = defaultdict(list)
    for e in ents:
        if e["t"] not in PIPE_TYPES or e["l"] not in table or not e.get("p"):
            continue
        c = e.get("c", C.COLOUR_BYLAYER)
        own = table[e["l"]]["gas"]
        if c in (C.COLOUR_BYLAYER, C.COLOUR_BYBLOCK) or c == layer_colours.get(e["l"]):
            continue
        others = sorted(colour_gas.get(c, set()) - {own})
        if len(others) == 1:
            groups[(e["l"], c, others[0])].append(e)
    conflicts, override = [], {}
    for (layer, c, other), es in sorted(groups.items()):
        cid = "colour:%s:%s" % (layer, c)
        pts = es[0]["p"]
        length = sum(geom.seg_len(a, b) for e in es for a, b in zip(e["p"], e["p"][1:]))
        ans = given.get(cid)
        rec = {"id": cid, "kind": "colour", "layer": layer, "layer_gas": table[layer]["gas"], "colour": c, "colour_gas": other,
               "lines": len(es), "length_units": length, "at": list(pts[0][:2]), "handles": sorted(e["h"] for e in es),
               "answer": ans}
        conflicts.append(rec)
        for e in es:
            override[e["h"]] = None if ans is None else (table[layer]["gas"] if ans == "layer" else ans)
    return conflicts, override
