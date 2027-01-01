#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
OUT="$(mktemp -d)"
trap 'rm -rf "$OUT"' EXIT
build() {
  local app="$OUT/$1.app" target="$2"
  mkdir -p "$app/Contents/"{MacOS,Resources}
  cp Calendar.js "$app/Contents/Resources/"
  cp Info.plist "$app/Contents/"
  local flags=() archs=(arm64 x86_64)
  if [[ "$target" = test ]]; then
      sed -i '' -e 's/222.29.101.3/127.0.0.1/' -e 's/org.ciallo.lab.wkrooms/org.ciallo.lab.wkrooms.fixture/' "$app/Contents/Info.plist"
      flags=(-D FIXTURE)
      archs=("$(uname -m)")
  else
      flags=(-D LOCAL_CHECK)
  fi
  local bins=()
  for arch in "${archs[@]}"; do
     local bin="$OUT/$target-$arch"
     xcrun swiftc -parse-as-library -swift-version 5 -target "$arch-apple-macosx14.0" -framework AppKit -framework WebKit "${flags[@]}" Room.swift Runner.swift Dashboard.swift -o "$bin"
     bins+=("$bin")
  done
  xcrun lipo -create "${bins[@]}" -output "$app/Contents/MacOS/RoomCheck"
  plutil -lint "$app/Contents/Info.plist"
  codesign -fs - "$app"
  codesign --verify --deep --strict "$app"
}
build Fixture test
python3 -u test.py "$OUT/Fixture.app/Contents/MacOS/RoomCheck"
build 'Ciallo Room Check' production
app="$OUT/Ciallo Room Check.app"
bin="$app/Contents/MacOS/RoomCheck"
xcrun lipo -verify_arch arm64 x86_64 "$bin"
python3 -u test.py "$bin" --anonymous
mkdir "$OUT/image"
ditto "$app" "$OUT/image/Ciallo Room Check.app"
hdiutil create -quiet -srcfolder "$OUT/image" -volname 'Ciallo Room Check' -format UDZO -o "$OUT/Ciallo-Room-Check.dmg"
hdiutil verify "$OUT/Ciallo-Room-Check.dmg" >/dev/null
mkdir "$OUT/attached"
hdiutil attach -readonly -nobrowse -mountpoint "$OUT/attached" "$OUT/Ciallo-Room-Check.dmg" >/dev/null
codesign --verify --deep --strict "$OUT/attached/Ciallo Room Check.app"
hdiutil detach "$OUT/attached" >/dev/null
cp "$OUT/Ciallo-Room-Check.dmg" "$RUNNER_TEMP/"
shasum -a 256 "$RUNNER_TEMP/Ciallo-Room-Check.dmg"
