import Foundation

@MainActor
func testRecordingCompanion(in root: URL) async throws {
    precondition(TakeAction.jot.label == nil && TakeAction.jot.shortcut == "⌃⌥⇧⌘J")
    precondition(TakeAction.ask.label == nil && TakeAction.ask.shortcut == "⌃⌥⇧⌘A")
    precondition(NoteAnchor.isNote("Note to self, keep that opening!"))
    precondition(!NoteAnchor.isNote("Did I say note to self?"))
    let folder = root.appendingPathComponent("notes")
    try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: false)
    try NoteAnchor(index: nil, seconds: nil, duringTake: false).save("Note to self: intro", in: folder)
    let session = try RecordingSession(folder)
    precondition(session.takes.isEmpty)
    try NoteAnchor(index: 3, seconds: 4.5, duringTake: true).save("Note to self: keep\nthis", in: folder)
    let notes = try Data(contentsOf: folder.appendingPathComponent("spoken-notes.jsonl")).split(separator: 10)
    precondition(notes.count == 2)
    let last = try JSONSerialization.jsonObject(with: notes[1]) as! [String: Any]
    let anchor = last["anchor"] as! [String: Any]
    precondition(anchor["index"] as? Int == 3 && anchor["seconds"] as? Double == 4.5)
    precondition(last["transcript"] as? String == "Note to self: keep\nthis")
    var history = TakeHistory()
    for i in 1...12 {
        history.passages.append(.init(take: "take-\(i)", phrase: .init(start: 12000,
            text: i == 2 ? "The incident commander coordinates the response." : "Moving on.")))
    }
    let match = history.search("Where did I introduce the incident commander?")
    let context = match.context
    precondition(match.cue?.contains("take-2 at 0:12") == true)
    precondition(history.search("Can you rephrase that?").cue == nil)
    precondition(context.contains("incident commander") && !context.contains("take-"))
    if let wav = ProcessInfo.processInfo.environment["SLOP_TALK_FIXTURE"] {
        let question = try await LocalTranscript().read(URL(fileURLWithPath: wav)).map(\.text).joined(separator: " ")
        let reply = history.search(question).cue ?? ""
        precondition(reply.contains("take-2 at 0:12"))
        let answer = try await RecordingCompanion.respond("What does the incident commander do?", context: context, previous: "")
        print("Local model  \(answer)")
        print("Fixture  \(question) → \(reply)")
    }
    print("PASS  Spoken notes preserve wording and take offsets, questions retrieve older passages")
}
