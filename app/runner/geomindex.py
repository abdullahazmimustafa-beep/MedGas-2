"""Light geometry index of one drawing, for the "show the problem on the drawing" previews.

The engine reads the whole DXF once per run. At the end of the run this module keeps what a preview needs, split by
floor, so a preview later reads one small file instead of the drawing (a hospital DXF can be hundreds of MB):

    <geom_root>/<sha256 of the drawing>/index.json      floors, layers and their class, unit, extents
    <geom_root>/<sha>/<floor>.npz                       line work: x1 y1 x2 y2 (relative to the floor origin), layer, inner
    <geom_root>/<sha>/<floor>.json                      blocks (handle, name, layer, bbox) and room texts

The index belongs to the drawing file (its SHA-256), not to a run: a check and a draw of the same file share it, and a
changed file gets a new index. Nothing here changes the drawing; nothing is guessed.
"""
from __future__ import annotations

import hashlib
import json
import pickle
import sys
from pathlib import Path

INDEX_VERSION = "geom-1"
REST = "_rest"                       # line work outside every floor frame


def sha256_file(path, chunk=1 << 20):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        while True:
            b = fh.read(chunk)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def _classifier():
    """layer name -> 'zone' | 'gas:<GAS>' | 'arch', from the engine's own tests when it offers them."""
    try:
        from medgas_architect.equipment.read import zone_layer_tests
        is_ring, is_label = zone_layer_tests()
    except Exception:                                            # older bundles: the documented default name
        is_ring = lambda L: L.strip().upper() == "MG-ZONE"
        is_label = is_ring
    try:
        from medgas_architect.equipment.vocab import gas_of_layer
    except Exception:
        gas_of_layer = lambda L: None

    def cls(name):
        if is_ring(name) or is_label(name):
            return "zone"
        g = gas_of_layer(name)
        return f"gas:{g}" if g else "arch"
    return cls


def _floors_of(state):
    out = []
    for fl in state.get("floors") or []:
        b = tuple(float(v) for v in fl.bbox)
        out.append({"id": str(fl.id), "name": getattr(fl, "name", None), "bbox": b, "auxiliary": bool(getattr(fl, "auxiliary", False))})
    return out


def build_index(state, dest, classify=None):
    """Write the index of one parsed drawing (the engine's state: drawing, floors, f) into dest. Returns index.json."""
    import numpy as np
    dest = Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    d = state["drawing"]
    classify = classify or _classifier()
    floors = _floors_of(state)
    layers, code = [], {}
    n = len(d.segments)
    xy = np.empty((n, 4), dtype=np.float64)
    lay = np.empty(n, dtype=np.uint16)
    inner = np.empty(n, dtype=np.uint8)
    for i, s in enumerate(d.segments):
        xy[i, 0], xy[i, 1], xy[i, 2], xy[i, 3] = s[0], s[1], s[2], s[3]
        k = code.get(s[4])
        if k is None:
            k = code[s[4]] = len(layers)
            layers.append(s[4])
        lay[i] = k
        inner[i] = 0 if s[5] is None else 1
    mx, my = (xy[:, 0] + xy[:, 2]) / 2, (xy[:, 1] + xy[:, 3]) / 2
    assigned = np.zeros(n, dtype=bool)
    files = {}

    def put(fid, mask, origin, dtype):
        sel = xy[mask]
        rel = (sel - np.array([origin[0], origin[1], origin[0], origin[1]])).astype(dtype)
        np.savez_compressed(dest / f"{fid}.npz", xy=rel, layer=lay[mask], inner=inner[mask], origin=np.array(origin, dtype=np.float64))
        files[fid] = int(mask.sum())

    def blocks_texts(box):
        bl = [[b.handle or b.id, b.name, b.layer, *[round(float(v), 3) for v in b.bbox], int(b.depth)] for b in d.blocks
              if box is None or (box[0] <= (b.bbox[0] + b.bbox[2]) / 2 <= box[2] and box[1] <= (b.bbox[1] + b.bbox[3]) / 2 <= box[3])]
        tx = [[round(float(t.x), 3), round(float(t.y), 3), round(float(t.height or 0), 3), t.text, t.layer] for t in d.texts
              if t.owner is None and (t.text or "").strip() and (box is None or (box[0] <= t.x <= box[2] and box[1] <= t.y <= box[3]))]
        return bl, tx

    for fl in floors:
        b = fl["bbox"]
        m = (mx >= b[0]) & (mx <= b[2]) & (my >= b[1]) & (my <= b[3])
        assigned |= m
        put(fl["id"], m, (b[0], b[1]), np.float32)               # a floor spans < 1e6 units: float32 keeps 0.1 unit
        bl, tx = blocks_texts(b)
        (dest / f"{fl['id']}.json").write_text(json.dumps({"blocks": bl, "texts": tx}, ensure_ascii=False), encoding="utf-8")
    rest = ~assigned
    inside = lambda x, y: any(f["bbox"][0] <= x <= f["bbox"][2] and f["bbox"][1] <= y <= f["bbox"][3] for f in floors)
    bl = [[b.handle or b.id, b.name, b.layer, *[round(float(v), 3) for v in b.bbox], int(b.depth)] for b in d.blocks
          if not inside((b.bbox[0] + b.bbox[2]) / 2, (b.bbox[1] + b.bbox[3]) / 2)]
    if rest.any() or bl:                                         # outside the floors the range can be huge: keep doubles
        put(REST, rest, (0.0, 0.0), np.float64)
        (dest / f"{REST}.json").write_text(json.dumps({"blocks": bl, "texts": []}, ensure_ascii=False), encoding="utf-8")
    index = {"version": INDEX_VERSION, "source": Path(getattr(d, "source", "") or "").name, "f": float(state.get("f") or 1.0),
             "insunits": getattr(d, "insunits", None), "extents": [float(v) for v in (getattr(d, "extents", None) or (0, 0, 0, 0))],
             "floors": floors, "files": files, "layers": layers, "layer_class": [classify(L) for L in layers]}
    (dest / "index.json").write_text(json.dumps(index, ensure_ascii=False), encoding="utf-8")
    return index


def ensure_index(out, drawing, geom_root):
    """Index the drawing a run used, once per drawing file, from the engine state the run left in its folder.
    Writes <out>/geom-ref.json. Returns the reference, or None when there is nothing to index from."""
    out, geom_root = Path(out), Path(geom_root)
    if not drawing or not Path(drawing).is_file():
        return None
    sha = sha256_file(drawing)
    dest = geom_root / sha
    if not (dest / "index.json").exists():
        st = out / "state.pkl"
        if not st.exists():
            return None
        with open(st, "rb") as fh:
            state = pickle.load(fh)
        tmp = geom_root / (sha + ".part")
        import shutil
        shutil.rmtree(tmp, ignore_errors=True)
        build_index(state, tmp)
        shutil.rmtree(dest, ignore_errors=True)
        tmp.rename(dest)
    ref = {"sha256": sha, "dir": str(dest), "drawing": str(drawing), "version": INDEX_VERSION}
    (out / "geom-ref.json").write_text(json.dumps(ref, ensure_ascii=False), encoding="utf-8")
    return ref


ROUTE_LAYER = "MG-ROUTE"                 # the layer the engineer draws routes on in the edit file (app rules, stage 3)


def route_lines(edited, out, layer=ROUTE_LAYER):
    """Straight pieces the engineer drew on the route layer of the edit file, read entity by entity (the file is not
    loaded whole), kept in <out>/route-lines.json for previews of a recalculation. Returns how many pieces."""
    from ezdxf.addons import iterdxf
    pieces = []
    for e in iterdxf.modelspace(str(edited), types=["LINE", "LWPOLYLINE"]):
        if (e.dxf.layer or "").upper() != layer.upper():
            continue
        if e.dxftype() == "LINE":
            a, b = e.dxf.start, e.dxf.end
            pieces.append([round(a[0], 3), round(a[1], 3), round(b[0], 3), round(b[1], 3)])
        else:
            pts = [(round(p[0], 3), round(p[1], 3)) for p in e.get_points("xy")]
            if e.closed and len(pts) > 2:
                pts.append(pts[0])
            pieces += [[a[0], a[1], b[0], b[1]] for a, b in zip(pts, pts[1:])]
    (Path(out) / "route-lines.json").write_text(json.dumps(pieces), encoding="utf-8")
    return len(pieces)


if __name__ == "__main__":                        # python geomindex.py <run out> <drawing> <geom root> [bundle dir]
    if len(sys.argv) > 4:
        sys.path.insert(0, sys.argv[4])
    print(json.dumps(ensure_index(sys.argv[1], sys.argv[2], sys.argv[3])))
