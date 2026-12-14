import AppKit
import AVFoundation
import ScreenCaptureKit

// Each marker spans two output ticks. This allows for the independent phases
// of the display refresh and recording clocks. The writer is still held to 30.
final class PatternView: NSView {
    static let markers = 60
    var marker = 0

    var phase = 0
    var detail = false

    // A moving, full-display text workload. Each stripe is one backing pixel.
    private func drawDetail() {
        let font = NSFont.monospacedSystemFont(ofSize: 14, weight: .medium)
        let colors: [NSColor] = [.systemMint, .white, .systemOrange, .systemCyan]
        let text = "    GET /api/requests   status 200    8.31 ms   0123456789   [service-02]    "
        let line = String(repeating: text, count: 4)
        for row in 0...Int(bounds.height / 24) + 1 {
            let n = row + phase / 4
            let y = CGFloat(row * 24 - (phase % 4) * 6)
            ("  " + String(n) + line).draw(at: NSPoint(x: 0, y: y), withAttributes: [
                .font: font, .foregroundColor: colors[n % colors.count]
            ])
        }
        let pixel = 1 / (window?.backingScaleFactor ?? 1)
        let x = bounds.midX, y = bounds.height / 4
        NSColor.black.setFill()
        NSRect(x: x - 64, y: y - 32, width: 128, height: 64).fill()
        NSColor.white.setFill()
        for i in 0..<Int(32 / pixel) {
            let advance = CGFloat(i) * 2 * pixel
            NSRect(x: x - 64 + advance, y: y - 32, width: pixel, height: 64).fill()
            NSRect(x: x, y: y - 32 + advance, width: 64, height: pixel).fill()
        }
    }

    override func draw(_ dirtyRect: NSRect) {
        NSColor(calibratedWhite: 0.105, alpha: 1).setFill()
        bounds.fill()
        if detail { drawDetail() }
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
            NSRect(x: CGFloat(bit) * step + 5, y: bounds.midY - 42, width: step - 10, height: 84).fill()
        }
        NSColor.systemMint.setFill()
        NSRect(x: 0, y: 0, width: bounds.width * CGFloat(marker) / CGFloat(Self.markers), height: 6).fill()
    }
}

enum LiveTest {
    @MainActor static func run(mode: RecordingMode, seconds: Int, full: Bool) async throws {
        // An interrupted run must still remove its temporary camera and mic files.
        let interrupt = DispatchSource.makeSignalSource(signal: SIGINT, queue: .main)
        signal(SIGINT, SIG_IGN)
        var cancelled = false
        interrupt.setEventHandler { cancelled = true }
        interrupt.resume()
        defer { interrupt.cancel() }

        let fm = FileManager.default
        let dir = fm.temporaryDirectory.appendingPathComponent("slop-test-\(UUID().uuidString)")
        try fm.createDirectory(at: dir, withIntermediateDirectories: false)
        defer { try? fm.removeItem(at: dir) }
        let detail = ProcessInfo.processInfo.environment["SLOP_DETAIL"] == "1"
        guard let mainScreen = NSScreen.screens.first else { throw RecorderError("No screen") }
        let size = detail ? mainScreen.frame : NSRect(x: 0, y: 0, width: 384, height: 216)
        let panel = NSPanel(contentRect: size, styleMask: [.borderless, .nonactivatingPanel],
                            backing: .buffered, defer: false)
        let view = PatternView(frame: size)
        view.detail = detail
        panel.contentView = view
        panel.ignoresMouseEvents = true
        panel.hidesOnDeactivate = false
        panel.hasShadow = false
        if detail {
            panel.level = .normal
            panel.setFrame(size, display: true)
        } else {
            panel.level = .floating
            panel.setFrameTopLeftPoint(NSPoint(x: 14, y: mainScreen.visibleFrame.maxY - 16))
        }
        if detail { panel.orderBack(nil) } else { panel.orderFrontRegardless() }
        defer { panel.orderOut(nil) }
        panel.display()

        let content = try await SCShareableContent.excludingDesktopWindows(false, onScreenWindowsOnly: !detail)
        guard let window = content.windows.first(where: { $0.windowID == panel.windowNumber }),
              let main = content.displays.first(where: { $0.displayID == CGMainDisplayID() }) else {
            throw RecorderError("Cannot find the test window or main display")
        }
        let screen = ScreenGeometry(display: main)
        if detail {
            guard screen.width == 3840, screen.height == 2160,
                  mainScreen.convertRectToBacking(mainScreen.frame).size == CGSize(width: 3840, height: 2160) else {
                throw RecorderError("--detail needs a 3840×2160 backing surface and 4K output")
            }
            print("Full-size 4K scrolling text and one-pixel detail test.")
        }
        print("Testing \(screen.width)×\(screen.height) at 30 fps for \(seconds) seconds. Test window only, no desktop.")
        if mode == .clap { print("Testing Cam Link video and HDMI audio. Temporary capture will be discarded.") }
        if full { print("Testing MixPre microphone. Temporary media is deleted at the end.") }
        if cancelled { throw RecorderError("Test cancelled") }
        let recorder = Recorder(dir: dir, geometry: screen, test: true, mode: mode, full: full)
        let filter = detail ? SCContentFilter(display: main, including: [window])
                            : SCContentFilter(desktopIndependentWindow: window)
        let stream = try await recorder.start(filter: filter)
        let dashboard = full ? DiagnosticPanel(parent: panel, recorder: recorder, seconds: seconds) : nil
        try await Task.sleep(for: .milliseconds(300))
        let clock = ContinuousClock()
        let start = clock.now
        let count = seconds * 15
        let updates = detail ? 2 : 1
        for tick in 0..<(count * updates) {
            if cancelled { break }
            try await clock.sleep(until: start + .seconds(Double(tick) / Double(15 * updates)))
            view.phase = tick
            view.marker = (tick / updates) % PatternView.markers + 1
            view.needsDisplay = true
            view.displayIfNeeded()
        }
        if !cancelled { try await clock.sleep(until: start + .seconds(Double(seconds) + 0.2)) }
        dashboard?.close()
        let health = try await recorder.stop(stream)
        panel.orderOut(nil)
        if cancelled { throw RecorderError("Test cancelled") }
        print(health.summary)
        if dashboard?.interrupted == true { throw RecorderError("Live input stalled or microphone format unsupported") }
        let bytes = try fm.contentsOfDirectory(at: dir, includingPropertiesForKeys: [.fileSizeKey])
            .filter { $0.pathExtension == "mov" }
            .reduce(0) { $0 + ((try? $1.resourceValues(forKeys: [.fileSizeKey]).fileSize) ?? 0) }
        print(String(format: "Combined MOV writes %.2f MB/s", Double(bytes) / 1e6 * 30 / Double(max(1, health.expected))))
        let markers = try await decode(dir.appendingPathComponent("nocursor.mov"), detail: detail)
        if cancelled { throw RecorderError("Test cancelled") }
        guard health.ok, health.expected >= seconds * Int(FrameHealth.fps) else { throw RecorderError("Capture verification failed") }
        try validate(markers, expectedFrames: health.expected, expectedMarkers: count)
        print("All \(count) markers in order. All \(markers.count) output frames decoded.")
    }

    static func validate(_ markers: [Int], expectedFrames: Int, expectedMarkers: Int = PatternView.markers) throws {
        guard markers.count == expectedFrames else {
            throw RecorderError("Decoded \(markers.count) of \(expectedFrames) frames")
        }
        var last = 0
        var seen = 0
        for (frame, marker) in markers.enumerated() where marker != last {
            let next = last % PatternView.markers + 1
            guard marker == next else {
                throw RecorderError("Frame \(frame) expected marker \(next), saw \(marker)")
            }
            seen += 1
            last = marker
        }
        guard seen == expectedMarkers else { throw RecorderError("Saw \(seen) of \(expectedMarkers) markers") }
    }

    // Measure the phase-consistent difference between alternate columns/rows.
    // A 1080p intermediate averages each pair to gray, even if upscaled to 4K.
    static func stripeContrast(_ bytes: UnsafeRawPointer, stride: Int, width: Int, height: Int) -> (Int, Int) {
        let x = width / 2, y = height * 3 / 4
        var vertical = 0, horizontal = 0
        for i in 0..<64 {
            for j in 0..<64 {
                let left = (y + i - 32) * stride + (x - 96 + j) * 4
                let right = left + 128 * 4
                vertical += (j.isMultiple(of: 2) ? 1 : -1) * Int(bytes.load(fromByteOffset: left, as: UInt8.self))
                horizontal += (i.isMultiple(of: 2) ? 1 : -1) * Int(bytes.load(fromByteOffset: right, as: UInt8.self))
            }
        }
        return (abs(vertical) / 2048, abs(horizontal) / 2048)
    }

    static func decode(_ url: URL, detail: Bool = false) async throws -> [Int] {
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
            if detail && markers.count == 30 {
                guard width == 3840 && CVPixelBufferGetHeight(pixel) == 2160 else { throw RecorderError("Expected a 4K movie") }
                let (v, h) = stripeContrast(bytes, stride: CVPixelBufferGetBytesPerRow(pixel), width: width, height: 2160)
                print("One-pixel contrast at 4K   columns \(v)/255   rows \(h)/255")
                guard min(v, h) > 100 else { throw RecorderError("One-pixel detail lost in the saved video") }
            }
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
