"""record_installer.py: the Windows build records its installer in updates.json and changes nothing else."""
import json
import subprocess
import sys
from pathlib import Path

TOOL = Path(__file__).resolve().parents[2] / "build" / "windows" / "record_installer.py"


def test_records_the_windows_installer_and_keeps_the_rest(tmp_path):
    feed = {"format": "medgas-updates/1", "app": {"latest": "0.3.8", "notes": "عربي", "installers": {"darwin-arm64": {"tag": "x"}}},
            "bundles": [{"name": "medgas-architect", "version": "3.3"}]}
    f = tmp_path / "updates.json"
    f.write_text(json.dumps(feed, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    subprocess.run([sys.executable, str(TOOL), str(f), "0.3.8", "win-v0.3.8", "MedGas-Setup-0.3.8-win-x64.exe", "ab" * 32], check=True)
    out = json.loads(f.read_text(encoding="utf-8"))
    assert out["app"]["installers"]["win32-x64"] == {"version": "0.3.8", "tag": "win-v0.3.8", "asset": "MedGas-Setup-0.3.8-win-x64.exe", "sha256": "ab" * 32}
    assert out["app"]["installers"]["darwin-arm64"] == {"tag": "x"}
    assert out["bundles"] == feed["bundles"] and out["app"]["notes"] == "عربي" and out["app"]["latest"] == "0.3.8"
