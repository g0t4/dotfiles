import AppKit
import AVFoundation

// The preview owns only a video input. Keep blocking session operations off
// the main thread and release the device before the take opens its camera.
private final class PreviewFeed: @unchecked Sendable {
    let session = AVCaptureSession()

    func start() async throws {
        guard await AVCaptureDevice.requestAccess(for: .video) else { throw RecorderError("Camera permission denied") }
        try Task.checkCancellation()
        let source = try Camera.source()
        let input = try AVCaptureDeviceInput(device: source.device)
        guard session.canAddInput(input) else { throw RecorderError("Cannot open Cam Link preview") }
        session.beginConfiguration()
        session.addInput(input)
        do { try source.configure() }
        catch { session.commitConfiguration(); throw error }
        session.commitConfiguration()
        try Task.checkCancellation()
        session.startRunning()
        do { try source.verify() }
        catch { session.stopRunning(); throw error }
        guard session.isRunning else { throw RecorderError("Cam Link preview did not start") }
    }

    func stop() async {
        if session.isRunning { session.stopRunning() }
    }
}

@MainActor
final class CameraPreview: NSObject {
    private let captured: CGDirectDisplayID
    private let panel = NSPanel(contentRect: .zero, styleMask: [.borderless, .nonactivatingPanel],
                                backing: .buffered, defer: false)
    private var feed: PreviewFeed?
    private var transition: Task<Void, Never>?
    private var idle = false

    init(captured: CGDirectDisplayID) {
        self.captured = captured
        super.init()
        panel.title = "Slop Recorder Camera"
        panel.backgroundColor = .black
        panel.level = .floating
        panel.collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary]
        panel.hidesOnDeactivate = false
        panel.isMovable = false
        NotificationCenter.default.addObserver(self, selector: #selector(refresh),
            name: NSApplication.didChangeScreenParametersNotification, object: nil)
    }

    static func target(_ displays: [CGDirectDisplayID], main: CGDirectDisplayID, captured: CGDirectDisplayID) -> CGDirectDisplayID? {
        displays.first { $0 != main && $0 != captured }
    }

    static func frame(in visible: NSRect) -> NSRect {
        let width = min(864, visible.width * 0.8, visible.height * 0.8 * 16 / 9)
        let height = width * 9 / 16
        return NSRect(x: visible.midX - width / 2, y: visible.maxY - height - min(32, visible.height * 0.05),
                      width: width, height: height)
    }

    private var secondary: NSScreen? {
        let candidates = NSScreen.screens.compactMap { screen -> (CGDirectDisplayID, NSScreen)? in
            guard let id = screen.deviceDescription[NSDeviceDescriptionKey("NSScreenNumber")] as? CGDirectDisplayID,
                  CGDisplayMirrorsDisplay(id) == kCGNullDirectDisplay else { return nil }
            return (id, screen)
        }
        let target = Self.target(candidates.map { $0.0 }, main: CGMainDisplayID(), captured: captured)
        return candidates.first { $0.0 == target }?.1
    }

    func show() {
        idle = true
        refresh()
    }

    func hide() async {
        idle = false
        refresh()
        await transition?.value
    }

    @objc private func refresh() {
        guard idle, let screen = secondary else {
            panel.orderOut(nil)
            if idle { print("Preview off. No separate display.") }
            guard let feed else { return }
            self.feed = nil
            let pending = transition
            pending?.cancel()
            transition = Task {
                await pending?.value
                await feed.stop()
                panel.contentView?.layer = nil
            }
            return
        }
        panel.setFrame(Self.frame(in: screen.visibleFrame), display: true)
        guard feed == nil else { return }
        let next = PreviewFeed()
        feed = next
        let pending = transition
        transition = Task {
            await pending?.value
            guard !Task.isCancelled else { return }
            let layer = AVCaptureVideoPreviewLayer(session: next.session)
            layer.videoGravity = .resizeAspect
            panel.contentView?.layer = layer
            panel.contentView?.wantsLayer = true
            do {
                try await next.start()
                guard !Task.isCancelled, let screen = secondary else { return }
                panel.setFrame(Self.frame(in: screen.visibleFrame), display: true)
                panel.orderFrontRegardless()
                print("Camera preview on \(screen.localizedName).")
            } catch {
                guard !Task.isCancelled else { return }
                panel.contentView?.layer = nil
                feed = nil
                print("WARN  Camera preview unavailable. \(error.localizedDescription)")
            }
        }
    }
}
