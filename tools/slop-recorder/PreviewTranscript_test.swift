import Foundation

func testPreviewTranscript() {
    var takes: [[String: Any]] = []
    precondition(PreviewTranscript.latest(takes) == nil)
    for label in ["love", "maybe", ""] {
        var take = ["dir": "take-\(takes.count)"]
        if !label.isEmpty { take["label"] = label }
        takes.append(take)
        takes.append(["dir": "bad", "label": "trash"])
        takes.append(["dir": "note", "label": "production"])
        takes.append(["dir": "excluded", "excludeFromEdit": true])
        precondition(PreviewTranscript.latest(takes) == take["dir"])
    }
    typealias Word = PreviewTranscript.Word
    let words = [Word(offsets: .init(from: 400, to: 700), text: " First"),
                 Word(offsets: .init(from: 700, to: 1600), text: " thought."),
                 Word(offsets: .init(from: 1600, to: 2000), text: " Next")]
    let log = "silence_start: 0\n[filter] silence_start: 0.956\n[filter] silence_start: 2.10"
    precondition(PreviewTranscript.paragraphs(words, log: log) == ["First thought.", "Next"])
    let restart = words + [Word(offsets: .init(from: 2400, to: 2600), text: " line")]
    precondition(PreviewTranscript.paragraphs(restart, log: "silence_start: 1.78") ==
                 ["First thought.", "Next line"])
    precondition(PreviewTranscript.paragraphs([], log: log).isEmpty)
    print("PASS  Preview narration skips trash and notes and groups words on silence")
}
