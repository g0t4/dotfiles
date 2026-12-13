#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
swiftc -parse-as-library -D TESTING FrameHealth.swift LiveTest.swift record.swift FrameHealth_test.swift -o "$tmp/check"
ffmpeg -loglevel error -f lavfi -i color=black:s=320x180:r=30:d=1 -c:v libx264 "$tmp/still.mov"
ffmpeg -loglevel error -i "$tmp/still.mov" -vf "select='not(between(n,15,17))'" -fps_mode vfr -c:v libx264 "$tmp/gap.mov"
"$tmp/check" "$tmp/still.mov" "$tmp/gap.mov" "$@"
