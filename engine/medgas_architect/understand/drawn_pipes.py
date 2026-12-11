"""Pipes already drawn in the input drawing (engine 5.0, legend mode).

    d2, pipes = split(d)                       # top-level lines on gas layers leave the reading; d itself is not changed
    report = measure(pipes, floors, f)

A line drawn directly in the drawing (not inside a block) on a layer that names one medical gas (equipment/vocab.py
``gas_of_layer``: the same rule the marked-drawing reader uses) is a drawn pipe, never a wall. The legend mode takes
them out of the wall reading and reports them. A drawn NETWORK is asked about (calculate the drawn pipes, route anew, or
stop; the engine never routes over one silently). Evidence of a network, both needed (``is_network``):
  length      the floors hold at least MIN_ASK_M of such lines
  connection  the lines reach at least MIN_UNITS of the drawing's placed units or valve boxes (within REACH_M of the block)
Lines on gas layers that are not a network (a mark beside a shaft, symbol detail of a plant drawn loose) are listed with
their length and not asked about. Line work inside blocks on gas layers belongs to the units and is not touched.

Provisional thresholds (no measured evidence; one real drawing without a network had 7 m of such lines on its floors,
touching no unit): MIN_ASK_M 10 m, MIN_UNITS 2, REACH_M 0.5 m.
"""
from __future__ import annotations

import copy
import math

MIN_ASK_M = 10.0
MIN_UNITS = 2
REACH_M = 0.5


def split(d):
    from ..equipment import vocab
    gas = {}
    keep, pipes = [], []
    for s in d.segments:
        if s[5] is None:
            g = gas.get(s[4])
            if g is None:
                g = gas[s[4]] = vocab.gas_of_layer(s[4]) or ""
            if g:
                pipes.append((s[0], s[1], s[2], s[3], s[4], g))
                continue
        keep.append(s)
    if not pipes:
        return d, []
    d2 = copy.copy(d)
    d2.segments = keep
    return d2, pipes


def measure(pipes, floors, f):
    """{"in_floors_m", "outside_floors_m", "by_gas": {gas: {"length_m", "segments", "layers"}} (inside floors),
    "by_floor": {floor name: {"length_m", "bbox": drawing units, "by_gas": {gas: m}}}, "long_enough", "min_ask_m"}."""
    by_gas, by_floor, outside = {}, {}, 0.0
    plans = [fl for fl in floors if not fl.auxiliary]
    for x0, y0, x1, y1, layer, g in pipes:
        ln = math.hypot(x1 - x0, y1 - y0) * f
        mx, my = (x0 + x1) / 2, (y0 + y1) / 2
        fl = next((p for p in plans if p.bbox[0] <= mx <= p.bbox[2] and p.bbox[1] <= my <= p.bbox[3]), None)
        if fl is None:
            outside += ln
            continue
        e = by_gas.setdefault(g, {"length_m": 0.0, "segments": 0, "layers": set()})
        e["length_m"] += ln; e["segments"] += 1; e["layers"].add(layer)
        b = by_floor.setdefault(fl.name, {"id": fl.id, "length_m": 0.0, "bbox": [min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1)], "by_gas": {}})
        b["length_m"] += ln
        b["by_gas"][g] = b["by_gas"].get(g, 0.0) + ln
        b["bbox"] = [min(b["bbox"][0], x0, x1), min(b["bbox"][1], y0, y1), max(b["bbox"][2], x0, x1), max(b["bbox"][3], y0, y1)]
    total = sum(e["length_m"] for e in by_gas.values())
    return {"in_floors_m": round(total, 1), "outside_floors_m": round(outside, 1),
            "by_gas": {g: {"length_m": round(e["length_m"], 1), "segments": e["segments"], "layers": sorted(e["layers"])} for g, e in sorted(by_gas.items())},
            "by_floor": {n: {"id": b["id"], "length_m": round(b["length_m"], 1), "bbox": [round(float(v), 3) for v in b["bbox"]],
                             "by_gas": {g: round(v, 1) for g, v in sorted(b["by_gas"].items())}} for n, b in sorted(by_floor.items())},
            "long_enough": total >= MIN_ASK_M, "min_ask_m": MIN_ASK_M, "min_units": MIN_UNITS, "reach_m": REACH_M,
            "rule": "lines drawn directly on a layer that names one medical gas are drawn pipes, not walls"}


def _hits(seg, box):
    """True when the segment touches the axis-parallel box (Liang-Barsky)."""
    x0, y0, x1, y1 = seg
    dx, dy = x1 - x0, y1 - y0
    t0, t1 = 0.0, 1.0
    for p, q in ((-dx, x0 - box[0]), (dx, box[2] - x0), (-dy, y0 - box[1]), (dy, box[3] - y0)):
        if p == 0:
            if q < 0:
                return False
            continue
        t = q / p
        if p < 0:
            t0 = max(t0, t)
        else:
            t1 = min(t1, t)
        if t0 > t1:
            return False
    return True


def units_reached(pipes, boxes, f):
    """How many of the boxes (bbox of placed units and valve boxes, drawing units) a drawn pipe reaches within REACH_M."""
    r = REACH_M / f
    n = 0
    for b in boxes:
        big = (b[0] - r, b[1] - r, b[2] + r, b[3] + r)
        if any(_hits(p[:4], big) for p in pipes
               if not (max(p[0], p[2]) < big[0] or min(p[0], p[2]) > big[2] or max(p[1], p[3]) < big[1] or min(p[1], p[3]) > big[3])):
            n += 1
    return n


def is_network(pipes, boxes, f):
    """(network, metres, units reached, {gas: metres}) for the drawn pipes given (those on the floors that are not in
    an area still being asked about): the two pieces of evidence of the module docstring."""
    by_gas = {}
    for p in pipes:
        by_gas[p[5]] = by_gas.get(p[5], 0.0) + math.hypot(p[2] - p[0], p[3] - p[1]) * f
    total = sum(by_gas.values())
    by_gas = {g: round(v, 1) for g, v in sorted(by_gas.items())}
    if total < MIN_ASK_M:
        return False, round(total, 1), 0, by_gas
    n = units_reached(pipes, boxes, f)
    return n >= MIN_UNITS, round(total, 1), n, by_gas
