"""Draft route of a drawing from its live reading (no engineer answers): used only to count the rooms a pipe crosses."""
import sys, time, json
from pathlib import Path
W = Path(__file__).resolve().parent / "work"
sys.path.insert(0, str(next((W / "engine").glob("medgas-architect-*"))))
from medgas_architect.pipeline import run
for name in sys.argv[1:]:
    t = time.time()
    try:
        r = run(str(W / f"{name}.dxf"), str(W / name / "route"), resume_from="plan", maps=False)
        print(name, "done" if "stopped" not in r else r["stopped"], round(time.time() - t), "s", flush=True)
    except Exception as ex:
        print(name, "FAILED", type(ex).__name__, str(ex)[:300], round(time.time() - t), "s", flush=True)
