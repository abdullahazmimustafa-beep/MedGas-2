"""Evidence for the candidate-layer thresholds: where the line ends of every layer stand (gas symbols or not).

    python3 experiments/takeoff/measure_layers.py --case LABEL,DRAWING_DXF,UNIT_M [--case ...] [--learned FILE] [--out REPORT.txt]

For each drawing: every layer whose name gives a gas (the "gas layers") and every other layer with at least one line
end at a gas symbol, with ends, ends at symbols and their share. Paths are arguments; nothing is stored here.
"""
import argparse
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "takeoff"))

from medgas_takeoff import config as C, reader  # noqa: E402


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--case", action="append", required=True)
    ap.add_argument("--learned")
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    lines = ["Candidate-layer evidence (thresholds: ends >= %d, share >= %.2f, length >= %g m); learned symbols: %s"
             % (C.CANDIDATE_MIN_ENDS, C.CANDIDATE_MIN_END_SHARE, C.CANDIDATE_MIN_M, a.learned or "bundle (empty)")]
    gas_share, other_share = [], []
    for case in a.case:
        label, dxf, unit = case.split(",")
        props = reader.propose_layers(dxf, float(unit), learned=a.learned)
        lines.append("== %s" % label)
        for k, p in sorted(props.items(), key=lambda kv: (not kv[1]["from_name"], -kv[1]["end_share"], kv[0])):
            t = p["touch"]
            at = t["units"] + t["plant"] + t["risers"] + t["boxes"]
            if not p["from_name"] and at == 0:
                continue
            (gas_share if p["from_name"] else other_share).append((p["end_share"], at, label, k))
            lines.append("  %-5s %-28s ends %5d at symbols %4d share %.3f (units %d plant %d risers %d boxes %d) length %.1f m -> %s"
                         % ("GAS" if p["from_name"] else "other", k[:28], t["ends"], at, p["end_share"], t["units"], t["plant"], t["risers"], t["boxes"],
                            p["length_m"], "candidate" if p["candidate"] else "-"))
    lines.append("gas layers (by name): n=%d, share min %.3f, at-symbol ends min %d" % (len(gas_share), min(x[0] for x in gas_share), min(x[1] for x in gas_share)))
    passing = [x for x in gas_share if x[0] >= C.CANDIDATE_MIN_END_SHARE and x[1] >= C.CANDIDATE_MIN_ENDS]
    lines.append("gas layers that would be candidates by touch alone (if renamed): %d of %d; failing: %s"
                 % (len(passing), len(gas_share), [x for x in gas_share if x not in passing]))
    lines.append("other layers with ends at symbols: n=%d; would be candidates: %s" % (len(other_share), [x for x in other_share if x[0] >= C.CANDIDATE_MIN_END_SHARE and x[1] >= C.CANDIDATE_MIN_ENDS]))
    text = "\n".join(lines) + "\n"
    if a.out:
        Path(a.out).write_text(text, encoding="utf8")
    print(text)


if __name__ == "__main__":
    main()
