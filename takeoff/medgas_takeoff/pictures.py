"""Picture crops for the questions: a read-only render of the drawing near each place, and a floor thumbnail.

``render(dumped, model, questions, out_dir)`` writes ``pictures/<file key>-<n>.png`` (the place circled, the pipes of
the question's gas highlighted, a scale bar) and ``pictures/<file key>-<n>-floor.png`` (the whole floor, the place
marked), and stores both relative paths in each place. Names come from the question id: deterministic. Nothing is
written to the drawing.
"""
from __future__ import annotations

import os

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
from matplotlib.collections import LineCollection  # noqa: E402
from matplotlib.patches import Circle  # noqa: E402

from .questions import file_key  # noqa: E402

CROP_HALF_M = 6.0          # half width of a crop around a place, metres
MAX_PLACES = 6             # pictures per question (the other places are listed without a picture)
PIPE_TYPES = ("LINE", "LWPOLYLINE", "POLYLINE")
SAVE = {"dpi": 100, "metadata": {"Software": None}}


def _segments(ents):
    segs, layers = [], []
    for e in ents:
        if e["t"] in PIPE_TYPES and e.get("p") and len(e["p"]) >= 2:
            pts = e["p"] + ([e["p"][0]] if e.get("closed") and len(e["p"]) > 2 else [])
            for a, b in zip(pts, pts[1:]):
                segs.append((a[0], a[1], b[0], b[1]))
                layers.append(e["l"])
    return np.array(segs, dtype=float).reshape(-1, 4), np.array(layers, dtype=object)


def _gas_layers(model, gas):
    return {k for k, p in model.get("layers", {}).items() if p.get("state") == "confirmed" and p.get("confirmed_gas", p.get("gas")) == gas}


def render(dumped, model, questions, out_dir):
    pics = os.path.join(out_dir, "pictures")
    os.makedirs(pics, exist_ok=True)
    segs, layers = _segments(dumped["ents"])
    s = model["scale"]
    half = CROP_HALF_M / s
    sheets = {sh["id"]: sh for sh in model["sheets"]}
    for q in questions:
        key = file_key(q["id"])
        hl = _gas_layers(model, q.get("gas")) if q.get("gas") else set()
        if q["kind"] == "layer_gas":
            hl = set(q["targets"])
        for i, p in enumerate(q["places"][:MAX_PLACES], 1):
            x, y = p["xy"]
            m = (np.maximum(segs[:, 0], segs[:, 2]) >= x - half) & (np.minimum(segs[:, 0], segs[:, 2]) <= x + half) & \
                (np.maximum(segs[:, 1], segs[:, 3]) >= y - half) & (np.minimum(segs[:, 1], segs[:, 3]) <= y + half)
            sel, lay = segs[m], layers[m]
            on = np.array([l in hl for l in lay], dtype=bool) if len(lay) else np.zeros(0, dtype=bool)
            fig, ax = plt.subplots(figsize=(4, 4))
            if len(sel):
                ax.add_collection(LineCollection(sel[~on].reshape(-1, 2, 2), colors="#b0b0b0", linewidths=0.5))
                ax.add_collection(LineCollection(sel[on].reshape(-1, 2, 2), colors="#d62728", linewidths=1.6))
            ax.add_patch(Circle((x, y), 0.6 / s, fill=False, edgecolor="#1f77b4", linewidth=2))
            ax.plot([x - half * 0.9, x - half * 0.9 + 1.0 / s], [y - half * 0.9] * 2, color="black", linewidth=2)
            ax.text(x - half * 0.9, y - half * 0.85, "1 m", fontsize=7)
            ax.set_xlim(x - half, x + half)
            ax.set_ylim(y - half, y + half)
            ax.set_aspect("equal")
            ax.set_xticks([]); ax.set_yticks([])
            ax.set_title("%s  (%s)" % (q["id"][:40], p.get("floor") or "?"), fontsize=7)
            rel = "pictures/%s-%d.png" % (key, i)
            fig.savefig(os.path.join(out_dir, rel), **SAVE)
            plt.close(fig)
            p["picture"] = rel
            sh = sheets.get(p.get("sheet"))
            fig, ax = plt.subplots(figsize=(3, 2))
            if sh:
                b = sh["bbox"]
                mm = (np.minimum(segs[:, 0], segs[:, 2]) >= b[0]) & (np.maximum(segs[:, 0], segs[:, 2]) <= b[2]) & \
                     (np.minimum(segs[:, 1], segs[:, 3]) >= b[1]) & (np.maximum(segs[:, 1], segs[:, 3]) <= b[3])
                gl = np.array([l in _all_gas_layers(model) for l in layers[mm]], dtype=bool) if mm.any() else np.zeros(0, dtype=bool)
                if mm.any():
                    ax.add_collection(LineCollection(segs[mm][gl].reshape(-1, 2, 2), colors="#808080", linewidths=0.4))
                ax.set_xlim(b[0], b[2]); ax.set_ylim(b[1], b[3])
            ax.plot([x], [y], marker="o", markersize=8, markerfacecolor="none", markeredgecolor="#d62728", markeredgewidth=2)
            ax.set_aspect("equal")
            ax.set_xticks([]); ax.set_yticks([])
            ax.set_title(p.get("floor") or "", fontsize=6)
            rel = "pictures/%s-%d-floor.png" % (key, i)
            fig.savefig(os.path.join(out_dir, rel), **SAVE)
            plt.close(fig)
            p["thumbnail"] = rel
    return questions


_GAS_LAYER_CACHE = {}


def _all_gas_layers(model):
    k = id(model)
    if k not in _GAS_LAYER_CACHE:
        _GAS_LAYER_CACHE.clear()
        _GAS_LAYER_CACHE[k] = {name for name, p in model.get("layers", {}).items() if p.get("from_name") or p.get("state") == "confirmed"}
    return _GAS_LAYER_CACHE[k]
