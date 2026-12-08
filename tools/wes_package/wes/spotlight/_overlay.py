#!/usr/bin/env python3
"""Standalone overlay runner for wes.spotlight's ``py`` engine (requires PyObjC).

The window belongs to this process: it lives until ``--seconds`` elapse,
``clear()`` SIGTERMs it (pid in --pidfile), or it is killed.
Coordinates: origin top-left, in screen points.
"""

from __future__ import annotations

import argparse
import atexit
import os
from pathlib import Path

from AppKit import (
    NSApplication,
    NSBezierPath,
    NSColor,
    NSFont,
    NSFontAttributeName,
    NSForegroundColorAttributeName,
    NSMakePoint,
    NSMakeRect,
    NSString,
    NSObject,
    NSScreen,
    NSTimer,
    NSView,
    NSWindow,
)


def _parse_hex(value: str) -> tuple[float, float, float]:
    return tuple(int(value[i : i + 2], 16) / 255 for i in (1, 3, 5))


class BoxView(NSView):
    def drawRect_(self, _rect):
        bounds = self.bounds()
        path = NSBezierPath.bezierPathWithRect_(
            NSMakeRect(2, 2, bounds.size.width - 4, bounds.size.height - 4)
        )
        path.setLineWidth_(self.width)
        NSColor.colorWithRed_green_blue_alpha_(*self.color, 1).setStroke()
        path.stroke()
        if self.label:
            attributes = {
                NSFontAttributeName: NSFont.systemFontOfSize_(14),
                NSForegroundColorAttributeName: NSColor.colorWithRed_green_blue_alpha_(
                    *self.label_color, 1
                ),
            }
            label = NSString.alloc().initWithString_(self.label)
            label.drawAtPoint_withAttributes_(
                NSMakePoint(8, max(4, bounds.size.height - 22)), attributes
            )


class Watcher(NSObject):
    def timeout_(self, _timer):
        NSApplication.sharedApplication().terminate_(None)
        return True


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("x", type=float)
    parser.add_argument("y", type=float)
    parser.add_argument("w", type=float)
    parser.add_argument("h", type=float)
    parser.add_argument("--color", default="#ff0000")
    parser.add_argument("--width", type=float, default=4)
    parser.add_argument("--seconds", type=float, default=15)
    parser.add_argument("--label", default="")
    parser.add_argument("--label-color", default="#ffffff")
    parser.add_argument("--pidfile", default="/tmp/wes_spotlight.pid")
    args = parser.parse_args()

    pidfile = Path(args.pidfile)
    pidfile.write_text(str(os.getpid()))
    atexit.register(pidfile.unlink, missing_ok=True)

    screen_height = NSScreen.mainScreen().frame().size.height
    window_y = screen_height - (args.y + args.h)  # AppKit origin is bottom-left

    app = NSApplication.sharedApplication()
    app.setActivationPolicy_(1)  # accessory: no Dock icon, no activation

    window = NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(
        NSMakeRect(args.x, window_y, args.w, args.h), 0, 2, False  # borderless, buffered
    )
    window.setOpaque_(False)
    window.setBackgroundColor_(NSColor.clearColor())
    window.setIgnoresMouseEvents_(True)
    window.setHasShadow_(False)
    window.setLevel_(1000)  # NSScreenSaverWindowLevel: above normal windows
    window.setCollectionBehavior_(256 | 64)  # canJoinAllSpaces | stationary

    view = BoxView.alloc().initWithFrame_(NSMakeRect(0, 0, args.w, args.h))
    view.width = args.width
    view.color = _parse_hex(args.color)
    view.label = args.label
    view.label_color = _parse_hex(args.label_color)
    window.setContentView_(view)
    window.orderFrontRegardless()

    watcher = Watcher.alloc().init()
    if args.seconds:
        NSTimer.scheduledTimerWithTimeInterval_target_selector_userInfo_repeats_(
            args.seconds, watcher, "timeout:", None, False
        )

    main.refs = (window, view, watcher)  # keep refs alive for the run loop
    app.run()


if __name__ == "__main__":
    main()
