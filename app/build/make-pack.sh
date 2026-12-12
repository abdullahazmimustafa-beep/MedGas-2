#!/bin/bash
# Make the update pack the Mac build uses (update-mac.command): medgas-app-pack.tar.gz with
#   app/            the application code (main.js, preload.js, package.json, lib, renderer, runner, templates, docs)
#   bundles/        every bundle the update feed (updates.json) names
#   medgas.icns     the icon
#   updates.json    the feed, and check_pack.py, which the Mac build runs again on the assembled app
#   make-pack.sh <repo_dir> <out_dir>
# The pack is checked before it is written (final review I3): a missing module, template or bundle stops here.
set -euo pipefail
REPO=$(cd "$1" && pwd); OUT=$2
PY=${PYTHON:-python3}
mkdir -p "$OUT"; OUT=$(cd "$OUT" && pwd)
W=$(mktemp -d)
TEMP_PACK=$(mktemp "$OUT/.medgas-pack.XXXXXXXX")
trap 'rm -rf "$W"; rm -f "$TEMP_PACK"' EXIT
mkdir -p "$W/app" "$W/bundles"
A="$REPO/app"
cp -R "$A/package.json" "$A/main.js" "$A/preload.js" "$A/lib" "$A/renderer" "$A/runner" "$A/templates" "$A/docs" "$W/app/"
find "$W/app" -name '__pycache__' -prune -exec rm -rf {} +
rm -rf "$W/app/runner/tests"
"$PY" - "$REPO/updates.json" "$REPO" "$W/bundles" <<'PY'
import json, shutil, sys
from pathlib import Path
feed, repo, dst = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
doc = json.loads(feed.read_text(encoding="utf-8"))
for b in doc.get("bundles", []) + doc.get("more_bundles", []):
    src = repo / b["file"]
    if src.is_file():
        shutil.copy2(src, dst / src.name)
PY
cp "$REPO/updates.json" "$A/build/check_pack.py" "$W/"
cp "$A/build/icon/medgas.icns" "$W/medgas.icns"
"$PY" -B "$W/check_pack.py" "$W/app" --bundles "$W/bundles" --feed "$W/updates.json"
tar czf "$TEMP_PACK" -C "$W" app bundles medgas.icns updates.json check_pack.py
gzip -t "$TEMP_PACK"
tar tzf "$TEMP_PACK" | grep -E '^app/(lib/answers.js|lib/chain.js|renderer/questions.js|runner/questions_job.py|templates/MedGas-Block-Template.dxf)$|^bundles/medgas-(architect-v4.1|recalc-0.3).zip$'
mv -f "$TEMP_PACK" "$OUT/medgas-app-pack.tar.gz"
echo "pack written: $OUT/medgas-app-pack.tar.gz"
