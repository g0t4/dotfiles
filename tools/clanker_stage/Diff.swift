import SceneKit

struct DiffLine: Decodable {
  let side, number, row, patch: Int
  let text, mark: String
  let spans: [[Int]]
}

// One node per source line. The view can seek directly to any frame.
final class DiffLesson {
  private let stage = SCNNode()
  private var tiles: [(DiffLine, SCNNode)] = []
  private let header = SCNNode()
  private let footer = SCNNode()
  private var previous = -1
  private let mint = NSColor(srgbRed: 0.45, green: 1, blue: 0.77, alpha: 1)
  private let rose = NSColor(srgbRed: 1, green: 0.51, blue: 0.65, alpha: 1)
  private let amber = NSColor(srgbRed: 1, green: 0.78, blue: 0.31, alpha: 1)
  private let muted = NSColor(srgbRed: 0.69, green: 0.71, blue: 0.86, alpha: 1)

  init(_ hands: Hands, lines: [DiffLine]) {
    let root = hands.scene.rootNode
    for child in root.childNodes where child.camera == nil && child.light == nil {
      child.isHidden = true
    }
    root.addChildNode(stage)
    hands.camera.position = SCNVector3(0, 0, 550)
    hands.camera.camera!.zFar = 1100
    hands.camera.camera!.orthographicScale = 260
    hands.camera.camera!.screenSpaceAmbientOcclusionIntensity = 0
    let back = SCNBox(width: 518, height: 488, length: 24, chamferRadius: 12)
    back.firstMaterial = material(NSColor(srgbRed: 0.065, green: 0.058, blue: 0.135, alpha: 1))
    let board = SCNNode(geometry: back)
    board.position.z = -65
    root.addChildNode(board)
    for (node, y) in [(header, 210), (footer, -211)] {
      root.addChildNode(node)
      node.position.y = CGFloat(y)
    }
    for line in lines {
      let tile = SCNNode()
      stage.addChildNode(tile)
      tiles.append((line, tile))
    }
  }

  private func material(_ color: NSColor) -> SCNMaterial {
    let m = SCNMaterial()
    m.diffuse.contents = color
    m.lightingModel = .constant
    return m
  }

  private func label(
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
          label(String(characters[start..<end]), tile, x + CGFloat(start - indent) * 10.25, 0, color)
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
