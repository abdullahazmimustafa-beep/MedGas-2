"""Gases of theatre pendants from the engineer's table (v3.1, rule type ``terminal.theatre_pendants``).

The table gives, per theatre speciality, the terminal outlets of the surgeon's pendant and of the anaesthetist's
pendant. The speciality is read from the room name; a theatre whose speciality is not written, or is not in the
table, is general surgery (the engineer's footnote). The pendant's role is read from its block name; when it is not
written and the two pendants of the speciality differ, the pendant gets both sets and is flagged for the engineer.
"""
from __future__ import annotations

import re

from ..equipment.vocab import GAS_ORDER


def pendant_gases(params, block_name, room_text):
    """(gases in GAS_ORDER, {gas: outlets}, basis, needs_engineer) or None when the block is not a pendant."""
    if not re.search(params["pendant_block_regex"], block_name or "", re.I):
        return None
    spec = None
    for s in params["specialities"]:
        if s.get("room_text_regex") and re.search(s["room_text_regex"], room_text or "", re.I):
            spec = s
            break
    named = spec is not None
    if spec is None:
        spec = next(s for s in params["specialities"] if s["name"] == params["default"])
    is_s = bool(re.search(params["surgeon_regex"], block_name or "", re.I))
    is_a = bool(re.search(params["anaesthetist_regex"], block_name or "", re.I))
    review = False
    if is_s != is_a:
        outlets = dict(spec["surgeon"] if is_s else spec["anaesthetist"])
        role = "surgeon" if is_s else "anaesthetist"
    elif spec["surgeon"] == spec["anaesthetist"]:
        outlets, role = dict(spec["surgeon"]), "either pendant (same outlets)"
    else:
        outlets = {g: max(spec["surgeon"].get(g, 0), spec["anaesthetist"].get(g, 0)) for g in set(spec["surgeon"]) | set(spec["anaesthetist"])}
        role, review = "role not written in the block name: both pendants' gases", True
    basis = f"engineer's theatre table: {spec['name']}" + ("" if named else " (speciality not named: default)") + f", {role}"
    gases = [g for g in GAS_ORDER if outlets.get(g)]
    return gases, {g: outlets[g] for g in gases}, basis, review
