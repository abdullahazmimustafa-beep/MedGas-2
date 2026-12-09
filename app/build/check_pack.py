"""Check that an assembled application folder holds every file the application loads (final review I3).

    python3 check_pack.py <app_dir> [--bundles <bundles_dir> --feed <updates.json>]

Lists, from the application's own sources (nothing is hard-coded per release):
  - main.js and every relative module it requires, followed through the required modules;
  - every file main.js opens beside itself (path.join(__dirname, '<literal>', ...));
  - every script and style sheet renderer/index.html loads;
  - every runner script main.js starts (path.join(runnerDir(), '<name>.py') or a '<name>.py' literal passed to a runner
    call) and every local module the runner scripts import (an import that is neither the standard library, nor an
    installed package, nor an engine package, must be a file in runner/);
  - with --bundles and --feed: every bundle file the update feed names, with its sha256.
Prints one line per missing file and exits 1 when anything is missing; prints "pack complete" and exits 0 otherwise.
Standard library only, so it runs with the Linux build Python and with the Mac app's embedded Python.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import re
import sys
from pathlib import Path

REQUIRE = re.compile(r"""require\(\s*['"](\.{1,2}/[^'"]+)['"]\s*\)""")
DIRNAME_JOIN = re.compile(r"""path\.join\(\s*__dirname\s*((?:,\s*['"][^'"]+['"]\s*)+)\)""")
RUNNER_PY = re.compile(r"""(?:runPython\(\s*|runnerDir\(\)\s*,\s*)['"]([A-Za-z_][A-Za-z0-9_]*\.py)['"]""")
HTML_SRC = re.compile(r"""<(?:script|link)\b[^>]*?(?:src|href)\s*=\s*['"]([^'"#?]+)['"]""", re.I)
PY_IMPORT = re.compile(r"^\s*(?:import\s+([A-Za-z_][A-Za-z0-9_]*)|from\s+([A-Za-z_][A-Za-z0-9_]*)\s+import)", re.M)
ENGINE_PACKAGES = ("medgas_architect", "medgas_recalc", "medgas_repair", "medgas")


def _resolve_js(base: Path, spec: str):
    p = (base / spec).resolve()
    for cand in (p, p.with_suffix(p.suffix + ".js") if p.suffix != ".js" else p, p / "index.js"):
        if cand.is_file():
            return cand
    return None


def _rel(app: Path, p: Path) -> str:
    try:
        return p.resolve().relative_to(app.resolve()).as_posix()
    except ValueError:
        return str(p)


def check_app(app: Path):
    app = Path(app)
    missing, seen = [], set()
    pkg = app / "package.json"
    if not pkg.is_file():
        return ["package.json"]
    main = app / (json.loads(pkg.read_text(encoding="utf-8")).get("main") or "main.js")
    todo = [main]
    while todo:
        f = todo.pop()
        if f in seen:
            continue
        seen.add(f)
        if not f.is_file():
            missing.append(_rel(app, f))
            continue
        if f.suffix != ".js":
            continue
        for spec in REQUIRE.findall(f.read_text(encoding="utf-8")):
            r = _resolve_js(f.parent, spec)
            todo.append(r if r else (f.parent / (spec if Path(spec).suffix else spec + ".js")))
    src = main.read_text(encoding="utf-8") if main.is_file() else ""
    for parts in DIRNAME_JOIN.findall(src):
        rel = Path(*re.findall(r"""['"]([^'"]+)['"]""", parts))
        if not (app / rel).exists():
            missing.append(rel.as_posix())
    runner = app / "runner"
    for name in sorted(set(RUNNER_PY.findall(src))):
        if not (runner / name).is_file():
            missing.append(f"runner/{name}")
    html = app / "renderer" / "index.html"
    if html.is_file():
        for s in HTML_SRC.findall(html.read_text(encoding="utf-8")):
            if "://" not in s and not (html.parent / s).exists():
                missing.append(f"renderer/{s}")
    else:
        missing.append("renderer/index.html")
    std = set(getattr(sys, "stdlib_module_names", ())) | set(sys.builtin_module_names)
    for py in sorted(runner.glob("*.py")) if runner.is_dir() else []:
        for a, b in PY_IMPORT.findall(py.read_text(encoding="utf-8")):
            mod = a or b
            if mod in std or mod == "__future__" or mod.startswith(ENGINE_PACKAGES) or (runner / f"{mod}.py").is_file():
                continue
            if importlib.util.find_spec(mod) is None:
                missing.append(f"runner/{mod}.py (imported by runner/{py.name})")
    return sorted(dict.fromkeys(missing))


def check_bundles(bundles: Path, feed: Path):
    missing = []
    doc = json.loads(Path(feed).read_text(encoding="utf-8"))
    for b in (doc.get("bundles") or []) + (doc.get("more_bundles") or []):
        p = Path(bundles) / Path(b["file"]).name
        if not p.is_file():
            missing.append(f"bundles/{p.name}")
        elif b.get("sha256") and hashlib.sha256(p.read_bytes()).hexdigest() != b["sha256"]:
            missing.append(f"bundles/{p.name} (sha256 differs from the feed)")
    return missing


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("app_dir")
    ap.add_argument("--bundles")
    ap.add_argument("--feed")
    a = ap.parse_args(argv)
    missing = check_app(Path(a.app_dir))
    if a.bundles or a.feed:
        if not (a.bundles and a.feed):
            ap.error("--bundles and --feed go together")
        missing += check_bundles(Path(a.bundles), Path(a.feed))
    for m in missing:
        print(f"MISSING {m}")
    if missing:
        print(f"pack incomplete: {len(missing)} file(s) missing")
        return 1
    print("pack complete")
    return 0


if __name__ == "__main__":
    sys.exit(main())
