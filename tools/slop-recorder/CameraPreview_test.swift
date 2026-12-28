import AppKit

@MainActor
func testCameraPreview() {
    testPreviewTranscript()
    // The secondary default never silently falls back onto the recorded display.
    precondition(CameraPreview.target([1], main: 1, captured: 1, onMain: true) == 1)
    precondition(CameraPreview.target([2, 1], main: 1, captured: 1, onMain: true) == 1)
    precondition(TakeAction.toggle.key == TakeAction.preview.key)
    precondition(Set(TakeAction.allCases.map(\.hotKeyID)).count == TakeAction.allCases.count)
    precondition(CameraPreview.target([1], main: 1, captured: 1) == nil)
    precondition(CameraPreview.target([2, 1], main: 1, captured: 1) == 2)
    precondition(CameraPreview.target([2, 1], main: 2, captured: 1) == nil)
    precondition(CameraPreview.target([2, 1, 3], main: 2, captured: 1) == 3)
    for visible in [
        NSRect(x: 1920, y: -384, width: 1440, height: 2530),
        NSRect(x: -1024, y: -720, width: 1024, height: 720),
        NSRect(x: 0, y: 1080, width: 640, height: 360)
    ] {
        let corner = CameraPreview.frame(in: visible, onMain: true)
        precondition(visible.contains(corner) && corner.minX == visible.minX && corner.maxY == visible.maxY)
        precondition(abs(corner.width / corner.height - 16.0 / 9) < 0.0001)
        let frame = CameraPreview.frame(in: visible)
        precondition(visible.contains(frame) && frame.midX == visible.midX)
        precondition(abs(frame.width / frame.height - 16.0 / 9) < 0.0001)
    }
    print("PASS  Preview shortcut and main upper-left or secondary centered 16:9 framing")
}
