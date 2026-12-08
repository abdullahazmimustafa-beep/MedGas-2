"""Diagnostic understanding maps: rendered from the actual DXF geometry and the actual registry."""
from __future__ import annotations

from collections import Counter

import numpy as np
import matplotlib.patches as P
from matplotlib.lines import Line2D

from . import render as R

KIND_COLOURS = {"circulation": (1.0, 0.86, 0.45), "clinical": (0.70, 0.90, 0.70), "prohibited": (1.0, 0.70, 0.70),
                "shaft": (0.55, 0.55, 0.55), "source_room": (0.55, 0.75, 1.0), "non_clinical": (0.90, 0.90, 0.95),
                "unlabelled": (0.97, 0.97, 0.97), "outside": (1, 1, 1)}
STATUS_STYLE = {"confirmed_required": ("#0a7d16", "o"), "proposed": ("#1f5fd1", "s"), "ambiguous": ("#e08a00", "D"),
                "excluded": ("#888888", "x"), "unresolved": ("#d10000", "X")}


def region_overlay(ax, space, alpha=0.55):
    ny, nx = space.shape
    img = np.ones((ny, nx, 4))
    img[..., 3] = 0
    lut = {int(r.id[1:]): KIND_COLOURS.get(r.kind, (1, 1, 1)) for r in space.regions.values()}
    ids = np.unique(space.labels)
    for i in ids:
        if i == 0 or i not in lut:
            continue
        m = space.labels == i
        img[m, :3] = lut[i]; img[m, 3] = alpha
    img[space.structure] = (0.15, 0.15, 0.15, 0.95)
    x0, y0 = space.origin
    ax.imshow(img, origin="lower", extent=(x0, x0 + nx * space.cell, y0, y0 + ny * space.cell), zorder=0, interpolation="nearest")


def understanding_map(d, f, floor, space, demands, classes, path, extra_marks=None, title=None):
    vp = R.viewport(f"understand-{floor.id}", floor.bbox, 4800)
    fig, ax = R.figure(vp)
    region_overlay(ax, space)
    R.draw_architecture(ax, d, vp.bbox, colour="#6e6e6e", furniture_colour="#b9b9b9", lw=0.4,
                        exclude_layers=tuple(L for L in d.layers if _gas_layer(L)))
    for r in space.regions.values():
        if r.labels and r.kind != "outside":
            ax.text(r.centroid[0], r.centroid[1], f"{r.id}\n{r.labels[0][1][:22]}", fontsize=3.2, color="#333", ha="center", va="center", zorder=3)
        elif r.kind == "circulation":
            ax.text(r.centroid[0], r.centroid[1], f"{r.id} corridor", fontsize=3.2, color="#8a6400", ha="center", zorder=3)
    # sources and plant
    for b in d.blocks:
        c = classes.get(b.family)
        if c and c.role in ("source_plant", "avsu") and b.depth == 0 and R.in_box(*b.centre, floor.bbox):
            ax.add_patch(P.Rectangle((b.bbox[0], b.bbox[1]), b.bbox[2] - b.bbox[0], b.bbox[3] - b.bbox[1], fill=False, ec="#0050ff", lw=1.2, zorder=4))
            ax.text(b.bbox[0], b.bbox[3], c.role.replace("_", " "), color="#0050ff", fontsize=3.5, zorder=4)
    mine = [x for x in demands if x.floor == floor.id]
    for x in mine:
        col, mk = STATUS_STYLE[x.status]
        ax.plot([x.xy[0]], [x.xy[1]], marker=mk, color=col, ms=5, mew=1.0, mfc="none" if mk in "os" else col, zorder=6)
        ax.text(x.xy[0], x.xy[1], f" {x.id}", fontsize=3.4, color=col, zorder=6)
        for rep in x.representations:
            pass
    for m in (extra_marks or []):
        ax.add_patch(P.Rectangle((m["bbox"][0], m["bbox"][1]), m["bbox"][2] - m["bbox"][0], m["bbox"][3] - m["bbox"][1],
                                 fill=False, ec="#ff00ff", lw=1.4, ls="--", zorder=7))
        ax.text(m["bbox"][0], m["bbox"][1], m.get("label", "visual"), color="#ff00ff", fontsize=4, zorder=7)
    cnt = Counter(x.status for x in mine)
    handles = [Line2D([], [], color=STATUS_STYLE[s][0], marker=STATUS_STYLE[s][1], ls="none", label=f"{s.replace('_', ' ')}: {cnt.get(s, 0)}")
               for s in STATUS_STYLE]
    handles += [P.Patch(color=KIND_COLOURS[k], label=k.replace("_", " ")) for k in ("clinical", "circulation", "prohibited", "shaft", "source_room", "non_clinical", "unlabelled")]
    handles += [P.Patch(color=(0.15, 0.15, 0.15), label="structure (column/concrete)"), P.Patch(fill=False, ec="#0050ff", label="source / plant symbol")]
    if extra_marks:
        handles.append(P.Patch(fill=False, ec="#ff00ff", ls="--", label="visual review: missed by vector rules"))
    ax.legend(handles=handles, loc="upper left", fontsize=7, framealpha=0.92, title=title or f"{floor.name} — understanding (no pipes)", title_fontsize=9)
    bydept = Counter(x.department or "unknown" for x in mine)
    bygas = Counter(g for x in mine if x.status in ("confirmed_required", "proposed") for g in x.gases)
    ax.text(0.995, 0.005, "positions by department: " + ", ".join(f"{k} {v}" for k, v in sorted(bydept.items())) +
            "\noutlets by gas (confirmed+proposed): " + ", ".join(f"{k} {v}" for k, v in sorted(bygas.items())),
            transform=ax.transAxes, ha="right", va="bottom", fontsize=7, bbox=dict(fc="white", ec="#999"))
    R.save(fig, path, vp, {"floor": floor.id})


def _gas_layer(L):
    from .rooms import layer_role
    return layer_role(L) == "gas_network"
