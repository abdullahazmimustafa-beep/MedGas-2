"""Run the takeoff reader and calculation once on each given drawing and write a plain report.

    python3 experiments/takeoff/real_runs.py --case LABEL,DRAWING_DXF,UNIT_M [--case ...] --out REPORT.txt

Per drawing and gas: units read, units connected to the source, sections, sections with a written / estimated /
ambiguous diameter, total flow at the source, index-path length and total drop against the limit, and every issue
raised. Nothing is tuned here and nothing about any drawing is stored here; paths are arguments.
"""
import argparse
import sys
import time
from collections import Counter
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "takeoff"))

from medgas_takeoff import api  # noqa: E402
from medgas_takeoff.reader import dump, layers  # noqa: E402


def fmt(v, nd=2):
    return "unknown" if v is None else ("%.*f" % (nd, v))


def report(label, dxf, unit, lines, learned=None):
    t0 = time.time()
    lines.append("=" * 100)
    lines.append("%s   (unit %g m per drawing unit)" % (label, unit))
    try:
        dumped = dump.dump(dxf)
        from medgas_takeoff import reader
        props = reader.propose_layers(dxf, unit, learned=learned, dumped=dumped)
        answers = layers.accept_proposals(props)
        model, nets = api.read_drawing(dxf, unit, answers=answers, learned=learned, dumped=dumped)
    except Exception as ex:
        lines.append("READ STOPPED: %s: %s" % (type(ex).__name__, ex))
        return
    result = api.calculate(model, nets, answers)
    sm = result["summary"]
    lines.append("STATUS: %s | units excluded %d (counted per gas) | metres excluded %.1f | excluded items %d | gases not judged %s | open questions %d"
                 % (result["status"], sm["units_excluded"], sm["metres_excluded"], sm["excluded_items"], sm["gases_not_judged"] or "none", sm["questions_open"]))
    lines.append("layers accepted as proposed (stand-in for the engineer's confirmation): %s" % ", ".join("%s=%s%s" % (k, v["gas"], "/%d" % v["diameter_mm"] if v["diameter_mm"] else "")
                                                                                                         for k, v in sorted(answers["layers"].items())))
    lq = model["layer_questions"]
    lines.append("layers left unconfirmed (candidates, excluded): %s" % ("; ".join("%s (%s, %.1f m)" % (p["layer"], p["confidence"], p["length_m"]) for p in lq) or "none"))
    lines.append("sheets: %s" % "; ".join("%s floors=%s %.0fx%.0f m" % (sh["name"], sh["floors"], sh["size_m"][0], sh["size_m"][1]) for sh in model["sheets"]))
    lines.append("units read: %d | valve boxes: %d | groups: %d (department unknown: %d) | units tied to no box: %d | repairs: %s" % (
        len(model["units"]), sum(1 for r in model["symbols"] if r["kind"] == "box"), len(model["groups"]),
        sum(1 for g in model["groups"] if g["department"] is None), len(model["unassigned_units"]), model["repairs"]))
    lines.append("hospital beds for the main-line rules: %s (%s)" % (result["hospital_beds"]["value"], result["hospital_beds"]["basis"]))
    lines.append("")
    head = "%-5s %-11s %6s %6s %5s | %5s %7s %7s %5s %5s | %10s | %8s %10s %8s %-11s | %s" % (
        "gas", "status", "units", "onnet", "uncon", "sect", "written", "estim", "ambig", "unkn", "source L/m", "index m", "index drop", "limit", "verdict", "worst drop")
    lines.append(head)
    lines.append("-" * len(head))
    for gas, g in result["gases"].items():
        net = nets[gas]
        read = len({h for grp in model["groups"] if not grp.get("repeat_of") for h in grp["unit_handles"].get(gas, [])})
        src = Counter(r["size_source"] for r in g["rows"])
        amb = sum(1 for r in g["rows"] if r["label_state"] in ("ambiguous", "conflict"))
        idx, worst = g.get("index_path"), g.get("worst_path")
        lines.append("%-5s %-11s %6d %6d %5d | %5d %7d %7d %5d %5d | %10s | %8s %10s %8s %-11s | %s" % (
            gas, g["status"], read, len(net["terminals"]), len(net["unconnected"]),
            len(g["rows"]), src.get("written", 0), src.get("estimated", 0), amb, src.get("unknown", 0),
            fmt(g["source_flow_lpm"], 1),
            fmt(idx["length_m"], 0) if idx else "-", fmt(idx["total"], 3) if idx else "-",
            ("%s %s" % (g["limit"], g["unit"])) if g["limit"] is not None else "-",
            "-" if not idx else idx["verdict"],
            (fmt(worst["total"], 3) if worst else "-")))
    lines.append("columns: units = units the reader counts for the gas; onnet = connected to the source through drawn pipe; uncon = units of the gas's groups")
    lines.append("not on the network (listed with reasons; no flow moved elsewhere); ambig = sections whose only size text is ambiguous or in conflict")
    lines.append("(also counted under estim or unkn); index = longest design path; verdict only where every part was read and nothing of the gas is excluded.")
    lines.append("")
    for gas, g in result["gases"].items():
        extra = []
        if g.get("comparison"):
            k = Counter(c["kind"] for c in g["comparison"])
            extra.append("written vs computed: %d smaller, %d larger" % (k.get("written_smaller", 0), k.get("written_larger", 0)))
        if g.get("sizing_failures"):
            extra.append("sizing failures: %d" % len(g["sizing_failures"]))
        if g.get("not_in_sections"):
            extra.append("pipe in no section: %.1f m" % g["not_in_sections"]["length_m"])
        iso = nets[gas]["isolated"]
        extra.append("pipe not connected to the source: %d piece(s), %.1f m" % (len(iso), sum(i["length_m"] for i in iso)))
        lb = Counter(x["state"] for x in nets[gas]["labels"])
        extra.append("size labels: %d read, %d ambiguous, %d near no pipe" % (lb.get("read", 0), lb.get("ambiguous", 0), lb.get("unassigned", 0)))
        if g.get("source_candidates") and g["status"] == "no_source":
            extra.append("source candidates: %d" % len(g["source_candidates"]))
        if g.get("blocked_by"):
            extra.append("blocked by %s" % ", ".join(g["blocked_by"]))
        if g.get("computed_state") == "lower_bound":
            extra.append("computed diameters are lower bounds (unknown flows)")
        lines.append("%-5s %s" % (gas, " | ".join(extra)))
    lines.append("")
    lines.append("EXCLUDED (%d items):" % len(result["excluded"]))
    lines.extend("  - %s %s: %d unit(s), %.1f m: %s" % (x["kind"], x.get("gas") or "-", x["units"], x["metres"], x["reason"]) for x in result["excluded"])
    acc = Counter((a["state"]) for a in model["symbol_accounting"])
    lines.append("terminal symbols accounted: %s" % dict(sorted(acc.items())))
    lines.append("unknown blocks at pipe ends: %s" % ("; ".join("%s (%d ends)" % (u["name"], u["pipe_ends"]) for u in model["unknown_symbols"]) or "none"))
    lines.append("gap repairs: %s, largest gap %.3f m" % (model["repairs"], model["repair_max_gap_m"]))
    lines.append("ISSUES raised by the reader (%d):" % len(model["issues"]))
    lines.extend("  - " + i for i in model["issues"])
    if model["layer_questions"]:
        lines.append("LAYER QUESTIONS: %s" % ", ".join(q["layer"] for q in model["layer_questions"]))
    notes = [r for gas in nets for r in nets[gas]["review"]]
    lines.append("NETWORK notes per gas (%d):" % len(notes))
    lines.extend("  - " + r for r in notes)
    lines.append("CALCULATION issues (%d):" % len(result["issues"]))
    lines.extend("  - " + i for i in result["issues"])
    lines.append("GROUP notes (%d):" % len(model["group_review"]))
    lines.extend("  - " + r for r in model["group_review"])
    lines.append("(run in %.0f s)" % (time.time() - t0))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--case", action="append", required=True, help="LABEL,DRAWING_DXF,UNIT_M")
    ap.add_argument("--out", required=True)
    ap.add_argument("--learned", help="learned-symbols file (default: the bundle's, empty)")
    args = ap.parse_args(argv)
    api.use_engine()
    lines = ["Takeoff reader + calculation on real drawings, ROUND 2: one run each, nothing tuned to these numbers.",
             "Layer table: every proposal of high or medium confidence accepted as it stands (stand-in for the engineer's confirmation).",
             "Learned symbols: %s." % (args.learned or "the bundle's file, EMPTY (no drawing-specific block names)")]
    for case in args.case:
        label, dxf, unit = case.split(",")
        report(label, dxf, float(unit), lines, args.learned)
    Path(args.out).write_text("\n".join(lines) + "\n", encoding="utf8")
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
