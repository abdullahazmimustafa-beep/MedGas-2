"""Stamp the engine's outputs so every Excel and DXF says which application, bundle and rule book produced it.

The stamp is written to the OUTPUT files only (the input drawing is never touched):
  * Excel: a sheet named "MedGas Info" with one row per field.
  * DXF: text on layer MG-STAMP below the drawing, and the same record as XDATA (appid MEDGAS_STAMP) on that text.
A stamp that cannot be written is reported in the returned record, never hidden.
"""
from __future__ import annotations

import json

SHEET = "MedGas Info"
LAYER = "MG-STAMP"
APPID = "MEDGAS_STAMP"
MAX_DXF_BYTES = 400 * 1024 * 1024
ORDER = ("application", "stage", "bundle", "helper", "bundle_sha256", "rules_sha256", "input_file", "input_sha256", "run_id", "date_utc",
         "drawing_unit", "hospital_beds", "agent", "agent_model", "outlets_routed", "outlets_marked", "result_status")


def lines(stamp):
    return [f"{k}: {stamp.get(k)}" for k in ORDER if stamp.get(k) not in (None, "")]


def stamp_xlsx(path, stamp):
    import openpyxl
    wb = openpyxl.load_workbook(path)
    if SHEET in wb.sheetnames:
        del wb[SHEET]
    ws = wb.create_sheet(SHEET)
    ws.append(["Field", "Value"])
    for k in ORDER:
        v = stamp.get(k)
        ws.append([k, "" if v is None else str(v)])
    ws.column_dimensions["A"].width = 22
    ws.column_dimensions["B"].width = 80
    wb.save(path)


def stamp_dxf(path, stamp):
    import os
    import ezdxf
    if os.path.getsize(path) > MAX_DXF_BYTES:
        raise RuntimeError("the DXF is too large to reopen for stamping")
    doc = ezdxf.readfile(path)
    msp = doc.modelspace()
    if LAYER not in doc.layers:
        doc.layers.add(LAYER, color=8)
    if APPID not in doc.appids:
        doc.appids.new(APPID)
    try:
        x0, y0, _ = doc.header["$EXTMIN"]
        x1, y1, _ = doc.header["$EXTMAX"]
        sane = all(abs(v) < 1e12 for v in (x0, y0, x1, y1)) and x1 > x0 and y1 > y0
    except Exception:
        sane = False
    if not sane:
        x0, y0, x1, y1 = 0.0, 0.0, 100.0, 100.0
    h = max((x1 - x0) / 400.0, 1e-6)
    text = lines(stamp)
    for i, t in enumerate(text):
        e = msp.add_text(t, height=h, dxfattribs={"layer": LAYER})
        e.set_placement((x0, y0 - h * 2.0 * (i + 2)))
        if i == 0:
            blob = json.dumps(stamp, ensure_ascii=True, sort_keys=True)
            e.set_xdata(APPID, [(1000, blob[j:j + 250]) for j in range(0, len(blob), 250)])
    doc.saveas(path)


def apply(stamp, xlsx=None, dxf=None):
    """Write the stamp; returns {"xlsx": "ok"|reason|None, "dxf": "ok"|reason|None}."""
    out = {"xlsx": None, "dxf": None}
    for key, path, fn in (("xlsx", xlsx, stamp_xlsx), ("dxf", dxf, stamp_dxf)):
        if not path:
            continue
        try:
            fn(path, stamp)
            out[key] = "ok"
        except Exception as ex:
            out[key] = f"not stamped: {type(ex).__name__}: {ex}"
    return out
