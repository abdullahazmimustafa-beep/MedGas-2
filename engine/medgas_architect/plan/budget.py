"""Engine 5.2: one question round, at most ``question_budget`` questions; everything else is the engine's default, ASSUMED.

    R, answers, assumed, seen = settle(propose, engineer_answers)      # every open card answered by its default
    asked = select(seen, R, budget=25)                                 # the cards worth the engineer's time, best first

``settle`` answers every open card with its default until nothing new opens, so it sees every candidate question of
every stage (pipes drawn, floor parts, sheet frames, blocks, corridors, room blocks, capacity, places, risers, valve
boxes): later cards open only once earlier ones are answered, and the defaults answer them. The engineer's answers
(``engineer_answers``; learned answers count as his) are never overridden. A default is the card's suggestion, else the
best guess of ``guess``; a card with neither (an uncertain sheet frame: kept as drawn) is listed and left as read.

``select`` scores each candidate by the units it gates (the units of its floor for corridors and risers, of its boxes
for valve boxes, the inserts of a block, the rooms or units of a room kind) with the gatekeepers first (pipes already
drawn, floor parts, sheet frames), merges exact repeats (same kind and evidence), and keeps the first ``budget``.
Deterministic: the order is (tier, units gated, no suggestion first, card order, card id).
"""
from __future__ import annotations

import json

from . import proposals as PR

BUDGET = 25                    # the owner's decision of 2026-12-12: one round, at most 25 questions
TIER = {"drawn_pipes": 3, "floor_part": 2, "sheet_frame": 1}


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
        return sug, "suggested by the " + (card["suggestion"].get("by") or "engine")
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


def _card_key(card):
    # A visual proposal can add corridor subjects, changing the card ID without changing its floor.
    return (card["kind"], card["floor"] if card["kind"] == "corridors" else card["id"])


def settle(propose, answers, rounds=14, *, engine_only=None, apply_learning=None):
    """Keep visual choices on screen. Derive every skipped answer from Python evidence alone.

    A description records a review note and cannot suppress a default. The original card IDs
    connect these notes and the assumptions to the question page seen by the engineer.
    """
    ans = json.loads(json.dumps(answers or {}))
    ans["_guess"] = True
    assumed, seen = {}, {}
    for _ in range(rounds):
        display = propose(ans)
        cards = display["cards"]
        if apply_learning:
            revised = apply_learning(cards, ans)
            if revised != ans:
                ans = revised
                continue
        # Recompute independently when visual advice exists: it can reorder block choices,
        # add a riser candidate, or preselect new regions and polygons on the corridor card.
        R = engine_only(ans) if engine_only else display
        if engine_only:
            R["items"].extend(i for i in display["items"] if i.get("code") == "L-VISUAL-RISER")
        defaults = {_card_key(c): c for c in R["cards"]}
        pseudo = []
        for card in cards:
            base = defaults.get(_card_key(card))
            value, basis = _default(base) if base else (None, "no independent proposal; the visual suggestion is not used")
            card["one_round_default"] = {"answers": value, "basis": basis}
            seen[card["id"]] = card
            assumed[card["id"]] = _assumption(card, value, basis)
            if value:
                pseudo.append(dict(base, suggestion={"by": "engine", "answers": value}))
        more = PR.recommended(pseudo, ans)
        for c in pseudo:
            if c["kind"] == "drawn_pipes":
                more["_assumed_drawn_pipes"] = True
            if c["kind"] == "riser":
                for floor in c["suggestion"]["answers"]:
                    more["risers"][floor]["assumed"] = True
        if more == ans:
            return R, ans, assumed, seen
        ans = more
    return (engine_only or propose)(ans), ans, assumed, seen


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
    """(asked, rest): the cards to ask (at most ``budget``, best first) and the others (their defaults are kept)."""
    order = {k: i for i, k in enumerate(PR.CARD_ORDER)}
    cards = [c for c in seen.values() if not (answered and c["id"] in answered)]
    key = lambda c: (-TIER.get(c["kind"], 0), -units_gated(c, R), 0 if not c.get("suggestion") else 1, order.get(c["kind"], 99), c["id"])
    groups = {}
    for c in sorted(cards, key=key):
        g = (c["kind"], json.dumps(c["signature"].get("evidence"), sort_keys=True, default=str))
        groups.setdefault(g, []).append(c)
    firsts = sorted((v[0] for v in groups.values()), key=key)
    asked = firsts[:max(0, int(budget))]
    for c in asked:
        c["gates_units"] = units_gated(c, R)
        rep = groups[(c["kind"], json.dumps(c["signature"].get("evidence"), sort_keys=True, default=str))][1:]
        if rep:
            c["repeats"] = [r["id"] for r in rep]
    ids = {c["id"] for c in asked}
    return asked, [c for c in cards if c["id"] not in ids]
