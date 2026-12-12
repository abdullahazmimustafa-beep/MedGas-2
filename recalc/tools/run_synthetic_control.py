"""Exercise the unchanged finished-run tests on a fresh synthetic equipment drawing.

From a checkout with engine/requirements.txt installed, run
    python recalc/tools/run_synthetic_control.py [--output NEW_DIRECTORY]

Omit --output to use temporary storage. A retained directory includes the input,
the complete engine run, the exported edit file and the pytest XML report.
Results measure edit handling on this fixture only, without clinical approval.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from xml.etree import ElementTree

RECALC = Path(__file__).resolve().parents[1]
ENGINE = RECALC.parent / "engine"


def make_drawing(work: Path) -> tuple[Path, dict]:
    import ezdxf
    from acceptance_6c.gen_drawings import Frame, Spec, build

    spec = Spec(
        "wards", Frame(), gas_layers={g: g for g in ("O2", "MA4", "VAC")},
        rooms_per_side=20, beds_per_room=2, zone_rooms=4, room_names=("WARD",),
        room_w=6.4, corridor_w=2.8, annex_w=8, annex_h=20, annex_texts=("LOBBY",),
    )
    template = work / "layout.dxf"
    truth = build(spec, template)
    doc = ezdxf.readfile(template)
    # The generator draws a symmetric point symbol. Give each bed-head unit
    # a 1.6 m x 0.5 m casing so the router can identify its long axis.
    block = doc.blocks.get(spec.bed_block)
    block.add_lwpolyline([(-.8, -.25), (.8, -.25), (.8, .25), (-.8, .25)], close=True)
    # A closed leaf spans the generator's 1 m opening into the east lobby.
    frame = spec.frame
    east = spec.rooms_per_side * spec.room_w
    doc.layers.add("A-DOOR")
    doc.modelspace().add_line(frame.pt(east, -.5), frame.pt(east, .5), dxfattribs={"layer": "A-DOOR"})
    drawing = work / "wards.dxf"
    doc.saveas(drawing)
    return drawing, truth


def prepare(work: Path) -> tuple[Path, Path]:
    from medgas_architect.api import run_job
    from medgas_recalc import VERSION
    from medgas_recalc.api import export_edit

    original_path = list(sys.path)
    try:
        sys.path.insert(0, str(ENGINE / "tests"))
        drawing, truth = make_drawing(work)
    finally:
        sys.path[:] = original_path
    run = work / "run"
    result = run_job(drawing, run, unit="m", mode="equipment", hospital_beds=truth["beds"], agent="none")
    if result["status"] != "done" or result["mode"] != "equipment":
        raise RuntimeError(result["message"])
    plan = json.loads((run / "plan.json").read_text(encoding="utf-8"))
    counts = export_edit(run, drawing, work / "edit.dxf")
    if (len(plan["zones"]) != truth["zones"] or counts["route_lines"] <= 150
            or counts["todo"] or counts["outlets"] != truth["beds"]
            or result["outlets"]["routed"] != truth["beds"]):
        raise RuntimeError(f"Incomplete synthetic fixture: {len(plan['zones'])} zones, {counts}")
    print(f"Synthetic control, {result['package']} and {VERSION}, {truth['zones']} zones", flush=True)
    print("network.json SHA-256", hashlib.sha256((run / "network.json").read_bytes()).hexdigest(), flush=True)
    for item in result["for_engineer"]:
        print("Engineering review:", item.get("note") or item["id"], flush=True)

    return run, drawing


def exercise(work: Path) -> int:
    run, drawing = prepare(work)
    env = dict(os.environ, MEDGAS_BUNDLE=str(ENGINE), MEDGAS_RUN=str(run), MEDGAS_ARCH=str(drawing))
    report = work / "tests.xml"
    status = subprocess.run([
        sys.executable, "-m", "pytest", "-q", "-rs", "-p", "no:cacheprovider",
        f"--junitxml={report}", str(RECALC / "tests" / "test_real_run.py"),
    ], env=env, cwd=RECALC).returncode
    if status:
        return status
    cases = ElementTree.parse(report).findall(".//testcase")
    if len(cases) < 31 or any(case.find("skipped") is not None for case in cases):
        raise RuntimeError("The complete finished-run suite must execute without skips.")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="Keep all files in this new directory.")
    args = parser.parse_args()
    sys.path[:0] = [str(ENGINE), str(RECALC), str(ENGINE / "tests")]
    if args.output:
        work = args.output.resolve()
        work.mkdir(parents=True, exist_ok=False)
        return exercise(work)
    with tempfile.TemporaryDirectory(prefix="medgas-control-") as directory:
        return exercise(Path(directory))


if __name__ == "__main__":
    sys.exit(main())
