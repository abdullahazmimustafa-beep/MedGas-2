"""Characterization check of the ported takeoff reader against the reference reader it was ported from.

For each case it compares, sheet by sheet, the units tied to every valve box (the reference reader's report),
the units on the header and the units not connected. Paths are arguments; nothing about any drawing is stored here.

    python3 experiments/takeoff/characterize.py --case LABEL,OLD_MODEL_JSON,DRAWING_DXF,UNIT_M [--case ...] [--out REPORT.txt]
        [--learned DEV_LEARNED_SYMBOLS.json]

Since round 2 the reader calculates only confirmed layers and ships no drawing-specific block names. For this
comparison the proposed layer table is accepted as it stands (high and medium confidence: the layer names give the
gas), standing in for the engineer's confirmation, and --learned may name a development copy of the reference
reader's vocabulary kept OUTSIDE the repository.

OLD_MODEL_JSON is the model.json the reference reader wrote for the same drawing; UNIT_M is metres per drawing unit.
Exit code 0 when every case matches, 1 otherwise.
"""
import argparse
import collections
import json
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "takeoff"))

from medgas_takeoff import reader  # noqa: E402
from medgas_takeoff.reader import dump, layers  # noqa: E402


def per_box(model):
    """{sheet id: {"name", "boxes": {box handle: set(unit handles)}, "header": set, "loose": set}} as the reference report counts them."""
    out = {}
    for sh in model["sheets"]:
        zones, header, loose = collections.defaultdict(set), set(), set()
        for u in model["units"]:
            if u["sheet"] != sh["id"]:
                continue
            for gas, lst in u["gas"].items():
                for x in lst:
                    if x["role"] == "zone":
                        zones[x["boxes"][0]].add(u["h"])
                    elif x["role"] == "header":
                        header.add(u["h"])
                    else:
                        loose.add(u["h"])
        inz = set().union(*zones.values()) if zones else set()
        out[sh["id"]] = {"name": sh["name"], "floors": list(sh["floors"]), "boxes": dict(zones),
                         "header": header - inz, "loose": loose - header - inz}
    return out


def compare(label, old_model, new_model, lines):
    old, new = per_box(old_model), per_box(new_model)
    diffs = []
    lines.append("== %s ==" % label)
    lines.append("scale: old %s, new %s" % (old_model["scale"], new_model["scale"]))
    if old_model["scale"] != new_model["scale"]:
        diffs.append("scale differs")
    lines.append("sheets: old %d, new %d | units: old %d, new %d | valve boxes: old %d, new %d" % (
        len(old), len(new), len(old_model["units"]), len(new_model["units"]),
        sum(1 for r in old_model["symbols"] if r["kind"] == "box"), sum(1 for r in new_model["symbols"] if r["kind"] == "box")))
    if len(old_model["units"]) != len(new_model["units"]):
        diffs.append("unit total differs: old %d, new %d" % (len(old_model["units"]), len(new_model["units"])))
    for sid in sorted(set(old) | set(new)):
        o, n = old.get(sid), new.get(sid)
        if o is None or n is None:
            diffs.append("sheet %s only in %s" % (sid, "old" if n is None else "new"))
            continue
        if (o["name"], o["floors"]) != (n["name"], n["floors"]):
            diffs.append("sheet %s title: old %r %s, new %r %s" % (sid, o["name"], o["floors"], n["name"], n["floors"]))
        same_sets = True
        for box in sorted(set(o["boxes"]) | set(n["boxes"])):
            a, b = o["boxes"].get(box, set()), n["boxes"].get(box, set())
            if len(a) != len(b):
                diffs.append("sheet %s box %s: old %d units, new %d units" % (sid, box, len(a), len(b)))
            elif a != b:
                same_sets = False
                diffs.append("sheet %s box %s: same count %d but different units" % (sid, box, len(a)))
        for key in ("header", "loose"):
            if len(o[key]) != len(n[key]):
                diffs.append("sheet %s units %s: old %d, new %d" % (sid, "on the header" if key == "header" else "not connected", len(o[key]), len(n[key])))
        lines.append("  sheet %s %-28s boxes old %2d new %2d | units per box old %s new %s | header %d/%d | not connected %d/%d%s" % (
            sid, n["name"][:28], len(o["boxes"]), len(n["boxes"]),
            sorted((len(v) for v in o["boxes"].values()), reverse=True), sorted((len(v) for v in n["boxes"].values()), reverse=True),
            len(o["header"]), len(n["header"]), len(o["loose"]), len(n["loose"]), "" if same_sets else "  (unit sets differ)"))
    lines.append("RESULT %s: %s" % (label, "MATCH (units per valve box identical, box by box)" if not diffs else "%d DIFFERENCE(S)" % len(diffs)))
    lines.extend("  - " + d for d in diffs)
    return not diffs


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--case", action="append", required=True, help="LABEL,OLD_MODEL_JSON,DRAWING_DXF,UNIT_M")
    ap.add_argument("--out", help="also write the report to this file")
    ap.add_argument("--learned", help="learned-symbols file to use (a development copy outside the repository)")
    args = ap.parse_args(argv)
    lines, ok = ["Characterization: takeoff reader (round 2) vs reference reader (units per valve box)",
                 "learned symbols: %s" % (args.learned or "the bundle's (empty)")], True
    for case in args.case:
        label, old_path, dxf, unit = case.split(",")
        t0 = time.time()
        old_model = json.load(open(old_path, encoding="utf8"))
        dumped = dump.dump(dxf)
        props = reader.propose_layers(dxf, float(unit), learned=args.learned, dumped=dumped)
        answers = layers.accept_proposals(props)
        new_model = reader.read(dxf, float(unit), answers=answers, learned=args.learned, dumped=dumped)
        ok = compare(label, old_model, new_model, lines) and ok
        lines.append("  layers accepted as proposed: %s" % ", ".join(sorted(answers["layers"])))
        lines.append("  (read in %.0f s)" % (time.time() - t0))
    lines.append("OVERALL: %s" % ("all cases match" if ok else "differences found"))
    text = "\n".join(lines) + "\n"
    if args.out:
        Path(args.out).write_text(text, encoding="utf8")
    sys.stdout.write(text)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
