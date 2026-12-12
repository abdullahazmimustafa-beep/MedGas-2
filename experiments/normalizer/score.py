"""Read-only point scoring of completed shadow trials.

Usage: python score.py RUN_DIRECTORY [--details]
Each key is scored against the raster cell containing its native DXF point.
No nearest-region fallback, state pickle, model call or routing operation is used.
"""
import argparse
from collections import Counter
from hashlib import sha256
import json
import math
from pathlib import Path


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def locate(floors, point):
    """Resolve half-open row spans. Missing or competing floors cannot cast a vote."""
    found = []
    for fid, floor in floors.items():
        size = floor["cell_native"]
        col, row = [math.floor((v - o) / size) for v, o in zip(point, floor["origin_native"])]
        height, width = floor["shape"]
        if 0 <= row < height and 0 <= col < width:
            for y, left, right, rid in floor["spans"]:
                if y == row and left <= col < right:
                    found.append((fid, f"R{rid}"))
    return found[0] if len(found) == 1 else (None, None)


def outcome(truth, prediction):
    if truth in ("unknown", None):
        return "unknown_truth"
    if prediction is None:
        return "missing"
    if prediction == "unknown":
        return "abstained"
    return "correct" if prediction == truth else "wrong"


def evaluate(root, case, keys):
    name = case["file"]
    doc = read(root / Path(name).stem / "observed.json")
    if doc["source_sha256"] != sha256((root / name).read_bytes()).hexdigest():
        raise ValueError(f"Drawing digest mismatch for {name}")
    if doc["format"] != "mg-shadow/0.1" or doc.get("routing_authorized") is not False:
        raise ValueError(f"Expected a read-only shadow record for {name}")
    factor = {"mm": .001, "cm": .01, "m": 1.0}[case["unit"]]
    if doc["units_evidence"] != "consistent" or not math.isclose(doc["metres_per_unit"], factor):
        raise ValueError(f"Unit mismatch for {name}")
    rows, ids = [], Counter()
    counts = Counter({k: 0 for k in ("keys", "known_truth", "unknown_truth", "unmapped", "true_corridors")})
    for method in ("python", "visual"):
        for status in ("correct", "wrong", "abstained", "missing", "false_corridors", "correct_corridors"):
            counts[method + "_" + status] = 0
    for key in keys:
        fid, rid = locate(doc["floors"], key["xy"])
        if fid:
            ids[fid, rid] += 1
        region = doc["floors"][fid]["regions"][rid] if fid else {}
        truth = key["kind"]
        is_known = truth not in ("unknown", None)
        row = {"file": name, "xy": key["xy"], "floor": fid, "region": rid, "truth": truth,
               "python": region.get("kind"), "visual": (region.get("visual_proposal") or {}).get("decision")}
        counts["keys"] += 1
        counts["known_truth" if is_known else "unknown_truth"] += 1
        counts["unmapped"] += int(fid is None)
        counts["true_corridors"] += int(truth == "corridor")
        for method in ("python", "visual"):
            pred = row[method]
            status = row[method + "_outcome"] = outcome(truth, pred)
            if is_known:
                counts[method + "_" + status] += 1
                counts[method + "_false_corridors"] += int(pred == "corridor" and truth != "corridor")
                counts[method + "_correct_corridors"] += int(pred == truth == "corridor")
        rows.append(row)
    counts["shared_region_keys"] = sum(n for n in ids.values() if n > 1)
    for floor in doc["floors"].values():
        links = floor["openings"]
        counts["opening_candidates"] += len(links)
        counts["confirmed_doors"] += sum(bool(x["confirmed_door"]) for x in links)
        counts["unresolved_openings"] += len(floor.get("unresolved_openings", []))
    return counts, rows


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("root", type=Path)
    cli.add_argument("--details", action="store_true")
    args = cli.parse_args()
    keys = read(args.root / "keys.json")
    cases = read(args.root / "cases.json")
    if len(cases) != len(keys) or {c["file"] for c in cases} != set(keys):
        raise ValueError("Case manifest and answer keys differ")
    total, rows, by_case = Counter(), [], {}
    for case in cases:
        counts, samples = evaluate(args.root, case, keys[case["file"]])
        total.update(counts)
        rows.extend(samples)
        by_case[case["file"]] = dict(counts)
    result = {"cases": by_case, "overall": dict(total),
              "limits": ["Sampled cells test point classification only. Bounds and proximity cannot establish room ownership.",
                         "Opening counts describe reader output. No independent door positions or links are keyed.",
                         "Both methods share the same segmentation. Visual output is a proposal, never a routing decision."]}
    if args.details:
        result["samples"] = rows
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
