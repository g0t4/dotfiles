import Foundation

@main
struct FrameHealthTest {
    static func main() async throws {
        setbuf(stdout, nil)
        var counts = FrameHealth()
        counts.record(slot: 0, result: .accepted)
        counts.record(slot: 3, result: .busy)
        counts.record(slot: 4, result: .timingError)
        counts.record(slot: 5, result: .rejected)
        counts.end(at: 8.0 / 30)
        precondition(counts.expected == 8 && counts.accepted == 1 && counts.missedTicks == 4)
        precondition(counts.outputDrops == 7 && counts.firstDropSeconds == 1.0 / 30)

        let args = CommandLine.arguments
        try await testCameraChroma(in: URL(fileURLWithPath: args[5]).deletingLastPathComponent())
        try await testRecordingCompanion(in: URL(fileURLWithPath: args[5]).deletingLastPathComponent())
        testCameraPreview()
        try testScreenGeometry()
        try await testPreflight(microphone: URL(fileURLWithPath: args[5]))
        if let checks = RecordCLI.checks {
            let root = URL(fileURLWithPath: args[5]).deletingLastPathComponent()
            try testRecordingSession(in: root)
            let tmp = root.appendingPathComponent("button-tests")
            RecordCLI.session = try RecordingSession(tmp)
            precondition(TakeAction.production.shortcut == "⌃⌥⇧⌘N")
            precondition(TakeAction.retake.shortcut == "⌃⌥⇧⌘R" && TakeAction.retake.label == nil)
            for action in [TakeAction.retake, .love, .maybe, .trash, .production] {
                await RecordCLI.handle(action, down: true)
                await RecordCLI.handle(action, down: false)
                precondition(RecordCLI.currentTake == nil && RecordCLI.session.takes.isEmpty)
            }
            let actions: [TakeAction] = [.toggle, .love, .trash, .production, .maybe]
            for (index, action) in actions.enumerated() {
                let (_, take) = try RecordCLI.session.reserve()
                let name = take.lastPathComponent
                try FileManager.default.copyItem(atPath: args[5], toPath: take.appendingPathComponent("nocursor.mov").path)
                RecordCLI.saveTake(name, action: action, retakes: index == 1 ? [0.25, 0.75] : [],
                                   metadata: ["ok": true, "index": index + 1, "stoppedAtSessionSec": Double(index + 1)])
            }
            await checks.drain()
            let session = try Data(contentsOf: tmp.appendingPathComponent("session.json"))
            let manifest = try JSONSerialization.jsonObject(with: session) as! [String: Any]
            let entries = manifest["takes"] as! [[String: Any]]
            precondition(entries[1]["retakeSeconds"] as? [Double] == [0.25, 0.75])
            precondition(entries.filter { $0["retakeSeconds"] != nil }.count == 1)
            precondition(entries.count == 5 && entries[0]["label"] == nil)
            precondition(entries.compactMap { $0["label"] as? String } == ["love", "trash", "production", "maybe"])
            for (index, entry) in entries.enumerated() {
                let name = index == 3 ? "take-004-production" : String(format: "take-%03d", index + 1)
                let take = tmp.appendingPathComponent(name)
                precondition(entry["ok"] as? Bool == true)
                precondition((entry["excludeFromEdit"] as? Bool ?? false) == (index == 3))
                precondition(entry["dir"] as? String == take.lastPathComponent)
                precondition(FileManager.default.fileExists(atPath: take.appendingPathComponent("nocursor.mov").path))
                let url = take.appendingPathComponent("nocursor.declick.json")
                if index == 2 || index == 3 {
                    precondition(!FileManager.default.fileExists(atPath: url.path))
                    continue
                }
                let json = try JSONSerialization.jsonObject(with: Data(contentsOf: url)) as? [String: Any]
                precondition(json?["threshold"] as? Double == 0.14)
                precondition(json?["warning"] is NSNull)
                let levels = json?["levels"] as! [String: Any]
                let channels = levels["channels"] as! [[String: Any]]
                precondition(levels["sampleRate"] as? Int == 44100 && channels.count == 2)
                precondition(channels[0]["peakDbfs"] is NSNull && channels[1]["peakDbfs"] is Double)
                precondition((levels["warnings"] as? [String]) == [])
            }
            precondition(!FileManager.default.fileExists(atPath: tmp.appendingPathComponent("take-004").path))
            print("PASS  Idle labels ignored, pause unlabeled, love/maybe scanned, trash and separate production notes preserved without Declick")
        }
        var still = FrameHealth()
        still.expectsMic = false
        for slot in 0..<30 { still.record(slot: slot, result: .accepted) }
        var gap = still
        try await still.verify(URL(fileURLWithPath: args[1]))
        print(still.summary)
        precondition(still.ok && still.saved == 30)
        try await gap.verify(URL(fileURLWithPath: args[2]))
        print(gap.summary)
        precondition(!gap.ok && gap.saved == 27 && gap.missingFromMovie == 3)
        precondition(gap.longestGapFrames == 3 && gap.firstDropSeconds == 0.5)
        print("PASS  Static movie, three missing frames at 0.5 s, missed ticks and rejected writes")

        let expected = Array(1...60).flatMap { [$0, $0] }
        try LiveTest.validate(expected, expectedFrames: expected.count)
        var frozen = expected
        frozen.replaceSubrange(42..<64, with: repeatElement(21, count: 22))
        do {
            try LiveTest.validate(frozen, expectedFrames: expected.count)
            fatalError("Missed a freeze with intact timestamps")
        } catch let error as RecorderError {
            print("PASS  Detected freeze. \(error.localizedDescription)")
        }
        var camera = CameraHealth(name: "fixture", fps: 30)
        for frame in 0..<30 { camera.note(Double(frame) / 30) }
        camera.accepted = 30
        camera.expectsHDMI = true
        camera.hdmiBuffers = 1
        try await camera.verify(URL(fileURLWithPath: args[3]), duration: 1)
        precondition(camera.ok && camera.saved == 30)
        var lost = CameraHealth(name: "fixture", fps: 30)
        for frame in 0..<30 where !(15...17).contains(frame) { lost.note(Double(frame) / 30) }
        lost.accepted = 27
        try await lost.verify(URL(fileURLWithPath: args[4]), duration: 1)
        precondition(!lost.ok && lost.saved == 27 && lost.savedGaps == 1 && lost.gaps == 1)
        print("PASS  ProRes with audio and camera gaps despite matching accepted and saved counts")

        let mic = try await MicCheck.scan(URL(fileURLWithPath: args[5]))
        precondition(mic.gaps.count == 1 && abs(mic.gaps[0].start - 0.3) < 0.001 && abs(mic.duration - 0.2) < 0.001)
        let clean = try await MicCheck.scan(URL(fileURLWithPath: args[3]))
        precondition(clean.gaps.isEmpty)
        still.expectsMic = true
        still.micBuffers = 1
        still.micCheck = mic
        precondition(!still.ok)
        still.micCheck = clean
        precondition(still.ok)
        print("PASS  Mic silence across packet boundaries, one inactive channel and a clean control")

        // Optionally verify a real --test fixture with a freeze injected into its video.
        if args.count == 7 {
            let markers = try await LiveTest.decode(URL(fileURLWithPath: args[6]))
            var movie = FrameHealth()
            movie.expectsMic = false
            for slot in markers.indices { movie.record(slot: slot, result: .accepted) }
            try await movie.verify(URL(fileURLWithPath: args[6]))
            precondition(movie.ok)
            do {
                try LiveTest.validate(markers, expectedFrames: movie.expected)
                fatalError("Frozen test movie passed")
            } catch let error as RecorderError {
                print("PASS  Detected injected freeze in \(markers.count)-frame movie. \(error.localizedDescription)")
            }
        }
    }
}
