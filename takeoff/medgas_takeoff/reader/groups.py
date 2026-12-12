"""From the reader's units to the groups of the flow calculation: one group per valve-box zone.

Each group holds the units every gas reaches, a PROPOSED department with the words it was read from, a unit type
and review notes. Port of the reference package's draft step. The department is inferred, never confirmed: the
engineer always sees it. Where no room text and no block name tells the department it is None (unknown), not a
default: the reference reader wrote "ward" there as a placeholder; the takeoff must not calculate on a placeholder.

Counting follows the engineer's written answers (question 11 "every drawn unit is counted"):
  * a bare pipe end is not a unit when its group has unit symbols;
  * a drawn unit that one gas of its block type does not reach is counted for that gas (its pipe is missing);
  * operating theatres: one group per floor, n = the valve boxes (rooms) the gas enters.
Every such decision is written in the group's review list.
"""
import collections
import math
import re

from .. import config as C
from . import gread

ALIAS = {}          # the reader already uses the engine gas ids


def classify(words, table):
    text = " | ".join(words).upper()
    for key, pattern in table:
        m = re.search(pattern, text)
        if m:
            return key, m.group(0).strip()
    return None, None


def vote(counted_words, table):
    """The department most texts near the group's units point to; ties go to the table order."""
    score, seen = collections.Counter(), {}
    for word, n in counted_words:
        key, hit = classify([word], table)
        if key:
            score[key] += n
            seen.setdefault(key, hit)
    if not score:
        return None, None, score, seen
    order = [k for k, _ in table]
    best = max(score, key=lambda k: (score[k], -order.index(k)))
    return best, seen[best], score, seen


def room_texts(ents, gas_layers=()):
    out = []
    for e in ents:
        if e.get("t") not in ("TEXT", "MTEXT") or not e.get("s") or not e.get("p") or e.get("l", "") in gas_layers:
            continue
        t = gread.plain(e["s"])
        if C.ROOM_TEXT_LEN[0] <= len(t) <= C.ROOM_TEXT_LEN[1] and not re.fullmatch(r"[\d.,\s:x×*\-+/%]+", t) and re.search(r"[A-Za-z؀-ۿ]{2}", t):
            out.append((e["p"][0], e["p"][1], t))
    return out


def _top(counter, n=None):
    """Counter.most_common with a fixed tie-break: count descending, then first seen (insertion order)."""
    return counter.most_common(n)


def draft(model, ents, vocab=None, answers=None):
    """model: gread.read() result; ents: the dumped model-space records.
    Returns {"groups": [...], "unassigned_units": [...], "review": [...]}."""
    scale = model["scale"]
    vocab = vocab or C.vocabulary()
    texts = room_texts(ents, {k for k, p in model.get("layers", {}).items() if p.get("from_name") or p.get("state") == "confirmed"})
    # a text standing at a gas symbol labels the equipment (a maker's name, an outlet label), it is not a room name
    reach = C.EQUIPMENT_LABEL_M / model["scale"]
    gas_syms = [r["bb"] for r in model.get("symbols", []) if r["kind"] in ("term", "gasish", "box", "plant", "lva")]
    cell_l = max([max(b[2] - b[0], b[3] - b[1]) for b in gas_syms] + [reach]) + 2 * reach
    sgrid = collections.defaultdict(list)
    for b in gas_syms:
        sgrid[(int(((b[0] + b[2]) / 2) // cell_l), int(((b[1] + b[3]) / 2) // cell_l))].append(b)
    at_symbol = lambda x, y: any(gread.bdist((x, y), b) <= reach for dx in (-1, 0, 1) for dy in (-1, 0, 1)
                                 for b in sgrid.get((int(x // cell_l) + dx, int(y // cell_l) + dy), ()))
    texts = [t for t in texts if not at_symbol(t[0], t[1])]
    cell = C.ROOM_TEXT_REACH_M / scale
    grid = collections.defaultdict(list)
    for x, y, t in texts:
        grid[(int(x // cell), int(y // cell))].append((x, y, t))

    def near(p):
        cx, cy = int(p[0] // cell), int(p[1] // cell)
        found = [(math.hypot(x - p[0], y - p[1]), t) for dx in (-1, 0, 1) for dy in (-1, 0, 1) for x, y, t in grid[(cx + dx, cy + dy)]]
        return [t for d, t in sorted(found)[:C.ROOM_TEXTS_PER_UNIT] if d <= cell]

    sheets = {s["id"]: s for s in model["sheets"]}
    boxname = {s["h"]: s["n"] for s in model["symbols"]}
    parent = {}

    def find(a):
        parent.setdefault(a, a)
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    zone_of, unassigned, extra = collections.defaultdict(dict), [], collections.defaultdict(set)
    for u in model["units"]:
        placed = False
        for gas, entries in u["gas"].items():
            g = ALIAS.get(gas, gas)
            boxes = [e["boxes"][0] for e in entries if e["role"] == "zone" and e["boxes"]]
            if not boxes:
                continue
            placed = True
            for b in boxes[1:]:                          # two circuits feeding the same unit: one group
                parent[find(b)] = find(boxes[0])
            zone_of[u["h"]][g] = boxes[0]
        on_main = [ALIAS.get(gas, gas) for gas, entries in u["gas"].items() if any(e["role"] == "header" for e in entries)]
        if placed:
            for g in on_main:                            # a gas that reaches a zoned unit without passing a box of its own
                if g not in zone_of[u["h"]]:
                    zone_of[u["h"]][g] = next(iter(zone_of[u["h"]].values()))
                    extra[u["h"]].add(g)
        elif on_main:                                    # units fed from the main with no valve box found
            placed = True
            for g in on_main:
                zone_of[u["h"]][g] = "MAIN-%s" % u["sheet"]
        if not placed:
            roles = sorted({e["role"] for entries in u["gas"].values() for e in entries})
            unassigned.append({"unit": u["h"], "name": u["n"], "sheet": u["sheet"], "state": "+".join(roles) or "none", "at": [round(v, 2) for v in u["c"]]})

    groups = collections.OrderedDict()
    for u in model["units"]:
        for gas, box in zone_of.get(u["h"], {}).items():
            key = (u["sheet"], find(box))
            g = groups.setdefault(key, {"units": collections.defaultdict(set), "boxes": set(), "names": collections.Counter(), "words": collections.Counter(), "members": {}, "unit_box": collections.defaultdict(dict)})
            g["units"][gas].add(u["h"])
            g["unit_box"][gas][u["h"]] = box
            g["boxes"].add(box)
            if u["h"] not in g["members"]:
                g["members"][u["h"]] = u
                g["names"][u["n"]] += 1
                for t in near(u["c"]):
                    g["words"][t] += 1

    out, review = [], []
    for k, ((sheet, root), g) in enumerate(groups.items(), 1):
        top_words = _top(g["words"], C.GROUP_WORDS_USED)
        words = [w for w, _ in top_words]
        names = [n for n, _ in _top(g["names"])]
        dept, seen, score, seen_all = vote(top_words, C.DEPARTMENT_WORDS)
        if dept is None:
            dept, seen = classify(names, C.DEPARTMENT_WORDS)
        why, unread = [], False
        if dept is None:
            # the rules below still treat the group as a general one; the result is None unless one of them decides
            dept, seen, unread = C.GENERAL_DEPARTMENT, None, True
        elif dept == C.GENERAL_DEPARTMENT:
            why.append("department %r read from a general word; confirm" % dept)
        unit_type = next((t for t in (classify([n], vocab["unit_types"])[0] for n in names) if t), None)   # type of the most frequent block
        unit_type_state = "inferred"
        if unit_type is None:
            unit_type, unit_type_state = C.DEFAULT_UNIT_TYPE, "assumed"
            why.append("unit type not told by the block name; %s assumed" % C.DEFAULT_UNIT_TYPE)
        real = {h for h, u in g["members"].items() if u["n"] != C.UNMARKED_UNIT_NAME}
        if real and len(real) < len(g["members"]):
            for gas in list(g["units"]):
                if g["units"][gas] & real and g["units"][gas] - real:
                    why.append("%s: %d bare pipe end(s) without a unit symbol not counted (answer 11)" % (gas, len(g["units"][gas] - real)))
                    g["units"][gas] &= real
        counts = {gas: len(g["units"][gas]) for gas in C.GAS_ORDER if g["units"].get(gas)}
        by_block = collections.defaultdict(set)
        for h in real:
            if g["members"][h]["n"] != C.DECLARED_UNIT_NAME:      # a declared unit has the gases the engineer's places give it, no more
                by_block[g["members"][h]["n"]].add(h)
        for gas in list(counts):
            add = sum(len(hs - g["units"][gas]) for hs in by_block.values() if hs & g["units"][gas])
            if add:
                counts[gas] += add
                why.append("%s: %d drawn unit(s) of the same block that this gas line does not reach; counted with it (answer 11), their pipe is missing in the drawing" % (gas, add))
        if not real:
            why.append("the units of this group are bare pipe ends without a symbol; each cluster of ends was counted as one unit")
        # surgical air serves operating theatres only: a group reached by surgical air and nitrous oxide whose room is unread is a theatre
        if counts.get("SA7") and counts.get("N2O") and (seen is None or dept == C.GENERAL_DEPARTMENT):
            dept, unread = "theatre", False
            why = [w for w in why if "read from a general word" not in w]
            why.append("department 'theatre' because surgical air and nitrous oxide reach the group and the room name is not read")
        elif dept != "theatre" and counts.get("SA7"):
            why.append("surgical air in a department that is not operating theatres: another gas may be drawn on the surgical-air layer")
        # nitrous oxide serves few departments: a nearby text naming one of them is preferred over a department without it
        if counts.get("N2O") and dept not in C.N2O_DEPARTMENTS:
            alt = max((d for d in C.N2O_DEPARTMENTS if score.get(d)), key=lambda d: score[d], default=None)
            if alt:
                why.append("department %r instead of %r because nitrous oxide reaches the group and the text %r is near it" % (alt, None if unread else dept, seen_all[alt]))
                dept, seen, unread = alt, seen_all[alt], False
        common = [counts.get(x) for x in ("O2", "MA4", "VAC") if counts.get(x)]
        if dept not in C.UNEQUAL_COUNT_EXEMPT and len(set(common)) > 1:
            why.append("unequal counts of the basic gases %s: a unit not connected for one gas, or a wrong layer" % counts)
        if any(str(b).startswith("MAIN-") for b in g["boxes"]):
            why.append("units on the main with no valve box read; taken as one group, its box needs review")
        gases_extra = sorted({x for h in g["members"] for x in extra.get(h, ())})
        if gases_extra:
            why.append("gas %s reaches these units without a valve box of its own; added to the group" % ", ".join(gases_extra))
        if len(g["boxes"]) > 1:
            why.append("%d valve boxes merged because one unit is fed from them (dual circuit?)" % len(g["boxes"]))
        if unread:
            dept = None
            why.append("department not read from any room text or block name: UNKNOWN, the engineer decides; its flow is not calculated until then")
        box_key = "+".join(sorted(g["boxes"]))
        answered = (answers or {}).get("departments_by_box", {}).get(box_key)
        if answered:
            why.append("department %r given by the engineer (was %r)" % (answered, dept))
            dept, seen, unread = answered, "engineer", False
        s = sheets.get(sheet, {})
        gid = "S%s_G%d" % (sheet, k)
        out.append({"id": gid, "floor": s.get("name") or "sheet %s" % sheet, "sheet": sheet,
                    "name": " / ".join(words[:2]) or names[0],
                    "department": dept, "department_state": "unknown" if dept is None else "engineer" if seen == "engineer" else "inferred",
                    "department_read_from": seen, "box_key": box_key,
                    "box": " + ".join(sorted(boxname.get(b, b) for b in g["boxes"])),
                    "box_handles": sorted(g["boxes"]), "unit_type": unit_type, "unit_type_state": unit_type_state,
                    "units": counts,
                    "unit_types": {h: classify([u["n"]], vocab["unit_types"])[0] for h, u in g["members"].items()},
                    "unit_blocks": dict(g["names"]), "room_texts": words, "review": why,
                    "unit_handles": {gas: sorted(g["units"][gas]) for gas in C.GAS_ORDER if g["units"].get(gas)},
                    "unit_sheet": {h: u["sheet"] for h, u in g["members"].items()}, "unit_at": {h: list(u["c"]) for h, u in g["members"].items()},
                    "unit_box": {gas: dict(v) for gas, v in g["unit_box"].items()}})
        review += ["%s: %s" % (gid, w) for w in why]

    # answer 11: a drawn unit connected to no line is counted with the group of its block on the same sheet when there is exactly one
    for u in list(unassigned):
        homes = [g for g in out if u["name"] in g["unit_blocks"] and g["unit_sheet"] and next(iter(g["unit_sheet"].values())) == u["sheet"]]
        if len(homes) == 1 and homes[0]["department"] != "theatre":
            g = homes[0]
            for gas in g["units"]:
                g["units"][gas] += 1
            note = "a drawn unit (%s) connected to no line was counted with this group (answer 11); its pipe is missing in the drawing" % u["name"]
            g["review"].append(note)
            review.append("%s: %s" % (g["id"], note))
            unassigned.remove(u)

    # operating theatres: one group per floor, n = the valve boxes (rooms) the gas enters
    merged, final = {}, []
    for g in out:
        if g["department"] != "theatre":
            final.append(g)
            continue
        m = merged.get(g["floor"])
        if m is None:
            m = merged[g["floor"]] = dict(g, units={}, name="Operating theatres", box_handles=[], unit_blocks={},
                                          review=["n = number of theatre valve boxes the gas enters; confirm the number of theatres"],
                                          unit_handles={}, unit_sheet={}, unit_at={}, unit_box={}, unit_types={})
            m["boxes_n"] = 0
            final.append(m)
        m["boxes_n"] += len(g["box_handles"])
        m["box_handles"] += g["box_handles"]
        for gas in g["units"]:
            m["units"][gas] = m["units"].get(gas, 0) + len(set(g["unit_box"][gas].values()))
            m["unit_handles"].setdefault(gas, []).extend(g["unit_handles"][gas])
            m["unit_box"].setdefault(gas, {}).update(g["unit_box"][gas])
        m["unit_sheet"].update(g["unit_sheet"])
        m["unit_types"].update(g["unit_types"])
        m["unit_at"].update(g["unit_at"])
        for n, c in g["unit_blocks"].items():
            m["unit_blocks"][n] = m["unit_blocks"].get(n, 0) + c
    for m in merged.values():
        if "AGSS" not in m["units"] and m["units"].get("N2O") and any("AGSS" in u["gas"] for u in model["units"] if u["h"] in m["unit_sheet"]):
            m["units"]["AGSS"] = m["units"]["N2O"]
            m["review"].append("AGSS: theatre units carry an AGSS outlet with no valve box for it; n = the number of nitrous-oxide theatres")
            review.append("%s: %s" % (m["id"], m["review"][-1]))
        m["box"] = "%d theatre valve boxes" % m.pop("boxes_n")
        review.append("%s: %s" % (m["id"], m["review"][0]))
    for u in unassigned:
        review.append("unit %s (%s) on sheet %s is tied to no valve box (%s); review" % (u["name"], u["unit"], u["sheet"], u["state"]))
    # a sheet titled for several floors is a typical floor: its groups repeat on each of them
    for g in list(final):
        sid = next(iter(g["unit_sheet"].values()), None)
        levels = sheets.get(sid, {}).get("floors") or []
        for extra_level in levels[1:]:
            twin = dict(g, id="%s_L%s" % (g["id"], extra_level), floor="%s (level %s)" % (g["floor"], extra_level), repeat_of=g["id"],
                        review=["repeat of group %s because the sheet %r stands for more than one floor; confirm" % (g["id"], g["floor"])])
            final.append(twin)
            review.append("%s: %s" % (twin["id"], twin["review"][0]))
        if len(levels) > 1:
            g["floor"] = "%s (level %s)" % (g["floor"], levels[0])
    return {"groups": final, "unassigned_units": unassigned, "review": review}
