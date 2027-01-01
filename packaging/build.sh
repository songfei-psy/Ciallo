#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
PY="${PYTHON:-python3}"
OUT="${1:-$PWD/dist/$(date +%Y%m%d-%H%M%S)}"
mkdir -p "$OUT"
OUT="$(cd "$OUT" && pwd)"
"$PY" -B -m unittest discover -s tests
if [[ -z "${CIALLO_PAYLOAD:-}" ]]; then
    "$PY" -B packaging/runtime.py "$OUT"
    export CIALLO_PAYLOAD="$OUT/payload"
fi
bash mac/build.sh "$OUT/stage"
xcrun swiftc -module-cache-path "$OUT/stage/swift-cache" tests/WebScripts.swift -framework JavaScriptCore -o "$OUT/check-scripts"
"$OUT/check-scripts"
"$PY" -B packaging/package.py "$OUT"
"$PY" -B packaging/verify.py "$OUT"
(cd "$OUT/release" && shasum -a 256 -c SHA256SUMS.txt)
