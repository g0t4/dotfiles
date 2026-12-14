import Foundation

func testRecordingSession(in root: URL) throws {
    let fm = FileManager.default
    let clip = root.appendingPathComponent("M1-02")
    let file = clip.appendingPathComponent("session.json")
    let notes = clip.appendingPathComponent("TAKE-NOTES.md")
    let original = Data("keep me".utf8)
    func entry(_ n: Int, _ dir: URL) -> [String: Any] {
        ["index": n, "dir": dir.lastPathComponent, "label": "love", "stoppedAtSessionSec": Double(n * 3)]
    }
    do {
        let session = try RecordingSession(clip)
        try original.write(to: notes)
        for _ in 1...10 {
            let (n, dir) = try session.reserve()
            try original.write(to: dir.appendingPathComponent("camera.mov"))
            try session.append(entry(n, dir))
        }
        withExtendedLifetime(session) {
            precondition((try? RecordingSession(clip)) == nil, "Second recorder acquired the same folder")
        }
    }
    let before = try Data(contentsOf: file)
    do {
        let resumed = try RecordingSession(clip)
        precondition(resumed.elapsed == 30 && resumed.nextName == "take-011")
        let opened = try Data(contentsOf: file)
        precondition(opened == before)
        let (n, dir) = try resumed.reserve()
        precondition(n == 11 && dir.lastPathComponent == "take-011")
        var changed = try JSONSerialization.jsonObject(with: before) as! [String: Any]
        var takes = changed["takes"] as! [[String: Any]]
        takes[2]["label"] = "trash"
        changed["takes"] = takes
        changed["editor"] = "custom metadata"
        try JSONSerialization.data(withJSONObject: changed).write(to: file, options: .atomic)
        try resumed.append(entry(n, dir))
        let written = try JSONSerialization.jsonObject(with: Data(contentsOf: file)) as! [String: Any]
        let entries = written["takes"] as! [[String: Any]]
        precondition(entries.count == 11 && entries[2]["label"] as? String == "trash")
        precondition(written["editor"] as? String == "custom metadata")
        for path in [notes, clip.appendingPathComponent("take-010/camera.mov")] {
            let contents = try Data(contentsOf: path)
            precondition(contents == original)
        }
    }

    try fm.moveItem(at: clip.appendingPathComponent("take-011"), to: root.appendingPathComponent("removed"))
    do {
        let session = try RecordingSession(clip)
        precondition(session.nextName == "take-012")
    }
    for name in ["take-013-production", "take-016-maybe-keep-start", "take-015"] {
        try fm.createDirectory(at: clip.appendingPathComponent(name), withIntermediateDirectories: false)
    }
    do {
        let session = try RecordingSession(clip)
        precondition(session.nextName == "take-017")
        try fm.createDirectory(at: clip.appendingPathComponent("take-017"), withIntermediateDirectories: false)
        precondition((try? session.reserve()) == nil, "Reused an existing take")
    }
    for bad in ["bad JSON", "{}", #"{"project":"clip","takes":[{}]}"#] {
        let bytes = Data(bad.utf8)
        try bytes.write(to: file)
        precondition((try? RecordingSession(clip)) == nil)
        let unchanged = try Data(contentsOf: file)
        precondition(unchanged == bytes)
    }
    let partial = root.appendingPathComponent("incomplete")
    try fm.createDirectory(at: partial.appendingPathComponent("take-010-production"), withIntermediateDirectories: true)
    let recovered = try RecordingSession(partial)
    precondition(recovered.nextName == "take-011")
    precondition((try? RecordingSession(root)) == nil)
    print("PASS  Reopen at 011, protect existing media and notes, respect label edits, gaps, suffixes and directory lock")
}
