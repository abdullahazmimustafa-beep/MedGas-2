"""Bundle manager: install, list, export and remove engine bundles.

A bundle is a pure-Python engine package (for example MedGas-Architect-v3.1.zip). Bundles are installed side by side
under <bundles>/<name>/<version>/ and are never overwritten, so the engineer can pick any installed version.

    python bundle.py install <zip> <bundles_dir>
    python bundle.py list <bundles_dir>
    python bundle.py export <bundles_dir> <name> <version> <dest_zip>

Every command prints one JSON object on stdout: {"ok": true, ...} or {"ok": false, "error": "..."}.
"""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
import sys
import time
import zipfile
from pathlib import Path

# What a runtime bundle keeps from a release ZIP (outputs, experiments, reports and tests stay out).
KEEP_DIRS = ("medgas_architect/", "medgas_recalc/", "medgas_repair/", "medgas_takeoff/", "rules/", "docs/")
KEEP_FILES = ("VERSION", "README.md", "CHANGELOG.md", "AGENT_CONTRACT.md", "requirements.txt", "bundle.json")
KNOWN = {"medgas_architect": ("medgas-architect", "medgas_architect.api"),
         "medgas_recalc": ("medgas-recalc", "medgas_recalc.api"),
         "medgas_repair": ("medgas-repair", "medgas_repair.api"),
         "medgas_takeoff": ("medgas-takeoff", "medgas_takeoff.api")}
TEST_ONLY = {"pytest", "hypothesis"}


def sha256_file(path, chunk=1 << 20):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            b = f.read(chunk)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def _find_root(names):
    """(prefix inside the zip, package directory name) of the engine package: the folder holding <pkg>/api.py."""
    for pkg in KNOWN:
        hits = sorted((n for n in names if n.endswith(f"{pkg}/api.py")), key=len)
        if hits:
            return hits[0][: -len(f"{pkg}/api.py")], pkg
    return None, None


def _safe(rel):
    parts = Path(rel).parts
    return rel and not rel.startswith(("/", "\\")) and ".." not in parts and ":" not in rel


def missing_requirements(req_text):
    """Pinned production requirements of the bundle that this application's Python does not provide."""
    from importlib import metadata
    out = []
    for line in req_text.splitlines():
        line = line.split("#", 1)[0].strip()
        m = re.match(r"^([A-Za-z0-9_.\-]+)\s*(?:==\s*([^\s;]+))?", line)
        if not m or m.group(1).lower() in TEST_ONLY:
            continue
        try:
            metadata.version(m.group(1))
        except metadata.PackageNotFoundError:
            out.append(m.group(1))
    return out


def install(zip_path, bundles_dir):
    zip_path, bundles_dir = Path(zip_path), Path(bundles_dir)
    if not zip_path.is_file() or not zipfile.is_zipfile(zip_path):
        return {"ok": False, "error": "the file is not a ZIP archive"}
    digest = sha256_file(zip_path)
    with zipfile.ZipFile(zip_path) as z:
        names = z.namelist()
        prefix, pkg = _find_root(names)
        if pkg is None:
            return {"ok": False, "error": "no package found in the ZIP (expected medgas_architect/api.py, medgas_repair/api.py, medgas_recalc/api.py or medgas_takeoff/api.py)"}
        name, entry = KNOWN[pkg]
        try:
            version = z.read(prefix + "VERSION").decode("utf-8").strip()
        except KeyError:
            return {"ok": False, "error": "the ZIP has no VERSION file beside the package"}
        if not re.fullmatch(r"[0-9A-Za-z][0-9A-Za-z.\-]{0,30}", version):
            return {"ok": False, "error": f"unusable version text {version!r}"}
        target = bundles_dir / name / version
        if target.exists():
            old = json.loads((target / "bundle.json").read_text(encoding="utf-8")) if (target / "bundle.json").exists() else {}
            if old.get("sha256") == digest:
                return {"ok": True, "already": True, "bundle": old}
            return {"ok": False, "error": f"{name} {version} is already installed from a different file; a changed package needs a new version number"}
        try:
            req = z.read(prefix + "requirements.txt").decode("utf-8")
        except KeyError:
            req = ""
        miss = missing_requirements(req)
        if miss:
            return {"ok": False, "error": "this bundle needs libraries the application does not carry: " + ", ".join(miss) + ". Update the application first."}
        tmp = bundles_dir / name / (version + ".installing")
        shutil.rmtree(tmp, ignore_errors=True)
        tmp.mkdir(parents=True)
        for n in names:
            if not n.startswith(prefix) or n.endswith("/"):
                continue
            rel = n[len(prefix):]
            if not _safe(rel) or "__pycache__" in rel:
                continue
            if not (rel.startswith(KEEP_DIRS) or rel in KEEP_FILES):
                continue
            dst = tmp / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            with z.open(n) as src, open(dst, "wb") as out:
                shutil.copyfileobj(src, out)
    rules = tmp / "rules" / "engineer-rules.json"
    info = {"name": name, "version": version, "package": pkg, "entry": entry, "sha256": digest,
            "rules_sha256": sha256_file(rules) if rules.exists() else None,
            "source_file": zip_path.name, "installed_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    # smoke test in a fresh interpreter: the package and everything it imports must load from this folder
    code = f"import sys; sys.path.insert(0, {str(tmp)!r}); import importlib; importlib.import_module({entry!r}); importlib.import_module({pkg!r} + '.pipeline') if {pkg!r} == 'medgas_architect' else None; print('SMOKE-OK')"
    p = subprocess.run([sys.executable, "-B", "-c", code], capture_output=True, text=True, timeout=300)
    if "SMOKE-OK" not in p.stdout:
        shutil.rmtree(tmp, ignore_errors=True)
        return {"ok": False, "error": "the bundle failed its start-up test and was not installed: " + (p.stderr.strip().splitlines() or ["no output"])[-1]}
    (tmp / "bundle.json").write_text(json.dumps(info, indent=1), encoding="utf-8")
    tmp.rename(target)
    return {"ok": True, "bundle": info}


def listing(bundles_dir):
    out = []
    for f in sorted(Path(bundles_dir).glob("*/*/bundle.json")):
        try:
            info = json.loads(f.read_text(encoding="utf-8"))
            info["dir"] = str(f.parent)
            out.append(info)
        except (OSError, ValueError):
            continue
    key = lambda b: [int(x) if x.isdigit() else x for x in re.split(r"[.\-]", b["version"])]
    out.sort(key=lambda b: (b["name"], key(b)))
    return {"ok": True, "bundles": out}


def export(bundles_dir, name, version, dest):
    src = Path(bundles_dir) / name / version
    if not (src / "bundle.json").exists():
        return {"ok": False, "error": f"{name} {version} is not installed"}
    top = f"{name}-v{version}"
    with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(src.rglob("*")):
            if f.is_file() and "__pycache__" not in f.parts and f.name != "bundle.json":
                z.write(f, f"{top}/{f.relative_to(src).as_posix()}")
    return {"ok": True, "file": str(dest), "sha256": sha256_file(dest)}


def main(argv):
    try:
        cmd = argv[1]
        if cmd == "install":
            res = install(argv[2], argv[3])
        elif cmd == "list":
            res = listing(argv[2])
        elif cmd == "export":
            res = export(argv[2], argv[3], argv[4], argv[5])
        else:
            res = {"ok": False, "error": f"unknown command {cmd!r}"}
    except Exception as ex:                                   # one JSON line whatever happens
        res = {"ok": False, "error": f"{type(ex).__name__}: {ex}"}
    sys.stdout.write(json.dumps(res, ensure_ascii=False) + "\n")
    return 0 if res.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
