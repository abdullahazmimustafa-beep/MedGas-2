#!/bin/bash
# Run on the Mac (double-click). Builds MedGas 2 <version> from the application stage already on this Mac
# (MedGas2-mac-arm64-stage.tar.gz: Electron + Python + libraries, unchanged) and the small update pack beside this file
# (medgas-app-pack.tar.gz: application code, icon, helper packages). Signs ad hoc and writes the DMG beside this file.
cd "$(dirname "$0")" || exit 1
STAGE_TGZ="MedGas2-mac-arm64-stage.tar.gz"; PACK="medgas-app-pack.tar.gz"
stop() { echo "$1"; read -r -p "Press Return to close."; exit 1; }
# First build: no MedGas 2 stage yet, so start from the first application's stage (same Electron, Python and libraries)
# and give it MedGas 2's name and identifier below. The first application's files are only read, never changed.
FIRST_STAGE="../MedGas-Desktop/MedGas-mac-arm64-stage.tar.gz"
[ -f "$STAGE_TGZ" ] || { [ -f "$FIRST_STAGE" ] && STAGE_TGZ="$FIRST_STAGE"; }
[ -f "$STAGE_TGZ" ] || stop "Missing MedGas2-mac-arm64-stage.tar.gz beside this script (or $FIRST_STAGE)."
[ -f "$PACK" ] || stop "Missing $PACK beside this script."
WORK="$HOME/Library/Caches/MedGas2Build"
rm -rf "$WORK"; mkdir -p "$WORK/dmg" "$WORK/pack" || stop "Cannot create the work folder."
echo "1/5 Unpacking…"
tar xzf "$STAGE_TGZ" -C "$WORK/dmg" || stop "Unpack failed."
tar xzf "$PACK" -C "$WORK/pack" || stop "Update pack could not be unpacked."
APP="$WORK/dmg/MedGas 2.app"; R="$APP/Contents/Resources"
PB=/usr/libexec/PlistBuddy; PL="$APP/Contents/Info.plist"
if [ ! -d "$APP" ] && [ -d "$WORK/dmg/MedGas.app" ]; then     # the first application's stage: rename to MedGas 2
  mv "$WORK/dmg/MedGas.app" "$APP" || stop "Rename failed."
  mv "$APP/Contents/MacOS/MedGas" "$APP/Contents/MacOS/MedGas 2" || stop "Rename of the executable failed."
  for k in CFBundleName CFBundleDisplayName CFBundleExecutable; do plutil -replace "$k" -string "MedGas 2" "$PL" || stop "Info.plist edit failed."; done
  plutil -replace CFBundleIdentifier -string "iq.medgas.two" "$PL" || stop "Info.plist edit failed."
fi
[ "$($PB -c "Print :CFBundleIdentifier" "$PL")" = "iq.medgas.two" ] || stop "The application identifier is not MedGas 2's: stopping so the first application is never replaced."
echo "2/5 Updating the application code, icon and packages…"
rm -rf "$R/app"; cp -R "$WORK/pack/app" "$R/app" || stop "Copy failed."
mkdir -p "$R/bundles"; cp "$WORK/pack/bundles/"*.zip "$R/bundles/" || stop "Package copy failed."
cp "$WORK/pack/medgas.icns" "$R/medgas.icns"
VERSION=$(sed -n 's/.*"version": *"\([^"]*\)".*/\1/p' "$R/app/package.json")
$PB -c "Set :CFBundleShortVersionString $VERSION" "$PL"; $PB -c "Set :CFBundleVersion $VERSION" "$PL"
$PB -c "Set :CFBundleIconFile medgas.icns" "$PL" 2>/dev/null || $PB -c "Add :CFBundleIconFile string medgas.icns" "$PL"
xattr -cr "$APP" 2>/dev/null; touch "$APP"
echo "3/5 Signing (ad hoc)…"
find "$R/python" -type f \( -name "*.so" -o -name "*.dylib" -o -path "*/bin/python3*" \) -exec codesign --force --sign - {} \; >/dev/null 2>&1
if codesign --force --deep --sign - "$APP" 2> "$WORK/codesign.log"; then echo "   signed."; else echo "   WARNING: signing reported a problem:"; cat "$WORK/codesign.log"; fi
echo "4/5 Start-up test of the embedded Python and the three packages…"
"$R/python/bin/python3" -B -c "import ezdxf, shapely, networkx, numpy, scipy, openpyxl, anthropic; print('   libraries OK')" || echo "   WARNING: a library failed to load. Send this window's text to the developer."
[ -f "$WORK/pack/check_pack.py" ] || stop "The update pack has no check_pack.py: make it with app/build/make-pack.sh."
"$R/python/bin/python3" -B "$WORK/pack/check_pack.py" "$R/app" --bundles "$R/bundles" --feed "$WORK/pack/updates.json" || stop "The application is incomplete (files listed above): not building."
ls "$R/bundles" | sed 's/^/   package: /'
echo "5/5 Building the DMG…"
ln -s /Applications "$WORK/dmg/Applications"
DMG="MedGas2-$VERSION-mac-arm64.dmg"; rm -f "$DMG"
if hdiutil create -volname "MedGas 2" -srcfolder "$WORK/dmg" -ov -format UDZO "$DMG" >/dev/null; then
  echo; echo "DONE: $(pwd)/$DMG"; echo "Quit MedGas 2 if it is open, open the DMG, drag MedGas 2 to Applications and choose Replace."; open "$DMG"
else echo "DMG creation failed."; fi
rm -rf "$WORK/pack"
rm -f "$WORK/dmg/Applications"; (cd "$WORK/dmg" && tar czf "$OLDPWD/MedGas2-mac-arm64-stage.tar.gz" "MedGas 2.app") && echo "Saved MedGas2-mac-arm64-stage.tar.gz for the next build."
read -r -p "Press Return to close."
