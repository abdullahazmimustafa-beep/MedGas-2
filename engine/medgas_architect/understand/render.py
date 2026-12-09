"""Rendering of actual DXF geometry to PNG, with an exact image<->drawing transform.

Every image produced here carries a ``Viewport`` (drawing bbox, pixel size, metres per unit) so a pixel
region returned by the vision agent can be mapped back to drawing coordinates (``Viewport.to_drawing``) and
searched in the vector data. Comparison panels share one viewport, hence identical scale, orientation and
zoom (no stretching: equal aspect is enforced).
"""
from __future__ import annotations

import json
from dataclasses import dataclass, asdict

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.collections import LineCollection, PolyCollection

GAS_COLOURS = {"O2": "#1f9e3a", "N2O": "#1f4fd1", "MA4": "#111111", "SA7": "#7a3db8", "VAC": "#e8c400",
               "AGSS": "#d1157f", "CO2": "#7a7a7a"}
GAS_ORDER = ["O2", "N2O", "MA4", "SA7", "VAC", "AGSS", "CO2"]


@dataclass
class Viewport:
    id: str
    bbox: tuple       # drawing units (xmin, ymin, xmax, ymax)
    width_px: int
    height_px: int

    def to_drawing(self, px, py):
        x0, y0, x1, y1 = self.bbox
        return (x0 + px / self.width_px * (x1 - x0), y1 - py / self.height_px * (y1 - y0))

    def to_pixel(self, x, y):
        x0, y0, x1, y1 = self.bbox
        return ((x - x0) / (x1 - x0) * self.width_px, (y1 - y) / (y1 - y0) * self.height_px)

    def region_to_drawing(self, px0, py0, px1, py1):
        a = self.to_drawing(px0, py0); b = self.to_drawing(px1, py1)
        return (min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1]))


def viewport(vid, bbox, longest_px=4200, pad=0.02):
    x0, y0, x1, y1 = bbox
    w, h = x1 - x0, y1 - y0
    x0 -= w * pad; x1 += w * pad; y0 -= h * pad; y1 += h * pad
    w, h = x1 - x0, y1 - y0
    if w >= h:
        W = longest_px; H = max(1, int(round(longest_px * h / w)))
    else:
        H = longest_px; W = max(1, int(round(longest_px * w / h)))
    return Viewport(vid, (x0, y0, x1, y1), W, H)


def figure(vp: Viewport, dpi=100):
    fig = plt.figure(figsize=(vp.width_px / dpi, vp.height_px / dpi), dpi=dpi)
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(vp.bbox[0], vp.bbox[2]); ax.set_ylim(vp.bbox[1], vp.bbox[3])
    ax.set_aspect("equal", adjustable="box"); ax.axis("off")
    return fig, ax


def in_box(x, y, b):
    return b[0] <= x <= b[2] and b[1] <= y <= b[3]


def draw_architecture(ax, d, bbox, *, colour="#9a9a9a", lw=0.35, furniture_colour="#c8c8c8", exclude_layers=()):
    """Subdued architectural background: top-level line work darker, block interiors lighter, hatches faint."""
    top, inner = [], []
    for s in d.segments:
        if s[4] in exclude_layers:
            continue
        if not (in_box(s[0], s[1], bbox) or in_box(s[2], s[3], bbox)):
            continue
        (top if s[5] is None else inner).append(((s[0], s[1]), (s[2], s[3])))
    polys = [h[2] for h in d.hatches if h[0] not in exclude_layers and in_box(h[2][0][0], h[2][0][1], bbox)]
    if polys:
        ax.add_collection(PolyCollection(polys, facecolors="#e4e4e4", edgecolors="none", zorder=0))
    if inner:
        ax.add_collection(LineCollection(inner, colors=furniture_colour, linewidths=lw * 0.6, zorder=1))
    if top:
        ax.add_collection(LineCollection(top, colors=colour, linewidths=lw, zorder=2))


def save(fig, path, vp: Viewport, meta=None):
    fig.savefig(path, dpi=100)
    plt.close(fig)
    side = dict(asdict(vp), **(meta or {}))
    with open(str(path) + ".viewport.json", "w") as fh:
        json.dump(side, fh, indent=1)
    return path
