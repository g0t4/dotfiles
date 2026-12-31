import ScreenCaptureKit
import AVFoundation
import AppKit
import Carbon.HIToolbox
import CoreGraphics
import CoreMedia
import Foundation

// Screen, microphone and timer callbacks share a serial queue. Stop drains
// that queue before finalizing the writer and exporting the sidecars.
final class Recorder: NSObject, SCStreamOutput, SCStreamDelegate, @unchecked Sendable {
    let queue = DispatchQueue(label: "slop-recorder.media", qos: .userInitiated)
    private var health = FrameHealth()
    private var closed = false
    private var camera: Camera?
    private let dir: URL
    private var videoURL: URL { dir.appendingPathComponent("nocursor.mov") }
    private var cursorsDir: URL { dir.appendingPathComponent("cursors") }
    private var retakes: [Double] = []
    var retakeSeconds: [Double] { queue.sync { retakes } }
    private var clicks: [[String: Any]] = []
    private var writer: AVAssetWriter!
    private var input: AVAssetWriterInput!
    private var audioInput: AVAssetWriterInput!
    private var started = false
    private let geometry: ScreenGeometry
    private var clockOrigin: CFTimeInterval = 0
    // Raw (untouched) pts of the very first video sample -- used to rebase
    // microphone sample timestamps onto the same elapsed-from-zero timeline
    // the ticker fabricates for video. Both come from the same SCStream/host
    // clock, so this is a safe shared origin even though video timestamps
    // are otherwise entirely ticker-driven, not tied to raw capture pts.
    private var firstFrameRawPTS: CMTime?
    private var cursorSamples: [(t: Double, x: Double, y: Double, cursor: String)] = []

    // AppKit's system cursor is deprecated. If unavailable, retain the
    // previous shape, falling back to an arrow for the first sample.
    private var lastCursorObject: NSCursor?
    private var lastCursorId = "c0"
    private var knownCursorPNGs: [Data: String] = [:]
    private var cursorMeta: [String: [String: Any]] = [:]
    // The 30 Hz output timer reuses the last frame while the display is idle.
    private var latestFrame: CMSampleBuffer?
    private var ticker: DispatchSourceTimer?

    private let test: Bool
    private let captureMic: Bool
    private var liveMic = LiveMic()
    private var lastMicTime: Double?
    private var lastTickTime: Double?
    private let mode: RecordingMode
    init(dir: URL, geometry: ScreenGeometry, test: Bool = false, mode: RecordingMode = .screen, full: Bool = false) {
        self.dir = dir
        self.geometry = geometry
        health.screen = geometry
        self.test = test
        self.mode = mode
        captureMic = !test || full
        health.expectsMic = captureMic
    }


    func liveStats() async -> LiveStats {
        await withCheckedContinuation { continuation in
            queue.async {
                let now = CACurrentMediaTime()
                var stats = LiveStats()
                stats.screen = self.health.outputDrops + self.health.sourceInterruptions
                stats.frames = self.health.accepted
                stats.mic = self.liveMic.gaps + self.health.micFailures
                stats.micSilent = self.liveMic.silent
                stats.micUnsupported = self.liveMic.unsupported
                if self.started && now - (self.lastMicTime ?? self.clockOrigin) > 0.3 { stats.issue = "Mic stalled" }
                if self.started && now - (self.lastTickTime ?? self.clockOrigin) > 0.3 { stats.issue = "Screen stalled" }
                if let camera = self.camera { camera.addStats(to: &stats) }
                continuation.resume(returning: stats)
            }
        }
    }

    func offset(at time: CFTimeInterval) -> Double? {
        queue.sync { started && !closed ? max(0, time - clockOrigin) : nil }
    }

    func flagRetake(at time: CFTimeInterval) {
        queue.async {
            guard self.started, !self.closed, time >= self.clockOrigin else { return }
            let offset = time - self.clockOrigin
            self.retakes.append(offset)
            print(String(format: "🚩 %@  retake at %.3f s", self.dir.lastPathComponent, offset))
        }
    }

    func logClick(button: String, down: Bool, time: Double, point: CGPoint) {
        queue.async {
            guard self.started, !self.closed, time >= self.clockOrigin else { return }
            let point = self.geometry.position(point)
            self.clicks.append(["button": button, "down": down, "t": time - self.clockOrigin,
                                "x": point.x, "y": point.y])
        }
    }

    func setup(width: Int, height: Int) throws {
        writer = try AVAssetWriter(outputURL: videoURL, fileType: .mov)
        let settings: [String: Any] = [
            AVVideoCodecKey: AVVideoCodecType.h264,
            AVVideoWidthKey: width,
            AVVideoHeightKey: height,
        ]
        input = AVAssetWriterInput(mediaType: .video, outputSettings: settings)
        input.expectsMediaDataInRealTime = true
        guard writer.canAdd(input) else { throw RecorderError("Cannot add video track") }
        writer.add(input)

        if !captureMic { return }

        // nil outputSettings = passthrough: the mic's native format (whatever
        // SCStreamOutputTypeMicrophone actually delivers -- not necessarily a
        // fixed sample rate/channel count we'd have to guess up front) is
        // written as-is rather than requiring us to pre-declare AAC settings
        // that might not match.
        audioInput = AVAssetWriterInput(mediaType: .audio, outputSettings: nil)
        audioInput.expectsMediaDataInRealTime = true
        guard writer.canAdd(audioInput) else { throw RecorderError("Cannot add microphone track") }
        writer.add(audioInput)
    }

    func stream(_ stream: SCStream, didOutputSampleBuffer sampleBuffer: CMSampleBuffer, of type: SCStreamOutputType) {
        guard !closed else { return }
        guard sampleBuffer.isValid else { return }
        switch type {
        case .screen: handleVideoSample(sampleBuffer)
        case .microphone: handleMicSample(sampleBuffer)
        default: break
        }
    }

    private func handleVideoSample(_ sampleBuffer: CMSampleBuffer) {
        guard
            let attachmentsArray = CMSampleBufferGetSampleAttachmentsArray(sampleBuffer, createIfNecessary: false) as? [[SCStreamFrameInfo: Any]],
            let attachments = attachmentsArray.first,
            let statusRaw = attachments[.status] as? Int,
            let status = SCFrameStatus(rawValue: statusRaw)
        else { return }
        if status == .blank || status == .suspended {
            health.sourceInterruptions += 1
        }
        guard status == .complete else { return }
        latestFrame = sampleBuffer
        if !started && health.writerError == nil {
            guard writer.startWriting() else {
                health.writerError = writer.error?.localizedDescription ?? "Cannot start writer"
                return
            }
            started = true
            writer.startSession(atSourceTime: .zero)
            clockOrigin = CACurrentMediaTime()
            firstFrameRawPTS = sampleBuffer.presentationTimeStamp
            camera?.begin(at: sampleBuffer.presentationTimeStamp)
            tick(slot: 0)
            startTicker()
        }
    }

    private func handleMicSample(_ sampleBuffer: CMSampleBuffer) {
        guard started, let firstFrameRawPTS else { return }

        if test {
            liveMic.observe(sampleBuffer)
            lastMicTime = CACurrentMediaTime()
        }
        // Retime relative to the *raw* pts of the first video frame, not our
        // fabricated ticker-based video clock -- mic and screen samples share
        // one underlying SCStream host clock, so this keeps audio in sync
        // with real elapsed time without depending on the ticker's own
        // (slightly jittery, fixed-cadence) timestamps.
        let elapsed = CMSampleBufferGetPresentationTimeStamp(sampleBuffer).seconds - firstFrameRawPTS.seconds
        guard elapsed >= 0 else { return }

        // A single CMSampleTimingInfo entry applies its `duration` to EACH
        // sample in the buffer uniformly, not to the buffer as a whole --
        // audio buffers pack many samples per buffer, so this must be the
        // per-sample duration or the track's total duration ends up
        // inflated by roughly the sample count per buffer.
        let numSamples = CMSampleBufferGetNumSamples(sampleBuffer)
        guard numSamples > 0 else { return }
        let perSampleDuration = CMTimeMultiplyByRatio(CMSampleBufferGetDuration(sampleBuffer), multiplier: 1, divisor: Int32(numSamples))

        var timing = CMSampleTimingInfo(
            duration: perSampleDuration,
            presentationTimeStamp: CMTime(seconds: elapsed, preferredTimescale: 48000),
            decodeTimeStamp: .invalid
        )
        var retimed: CMSampleBuffer?
        let status = CMSampleBufferCreateCopyWithNewTiming(
            allocator: kCFAllocatorDefault,
            sampleBuffer: sampleBuffer,
            sampleTimingEntryCount: 1,
            sampleTimingArray: &timing,
            sampleBufferOut: &retimed
        )
        if status == noErr, let retimed, audioInput.isReadyForMoreMediaData, audioInput.append(retimed) {
            health.micBuffers += 1
        } else {
            health.micFailures += 1
        }
    }

    private func startTicker() {
        let t = DispatchSource.makeTimerSource(flags: .strict, queue: queue)
        let period = 1.0 / Double(FrameHealth.fps)
        let untilNext = max(0, period - (CACurrentMediaTime() - clockOrigin))
        t.schedule(deadline: .now() + untilNext, repeating: period, leeway: .milliseconds(1))
        t.setEventHandler { [weak self] in
            guard let self, let timer = self.ticker else { return }
            // Count actual timer expirations. Rounding the callback's arrival
            // time can turn an 18 ms delay into a fictitious skipped frame.
            let elapsedTicks = max(1, Int(timer.data))
            self.tick(slot: self.health.expected + elapsedTicks - 1)
        }
        ticker = t
        t.resume()
    }

    private func tick(slot: Int) {
        guard !closed, let frame = latestFrame else { return }
        let time = CMTime(value: Int64(slot), timescale: FrameHealth.fps)
        let result = writeFrame(frame, at: time)
        health.record(slot: slot, result: result)
        if test { lastTickTime = CACurrentMediaTime() }
        if test { return }
        let loc = geometry.position(CGEvent(source: nil)?.location ?? .zero)
        let cursorId = resolveCursorId(NSCursor.currentSystem)
        cursorSamples.append((t: time.seconds, x: loc.x, y: loc.y, cursor: cursorId))
    }

    private func writeFrame(_ frame: CMSampleBuffer, at time: CMTime) -> FrameHealth.Result {
        guard input.isReadyForMoreMediaData else { return .busy }
        var timing = CMSampleTimingInfo(
            duration: CMTime(value: 1, timescale: FrameHealth.fps),
            presentationTimeStamp: time,
            decodeTimeStamp: .invalid
        )
        var retimed: CMSampleBuffer?
        let status = CMSampleBufferCreateCopyWithNewTiming(
            allocator: kCFAllocatorDefault,
            sampleBuffer: frame,
            sampleTimingEntryCount: 1,
            sampleTimingArray: &timing,
            sampleBufferOut: &retimed
        )
        guard status == noErr, let retimed else { return .timingError }
        return input.append(retimed) ? .accepted : .rejected
    }

    private func resolveCursorId(_ systemCursor: NSCursor?) -> String {
        if systemCursor == nil && lastCursorObject != nil { return lastCursorId }
        let cursor = systemCursor ?? .arrow
        if cursor === lastCursorObject { return lastCursorId }

        let image = cursor.image
        guard
            let bitmap = geometry.cursor(image),
            let png = bitmap.representation(using: .png, properties: [:])
        else {
            if lastCursorObject == nil && cursor !== NSCursor.arrow { return resolveCursorId(.arrow) }
            return lastCursorId
        }

        lastCursorObject = cursor
        if let existingId = knownCursorPNGs[png] {
            lastCursorId = existingId
            return existingId
        }

        let id = "c\(knownCursorPNGs.count)"
        knownCursorPNGs[png] = id
        do { try png.write(to: cursorsDir.appendingPathComponent("\(id).png")) }
        catch { health.streamError = error.localizedDescription }
        let hotspot = geometry.hotspot(cursor.hotSpot)
        cursorMeta[id] = [
            "width": bitmap.pixelsWide,
            "height": bitmap.pixelsHigh,
            "hotspotX": hotspot.x,
            "hotspotY": hotspot.y,
        ]
        lastCursorId = id
        return id
    }

    func stream(_ stream: SCStream, didStopWithError error: Error) {
        queue.async { if !self.closed { self.health.streamError = error.localizedDescription } }
    }

    func finish(stopTime: Double, stopError: String?) async throws -> FrameHealth {
        queue.sync {
            closed = true
            ticker?.cancel()
            ticker = nil
            if let stopError { health.streamError = stopError }
            if started {
                health.end(at: stopTime - clockOrigin)
                input.markAsFinished()
                audioInput?.markAsFinished()
            }
        }
        if let camera {
            health.camera = await camera.finish(duration: Double(health.expected) / Double(FrameHealth.fps))
        }
        if writer.status == .writing { await writer.finishWriting() }
        if writer.status == .completed {
            do { try await health.verify(videoURL) }
            catch { health.verificationError = error.localizedDescription }
        } else {
            health.writerError = writer.error?.localizedDescription ?? health.writerError ?? "No complete video"
        }

        let encoder = JSONEncoder()
        encoder.outputFormatting = [.prettyPrinted, .sortedKeys]
        try encoder.encode(health).write(to: dir.appendingPathComponent("frames.json"), options: .atomic)
        if test { return health }
        let positions = cursorSamples.map { ["t": $0.t, "x": $0.x, "y": $0.y, "cursor": $0.cursor] as [String: Any] }
        for (name, data) in [("cursor.json", positions as Any), ("cursors/manifest.json", cursorMeta), ("clicks.json", clicks)] {
            try JSONSerialization.data(withJSONObject: data).write(to: dir.appendingPathComponent(name), options: .atomic)
        }
        return health
    }
}

// One take = one full Recorder + SCStream lifecycle, from an Option+P "start"
// press to the next Option+P (or Ctrl+C) "stop". No mid-file pause/resume --
// AVAssetWriter/SCStream don't support that cleanly, and separate files per
// take is the more useful shape anyway (natural editing/insert boundaries).
struct ActiveTake {
    let recorder: Recorder
    let stream: SCStream
    let index: Int
    let dirName: String
    let startedAtWall: Date
    let startedAtSessionSec: Double
}

extension Recorder {
    func start(filter: SCContentFilter) async throws -> SCStream {
        let width = geometry.width, height = geometry.height
        try setup(width: width, height: height)
        let config = SCStreamConfiguration()
        config.captureResolution = .best
        config.width = width
        config.height = height
        config.showsCursor = false
        config.pixelFormat = kCVPixelFormatType_32BGRA
        // Sample changes up to twice per output interval so independent display
        // and timer phases are less likely to miss a short-lived change.
        config.minimumFrameInterval = CMTime(value: 1, timescale: FrameHealth.fps * 2)
        config.queueDepth = 5
        config.captureMicrophone = captureMic
        if test {
            config.ignoreShadowsSingleWindow = true
            config.scalesToFit = true
            config.destinationRect = CGRect(x: 0, y: 0, width: width, height: height)
        }

        let stream = SCStream(filter: filter, configuration: config, delegate: self)
        try stream.addStreamOutput(self, type: .screen, sampleHandlerQueue: queue)
        if captureMic { try stream.addStreamOutput(self, type: .microphone, sampleHandlerQueue: queue) }
        if mode != .screen {
            print("Opening Cam Link 4K at 1080p30 \(CameraPixels.selected.description), ProRes 422 LT…")
            camera = try await Camera.open(dir: dir, includeHDMI: mode == .clap)
        }
        do { try await stream.startCapture() }
        catch { camera?.cancel(); throw error }
        return stream
    }

    func stop(_ stream: SCStream) async throws -> FrameHealth {
        let stopTime = CACurrentMediaTime()
        var stopError: String?
        do { try await stream.stopCapture() } catch { stopError = error.localizedDescription }
        return try await finish(stopTime: stopTime, stopError: stopError)
    }
}

// Run at most one analysis at a time, independent of the capture queues.
// Keep stdout attached to the recorder so a warning survives an AFK break.
struct ClickChecks: Sendable {
    let script: String
    private let queue = DispatchQueue(label: "slop-recorder.declick", qos: .background)

    func enqueue(_ dir: URL) {
        queue.async {
            let job = Process()
            job.executableURL = URL(fileURLWithPath: self.script)
            job.arguments = ["--check", dir.appendingPathComponent("nocursor.mov").path]
            job.standardInput = FileHandle.nullDevice
            job.qualityOfService = .background
            job.environment = ProcessInfo.processInfo.environment.merging([
                "OPENBLAS_NUM_THREADS": "1", "VECLIB_MAXIMUM_THREADS": "1", "OMP_NUM_THREADS": "1"
            ]) { _, value in value }
            do {
                try job.run()
                job.waitUntilExit()
                if job.terminationStatus == 0 { return }
            } catch {
                print("Declick  \(error.localizedDescription)")
            }
            print("WARN  \(dir.lastPathComponent)  Declick failed. Check the audio manually.")
        }
    }

    func drain() async {
        await withCheckedContinuation { done in queue.async { done.resume() } }
    }
}

enum TakeAction: String, CaseIterable {
    case toggle, love, maybe, trash, production, preview, retake, ask, jot

    var key: UInt32 {
        switch self {
        case .toggle, .preview: UInt32(kVK_ANSI_P)
        case .jot: UInt32(kVK_ANSI_J)
        case .ask: UInt32(kVK_ANSI_A)
        case .love: UInt32(kVK_ANSI_L)
        case .maybe: UInt32(kVK_ANSI_M)
        case .trash: UInt32(kVK_ANSI_T)
        case .retake: UInt32(kVK_ANSI_R)
        case .production: UInt32(kVK_ANSI_N)
        }
    }

    var modifiers: UInt32 {
        self == .toggle ? UInt32(optionKey) : UInt32(controlKey | optionKey | shiftKey | cmdKey)
    }

    // Record and preview both use P with different modifiers.
    var hotKeyID: UInt32 { (modifiers << 8) | key }
    var label: String? { self == .toggle || self == .preview || self == .retake || self == .ask || self == .jot ? nil : rawValue }
    var skipsDeclick: Bool { self == .trash || self == .production }
    var shortcut: String {
        if self == .toggle { return "⌥P" }
        return "⌃⌥⇧⌘" + (self == .production ? "N" : rawValue.prefix(1).uppercased())
    }
}

enum RecordingMode: String {
    case screen = "--screen"
    case camera = "--camera"
    case clap = "--clap-trap"
}

#if !TESTING
@main
#endif
@MainActor
struct RecordCLI {
    static var companion: RecordingCompanion?
    static let checks = ProcessInfo.processInfo.environment["SLOP_DECLICK"].map { ClickChecks(script: $0) }
    static var sigintSource: DispatchSourceSignal?
    static var hotKeys: [EventHotKeyRef] = []
    static var held = Set<TakeAction>()
    static var clickMonitor: Any?
    static var mode = RecordingMode.screen
    static var arguments = Array(CommandLine.arguments.dropFirst())
    static var session: RecordingSession!
    static var projectDir: URL { session.directory }
    static var display: SCDisplay!
    static var preview: CameraPreview?
    static var processStartedAt: CFTimeInterval = 0
    static var currentTake: ActiveTake?
    static var isToggling = false
    static var quitting = false
    static var failed = false

    static func main() {
        setbuf(stdout, nil)
        let app = NSApplication.shared
        app.setActivationPolicy(.prohibited)
        Task { @MainActor in
            do {
                if let flag = arguments.first, let selected = RecordingMode(rawValue: flag) {
                    mode = selected
                    arguments.removeFirst()
                }
                if arguments.first == "--test" || arguments.first == "--test-all" {
                    let full = arguments.first == "--test-all"
                    let seconds = full ? Int(arguments.dropFirst().first ?? "") ?? 0 : 4
                    guard (4...600).contains(seconds) else { throw RecorderError("Test duration must be 4–600 seconds") }
                    let save = arguments.contains("--save-setup")
                    let before = try Setup.current()
                    before.show()
                    let warnings = try before.reportChanges()
                    if full && !before.problems.isEmpty {
                        throw RecorderError("Resolve the hardware warnings before the full test.")
                    }
                    try await LiveTest.run(mode: full ? .clap : mode, seconds: seconds, full: full)
                    guard try Setup.current() == before else { throw RecorderError("Setup changed during the test. Check connections.") }
                    if full && save { try before.save() }
                    else if warnings { throw RecorderError("Review setup warnings. To accept a change, use --test-all --save-setup.") }
                    print("PASS  Test completed.")
                    exit(0)
                }
                do { _ = try Setup.current().reportChanges() }
                catch { print("WARN  Could not compare setup: \(error.localizedDescription)") }
                try await run()
            } catch {
                report(error.localizedDescription)
                exit(1)
            }
        }
        app.run()
    }

    static func report(_ message: String) {
        failed = true
        FileHandle.standardError.write(Data("FAIL  \(message)\n".utf8))
    }

    static func run() async throws {
        guard arguments.count == 1 else { throw RecorderError("Expected a project directory") }
        session = try RecordingSession(URL(fileURLWithPath: arguments[0], isDirectory: true))
        let content = try await SCShareableContent.excludingDesktopWindows(false, onScreenWindowsOnly: true)
        guard let main = content.displays.first(where: { $0.displayID == CGMainDisplayID() }) else {
            throw RecorderError("Cannot find the main display")
        }
        display = main
        processStartedAt = CACurrentMediaTime() - session.elapsed

        var events = [kEventHotKeyPressed, kEventHotKeyReleased].map {
            EventTypeSpec(eventClass: OSType(kEventClassKeyboard), eventKind: UInt32($0))
        }
        let target = GetApplicationEventTarget()
        let handler = InstallEventHandler(target, { _, event, _ in
            var id = EventHotKeyID()
            guard let event,
                  GetEventParameter(event, EventParamName(kEventParamDirectObject), EventParamType(typeEventHotKeyID),
                                    nil, MemoryLayout<EventHotKeyID>.size, nil, &id) == noErr,
                  id.signature == 0x534C4F50,
                  let action = TakeAction.allCases.first(where: { $0.hotKeyID == id.id })
            else { return OSStatus(eventNotHandledErr) }
            let down = GetEventKind(event) == UInt32(kEventHotKeyPressed)
            let time = GetEventTime(event)
            Task { @MainActor in await RecordCLI.handle(action, down: down, time: time) }
            return noErr
        }, events.count, &events, nil, nil)
        guard handler == noErr else { throw RecorderError("Cannot install recorder shortcuts") }
        let usePreview = mode != .screen && ProcessInfo.processInfo.environment["SLOP_NO_PREVIEW"] != "1"
        let talk = ProcessInfo.processInfo.environment["SLOP_TALK"] == "1"
        for action in TakeAction.allCases where usePreview || action != .preview {
            if (action == .ask || action == .jot) && !talk { continue }
            var ref: EventHotKeyRef?
            let id = EventHotKeyID(signature: 0x534C4F50, id: action.hotKeyID)
            guard RegisterEventHotKey(action.key, action.modifiers, id, target, 0, &ref) == noErr, let ref
            else { throw RecorderError("Failed to register \(action.shortcut) for \(action.rawValue)") }
            hotKeys.append(ref)
        }

        clickMonitor = NSEvent.addGlobalMonitorForEvents(matching: [
            .leftMouseDown, .rightMouseDown, .otherMouseDown, .leftMouseUp, .rightMouseUp, .otherMouseUp
        ]) { event in
            guard let take = currentTake, let point = event.cgEvent?.location else { return }
            let button = event.buttonNumber == 0 ? "left" : event.buttonNumber == 1 ? "right" : "other"
            let down = [.leftMouseDown, .rightMouseDown, .otherMouseDown].contains(event.type)
            take.recorder.logClick(button: button, down: down, time: event.timestamp, point: point)
        }

        signal(SIGINT, SIG_IGN)
        let source = DispatchSource.makeSignalSource(signal: SIGINT, queue: .main)
        sigintSource = source
        source.setEventHandler {
            Task { @MainActor in
                quitting = true
                if !isToggling { await quit() }
            }
        }
        source.resume()
        if talk {
            companion = RecordingCompanion()
            companion?.index(session.takes, in: projectDir)
            print("Hold ⌃⌥⇧⌘J for an editor note. Release to save.")
            print("⌃⌥⇧⌘A asks the local assistant. Press again to send, or interrupt a reply.")
        }
        if usePreview {
            let onMain = ProcessInfo.processInfo.environment["SLOP_PREVIEW_MAIN"] == "1"
            preview = CameraPreview(captured: main.displayID, onMain: onMain)
            print("⌃⌥⇧⌘P switches preview displays between takes.")
            showPreview()
        }
        print("Project: \(projectDir.path)")
        print("Next: \(session.nextName)")
        let screen = ScreenGeometry(display: main)
        print("Main display \(screen.width)×\(screen.height) at 30 fps, default microphone.")
        if mode != .screen { print("Camera: Cam Link 4K 1080p30 \(CameraPixels.selected.description). HDMI audio: \(mode == .clap ? "on" : "off").") }
        print("⌥P starts a take or pauses without a label. Ctrl+C finishes the session.")
        print("⌃⌥⇧⌘R flags a retake and keeps recording.")
        print("Stop and label   ⌃⌥⇧⌘L love   ⌃⌥⇧⌘M maybe   ⌃⌥⇧⌘T trash   ⌃⌥⇧⌘N production note")
    }

    static func showPreview() {
        let last = PreviewTranscript.latest(session.takes)
        preview?.show(narration: last)
    }

    static func quit() async {
        let pendingNotes = companion?.close()
        companion = nil
        isToggling = true
        if let take = currentTake { await stop(take) }
        await preview?.hide()
        for key in hotKeys { UnregisterEventHotKey(key) }
        await pendingNotes?.value
        await checks?.drain()
        print("Finished \(session.takes.count) take(s).")
        exit(failed ? 1 : 0)
    }

    static func handle(_ action: TakeAction, down: Bool, time: CFTimeInterval = CACurrentMediaTime()) async {
        if !down {
            held.remove(action)
            if action == .jot { companion?.releaseNote() }
            return
        }
        guard held.insert(action).inserted, !isToggling, !quitting else { return }
        if action == .ask || action == .jot {
            let last = session.takes.last
            let anchor = NoteAnchor(index: currentTake?.index ?? last?["index"] as? Int,
                                    seconds: currentTake?.recorder.offset(at: time),
                                    duringTake: currentTake != nil)
            companion?.toggle(anchor, note: action == .jot)
            return
        }
        if action == .retake {
            currentTake?.recorder.flagRetake(at: time)
            return
        }
        if action == .preview {
            if currentTake == nil { preview?.switchDisplay() }
            return
        }
        guard currentTake != nil || action == .toggle else { return }
        isToggling = true
        if let take = currentTake { await stop(take, action: action) }
        else {
            await preview?.hide()
            do { try await start() }
            catch { report(error.localizedDescription) }
        }
        isToggling = false
        if quitting { await quit() }
        else if currentTake == nil { showPreview() }
    }

    static func start() async throws {
        let (index, dir) = try session.reserve()
        let name = dir.lastPathComponent
        try FileManager.default.createDirectory(at: dir.appendingPathComponent("cursors"), withIntermediateDirectories: false)
        let recorder = Recorder(dir: dir, geometry: ScreenGeometry(display: display), mode: mode)
        let filter = SCContentFilter(display: display, excludingWindows: [])
        let stream = try await recorder.start(filter: filter)
        currentTake = ActiveTake(recorder: recorder, stream: stream, index: index, dirName: name,
                                 startedAtWall: Date(), startedAtSessionSec: CACurrentMediaTime() - processStartedAt)
        print("Recording \(name). ⌥P to pause or use a label to stop.")
    }

    static func stop(_ take: ActiveTake, action: TakeAction = .toggle) async {
        currentTake = nil
        let stopped = CACurrentMediaTime() - processStartedAt
        var ok = false
        do {
            let health = try await take.recorder.stop(take.stream)
            ok = health.ok
            if ok { print("PASS  \(take.dirName)  \(health.summary)") }
            else { report("\(take.dirName)  \(health.summary)") }
        } catch { report(error.localizedDescription) }

        saveTake(take.dirName, action: action, retakes: take.recorder.retakeSeconds, metadata: [
            "index": take.index, "ok": ok,
            "startedAt": ISO8601DateFormatter().string(from: take.startedAtWall),
            "startedAtSessionSec": take.startedAtSessionSec, "stoppedAtSessionSec": stopped,
            "durationSec": stopped - take.startedAtSessionSec
        ])
    }

    static func saveTake(_ original: String, action: TakeAction, retakes: [Double] = [], metadata: [String: Any]) {
        var entry = metadata
        if !retakes.isEmpty { entry["retakeSeconds"] = retakes }
        var name = original
        if action == .production {
            // Keep notes in Finder order. The manifest remains authoritative if the rename fails.
            entry["excludeFromEdit"] = true
            let note = original + "-production"
            do {
                try FileManager.default.moveItem(at: projectDir.appendingPathComponent(original),
                                                 to: projectDir.appendingPathComponent(note))
                name = note
            } catch {
                report("Production note remains in \(original). Exclude it from the edit. \(error.localizedDescription)")
            }
        }
        entry["dir"] = name
        if let label = action.label {
            entry["label"] = label
            print("Marked \(name)  \(label)" + (action.skipsDeclick ? "  ·  kept files, skipped Declick" : ""))
        }
        if !action.skipsDeclick { checks?.enqueue(projectDir.appendingPathComponent(name)) }
        do {
            try session.append(entry)
            companion?.index([entry], in: projectDir)
        } catch { report(error.localizedDescription) }
    }
}
