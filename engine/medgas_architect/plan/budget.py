"""Engine 5.2: one question round, at most ``question_budget`` questions; everything else is the engine's default, ASSUMED.

    R, answers, assumed, seen = settle(propose, engineer_answers)      # every open card answered by its default
    asked = select(seen, R, budget=25)                                 # the cards worth the engineer's time, best first

``settle`` answers every open card with its default until nothing new opens, so it sees every candidate question of
every stage (pipes drawn, floor parts, sheet frames, blocks, corridors, room blocks, capacity, places, risers, valve
boxes): later cards open only once earlier ones are answered, and the defaults answer them. The engineer's answers
(``engineer_answers``; learned answers count as his) are never overridden. A default is the card's suggestion, else the
best guess of ``guess``; a card with neither (an uncertain sheet frame: kept as drawn) is listed and left as read.

``select`` scores each candidate by the units it gates (the units of its floor for corridors and risers, of its boxes
for valve boxes, the inserts of a block, the rooms or units of a room kind), merges exact repeats (same kind and
evidence), and serves the kinds in turn (``PAGE_ORDER``: the blocks first, sheet frames last) until ``budget`` is spent.
Deterministic: within a kind the order is (units gated, no suggestion first, card id).
"""
from __future__ import annotations

import json

from . import proposals as PR

BUDGET = 10                    # the owner, 2026-12-12 23:45: few questions (5.2: 25), only those that change the result most
# 5.3 (owner, 2026-12-12 23:45): the kinds worth the engineer's time: what decides the kind of a block and where the
# pipes start. Corridors are the engine's own reading (not asked); places, capacities, valve boxes and sheet
# frames take their default. A floor part is asked: the blocks drawn in it wait for the answer. Everything not asked is
# ASSUMED and listed, to be corrected at the edit stage.
ASK_KINDS = ("drawn_pipes", "room_block", "unknown_block", "legend_block", "riser", "floor_part")
# 5.3: the order of the kinds on the one page, and of their turns (``select``); a kind not named comes after, in card order
PAGE_ORDER = ["drawn_pipes", "room_block", "unknown_block", "legend_block", "unit_place", "unit_capacity", "corridors", "riser",
              "valve_box", "valve_box_place", "floor_part", "sheet_frame"]


def guess(card):
    """The best guess for a card without a suggestion: ({subject key: value}, basis) or (None, why it stays as read)."""
    k = card["kind"]
    subs = card["subjects"]
    if k == "drawn_pipes":
        return {s["key"]: "route_anew" for s in subs}, "ASSUMED: the drawn pipes are ignored and the network is routed anew"
    if k == "legend_block":
        opt = next((o["value"] for o in card["answers"] if o["value"] != "none"), "none")
        return {s["key"]: opt for s in subs}, "ASSUMED: the first candidate standard block"
    if k == "unknown_block":
        out = {}
        for s in subs:
            near = s.get("nearest") or []
            if "layer" in (s.get("clues") or []) and near:
                out[s["key"]] = near[0]["block"]
            else:
                out[s["key"]] = "none"
        on_gas = any("layer" in (s.get("clues") or []) for s in subs)
        return out, ("ASSUMED: on a gas layer, read as the nearest standard block by its content" if on_gas
                     else "ASSUMED: not on a gas layer, read as not a medical-gas item")
    if k == "room_block":
        opt = next((o["value"] for o in card["answers"] if o["value"] != "none"), "none")
        return {s["key"]: opt for s in subs}, "ASSUMED: the first standard block the legend names for this room kind"
    if k == "sheet_frame":
        return None, "kept as drawn (part of the reading), listed"
    # any other card: its first real option (a riser: the first candidate, shaft marks before shaft regions)
    opt = next((o["value"] for o in card.get("answers") or [] if o["value"] not in ("none", "skip", "stop", "edit_stage", "keep")), None)
    if opt is not None and k not in ("corridors",):
        return {s["key"]: opt for s in subs}, "ASSUMED: the first option the engine offers"
    return None, (card.get("default") or {}).get("note") or "left as read"


def _default(card):
    sug = (card.get("suggestion") or {}).get("answers")
    if sug:
        by_name = next((x["suggested_by_name"]["basis"] for x in card.get("subjects") or [] if x.get("suggested_by_name")), None)
        return sug, "suggested by the " + (card["suggestion"].get("by") or "engine") + (f" from the block's name ({by_name})" if by_name else "")
    return guess(card)


def _assumption(card, value, basis):
    keys = [str(s.get("key")) for s in card["subjects"]]
    shown = value
    if card["kind"] == "corridors" and value:
        yes = [s.get("label") or s.get("region") or s.get("declared") for s in card["subjects"] if value.get(s["key"]) == "corridor"]
        shown = {"corridors": yes, "of": len(card["subjects"])}
    elif card["kind"] == "riser" and value:
        opt = {o["value"]: o for o in card["answers"]}
        shown = {k: (opt.get(v) or {}).get("xy_m") or v for k, v in value.items()}
    return {"card": card["id"], "kind": card["kind"], "floor": card.get("floor"), "question": card["title"],
            "subjects": keys[:8], "subjects_count": len(keys), "value": shown, "basis": basis}


def settle(propose, answers, rounds=14):
    """Answer every open card with its default. Returns (R, answers, assumed {card id: entry}, seen {card id: card})."""
    ans = json.loads(json.dumps(answers or {}))
    ans["_guess"] = True
    assumed, seen = {}, {}
    R = None
    for _ in range(rounds):
        R = propose(ans)
        pseudo = []
        for c in R["cards"]:
            if c.get("described"):
                continue
            seen[c["id"]] = c
            value, basis = _default(c)
            assumed[c["id"]] = _assumption(c, value, basis)
            if value:
                pseudo.append(dict(c, suggestion={"by": "engine", "answers": value}))
        more = PR.recommended(pseudo, ans)
        if more == ans:
            break
        ans = more
    return R, ans, assumed, seen


def units_gated(card, R):
    """How many units a card's answer decides (its score)."""
    k, fid = card["kind"], card.get("floor")
    units = R["units"] + [u for u in R.get("proposed_units") or [] if u not in R["units"]]
    on_floor = sum(1 for u in units if u["floor"] == fid)
    if k in ("corridors", "riser", "corridor_split"):
        return max(on_floor, 1)
    if k == "valve_box":
        return sum(int(s.get("units") or 0) for s in card["subjects"]) or 1
    if k in ("legend_block", "unknown_block"):
        return sum(int(s.get("inserts") or 0) for s in card["subjects"]) or 1
    if k == "room_block":
        return sum(max(int(s.get("positions_drawn") or 0), int(s.get("rooms") or 0)) for s in card["subjects"]) or 1
    if k in ("unit_place",):
        return sum(int(s.get("units") or 0) for s in card["subjects"]) or 1
    if k == "unit_capacity":
        return sum(int(s.get("positions_drawn") or s.get("rooms") or 0) for s in card["subjects"]) or 1
    return on_floor or 1


def select(seen, R, budget=BUDGET, answered=None):
    """(asked, rest): the cards to ask (at most ``budget``) and the others (their defaults are kept).

    5.3 (owner, 2026-12-12 23:20): the page starts with the blocks and no kind of question takes the whole page. The
    kinds are served in turn in ``PAGE_ORDER`` (pipes already drawn, then the blocks: the standard block of a room kind,
    an unclear block, a look-alike, the place and the capacity of a unit; then corridors, risers, valve boxes; floor
    parts and sheet frames last), one card of each kind per turn, the card that gates most units first, until the
    budget is spent. The page lists the chosen cards kind by kind in the same order. Only the kinds of ``ASK_KINDS`` are
    asked; the other candidates are in ``rest`` with their defaults."""
    cards = [c for c in seen.values() if not (answered and c["id"] in answered)]
    every, cards = cards, [c for c in cards if c["kind"] in ASK_KINDS]
    rank = {k: i for i, k in enumerate(PAGE_ORDER)}
    kind_rank = lambda k: rank.get(k, len(PAGE_ORDER) + (PR.CARD_ORDER.index(k) if k in PR.CARD_ORDER else 99))
    key = lambda c: (-units_gated(c, R), 0 if not c.get("suggestion") else 1, c["id"])
    groups = {}
    for c in sorted(cards, key=lambda c: (kind_rank(c["kind"]),) + key(c)):
        g = (c["kind"], json.dumps(c["signature"].get("evidence"), sort_keys=True, default=str))
        groups.setdefault(g, []).append(c)
    by_kind = {}
    for v in groups.values():
        by_kind.setdefault(v[0]["kind"], []).append(v[0])
    kinds = sorted(by_kind, key=kind_rank)
    for k in kinds:
        by_kind[k].sort(key=key)
    asked, turn = [], 0
    cap = max(0, int(budget))
    while len(asked) < cap and any(turn < len(by_kind[k]) for k in kinds):
        for k in kinds:
            if turn < len(by_kind[k]) and len(asked) < cap:
                asked.append(by_kind[k][turn])
        turn += 1
    asked.sort(key=lambda c: (kind_rank(c["kind"]),) + key(c))
    for c in asked:
        c["gates_units"] = units_gated(c, R)
        rep = groups[(c["kind"], json.dumps(c["signature"].get("evidence"), sort_keys=True, default=str))][1:]
        if rep:
            c["repeats"] = [r["id"] for r in rep]
    ids = {c["id"] for c in asked}
    return asked, [c for c in every if c["id"] not in ids]
