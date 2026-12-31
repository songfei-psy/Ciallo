set -euo pipefail
export PYTHONPATH="$GITHUB_WORKSPACE/packaging"
work="$RUNNER_TEMP/images"
mkdir -p "$work"
cd "$work"
base=https://github.com/songfei-psy/Ciallo/releases/download/v1.0.2
file="Ciallo-Mac-1.0.2-$FLAVOR"
pkg="$file.pkg"
image="$file.dmg"
case "$FLAVOR" in
  AppleSilicon) pkg_hash=44efdda38bb907f5419365eadc8d61be6ecd80723206d76eccc587daf6300349 ;;
  Intel) pkg_hash=5f516f3ec2aa03e64703df9e6200491f80535bfe10c6b6f550592f09cc6cdfcb ;;
  Universal) pkg_hash=bf6d3f3e401af1ef9c037a70f08972304f05e42828e8701cd6093c899031ff6a ;;
  *) exit 1 ;;
esac
echo "Testing $FLAVOR on $(uname -m)"
sw_vers
curl --fail --location --silent --show-error --retry 3 "$base/$pkg" -o "$pkg"
echo "$pkg_hash  $pkg" | shasum -a 256 -c -
pkgutil --expand-full "$pkg" extracted
app="$work/extracted/Ciallo-core.pkg/Payload/Ciallo.app"
test "$(/usr/libexec/PlistBuddy -c 'Print :CFBundleShortVersionString' "$app/Contents/Info.plist")" = 1.0.2
codesign --verify --deep --strict "$app"
if [[ "$FLAVOR" == AppleSilicon ]]; then
  curl --fail --location --silent --show-error --retry 3 "$base/$image" -o "$image"
  echo 'db20ca22db774bc2ba8caaeee913700d45a9c0039ec87fe248600a78db1f6768  Ciallo-Mac-1.0.2-AppleSilicon.dmg' | shasum -a 256 -c -
elif [[ "$MODE" == build ]]; then
  python3 -B -c 'from pathlib import Path; from disk_image import create_disk_image; import sys; create_disk_image(*map(Path,sys.argv[1:]))' "$app" "$work/$image"
else
  shasum -a 256 -c "$image.sha256"
fi
mkdir -p "$work/Test Applications"
python3 -B - "$image" "$app" "$FLAVOR" <<'PY'
from pathlib import Path
import sys,platform
from disk_image import verify_disk_image, ARCHS
image, app, label = sys.argv[1:]
assert platform.machine() in ARCHS[label]
verify_disk_image(Path(image).resolve(), Path(app), label, Path("Test Applications/Ciallo.app").resolve())
PY
xcrun swiftc "$GITHUB_WORKSPACE/packaging/confirm_window.swift" -o "$work/check"
copy="$work/Test Applications/Ciallo.app"
open "$copy"
for delay in 5 5 10; do
  sleep "$delay"
  if "$work/check" "$copy"; then
    shasum -a 256 "$image" | tee "$image.sha256"
    exit 0
  fi
done
exit 1
