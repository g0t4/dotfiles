#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
swiftc -parse-as-library -D TESTING ScreenGeometry.swift ScreenGeometry_test.swift Preflight.swift Camera.swift Camera_test.swift CameraPreview.swift RecordingCompanion.swift RecordingCompanion_test.swift PreviewTranscript.swift PreviewTranscript_test.swift CameraPreview_test.swift FrameHealth.swift LiveTest.swift RecordingSession.swift RecordingSession_test.swift record.swift FrameHealth_test.swift Preflight_test.swift -o "$tmp/check"
ffmpeg -loglevel error -f lavfi -i color=black:s=320x180:r=30:d=1 -c:v libx264 "$tmp/still.mov"
ffmpeg -loglevel error -i "$tmp/still.mov" -vf "select='not(between(n,15,17))'" -fps_mode vfr -c:v libx264 "$tmp/gap.mov"
ffmpeg -loglevel error -i "$tmp/still.mov" -f lavfi -i sine=d=1:r=48000 -c:a pcm_s16le -c:v prores_ks -profile:v 1 "$tmp/camera.mov"
ffmpeg -loglevel error -i "$tmp/gap.mov" -fps_mode vfr -c:v prores_ks -profile:v 1 "$tmp/camera-gap.mov"
ffmpeg -loglevel error -f lavfi -i "aevalsrc=0|if(between(t\,0.3\,0.5)\,0\,0.001):s=44100:d=1" -c:a pcm_s16le "$tmp/mic.mov"
SLOP_DECLICK="$PWD/../declick/declick.py" "$tmp/check" "$tmp/still.mov" "$tmp/gap.mov" "$tmp/camera.mov" "$tmp/camera-gap.mov" "$tmp/mic.mov" "$@"
ffmpeg -loglevel error -i "$tmp/stripes.mov" -vf extractplanes=u -frames:v 1 -pix_fmt gray -f rawvideo "$tmp/cb"
python3 - "$tmp/cb" <<'PY'
import sys
from pathlib import Path

data = Path(sys.argv[1]).read_bytes()
assert len(data) == 960 * 1080
# Neighboring rows should retain nearly all of the 96-level source difference.
assert min(abs(data[i] - data[i+960]) for i in range(480, len(data)-960, 960)) > 70
print("PASS  4:2:2 chroma stripes preserved through yuvs to ProRes 422 LT")
PY
