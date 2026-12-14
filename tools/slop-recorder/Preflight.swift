import AppKit
import Foundation
import AVFoundation
import CoreGraphics

struct USBPath: Codable, Equatable {
    let controller: String
    let path: String

    // A device's name survives a port change. The IOUSB tree tells us which
    // host controller and intermediate hubs it actually traverses.
    static func devices(in root: [String: Any]) -> [String: [USBPath]] {
        var results: [String: [USBPath]] = [:]
        func walk(_ node: [String: Any], parents: [String]) {
            let name = node["IORegistryEntryName"] as? String ?? "?"
            let location = node["IORegistryEntryLocation"] as? String ?? "?"
            let route = parents + ["\(name)@\(location)"]
            if name == "Cam Link 4K" || name == "MixPre-6 II" {
                results[name, default: []].append(USBPath(controller: route[0], path: route.joined(separator: " → ")))
            }
            for child in node["IORegistryEntryChildren"] as? [[String: Any]] ?? [] {
                walk(child, parents: route)
            }
        }
        for node in root["IORegistryEntryChildren"] as? [[String: Any]] ?? [] { walk(node, parents: []) }
        return results
    }

    static func read() throws -> [String: [USBPath]] {
        let task = Process()
        task.executableURL = URL(fileURLWithPath: "/usr/sbin/ioreg")
        task.arguments = ["-p", "IOUSB", "-a"]
        let pipe = Pipe()
        task.standardOutput = pipe
        try task.run()
        let data = pipe.fileHandleForReading.readDataToEndOfFile()
        task.waitUntilExit()
        guard task.terminationStatus == 0,
              let tree = try PropertyListSerialization.propertyList(from: data, format: nil) as? [String: Any]
        else { throw RecorderError("Cannot inspect the USB device tree") }
        return devices(in: tree)
    }
}

struct Setup: Codable, Equatable {
    var usb: [String: [USBPath]]
    var mic: String
    var micRate: Int
    var hdmiRate: Int
    var displays: [String]
    var outerRecorder: Bool

    static let file = FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask)[0]
        .appendingPathComponent("Slop Recorder/setup.json")

    static func current() throws -> Setup {
        let usb = try USBPath.read()
        let mic = AVCaptureDevice.default(for: .audio)
        let hdmi = AVCaptureDevice.DiscoverySession(deviceTypes: [.external, .microphone],
            mediaType: .audio, position: .unspecified).devices.first { $0.localizedName == "Cam Link 4K" }
        func rate(_ input: AVCaptureDevice?) -> Int {
            Int(input?.activeFormat.formatDescription.audioStreamBasicDescription?.mSampleRate ?? 0)
        }
        var ids = [CGDirectDisplayID](repeating: 0, count: 16)
        var count: UInt32 = 0
        guard CGGetActiveDisplayList(UInt32(ids.count), &ids, &count) == .success, count > 0 else {
            throw RecorderError("No active displays found")
        }
        let screens = ids.prefix(Int(count)).compactMap { id -> String? in
            guard let mode = CGDisplayCopyDisplayMode(id) else { return nil }
            let hz = mode.refreshRate == 0 ? "variable/unknown" : String(format: "%.2f Hz", mode.refreshRate)
            return "\(id == CGMainDisplayID() ? "main" : "other") \(mode.width)×\(mode.height) \(hz)"
        }
        let outer = NSWorkspace.shared.runningApplications.contains { $0.bundleIdentifier == "com.apple.screencaptureui" }
        return Setup(usb: usb, mic: mic?.localizedName ?? "none", micRate: rate(mic),
                     hdmiRate: rate(hdmi), displays: screens.sorted(), outerRecorder: outer)
    }

    var problems: [String] {
        var warnings = [String]()
        for name in ["Cam Link 4K", "MixPre-6 II"] {
            let count = usb[name]?.count ?? 0
            if count != 1 { warnings.append("Expected one \(name) on USB, found \(count).") }
        }
        if let a = usb["Cam Link 4K"]?.first, let b = usb["MixPre-6 II"]?.first, a.controller == b.controller {
            warnings.append("Cam Link and MixPre share \(a.controller). This routing previously lost mic audio.")
        }
        if mic != "MixPre-6 II" { warnings.append("Default mic is \(mic). Expected MixPre-6 II.") }
        if micRate == 0 || hdmiRate == 0 { warnings.append("Could not verify both audio sample rates.") }
        if outerRecorder { warnings.append("macOS Screenshot is open. Check for a competing recording.") }
        return warnings
    }

    func changes(from saved: Setup) -> [String] {
        var lines = [String]()
        for name in ["Cam Link 4K", "MixPre-6 II"] {
            guard let old = saved.usb[name]?.first, let new = usb[name]?.first, new != old else { continue }
            lines.append("Did you move the \(name)?\n  Was  \(old.path)\n  Now  \(new.path)")
        }
        if micRate != saved.micRate { lines.append("Default mic changed from \(saved.micRate) to \(micRate) Hz.") }
        if hdmiRate != saved.hdmiRate { lines.append("HDMI audio changed from \(saved.hdmiRate) to \(hdmiRate) Hz.") }
        if displays != saved.displays {
            lines.append("Display modes changed. Previously \(saved.displays.joined(separator: ", ")).")
        }
        return lines
    }

    static func load() throws -> Setup? {
        guard FileManager.default.fileExists(atPath: file.path) else { return nil }
        return try JSONDecoder().decode(Setup.self, from: Data(contentsOf: file))
    }

    func save() throws {
        try FileManager.default.createDirectory(at: Self.file.deletingLastPathComponent(), withIntermediateDirectories: true)
        let encoder = JSONEncoder()
        encoder.outputFormatting = [.prettyPrinted, .sortedKeys]
        try encoder.encode(self).write(to: Self.file, options: .atomic)
        print("Saved verified setup at \(Self.file.path)")
    }

    func reportChanges() throws -> Bool {
        let saved = try Self.load()
        let changes = saved.map { self.changes(from: $0) } ?? []
        let warnings = problems + changes
        for message in warnings { print("WARN  " + message) }
        return !warnings.isEmpty
    }

    func show() {
        print("Displays  \(displays.joined(separator: ", "))")
        print("Audio     \(mic) \(micRate) Hz · Cam Link \(hdmiRate) Hz")
        for name in usb.keys.sorted() {
            for device in usb[name] ?? [] { print("USB       \(device.path)") }
        }
    }
}

// Detect continuous zero-valued PCM on every channel. Keep the streak across
// buffers. Only the full diagnostic reads live mic bytes.
struct LiveMic {
    private var zeroFrames = 0
    private var bytes: [UInt8] = []
    private(set) var gaps = 0
    private(set) var silent = false
    private(set) var unsupported = false

    mutating func observe(_ samples: CMSampleBuffer) {
        guard samples.numSamples > 0 else { return }
        guard let format = samples.formatDescription?.audioStreamBasicDescription,
              format.mFormatID == kAudioFormatLinearPCM, format.mBytesPerFrame > 0,
              format.mFormatFlags & kAudioFormatFlagIsNonInterleaved == 0,
              let data = samples.dataBuffer else { unsupported = true; return }
        let stride = Int(format.mBytesPerFrame)
        let size = samples.numSamples * stride
        if bytes.count < size { bytes = Array(repeating: 0, count: size) }
        let result = bytes.withUnsafeMutableBytes {
            CMBlockBufferCopyDataBytes(data, atOffset: 0, dataLength: size, destination: $0.baseAddress!)
        }
        guard result == noErr else { unsupported = true; return }
        bytes.withUnsafeBytes { raw in
            let limit = Int(format.mSampleRate / 10)
            var i = 0
            while i < size {
                var j = i
                while j < i + stride && raw[j] == 0 { j += 1 }
                if j == i + stride {
                    zeroFrames += 1
                    if zeroFrames == limit { gaps += 1; silent = true }
                } else { zeroFrames = 0; silent = false }
                i += stride
            }
        }
    }
}

struct LiveStats {
    var screen = 0, camera = 0, mic = 0, hdmi = 0
    var micSilent = false, micUnsupported = false
    var frames = 0, cameraFrames = 0
    var issue = ""
}

@MainActor
final class DiagnosticPanel {
    private let panel = NSPanel(contentRect: NSRect(x: 0, y: 0, width: 384, height: 162),
                                styleMask: [.borderless, .nonactivatingPanel], backing: .buffered, defer: false)
    private let title = NSTextField(labelWithString: "")
    private let details = NSTextField(labelWithString: "")
    private let incident = NSTextField(labelWithString: "")
    private var previous = LiveStats()
    private var lastEvent = ""
    private(set) var interrupted = false
    private var sampleTask: Task<Void, Never>?

    init(parent: NSPanel, recorder: Recorder, seconds: Int) {
        panel.backgroundColor = NSColor(calibratedWhite: 0.09, alpha: 1)
        panel.ignoresMouseEvents = true
        panel.level = .floating
        panel.hidesOnDeactivate = false
        if let screen = parent.screen, parent.frame.height >= screen.visibleFrame.height {
            panel.setFrameTopLeftPoint(NSPoint(x: screen.visibleFrame.minX + 14, y: screen.visibleFrame.maxY - 16))
        } else {
            panel.setFrameTopLeftPoint(NSPoint(x: parent.frame.minX, y: parent.frame.minY))
        }
        for (field, y, height) in [(title, 125, 24), (details, 45, 78), (incident, 9, 32)] {
            field.frame = NSRect(x: 19, y: y, width: 350, height: height)
            field.font = .monospacedSystemFont(ofSize: 13, weight: .medium)
            field.textColor = .white
            field.maximumNumberOfLines = 0
            field.lineBreakMode = .byWordWrapping
            panel.contentView?.addSubview(field)
        }
        panel.orderFrontRegardless()
        let start = CACurrentMediaTime()
        sampleTask = Task { [weak self] in
            while !Task.isCancelled {
                let stats = await recorder.liveStats()
                self?.update(stats, elapsed: CACurrentMediaTime() - start, seconds: seconds)
                try? await Task.sleep(for: .milliseconds(100))
            }
        }
    }

    private func update(_ s: LiveStats, elapsed: Double, seconds: Int) {
        let states = [(s.screen - previous.screen, "screen"), (s.camera - previous.camera, "camera"),
                      (s.mic - previous.mic, "mic"), (s.hdmi - previous.hdmi, "HDMI")]
        var events = states.filter { $0.0 > 0 }.map { $0.1 }
        if !s.issue.isEmpty && s.issue != previous.issue { events.append(s.issue) }
        if s.micUnsupported || !s.issue.isEmpty { interrupted = true }
        if !events.isEmpty {
            lastEvent = String(format: "Last at %.1f s  ", elapsed) + events.joined(separator: ", ")
            print("WARN  " + lastEvent)
        }
        previous = s
        let warning = !lastEvent.isEmpty || s.micUnsupported
        let status = s.issue.isEmpty ? (s.micSilent ? "MIC SILENT" : warning ? "CHECK" : "LIVE") : s.issue
        title.stringValue = String(format: "%@   %.1f / %d s", status, elapsed, seconds)
        title.textColor = warning ? .systemOrange : .systemMint
        details.stringValue = """
        Screen   \(s.screen) missed     \(s.frames) accepted
        Camera   \(s.camera) issues     \(s.cameraFrames) accepted
        MixPre   \(s.mic) gaps / rejected buffers
        HDMI     \(s.hdmi) rejected buffers
        """
        incident.textColor = title.textColor
        incident.stringValue = s.micUnsupported ? "Mic format needs offline check" :
            (lastEvent.isEmpty ? "Watching for gaps ≥100 ms on the mic" : lastEvent)
    }

    func close() {
        sampleTask?.cancel()
        panel.orderOut(nil)
    }
}
