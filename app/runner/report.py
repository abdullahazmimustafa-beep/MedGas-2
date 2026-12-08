"""Problem report: one ZIP the engineer sends to the developer himself. Nothing is uploaded.

    python report.py <info.json> <dest_zip>

info = {"run_dir", "drawing" (or null), "details": {...}}. The agent key is never part of the environment of this
process and is never written.
"""
from __future__ import annotations

import json
import platform
import sys
import zipfile
from pathlib import Path


def main(argv):
    info = json.loads(Path(argv[1]).read_text(encoding="utf-8"))
    dest = Path(argv[2])
    details = dict(info.get("details") or {})
    details["machine"] = {"system": platform.system(), "release": platform.release(), "machine": platform.machine(),
                          "python": platform.python_version()}
    try:
        n = 0
        with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("report-info.json", json.dumps(details, indent=1, ensure_ascii=False))
            run = Path(info["run_dir"]) if info.get("run_dir") else None
            if run and run.is_dir():
                for f in sorted(run.rglob("*")):
                    if f.is_file():
                        z.write(f, f"run/{f.relative_to(run).as_posix()}")
                        n += 1
            d = Path(info["drawing"]) if info.get("drawing") else None
            if d and d.is_file():
                z.write(d, f"input/{d.name}")
                n += 1
        res = {"ok": True, "file": str(dest), "files": n}
    except Exception as ex:
        res = {"ok": False, "error": f"{type(ex).__name__}: {ex}"}
    sys.stdout.write(json.dumps(res, ensure_ascii=False) + "\n")
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
