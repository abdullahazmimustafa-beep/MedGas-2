#!/bin/bash
# Run on the Mac (double-click, or: bash build-mac.command). Unpacks the assembled application, signs it locally
# (ad hoc: no Apple developer account), and writes MedGas-<version>-mac-arm64.dmg beside this file.
cd "$(dirname "$0")" || exit 1
STAGE_TGZ="MedGas2-mac-arm64-stage.tar.gz"
if [ ! -f "$STAGE_TGZ" ]; then echo "Missing $STAGE_TGZ beside this script."; read -r -p "Press Return to close."; exit 1; fi
WORK="$HOME/Library/Caches/MedGas2Build"
rm -rf "$WORK"; mkdir -p "$WORK/dmg" || exit 1
echo "1/4 Unpacking…"
tar xzf "$STAGE_TGZ" -C "$WORK/dmg" || { echo "Unpack failed."; read -r -p "Press Return to close."; exit 1; }
APP="$WORK/dmg/MedGas 2.app"
VERSION=$(/usr/libexec/PlistBuddy -c "Print :CFBundleShortVersionString" "$APP/Contents/Info.plist" 2>/dev/null || echo 0.0.0)
xattr -cr "$APP" 2>/dev/null
echo "2/4 Signing (ad hoc)…"
find "$APP/Contents/Resources/python" -type f \( -name "*.so" -o -name "*.dylib" -o -path "*/bin/python3*" \) -exec codesign --force --sign - {} \; >/dev/null 2>&1
if codesign --force --deep --sign - "$APP" 2> "$WORK/codesign.log"; then echo "   signed."; else echo "   WARNING: signing reported a problem:"; cat "$WORK/codesign.log"; fi
codesign --verify --deep "$APP" 2>&1 | tail -2
echo "3/4 Quick start-up test of the embedded Python…"
"$APP/Contents/Resources/python/bin/python3" -B -c "import ezdxf, shapely, networkx, numpy, scipy, matplotlib, openpyxl, jsonschema, PIL, anthropic; print('   libraries OK: numpy', numpy.__version__, 'ezdxf', ezdxf.__version__)" || echo "   WARNING: a library failed to load. Send this window's text to the developer."
echo "4/4 Building the DMG…"
ln -s /Applications "$WORK/dmg/Applications"
DMG="MedGas2-$VERSION-mac-arm64.dmg"
rm -f "$DMG"
if hdiutil create -volname "MedGas 2" -srcfolder "$WORK/dmg" -ov -format UDZO "$DMG" >/dev/null; then
  echo; echo "DONE: $(pwd)/$DMG"; echo "Open it and drag MedGas 2 to Applications."
else
  echo "DMG creation failed."
fi
read -r -p "Press Return to close."
