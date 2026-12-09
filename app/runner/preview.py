"""Show one problem on the drawing: a cropped vector picture of the drawing the run used, around one element.

    python preview.py <spec.json>        ->  last line of stdout: the result JSON

spec = {"index_dir": geometry index of the run's drawing (geomindex.py), "item": {"kind", "id" (CAD handle or null),
        "floor", "xy" (drawing units), "gases"}, "unit": drawing unit name, "source": "input" | "draw" | "recalc",
        "run_out": run folder (its calculation.json gives the pipes) or null}

Everything is deterministic: the element is found by its CAD handle (or, failing that, by the engine's coordinates,
which the result says), the frame is computed from the geometry, and the checks below decide whether the picture is
"verified". No model is called and no picture is generated. The picture is SVG in drawing coordinates, so the app can
zoom it and draw its own marker on top. Layer names are not written into it: lines carry a class (arch, inner, zone,
gas, pipe) only.
"""
from __future__ import annotations

import hashlib
import html
import json
import math
import sys
from pathlib import Path

PREVIEW_VERSION = "preview-1"
REST = "_rest"
ZONE_KINDS = {"no_zone", "zone_overlap", "unit_on_other_floor", "zone_assumed"}     # 4.1: the group a unit was assigned to is shown
MIN_HALF_M = 4.0          # smallest half-size of a frame, metres
ZONE_SEARCH_M = 15.0      # how far the nearest group boundary is looked for, metres (shown, never used to assign)
MAX_SEGS = 60000          # line work kept in one picture; block interiors go first when over
PAD = 0.12


def cache_key(ref, run_id, item):
    xy = item.get("xy")
    key = [PREVIEW_VERSION, (ref or {}).get("sha256"), run_id, item.get("kind"), item.get("id"), item.get("floor"),
           [round(float(v), 1) for v in xy] if isinstance(xy, (list, tuple)) else None]
    return hashlib.sha256(json.dumps(key).encode()).hexdigest()[:32]


def _load(index_dir):
    ix = json.loads((Path(index_dir) / "index.json").read_text(encoding="utf-8"))
    return ix


def _floor_data(index_dir, fid):
    import numpy as np
    z = np.load(Path(index_dir) / f"{fid}.npz")
    o = z["origin"]
    xy = z["xy"].astype(np.float64) + np.array([o[0], o[1], o[0], o[1]])
    meta = json.loads((Path(index_dir) / f"{fid}.json").read_text(encoding="utf-8"))
    return xy, z["layer"], z["inner"], meta


def _pick_floor(ix, item, near_units):
    """(floor id, outside its frame). A point outside every floor frame goes with the nearest floor within near_units
    (with the line work outside the floors added), else with that outside line work alone."""
    files = ix.get("files") or {}
    fl = item.get("floor")
    xy = item.get("xy")
    pt = isinstance(xy, (list, tuple))
    if fl and fl in files:
        b = next((f["bbox"] for f in ix["floors"] if f["id"] == fl), None)
        return fl, bool(pt and b and not (b[0] <= xy[0] <= b[2] and b[1] <= xy[1] <= b[3]))
    if not pt:
        return None, False
    best = None
    for f in ix["floors"]:
        b = f["bbox"]
        if f["id"] not in files:
            continue
        dx = max(b[0] - xy[0], 0, xy[0] - b[2]); dy = max(b[1] - xy[1], 0, xy[1] - b[3])
        d = math.hypot(dx, dy)
        if d == 0:
            return f["id"], False
        if d <= near_units and (best is None or d < best[0]):
            best = (d, f["id"])
    if best:
        return best[1], True
    return (REST, True) if REST in files else (None, False)


def _seg_dist(px, py, xy):
    import numpy as np
    x1, y1, x2, y2 = xy[:, 0], xy[:, 1], xy[:, 2], xy[:, 3]
    dx, dy = x2 - x1, y2 - y1
    L = dx * dx + dy * dy
    t = np.where(L > 0, ((px - x1) * dx + (py - y1) * dy) / np.where(L > 0, L, 1), 0).clip(0, 1)
    cx, cy = x1 + t * dx, y1 + t * dy
    return np.hypot(px - cx, py - cy), cx, cy


def _grow(box, x, y):
    return [min(box[0], x), min(box[1], y), max(box[2], x), max(box[3], y)]


def _fmt(v):
    return f"{v:.1f}".rstrip("0").rstrip(".") if abs(v) < 1e7 else f"{v:.0f}"


def _path(segs):
    return " ".join(f"M{_fmt(a)} {_fmt(b)}L{_fmt(c)} {_fmt(d)}" for a, b, c, d in segs)


def _svg(frame, groups, texts, extra=""):
    x0, y0, x1, y1 = frame
    w, h = x1 - x0, y1 - y0
    body = "".join(f'<path class="{cls}" d="{d}"/>' for cls, d in groups if d)
    tx = "".join(f'<text x="{_fmt(x)}" y="{_fmt(-y)}" font-size="{_fmt(max(hh, w / 140))}">{html.escape(t)}</text>' for x, y, hh, t in texts)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{_fmt(x0)} {_fmt(-y1)} {_fmt(w)} {_fmt(h)}" preserveAspectRatio="xMidYMid meet">'
            f'<g transform="scale(1,-1)">{body}{extra}</g><g class="labels">{tx}</g></svg>')


def _rect(cls, b):
    return f'<rect class="{cls}" x="{_fmt(b[0])}" y="{_fmt(b[1])}" width="{_fmt(max(b[2] - b[0], 0))}" height="{_fmt(max(b[3] - b[1], 0))}"/>'


def _pipes(run_out, fid, frame):
    if not run_out:
        return []
    p = Path(run_out) / "calculation.json"
    if not p.exists():
        return []
    try:
        calc = json.loads(p.read_text(encoding="utf-8"))
    except ValueError:
        return []
    out = []
    for gas, g in (calc.get("gases") or {}).items():
        for row in g.get("rows") or []:
            for s in row.get("_segments") or []:
                if len(s) == 3 and s[0] == fid:
                    (a, b), (c, d) = s[1], s[2]
                    if max(a, c) >= frame[0] and min(a, c) <= frame[2] and max(b, d) >= frame[1] and min(b, d) <= frame[3]:
                        out.append((gas, (a, b, c, d)))
    return out


def _routes(run_out, frame):
    p = Path(run_out) / "route-lines.json" if run_out else None
    if not p or not p.exists():
        return []
    try:
        rows = json.loads(p.read_text(encoding="utf-8"))
    except ValueError:
        return []
    return [tuple(r) for r in rows if max(r[0], r[2]) >= frame[0] and min(r[0], r[2]) <= frame[2] and max(r[1], r[3]) >= frame[1] and min(r[1], r[3]) <= frame[3]]


def build(spec):
    import numpy as np
    item = spec.get("item") or {}
    index_dir = spec["index_dir"]
    ix = _load(index_dir)
    f = float(ix.get("f") or 1.0)                     # metres per drawing unit
    m = lambda metres: metres / f
    xy = item.get("xy") if isinstance(item.get("xy"), (list, tuple)) and len(item["xy"]) == 2 else None
    if xy is None and not item.get("id"):
        return {"ok": False, "reason": "no_location"}
    fid, outside = _pick_floor(ix, item, m(30.0)) if xy else (None, False)
    if fid is None and item.get("id"):                # handle only: look for it on every floor
        for cand in list(ix.get("files") or {}):
            meta = json.loads((Path(index_dir) / f"{cand}.json").read_text(encoding="utf-8"))
            if any(str(b[0]).upper() == str(item["id"]).upper() for b in meta["blocks"]):
                fid = cand
                break
    if fid is None:
        return {"ok": False, "reason": "no_location"}
    seg, lay, inner, meta = _floor_data(index_dir, fid)
    if outside and fid != REST and REST in (ix.get("files") or {}):        # the floor plus what is drawn outside the frames
        import numpy as np
        s2, l2, i2, m2 = _floor_data(index_dir, REST)
        seg, lay, inner = np.vstack([seg, s2]) if len(s2) else seg, np.concatenate([lay, l2]), np.concatenate([inner, i2])
        meta = {"blocks": meta["blocks"] + m2["blocks"], "texts": meta.get("texts", [])}
    cls = np.array(ix["layer_class"], dtype=object)[lay] if len(lay) else np.array([], dtype=object)
    checks = []
    hid = str(item.get("id") or "")
    hit = next((b for b in meta["blocks"] if hid and str(b[0]).upper() == hid.upper()), None)
    if hid:
        checks.append({"id": "handle_found", "ok": hit is not None, "must": False})
    if hit is not None:
        tb = [float(v) for v in hit[3:7]]
        located = "handle"
    else:
        px, py = float(xy[0]), float(xy[1])
        r = m(0.3)
        tb = [px - r, py - r, px + r, py + r]
        located = "coordinates"
        small = m(2.5)                                 # unit-sized blocks only: a room or frame block around the point is context
        here = [b for b in meta["blocks"] if b[7] == 0 and b[3] <= px <= b[5] and b[4] <= py <= b[6] and math.hypot(b[5] - b[3], b[6] - b[4]) <= small]
        checks.append({"id": "single_element", "ok": len(here) <= 1, "must": True, "n": len(here)})
    cx, cy = (tb[0] + tb[2]) / 2, (tb[1] + tb[3]) / 2
    floor = next((fl for fl in ix["floors"] if fl["id"] == fid), None)
    if outside:
        checks.append({"id": "outside_floor_frame", "ok": False, "must": False})
    if floor and located == "handle" and not outside:
        b = floor["bbox"]
        checks.append({"id": "on_floor", "ok": b[0] <= cx <= b[2] and b[1] <= cy <= b[3], "must": True})
    # frame: the element, the context its kind needs, never less than MIN_HALF_M around it
    fr = list(tb)
    kind = item.get("kind") or "point"
    if kind in ZONE_KINDS and len(seg):
        zs = seg[cls == "zone"]
        if len(zs):
            dist, qx, qy = _seg_dist(cx, cy, zs)
            near = dist <= m(ZONE_SEARCH_M)
            if near.any():
                i = int(np.argmin(np.where(near, dist, np.inf)))
                fr = _grow(fr, qx[i], qy[i])
            checks.append({"id": "zone_in_frame", "ok": bool(near.any()), "must": False, "nearest_m": round(float(dist.min()) * f, 1)})
        else:
            checks.append({"id": "zone_in_frame", "ok": False, "must": False, "nearest_m": None})
    half = m(MIN_HALF_M)
    fr = [min(fr[0], cx - half), min(fr[1], cy - half), max(fr[2], cx + half), max(fr[3], cy + half)]
    w, h = fr[2] - fr[0], fr[3] - fr[1]
    fr = [fr[0] - w * PAD, fr[1] - h * PAD, fr[2] + w * PAD, fr[3] + h * PAD]
    w, h = fr[2] - fr[0], fr[3] - fr[1]
    if w < 1.4 * h:                                    # a screen is wider than tall
        e = (1.4 * h - w) / 2; fr[0] -= e; fr[2] += e
    elif w > 2.0 * h:
        e = (w / 2.0 - h) / 2; fr[1] -= e; fr[3] += e
    checks.append({"id": "target_in_frame", "ok": fr[0] <= tb[0] and fr[1] <= tb[1] and fr[2] >= tb[2] and fr[3] >= tb[3], "must": True})
    # line work in the frame
    if len(seg):
        inside = (np.maximum(seg[:, 0], seg[:, 2]) >= fr[0]) & (np.minimum(seg[:, 0], seg[:, 2]) <= fr[2]) & \
                 (np.maximum(seg[:, 1], seg[:, 3]) >= fr[1]) & (np.minimum(seg[:, 1], seg[:, 3]) <= fr[3])
    else:
        inside = np.zeros(0, dtype=bool)
    idx = np.nonzero(inside)[0]
    dropped_inner = False
    if len(idx) > MAX_SEGS:
        idx = idx[inner[idx] == 0]
        dropped_inner = True
        if len(idx) > MAX_SEGS:
            L = np.hypot(seg[idx, 2] - seg[idx, 0], seg[idx, 3] - seg[idx, 1])
            idx = idx[np.argsort(-L)[:MAX_SEGS]]
    checks.append({"id": "not_blank", "ok": len(idx) >= 3, "must": True, "lines": int(len(idx))})
    groups = {}
    for i in idx:
        c = cls[i]
        key = "zone" if c == "zone" else ("gas " + c[4:] if c.startswith("gas:") else ("inner" if inner[i] else "arch"))
        groups.setdefault(key, []).append(seg[i])
    pipes = _pipes(spec.get("run_out"), fid, fr)
    for gas, s in pipes:
        groups.setdefault("pipe " + gas, []).append(s)
    routes = _routes(spec.get("run_out"), fr)
    if routes:
        groups["route"] = routes
    order = ["arch", "inner"] + sorted(k for k in groups if k.startswith("gas ")) + ["zone"] + sorted(k for k in groups if k.startswith("pipe ")) + ["route"]
    texts = [(t[0], t[1], t[2], t[3]) for t in meta.get("texts", []) if fr[0] <= t[0] <= fr[2] and fr[1] <= t[1] <= fr[3]][:300]
    svg = _svg(fr, [(k, _path(groups[k])) for k in order if k in groups], texts)
    # where the frame is: on the floor, and the floor in the drawing
    fb = floor["bbox"] if floor else [float(v) for v in (seg[:, :2].min(0).tolist() + seg[:, 2:].max(0).tolist())] if len(seg) else fr
    diag = math.hypot(fb[2] - fb[0], fb[3] - fb[1]) or 1.0
    top = np.nonzero((np.hypot(seg[:, 2] - seg[:, 0], seg[:, 3] - seg[:, 1]) >= diag / 700))[0] if len(seg) else []
    if len(top) > 15000:
        top = top[np.argsort(-np.hypot(seg[top, 2] - seg[top, 0], seg[top, 3] - seg[top, 1]))[:15000]]
    side = max(fr[2] - fr[0], fr[3] - fr[1], diag / 22)          # a square big enough to see on the whole floor
    sq = [cx - side / 2, cy - side / 2, cx + side / 2, cy + side / 2]
    floor_map = _svg(fb, [("arch", _path(seg[top]))], [], _rect("here", sq))
    ext = ix.get("extents") or fb
    fl_boxes = [fl["bbox"] for fl in ix["floors"]]
    dx0, dy0 = min([b[0] for b in fl_boxes] + [fb[0]]), min([b[1] for b in fl_boxes] + [fb[1]])
    dx1, dy1 = max([b[2] for b in fl_boxes] + [fb[2]]), max([b[3] for b in fl_boxes] + [fb[3]])
    dd = math.hypot(dx1 - dx0, dy1 - dy0) or 1.0
    pad = dd * 0.02
    drawing_map = _svg([dx0 - pad, dy0 - pad, dx1 + pad, dy1 + pad], [],
                       [((b["bbox"][0] + b["bbox"][2]) / 2, b["bbox"][3] + dd * 0.004, dd / 60, b["id"]) for b in ix["floors"] if not b.get("auxiliary")],
                       "".join(_rect("floor" + (" cur" if b["id"] == fid else ""), b["bbox"]) for b in ix["floors"])
                       + f'<circle class="here" cx="{_fmt(cx)}" cy="{_fmt(cy)}" r="{_fmt(dd / 70)}"/>')
    verified = all(c["ok"] for c in checks if c.get("must"))
    return {"ok": True, "verified": verified, "checks": checks, "located_by": located, "kind": kind,
            "target": {"bbox": [round(v, 3) for v in tb], "centre": [round(cx, 3), round(cy, 3)]},
            "frame": [round(v, 3) for v in fr], "frame_m": [round((fr[2] - fr[0]) * f, 1), round((fr[3] - fr[1]) * f, 1)],
            "floor": {"id": fid, "name": floor["name"] if floor else None, "bbox": [round(v, 3) for v in fb]},
            "svg": svg, "floor_map": floor_map, "drawing_map": drawing_map,
            "pipes": len(pipes), "routes": len(routes), "inner_dropped": dropped_inner, "unit": spec.get("unit"), "f": f, "source": spec.get("source"),
            "cad": {"centre": [round(cx, 1), round(cy, 1)], "handle": hit[0] if hit is not None else None,
                    "command": f"ZOOM C {_fmt(round(cx, 1))},{_fmt(round(cy, 1))} {_fmt(round(fr[3] - fr[1], 1))}"},
            "version": PREVIEW_VERSION, "index_version": ix.get("version")}


def main(argv):
    spec = json.loads(Path(argv[1]).read_text(encoding="utf-8"))
    cache = None
    if spec.get("cache_dir") and spec.get("ref"):
        cache = Path(spec["cache_dir"]) / (cache_key(spec["ref"], spec.get("run_id"), spec.get("item") or {}) + ".json")
        if cache.exists():
            try:
                res = json.loads(cache.read_text(encoding="utf-8"))
                if res.get("version") == PREVIEW_VERSION:
                    res["cached"] = True
                    sys.stdout.write("\n" + json.dumps(res, ensure_ascii=False) + "\n")
                    return 0
            except ValueError:
                pass
    try:
        res = build(spec)
    except Exception as ex:                          # a damaged index or an unexpected item: said, never hidden
        res = {"ok": False, "reason": "error", "message": f"{type(ex).__name__}: {ex}"}
    if cache and res.get("ok"):
        res["key"] = cache.stem
        res["drawing_sha256"] = spec["ref"].get("sha256")
        res["run_id"] = spec.get("run_id")
        try:
            cache.parent.mkdir(parents=True, exist_ok=True)
            cache.write_text(json.dumps(res, ensure_ascii=False), encoding="utf-8")
        except OSError:
            pass
    sys.stdout.write("\n" + json.dumps(res, ensure_ascii=False) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
