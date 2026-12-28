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
        session.commitConfiguration()
        try Task.checkCancellation()
        do { try source.start(session) }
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
    private let transcript = TranscriptPanel()
    private var narration: PreviewTranscript.Summary?
    private var idle = false
    private var onMain: Bool

    init(captured: CGDirectDisplayID, onMain: Bool) {
        self.onMain = onMain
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

    static func target(_ displays: [CGDirectDisplayID], main: CGDirectDisplayID, captured: CGDirectDisplayID,
                       onMain: Bool = false) -> CGDirectDisplayID? {
        if onMain { return displays.first { $0 == main } }
        return displays.first { $0 != main && $0 != captured }
    }

    static func frame(in visible: NSRect, onMain: Bool = false) -> NSRect {
        let width = min(onMain ? 640 : 864, visible.width * 0.8, visible.height * 0.8 * 16 / 9)
        let height = width * 9 / 16
        if onMain {
            return NSRect(x: visible.minX, y: visible.maxY - height, width: width, height: height)
        }
        return NSRect(x: visible.midX - width / 2, y: visible.maxY - height - min(32, visible.height * 0.05),
                      width: width, height: height)
    }

    private var destination: NSScreen? {
        let candidates = NSScreen.screens.compactMap { screen -> (CGDirectDisplayID, NSScreen)? in
            guard let id = screen.deviceDescription[NSDeviceDescriptionKey("NSScreenNumber")] as? CGDirectDisplayID,
                  CGDisplayMirrorsDisplay(id) == kCGNullDirectDisplay else { return nil }
            return (id, screen)
        }
        let target = Self.target(candidates.map { $0.0 }, main: CGMainDisplayID(), captured: captured, onMain: onMain)
        return candidates.first { $0.0 == target }?.1
    }

    func switchDisplay() {
        guard idle else { return }
        onMain.toggle()
        guard let screen = destination else {
            onMain.toggle()
            print("No other preview display available.")
            return
        }
        refresh()
        if panel.isVisible { print("Camera preview on \(screen.localizedName).") }
    }

    func show(narration: PreviewTranscript.Summary?) {
        self.narration = narration
        idle = true
        refresh()
    }

    func hide() async {
        idle = false
        refresh()
        await transition?.value
    }

    private func showTranscript(on screen: NSScreen) {
        guard let narration else { transcript.hide(); return }
        transcript.show(narration, project: RecordCLI.projectDir, below: panel.frame, in: screen.visibleFrame)
    }

    @objc private func refresh() {
        guard idle, let screen = destination else {
            transcript.hide()
            panel.orderOut(nil)
            if idle { print("Preview off. Press ⌃⌥⇧⌘P to try the other display.") }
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
        panel.setFrame(Self.frame(in: screen.visibleFrame, onMain: onMain), display: true)
        if panel.isVisible { showTranscript(on: screen) }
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
                guard !Task.isCancelled, let screen = destination else { return }
                panel.setFrame(Self.frame(in: screen.visibleFrame, onMain: onMain), display: true)
                panel.orderFrontRegardless()
                showTranscript(on: screen)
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
