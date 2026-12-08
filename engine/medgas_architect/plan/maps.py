"""Planning and network PNGs rendered from actual DXF geometry and actual plan/network data."""
from __future__ import annotations

import matplotlib.patches as P
from matplotlib.collections import LineCollection
from matplotlib.lines import Line2D

from ..understand import render as R
from ..understand.maps import region_overlay

LEVEL_STYLE = {"backbone": ("#c0392b", 2.6), "zone": ("#e67e22", 1.6), "room": ("#2471a3", 1.1), "terminal": ("#17a589", 0.8)}


def plan_map(d, f, floor, space, plan, net, demands, path, title=None):
    vp = R.viewport(f"plan-{floor.id}", floor.bbox, 4800)
    fig, ax = R.figure(vp)
    region_overlay(ax, space, alpha=0.35)
    R.draw_architecture(ax, d, vp.bbox, colour="#8a8a8a", furniture_colour="#c4c4c4", lw=0.35, exclude_layers=_gas_layers(d))
    edges = net.floors.get(floor.id, {}).get("edges", [])
    for lvl, (col, lw) in LEVEL_STYLE.items():
        segs = [list(zip(e["pts"], e["pts"][1:])) for e in edges if e["level"] == lvl]
        segs = [s for ss in segs for s in ss]
        if segs:
            ax.add_collection(LineCollection(segs, colors=col, linewidths=lw, zorder=5))
    for z in plan["zones"]:
        if z["floor"] != floor.id:
            continue
        x, y = z.get("avsu_cell_xy", z["avsu_xy"])
        ax.add_patch(P.Rectangle((x - 0.35 / f, y - 0.35 / f), 0.7 / f, 0.7 / f, fc="#ffd400", ec="k", lw=0.8, zorder=7))
        ax.text(x, y + 0.5 / f, f"AVSU {z['id']} {z['department']} ({len(z['demands'])})", fontsize=5.5, zorder=8,
                ha="center", bbox=dict(fc="white", ec="none", alpha=0.7, pad=0.3))
    r = net.risers.get(floor.id)
    if r:
        ax.plot(*r["xy"], marker="o", ms=11, mfc="#8e44ad", mec="k", zorder=9)
        ax.text(r["xy"][0], r["xy"][1] - 1.0 / f, "RISER", fontsize=6, ha="center", color="#8e44ad", zorder=9)
    if plan["source"]["floor"] == floor.id and plan["source"]["xy"]:
        ax.plot(*plan["source"]["xy"], marker="*", ms=16, mfc="#0050ff", mec="k", zorder=9)
        ax.text(plan["source"]["xy"][0], plan["source"]["xy"][1] + 1.0 / f, "SOURCE (proposed)", fontsize=6, ha="center", color="#0050ff", zorder=9)
    fails = {x["demand"] for x in net.floors.get(floor.id, {}).get("failures", []) if x.get("demand")}
    for x in demands:
        if x.floor != floor.id:
            continue
        col = "#d10000" if x.id in fails else ("#0a7d16" if x.status in ("confirmed_required", "proposed") else "#888")
        ax.plot(*x.xy, marker="o", ms=3.5, color=col, zorder=10)
    h = [Line2D([], [], color=c, lw=w, label=k) for k, (c, w) in LEVEL_STYLE.items()]
    h += [P.Patch(fc="#ffd400", ec="k", label="AVSU (zone)"), Line2D([], [], marker="o", color="#8e44ad", ls="none", label="riser"),
          Line2D([], [], marker="o", color="#0a7d16", ls="none", label="planned demand"),
          Line2D([], [], marker="o", color="#d10000", ls="none", label="demand not connected"),
          Line2D([], [], marker="o", color="#888", ls="none", label="not planned (ambiguous/excluded)")]
    ax.legend(handles=h, loc="upper left", fontsize=7, title=title or f"{floor.name} — network plan (centre lines)", title_fontsize=9)
    R.save(fig, path, vp, {"floor": floor.id})


def _gas_layers(d):
    from ..understand.rooms import layer_role
    return tuple(L for L in d.layers if layer_role(L) == "gas_network")
