#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.12,<3.15"
# dependencies = ["numpy", "scipy", "pyside6-essentials", "pyqtgraph"]
# ///
"""Review sharp bursts during voiced speech on the first audio track."""

import argparse
import json
import subprocess as sp
import sys
import tempfile
from pathlib import Path

import numpy as np
from levels import measure_track
from scipy.io import wavfile
from scipy.ndimage import uniform_filter1d
from scipy.signal import butter, find_peaks, sosfiltfilt

RATE = 48000
BAND = butter(3, [2200, 10500], fs=RATE, btype="band", output="sos")
HIGH = butter(4, 850, fs=RATE, btype="high", output="sos")


def bursts(x):
    # Compare a short transient with the surrounding 20 ms, excluding its core.
    h = sosfiltfilt(BAND, x)
    power = h * h

    def energy(n):
        return uniform_filter1d(power, n) * n

    background = (energy(960) - energy(192)) / 768
    contrast = np.sqrt(
        np.maximum(energy(32) / 32, 0) / (np.maximum(background, 0) + 0.002**2)
    )
    for i in find_peaks(contrast, distance=600, height=3)[0]:
        if i < 800 or i + 800 >= len(x):
            continue
        j = np.arange(i - 200, i + 200)
        voice = x[j]
        if voice.std() < 0.018:
            continue
        # Find a similar pitch cycle on each side. Reject unpredictable speech.
        lags = np.arange(150, 485)
        neighbors = []
        confidence = 1.0
        for direction in (-1, 1):
            frames = x[j + direction * lags[:, None]]
            similarity = (frames @ voice) / (
                np.linalg.norm(frames, axis=1) * np.linalg.norm(voice) + 1e-9
            )
            best = similarity.argmax()
            confidence = min(confidence, similarity[best])
            neighbors.append(j + direction * lags[best])
        if confidence < 0.78:
            continue
        residual = h[j] - h[neighbors].mean(axis=0)
        strength = (
            residual[178:222].var()
            * confidence**3
            / (residual[abs(j - i) > 90].std() + 0.002)
        )
        if strength < 0.04:
            continue
        # Keep the low voice frequencies and taper the edit to zero at both ends.
        local = sosfiltfilt(HIGH, x[i - 800 : i + 800])
        weight = np.sin(np.clip((112 - abs(j - i)) / 54, 0, 1) * np.pi / 2) ** 2
        fix = voice - weight * (
            local[j - i + 800] - local[np.array(neighbors) - i + 800].mean(axis=0)
        )
        yield int(i), float(strength), fix.astype("f")


def scan(x, threshold=0.08):
    groups = []
    step = 30 * RATE
    for start in range(0, len(x), step):
        lo = max(0, start - 2400)
        block = x[lo : start + step + 2400]
        if len(block) < 1601:
            continue
        for pos, score, fix in bursts(block):
            i = lo + pos
            if not start <= i < start + step:
                continue
            if not groups or i - groups[-1][0][0] > 0.15 * RATE:
                groups.append([])
            groups[-1].append((i, score, fix))

    def rank(group):
        return sum(item[1] for item in group)

    return sorted((g for g in groups if rank(g) >= threshold), key=rank, reverse=True)


def apply(x, groups):
    out = x.copy()
    for group in groups:
        for i, _, fix in group:
            out[i - 200 : i + 200] = fix
    return out


def probe(path):
    streams = json.loads(
        sp.check_output(
            ["ffprobe", "-v", "error", "-show_streams", "-of", "json", path]
        )
    )["streams"]
    track = next(s for s in streams if s["codec_type"] == "audio")
    return streams, track


def read(path):
    streams, track = probe(path)
    stereo = track.get("channels") == 2
    raw = sp.check_output(
        [
            "ffmpeg",
            "-v",
            "error",
            "-i",
            path,
            "-map",
            "0:a:0",
            "-ac",
            "2" if stereo else "1",
            "-ar",
            "48000",
            "-f",
            "f32le",
            "-",
        ]
    )
    audio = np.frombuffer(raw, "f")
    if stereo:
        # The MixPre can provide one mic and one empty channel. Averaging
        # those halves the click amplitude relative to mono calibration.
        left, right = audio.reshape(-1, 2).T
        if not right.any():
            audio = left.copy()
        elif not left.any():
            audio = right.copy()
        else:
            audio = (left + right) * 0.5
    return audio, streams, float(track.get("start_time", 0))


CHECK_THRESHOLD = 0.14


def try_repair(x, group, offset):
    # Only repair a local copy. A detector can stop firing even when a sound
    # remains audible, so also measure the weakest reduction at a burst core.
    lo = max(0, group[0][0] - RATE // 10)
    before = x[lo : group[-1][0] + RATE // 10]
    local = [(i - lo, s, fix) for i, s, fix in group]
    after = apply(before, [local])
    filtered = sosfiltfilt(BAND, np.stack([before, after]))
    drops = []
    for i, _, _ in local:
        rms = np.sqrt(np.mean(filtered[:, i - 48 : i + 48] ** 2, axis=1))
        drops.append(20 * np.log10((rms[0] + 1e-9) / (rms[1] + 1e-9)))
    # Rescan at the detector floor within 12 ms of the repaired bursts.
    residual = any(
        abs(pos - i) <= RATE * 0.012 for pos, _, _ in bursts(after) for i, _, _ in local
    )
    return {
        "times": [round(offset + i / RATE, 6) for i, _, _ in group],
        "score": round(sum(s for _, s, _ in group), 5),
        "weakestDropDb": round(float(min(drops)), 2),
        "residual": residual,
        "needsReview": residual or float(min(drops)) < 6,
    }


def warning(groups):
    def cluster(items, count, message):
        times = sorted(g["times"][0] for g in items)
        for i in range(len(times) - count + 1):
            if times[i + count - 1] - times[i] <= 60:
                examples = ", ".join(f"{t:.3f}s" for t in times[i : i + min(count, 5)])
                return f"{message}  {examples}"
        return None

    return cluster(
        [g for g in groups if g["needsReview"]],
        3,
        "Multiple clicks may survive repair. Listen before continuing.",
    ) or cluster(groups, 10, "Frequent click candidates. Check the recording environment.")


def check(path, x, groups, offset, threshold, levels=None):
    if not len(x):
        raise ValueError("Empty mic track")
    results = [try_repair(x, group, offset) for group in groups]
    alert = warning(results)
    report = {
        "source": path.name,
        "durationSec": len(x) / RATE,
        "audioStartSec": offset,
        "threshold": threshold,
        "warning": alert,
        "groups": results,
    }
    if levels is not None:
        report["levels"] = levels
    dest = path.with_suffix(".declick.json")
    with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
        staged = Path(tmp) / dest.name
        staged.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")
        staged.replace(dest)
    label = f"{path.parent.name}/{path.name}"
    if levels and levels["warnings"]:
        print(f"WARN  {label}  " + ", ".join(levels["warnings"]))
    if alert:
        print(f"WARN  {label}  {alert}")
    else:
        print(f"Declick  {label}  {len(results)} strong group(s), no pattern flagged.")


def export(path, streams, audio):
    if path.suffix.lower() != ".mkv" or [s["codec_type"] for s in streams] not in (
        ["video", "audio"],
        ["video", "audio", "audio"],
    ):
        raise ValueError(
            "Export requires an MKV with one video and one or two audio tracks."
        )
    mic = streams[1]
    if (
        mic["channels"] != 1
        or mic["sample_rate"] != "48000"
        or float(mic.get("start_time", 0)) != 0
    ):
        raise ValueError("Export requires a 48 kHz mono first track starting at zero.")
    dest = path.with_name(path.stem + "-declicked.mkv")
    if dest.exists():
        raise FileExistsError(dest)
    with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
        target = Path(tmp) / "render.mkv"
        sp.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-copyts",
                "-i",
                path,
                "-f",
                "f32le",
                "-ar",
                "48000",
                "-ac",
                "1",
                "-i",
                "-",
                "-map",
                "0:v",
                "-map",
                "1:a",
                "-map",
                "0:a:1?",
                "-map_metadata:s:a:0",
                "0:s:a:0",
                "-c",
                "copy",
                "-c:a:0",
                "pcm_f32le",
                "-avoid_negative_ts",
                "disabled",
                target,
            ],
            input=audio.tobytes(),
            check=True,
        )
        if not np.array_equal(read(target)[0], audio):
            raise ValueError("Export failed audio verification")
        dest.hardlink_to(target)
    return dest


def preview_delay(path, streams, override):
    if override is not None:
        return override
    if path.suffix.lower() == ".mkv" and any(
        s.get("tags", {}).get("title") == "simple_aac_recording0"
        and float(s.get("start_time", 0)) == 0
        for s in streams
    ):
        return 133
    return 0


def review(path, x, streams, offset, groups, delay_ms):
    import pyqtgraph as pg
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QPixmap, QShortcut
    from PySide6.QtWidgets import (
        QApplication,
        QHBoxLayout,
        QLabel,
        QListWidget,
        QMessageBox,
        QPushButton,
        QVBoxLayout,
        QWidget,
    )

    app = QApplication.instance() or QApplication([])
    window = QWidget()
    window.setWindowTitle("Declick  ·  " + path.name)
    window.resize(1100, 710)
    window.setStyleSheet("""
        QWidget { background:#101c28; color:#edf4fa; font-size:14px }
        QPushButton { background:#243b50; border-radius:5px; padding:9px }
        QPushButton:hover { background:#346082 }
        QListWidget { border:0; background:#172938 }
        QListWidget::item { padding:8px }
        QListWidget::item:selected { background:#296c75 }
    """)
    layout = QHBoxLayout(window)
    choices = QListWidget()
    choices.setFixedWidth(206)
    left = QVBoxLayout()
    left.addWidget(QLabel(f"  {len(groups)} candidates by score"))
    left.addWidget(choices)
    layout.addLayout(left)
    right = QVBoxLayout()
    layout.addLayout(right)
    title = QLabel()
    right.addWidget(title)
    frames = QLabel()
    frames.setAlignment(Qt.AlignCenter)
    right.addWidget(
        QLabel(
            f"Video preview  {delay_ms:+d} ms relative to audio   ·   export keeps source timing"
        )
    )
    right.addWidget(frames)
    right.addWidget(
        QLabel(
            '<font color="#ff9966">Click Voice · Original</font>　 '
            '<font color="#54e4d3">Shift+click Voice · Repaired</font>　 '
            '<font color="#c99cff">Click Removed · Diff</font>'
        )
    )

    class WaveformView(pg.ViewBox):
        def __init__(self, removed):
            super().__init__()
            self.removed = removed

        def mouseClickEvent(self, event):
            if event.button() != Qt.LeftButton:
                return super().mouseClickEvent(event)
            event.accept()
            seconds = self.mapSceneToView(event.scenePos()).x()
            start = round((seconds - offset) * RATE) - clip_start
            if 0 <= start < len(clips[0]):
                track = 1 if event.modifiers() & Qt.ShiftModifier else 0
                play(2 if self.removed else track, start)

    graphs = []
    for label in ["Voice", "Removed"]:
        graph = pg.PlotWidget(
            background="#101c28", viewBox=WaveformView(removed=label == "Removed")
        )
        graph.setLabel("left", label)
        graph.getAxis("left").enableAutoSIPrefix(False)
        graph.setMouseEnabled(y=False)
        right.addWidget(graph)
        graphs.append(graph)
    graphs[1].setXLink(graphs[0])
    graphs[1].setLabel("bottom", "Seconds")
    accepted = set()
    clips = []
    clip_start = 0
    player = None
    tmp = tempfile.TemporaryDirectory()

    def stop():
        nonlocal player
        if player and player.poll() is None:
            player.terminate()
            player.wait()
        player = None

    def play(n, start=0):
        nonlocal player
        stop()
        filename = Path(tmp.name) / "preview.wav"
        wavfile.write(filename, RATE, clips[n][start:])
        player = sp.Popen(["afplay", filename])

    def select(row):
        nonlocal clip_start
        stop()
        group = groups[row]
        first, last = group[0][0], group[-1][0]
        lo, hi = max(0, first - RATE), min(len(x), last + RATE)
        clip_start = lo
        before = x[lo:hi]
        after = apply(before, [[(i - lo, s, f) for i, s, f in group]])
        clips[:] = [before, after, before - after]
        title.setText("   ·   ".join(f"{offset + i / RATE:.4f} s" for i, _, _ in group))
        for graph in graphs:
            graph.clear()
        for signal, graph, color in zip(
            clips, [graphs[0], graphs[0], graphs[1]], ["#ff9966", "#54e4d3", "#c99cff"]
        ):
            graph.plot(np.arange(lo, hi) / RATE + offset, signal, pen=color)
        graphs[0].setXRange(
            offset + first / RATE - 0.005, offset + last / RATE + 0.005, padding=0
        )
        for graph, signal in zip(graphs, [before, clips[2]]):
            peak = max(
                0.001, float(abs(signal[first - lo - 200 : last - lo + 200]).max())
            )
            graph.setYRange(-peak, peak)
        frames.clear()
        if any(s["codec_type"] == "video" for s in streams):
            center = offset + delay_ms / 1000 + (first + last) / (2 * RATE)
            # Five frames at 100 ms intervals around the middle of this group.
            cmd = [
                "ffmpeg",
                "-v",
                "error",
                "-ss",
                str(max(0, center - 0.25)),
                "-i",
                path,
                "-an",
                "-vf",
                "fps=10,scale=168:110:force_original_aspect_ratio=decrease,pad=168:110:(ow-iw)/2:(oh-ih)/2,tile=5x1",
                "-frames:v",
                "1",
                "-c:v",
                "png",
                "-f",
                "image2pipe",
                "-",
            ]
            pix = QPixmap()
            if pix.loadFromData(sp.run(cmd, check=False, stdout=sp.PIPE).stdout):
                frames.setPixmap(pix)

    def decide(keep):
        row = choices.currentRow()
        (accepted.add if keep else accepted.discard)(row)
        choices.item(row).setText(("✓  " if keep else "×  ") + labels[row])
        move(1)

    def move(delta):
        choices.setCurrentRow(
            max(0, min(len(groups) - 1, choices.currentRow() + delta))
        )

    def save():
        if not accepted:
            QMessageBox.information(
                window, "Declick", "Accept at least one repair first."
            )
            return
        try:
            dest = export(path, streams, apply(x, [groups[i] for i in accepted]))
        except (OSError, ValueError, sp.CalledProcessError) as e:
            QMessageBox.warning(window, "Export failed", str(e))
        else:
            QMessageBox.information(window, "Saved", str(dest))

    labels = [f"{offset + g[0][0] / RATE:8.3f} s    ×{len(g)}" for g in groups]
    choices.addItems(labels)
    choices.currentRowChanged.connect(select)
    choices.setCurrentRow(0)
    shortcuts = []
    for controls in [
        [
            ("Original", "1", lambda: play(0)),
            ("Repaired", "2", lambda: play(1)),
            ("Diff", "3", lambda: play(2)),
            ("Stop", "Esc", stop),
        ],
        [
            ("Back", "K", lambda: move(-1)),
            ("Next", "J", lambda: move(1)),
            ("Accept", "A", lambda: decide(True)),
            ("Skip", "S", lambda: decide(False)),
            ("Export", "E", save),
            ("Quit", "F9", window.close),
        ],
    ]:
        bar = QHBoxLayout()
        right.addLayout(bar)
        for label, key, command in controls:
            button = QPushButton(f"{label}  {key}")
            button.clicked.connect(command)
            shortcuts.append(QShortcut(key, window, activated=command))
            bar.addWidget(button)
    app.aboutToQuit.connect(stop)
    window.show()
    app.exec()


def main():
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="Review and export accepted repairs (OBS 48 kHz mono MKV)\n  declick take.mkv\n"
        "  Click Voice for original, Shift+click Voice for repaired, or click Removed for diff.\n"
        "Review already synchronized footage\n  declick --video-offset-ms 0 take.mkv\nScan without writing files\n  declick --scan *.mkv\n"
        "Check strong groups and write a trial repair report beside the take\n  declick --check take-001/nocursor.mov\n"
        "Read native mic levels without writing reports\n  declick --levels take-001/nocursor.mov\n"
        "Include weaker bursts during speech\n  declick --scan --threshold .05 take.mov",
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--levels", action="store_true", help="print per-channel levels as JSON lines"
    )
    mode.add_argument("--scan", action="store_true")
    mode.add_argument(
        "--check",
        action="store_true",
        help="write .declick.json without changing audio",
    )
    parser.add_argument(
        "--threshold",
        type=float,
        help="minimum group score (.14 for --check, .08 otherwise)",
    )
    parser.add_argument(
        "--video-offset-ms",
        type=int,
        help="Look this many ms later in video for each sound (raw OBS MKV +133, otherwise 0). Preview only.",
    )
    parser.add_argument("files", nargs="+", type=Path)
    args = parser.parse_args()
    if args.threshold is None:
        args.threshold = CHECK_THRESHOLD if args.check else 0.08
    if not (args.scan or args.check or args.levels) and len(args.files) > 1:
        parser.error("Use --scan, --levels or --check for multiple recordings")
    failed = False
    for path in args.files:
        if not args.check and not args.levels:
            print(f"Scanning {path.name}", flush=True)
        try:
            if args.levels:
                _, track = probe(path)
                print(
                    json.dumps(
                        {"file": str(path), **measure_track(path, track)},
                        allow_nan=False,
                    )
                )
                continue
            x, streams, offset = read(path)
            groups = scan(x, args.threshold)
            if args.check:
                track = next(s for s in streams if s["codec_type"] == "audio")
                check(
                    path, x, groups, offset, args.threshold, measure_track(path, track)
                )
                continue
        except (StopIteration, OSError, sp.CalledProcessError, ValueError) as exc:
            print(f"{path}: {exc or 'check audio track'}", file=sys.stderr)
            failed = True
            continue
        print(f"{len(groups)} candidate groups")
        for group in groups:
            print(
                f"{sum(s for _, s, _ in group):.3f}  "
                + ", ".join(f"{i / RATE + offset:.5f}s" for i, _, _ in group)
            )
        if groups and not args.scan:
            review(
                path,
                x,
                streams,
                offset,
                groups,
                preview_delay(path, streams, args.video_offset_ms),
            )
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
