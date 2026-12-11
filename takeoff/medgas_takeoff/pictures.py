"""Picture crops for the questions: a read-only render of the drawing near each place, and a floor thumbnail.

``render(dumped, model, questions, out_dir)`` writes ``pictures/<file key>-<n>.png`` and ``-<n>-floor.png`` for each
place and stores both relative paths in the place. A crop shows the drawing as drawn (lines, texts, block outlines,
circles), the pipes of the question's gas in light red and of other gases in grey, what the question is about in blue
(lines, texts, blocks), pipe ends as red dots, and numbered candidates in distinct colours whose numbers match the
options. The title names the floor, the gas and what each number means. Names come from the question id and the
drawing alone: deterministic. Nothing is written to the drawing.
"""
from __future__ import annotations

import math
import os
import textwrap

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
from matplotlib.collections import LineCollection  # noqa: E402
from matplotlib.patches import Circle, Rectangle  # noqa: E402

from . import config as C  # noqa: E402
from .questions import file_key  # noqa: E402
from .reader import geom, gread  # noqa: E402

CROP_HALF_M = 6.0          # half width of a crop around a place, metres (grown to show every candidate, up to CROP_MAX_M)
CROP_MAX_M = 30.0
PIPE_TYPES = ("LINE", "LWPOLYLINE", "POLYLINE")
SAVE = {"dpi": 110, "metadata": {"Software": None}}
FOCUS = "#1f4fd8"
GAS_RED = "#f08c8c"
OTHER_GAS = "#8c8c8c"
PLAIN = "#cfcfcf"
OFFSETS = ((-22, 14), (14, 14), (14, -22), (-22, -22), (0, 24), (24, 0), (0, -28), (-28, 0))
CAND = ("#d62728", "#2ca02c", "#ff7f0e", "#9467bd", "#8c564b", "#e377c2", "#17becf", "#bcbd22")


class _Index:
    def __init__(self, dumped):
        segs, lay, hnd = [], [], []
        self.texts, self.inserts, self.circles = [], [], []
        for e in dumped["ents"]:
            t = e["t"]
            if t in PIPE_TYPES and e.get("p") and len(e["p"]) >= 2:
                pts = e["p"] + ([e["p"][0]] if e.get("closed") and len(e["p"]) > 2 else [])
                for a, b in zip(pts, pts[1:]):
                    segs.append((a[0], a[1], b[0], b[1]))
                    lay.append(e["l"])
                    hnd.append(e["h"])
            elif t in ("TEXT", "MTEXT") and e.get("s") and e.get("p"):
                self.texts.append(e)
            elif t == "INSERT" and e.get("p"):
                self.inserts.append(e)
            elif t == "CIRCLE" and e.get("p"):
                self.circles.append(e)
        self.segs = np.array(segs, dtype=float).reshape(-1, 4)
        self.lay = np.array(lay, dtype=object)
        self.hnd = np.array(hnd, dtype=object)
        self.blocks = dumped["blocks"]
        self.leaders = [m for m in dumped.get("mleaders", []) if m.get("tp") or m.get("lines")]
        self.bbox_cache, self._pts = {}, {}

    def in_box(self, x0, y0, x1, y1):
        s = self.segs
        return (np.maximum(s[:, 0], s[:, 2]) >= x0) & (np.minimum(s[:, 0], s[:, 2]) <= x1) & \
               (np.maximum(s[:, 1], s[:, 3]) >= y0) & (np.minimum(s[:, 1], s[:, 3]) <= y1)

    def insert_bb(self, e):
        if e["h"] not in self.bbox_cache:
            self.bbox_cache[e["h"]] = geom.insert_bbox(e, self.blocks, cache=self._pts)
        return self.bbox_cache[e["h"]]


def _layers(model):
    gas_of = {}
    for name, p in model.get("layers", {}).items():
        if p.get("state") == "confirmed":
            gas_of[name] = p.get("confirmed_gas") or p.get("gas")
        elif p.get("from_name"):
            gas_of[name] = p.get("gas")
    return gas_of


def render(dumped, model, questions, out_dir):
    pics = os.path.join(out_dir, "pictures")
    os.makedirs(pics, exist_ok=True)
    idx = _Index(dumped)
    s = model["scale"]
    gas_of = _layers(model)
    sheets = {sh["id"]: sh for sh in model["sheets"]}
    for q in questions:
        key = file_key(q["id"])
        all_cands = [c for p in q["places"] for c in p.get("marks", {}).get("candidates", [])]
        for i, p in enumerate(q["places"], 1):
            if i > C.PICTURE_PLACES_MAX:                # listed, said: never a silent place without a picture
                p["picture_note"] = "no picture: only the first %d places of a question have one; this place is listed" % C.PICTURE_PLACES_MAX
                continue
            p["picture"] = _crop(idx, model, q, p, all_cands, gas_of, s, out_dir, "pictures/%s-%d.png" % (key, i))
            p["thumbnail"] = _floor(idx, sheets.get(p.get("sheet")), p, gas_of, out_dir, "pictures/%s-%d-floor.png" % (key, i))
    return questions


def _crop(idx, model, q, p, all_cands, gas_of, s, out_dir, rel):
    x, y = p["xy"]
    marks = p.get("marks", {})
    half = CROP_HALF_M / s
    pts = [c["xy"] for c in all_cands if c.get("xy")] + [pt for c in all_cands for sg in c.get("segments", []) for pt in (sg[:2], sg[2:])]
    pts += [pt for pt in marks.get("points", [])]          # e.g. the units of a valve-box group
    for px, py in pts:                                  # grow the crop to show every candidate of the question
        half = max(half, min(CROP_MAX_M / s, max(abs(px - x), abs(py - y)) * 1.15))
    if p.get("whole_floor"):                           # the whole sheet, with only this place's numbered candidates
        b = next((sh["bbox"] for sh in model["sheets"] if sh["id"] == p.get("sheet")), None)
        if b:
            half = max(b[2] - b[0], b[3] - b[1]) * 0.53
        all_cands = marks.get("candidates", [])
    x0, y0, x1, y1 = x - half, y - half, x + half, y + half
    fig, ax = plt.subplots(figsize=(5.2, 5.6))
    m = idx.in_box(x0, y0, x1, y1)
    sel, lay, hnd = idx.segs[m], idx.lay[m], idx.hnd[m]
    focus_h = set(str(h) for h in marks.get("handles", []))
    focus_l = set(marks.get("layers", []))
    colour = []
    width = []
    for l, h in zip(lay, hnd):
        if str(h) in focus_h or l in focus_l:
            colour.append(FOCUS); width.append(2.2)
        elif gas_of.get(l) and gas_of.get(l) == q.get("gas"):
            colour.append(GAS_RED); width.append(1.2)
        elif gas_of.get(l):
            colour.append(OTHER_GAS); width.append(0.8)
        else:
            colour.append(PLAIN); width.append(0.4)
    if len(sel):
        order = np.argsort([w for w in width], kind="stable")       # focus drawn last, on top
        ax.add_collection(LineCollection(sel[order].reshape(-1, 2, 2), colors=[colour[k] for k in order], linewidths=[width[k] for k in order]))
    pts_per_unit = 5.2 * 72 / (2 * half)
    wide = bool(p.get("whole_floor"))
    for c in idx.circles:
        if x0 <= c["p"][0] <= x1 and y0 <= c["p"][1] <= y1:
            ax.add_patch(Circle((c["p"][0], c["p"][1]), c.get("r", 0.0), fill=False, edgecolor=OTHER_GAS if gas_of.get(c["l"]) else PLAIN, linewidth=0.8))
    focus_s = set(str(h) for h in marks.get("symbols", []))
    if q["kind"] in ("source_choice", "source"):          # every candidate's plant, so that the numbers can be compared
        focus_s |= {str(h) for pl in q["places"] for h in pl.get("marks", {}).get("symbols", [])}
    for e in idx.inserts:
        if not (x0 - half <= e["p"][0] <= x1 + half and y0 - half <= e["p"][1] <= y1 + half):
            continue
        bb = idx.insert_bb(e)
        if bb is None or bb[2] < x0 or bb[0] > x1 or bb[3] < y0 or bb[1] > y1 or (bb[2] - bb[0]) > 4 * half:
            continue
        on = str(e["h"]) in focus_s
        ax.add_patch(Rectangle((bb[0], bb[1]), bb[2] - bb[0], bb[3] - bb[1], fill=False, edgecolor=FOCUS if on else "#7a7a7a", linewidth=2.2 if on else 0.6))
        if on or (bb[2] - bb[0]) * pts_per_unit > 12:
            ax.text(bb[0], bb[3], e["n"][:28], fontsize=6.5 if on else 5, color=FOCUS if on else "#555555", va="bottom", clip_on=True,
                    fontweight="bold" if on else "normal")
    focus_t = set(str(h) for h in marks.get("texts", []))
    for e in idx.texts:
        if not (x0 <= e["p"][0] <= x1 and y0 <= e["p"][1] <= y1):
            continue
        on = str(e["h"]) in focus_t
        if wide and not on and (e.get("ht") or 0.0) * pts_per_unit * 1.4 < 4.0:
            continue                                   # a whole floor: texts too small to read at this scale are left out
        size = max(4.0, min(10.0, (e.get("ht") or 0.0) * pts_per_unit * 1.4))
        ax.text(e["p"][0], e["p"][1], gread.plain(e["s"])[:40], fontsize=size + (1.5 if on else 0), color=FOCUS if on else "#333333",
                rotation=e.get("rot") or 0.0, rotation_mode="anchor", clip_on=True, fontweight="bold" if on else "normal",
                bbox=dict(boxstyle="round,pad=0.15", fc="#dbe6ff", ec=FOCUS, lw=1) if on else None)
    for m_ in idx.leaders:                               # leader labels: the text and its leader line to the tip
        tip = m_["lines"][0][0] if m_.get("lines") and m_["lines"][0] else None
        tp = m_.get("tp") or tip
        if wide:
            continue                                   # size labels are unreadable on a whole floor
        if not ((x0 <= tp[0] <= x1 and y0 <= tp[1] <= y1) or (tip and x0 <= tip[0] <= x1 and y0 <= tip[1] <= y1)):
            continue
        on = str(m_["h"]) in focus_t
        if tip:
            line = m_["lines"][0] + [list(tp)]
            ax.plot([v[0] for v in line], [v[1] for v in line], color=FOCUS if on else "#666666", linewidth=1.4 if on else 0.6)
        ax.text(tp[0], tp[1], gread.plain((m_.get("s") or "").replace("\\P", " "))[:40], fontsize=8.5 if on else 6, color=FOCUS if on else "#333333",
                clip_on=True, fontweight="bold" if on else "normal",
                bbox=dict(boxstyle="round,pad=0.15", fc="#dbe6ff", ec=FOCUS, lw=1) if on else None)
    for sg in marks.get("segments", []):
        ax.plot([sg[0], sg[2]], [sg[1], sg[3]], color=FOCUS, linewidth=3.0, solid_capstyle="round")
    for k, c in enumerate(all_cands):
        col = CAND[(c.get("tag", k + 1) - 1) % len(CAND)]
        for sg in c.get("segments", []):
            ax.plot([sg[0], sg[2]], [sg[1], sg[3]], color=col, linewidth=3.2, solid_capstyle="round")
        tx, ty = c["xy"] if c.get("xy") else ((c["segments"][0][0] + c["segments"][0][2]) / 2, (c["segments"][0][1] + c["segments"][0][3]) / 2) if c.get("segments") else (None, None)
        if tx is None:
            continue
        if c.get("xy"):
            ax.plot([tx], [ty], marker="o", markersize=7, color=col)
        if c.get("segments") and not c.get("xy"):        # a pipe: the tag on its longest piece, a quarter along
            sg = max(c["segments"], key=lambda g: (g[2] - g[0]) ** 2 + (g[3] - g[1]) ** 2)
            tx, ty = sg[0] + 0.25 * (sg[2] - sg[0]), sg[1] + 0.25 * (sg[3] - sg[1])
        off = OFFSETS[(c.get("tag", k + 1) - 1) % len(OFFSETS)]
        ax.annotate(str(c.get("tag", k + 1)), (tx, ty), xytext=off, textcoords="offset points", fontsize=10, fontweight="bold", color="white",
                    bbox=dict(boxstyle="circle,pad=0.25", fc=col, ec="black", lw=0.6), annotation_clip=True,
                    arrowprops=dict(arrowstyle="-", color=col, lw=1.0))
    for pt in marks.get("points", []):
        ax.plot([pt[0]], [pt[1]], marker="o", markersize=6, color="#d62728", markeredgecolor="black", markeredgewidth=0.5)
    if not p.get("whole_floor"):                       # the place itself; a whole-floor picture has no single place
        ax.add_patch(Circle((x, y), 0.8 / s, fill=False, edgecolor=FOCUS, linewidth=1.0, linestyle="--"))
    bar = 1.0 if half * s < 12 else 5.0
    ax.plot([x0 + half * 0.08, x0 + half * 0.08 + bar / s], [y0 + half * 0.08] * 2, color="black", linewidth=2.5)
    ax.text(x0 + half * 0.08, y0 + half * 0.11, "%g m" % bar, fontsize=7)
    ax.set_xlim(x0, x1)
    ax.set_ylim(y0, y1)
    ax.set_aspect("equal")
    ax.set_xticks([]); ax.set_yticks([])
    head = "%s\n%s" % ("\n".join(textwrap.wrap(p.get("title") or p.get("floor") or "", 70)), q["id"][:80])
    ax.set_title(head, fontsize=7.5, loc="left")
    fig.tight_layout()
    fig.savefig(os.path.join(out_dir, rel), **SAVE)
    plt.close(fig)
    return rel


def _floor(idx, sh, p, gas_of, out_dir, rel):
    x, y = p["xy"]
    fig, ax = plt.subplots(figsize=(3.2, 2.2))
    if sh:
        b = sh["bbox"]
        m = idx.in_box(b[0], b[1], b[2], b[3])
        g = np.array([bool(gas_of.get(l)) for l in idx.lay[m]], dtype=bool) if m.any() else np.zeros(0, dtype=bool)
        if m.any():
            ax.add_collection(LineCollection(idx.segs[m][g].reshape(-1, 2, 2), colors=OTHER_GAS, linewidths=0.4))
        pad = 0.03 * max(b[2] - b[0], b[3] - b[1])
        ax.set_xlim(b[0] - pad, b[2] + pad); ax.set_ylim(b[1] - pad, b[3] + pad)
    ax.plot([x], [y], marker="o", markersize=9, markerfacecolor="none", markeredgecolor="#d62728", markeredgewidth=2)
    ax.set_aspect("equal")
    ax.set_xticks([]); ax.set_yticks([])
    ax.set_title(p.get("floor") or "", fontsize=6)
    fig.tight_layout()
    fig.savefig(os.path.join(out_dir, rel), **SAVE)
    plt.close(fig)
    return rel
