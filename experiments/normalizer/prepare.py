"""Read synthetic DXFs locally. No key lookup, API access or routing."""
import argparse
import hashlib
import json
from pathlib import Path
from medgas_architect.understand.engine import understand


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def prepare(root):
    for case in json.loads((root/"cases.json").read_text(encoding="utf-8")):
        src = root/case["file"]
        if src.resolve().parent != root.resolve() or src.suffix.lower() != ".dxf":
            raise ValueError("Expected an input DXF in the trial directory")
        out = root/src.stem
        out.mkdir(exist_ok=False)
        identity = digest(src)
        understand(src, out, unit=case["unit"],
                   project={"door_swings":True,"drawn_pipes_out":True}, maps=False)
        if identity != digest(src):
            raise ValueError("Drawing changed during extraction")
        (out/"qa.json").write_text(json.dumps({"input_sha256": identity}), encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    prepare(parser.parse_args().root)

