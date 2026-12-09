#!/bin/bash
# Run on the Mac (double-click). Builds MedGas 2 <version> from the application stage already on this Mac
# (MedGas2-mac-arm64-stage.tar.gz: Electron + Python + libraries, unchanged) and the small update pack beside this file
# (medgas-app-pack.tar.gz: application code, icon, helper packages). Signs ad hoc and writes the DMG beside this file.
cd "$(dirname "$0")" || exit 1
STAGE_TGZ="MedGas2-mac-arm64-stage.tar.gz"; PACK="medgas-app-pack.tar.gz"
stop() { echo "$1"; read -r -p "Press Return to close."; exit 1; }
[ -f "$STAGE_TGZ" ] || stop "Missing $STAGE_TGZ beside this script."
[ -f "$PACK" ] || stop "Missing $PACK beside this script."
WORK="$HOME/Library/Caches/MedGas2Build"
rm -rf "$WORK"; mkdir -p "$WORK/dmg" "$WORK/pack" || stop "Cannot create the work folder."
echo "1/5 Unpacking…"
tar xzf "$STAGE_TGZ" -C "$WORK/dmg" || stop "Unpack failed."
tar xzf "$PACK" -C "$WORK/pack" || stop "Update pack could not be unpacked."
APP="$WORK/dmg/MedGas 2.app"; R="$APP/Contents/Resources"
echo "2/5 Updating the application code, icon and packages…"
rm -rf "$R/app"; cp -R "$WORK/pack/app" "$R/app" || stop "Copy failed."
mkdir -p "$R/bundles"; cp "$WORK/pack/bundles/"*.zip "$R/bundles/" || stop "Package copy failed."
cp "$WORK/pack/medgas.icns" "$R/medgas.icns"
VERSION=$(sed -n 's/.*"version": *"\([^"]*\)".*/\1/p' "$R/app/package.json")
PB=/usr/libexec/PlistBuddy; PL="$APP/Contents/Info.plist"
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
read -r -p "Press Return to close."
