# /// script
# requires-python = ">=3.12"
# dependencies = [
#   "pyobjc-framework-Cocoa>=12.0",
#   "pyobjc-framework-Quartz>=12.0",
#   "pyobjc-framework-ScreenCaptureKit>=12.0",
# ]
# ///
"""Pick screen colors. Click to copy, y to copy all, c to clear, q/F9/Esc to quit.

Quit-time ScreenCaptureKit race observed on macOS 26.5.2 (25F84)

When launched from Hammerspoon, macOS attributes the Python helper's captures
to org.hammerspoon.Hammerspoon. Before the graceful shutdown in ae06e156e,
quitting could produce the dialog about bypassing the system private window
picker to access screen and audio, even though capture worked during use.

At 03:37:27 CST on 2026-11-29, replayd logged a successful screenshot, then
"missing 'auth_value' in reply message" and "Error resolving binary path and
audit token", followed by userAcknowledgementAlertWithBundleID and showAlert.
That sequence is consistent with replayd trying to authorize the last request
after the helper had already exited. Both the updated LastAlerted timestamp
and the future PrivacyHintDate survived that run, and the dialog still appeared.

On normal quit, hide the overlay immediately, stop requesting screenshots,
and let any in-flight request finish. Keep the process alive for another 250 ms
because delivering a screenshot can precede replayd's audit-token check. The
one-second fallback handles a missing ScreenCaptureKit callback. Six live
quits across q, F9, and Esc produced no matching replayd error or alert.
The test covers this quit-time race. macOS still owns screen-capture consent.
"""

import os
import signal
import sys
from math import floor

import AppKit as A
import Foundation as F
import objc
import Quartz as Q
import ScreenCaptureKit as S


AREA = 50
ZOOM = 2
LENS = AREA * ZOOM
PANEL_WIDTH = LENS + 80
PANEL_HEIGHT = LENS + 45
VISIBLE_PICKS = 5
PICK_ROW_HEIGHT = 18
SRGB = Q.CGColorSpaceCreateWithName(Q.kCGColorSpaceSRGB)


def hex_color(rgb):
    return "#%02X%02X%02X" % rgb


def pixel_rgb(image, x, y):
    pixel = Q.CGImageCreateWithImageInRect(image, ((x, y), (1, 1)))
    if pixel is None:
        raise ValueError("Could not crop the captured pixel")
    context = Q.CGBitmapContextCreate(
        None, 1, 1, 8, 4, SRGB, Q.kCGImageAlphaNoneSkipLast | Q.kCGBitmapByteOrder32Big
    )
    Q.CGContextDrawImage(context, ((0, 0), (1, 1)), pixel)
    return tuple(Q.CGBitmapContextGetData(context).as_buffer(4)[:3])


class PickerWindow(A.NSWindow):
    def canBecomeKeyWindow(self):
        return True

    def sendEvent_(self, event):
        kind = event.type()
        if kind == A.NSEventTypeKeyDown:
            command = event.modifierFlags() & A.NSEventModifierFlagCommand
            key = event.characters()
            command_q = command and event.charactersIgnoringModifiers() == "q"
            if command_q or key in ("q", A.NSF9FunctionKey, "\x1b"):
                self.picker.quit()
            elif event.keyCode() in (36, 76):
                self.picker.pick(released=True)
            elif not command and key == "y":
                self.picker.copyPicks()
            elif not command and key == "c":
                self.picker.picks.clear()
                if self.picker.active_view is not None:
                    self.picker.active_view.setNeedsDisplay_(True)
        elif kind in (A.NSEventTypeLeftMouseDown, A.NSEventTypeRightMouseDown, A.NSEventTypeOtherMouseDown):
            point = event.locationInWindow()
            self.picker.pick((self.display_id, point.x, point.y))
        elif kind in (A.NSEventTypeLeftMouseUp, A.NSEventTypeRightMouseUp, A.NSEventTypeOtherMouseUp):
            self.picker.released = True
            self.picker.copyIfReady()
        else:
            objc.super(PickerWindow, self).sendEvent_(event)


class PickerView(A.NSView):
    def drawRect_(self, rect):
        # A faint fill makes the whole display accept clicks.
        A.NSColor.colorWithWhite_alpha_(0, 0.01).setFill()
        A.NSRectFillUsingOperation(self.bounds(), A.NSCompositingOperationCopy)
        frame = getattr(self, "preview", None)
        if frame is None:
            return
        image, rgb, x, y, left, top, width, height = frame
        picks = self.window().picker.picks
        visible_picks = picks[-VISIBLE_PICKS:]
        list_height = 22 + PICK_ROW_HEIGHT * len(visible_picks) if visible_picks else 0
        panel_height = PANEL_HEIGHT + list_height
        bounds = self.bounds().size
        panel_x = x + 20 if x + 20 + PANEL_WIDTH <= bounds.width else x - 20 - PANEL_WIDTH
        panel_y = y - 20 - panel_height if y >= 20 + panel_height else y + 20
        panel_x = max(0, min(panel_x, bounds.width - PANEL_WIDTH))
        panel_y = max(0, min(panel_y, bounds.height - panel_height))
        A.NSColor.colorWithWhite_alpha_(0.10, 1).setFill()
        A.NSRectFill(((panel_x, panel_y), (PANEL_WIDTH, panel_height)))
        list_y = panel_y
        panel_y += list_height
        lens_x, lens_y = panel_x + 10, panel_y + 35
        context = A.NSGraphicsContext.currentContext().CGContext()
        Q.CGContextSetInterpolationQuality(context, Q.kCGInterpolationNone)
        Q.CGContextDrawImage(
            context,
            ((lens_x + left * ZOOM, lens_y + LENS - (top + height) * ZOOM),
             (width * ZOOM, height * ZOOM)),
            image,
        )
        for color, offset in ((A.NSColor.blackColor(), 4), (A.NSColor.whiteColor(), 3)):
            color.setFill()
            A.NSFrameRect(((lens_x + LENS / 2 - offset, lens_y + LENS / 2 - offset),
                           (2 * offset, 2 * offset)))
        A.NSColor.colorWithSRGBRed_green_blue_alpha_(*(c / 255 for c in rgb), 1).setFill()
        A.NSRectFill(((panel_x + 122, panel_y + 101), (44, 34)))
        attributes = {
            A.NSForegroundColorAttributeName: A.NSColor.whiteColor(),
            A.NSFontAttributeName: A.NSFont.monospacedSystemFontOfSize_weight_(13, A.NSFontWeightRegular),
        }
        for index, (channel, value) in enumerate(zip("RGB", rgb)):
            F.NSString.stringWithString_(f"{channel}: {value:02X}").drawAtPoint_withAttributes_(
                (panel_x + 122, panel_y + 80 - 18 * index), attributes
            )
        F.NSString.stringWithString_("Click/↩  q/F9/Esc quit").drawAtPoint_withAttributes_(
            (panel_x + 10, panel_y + 10), attributes
        )
        if visible_picks:
            F.NSString.stringWithString_("y copy all · c clear").drawAtPoint_withAttributes_(
                (panel_x + 10, panel_y - 17), attributes
            )
            for index, picked_rgb in enumerate(visible_picks):
                row_y = list_y + 6 + (len(visible_picks) - index - 1) * PICK_ROW_HEIGHT
                A.NSColor.colorWithSRGBRed_green_blue_alpha_(
                    *(component / 255 for component in picked_rgb), 1
                ).setFill()
                A.NSRectFill(((panel_x + 10, row_y + 2), (14, 12)))
                F.NSString.stringWithString_(hex_color(picked_rgb)).drawAtPoint_withAttributes_(
                    (panel_x + 32, row_y), attributes
                )
            if len(picks) > VISIBLE_PICKS:
                F.NSString.stringWithString_(f"{len(picks)} picks").drawAtPoint_withAttributes_(
                    (panel_x + 104, list_y + 6), attributes
                )


class Picker(F.NSObject):
    def start(self):
        self.windows = {}
        self.filters = {}
        self.busy = False
        self.quitting = False
        self.timer = None
        self.selection = None
        self.selected_rgb = None
        self.released = False
        self.picks = []
        self.active_view = None
        for screen in A.NSScreen.screens():
            display_id = int(screen.deviceDescription()["NSScreenNumber"])
            window = PickerWindow.alloc().initWithContentRect_styleMask_backing_defer_(
                screen.frame(), A.NSWindowStyleMaskBorderless, A.NSBackingStoreBuffered, False
            )
            window.picker = self
            window.display_id = display_id
            window.setLevel_(A.NSScreenSaverWindowLevel)
            window.setCollectionBehavior_(A.NSWindowCollectionBehaviorCanJoinAllSpaces)
            window.setOpaque_(False)
            window.setHasShadow_(False)
            window.setBackgroundColor_(A.NSColor.clearColor())
            window.setContentView_(PickerView.alloc().initWithFrame_(window.contentView().bounds()))
            self.windows[display_id] = window
            window.orderFrontRegardless()
        A.NSApp.activateIgnoringOtherApps_(True)
        target = self.pointer()
        if target is not None:
            self.windows[target[0]].makeKeyAndOrderFront_(None)
        S.SCShareableContent.getShareableContentWithCompletionHandler_(self.contentReady_error_)

    def contentReady_error_(self, content, error):
        F.NSOperationQueue.mainQueue().addOperationWithBlock_(
            lambda: self.configure(content, error)
        )

    @objc.python_method
    def configure(self, content, error):
        if self.quitting:
            return
        if content is None:
            self.fail(f"Could not enumerate displays: {error}")
            return
        window_ids = {window.windowNumber() for window in self.windows.values()}
        excluded = [window for window in content.windows() if window.windowID() in window_ids]
        own_app = [app for app in content.applications() if app.processID() == os.getpid()]
        if not own_app and len(excluded) != len(window_ids):
            self.fail("ScreenCaptureKit could not exclude the picker windows")
            return
        for display in content.displays():
            if display.displayID() in self.windows:
                if own_app:
                    capture_filter = S.SCContentFilter.alloc().initWithDisplay_excludingApplications_exceptingWindows_(
                        display, own_app, []
                    )
                else:
                    capture_filter = S.SCContentFilter.alloc().initWithDisplay_excludingWindows_(display, excluded)
                self.filters[display.displayID()] = capture_filter
        if not self.filters:
            self.fail("ScreenCaptureKit did not return any displays")
            return
        self.timer = F.NSTimer.scheduledTimerWithTimeInterval_target_selector_userInfo_repeats_(
            1 / 30, self, "tick:", None, True
        )
        self.tick_(None)

    def pointer(self):
        point = A.NSEvent.mouseLocation()
        for display_id, window in self.windows.items():
            rect = window.frame()
            if F.NSPointInRect(point, rect):
                return display_id, point.x - rect.origin.x, point.y - rect.origin.y
        return None

    @objc.python_method
    def pick(self, target=None, *, released=False):
        if not self.quitting and self.selection is None:
            self.selection = target or self.pointer()
            self.released = released
            self.tick_(None)

    def tick_(self, timer):
        if self.quitting or self.busy or self.selected_rgb is not None:
            return
        target = self.selection or self.pointer()
        if target is None or target[0] not in self.filters:
            return
        display_id, x, y = target
        view = self.windows[display_id].contentView()
        bounds = view.bounds().size
        capture_filter = self.filters[display_id]
        scale = capture_filter.pointPixelScale()
        cursor_x = max(0, min(bounds.width - 1 / scale, x))
        cursor_y = max(0, min(bounds.height - 1 / scale, bounds.height - y))
        left = floor(cursor_x * scale) / scale - AREA / 2
        top = floor(cursor_y * scale) / scale - AREA / 2
        crop_x, crop_y = max(0, left), max(0, top)
        width = min(bounds.width, left + AREA) - crop_x
        height = min(bounds.height, top + AREA) - crop_y

        config = S.SCStreamConfiguration.alloc().init()
        config.setSourceRect_(((crop_x, crop_y), (width, height)))
        config.setWidth_(round(width * scale))
        config.setHeight_(round(height * scale))
        config.setShowsCursor_(False)
        config.setColorSpaceName_(Q.kCGColorSpaceSRGB)
        picking = self.selection is not None
        self.busy = True

        def ready(image, error):
            F.NSOperationQueue.mainQueue().addOperationWithBlock_(
                lambda: self.present(
                    view, image, error, picking, x, y,
                    crop_x - left, crop_y - top, width, height,
                    floor(cursor_x * scale) - round(crop_x * scale),
                    floor(cursor_y * scale) - round(crop_y * scale),
                )
            )

        S.SCScreenshotManager.captureImageWithFilter_configuration_completionHandler_(
            capture_filter, config, ready
        )

    @objc.python_method
    def present(self, view, image, error, picking, x, y, left, top, width, height, px, py):
        self.busy = False
        if self.quitting:
            self.finishQuit()
            return
        if image is None:
            self.fail(f"Screen capture failed: {error}")
            return
        try:
            rgb = pixel_rgb(image, px, py)
        except (TypeError, ValueError) as exc:
            self.fail(str(exc))
            return
        if self.active_view is not None and self.active_view != view:
            self.active_view.preview = None
            self.active_view.setNeedsDisplay_(True)
        self.active_view = view
        view.preview = image, rgb, x, y, left, top, width, height
        view.setNeedsDisplay_(True)
        if picking:
            self.selected_rgb = rgb
            self.copyIfReady()

    @objc.python_method
    def copyIfReady(self):
        if not self.quitting and self.released and self.selected_rgb is not None:
            self.picks.append(self.selected_rgb)
            self.copyText(hex_color(self.selected_rgb))
            self.selection = None
            self.selected_rgb = None
            self.released = False
            self.active_view.setNeedsDisplay_(True)

    @objc.python_method
    def copyPicks(self):
        if self.picks:
            self.copyText("\n".join(map(hex_color, self.picks)))

    @objc.python_method
    def copyText(self, text):
        clipboard = A.NSPasteboard.generalPasteboard()
        clipboard.clearContents()
        clipboard.setString_forType_(text, A.NSPasteboardTypeString)

    @objc.python_method
    def quit(self):
        if self.quitting:
            return
        self.quitting = True
        for window in self.windows.values():
            window.orderOut_(None)
        if self.timer is not None:
            self.timer.invalidate()
        if self.busy:
            # Still quit if ScreenCaptureKit never calls back.
            F.NSTimer.scheduledTimerWithTimeInterval_repeats_block_(
                1.0, False, lambda _: A.NSApp.terminate_(None)
            )
        else:
            self.finishQuit()

    @objc.python_method
    def finishQuit(self):
        # replayd can still be checking the audit token after delivering the image.
        F.NSTimer.scheduledTimerWithTimeInterval_repeats_block_(
            0.25, False, lambda _: A.NSApp.terminate_(None)
        )

    @objc.python_method
    def fail(self, message):
        print(message, file=sys.stderr, flush=True)
        A.NSApp.stop_(None)


def main():
    if not Q.CGPreflightScreenCaptureAccess():
        Q.CGRequestScreenCaptureAccess()
        raise SystemExit("Allow Screen & System Audio Recording in System Settings, then relaunch the picker.")
    signal.signal(signal.SIGINT, signal.SIG_DFL)
    app = A.NSApplication.sharedApplication()
    app.setActivationPolicy_(A.NSApplicationActivationPolicyAccessory)
    app.finishLaunching()
    picker = Picker.alloc().init()
    picker.start()
    app.run()
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
