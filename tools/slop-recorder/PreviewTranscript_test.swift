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
        precondition(PreviewTranscript.latest(takes)?.directory == take["dir"])
    }
    let budget = PreviewTranscript.latest([
        ["dir": "a", "durationSec": 60.0], ["dir": "take-004", "label": "maybe", "durationSec": 43.047],
        ["dir": "b", "label": "trash", "durationSec": 90.0],
        ["dir": "c", "label": "production", "durationSec": 15.0]
    ])
    precondition(budget?.header == "TAKE-004  0:43 → ~0:20     CLIP  1:43 → ~0:47")
    typealias Word = PreviewTranscript.Word
    let words = [Word(offsets: .init(from: 400, to: 700), text: " First"),
                 Word(offsets: .init(from: 700, to: 1600), text: " thought."),
                 Word(offsets: .init(from: 1600, to: 2000), text: " Next")]
    let log = "silence_start: 0\n[filter] silence_start: 0.956\n[filter] silence_start: 2.10"
    precondition(PreviewTranscript.paragraphs(words, log: log).map(\.text) == ["First thought.", "Next"])
    precondition(PreviewTranscript.paragraphs(words, log: log).map(\.start) == [400, 1600])
    let restart = words + [Word(offsets: .init(from: 2400, to: 2600), text: " line")]
    precondition(PreviewTranscript.paragraphs(restart, log: "silence_start: 1.78").map(\.text) ==
                 ["First thought.", "Next line"])
    precondition(PreviewTranscript.paragraphs([], log: log).isEmpty)
    print("PASS  Preview narration skips trash and notes and groups words on silence")
}
