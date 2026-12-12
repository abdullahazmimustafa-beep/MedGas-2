"""Paired Python-only challenge with fresh processes and design-keyed openings."""
import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import subprocess
import sys

from challenge_cases import CASES, UNITS, component, draw
from score import locate, outcome, read

# Fixed before reading results. Only the scorer uses this positional tolerance.
TOLERANCE_M = .35


def write(path, value):
    with path.open("x", encoding="utf-8") as stream:
        json.dump(value, stream, ensure_ascii=False, sort_keys=True, allow_nan=False, indent=2)


def extract(root, output):
    """Read each drawing with its supplied unit. No scoring keys, provider or cached replies."""
    from shadow import engine, read_units, serialize, snapshot

    output.mkdir()
    for item in read(root / "manifest.json"):
        src = root / (item["name"] + ".dxf")
        folder = output / src.stem
        folder.mkdir()
        digest = sha256(src.read_bytes()).hexdigest()
        result = engine.understand(src, folder, unit=item["unit"], maps=False,
                                   project={"door_swings": True, "drawn_pipes_out": True})
        if result["agent"]["live_calls"] or any(e["status"] != "pending_no_provider"
                                               for e in result["agent"]["log"]):
            raise ValueError("Unexpected provider or cached reply")
        doc = snapshot(engine.load_state(folder), digest, read_units(src))
        if digest != sha256(src.read_bytes()).hexdigest():
            raise ValueError("Input drawing changed")
        (folder / "observed.json").write_text(serialize(doc), encoding="utf-8")


def baseline(region):
    """Translate the existing room reader's kinds into the reference vocabulary."""
    kind = region["reader_kind"]
    if kind == "clinical":
        return region["reader_department"] or "unknown"
    return {"circulation": "corridor", "outside": "exterior", "exterior": "exterior",
            "shaft": "prohibited", "prohibited": "prohibited",
            "non_clinical": "non_clinical"}.get(kind, "unknown")


def match_openings(keys, candidates, owners, factor):
    """One vote per design opening. Disjoint tolerance disks avoid greedy assignment."""
    targets = keys["openings"]
    negatives = keys["negatives"]
    centers = [r["xy"] for r in targets + negatives]
    if any(math.dist(a, b)*factor <= 2*TOLERANCE_M
           for i, a in enumerate(centers) for b in centers[:i]):
        raise ValueError("Ambiguous scoring tolerance")
    matched = set()
    located = set()
    rows = []
    counts = Counter(reference_openings=len(targets), decoys=len(negatives), linked=len(candidates))
    for fid, item in candidates:
        ends = [owners.get((fid, item[s]), set()) for s in ("a", "b")]
        pair = "".join(sorted(next(iter(e)) for e in ends)) if all(len(e) == 1 for e in ends) else None
        hit = next((i for i, t in enumerate(targets)
                    if math.dist(item["xy"], t["xy"])*factor <= TOLERANCE_M), None)
        trap = next((t for t in negatives if math.dist(item["xy"], t["xy"])*factor <= TOLERANCE_M), None)
        if hit is not None:
            located.add(hit)
        if trap:
            status = "decoy_hit"
        elif hit is None:
            status = "off_target"
        elif pair is None:
            status = "ambiguous_endpoints"
        elif pair != targets[hit]["pair"]:
            status = "wrong_endpoints"
        elif hit in matched:
            status = "duplicate"
        else:
            matched.add(hit)
            status = "matched"
            counts["matched_" + targets[hit]["style"]] += 1
        counts[status] += 1
        rows.append(dict(floor=fid, id=item["id"], xy=item["xy"], evidence=item["evidence"],
                         pair=pair, target_index=hit, status=status))
    counts["located"] = len(located)
    counts["missed"] = len(targets) - len(matched)
    counts["unverified_links"] = len(candidates) - len(matched)
    for t in targets:
        counts["reference_" + t["style"]] += 1
    return counts, rows


def evaluate(doc, keys):
    factor = 1/UNITS[keys["unit"]][0]
    if (doc["format"] != "mg-shadow/0.1" or doc["routing_authorized"] is not False
            or not math.isclose(doc["metres_per_unit"], factor, rel_tol=1e-10)):
        raise ValueError("Invalid format, routing authority or design scale")
    floors = doc["floors"]
    counts = Counter(cases=1, floors=len(floors), points=len(keys["rooms"]))
    counts["units_" + doc["units_evidence"]] += 1
    counts["confirmed_doors"] = 0
    nodes = {}
    candidates = []
    for fid, floor in floors.items():
        for rid, r in floor["regions"].items():
            if r["gas_schedule"] is not None or r["requires_review"] is not True:
                raise ValueError("Unexpected schedule or missing review gate")
            nodes[fid, rid] = r
        for o in floor["openings"] + floor["unresolved_openings"]:
            if o["confirmed_door"] is not False:
                raise ValueError("Unexpected door confirmation")
        for o in floor["openings"]:
            ev = o["evidence"]
            if ev["a"] == ev["b"] or any((fid, ev[k]) not in nodes for k in ("a", "b")):
                raise ValueError("Broken link escaped quarantine")
            candidates.append((fid, ev))
        counts["quarantined"] += len(floor["unresolved_openings"])

    owners = defaultdict(set)
    anchors = {}
    points = {}
    methods = {"reader": baseline, "shadow": lambda r: r["kind"]}
    for name, room in keys["rooms"].items():
        probes = [locate(floors, p) for p in room["probes"]]
        anchor = anchors[name] = probes[0]
        ids = {p for p in probes if p in nodes}
        for node in ids:
            owners[node].add(name)
        counts["split_rooms"] += len(ids) > 1
        counts["unmapped_probes"] += sum(p not in nodes for p in probes)
        counts["probes"] += len(probes)
        truth = room["kind"]
        counts["truth_" + truth] += 1
        counts["blank"] += not room["label"]
        counts["blank_prohibited"] += truth == "prohibited" and not room["label"]
        point = points[name] = dict(truth=truth, anchor=anchor, probes=probes, label=room["label"])
        for method, predict in methods.items():
            pred = point[method] = predict(nodes[anchor]) if anchor in nodes else None
            counts[method + "_" + outcome(truth, pred)] += 1
            if pred == "corridor":
                counts[method + ("_true_corridors" if truth == pred else "_false_corridors")] += 1
                counts[method + "_prohibited_as_corridor"] += truth == "prohibited"
            if truth == "prohibited" and pred == truth:
                counts[method + "_prohibited_identified"] += 1
        counts["changed"] += point["reader"] != point["shadow"]
        counts["gained_correct"] += point["reader"] != truth and point["shadow"] == truth
        counts["lost_correct"] += point["reader"] == truth and point["shadow"] != truth
        if anchor in nodes:
            r = nodes[anchor]
            counts["conflicts"] += r["state"] == "conflict"
            counts["proposal_false_corridors"] += r["corridor_proposal"] == "corridor" and truth != "corridor"
            counts["proposal_true_corridors"] += r["corridor_proposal"] == truth == "corridor"
    counts["merged_regions"] = sum(len(s) > 1 for s in owners.values())
    counts["rooms_in_merges"] = len({n for s in owners.values() if len(s) > 1 for n in s})
    opening_counts, links = match_openings(keys, candidates, owners, factor)
    counts.update(opening_counts)

    # Counterfactual graph only. No attempt to authorize a door or plan a route.
    paths = {}
    for pair, expected in keys["paths"].items():
        a, b = map(anchors.get, pair)
        counts["expected_path" if expected else "expected_block"] += 1
        result = paths[pair] = dict(expected=expected, same_region=a == b and a in nodes)
        counts["collapsed_paths"] += result["same_region"]
        for method, field in (("proposal", "corridor_proposal"), ("shadow", "kind")):
            eligible = {node for node, r in nodes.items() if r[field] == "corridor"}
            edges = [((f, ev["a"]), (f, ev["b"])) for f, ev in candidates
                     if (f, ev["a"]) in eligible and (f, ev["b"]) in eligible]
            if a not in eligible or b not in eligible:
                status = "unresolved_path" if expected else "unresolved_block"
            elif b in component(a, edges):
                status = "found_path" if expected else "false_path"
            else:
                status = "missed_path" if expected else "no_path"
            counts[method + "_" + status] += 1
            result[method] = status
    return dict(counts=dict(counts), points=points, links=links, paths=paths)


def run(root):
    import ezdxf

    root.mkdir()
    ezdxf.options.write_fixed_meta_data_for_testing = True
    manifest = []
    truth = {}
    main = {c.name: c for c in CASES}
    # Post-hoc diagnostic controls change only the visible room text. The same
    # geometry, layers, labels omitted by design and units remain in place.
    controls = {"english_" + c.name: c for c in CASES if c.language == "ar" and c.header_override is None}
    for name, case in (main | controls).items():
        src = root / (name + ".dxf")
        truth[name] = draw(case, src, english_text=name in controls)
        manifest.append(dict(name=name, unit=case.unit))
    write(root / "manifest.json", manifest)
    write(root / "keys.json", truth)
    for seed in ("11", "97"):
        subprocess.run([sys.executable, str(Path(__file__).resolve()), str(root), "--extract", seed],
                       check=True, env=dict(os.environ, PYTHONHASHSEED=seed))
    totals = {key: Counter() for key in ("ordinary_headers", "header_controls", "english_controls",
                                         "ordinary_ar", "ordinary_en")}
    results = {}
    for name, case in (main | controls).items():
        first, second = [root / s / name / "observed.json" for s in ("11", "97")]
        doc = read(first)
        digest = sha256((root / (name + ".dxf")).read_bytes()).hexdigest()
        if digest != doc["source_sha256"]:
            raise ValueError("Input digest mismatch")
        result = results[name] = evaluate(doc, truth[name])
        result["counts"]["identical"] = int(first.read_bytes() == second.read_bytes())
        result["input_sha256"] = digest
        group = "ordinary_headers" if case.header_override is None else "header_controls"
        if name in controls:
            group = "english_controls"
        elif group == "ordinary_headers":
            totals["ordinary_" + case.language].update(result["counts"])
        totals[group].update(result["counts"])
    write(root / "results.json", dict(totals=totals, cases=results))
    print(json.dumps(totals, indent=2, sort_keys=True))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("root", type=Path)
    cli.add_argument("--extract", choices=("11", "97"), help=argparse.SUPPRESS)
    args = cli.parse_args()
    if args.extract:
        extract(args.root, args.root / args.extract)
    else:
        run(args.root)
