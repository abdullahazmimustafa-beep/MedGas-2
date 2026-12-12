"""Diameter labels of the output drawing (engine 5.0, design item 8).

    th = text_height(f, scale=None, room_text_heights=None)      # {"height" (drawing units), "basis"}
    res = place_labels(sections, blocks, th, f)                   # {"placed", "omitted", "summary"}

One label per section, beside the pipe, never over it. A label box that would overlap another label, a block (unit,
valve box, drawn block) or any pipe is shifted along its section and to the other side; when no place is free the label
is omitted and counted: the size stays in the workbook. Labels go on their own layer (LAYER).

Text height, in this order: the drawing scale when it is written on the sheet ("SCALE 1:100": PAPER_MM on paper);
else RELATIVE x the median height of the room names (the architect chose that height for the same sheet); else the
engineer's measured label height (config/learned_style.json, 0.09 m). PAPER_MM, RELATIVE, the box proportions and the
shifts are provisional (no drawing prepared for 5.0 was measured).
Deterministic: sections are placed longest first, then by key; the input order does not matter.
"""
from __future__ import annotations

import re
import statistics

LAYER = "MG-LABEL"
PAPER_MM = 2.0
RELATIVE = 0.8
DEFAULT_M = 0.09
# MTEXT exact width keeps each diameter on one line. The height guard covers
# the default 5/3-height baseline spacing plus descenders for the generated font.
CHAR_W, LINE_H, GAP = 1.0, 1.75, 0.5
SHIFTS = (0.5, 0.35, 0.65, 0.2, 0.8, 0.1, 0.9)         # places along the section, in this order
_SCALE = re.compile(r"\b(?:SCALE|SC\.?|ECHELLE|ÖLÇEK|مقياس)\s*[:=]?\s*1\s*[:/]\s*(\d{2,4})\b", re.I)


def scale_of_texts(texts):
    """The plot scale written on the sheet (the 100 of "SCALE 1:100"), or None. The word for scale must be there."""
    found = sorted({int(m.group(1)) for t in texts for m in [_SCALE.search(str(t))] if m})
    return found[0] if len(found) == 1 else None


def text_height(f, scale=None, room_text_heights=None):
    if scale:
        return {"height": round(PAPER_MM / 1000.0 * scale / f, 6), "basis": f"drawing scale 1:{scale} ({PAPER_MM:g} mm on paper)"}
    hs = [h for h in (room_text_heights or []) if h and h > 0]
    if hs:
        return {"height": round(RELATIVE * statistics.median(hs), 6), "basis": f"{RELATIVE:g} x the median height of {len(hs)} room names (no scale is written)"}
    return {"height": round(DEFAULT_M / f, 6), "basis": f"default: the engineer's measured label height {DEFAULT_M:g} m (no scale, no room names)"}


def pipe_box(s):
    hw = s.get("half_width", 0.0)
    (x0, y0), (x1, y1) = s["a"], s["b"]
    return (min(x0, x1) - hw, min(y0, y1) - hw, max(x0, x1) + hw, max(y0, y1) + hw)


def _overlap(a, b):
    return a[0] < b[2] - 1e-9 and b[0] < a[2] - 1e-9 and a[1] < b[3] - 1e-9 and b[1] < a[3] - 1e-9


def _size(text, th):
    lines = str(text).split("\n")
    return max(len(l) for l in lines) * CHAR_W * th, len(lines) * LINE_H * th


class _Index:
    """Boxes in a coarse grid, so a large network does not compare every label with every pipe."""

    def __init__(self, cell):
        self.cell, self.grid = max(cell, 1e-9), {}
        self.large = []

    def _keys(self, b):
        c = self.cell
        for i in range(int(b[0] // c), int(b[2] // c) + 1):
            for j in range(int(b[1] // c), int(b[3] // c) + 1):
                yield (i, j)

    def add(self, b):
        # Keep an oversize insert as one obstacle, independent of its scale.
        c = self.cell
        if (b[2] // c - b[0] // c + 1) * (b[3] // c - b[1] // c + 1) > 4096:
            self.large.append(b)
            return
        for k in self._keys(b):
            self.grid.setdefault(k, []).append(b)

    def hits(self, b):
        return (any(_overlap(b, o) for o in self.large) or
                any(_overlap(b, o) for k in self._keys(b) for o in self.grid.get(k, ())))


def place_labels(sections, blocks, th, f, obstacles=()):
    """sections: [{"key", "a", "b", "text", "half_width"}] (one straight piece per section, drawing units);
    blocks: [(x0, y0, x1, y1)]. Returns placed [{"key", "xy" (lower-left of the text box), "box", "text"}], omitted
    [{"key", "text", "reason"}] and the counts."""
    idx = _Index(8 * th)
    for b in blocks:
        idx.add(tuple(b))
    for b in obstacles:
        idx.add(tuple(b))
    for s in sections:
        idx.add(pipe_box(s))
    order = sorted(sections, key=lambda s: (-(abs(s["b"][0] - s["a"][0]) + abs(s["b"][1] - s["a"][1])), str(s["key"])))
    placed, omitted = [], []
    for s in order:
        w, h = _size(s["text"], th)
        (x0, y0), (x1, y1) = s["a"], s["b"]
        horizontal = abs(x1 - x0) >= abs(y1 - y0)
        off = s.get("half_width", 0.0) + GAP * th
        done = None
        for t in SHIFTS:
            cx, cy = x0 + (x1 - x0) * t, y0 + (y1 - y0) * t
            for side in (1, -1):
                if horizontal:
                    box = (cx - w / 2, cy + off, cx + w / 2, cy + off + h) if side > 0 else (cx - w / 2, cy - off - h, cx + w / 2, cy - off)
                else:
                    box = (cx + off, cy - h / 2, cx + off + w, cy + h / 2) if side > 0 else (cx - off - w, cy - h / 2, cx - off, cy + h / 2)
                box = tuple(round(v, 6) for v in box)
                if not idx.hits(box):
                    done = box
                    break
            if done:
                break
        if done is None:
            omitted.append({"key": s["key"], "text": s["text"], "reason": "no free place beside the section: labels, blocks or pipes are in the way"})
            continue
        idx.add(done)
        placed.append({"key": s["key"], "xy": (done[0], done[1]), "box": done, "text": s["text"], "anchor": ((x0 + x1) / 2, (y0 + y1) / 2)})
    placed.sort(key=lambda p: str(p["key"])); omitted.sort(key=lambda p: str(p["key"]))
    return {"placed": placed, "omitted": omitted, "summary": {"sections": len(sections), "placed": len(placed), "omitted": len(omitted)}}


def draw(msp, doc, res, th, font=None):
    """Write the placed labels as MTEXT on LAYER (top-left attachment at the box's upper-left corner)."""
    if LAYER not in doc.layers:
        doc.layers.add(LAYER, color=7)
    for p in res["placed"]:
        m = msp.add_mtext(p["text"].replace("\n", "\\P"), dxfattribs={"layer": LAYER, "char_height": th, "attachment_point": 1,
                                                                        "width": p["box"][2] - p["box"][0],
                                                                        **({"style": font} if font else {})})
        m.set_location((p["box"][0], p["box"][3]))
        m.set_xdata("MEDGAS", [(1000, "label"), (1000, str(p["key"]))])
    return len(res["placed"])
