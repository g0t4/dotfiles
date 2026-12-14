import AVFoundation
import AppKit

enum CameraPixels: String {
    case yuvs, nv12 = "420v"

    var type: OSType {
        switch self {
        case .yuvs: kCVPixelFormatType_422YpCbCr8_yuvs
        case .nv12: kCVPixelFormatType_420YpCbCr8BiPlanarVideoRange
        }
    }

    var description: String { self == .yuvs ? "yuvs (4:2:2)" : "420v (4:2:0)" }
    static let selected: CameraPixels = ProcessInfo.processInfo.environment["SLOP_NV12"] == "1" ? .nv12 : .yuvs
}

// The camera has its own clock. Check differences between adjacent timestamps
// instead of forcing them onto the phase of the screen's 30 Hz timer.
struct CameraHealth: Codable {
    let name: String
    let fps: Double
    var capturePixelFormat: String?
    var firstSeconds: Double?
    var lastSeconds: Double?
    var largestIntervalSeconds = 0.0
    var gaps = 0
    var droppedCallbacks = 0
    var rejected = 0
    var accepted = 0
    var saved = 0
    var savedFirstSeconds: Double?
    var savedLastSeconds: Double?
    var savedGaps = 0
    var expectsHDMI = false
    var hdmiBuffers = 0
    var hdmiRejected = 0
    var error: String?

    mutating func note(_ seconds: Double) {
        if let lastSeconds {
            let dt = seconds - lastSeconds
            largestIntervalSeconds = max(largestIntervalSeconds, dt)
            if dt <= 0 || dt > 1.5 / fps { gaps += 1 }
        } else { firstSeconds = seconds }
        lastSeconds = seconds
    }

    mutating func verify(_ url: URL, duration: Double) async throws {
        let asset = AVURLAsset(url: url)
        if expectsHDMI {
            guard hdmiBuffers > 0, let audio = try await asset.loadTracks(withMediaType: .audio).first,
                  try await audio.load(.timeRange).duration.seconds > 0 else {
                throw RecorderError("No Cam Link audio in camera.mov")
            }
        }
        guard let track = try await asset.loadTracks(withMediaType: .video).first else {
            throw RecorderError("No saved camera track")
        }
        let reader = try AVAssetReader(asset: asset)
        let output = AVAssetReaderTrackOutput(track: track, outputSettings: nil)
        output.alwaysCopiesSampleData = false
        reader.add(output)
        guard reader.startReading() else { throw reader.error ?? RecorderError("Cannot inspect camera track") }
        while let sample = output.copyNextSampleBuffer() {
            if sample.numSamples == 0 { continue }
            let time = sample.outputPresentationTimeStamp.seconds
            guard sample.numSamples == 1 && time.isFinite else { throw RecorderError("Invalid camera timestamps") }
            if let previous = savedLastSeconds {
                if time <= previous || time - previous > 1.5 / fps { savedGaps += 1 }
            } else { savedFirstSeconds = time }
            savedLastSeconds = time
            saved += 1
        }
        guard reader.status == .completed else { throw reader.error ?? RecorderError("Camera track read failed") }
        guard let first = firstSeconds, let savedFirst = savedFirstSeconds, let last = savedLastSeconds else {
            throw RecorderError("No camera frames saved")
        }
        guard abs(first - savedFirst) < 0.005 else { throw RecorderError("Camera start timestamp changed during save") }
        guard first <= 3 / fps, abs(duration - last) <= 4 / fps else {
            throw RecorderError(String(format: "Camera covers %.3f–%.3f s of %.3f s", first, last, duration))
        }
    }

    var ok: Bool {
        error == nil && hdmiRejected == 0 && accepted > 0 && accepted == saved && rejected == 0 &&
        droppedCallbacks == 0 && gaps == 0 && savedGaps == 0
    }

    var summary: String {
        let start = savedFirstSeconds.map { String(format: "%.1f ms", $0 * 1000) } ?? "unknown"
        let pixels = capturePixelFormat.map { " \($0)" } ?? ""
        return "Camera\(pixels) \(saved)/\(accepted) saved, first PTS \(start), source gaps \(gaps), " +
            "saved gaps \(savedGaps), dropped callbacks \(droppedCallbacks), rejected \(rejected)." +
            (expectsHDMI ? " HDMI audio buffers \(hdmiBuffers), rejected \(hdmiRejected)." : "") +
            (error.map { " " + $0 } ?? "")
    }
}

final class Camera: NSObject, AVCaptureVideoDataOutputSampleBufferDelegate, AVCaptureAudioDataOutputSampleBufferDelegate, @unchecked Sendable {
    static var videoSettings: [String: Any] {
        [AVVideoCodecKey: AVVideoCodecType.proRes422LT, AVVideoWidthKey: 1920, AVVideoHeightKey: 1080]
    }

    private let settings: Source
    private let session = AVCaptureSession()
    private let queue = DispatchQueue(label: "slop-recorder.camera", qos: .userInitiated)
    private let output = AVCaptureVideoDataOutput()
    private let hdmi = AVCaptureAudioDataOutput()
    private var hdmiInput: AVAssetWriterInput?
    private let url: URL
    private let writer: AVAssetWriter
    private let input: AVAssetWriterInput
    private var health: CameraHealth
    private var origin: CMTime?
    private var warmup: [(CMSampleBuffer, CMTime)] = []
    private var closed = false
    private var lastCallback: Double?

    func addStats(to stats: inout LiveStats) {
        queue.sync {
            stats.camera = health.gaps + health.droppedCallbacks + health.rejected
            stats.cameraFrames = health.accepted
            stats.hdmi = health.hdmiRejected
            if let lastCallback, CACurrentMediaTime() - lastCallback > 0.3 { stats.issue = "Camera stalled" }
        }
    }

    struct Source {
        let device: AVCaptureDevice
        let format: AVCaptureDevice.Format
        let rate: AVFrameRateRange

        // A converted output buffer alone does not prove the device switched.
        func verify() throws {
            let active = device.activeFormat.formatDescription
            guard active.mediaSubType.rawValue == CameraPixels.selected.type,
                  active.dimensions.width == 1920, active.dimensions.height == 1080,
                  device.activeVideoMinFrameDuration == rate.minFrameDuration,
                  device.activeVideoMaxFrameDuration == rate.minFrameDuration else {
                throw RecorderError("Cam Link did not stay at 1080p30 \(CameraPixels.selected.rawValue). Check other camera apps.")
            }
        }

        func start(_ session: AVCaptureSession) throws {
            // On macOS the session preset can reset the Cam Link to 420v at
            // 25 fps during startRunning. Keep the lock until startup finishes.
            do {
                try device.lockForConfiguration()
            } catch {
                // Another client can already be holding exactly the requested mode.
                guard (try? verify()) != nil else {
                    let reason = "Cannot set Cam Link to 1080p30 \(CameraPixels.selected.rawValue)."
                    if let pid = (error as NSError).userInfo[AVErrorPIDKey] as? NSNumber,
                       let app = NSRunningApplication(processIdentifier: pid.int32Value)?.localizedName {
                        throw RecorderError("\(reason) \(app) holds the camera settings lock. Quit \(app) and retry.")
                    }
                    throw RecorderError("\(reason) Close other camera apps and retry. " + error.localizedDescription)
                }
                session.startRunning()
                try verify()
                return
            }
            defer { device.unlockForConfiguration() }
            session.beginConfiguration()
            device.activeFormat = format
            device.activeVideoMinFrameDuration = rate.minFrameDuration
            device.activeVideoMaxFrameDuration = rate.minFrameDuration
            session.commitConfiguration()
            session.startRunning()
            try verify()
        }
    }

    static func source() throws -> Source {
        let devices = AVCaptureDevice.DiscoverySession(deviceTypes: [.external], mediaType: .video, position: .unspecified)
            .devices.filter { $0.localizedName == "Cam Link 4K" }
        guard devices.count == 1, let device = devices.first else {
            throw RecorderError("Expected one Cam Link 4K, found \(devices.count). Check USB and HDMI.")
        }
        guard let format = device.formats.first(where: {
            let desc = $0.formatDescription
            return desc.dimensions.width == 1920 && desc.dimensions.height == 1080 &&
                desc.mediaSubType.rawValue == CameraPixels.selected.type &&
                $0.videoSupportedFrameRateRanges.contains { abs($0.maxFrameRate - 30) < 0.01 }
        }), let rate = format.videoSupportedFrameRateRanges.first(where: { abs($0.maxFrameRate - 30) < 0.01 }) else {
            throw RecorderError("Cam Link does not offer 1080p30 \(CameraPixels.selected.rawValue)")
        }
        return Source(device: device, format: format, rate: rate)
    }

    init(dir: URL, includeHDMI: Bool) throws {
        settings = try Self.source()
        let device = settings.device
        health = CameraHealth(name: device.localizedName, fps: settings.rate.maxFrameRate)
        url = dir.appendingPathComponent("camera.mov")
        writer = try AVAssetWriter(outputURL: url, fileType: .mov)
        input = AVAssetWriterInput(mediaType: .video, outputSettings: Self.videoSettings)
        super.init()
        input.expectsMediaDataInRealTime = true
        input.mediaTimeScale = 60000
        guard writer.canAdd(input) else { throw RecorderError("ProRes 422 LT unavailable") }
        writer.add(input)

        let source = try AVCaptureDeviceInput(device: device)
        session.beginConfiguration()
        defer { session.commitConfiguration() }
        guard session.canAddInput(source) else { throw RecorderError("Cannot open Cam Link input") }
        session.addInput(source)
        output.alwaysDiscardsLateVideoFrames = true
        output.setSampleBufferDelegate(self, queue: queue)
        guard session.canAddOutput(output) else { throw RecorderError("Cannot capture Cam Link frames") }
        session.addOutput(output)
        if includeHDMI {
            let devices = AVCaptureDevice.DiscoverySession(deviceTypes: [.microphone, .external],
                mediaType: .audio, position: .unspecified).devices.filter { $0.localizedName == device.localizedName }
            guard devices.count == 1, let audio = devices.first else { throw RecorderError("No unique Cam Link audio input") }
            let mic = try AVCaptureDeviceInput(device: audio)
            guard session.canAddInput(mic) else { throw RecorderError("Cannot open HDMI audio") }
            session.addInput(mic)
            hdmi.setSampleBufferDelegate(self, queue: queue)
            guard session.canAddOutput(hdmi) else { throw RecorderError("Cannot capture HDMI audio") }
            session.addOutput(hdmi)
            let pcm: [String: Any] = [
                AVFormatIDKey: kAudioFormatLinearPCM, AVSampleRateKey: 48000, AVNumberOfChannelsKey: 2,
                AVLinearPCMBitDepthKey: 16, AVLinearPCMIsFloatKey: false,
                AVLinearPCMIsBigEndianKey: false, AVLinearPCMIsNonInterleaved: false
            ]
            hdmi.audioSettings = pcm
            let track = AVAssetWriterInput(mediaType: .audio, outputSettings: pcm)
            track.expectsMediaDataInRealTime = true
            guard writer.canAdd(track) else { throw RecorderError("Cannot add HDMI audio to camera.mov") }
            writer.add(track)
            hdmiInput = track
            health.expectsHDMI = true
        }
        guard output.availableVideoPixelFormatTypes.contains(CameraPixels.selected.type) else {
            throw RecorderError("AVFoundation cannot deliver \(CameraPixels.selected.rawValue) camera buffers")
        }
        output.videoSettings = [kCVPixelBufferPixelFormatTypeKey as String: CameraPixels.selected.type]
    }

    static func open(dir: URL, includeHDMI: Bool) async throws -> Camera {
        guard await AVCaptureDevice.requestAccess(for: .video) else { throw RecorderError("Camera permission denied") }
        if includeHDMI {
            guard await AVCaptureDevice.requestAccess(for: .audio) else { throw RecorderError("HDMI audio permission denied") }
        }
        let camera = try Camera(dir: dir, includeHDMI: includeHDMI)
        do {
            try camera.settings.start(camera.session)
            for _ in 0..<100 {
                if camera.queue.sync(execute: { camera.warmup.count >= 3 }) {
                    guard camera.writer.startWriting() else {
                        throw camera.writer.error ?? RecorderError("Cannot start camera writer")
                    }
                    return camera
                }
                try await Task.sleep(for: .milliseconds(50))
            }
            let message = camera.queue.sync { camera.health.error }
            throw RecorderError(message ?? "No usable Cam Link frames after 5 seconds. Check camera power and HDMI.")
        } catch {
            camera.cancel()
            throw error
        }
    }

    // Keep a bounded pre-roll until ScreenCaptureKit supplies the mic/screen
    // time origin, so starting the screen writer cannot lose the first frames.
    func begin(at time: CMTime) {
        queue.async {
            guard !self.closed else { return }
            self.origin = time
            self.writer.startSession(atSourceTime: .zero)
            for (frame, pts) in self.warmup { self.append(frame, pts: pts) }
            self.warmup.removeAll()
        }
    }

    func captureOutput(_ output: AVCaptureOutput, didOutput frame: CMSampleBuffer, from connection: AVCaptureConnection) {
        guard !closed, let clock = session.synchronizationClock else { return }
        let pts = CMSyncConvertTime(frame.presentationTimeStamp, from: clock, to: CMClockGetHostTimeClock())
        if output === hdmi {
            guard let origin, let hdmiInput, pts.isNumeric, pts >= origin, frame.numSamples > 0 else { return }
            var timing = CMSampleTimingInfo()
            guard CMSampleBufferGetSampleTimingInfo(frame, at: 0, timingInfoOut: &timing) == noErr else {
                health.hdmiRejected += 1
                return
            }
            timing.presentationTimeStamp = CMTimeSubtract(pts, origin)
            timing.decodeTimeStamp = .invalid
            var sample: CMSampleBuffer?
            if hdmiInput.isReadyForMoreMediaData,
               CMSampleBufferCreateCopyWithNewTiming(allocator: kCFAllocatorDefault, sampleBuffer: frame,
                  sampleTimingEntryCount: 1, sampleTimingArray: &timing, sampleBufferOut: &sample) == noErr,
               let sample, hdmiInput.append(sample) {
                health.hdmiBuffers += 1
            } else { health.hdmiRejected += 1 }
            return
        }
        guard pts.isNumeric, let desc = frame.formatDescription,
              desc.dimensions.width == 1920, desc.dimensions.height == 1080 else {
            health.error = "Unexpected camera format or clock"
            return
        }
        guard let buffer = frame.imageBuffer,
              CVPixelBufferGetPixelFormatType(buffer) == CameraPixels.selected.type else {
            health.error = "Expected \(CameraPixels.selected.rawValue) camera buffers"
            return
        }
        if health.capturePixelFormat == nil { health.capturePixelFormat = CameraPixels.selected.rawValue }
        lastCallback = CACurrentMediaTime()
        if origin == nil {
            if warmup.count == 6 { warmup.removeFirst() }
            warmup.append((frame, pts))
        } else { append(frame, pts: pts) }
    }

    func captureOutput(_ output: AVCaptureOutput, didDrop frame: CMSampleBuffer, from connection: AVCaptureConnection) {
        if !closed && origin != nil { health.droppedCallbacks += 1 }
    }

    private func append(_ frame: CMSampleBuffer, pts: CMTime) {
        guard let origin else { return }
        let elapsed = CMTimeSubtract(pts, origin)
        guard elapsed >= .zero else { return }
        health.note(elapsed.seconds)
        var timing = CMSampleTimingInfo(duration: frame.duration, presentationTimeStamp: elapsed, decodeTimeStamp: .invalid)
        var sample: CMSampleBuffer?
        guard input.isReadyForMoreMediaData,
              CMSampleBufferCreateCopyWithNewTiming(allocator: kCFAllocatorDefault, sampleBuffer: frame,
                sampleTimingEntryCount: 1, sampleTimingArray: &timing, sampleBufferOut: &sample) == noErr,
              let sample, input.append(sample) else {
            health.rejected += 1
            return
        }
        health.accepted += 1
    }

    func cancel() {
        queue.sync { closed = true }
        session.stopRunning()
        if writer.status == .writing { writer.cancelWriting() }
    }

    func finish(duration: Double) async -> CameraHealth {
        queue.sync { closed = true }
        session.stopRunning()
        if origin == nil {
            writer.cancelWriting()
            health.error = "Screen did not establish a time origin"
        } else {
            if writer.status == .writing {
                input.markAsFinished()
                hdmiInput?.markAsFinished()
                await writer.finishWriting()
            }
            if writer.status == .completed {
                do { try await health.verify(url, duration: duration) }
                catch { health.error = error.localizedDescription }
            } else { health.error = writer.error.map { String(describing: $0 as NSError) } ?? "Camera writer failed" }
        }
        return health
    }
}
