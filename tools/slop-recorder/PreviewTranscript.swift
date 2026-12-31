import AppKit

enum PreviewTranscript {
    struct Summary {
        let directory: String
        let recorded: Double
        let total: Double
        static let keepRate = 0.456

        var header: String {
            func estimate(_ seconds: Double) -> String {
                "\(clock(seconds)) → ~\(clock(seconds * Self.keepRate))"
            }
            return "\(directory.uppercased())  \(estimate(recorded))     CLIP  \(estimate(total))"
        }
    }

    static func clock(_ seconds: Double) -> String {
        let s = Int(seconds.rounded())
        return String(format: "%d:%02d", s / 60, s % 60)
    }

    static func latest(_ takes: [[String: Any]]) -> Summary? {
        let usable = takes.filter {
            let label = $0["label"] as? String
            return label != "trash" && label != "production" && label != "notes"
                && $0["excludeFromEdit"] as? Bool != true
        }
        guard let last = usable.last, let directory = last["dir"] as? String else { return nil }
        return Summary(directory: directory, recorded: last["durationSec"] as? Double ?? 0,
                       total: usable.reduce(0) { $0 + ($1["durationSec"] as? Double ?? 0) })
    }

    struct Word: Decodable {
        struct Offsets: Decodable { let from, to: Int }
        let offsets: Offsets
        let text: String
    }
    struct Result: Decodable { let transcription: [Word] }

    struct Phrase {
        let start: Int
        let text: String
    }

    // Whisper frequently stretches words across silence. Prefer the nearest
    // boundary in the words to the start of each measured pause.
    static func paragraphs(_ words: [Word], log: String) -> [Phrase] {
        let tokens = words.filter { !$0.text.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty }
        guard !tokens.isEmpty else { return [] }
        var breaks = Set<Int>()
        var position = 0
        for line in log.components(separatedBy: "\n") {
            guard let range = line.range(of: "silence_start: "),
                  let seconds = Double(line[range.upperBound...]) else { continue }
            let ms = Int(seconds * 1000)
            while position < tokens.count && tokens[position].offsets.from < ms { position += 1 }
            guard position > 0 && position < tokens.count else { continue }
            // A word timestamp can bleed into a pause ("...time. Let's").
            // Prefer nearby punctuation so the restart stays together.
            let nearby = max(1, position - 3)...min(tokens.count - 1, position + 3)
            func distance(_ i: Int) -> Int { abs(tokens[i].offsets.from - ms) }
            let punctuated = nearby.filter { i in
                guard let last = tokens[i-1].text.last else { return false }
                return ".,!?;:".contains(last) && distance(i) <= 450
            }
            let boundary = punctuated.min { distance($0) < distance($1) }
                ?? (position > 1 && distance(position - 1) < 120 ? position - 1 : position)
            breaks.insert(boundary)
        }
        let starts = [0] + breaks.sorted()
        return zip(starts, starts.dropFirst() + [tokens.count]).map { start, end in
            Phrase(start: tokens[start].offsets.from,
                   text: tokens[start..<end].map { $0.text.trimmingCharacters(in: .whitespacesAndNewlines) }
                    .joined(separator: " "))
        }
    }
}

@MainActor
final class TranscriptPanel {
    private let panel = NSPanel(contentRect: .zero, styleMask: [.borderless, .nonactivatingPanel],
                                backing: .buffered, defer: false)
    private let scroll = NSScrollView()
    private let body = NSTextView()
    private let title = NSTextField(labelWithString: "")
    private var job: Task<Void, Never>?
    private let transcriber = LocalTranscript()
    private var current: URL?
    private var complete = false

    init() {
        panel.level = .floating
        panel.collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary]
        panel.hidesOnDeactivate = false
        panel.backgroundColor = NSColor(srgbRed: 0.075, green: 0.06, blue: 0.145, alpha: 1)
        panel.title = "Slop Recorder Transcript"
        title.font = .monospacedSystemFont(ofSize: 14, weight: .bold)
        title.textColor = NSColor(srgbRed: 1, green: 0.79, blue: 0.25, alpha: 1)
        panel.contentView?.addSubview(title)
        scroll.hasVerticalScroller = true
        scroll.drawsBackground = false
        body.drawsBackground = false
        body.isEditable = false
        body.isVerticallyResizable = true
        body.textContainer?.widthTracksTextView = true
        scroll.documentView = body
        panel.contentView?.addSubview(scroll)
    }

    func hide() {
        panel.orderOut(nil)
        job?.cancel()
        job = nil
        transcriber.cancel()
    }

    func show(_ summary: PreviewTranscript.Summary, project: URL, below camera: NSRect, in visible: NSRect) {
        let take = project.appendingPathComponent(summary.directory)
        title.stringValue = summary.header
        let height = min(610, camera.minY - visible.minY - 8)
        guard height >= 100 else { hide(); return }
        panel.setFrame(NSRect(x: camera.minX, y: camera.minY-height-6, width: camera.width, height: height), display: true)
        title.frame = NSRect(x: 18, y: height-35, width: camera.width-36, height: 22)
        scroll.frame = NSRect(x: 12, y: 12, width: camera.width-24, height: height-56)
        body.setFrameSize(scroll.contentSize)
        if current != take {
            hide()
            current = take
            complete = false
        }
        panel.orderFrontRegardless()
        if complete { fit(); return }
        guard job == nil else { return }
        render([], message: "Transcribing…")
        job = Task {
            do {
                let lines = try await transcriber.read(take.appendingPathComponent("nocursor.mov"))
                try Task.checkCancellation()
                render(lines, message: "No speech detected.")
                complete = true
                print("Preview transcript: \(take.lastPathComponent), \(lines.count) phrases.")
            } catch {
                guard !Task.isCancelled else { return }
                print("WARN  Preview transcript: \(error.localizedDescription)")
                render([], message: "Transcript unavailable.")
            }
            job = nil
        }
    }

    private func render(_ lines: [PreviewTranscript.Phrase], message: String) {
        let style = NSMutableParagraphStyle()
        style.paragraphSpacing = 9
        style.lineSpacing = 2
        style.headIndent = 64
        style.tabStops = [NSTextTab(textAlignment: .left, location: 64)]
        let text = NSMutableAttributedString()
        let font = NSFont.systemFont(ofSize: 20, weight: .medium)
        if lines.isEmpty {
            text.append(NSAttributedString(string: message, attributes: [.font: font, .foregroundColor: NSColor.white]))
        }
        for (index, line) in lines.enumerated() {
            let timestamp = PreviewTranscript.clock(Double(line.start / 1000))
            text.append(NSAttributedString(string: timestamp + "\t", attributes: [
                .font: NSFont.monospacedSystemFont(ofSize: 14, weight: .medium),
                .foregroundColor: NSColor.lightGray, .paragraphStyle: style
            ]))
            let last = index == lines.count - 1
            text.append(NSAttributedString(string: line.text + (last ? "" : "\n"), attributes: [
                .font: font, .foregroundColor: last ? title.textColor! : NSColor.white, .paragraphStyle: style
            ]))
        }
        body.textStorage?.setAttributedString(text)
        fit()
    }

    private func fit() {
        guard let layout = body.layoutManager, let container = body.textContainer else { return }
        layout.ensureLayout(for: container)
        body.setFrameSize(NSSize(width: scroll.contentSize.width,
                                 height: max(scroll.contentSize.height, ceil(layout.usedRect(for: container).height)+10)))
        body.scrollToEndOfDocument(nil)
    }

}

@MainActor
final class LocalTranscript {
    private var process: Process?

    func cancel() {
        if let process, process.isRunning { process.terminate() }
        process = nil
    }

    private func run(_ args: [String], log: FileHandle = .nullDevice) async throws {
        try Task.checkCancellation()
        let child = Process()
        child.executableURL = URL(fileURLWithPath: "/usr/bin/env")
        child.arguments = args
        child.standardOutput = FileHandle.nullDevice
        child.standardError = log
        process = child
        let status: Int32 = try await withCheckedThrowingContinuation { continuation in
            child.terminationHandler = { continuation.resume(returning: $0.terminationStatus) }
            do { try child.run() } catch { continuation.resume(throwing: error) }
        }
        try Task.checkCancellation()
        process = nil
        guard status == 0 else { throw RecorderError("\(args[0]) exited \(status)") }
    }

    func read(_ media: URL) async throws -> [PreviewTranscript.Phrase] {
        let fm = FileManager.default
        let dir = fm.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        try fm.createDirectory(at: dir, withIntermediateDirectories: false)
        defer { try? fm.removeItem(at: dir) }
        let wav = dir.appendingPathComponent("mic.wav")
        let log = dir.appendingPathComponent("pauses")
        try Data().write(to: log)
        let file = try FileHandle(forWritingTo: log)
        defer { try? file.close() }
        try await run(["ffmpeg", "-nostdin", "-nostats", "-hide_banner", "-i",
                       media.path, "-map", "0:a:0", "-ac", "1",
                       "-ar", "16000", "-af", "silencedetect=n=-38dB:d=0.38", wav.path], log: file)
        let models = fm.homeDirectoryForCurrentUser.appendingPathComponent("Library/Application Support/pywhispercpp/models")
        try await run(["whisper-cli", "-m", models.appendingPathComponent("ggml-large-v3-turbo.bin").path,
                       "-f", wav.path, "-l", "en", "-np", "-bs", "1", "--vad", "-vm",
                       models.appendingPathComponent("ggml-silero-v6.2.0.bin").path,
                       "-vsd", "360", "-oj", "-ml", "1", "-sow"])
        let result = try JSONDecoder().decode(PreviewTranscript.Result.self, from: Data(contentsOf: wav.appendingPathExtension("json")))
        return PreviewTranscript.paragraphs(result.transcription, log: try String(contentsOf: log, encoding: .utf8))
    }
}
