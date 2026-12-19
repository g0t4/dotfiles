import SceneKit

struct DiffLine: Decodable {
  let side, number, row, patch: Int
  let text, mark: String
  let spans: [[Int]]
}

class LessonBoard {
  let stage = SCNNode()
  private let camera: SCNCamera
  let background = NSColor(srgbRed: 0.065, green: 0.058, blue: 0.135, alpha: 1)
  private let back = SCNBox(width: 518, height: 488, length: 24, chamferRadius: 12)

  func resize(to size: CGSize) {
    camera.orthographicScale = size.height / 2
    back.width = size.width - 2
    back.height = size.height - 32
  }

  let header = SCNNode()
  let footer = SCNNode()
  let mint = NSColor(srgbRed: 0.45, green: 1, blue: 0.77, alpha: 1)
  let rose = NSColor(srgbRed: 1, green: 0.51, blue: 0.65, alpha: 1)
  let amber = NSColor(srgbRed: 1, green: 0.78, blue: 0.31, alpha: 1)
  let muted = NSColor(srgbRed: 0.69, green: 0.71, blue: 0.86, alpha: 1)

  init(_ hands: Hands) {
    camera = hands.camera.camera!
    let root = hands.scene.rootNode
    for child in root.childNodes where child.camera == nil && child.light == nil {
      child.isHidden = true
    }
    root.addChildNode(stage)
    hands.camera.position = SCNVector3(0, 0, 550)
    hands.camera.camera!.zFar = 1100
    hands.camera.camera!.orthographicScale = 260
    hands.camera.camera!.screenSpaceAmbientOcclusionIntensity = 0
    back.firstMaterial = material(background)
    let board = SCNNode(geometry: back)
    board.position.z = -65
    root.addChildNode(board)
    for (node, y) in [(header, 210), (footer, -211)] {
      root.addChildNode(node)
      node.position.y = CGFloat(y)
    }
  }

  func material(_ color: NSColor) -> SCNMaterial {
    let m = SCNMaterial()
    m.diffuse.contents = color
    m.lightingModel = .constant
    return m
  }

  func label(
    _ str: String, _ parent: SCNNode, _ x: CGFloat, _ y: CGFloat, _ color: NSColor,
    size: CGFloat = 17, centered: Bool = false
  ) {
    guard !str.isEmpty else { return }
    let geo = SCNText(string: str, extrusionDepth: 0)
    geo.font = NSFont(name: "Menlo-Bold", size: size)
    geo.flatness = 0.12
    geo.firstMaterial = material(color)
    let n = SCNNode(geometry: geo)
    let (lo, hi) = n.boundingBox
    n.pivot = SCNMatrix4MakeTranslation(centered ? (lo.x + hi.x) / 2 : 0, (lo.y + hi.y) / 2, 0)
    n.position = SCNVector3(x, y, 8)
    parent.addChildNode(n)
  }

}

// One node per source line. The view can seek directly to any frame.
final class DiffLesson: LessonBoard {
  var previous = -1
  private var tiles: [(DiffLine, SCNNode)] = []
  private let samples: [Comparison]
  var algorithms: AlgorithmData?
  var chapters: Int { algorithms == nil ? max(1, samples.count) : 5 }
  var duration: Double { 35 * Double(chapters) }
  init(_ hands: Hands, lines: [DiffLine], samples: [Comparison] = []) {
    self.samples = samples
    super.init(hands)
    for line in lines {
      let tile = SCNNode()
      stage.addChildNode(tile)
      tiles.append((line, tile))
    }
  }

  private func decorate(_ step: Int) {
    let titles = [
      "Two Python files", "Same number, different line", "Git   •   one unified hunk",
      "wes-diff   •   split the hunk", "Match unchanged blocks", "Pair the remaining edit",
      "Compare tokens inside the pair",
    ]
    let notes = [
      "BEFORE                    AFTER", "Only line 1 still matches by number",
      "− old only     + new only     · both", "− goes left      + goes right",
      "Old 2 = new 3   •   load()", "Old 3 and new 4 fill the same gap",
      "One insertion   •   one value change",
    ]
    header.childNodes.forEach { $0.removeFromParentNode() }
    footer.childNodes.forEach { $0.removeFromParentNode() }
    label(titles[step], header, 0, 0, .white, size: 20, centered: true)
    label(notes[step], footer, 0, 0, mint, size: 16, centered: true)
    for (line, tile) in tiles {
      tile.childNodes.forEach { $0.removeFromParentNode() }
      let tokensOnly = step == 6 && !line.spans.isEmpty
      let accent: NSColor
      if step == 1 && line.number > 1 {
        accent = amber
      } else if step == 4 && line.mark == " " {
        accent = mint
      } else if step >= 2 && line.mark != " " && !tokensOnly {
        accent = line.side == 0 ? rose : mint
      } else {
        accent = muted
      }
      let box = SCNBox(width: 239, height: 43, length: 11, chamferRadius: 5)
      let base = NSColor(srgbRed: 0.13, green: 0.13, blue: 0.22, alpha: 1)
      let face = material(base.blended(withFraction: accent == muted ? 0 : 0.11, of: accent)!)
      let edge = material(base.blended(withFraction: 0.42, of: accent)!)
      box.materials = [face, edge, edge, edge, edge, edge]
      tile.addChildNode(SCNNode(geometry: box))
      let prefix = step == 2 ? (line.mark == " " ? "·" : line.mark) : String(line.number)
      label(prefix, tile, -106, 0, accent)
      let code = line.text.drop(while: { $0 == " " })
      let indent = line.text.count - code.count
      let x: CGFloat = indent > 0 ? -60 : -81
      if tokensOnly {
        let changed = line.side == 0 ? rose : mint
        let characters = Array(line.text)
        var start = indent
        func run(to end: Int, color: NSColor) {
          guard end > start else { return }
          label(
            String(characters[start..<end]), tile, x + CGFloat(start - indent) * 10.25, 0, color)
          start = end
        }
        for span in line.spans {
          run(to: span[0], color: .white)
          run(to: span[1], color: changed)
        }
        run(to: characters.count, color: .white)
      } else {
        label(String(code), tile, x, 0, step >= 2 && line.mark != " " ? accent : .white)
      }
    }
  }

  func frame(_ time: Double) -> String {
    if let algorithms { return algorithmFrame(time, algorithms) }
    if !samples.isEmpty { return comparisonFrame(time) }
    let step = min(6, Int(time / 5))
    let t = min(1, (time - Double(step) * 5) / 1.7)
    let u = t * t * (3 - 2 * t)
    let pulse = sin(.pi * u)
    SCNTransaction.begin()
    SCNTransaction.disableActions = true
    defer { SCNTransaction.commit() }
    if previous != step {
      decorate(step)
      previous = step
    }
    let unified = step == 2 ? u : step == 3 ? 1 - u : 0
    let alignment = step == 4 ? u : step > 4 ? 1.0 : 0
    stage.eulerAngles.x = (step == 2 || step == 3) ? -0.32 * pulse : 0
    for (line, tile) in tiles {
      let side = line.side == 0 ? -1.0 : 1.0
      let row = Double(line.number - 1) * (1 - alignment) + Double(line.row) * alignment
      let y = (2.5 - row) * 55
      let lift =
        step == 1
        ? line.number > 1 : step == 4 ? line.mark == " " : step >= 5 && !line.spans.isEmpty
      tile.position = SCNVector3(
        side * 124 * (1 - unified), y * (1 - unified) + (3 - Double(line.patch)) * 52 * unified,
        (lift ? 26 * pulse : 0) + side * 20 * sin(.pi * unified))
      tile.eulerAngles.y = side * (lift ? 0.34 * pulse : 0.25 * sin(.pi * unified))
      tile.opacity = line.side == 1 && line.mark == " " ? 1 - unified : 1
      if step == 5 && !lift { tile.opacity = 0.37 }
    }
    return [
      "1   Spot the two edits\nWhat changed below def run()?",
      "2   A misleading comparison\nOne insertion shifts every later line.",
      "3   Git finds shared lines\nIt keeps load(), send() and close().",
      "4   Rebuild the two sides\nContext lines belong to both files.",
      "5   SequenceMatcher finds matches\nA gap lets load() line up again.",
      "6   Between load() and send()\nOne old line faces one new line.",
      "7   Zoom in to words\nOnly the number changed here.",
    ][step]
  }
}

struct Comparison: Decodable {
  struct Run: Decodable {
    let name: String
    let pairs, aligned: [[Int]]
    let hunks: Int
  }
  let old, new: [String]
  let visible: [Int]
  let runs: [Run]
  let same: Bool
}

extension DiffLesson {
  private func comparisonFrame(_ time: Double) -> String {
    let index = min(Int(time / 5), samples.count * 7 - 1)
    let chapter = index / 7
    let step = index % 7
    let sample = samples[chapter]
    let captions = [
      [
        "Which lines would you keep?", "Myers keeps both ticks. Only save() moves.",
        "Patience keeps the only unique line, save().", "Histogram also keeps save() in this case.",
        "Crossing links cannot coexist in one patch.", "One move or two? Both patches work.",
        "The second pass pairs the ticks for all three.",
      ],
      [
        "Five lines. Can you keep three in order?", "Myers keeps A, C and the second A.",
        "Patience keeps A, C and D.", "Histogram keeps A, B and D.",
        "All three report +2 and −2. Different lines!", "Hide unanimous links. Watch the second A.",
        "wes-diff pairs old A1 with new A3, then B and D.",
      ],
      [
        "rn body indented four spaces. Six of 59 rows shown.",
        "Myers matches return 1 from line 46 to 56.",
        "Patience also pairs two unrelated else: lines.",
        "Histogram pairs return 1 from 46 to 37.",
        "8sp means eight leading spaces.",
        "None of these selected links is unanimous.",
        "Ignoring leading spaces pairs all 59 by position.",
      ],
      [
        "Move save() again. This time, seven ticks.",
        "Myers keeps seven ticks. Git splits the patch.",
        "Patience keeps save(). All ticks are in one hunk.",
        "Histogram also gives us one big hunk.",
        "Same disagreement as sample 1. More context.",
        "Three context lines per end leave one out.",
        "Myers omits old 5 ↔ new 4. The others show it.",
      ],
    ]
    if previous != index {
      previous = index
      drawComparison(sample, step: step, chapter: chapter)
    }
    let t = min(1, (time - Double(index) * 5) / 1.4)
    let u = t * t * (3 - 2 * t)
    for node in stage.childNodes {
      if node.name == "link" {
        node.scale.x = max(0.0001, u)
        node.opacity = u
      } else {
        node.eulerAngles.y = (node.position.x < 0 ? 1 : -1) * 0.25 * sin(u * .pi)
      }
    }
    let title = [
      "Repeated calls", "Three equally short patches", "rn · indentation", "One hunk or two?",
    ][chapter]
    return "\(chapter+1)   \(title)     ·     \(step+1)/7\n\(captions[chapter][step])"
  }

  private func drawComparison(_ sample: Comparison, step: Int, chapter: Int) {
    for parent in [header, footer, stage] {
      parent.childNodes.forEach { $0.removeFromParentNode() }
    }
    let colors = [NSColor(srgbRed: 0.46, green: 0.79, blue: 1, alpha: 1), mint, amber]
    let selected = (1...3).contains(step) ? step - 1 : nil
    let title = [
      "Before             After", "Myers", "Patience", "Histogram",
      "Overlay the matches",
      chapter == 3 ? "Myers   •   context in the patch" : "Only disagreements",
      "wes-diff -y   •   second pass",
    ][step]
    label(title, header, 0, 0, .white, size: 21, centered: true)
    let shared = sample.runs.map { Set($0.pairs) }.reduce(Set(sample.runs[0].pairs)) {
      $0.intersection($1)
    }
    var paths: [(pairs: [[Int]], color: NSColor, offset: Double)] = []
    if let selected {
      let run = sample.runs[selected]
      paths = [(run.pairs, colors[selected], 0)]
      let n = run.pairs.count
      let unit = run.hunks == 1 ? "hunk" : "hunks"
      label(
        "\(n) kept    −\(sample.old.count-n)    +\(sample.new.count-n)    \(run.hunks) \(unit)",
        footer, 0,
        0, colors[selected], size: 16, centered: true)
    } else if step == 6 && !sample.same {
      for (i, run) in sample.runs.enumerated() {
        paths.append((run.aligned, colors[i], Double(i - 1) * 7))
        label(run.name, footer, CGFloat(i - 1) * 155, 0, colors[i], size: 17, centered: true)
      }
    } else if step == 5 && chapter == 3 {
      let run = sample.runs[0]
      paths = [(run.aligned, colors[0], 0)]
      label(
        "Myers    3 ticks  +  gap  +  3 ticks", footer, 0, 0, colors[0], size: 16, centered: true)
    } else if step == 4 || step == 5 {
      for (i, run) in sample.runs.enumerated() {
        paths.append(
          (run.pairs.filter { step == 4 || !shared.contains($0) }, colors[i], Double(i - 1) * 7))
        label(run.name, footer, CGFloat(i - 1) * 155, 0, colors[i], size: 17, centered: true)
      }
    } else if step == 6 {
      paths = [(sample.runs[0].aligned, mint, 0)]
      label(
        "All three side-by-side views agree", footer,
        0, 0, mint, size: 16, centered: true)
    } else {
      label(
        chapter == 2 ? "Line numbers shown • spaces counted" : "A link means Git kept both lines",
        footer, 0, 0, muted, size: 16, centered: true)
    }
    let spacing = min(104.0, 296.0 / Double(sample.visible.count - 1))
    func y(_ i: Int) -> Double { (Double(sample.visible.count - 1) / 2 - Double(i)) * spacing }
    for (side, lines) in [sample.old, sample.new].enumerated() {
      for (i, number) in sample.visible.enumerated() {
        let matches = paths.filter { $0.pairs.contains { $0[side] == number } }
        let color = matches.first?.color ?? muted
        let tile = SCNNode()
        tile.position = SCNVector3(side == 0 ? -169 : 169, y(i), 0)
        let box = SCNBox(width: 158, height: min(46, spacing - 5), length: 12, chamferRadius: 5)
        let base = NSColor(srgbRed: 0.13, green: 0.13, blue: 0.22, alpha: 1)
        let face = material(base.blended(withFraction: matches.isEmpty ? 0 : 0.13, of: color)!)
        let edge = material(base.blended(withFraction: 0.52, of: color)!)
        box.materials = [face, edge, edge, edge, edge, edge]
        tile.addChildNode(SCNNode(geometry: box))
        let line = lines[number - 1]
        let code = line.drop(while: { $0 == " " })
        label(String(number), tile, -69, 0, color, size: 14)
        label(String(code), tile, -39, 0, .white, size: chapter == 2 ? 15 : 18)
        if chapter == 2 { label("\(line.count-code.count)sp", tile, 44, 0, muted, size: 12) }
        if step > 0 && matches.isEmpty { tile.opacity = 0.48 }
        stage.addChildNode(tile)
      }
    }
    for path in paths {
      for pair in path.pairs {
        guard let a = sample.visible.firstIndex(of: pair[0]),
          let b = sample.visible.firstIndex(of: pair[1])
        else { continue }
        let link = SCNNode()
        link.name = "link"
        link.position = SCNVector3(-90, y(a) + path.offset, path.offset * 1.6)
        let dy = y(b) - y(a)
        link.eulerAngles.z = atan2(dy, 180)
        let length = hypot(180, dy)
        let bar = SCNBox(width: length, height: 3.4, length: 2, chamferRadius: 0.8)
        bar.firstMaterial = material(path.color)
        let segment = SCNNode(geometry: bar)
        segment.position.x = length / 2
        link.addChildNode(segment)
        stage.addChildNode(link)
      }
    }
  }
}
