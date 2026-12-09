#!/bin/bash
# Assemble MedGas 2.app for macOS arm64 from a Linux shell (no macOS tools needed here).
#   assemble-mac.sh <src_dir> <downloads_dir> <out_dir> <engine_release_zip> <linux_python>
# downloads_dir holds: e-mac.zip (Electron darwin-arm64), py-mac.tgz (python-build-standalone, aarch64-apple-darwin,
# install_only) and whl/ (macOS arm64 wheels of the bundle requirements + anthropic).
# Result: <out_dir>/MedGas2-mac-arm64-stage.tar.gz, to be signed and wrapped into a DMG on the Mac (build-mac.command).
set -euo pipefail
SRC=$1; DL=$2; OUT=$3; ENGINE_ZIP=$4; PYLINUX=$5
VERSION=$(sed -n 's/.*"version": *"\([^"]*\)".*/\1/p' "$SRC/package.json")
STAGE="$OUT/stage"
rm -rf "$STAGE"; mkdir -p "$STAGE"; cd "$STAGE"
unzip -q "$DL/e-mac.zip"
mv Electron.app "MedGas 2.app"
R="MedGas 2.app/Contents/Resources"
rm -f "$R/default_app.asar"
mkdir -p "$R/app" "$R/bundles"
cp -R "$SRC/package.json" "$SRC/main.js" "$SRC/preload.js" "$SRC/renderer" "$SRC/runner" "$SRC/lib" "$SRC/templates" "$SRC/docs" "$R/app/"
find "$R/app" -name '__pycache__' -prune -exec rm -rf {} +
rm -rf "$R/app/runner/tests"
"$PYLINUX" -B "$SRC/build/check_pack.py" "$R/app"     # final review I3: every file the app loads is in the copy

# Python runtime + libraries (macOS arm64 builds)
tar xzf "$DL/py-mac.tgz" -C "$R"
PYLIB="$R/python/lib/python3.13"
SP="$PYLIB/site-packages"
for w in "$DL"/whl/*.whl; do unzip -q -o "$w" -d "$SP"; done
for d in "$SP"/*.data; do                      # wheels that keep files under <name>.data/{purelib,platlib}
  [ -d "$d" ] || continue
  for sub in purelib platlib; do [ -d "$d/$sub" ] && cp -R "$d/$sub/." "$SP/"; done
  rm -rf "$d"
done
rm -rf "$PYLIB/test" "$PYLIB/idlelib" "$PYLIB/tkinter" "$PYLIB/turtledemo" "$PYLIB/ensurepip" "$R/python/lib"/tcl* "$R/python/lib"/tk* \
       "$R/python/lib"/libtcl* "$R/python/lib"/libtk* "$R/python/share" "$SP/pip" "$SP"/pip-*.dist-info
find "$R/python" -name '__pycache__' -prune -exec rm -rf {} +

# Engine bundle: the runtime part of the release ZIP (no outputs, experiments, reports, tests)
TMPB="$OUT/tmp-bundles"; rm -rf "$TMPB"; mkdir -p "$TMPB"
"$PYLINUX" -B "$SRC/runner/bundle.py" install "$ENGINE_ZIP" "$TMPB" > "$OUT/bundle-install.json"
NAME=$("$PYLINUX" -c "import json,sys; print(json.load(open(sys.argv[1]))['bundle']['name'])" "$OUT/bundle-install.json")
VER=$("$PYLINUX" -c "import json,sys; print(json.load(open(sys.argv[1]))['bundle']['version'])" "$OUT/bundle-install.json")
"$PYLINUX" -B "$SRC/runner/bundle.py" export "$TMPB" "$NAME" "$VER" "$STAGE/$R/bundles/$NAME-v$VER.zip" > "$OUT/bundle-export.json"
cp "$STAGE/$R/bundles/$NAME-v$VER.zip" "$OUT/"

# Identity
mv "MedGas 2.app/Contents/MacOS/Electron" "MedGas 2.app/Contents/MacOS/MedGas 2"
"$PYLINUX" - "$STAGE/MedGas 2.app/Contents/Info.plist" "$VERSION" <<'PY'
import plistlib, sys
p, version = sys.argv[1], sys.argv[2]
with open(p, "rb") as f:
    d = plistlib.load(f)
d.update(CFBundleName="MedGas 2", CFBundleDisplayName="MedGas 2", CFBundleExecutable="MedGas 2", CFBundleIdentifier="iq.medgas.two",
         CFBundleShortVersionString=version, CFBundleVersion=version)
d.pop("ElectronAsarIntegrity", None)
with open(p, "wb") as f:
    plistlib.dump(d, f)
PY
cd "$STAGE"
tar czf "$OUT/MedGas2-mac-arm64-stage.tar.gz" "MedGas 2.app"
du -sh "MedGas 2.app" "$OUT/MedGas2-mac-arm64-stage.tar.gz"
echo "ASSEMBLED $VERSION with $NAME $VER"
