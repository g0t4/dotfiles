import AppKit

@MainActor
func testCameraPreview() {
    // Even if macOS changes the primary display, never use the display
    // selected for recording or fall back to a single remaining screen.
    precondition(CameraPreview.target([1], main: 1, captured: 1) == nil)
    precondition(CameraPreview.target([2, 1], main: 1, captured: 1) == 2)
    precondition(CameraPreview.target([2, 1], main: 2, captured: 1) == nil)
    precondition(CameraPreview.target([2, 1, 3], main: 2, captured: 1) == 3)
    for visible in [
        NSRect(x: 1920, y: -384, width: 1440, height: 2530),
        NSRect(x: -1024, y: -720, width: 1024, height: 720),
        NSRect(x: 0, y: 1080, width: 640, height: 360)
    ] {
        let frame = CameraPreview.frame(in: visible)
        precondition(visible.contains(frame) && frame.midX == visible.midX)
        precondition(abs(frame.width / frame.height - 16.0 / 9) < 0.0001)
    }
    print("PASS  Preview stays on a separate display with full 16:9 framing")
}
