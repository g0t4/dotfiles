import AVFoundation
import Foundation

// One slot per scheduled output frame. A still desktop can legitimately
// supply the same source buffer for many slots.
struct FrameHealth: Codable {
    static let fps: Int32 = 30
    private(set) var expected = 0
    private(set) var missedTicks = 0
    private(set) var writerBusy = 0
    private(set) var timingErrors = 0
    private(set) var appendFailures = 0
    private(set) var accepted = 0
    private(set) var firstDropSeconds: Double?
    var sourceInterruptions = 0
    var micFailures = 0
    var micBuffers = 0
    var expectsMic = true
    var screen: ScreenGeometry?
    var screenVideoMbps: Double?
    var camera: CameraHealth?
    var micCheck: MicCheck?
    var streamError: String?
    var writerError: String?
    var verificationError: String?
    private(set) var saved: Int?
    private(set) var missingFromMovie: Int?
    private(set) var longestGapFrames: Int?
    var outputDrops: Int { missedTicks + writerBusy + timingErrors + appendFailures }

    enum Result { case accepted, busy, timingError, rejected }

    static func slot(_ seconds: Double) -> Int {
        Int((seconds * Double(fps)).rounded())
    }

    mutating func record(slot: Int, result: Result) {
        precondition(slot >= expected)
        if (slot > expected || result != .accepted) && firstDropSeconds == nil {
            firstDropSeconds = Double(expected) / Double(Self.fps)
        }
        missedTicks += slot - expected
        expected = slot + 1
        switch result {
        case .accepted: accepted += 1
        case .busy: writerBusy += 1
        case .timingError: timingErrors += 1
        case .rejected: appendFailures += 1
        }
    }

    // If Stop arrives while the timer is starved, include the missing tail.
    mutating func end(at seconds: Double) {
        let count = Self.slot(seconds)
        if count > expected {
            if firstDropSeconds == nil { firstDropSeconds = Double(expected) / Double(Self.fps) }
            missedTicks += count - expected
            expected = count
        }
    }

    // AVAssetWriter accepting a sample doesn't prove the MOV contains it.
    // Inspect compressed samples without decoding. B-frames can arrive out of order.
    mutating func verify(_ url: URL) async throws {
        let asset = AVURLAsset(url: url)
        guard let video = try await asset.loadTracks(withMediaType: .video).first else {
            throw RecorderError("No saved video track")
        }
        if let screen {
            let size = try await video.load(.naturalSize)
            guard size.width == CGFloat(screen.width), size.height == CGFloat(screen.height) else {
                throw RecorderError("Saved screen dimensions differ from requested \(screen.width)×\(screen.height)")
            }
            let rate = try await video.load(.estimatedDataRate)
            if rate.isFinite { screenVideoMbps = Double(rate) / 1_000_000 }
        }
        let reader = try AVAssetReader(asset: asset)
        let output = AVAssetReaderTrackOutput(track: video, outputSettings: nil)
        output.alwaysCopiesSampleData = false
        reader.add(output)
        guard reader.startReading() else { throw reader.error ?? RecorderError("Cannot inspect movie") }
        var slots = IndexSet()
        var count = 0
        while let sample = output.copyNextSampleBuffer() {
            // A zero-sample buffer can mark an edit boundary in a QuickTime track.
            if sample.numSamples == 0 { continue }
            let seconds = sample.outputPresentationTimeStamp.seconds
            guard seconds.isFinite && seconds >= 0 && sample.numSamples == 1 else {
                throw RecorderError("Unexpected PTS \(seconds) or sample count \(sample.numSamples) at frame \(count)")
            }
            slots.insert(Self.slot(seconds))
            count += 1
        }
        guard reader.status == .completed else { throw reader.error ?? RecorderError("Incomplete movie read") }
        if expectsMic { micCheck = try await MicCheck.scan(url) }
        saved = count
        let missing = IndexSet(integersIn: 0..<expected).subtracting(slots)
        missingFromMovie = missing.count
        longestGapFrames = missing.rangeView.map(\.count).max() ?? 0
        if let first = missing.first {
            firstDropSeconds = min(firstDropSeconds ?? .infinity, Double(first) / Double(Self.fps))
        }
        if count != accepted || slots.count != count || (slots.last ?? -1) >= expected {
            verificationError = "Saved video samples differ from accepted frames or expected cadence"
        }
    }

    var ok: Bool {
        (camera?.ok ?? true) && (!expectsMic || micCheck?.gaps.isEmpty == true) && expected > 0 && saved == expected && missingFromMovie == 0 && outputDrops == 0 &&
        sourceInterruptions == 0 && micFailures == 0 && (!expectsMic || micBuffers > 0) &&
        streamError == nil && writerError == nil && verificationError == nil
    }

    var summary: String {
        let count = saved.map(String.init) ?? "unverified"
        let missing = missingFromMovie.map(String.init) ?? "unknown"
        let errors = [streamError, writerError, verificationError, expectsMic && micBuffers == 0 ? "no microphone audio" : nil]
            .compactMap { $0 }.joined(separator: ", ")
        let first = firstDropSeconds.map { String(format: " First gap at %.3f s.", $0) } ?? ""
        let resolution = screen.map { "\($0.width)×\($0.height) " } ?? ""
        let rate = screenVideoMbps.map { String(format: "screen %.2f Mbps, ", $0) } ?? ""
        return "\(resolution)\(rate)\(count)/\(expected) saved, \(missing) missing. " +
            "Missed ticks \(missedTicks), writer busy \(writerBusy), timing errors \(timingErrors), " +
            "rejected \(appendFailures), source interruptions \(sourceInterruptions), mic failures \(micFailures)." + first + (errors.isEmpty ? "" : " " + errors) +
            (micCheck.map { "\n" + $0.summary } ?? "") +
            (camera.map { "\n" + $0.summary } ?? "")
    }
}

struct RecorderError: LocalizedError {
    let errorDescription: String?
    init(_ message: String) { errorDescription = message }
}

// ScreenCaptureKit may insert timed buffers of zeros after a USB input
// interruption. Check the saved samples across all channels. This flags
// suspected gaps, including intentional digital mutes, without changing audio.
struct MicCheck: Codable {
    struct Span: Codable {
        let start: Double
        let duration: Double
    }

    var gaps: [Span] = []
    var duration: Double { gaps.reduce(0) { $0 + $1.duration } }
    var summary: String {
        guard let first = gaps.first else { return "No sustained digital silence." }
        return String(format: "%d all-zero mic spans (%.3f s total), first at %.3f s. Check for dropouts or muting.",
                      gaps.count, duration, first.start)
    }

    static func scan(_ url: URL) async throws -> MicCheck {
        let asset = AVURLAsset(url: url)
        guard let track = try await asset.loadTracks(withMediaType: .audio).first else {
            throw RecorderError("No saved mic track")
        }
        let reader = try AVAssetReader(asset: asset)
        let output = AVAssetReaderTrackOutput(track: track, outputSettings: [
            AVFormatIDKey: kAudioFormatLinearPCM, AVLinearPCMBitDepthKey: 32,
            AVLinearPCMIsFloatKey: true, AVLinearPCMIsNonInterleaved: false,
            AVLinearPCMIsBigEndianKey: false
        ])
        reader.add(output)
        guard reader.startReading() else { throw reader.error ?? RecorderError("Cannot read mic track") }
        var check = MicCheck()
        var start: Double?
        var end = 0.0
        var samples = [Float]()
        func closeSpan() {
            if let start, end - start >= 0.1 { check.gaps.append(Span(start: start, duration: end - start)) }
            start = nil
        }
        while let buffer = output.copyNextSampleBuffer() {
            if buffer.numSamples == 0 { continue }
            guard let block = buffer.dataBuffer,
                  let format = buffer.formatDescription?.audioStreamBasicDescription,
                  format.mSampleRate > 0, format.mChannelsPerFrame > 0 else {
                throw RecorderError("Invalid mic samples")
            }
            let channels = Int(format.mChannelsPerFrame)
            let count = buffer.numSamples * channels
            if samples.count < count { samples = Array(repeating: 0, count: count) }
            let status = samples.withUnsafeMutableBytes {
                CMBlockBufferCopyDataBytes(block, atOffset: 0, dataLength: count * MemoryLayout<Float>.size,
                                           destination: $0.baseAddress!)
            }
            guard status == noErr else { throw RecorderError("Cannot inspect mic samples") }
            let pts = buffer.outputPresentationTimeStamp.seconds
            for frame in 0..<buffer.numSamples {
                let i = frame * channels
                var silent = true
                for j in i..<(i + channels) where samples[j] != 0 { silent = false; break }
                if silent {
                    if start == nil { start = pts + Double(frame) / format.mSampleRate }
                    end = pts + Double(frame + 1) / format.mSampleRate
                } else if start != nil { closeSpan() }
            }
        }
        guard reader.status == .completed, !samples.isEmpty else { throw reader.error ?? RecorderError("No mic samples") }
        closeSpan()
        return check
    }
}
