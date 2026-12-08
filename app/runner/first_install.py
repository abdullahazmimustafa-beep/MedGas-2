"""Install every package shipped with the application, once, at install time (Windows installer).

    python first_install.py <shipped_bundles_dir> <user_bundles_dir>

The application does the same at its first start (main.js firstRunBundles); doing it here, while the installer shows
its progress line, means the first start opens ready to work. A package already installed from the same file is left
as it is. A package that fails is reported and does not stop the others or the installer (exit code 0): the
application tries again at its start. The last line of stdout is the result JSON.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))


def main(argv):
    import bundle as B
    src, dst = Path(argv[1]), Path(argv[2])
    dst.mkdir(parents=True, exist_ok=True)
    out = []
    for z in sorted(p for p in src.iterdir() if p.suffix.lower() == ".zip"):
        try:
            r = B.install(str(z), str(dst))
        except Exception as ex:                    # a damaged file: reported, the others go on
            r = {"ok": False, "error": f"{type(ex).__name__}: {ex}"}
        out.append({"file": z.name, "ok": bool(r.get("ok")), "already": bool(r.get("already")), "error": r.get("error")})
    print(json.dumps({"ok": all(r["ok"] for r in out), "installed": out}))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
