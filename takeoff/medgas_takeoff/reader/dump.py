"""Read a DXF once with ezdxf into plain Python records, in memory.

``dump(path)`` -> {"ents": model-space records, "blocks": block catalogue, "mleaders": leader labels,
"layers": {name: colour}, "header": units header, "loaded_via": how the file was opened}.
The source file is opened for reading only and is never modified; nothing is written anywhere.
Coordinates are rounded to 3 decimals of a drawing unit, as the reference reader's dump did.
"""
from collections import Counter

import ezdxf
from ezdxf import recover


def _pt(v):
    return [round(float(v[0]), 3), round(float(v[1]), 3)]


def _record(e):
    d = e.dxf
    r = {"h": d.handle, "t": e.dxftype(), "l": d.get("layer", "0")}
    if d.hasattr("color"):
        r["c"] = d.color
    if d.hasattr("linetype"):
        r["lt"] = d.linetype
    t = r["t"]
    try:
        if t == "LINE":
            r["p"] = [_pt(d.start), _pt(d.end)]
        elif t == "LWPOLYLINE":
            r["p"] = [[round(x, 3), round(y, 3)] for x, y, *_ in e.get_points("xy")]
            r["closed"] = bool(e.closed)
            if any(abs(b) > 1e-12 for *_, b in e.get_points("xyb")):
                r["bulge"] = [round(b, 6) for *_, b in e.get_points("xyb")]
            if d.hasattr("const_width"):
                r["w"] = d.const_width
        elif t == "POLYLINE":
            r["p"] = [_pt(v.dxf.location) for v in e.vertices]
            r["closed"] = bool(e.is_closed)
        elif t in ("TEXT", "ATTRIB", "ATTDEF"):
            r["s"] = d.text
            r["p"] = _pt(d.insert)
            if d.hasattr("align_point"):
                r["ap"] = _pt(d.align_point)
            r["ht"] = d.get("height", None)
            r["rot"] = d.get("rotation", 0.0)
            r["style"] = d.get("style", None)
            r["ha"] = d.get("halign", 0)
            r["va"] = d.get("valign", 0)
        elif t == "MTEXT":
            r["s"] = e.plain_text()
            r["raw"] = e.text
            r["p"] = _pt(d.insert)
            r["ht"] = d.get("char_height", None)
            r["rot"] = d.get("rotation", 0.0)
            r["width"] = d.get("width", None)
            r["att"] = d.get("attachment_point", None)
        elif t == "INSERT":
            r["n"] = d.name
            r["p"] = _pt(d.insert)
            r["sx"] = d.get("xscale", 1.0)
            r["sy"] = d.get("yscale", 1.0)
            r["rot"] = d.get("rotation", 0.0)
            atts = [[a.dxf.tag, a.dxf.text] for a in e.attribs]
            if atts:
                r["att"] = atts
        elif t == "CIRCLE":
            r["p"] = _pt(d.center)
            r["r"] = round(d.radius, 3)
        elif t == "ARC":
            r["p"] = _pt(d.center)
            r["r"] = round(d.radius, 3)
            r["a"] = [round(d.start_angle, 4), round(d.end_angle, 4)]
        elif t == "ELLIPSE":
            r["p"] = _pt(d.center)
            r["maj"] = _pt(d.major_axis)
            r["ratio"] = d.ratio
        elif t == "SPLINE":
            r["p"] = [_pt(v) for v in e.control_points]
        elif t == "LEADER":
            r["p"] = [_pt(v) for v in e.vertices]
        elif t in ("MULTILEADER", "MLEADER"):
            try:
                r["s"] = e.get_mtext_content()
            except Exception:
                pass
        elif t in ("SOLID", "3DFACE", "TRACE"):
            r["p"] = [_pt(d.get(k)) for k in ("vtx0", "vtx1", "vtx2", "vtx3") if d.hasattr(k)]
        elif t == "POINT":
            r["p"] = _pt(d.location)
    except Exception as exc:  # keep going; the record says what could not be read
        r["err"] = type(exc).__name__ + ": " + str(exc)[:80]
    return r


def _mleader(e):
    """Leader label: text, text position and leader vertices (arrow tip first)."""
    ctx = e.context
    lines = []
    for ld in ctx.leaders:
        for ln in ld.lines:
            lines.append([[float(v[0]), float(v[1])] for v in ln.vertices])
    return {"h": e.dxf.handle, "l": e.dxf.layer, "s": ctx.mtext.default_content if ctx.mtext else "",
            "tp": [float(ctx.mtext.insert[0]), float(ctx.mtext.insert[1])] if ctx.mtext else None, "lines": lines}


def dump(path):
    try:
        doc = ezdxf.readfile(path)
        mode = "readfile"
    except (ezdxf.DXFError, UnicodeDecodeError, ValueError) as exc:   # structural problems: the recover loader
        doc, auditor = recover.readfile(path)
        mode = "recover (%d errors, %d fixes) after %s" % (len(auditor.errors), len(auditor.fixes), type(exc).__name__)
    msp = doc.modelspace()
    ents = [_record(e) for e in msp]
    blocks = {}
    for blk in doc.blocks:
        name = blk.name
        if name.lower().startswith("*model_space") or name.lower().startswith("*paper_space"):
            continue
        recs = [_record(e) for e in blk]
        blocks[name] = {"base": _pt(blk.block.dxf.base_point) if blk.block is not None else None, "n": len(recs),
                        "types": dict(Counter(x["t"] for x in recs)), "entities": recs}
    mleaders = []
    for e in msp.query("MULTILEADER"):
        try:
            mleaders.append(_mleader(e))
        except Exception as exc:
            mleaders.append({"h": e.dxf.handle, "l": e.dxf.layer, "s": "", "tp": None, "lines": [], "err": type(exc).__name__})
    header = {k: doc.header.get(k) for k in ("$INSUNITS", "$MEASUREMENT", "$LUNITS", "$DIMSCALE", "$LTSCALE", "$ACADVER")}
    layers = {lay.dxf.name: lay.dxf.get("color", None) for lay in doc.layers}
    return {"ents": ents, "blocks": blocks, "mleaders": mleaders, "layers": layers, "header": header, "loaded_via": mode}
