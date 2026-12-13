import AppKit
import AVFoundation
import ScreenCaptureKit

// Each marker spans two output ticks. This allows for the independent phases
// of the display refresh and recording clocks. The writer is still held to 30.
final class PatternView: NSView {
    static let markers = 60
    var marker = 0

    override func draw(_ dirtyRect: NSRect) {
        NSColor(calibratedWhite: 0.105, alpha: 1).setFill()
        bounds.fill()
        let title = "SLOP RECORDER   /   FRAME TEST"
        title.draw(at: CGPoint(x: 24, y: 168), withAttributes: [
            .font: NSFont.monospacedSystemFont(ofSize: 13, weight: .semibold),
            .foregroundColor: NSColor.white
        ])
        let counter = String(format: "%02d / %02d", marker, Self.markers)
        counter.draw(at: CGPoint(x: 292, y: 168), withAttributes: [
            .font: NSFont.monospacedDigitSystemFont(ofSize: 14, weight: .bold),
            .foregroundColor: NSColor.systemMint
        ])
        let step = bounds.width / 8
        for bit in 0..<8 {
            // Two guard bars, six bits of marker ID.
            let lit = (0x80 | marker) & (1 << bit) != 0
            (lit ? NSColor.white : NSColor.black).setFill()
            NSRect(x: CGFloat(bit) * step + 5, y: 66, width: step - 10, height: 84).fill()
        }
        NSColor.systemMint.setFill()
        NSRect(x: 0, y: 0, width: bounds.width * CGFloat(marker) / CGFloat(Self.markers), height: 6).fill()
    }
}

enum LiveTest {
    @MainActor static func run(mode: RecordingMode) async throws {
        let fm = FileManager.default
        let dir = fm.temporaryDirectory.appendingPathComponent("slop-test-\(UUID().uuidString)")
        try fm.createDirectory(at: dir, withIntermediateDirectories: false)
        defer { try? fm.removeItem(at: dir) }
        let size = NSRect(x: 0, y: 0, width: 384, height: 216)
        let panel = NSPanel(contentRect: size, styleMask: [.borderless, .nonactivatingPanel],
                            backing: .buffered, defer: false)
        let view = PatternView(frame: size)
        panel.contentView = view
        panel.ignoresMouseEvents = true
        panel.hidesOnDeactivate = false
        panel.hasShadow = false
        panel.level = .floating
        panel.center()
        panel.orderFrontRegardless()
        defer { panel.orderOut(nil) }
        panel.display()

        let content = try await SCShareableContent.excludingDesktopWindows(false, onScreenWindowsOnly: true)
        guard let window = content.windows.first(where: { $0.windowID == panel.windowNumber }),
              let main = content.displays.first(where: { $0.displayID == CGMainDisplayID() }) else {
            throw RecorderError("Cannot find the test window or main display")
        }
        print("Testing \(main.width)×\(main.height) at 30 fps for 4 seconds. Test window, no desktop or default microphone.")
        if mode == .clap { print("Testing Cam Link video and HDMI audio. Temporary capture will be discarded.") }
        let recorder = Recorder(dir: dir, test: true, mode: mode)
        let stream = try await recorder.start(filter: SCContentFilter(desktopIndependentWindow: window),
                                              width: main.width, height: main.height)
        try await Task.sleep(for: .milliseconds(300))
        let clock = ContinuousClock()
        let start = clock.now
        for marker in 1...PatternView.markers {
            try await clock.sleep(until: start + .seconds(Double(marker - 1) / 15))
            view.marker = marker
            view.needsDisplay = true
            view.displayIfNeeded()
        }
        try await clock.sleep(until: start + .seconds(4.2))
        let health = try await recorder.stop(stream)
        panel.orderOut(nil)
        print(health.summary)
        guard health.ok, health.expected >= 120 else { throw RecorderError("Capture verification failed") }
        let markers = try await decode(dir.appendingPathComponent("nocursor.mov"))
        try validate(markers, expectedFrames: health.expected)
        print("PASS  All \(PatternView.markers) markers in order. All \(markers.count) output frames decoded.")
    }

    static func validate(_ markers: [Int], expectedFrames: Int) throws {
        guard markers.count == expectedFrames else {
            throw RecorderError("Decoded \(markers.count) of \(expectedFrames) frames")
        }
        var last = 0
        for (frame, marker) in markers.enumerated() where marker != last {
            guard marker == last + 1 else {
                throw RecorderError("Frame \(frame) expected marker \(last + 1), saw \(marker)")
            }
            last = marker
        }
        guard last == PatternView.markers else { throw RecorderError("Stopped at marker \(last) of \(PatternView.markers)") }
    }

    static func decode(_ url: URL) async throws -> [Int] {
        let asset = AVURLAsset(url: url)
        guard let track = try await asset.loadTracks(withMediaType: .video).first else {
            throw RecorderError("No test video")
        }
        let reader = try AVAssetReader(asset: asset)
        let output = AVAssetReaderTrackOutput(track: track, outputSettings: [
            kCVPixelBufferPixelFormatTypeKey as String: kCVPixelFormatType_32BGRA
        ])
        output.alwaysCopiesSampleData = false
        reader.add(output)
        guard reader.startReading() else { throw reader.error ?? RecorderError("Cannot decode test") }
        var markers = [Int]()
        while let sample = output.copyNextSampleBuffer() {
            if sample.numSamples == 0 { continue }
            guard let pixel = sample.imageBuffer else { throw RecorderError("Missing pixel buffer") }
            CVPixelBufferLockBaseAddress(pixel, .readOnly)
            defer { CVPixelBufferUnlockBaseAddress(pixel, .readOnly) }
            let width = CVPixelBufferGetWidth(pixel)
            let row = CVPixelBufferGetHeight(pixel) / 2 * CVPixelBufferGetBytesPerRow(pixel)
            guard let bytes = CVPixelBufferGetBaseAddress(pixel) else { throw RecorderError("Empty image") }
            var code = 0
            for bit in 0..<8 {
                let x = (2 * bit + 1) * width / 16
                if bytes.load(fromByteOffset: row + 4 * x, as: UInt8.self) > 127 { code |= 1 << bit }
            }
            guard code & 0xc0 == 0x80 else { throw RecorderError("Invalid test pattern \(code) on frame \(markers.count)") }
            markers.append(code & 0x3f)
        }
        guard reader.status == .completed else { throw reader.error ?? RecorderError("Decode failed") }
        return markers
    }
}
