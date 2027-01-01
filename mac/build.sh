#!/bin/bash
set -eu
cd "$(dirname "$0")/.."
OUT="${1:-$PWD/dist}"
mkdir -p "$OUT"
OUT="$(cd "$OUT" && pwd)"
APP="$OUT/Ciallo.app/Contents"
mkdir -p "$APP/MacOS" "$APP/Resources/ccnn" "$APP/Resources/examples" "$OUT/swift-cache"
cp ccnn/{__init__,notice,papers,sheet,rooms,portal,video,sjtu,pku,automation,selftest,webkit,wkcheck}.py "$APP/Resources/ccnn/"
cp ccnn/credits.json "$APP/Resources/ccnn/"
cp examples/*.json "$APP/Resources/examples/"
mkdir -p "$APP/Resources/templates"
cp templates/ccnn-schedule.xlsx "$APP/Resources/templates/"
cp mac/Controls.js mac/Sheet.js worker.py "$APP/Resources/"
cp mac/Info.plist "$APP/Info.plist"
if [ -n "${CIALLO_PAYLOAD:-}" ]; then
    test -x "$CIALLO_PAYLOAD/runtime/bin/python3"
    test ! -e "$CIALLO_PAYLOAD/browsers" || { echo "Use a WebKit-only payload." >&2; exit 1; }
    test ! -e "$CIALLO_PAYLOAD/runtime/lib/python3.13/site-packages/playwright"
    xcrun lipo "$CIALLO_PAYLOAD/runtime/bin/python3" -verify_arch arm64 x86_64
    test ! -e "$APP/Resources/browsers"
    ditto --norsrc "$CIALLO_PAYLOAD/runtime" "$APP/Resources/runtime"
    mkdir -p "$APP/Resources/Notices"
    cp packaging/Notices/Components.txt "$APP/Resources/Notices/Components.txt"
    cp LICENSE "$APP/Resources/Notices/Ciallo-MIT.txt"
else
    echo "Set CIALLO_PAYLOAD to the verified Python runtime before building." >&2
    exit 1
fi
xcrun swiftc -swift-version 5 -target "$(uname -m)-apple-macosx14.0" -module-cache-path "$OUT/swift-cache" -framework AppKit mac/art/Icon.swift -o "$OUT/build-icon"
"$OUT/build-icon" "$OUT/Ciallo.iconset" "$APP/Resources/Ciallo.icns" "mac/art/Ciallo.png"
architectures=(x86_64 arm64)
for arch in "${architectures[@]}"; do
  xcrun swiftc -swift-version 5 -whole-module-optimization -target "${arch}-apple-macosx14.0" -module-cache-path "$OUT/swift-cache" -framework AppKit -framework LocalAuthentication -framework UserNotifications -framework SwiftUI -framework WebKit mac/WebKitHost.swift mac/main.swift mac/Actions.swift mac/Agent.swift mac/App.swift mac/Design.swift mac/Model.swift mac/Profile.swift mac/SheetSettings.swift mac/*Page.swift -o "$OUT/$arch"
done
xcrun lipo -create "$OUT/x86_64" "$OUT/arm64" -output "$APP/MacOS/CCNN"
/usr/bin/codesign -fs - "$OUT/Ciallo.app"
/usr/bin/codesign --verify --strict "$OUT/Ciallo.app"
