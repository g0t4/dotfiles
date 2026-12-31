"""On-demand inspection of Slop Reel's media widgets over a private local socket."""

import json
import os
import socket
import time
from contextlib import suppress

from PySide6.QtCore import QBuffer, QIODevice, QRect, Qt, QThreadPool, QTimer, Signal
from PySide6.QtGui import QCursor, QImage, QPainter
from PySide6.QtNetwork import QLocalServer
from shiboken6 import isValid

from cut_sequence import handoff
from full_take import FullTake
from inspection import FrameStrip
from playground import Playground


def describe(review):
    """Sample one playhead. The source popup owns a clock independent of the edit."""
    if not review or review.closed or not review.isVisible():
        raise RuntimeError("No open review")
    popup = next((w for w in review.findChildren(FullTake) if w.isVisible()), None)
    strip = next((w for w in review.findChildren(FrameStrip) if w.isVisible()), None)
    playground = next((w for w in review.findChildren(Playground) if w.isVisible()), None)
    view = popup or playground or review
    player = view.player
    if not player.engine.width:
        raise RuntimeError("The video is still loading")
    position = player.position
    wave = view.wave
    state = {
        "version": 1,
        "pid": os.getpid(),
        "timestamp": time.time(),
        "view": "full_take" if popup else "playground" if playground else "review",
        "review": str(review.path),
        "media": str(review.path) if view is playground else player.path,
        "position": position,
        "duration": player.engine.duration,
        "paused": bool(player.engine.pause),
        "speed": player.speed,
        "timeline": {
            "height": wave.height(),
            "start": wave.start,
            "end": min(wave.duration, wave.start + wave.span),
            "words": wave.words_visible,
            "breaths": wave.breaths_visible,
            "log_scale": wave.log_scale,
        },
        "edit_time": position,
    }
    if view is review and getattr(wave, "selection", None):
        start, end = wave.selection
        state["timeline"]["audio_selection"] = {
            "start_ms": start, "end_ms": end if start < end else None, "labels": wave.tags()
        }
    if wave.levels_visible:
        state["timeline"]["levels"] = None
        if wave.levels:
            momentary, short = wave.levels.at(position)
            state["timeline"]["levels"] = {
                "mono_lufs": wave.levels.integrated,
                "active_lufs": wave.levels.active_mean,
                "momentary_lufs": momentary,
                "short_lufs": short,
                "flags": wave.levels.flags,
            }
    if view is review and wave.highlights and wave.highlights_visible:
        state["timeline"]["highlights"] = [vars(mark) for mark in wave.highlights]
    if wave.underMouse():
        x = wave.mapFromGlobal(QCursor.pos()).x()
        state["timeline"]["hover_time"] = wave.time_at(x)
    if playground:
        state["playground"] = {
            "row": playground.index + 1,
            "picture": playground.dual.text().split(" ·")[0],
            "source_ms": playground.cursor,
            "changes": handoff(review.path.name, playground.spans, playground.pieces),
        }
    if view is review and review.media:
        state["frame_index"] = review.media.index_at(position)
    if popup:
        state["paused_review_time"] = review.player.position
        state["edit_time"] = None
        if wave.used_range and wave.used_range[0] <= position < wave.used_range[1]:
            state["edit_time"] = popup.span.start + position - wave.used_range[0]
        state["mic_delay_ms"] = popup.mic_delay_ms
    if popup and popup.reference_only:
        state["view"] = "reference"
        state["reference"] = popup.span.label + " · " + popup.span.title
        return state, popup
    span = popup.span if popup else wave.take_at(position)
    if span:
        state["reference"] = (
            popup.reference_at(position) if popup else span.reference(position)
        )
        state["take"] = {
            "number": span.number,
            "title": span.title,
            "source_time": position if popup else span.source_at(position),
            "source_in": span.source,
            "source_out": span.source_at(span.end),
            "edit_in": span.start,
            "edit_out": span.end,
        }
    if strip:
        state.update(
            view="frames",
            center=strip.center,
            diff=strip.diff.isChecked(),
            frames=[{"index": f.index, "time": f.seconds} for f, _, _ in strip.tiles],
        )
    return state, strip or view


def capture(view):
    # Default snapshots contain only media widgets.
    if isinstance(view, FrameStrip):
        return view.grab().toImage(), None
    picture = view.picture.currentWidget() if isinstance(view, Playground) else view.player
    return picture.grabFramebuffer(), view.wave.grab().toImage()


def capture_ui(review, view):
    """Compose only Slop Reel widgets, even when another app covers the window."""
    help_dialog = getattr(review, "shortcut_help", None)
    if help_dialog and help_dialog.isVisible():
        view = help_dialog
    base = review.grab()
    if view is review:
        return base.toImage(), None
    bounds = review.geometry().united(view.geometry())
    image = QImage(bounds.size(), QImage.Format.Format_RGB32)
    image.fill(Qt.GlobalColor.black)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    for window, pixels in [(review, base), (view, view.grab())]:
        painter.drawPixmap(window.geometry().translated(-bounds.topLeft()), pixels)
    painter.end()
    return image, None


def encode_png(video, timeline):
    if timeline is None:
        image = video
        if image.width() > 1600:
            image = image.scaledToWidth(
                1600, Qt.TransformationMode.SmoothTransformation
            )
    else:
        if video.isNull() or timeline.isNull():
            raise RuntimeError("Player image unavailable")
        width = min(1600, timeline.width())
        video_size = video.size().scaled(width, 900, Qt.AspectRatioMode.KeepAspectRatio)
        height = round(width * timeline.height() / timeline.width())
        image = QImage(width, video_size.height() + height, QImage.Format.Format_RGB32)
        image.fill(Qt.GlobalColor.black)
        painter = QPainter(image)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        painter.drawImage(
            QRect(
                (width - video_size.width()) // 2,
                0,
                video_size.width(),
                video_size.height(),
            ),
            video,
        )
        painter.drawImage(QRect(0, video_size.height(), width, height), timeline)
        painter.end()
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    if not image.save(buffer, "PNG"):
        raise RuntimeError("Could not encode snapshot")
    return bytes(buffer.data())


class ViewServer(QLocalServer):
    """One line in, one JSON line and optionally a PNG out. No subscription."""

    completed = Signal(object, object, bytes)

    def __init__(self, app, directory):
        super().__init__(app)
        self.app = app
        self.worker = QThreadPool(self)
        self.worker.setMaxThreadCount(1)
        self.completed.connect(self.reply, Qt.ConnectionType.QueuedConnection)
        path = directory / f"view-{os.getpid()}.sock"
        self.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
        self.newConnection.connect(self.accept_request)
        app.aboutToQuit.connect(self.close)
        if path.is_socket():
            path.unlink()
        if not self.listen(str(path)):
            print(f"Slop Reel view API unavailable: {self.errorString()}")

    def reply(self, client, state, png=b""):
        if isValid(client) and client.isOpen():
            if png:
                # macOS defaults to 8 KiB, requiring many GUI wakeups per image.
                with (
                    suppress(OSError),
                    socket.fromfd(
                        client.socketDescriptor(), socket.AF_UNIX, socket.SOCK_STREAM
                    ) as sock,
                ):
                    sock.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, len(png))
            state["png_bytes"] = len(png)
            client.write(json.dumps(state).encode() + b"\n" + png)
            client.flush()
            client.disconnectFromServer()

    def encode(self, client, state, images):
        try:
            png = encode_png(*images)
        except Exception as error:
            state, png = {"error": str(error)}, b""
        self.completed.emit(client, state, png)

    def accept_request(self):
        client = self.nextPendingConnection()
        client.setReadBufferSize(64)
        client.disconnected.connect(client.deleteLater)
        timeout = QTimer(client)
        timeout.setSingleShot(True)
        timeout.timeout.connect(lambda: client.abort())
        timeout.start(5000)

        def respond():
            if not client.canReadLine() and client.bytesAvailable() < 64:
                return
            client.readyRead.disconnect(respond)
            command = bytes(client.readLine(64))
            try:
                if command not in (b"state\n", b"snapshot\n", b"full-ui\n"):
                    raise RuntimeError("Expected state, snapshot or full-ui")
                review = self.app.current_review
                state, view = describe(review)
                if command != b"state\n":
                    state["full_ui"] = command == b"full-ui\n"
                    images = (
                        capture_ui(review, view) if state["full_ui"] else capture(view)
                    )
                    if not self.worker.tryStart(
                        lambda: self.encode(client, state, images)
                    ):
                        raise RuntimeError("A snapshot is already in progress")
                else:
                    self.reply(client, state)
            except Exception as error:
                self.reply(client, {"error": str(error)})

        client.readyRead.connect(respond)
        respond()
