import SceneKit

struct AlgorithmData: Decodable {
  struct Lua: Decodable {
    let matrix: [[Int]]
    let calls, moved, forward, reverse, best, sequence: [String]
    let count, shorter, asymmetric: Int
  }
  let old, new: [String]
  let waves: [[[Int]]]
  let runs: [Comparison.Run]
  let lua: Lua
}

extension DiffLesson {
  func algorithmFrame(_ time: Double, _ data: AlgorithmData) -> String {
    let index = min(34, Int(time / 5))
    let chapter = index / 7
    let step = index % 7
    let names = [
      "LCS  ·  weslcs.lua", "Myers  ·  edit graph", "Patience  ·  anchors",
      "Git Histogram  ·  blocks", "devtools.nvim  ·  the trap",
    ]
    let lua = data.lua
    let captions = [
      [
        "Each letter is a line. Which can stay in order?",
        "Rows are old prefixes. Columns are new prefixes.",
        "Same letter? Add one to the upper-left score.",
        "Different? Keep the larger of above and left.",
        "The last cell says three lines can survive.",
        "Above and left both score 3. Your Lua goes up.",
        "Read the matches forward. Your LCS is " + lua.sequence.joined() + ".",
      ],
      [
        "Move right to delete. Move down to insert.",
        "Equal letters give a free diagonal. Take A.",
        "Try one edit each way. Skipping B finds C.",
        "Keep the farthest reach on each diagonal.",
        "Three edits still fall short of the bottom right.",
        "Four edits reach the goal. Now trace one path.",
        "Git keeps ACA. Two deletions and two insertions.",
      ],
      [
        "Count occurrences separately on each side.",
        "A repeats. B, C and D each occur once per side.",
        "Read new positions in old order. B, C, D → 4, 2, 5.",
        "4 then 2 goes backward. The links cross.",
        "C ends earlier than B. D can extend C.",
        "Compare the gaps. The leading A matches too.",
        "With only repeated matches, use Myers in the gap.",
      ],
      [
        "Count old lines, then scan the new file.",
        "The first A matches, but appears twice in old.",
        "C appears once. It replaces A as the best seed.",
        "Skip the frequent A. Try B, another rare line.",
        "Extend B backward. Both neighbors are A.",
        "AB wins on length. Recurse on either side.",
        "D survives on the right. Same ABD as your Lua.",
      ],
      [
        "One change. Move log() to the bottom.",
        "Your Histogram adds counts from both files.",
        "First minimum wins. Old line 1 locks to new 4.",
        "The three calls land on opposite sides of log().",
        "Word LCS runs inside gaps. It cannot cross log().",
        "Reverse the inputs. Now read() wins the tie.",
        "Reversing \(lua.asymmetric)/\(lua.count) orders changes the match count.",
      ],
    ]
    if index != previous {
      previous = index
      for layer in [stage, header, footer] {
        layer.childNodes.forEach { $0.removeFromParentNode() }
      }
      label(names[chapter], header, 0, 0, .white, size: 20, centered: true)
      switch chapter {
      case 0: matrix(data, step)
      case 1: graph(data, step)
      case 2, 3: anchors(data, step, histogram: chapter == 3)
      default: trap(lua, step)
      }
    }
    let t = min(1, (time - Double(index) * 5) / 1.4)
    let u = t * t * (3 - 2 * t)
    for child in stage.childNodes where child.name == "grow" {
      child.scale.x = max(0.001, u)
      child.opacity = u
    }
    stage.eulerAngles.x = -0.12 * sin(.pi * u)
    return "\(chapter+1)   \(names[chapter])     ·     \(step+1)/7\n\(captions[chapter][step])"
  }

  private func note(_ s: String) { label(s, footer, 0, 0, mint, size: 16, centered: true) }
  private func chip(_ text: String, _ x: Double, _ y: Double, _ color: NSColor, width: Double = 54)
  {
    let shape = SCNBox(width: width, height: 43, length: 10, chamferRadius: 5)
    let bg = NSColor(srgbRed: 0.105, green: 0.11, blue: 0.20, alpha: 1)
    let face = material(bg.blended(withFraction: color == muted ? 0.05 : 0.19, of: color)!)
    let edge = material(bg.blended(withFraction: 0.6, of: color)!)
    shape.materials = [face, edge, edge, edge, edge, edge]
    let n = SCNNode(geometry: shape)
    n.position = SCNVector3(x, y, 0)
    stage.addChildNode(n)
    label(text, n, 0, 0, color, size: width > 100 ? 16 : 19, centered: true)
  }

  private func edge(
    _ x: Double, _ y: Double, _ endX: Double, _ endY: Double, _ color: NSColor, thin: Bool = false
  ) {
    let dx = endX - x
    let dy = endY - y
    let length = hypot(dx, dy)
    let n = SCNNode()
    n.position = SCNVector3(x, y, thin ? -12 : -3)
    n.eulerAngles.z = atan2(dy, dx)
    if !thin { n.name = "grow" }
    let box = SCNBox(width: length, height: thin ? 1.1 : 4, length: 1, chamferRadius: 0)
    box.firstMaterial = material(color)
    let bar = SCNNode(geometry: box)
    bar.position.x = length / 2
    n.addChildNode(bar)
    stage.addChildNode(n)
  }

  private func matrix(_ data: AlgorithmData, _ step: Int) {
    let m = data.lua.matrix
    let trace = [[5, 5], [4, 5], [3, 4], [2, 4], [1, 3]]
    let hits = [[4, 5], [2, 4], [1, 3]]
    for i in 0...5 {
      let y = 146 - Double(i) * 60
      let x = Double(i) * 66 - 155
      if i > 0 {
        label(data.old[i - 1], stage, -218, y, amber, centered: true)
        label(data.new[i - 1], stage, x, 180, amber, centered: true)
      }
      for j in 0...5 {
        let point = [i, j]
        var color = muted
        let value = i == 0 || j == 0 ? 0 : m[i - 1][j - 1]
        if step == 0 && i > 0 && j > 0 && data.old[i - 1] == data.new[j - 1] { color = mint }
        if step == 2 && i == 3 && j == 2 || step == 3 && i == 3 && j == 3
          || step == 4 && i == 5 && j == 5
        {
          color = mint
        }
        if step == 2 && point == [2, 1] || step == 3 && [[2, 3], [3, 2]].contains(point) {
          color = amber
        }
        if step == 5 && [[5, 4], [4, 5]].contains(point) { color = amber }
        if step == 5 && point == [5, 5] { color = mint }
        if step == 6 && trace.contains(point) { color = hits.contains(point) ? mint : amber }
        let show =
          step >= 4 || i == 0 || j == 0 || (step == 2 && (i < 3 || i == 3 && j <= 2))
          || (step == 3 && (i < 3 || i == 3 && j <= 3))
        chip(show ? String(value) : color == mint ? "=" : "", Double(j) * 66 - 155, y, color)
      }
    }
    if step == 5 {
      edge(212, -154, 212, -94, mint)
      edge(212, -94, 203, -106, mint)
      edge(212, -94, 221, -106, mint)
    }
    note(
      [
        "Match in order. Gaps allowed.", "Empty prefix → zero matches", "C meets C   •   1 + 1 = 2",
        "C meets A   •   max(1, 2) = 2", "Longest common subsequence = 3",
        "Backtrack from the bottom right", "A  B  D     or     A  C  D     or     A  C  A",
      ][step])
  }

  private func graph(_ data: AlgorithmData, _ step: Int) {
    func x(_ i: Int) -> Double { -148 + Double(i) * 62 }
    func y(_ i: Int) -> Double { 141 - Double(i) * 62 }
    let grid = NSColor(white: 0.32, alpha: 1)
    for i in 0...5 {
      edge(x(i), y(0), x(i), y(5), grid, thin: true)
      edge(x(0), y(i), x(5), y(i), grid, thin: true)
      if i < 5 {
        label(data.old[i], stage, x(i) + 31, 172, rose, centered: true)
        label(data.new[i], stage, -180, y(i) - 31, mint, centered: true)
      }
    }
    let answer = [
      [0, 0, 1, 1], [1, 1, 2, 1], [2, 1, 3, 2], [3, 2, 4, 2], [4, 2, 5, 3], [5, 3, 5, 4],
      [5, 4, 5, 5],
    ]
    for (cost, wave) in data.waves.enumerated() where cost < step {
      for e in wave {
        let color = e[0] == e[2] ? mint : e[1] == e[3] ? rose : amber
        let faded = step == 6 && !answer.contains(e)
        edge(x(e[0]), y(e[1]), x(e[2]), y(e[3]), faded ? grid : color, thin: faded)
      }
    }
    label("OLD →", stage, -203, 172, rose, size: 14, centered: true)
    label("NEW ↓", stage, -191, 141, mint, size: 14, centered: true)
    label("GOAL", stage, 198, -169, amber, size: 13, centered: true)
    note(
      [
        "Right +1    Down +1    Diagonal free", "0 edits   •   A matches",
        "1 edit   •   try both directions", "2 edits   •   follow free matches",
        "3 edits   •   one step left", "4 edits   •   first arrival", "5 + 5 − 2 × 3 = 4 edits",
      ][step])
  }

  private func anchors(_ data: AlgorithmData, _ step: Int, histogram: Bool) {
    let b = [2, 4]
    let c = [3, 2]
    let d = [4, 5]
    let paths =
      histogram
      ? [
        [], [[1, 1]], [c], [b], [[1, 3], b], [[1, 3], b], data.runs[2].pairs,
      ]
      : [
        [], [b, c, d], [b, c, d], [b, c], [c, d], data.runs[1].pairs, data.runs[1].pairs,
      ]
    let pairs = paths[step]
    func x(_ n: Int) -> Double { Double(n - 3) * 82 }
    for side in 0...1 {
      let lines = side == 0 ? data.old : data.new
      let y: Double = side == 0 ? 105 : -105
      for (i, line) in lines.enumerated() {
        let count = lines.filter { $0 == line }.count
        let active = pairs.contains { $0[side] == i + 1 }
        let color = active ? (histogram ? amber : mint) : muted
        chip(line, x(i + 1), y, color, width: 65)
        label("\(i+1)", stage, x(i + 1), y * 1.37, .white, size: 14, centered: true)
        if side == 0 || !histogram {
          label(
            "×\(count)", stage, x(i + 1), y * 1.66, count == 1 ? mint : muted, size: 14,
            centered: true)
        }
      }
      label(side == 0 ? "OLD" : "NEW", stage, -225, y, muted, size: 14, centered: true)
    }
    for pair in pairs {
      let color = histogram ? amber : pair == b && step == 3 ? rose : mint
      edge(x(pair[0]), 83, x(pair[1]), -83, color)
    }
    note(
      (histogram
        ? [
          "Old counts   A ×2   B C D ×1", "A   •   length 1, frequency 2",
          "C   •   length 1, frequency 1", "Look left of B on both sides",
          "AB   •   length 2, rarest count 1", "Split before and after AB", "Git keeps A B D",
        ]
        : [
          "Which letters occur once in both?", "Unique candidates   B C D",
          "New positions   4  2  5", "Only increasing positions can stay",
          "Longest increasing chain   2 → 5", "Keep A C D   •   solve gaps again",
          "Anchors first, then smaller gaps",
        ])[step])
  }

  private func trap(_ lua: AlgorithmData.Lua, _ step: Int) {
    let reverse = step == 5
    let a = reverse ? lua.moved : lua.calls
    let b = reverse ? lua.calls : lua.moved
    let kept = step < 2 ? [] : reverse ? lua.reverse : step == 6 ? lua.best : lua.forward
    func y(_ i: Int) -> Double { Double(1.5 - Double(i)) * 84 }
    for (side, lines) in [a, b].enumerated() {
      let x: Double = side == 0 ? -158 : 158
      label(side == 0 ? "BEFORE" : "AFTER", stage, x, 174, muted, size: 14, centered: true)
      for (i, text) in lines.enumerated() {
        let color = kept.contains(text) ? mint : step < 3 ? muted : side == 0 ? rose : amber
        chip(text + (step == 1 ? "  ×2" : ""), x, y(i), color, width: 172)
      }
    }
    for text in kept {
      edge(-72, y(a.firstIndex(of: text)!), 72, y(b.firstIndex(of: text)!), mint)
    }
    note(
      [
        "Which call would you keep?", "Four ties   •   1 old + 1 new", "First anchor   log()",
        "No shared lines inside either gap", "Forward   −3   +3", "Reversed   −1   +1",
        "\(lua.shorter) of \(lua.count) orders keep fewer than LCS",
      ][step])
  }
}
