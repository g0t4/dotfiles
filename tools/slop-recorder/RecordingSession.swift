import Darwin
import Foundation

/// One clip, possibly recorded across several launches. Never open a previous movie for writing.
final class RecordingSession {
    let directory: URL
    private let lock: Int32
    private var manifest: URL { directory.appendingPathComponent("session.json") }
    private var payload: [String: Any] = [:]
    private var savedData: Data?
    private(set) var takes: [[String: Any]] = []
    private(set) var nextIndex = 1
    private(set) var elapsed: TimeInterval = 0

    init(_ directory: URL) throws {
        self.directory = directory
        let fm = FileManager.default
        try fm.createDirectory(at: directory, withIntermediateDirectories: true)
        // Lock the directory, since atomic manifest writes replace the file itself.
        lock = open(directory.path, O_RDONLY | O_DIRECTORY | O_CLOEXEC)
        guard lock >= 0, flock(lock, LOCK_EX | LOCK_NB) == 0 else {
            throw RecorderError("Cannot lock \(directory.path). Is another recorder using it?")
        }

        let names = try fm.contentsOfDirectory(atPath: directory.path)
        if names.contains("session.json") {
            try loadManifest(Data(contentsOf: manifest))
        } else {
            guard names.allSatisfy({ $0 == ".DS_Store" || $0 == "TAKE-NOTES.md" || $0 == "spoken-notes.jsonl" || Self.number($0) != nil }) else {
                throw RecorderError("Choose a new folder or the clip folder that contains session.json.")
            }
            payload = ["project": directory.lastPathComponent]
        }
        // Renamed, production and unfinished folders also reserve their number.
        if let highest = names.compactMap(Self.number).max() { nextIndex = max(nextIndex, highest + 1) }
    }

    deinit { if lock >= 0 { close(lock) } }

    private func loadManifest(_ data: Data) throws {
        guard let json = try JSONSerialization.jsonObject(with: data) as? [String: Any],
              json["project"] is String, let entries = json["takes"] as? [[String: Any]]
        else { throw RecorderError("Unrecognized session.json. Existing files are untouched.") }
        if savedData != nil {
            guard entries.map({ $0["index"] as? Int }) == takes.map({ $0["index"] as? Int }),
                  json["project"] as? String == payload["project"] as? String else {
                throw RecorderError("Session changed externally. Kept the media and left session.json untouched.")
            }
        }
        var highest = 0
        var lastStop = 0.0
        var seen = Set<Int>()
        for entry in entries {
            guard let index = entry["index"] as? Int, index > 0, index < Int.max,
                  let name = entry["dir"] as? String, Self.number(name) == index,
                  seen.insert(index).inserted,
                  let stop = entry["stoppedAtSessionSec"] as? Double, stop.isFinite, stop >= 0
            else { throw RecorderError("Invalid or duplicate take in session.json. Existing files are untouched.") }
            highest = max(highest, index)
            lastStop = max(lastStop, stop)
        }
        nextIndex = max(nextIndex, highest + 1)
        elapsed = lastStop
        takes = entries
        payload = json
        savedData = data
    }

    private static func number(_ name: String) -> Int? {
        guard name.hasPrefix("take-"),
              let n = Int(name.dropFirst(5).prefix(while: { $0.isNumber })), n > 0, n < Int.max else { return nil }
        return n
    }

    var nextName: String { String(format: "take-%03ld", nextIndex) }

    func reserve() throws -> (index: Int, directory: URL) {
        let index = nextIndex
        guard index < Int.max else { throw RecorderError("Take number out of range.") }
        let dir = directory.appendingPathComponent(nextName, isDirectory: true)
        try FileManager.default.createDirectory(at: dir, withIntermediateDirectories: false)
        nextIndex += 1
        return (index, dir)
    }

    func append(_ entry: [String: Any]) throws {
        // Preserve any label corrections made between takes, even while armed.
        if let savedData {
            let data = try Data(contentsOf: manifest)
            if data != savedData { try loadManifest(data) }
        } else if FileManager.default.fileExists(atPath: manifest.path) {
            throw RecorderError("An unexpected session.json appeared. Kept the media and left it untouched.")
        }
        var updated = payload
        updated["takes"] = takes + [entry]
        let data = try JSONSerialization.data(withJSONObject: updated, options: [.prettyPrinted])
        try data.write(to: manifest, options: .atomic)
        takes.append(entry)
        savedData = data
    }
}
