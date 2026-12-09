"""Build the release ZIP of MedGas-Recalc as a reproducible file.

Same input tree -> byte-identical zip: entries sorted by path, fixed timestamp (1980-01-01 00:00:00), fixed permissions,
fixed compression, no dependence on directory order. Layout as 0.2: one top folder MedGas-Recalc-<version>/ holding
README.md, VERSION, medgas_recalc/, tests/ and docs/. This tools/ folder and any cache are not part of the ZIP.

Usage: python3 build_bundle.py <recalc_src_dir> <out_zip>     (prints the sha256 of the zip)
"""
import hashlib
import sys
import zipfile
from pathlib import Path

FIXED_DATE = (1980, 1, 1, 0, 0, 0)
FILE_MODE = 0o100644 << 16
TOP_FILES = ("README.md", "VERSION")
TOP_DIRS = ("medgas_recalc", "tests", "docs")


def _files(src: Path):
    out = [Path(n) for n in TOP_FILES if (src / n).is_file()]
    for d in TOP_DIRS:
        for p in (src / d).rglob("*"):
            rel = p.relative_to(src)
            if p.is_file() and "__pycache__" not in rel.parts and ".pytest_cache" not in rel.parts and p.suffix != ".pyc":
                out.append(rel)
    return sorted(out, key=lambda r: r.as_posix())


def build_bundle(src, out_zip) -> str:
    """Zip the release files of `src` into `out_zip`; return the sha256 hex digest of the zip."""
    src, out_zip = Path(src), Path(out_zip)
    version = (src / "VERSION").read_text(encoding="utf-8").strip()
    top = f"MedGas-Recalc-{version}"
    out_zip.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out_zip, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for rel in _files(src):
            info = zipfile.ZipInfo(f"{top}/{rel.as_posix()}", FIXED_DATE)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = FILE_MODE
            info.create_system = 3
            z.writestr(info, (src / rel).read_bytes(), compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)
    return hashlib.sha256(out_zip.read_bytes()).hexdigest()


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit("usage: build_bundle.py <src> <out_zip>")
    print(build_bundle(Path(sys.argv[1]), Path(sys.argv[2])))
