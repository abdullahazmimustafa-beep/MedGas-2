"""Hybrid visual-vector inspection: the agent says *what* something is; Python says *where* it is.

Two agent tasks are built here:

``classify_symbol_families``  one crop per symbol family that Python could not settle (one representative
    instance with ~3 m of architectural context, the instance outlined and labelled with its family id).
    Repeated families are classified once.

``locate_missed_elements``    overlapping high-resolution tiles of a floor, with every Python candidate drawn
    and labelled. The agent returns pixel boxes of elements it sees that carry no label. Python maps each box
    to drawing coordinates through the tile's ``Viewport`` and searches the original vector entities inside
    it (``vector_support``). A visual box with no vector support stays ``unresolved_visual``; it never becomes
    a confirmed outlet.
"""
from __future__ import annotations

import base64
import hashlib
import io

from . import render as R

PROMPT_FAMILIES = (
    "You review symbols from a hospital architectural CAD drawing for a medical gas design. For each item you get "
    "one image: a representative instance outlined in red with its family id, drawn in its real surroundings. "
    "Say what the outlined symbol physically represents, choosing exactly one allowed decision. A bed symbol is a "
    "patient bed; a wall-mounted service panel is a headwall unit; ordinary furniture is furniture. Do not guess: "
    "use cannot_tell when the picture does not show it. Return one JSON object in contract 1.0, items keyed by the "
    "family id given in the request. Never return coordinates.")

PROMPT_MISSED = (
    "You review tiles of a hospital floor plan. Every element the program already found is outlined and labelled. "
    "Report only elements of the allowed kinds that you can see and that carry NO label: give the tile id as ref, "
    "the kind as decision and a pixel_box [x0,y0,x1,y1] in that tile. Return contract 1.0 JSON. Do not report labelled elements.")


def _png_payload(fig_path):
    data = open(fig_path, "rb").read()
    return {"media_type": "image/png", "sha256": hashlib.sha256(data).hexdigest(), "data_base64": base64.b64encode(data).decode()}


def family_crops(d, f, families, outdir, context_m=3.0, px=700):
    """Render one crop per family; returns (request, {family_id: (family, viewport)})."""
    import os
    os.makedirs(outdir, exist_ok=True)
    items, index = [], {}
    by_id = {b.id: b for b in d.blocks}
    for k, fc in enumerate(families):
        fid = f"FAM{k + 1:03d}"
        b = by_id[fc.sample_ids[0]]
        c = R.viewport(fid, (b.bbox[0] - context_m / f, b.bbox[1] - context_m / f, b.bbox[2] + context_m / f, b.bbox[3] + context_m / f), px, 0)
        fig, ax = R.figure(c)
        R.draw_architecture(ax, d, c.bbox, colour="#555", furniture_colour="#888", lw=0.8)
        ax.add_patch(__import__("matplotlib.patches", fromlist=["Rectangle"]).Rectangle(
            (b.bbox[0], b.bbox[1]), b.bbox[2] - b.bbox[0], b.bbox[3] - b.bbox[1], fill=False, ec="red", lw=1.5))
        ax.text(b.bbox[0], b.bbox[3], f" {fid}", color="red", fontsize=10, va="bottom")
        path = f"{outdir}/{fid}.png"
        R.save(fig, path, c, {"family": fc.family})
        items.append({"id": fid, "instances": fc.count, "footprint_m": list(fc.footprint_m),
                      "python_view": {"role": fc.role, "status": fc.status, "basis": fc.basis}, "image": _png_payload(path)})
        index[fid] = (fc.family, c)
    return {"task": "classify_symbol_families", "allowed": None, "items": items}, index


def floor_tiles(d, f, floor, candidates, outdir, tile_m=30.0, overlap_m=4.0, px=1600):
    """Overlapping tiles over a floor with Python candidates labelled. Returns (request, {tile_id: viewport})."""
    import os
    import matplotlib.patches as P
    os.makedirs(outdir, exist_ok=True)
    x0, y0, x1, y1 = floor.bbox
    step = (tile_m - overlap_m) / f
    items, index = [], {}
    ty = y0; k = 0
    while ty < y1:
        tx = x0
        while tx < x1:
            k += 1
            tid = f"{floor.id}-T{k:02d}"
            vp = R.viewport(tid, (tx, ty, tx + tile_m / f, ty + tile_m / f), px, 0)
            fig, ax = R.figure(vp)
            R.draw_architecture(ax, d, vp.bbox, colour="#444", furniture_colour="#999", lw=0.6)
            for c in candidates:
                bx = c["bbox"]
                if R.in_box((bx[0] + bx[2]) / 2, (bx[1] + bx[3]) / 2, vp.bbox):
                    ax.add_patch(P.Rectangle((bx[0], bx[1]), bx[2] - bx[0], bx[3] - bx[1], fill=False, ec="red", lw=1))
                    ax.text(bx[0], bx[3], c["id"], color="red", fontsize=6)
            path = f"{outdir}/{tid}.png"
            R.save(fig, path, vp)
            items.append({"id": tid, "image": _png_payload(path)})
            index[tid] = vp
            tx += step
        ty += step
    return {"task": "locate_missed_elements", "items": items}, index


def vector_support(d, box, f, min_segments=6):
    """Vector evidence inside a drawing-unit box: block instances whose centre lies inside, and the number
    of top-level segments. Returns a dict; ``supported`` is True when a block or enough line work exists."""
    blocks = [b for b in d.blocks if box[0] <= b.centre[0] <= box[2] and box[1] <= b.centre[1] <= box[3]]
    segs = sum(1 for s in d.segments if s[5] is None and box[0] <= s[0] <= box[2] and box[1] <= s[1] <= box[3])
    return {"blocks": [b.id for b in blocks], "families": sorted({b.family for b in blocks}), "segments": segs,
            "supported": bool(blocks) or segs >= min_segments}


PROMPT_ROOMS = (
    "You classify room-name texts from a hospital floor plan for a medical gas design. Each item is one distinct "
    "label text (as typed by the architect, possibly misspelt, abbreviated or in another language) with how often it "
    "occurs and the symbols found near it. Choose exactly one category: a clinical department (ward, treatment, "
    "radiology, critical, recovery, newborn, nicu, ldr, emergency, theatre) when patients there receive medical gases; "
    "prohibited for spaces medical gas pipes must not pass through: toilets, WC, bathrooms, showers, electrical rooms "
    "(switch, LV, main board, generator, transformer, UPS), kitchens and server rooms, and the spaces the engineer "
    "closes (rule book ENG-010..019): drain and sewage rooms, dirty utility and sluice rooms, medical and general "
    "waste rooms, chemical stores, passenger lifts and lift shafts (a lift lobby is circulation), water tank and "
    "water treatment rooms, and stores of flammable or explosive materials (fuel, LPG); circulation for corridors "
    "(a theatre suite's dirty corridor is a corridor), "
    "lobbies, halls, waiting areas, air locks and ante rooms; non_clinical for every other space without patient gas "
    "demand (offices, stores, plant rooms, staff rooms); cannot_tell when the text is not a room name (a pipe size, a "
    "voltage, a code) or cannot be read. Read misspellings by their evident meaning (TOILEIT = toilet). Do not invent.")


def room_label_batches(labels, size=100):
    """Split distinct labels into requests of at most ``size`` items (a reply must fit one model answer).
    Ids stay unique across batches."""
    labels = sorted(labels)
    out = []
    for start in range(0, len(labels), size):
        req, index = room_label_request(labels[start:start + size], offset=start)
        out.append((req, index))
    return out


def room_label_request(labels, offset=0):
    """labels: [(normalised text, sample text, count, [nearby symbol roles])] -> (request, {id: normalised})"""
    items, index = [], {}
    for k, (norm, sample, n, near) in enumerate(sorted(labels)):
        lid = f"LBL{offset + k + 1:03d}"
        items.append({"id": lid, "text": sample, "occurrences": n, "symbols_in_same_room": sorted(set(near))[:8]})
        index[lid] = norm
    return {"task": "room_department", "items": items}, index
