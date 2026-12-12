"""Experimental read-only view of the current reader. Never imported by production routing."""
import argparse
import hashlib
import json
import math
from pathlib import Path

import numpy as np
from medgas_architect.agent.exchange import validate_reply, request_key
from medgas_architect.understand import corridors, engine, region_pictures as pictures


def scale_status(header, factor):
    # DXF INSUNITS: only the common metric values and inch/foot are compared here.
    expected = {1: 0.0254, 2: 0.3048, 4: 0.001, 5: 0.01, 6: 1}.get(header)
    if expected is None:
        return "unknown"
    return "consistent" if math.isclose(factor, expected, rel_tol=1e-10) else "conflict"


def classify(kind, department, proposal, holds):
    """Normalize vocabulary only. No area becomes eligible for service or passage."""
    if kind in ("prohibited", "shaft", "outside", "exterior"):
        value = "exterior" if kind in ("outside", "exterior") else "prohibited"
        return value, "conflict" if proposal else "proposal"
    if proposal and (department or holds or kind in ("clinical", "non_clinical")):
        return "unknown", "conflict"
    if proposal == "corridor":
        return "corridor", "proposal"
    if proposal == "possible" or kind == "circulation":
        return "unknown", "review"
    if department and department in pictures.KINDS:
        return department, "proposal"
    if kind == "non_clinical":
        return kind, "proposal"
    return "unknown", "review"


def pack_mask(labels):
    """Lossless row spans of the engine's raster, never a replacement for exact CAD vectors."""
    runs = []
    for y, row in enumerate(labels):
        starts = np.flatnonzero(np.r_[True, row[1:] != row[:-1]])
        for x, end in zip(starts, np.r_[starts[1:], len(row)]):
            if row[x]:
                runs.append([y, int(x), int(end), int(row[x])])
    return runs


def unpack_mask(shape, spans):
    mask = np.zeros(shape, dtype=np.int32)
    for row, left, right, region in spans:
        if not 0 <= row < shape[0] or not 0 <= left < right <= shape[1] or np.any(mask[row,left:right]):
            raise ValueError("Overlapping or invalid region spans")
        mask[row, left:right] = region
    return mask


def inspect_answer(key, reply, refs):
    if not isinstance(reply, dict) or reply.get("request_id") != key:
        raise ValueError("Wrong request identity")
    accepted, rejected = validate_reply(pictures.TASK, key, reply, set(refs))
    if rejected or set(accepted) != set(refs):
        raise ValueError("Each requested region requires exactly one valid cited decision")
    if any(not pictures.valid_answer(a["decision"], a["confidence"]) for a in accepted.values()):
        raise ValueError("Invalid proposal")
    return accepted


def serialize(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False, separators=(",", ":"),
                      default=lambda obj: obj.tolist() if hasattr(obj, "tolist") else str(obj))


def snapshot(state, digest, header):
    factor = float(state["f"])
    if not math.isfinite(factor) or factor <= 0:
        raise ValueError("Missing or invalid drawing scale")
    scope = scale_status(header, factor)
    doc = {"format": "mg-shadow/0.1", "source_sha256": digest, "metres_per_unit": factor,
           "units_evidence": scope, "header": header, "floors": {}, "routing_authorized": False}
    analysis = corridors.analyse(state)
    for fid, space in sorted(state["spaces"].items()):
        raw = analysis[fid]
        candidates = {entry["region"]: entry for entry in raw["corridors"]}
        rows = {}
        for rid, r in sorted(space.regions.items()):
            cand = candidates.get(rid, {})
            kind, reason = classify(r.kind, r.department, cand.get("proposal"), cand.get("holds_rooms"))
            rows[rid] = {"ref": [fid, rid], "source_labels": list(r.labels), "native_bbox": list(r.bbox),
                         "native_centroid": list(r.centroid), "area_m2_inferred": r.area_m2,
                         "kind": kind, "state": reason, "reader_kind": r.kind, "reader_department": r.department,
                         "corridor_evidence": cand.get("evidence", []), "corridor_proposal": cand.get("proposal"),
                         "requires_review": True, "gas_schedule": None}
        spans = pack_mask(space.labels)
        if not np.array_equal(unpack_mask(space.labels.shape, spans), space.labels):
            raise ValueError("Region raster failed to round trip")
        links, detached = [], []
        for opening in raw["openings"]:
            if opening.get("a") == opening.get("b") or not all(opening.get(k) in rows for k in ("a", "b")):
                detached.append({"evidence": opening, "reason": "missing or repeated region", "confirmed_door": False})
                continue
            links.append({"evidence": opening, "confirmed_door": False})
        doc["floors"][fid] = {"origin_native": list(space.origin), "cell_native": space.cell,
                              "shape": list(space.labels.shape), "spans": spans,
                              "regions": rows, "openings": links, "unresolved_openings": detached}
    return doc


def trial(doc, state, folder):
    """A fresh, interactive local provider exchange. No request or response replay."""
    ids = {fid: [rid for rid, item in floor["regions"].items()
                 if item["kind"] != "exterior" and item["area_m2_inferred"] >= 1]
           for fid, floor in doc["floors"].items()}
    prompt = pictures.PROMPT
    root = Path(folder) / "trial-images"
    for req, index in pictures.picture_requests(state, ids, root):
        req["drawing_sha256"] = doc["source_sha256"]
        req["prompt_version"] = "region_kind/1.0/" + hashlib.sha256(prompt.encode()).hexdigest()[:16]
        for item in req["items"]:
            fid, rid = index[item["id"]]
            item["text"] = [text for _, text in doc["floors"][fid]["regions"][rid]["source_labels"]]
        key = request_key(pictures.TASK, req)
        envelope = {"prompt": prompt, "contract": "1.0", "request_id": key, "task": pictures.TASK,
                    "fields": ["ref", "decision", "confidence", "why"],
                    "evidence": {k:v for k,v in req.items() if k != "image"},
                    "image": str(root/(req["id"]+".png"))}
        for attempt in range(2):
            print(serialize(envelope), flush=True)
            try:
                answer = inspect_answer(key, json.loads(input()), index)
            except (ValueError, TypeError):
                if attempt:
                    raise
                continue
            for ref, item in answer.items():
                fid, rid = index[ref]
                doc["floors"][fid]["regions"][rid]["visual_proposal"] = dict(item, request_id=key)
            break


def read_units(drawing):
    """The shadow experiment supports ASCII DXF. Unknown or ambiguous headers stay unknown."""
    with drawing.open("rb") as stream:
        code = stream.readline
        in_header = False
        for _ in range(100000):
            group = code().strip()
            value = code().strip()
            if not group:
                return 0
            if group == b"2" and value == b"HEADER":
                in_header = True
            elif in_header and group == b"0" and value == b"ENDSEC":
                return 0
            elif in_header and group == b"9" and value == b"$INSUNITS":
                if code().strip() != b"70":
                    return 0
                try:
                    return int(code())
                except ValueError:
                    return 0
    return 0


def main():
    cli = argparse.ArgumentParser()
    cli.add_argument("run", type=Path, help="Internal working directory produced by this checkout on trusted inputs")
    cli.add_argument("drawing", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("--header", type=int, help="Optional check against the ASCII DXF header")
    cli.add_argument("--trial", action="store_true")
    args = cli.parse_args()
    if args.output.exists() or args.output.resolve() == args.drawing.resolve():
        raise ValueError("Choose a new output path")
    def sha():
        with args.drawing.open("rb") as stream:
            return hashlib.file_digest(stream, "sha256").hexdigest()
    digest = sha()
    if digest != json.loads((args.run/"qa.json").read_text())["input_sha256"]:
        raise ValueError("Stale reading")
    raw_header = read_units(args.drawing)
    if args.header is not None and args.header != raw_header:
        raise ValueError("Mismatched unit evidence")
    state = engine.load_state(args.run)
    doc = snapshot(state, digest, raw_header)
    if args.trial:
        trial(doc, state, args.run)
    if sha() != digest:
        raise ValueError("Drawing changed during review")
    args.output.write_text(serialize(doc), encoding="utf-8")
    regions = [r for floor in doc["floors"].values() for r in floor["regions"].values()]
    print(serialize({"scope":doc["units_evidence"], "floors":len(doc["floors"]), "regions":len(regions),
          "unknown":sum(r["kind"] == "unknown" for r in regions), "conflicts":sum(r["state"] == "conflict" for r in regions),
          "openings":sum(len(f["openings"]) for f in doc["floors"].values()),
          "unresolved_openings":sum(len(f["unresolved_openings"]) for f in doc["floors"].values()), "raster_round_trip":True, "visual":sum("visual_proposal" in r for r in regions), "unchanged":True}))


if __name__ == "__main__":
    main()

