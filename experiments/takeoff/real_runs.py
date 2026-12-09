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


def fmt(v, nd=2):
    return "unknown" if v is None else ("%.*f" % (nd, v))


def report(label, dxf, unit, lines):
    t0 = time.time()
    lines.append("=" * 100)
    lines.append("%s   (unit %g m per drawing unit)" % (label, unit))
    try:
        model, nets = api.read_drawing(dxf, unit)
    except Exception as ex:
        lines.append("READ STOPPED: %s: %s" % (type(ex).__name__, ex))
        return
    result = api.calculate(model, nets)
    lines.append("sheets: %s" % "; ".join("%s floors=%s %.0fx%.0f m" % (sh["name"], sh["floors"], sh["size_m"][0], sh["size_m"][1]) for sh in model["sheets"]))
    lines.append("units read: %d | valve boxes: %d | groups: %d (department unknown: %d) | units tied to no box: %d | gap repairs: %s" % (
        len(model["units"]), sum(1 for r in model["symbols"] if r["kind"] == "box"), len(model["groups"]),
        sum(1 for g in model["groups"] if g["department"] is None), len(model["unassigned_units"]), model["repairs"]))
    lines.append("hospital beds for the main-line rules: %s (%s)" % (result["hospital_beds"]["value"], result["hospital_beds"]["basis"]))
    lines.append("")
    head = "%-5s %-11s %6s %6s %6s %5s | %5s %7s %7s %5s %5s | %10s | %8s %10s %8s %-7s | %s" % (
        "gas", "status", "units", "onnet", "riser", "uncon", "sect", "written", "estim", "ambig", "unkn", "source L/m", "index m", "index drop", "limit", "within", "worst drop")
    lines.append(head)
    lines.append("-" * len(head))
    for gas, g in result["gases"].items():
        net = nets[gas]
        read = len({h for grp in model["groups"] if not grp.get("repeat_of") for h in grp["unit_handles"].get(gas, [])})
        src = Counter(r["size_source"] for r in g["rows"])
        amb = sum(1 for r in g["rows"] if r["label_state"] == "ambiguous")
        idx, worst = g.get("index_path"), g.get("worst_path")
        lines.append("%-5s %-11s %6d %6d %6d %5d | %5d %7d %7d %5d %5d | %10s | %8s %10s %8s %-7s | %s" % (
            gas, g["status"], read, len(net["terminals"]), len(net["virtual"]), len(net["unconnected"]),
            len(g["rows"]), src.get("written", 0), src.get("estimated", 0), amb, src.get("unknown", 0),
            fmt(g["source_flow_lpm"], 1),
            fmt(idx["length_m"], 0) if idx else "-", fmt(idx["total"], 3) if idx else "-",
            ("%s %s" % (g["limit"], g["unit"])) if g["limit"] is not None else "-",
            "-" if not idx else "unknown" if idx["within_limit"] is None else "yes" if idx["within_limit"] else "NO",
            (fmt(worst["total"], 3) if worst else "-")))
    lines.append("columns: units = units the reader counts for the gas; onnet = connected to the source through drawn pipe; riser = not connected on the gas")
    lines.append("layer, flow entered at the riser of their floor (estimated); uncon = in no section; ambig = sections whose only label is ambiguous (they are")
    lines.append("also counted under estim or unkn); index = longest design path; drops in the unit of the limit; unknown is not zero.")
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
        if g.get("computed_state") == "lower_bound":
            extra.append("computed diameters are lower bounds (unknown flows)")
        lines.append("%-5s %s" % (gas, " | ".join(extra)))
    lines.append("")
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
    args = ap.parse_args(argv)
    api.use_engine()
    lines = ["Takeoff reader + calculation on real drawings: one run each, nothing tuned to these numbers."]
    for case in args.case:
        label, dxf, unit = case.split(",")
        report(label, dxf, float(unit), lines)
    Path(args.out).write_text("\n".join(lines) + "\n", encoding="utf8")
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
