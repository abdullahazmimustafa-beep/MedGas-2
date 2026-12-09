"""Streaming reader for the network layers of an exported DXF (v2.1).

``load_mga(path) -> ezdxf document`` holding only the MGA-* entities (LINE, CIRCLE, TEXT, POINT, LWPOLYLINE) of
the model space, read with ``ezdxf.addons.iterdxf`` so the architectural content of a very large drawing is
never loaded. Coordinates, layers, texts and lineweights are copied exactly.
"""
from __future__ import annotations

import ezdxf
from ezdxf.addons import iterdxf


def load_mga(path, prefix="MGA-"):
    doc = ezdxf.new()
    msp = doc.modelspace()
    for e in iterdxf.modelspace(str(path), types=["LINE", "CIRCLE", "TEXT", "POINT", "LWPOLYLINE"]):
        layer = e.dxf.get("layer", "0")
        if not layer.startswith(prefix):
            # v3.0: pipes drawn in the engineer's style sit on his gas layers, tagged with XDATA "MEDGAS"
            # (pipe, gas, ...): they are read as MGA-<gas> so every check reads one network, nothing else
            try:
                tag = e.get_xdata("MEDGAS") if e.has_xdata("MEDGAS") else None
            except Exception:
                tag = None
            if not tag or len(tag) < 2 or tag[0].value != "pipe" or e.dxftype() != "LINE":
                continue
            layer = f"{prefix}{tag[1].value}"
        if layer not in doc.layers:
            doc.layers.add(layer)
        t = e.dxftype()
        a = {"layer": layer}
        if t == "LINE":
            n = msp.add_line(e.dxf.start, e.dxf.end, dxfattribs=a)
            n.dxf.lineweight = e.dxf.get("lineweight", -1)
        elif t == "CIRCLE":
            msp.add_circle(e.dxf.center, e.dxf.radius, dxfattribs=a)
        elif t == "TEXT":
            msp.add_text(e.dxf.text, height=e.dxf.get("height", 1.0), dxfattribs=a).set_placement(e.dxf.insert)
        elif t == "POINT":
            msp.add_point(e.dxf.location, dxfattribs=a)
        elif t == "LWPOLYLINE":
            msp.add_lwpolyline([(p[0], p[1]) for p in e.get_points()], close=e.closed, dxfattribs=a)
    return doc
