"""Record a published Windows installer in updates.json (used by .github/workflows/windows.yml).

    python record_installer.py <updates.json> <version> <release tag> <asset name> <sha256>

Only app.installers["win32-x64"] changes. The application on Windows offers an installer only when its version is the
one in app.latest, so a feed whose latest is ahead of the Windows build never sends an older installer.
"""
import json
import sys
from pathlib import Path


def main(argv):
    path, version, tag, asset, sha = argv[1:6]
    f = Path(path)
    feed = json.loads(f.read_text(encoding="utf-8"))
    feed.setdefault("app", {}).setdefault("installers", {})["win32-x64"] = {"version": version, "tag": tag, "asset": asset, "sha256": sha.lower()}
    f.write_text(json.dumps(feed, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
