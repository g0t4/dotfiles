import SceneKit

// Small integer expression grammar for the illustrative replay. No shell or eval.
struct WarpMath {
  let outputs: [Int]
  let peak: Int

  init?(_ formula: String) {
    guard formula.count <= 36 else { return nil }
    var values = [Int]()
    for index in 0..<160 {
      var rest = formula[...]
      func spaces() { while rest.first == " " { rest.removeFirst() } }
      func atom() -> Int? {
        spaces()
        if rest.first == "(" {
          rest.removeFirst()
          guard let v = expression(0), rest.first == ")" else { return nil }
          rest.removeFirst()
          return v
        }
        if rest.first == "-" {
          rest.removeFirst()
          return atom().map { -$0 }
        }
        if rest.first == "x" { rest.removeFirst(); return index % 32 }
        if rest.first == "b" { rest.removeFirst(); return index / 32 }
        let digits = rest.prefix(while: { $0.isNumber })
        guard let v = Int32(digits) else { return nil }
        rest = rest.dropFirst(digits.count)
        return Int(v)
      }
      func expression(_ minimum: Int) -> Int? {
        guard var value = atom() else { return nil }
        while true {
          spaces()
          guard let op = rest.first, "+-*/%".contains(op) else { break }
          let precedence = "+-".contains(op) ? 1 : 2
          if precedence < minimum { break }
          rest.removeFirst()
          guard let rhs = expression(precedence + 1) else { return nil }
          switch op {
          case "+": value += rhs
          case "-": value -= rhs
          case "*": value *= rhs
          case "/" where rhs != 0: value /= rhs
          case "%" where rhs != 0: value %= rhs
          default: return nil
          }
          guard Int32(exactly: value) != nil else { return nil }
        }
        return value
      }
      guard let result = expression(0), rest.isEmpty, Int32(exactly: result) != nil else { return nil }
      values.append(result)
    }
    outputs = values
    peak = max(31, values.map(abs).max()!)
  }

  func shade(_ value: Int) -> NSColor {
    let magnitude = CGFloat(abs(value)) / CGFloat(peak)
    return NSColor(srgbRed: 0.14 * (0.2 + magnitude * 0.8), green: 0.2 + magnitude * 0.8,
                   blue: 0.45 * (0.2 + magnitude * 0.8), alpha: 1)
  }
}



// One block per warp in this specific <<<5,32>>> example.
// The clock illustrates program order within each lane, not GPU issue times.
final class WarpsLab: NSView, InteractiveLab {
  var onChange: (() -> Void)?
  private(set) var paused = false
  private(set) var elapsed = 0.0
  private var last = ProcessInfo.processInfo.systemUptime
  private let slider = NSSlider(value: 0, minValue: 0, maxValue: 10, target: nil, action: nil)
  private let status = NSTextField(labelWithString: "")
  private var threads = [SCNNode]()
  private var packets = [SCNNode]()
  private var before = [SCNNode]()
  private var rows = [SCNNode]()
  private var labels = [SCNNode]()
  private var captions = [SCNNode]()
  private var modes = [SCNNode]()
  private var results = [SCNNode]()
  private(set) var split = false
  private let lane = 7
  private let board: LessonBoard
  private let colors: [NSColor]
  private var expression = "x + 1"
  private var math = WarpMath("x + 1")!
  private let formula = NSTextField(string: "x + 1")
  private let toggle = NSButton()
  private var valueColors = true
  private var painted: Bool?
  private let legend = SCNNode()
  var instruction: String {
    "E edit   ·   x lane   ·   b block   ·   V color\nB layout    ← → step    R replay"
  }

  static func address(_ block: Int, _ checkpoint: Int, _ lane: Int, split: Bool) -> Int {
    ((split ? 2 * block : 0) + checkpoint) * 32 + lane
  }

  required init?(coder: NSCoder) { fatalError() }
  init(hands: Hands) {
    let b = LessonBoard(hands)
    board = b
    colors = [b.mint, .systemCyan, .systemPurple, b.rose, b.amber]
    super.init(frame: NSRect(x: 0, y: 26, width: 520, height: 94))
    b.stage.addChildNode(legend)
    func tile(_ tint: NSColor, _ w: CGFloat, _ h: CGFloat) -> SCNNode {
      let box = SCNBox(width: w, height: h, length: 6, chamferRadius: 1.3)
      box.materials = [1.0,0.55,0.6,0.7,0.9,0.45].map {
        b.material(tint.blended(withFraction: 1 - $0, of: .black)!)
      }
      let n = SCNNode(geometry: box)
      n.eulerAngles.x = 0.32
      n.eulerAngles.y = -0.18
      return n
    }
    b.label("5 BLOCKS   ×   32 THREADS", b.header, 0, 3, .white, size: 22, centered: true)
    b.label("kernel<<<5, 32>>>   ·   one warp per block", b.header, 0, -25, b.muted, size: 14, centered: true)
    for i in [0, 7, 15, 23, 31] {
      b.label(String(i), b.stage, x(i), 154, i == lane ? .white : b.muted, size: 13, centered: true)
    }
    b.label("LANE", b.stage, -212, 154, b.muted, size: 12, centered: true)
    for block in 0..<5 {
      let y = CGFloat(130 - block*22)
      let color = colors[block]
      b.label("B\(block)", b.stage, -212, y, color, size: 15, centered: true)
      let cube = tile(color, 9, 11)
      let drop = tile(color, 8, 7)
      for i in 0..<32 {
        let thread = cube.clone()
        thread.position = SCNVector3(x(i), y, 0)
        b.stage.addChildNode(thread)
        thread.geometry = thread.geometry?.copy() as? SCNGeometry
        threads.append(thread)
        let packet = drop.clone()
        b.stage.addChildNode(packet)
        packet.geometry = packet.geometry?.copy() as? SCNGeometry
        packets.append(packet)
        let stored = drop.clone()
        b.stage.addChildNode(stored)
        stored.geometry = stored.geometry?.copy() as? SCNGeometry
        before.append(stored)
      }
    }
    for cp in 0...1 {
      let n = SCNNode()
      b.stage.addChildNode(n)
      results.append(n)
      for block in 0..<5 {
        b.label(String(lane+cp), n, 221, CGFloat(130-block*22), .white, size: 15, centered: true)
      }
    }
    b.label("x @7", b.stage, 221, 154, b.muted, size: 12, centered: true)
    for r in 0..<10 {
      let line = SCNNode()
      let cell = tile(NSColor(srgbRed: 0.22, green: 0.22, blue: 0.34, alpha: 1), 10, 8)
      for i in 0..<32 {
        let slot = cell.clone()
        slot.position.x = x(i)
        line.addChildNode(slot)
      }
      let row = line.flattenedClone()
      b.stage.addChildNode(row)
      rows.append(row)
      let label = SCNNode()
      b.label("[\(r)]", label, -212, 0, b.muted, size: 12, centered: true)
      b.stage.addChildNode(label)
      labels.append(label)
    }
    for separate in [false, true] {
      let m = SCNNode()
      b.stage.addChildNode(m)
      modes.append(m)
      b.label(separate ? "10 rows   ·   one writer per cell" : "5 rows   ·   five writers per used cell",
              m, 0, -191, separate ? b.mint : b.rose, size: 17, centered: true)
      b.label(separate ? "base = 2 * blockIdx.x" : "base = 0   ·   rows 2–4 unused",
              m, 0, -216, b.muted, size: 15, centered: true)
    }
    for (i, text) in ["x = threadIdx.x", "rows[base].values[i] = x", "x += 1",
                      "rows[base + 1].values[i] = x"].enumerated() {
      let caption = SCNNode()
      b.stage.addChildNode(caption)
      b.label(text, caption, 0, 10, i == 2 ? b.amber : .white, size: 18, centered: true)
      captions.append(caption)
    }
    appearance = NSAppearance(named: .darkAqua)
    status.frame = NSRect(x: 0, y: 28, width: 520, height: 24)
    status.alignment = .center
    status.font = .monospacedSystemFont(ofSize: 14, weight: .medium)
    status.textColor = .white
    addSubview(status)
    slider.frame = NSRect(x: 16, y: 2, width: 488, height: 22)
    slider.target = self
    slider.action = #selector(scrub)
    slider.setAccessibilityLabel("Illustrated kernel progress")
    addSubview(slider)
    formula.frame = NSRect(x: 46, y: 62, width: 273, height: 25)
    formula.font = .monospacedSystemFont(ofSize: 14, weight: .medium)
    formula.target = self
    formula.action = #selector(applyFormula)
    formula.setAccessibilityLabel("Integer expression using x for lane and b for block")
    formula.toolTip = "x = lane, b = block. Try x * 2, 31 - x, or b * 32 + x"
    addSubview(formula)
    let prefix = NSTextField(labelWithString: "x =")
    prefix.frame = NSRect(x: 14, y: 65, width: 31, height: 19)
    addSubview(prefix)
    let apply = NSButton(title: "Apply ↵", target: self, action: #selector(applyFormula))
    apply.frame = NSRect(x: 320, y: 59, width: 86, height: 31)
    addSubview(apply)
    toggle.frame = NSRect(x: 406, y: 59, width: 107, height: 31)
    toggle.target = self
    toggle.action = #selector(toggleColors)
    addSubview(toggle)
    refreshMath()
    render(0)
  }

  @objc private func applyFormula() {
    guard let next = WarpMath(formula.stringValue) else {
      status.stringValue = "Check x, b, + − * / % ( ), range and division by zero"
      paused = true
      onChange?()
      formula.selectText(nil)
      return
    }
    window?.makeFirstResponder(nil)
    math = next
    expression = formula.stringValue
    refreshMath()
    seek(paused ? elapsed : 0, pause: paused)
  }

  @objc private func toggleColors() {
    valueColors.toggle()
    refreshMath()
    render(elapsed)
  }

  private func refreshMath() {
    toggle.title = valueColors ? "Blocks · V" : "Values · V"
    let operation = captions[2]
    operation.childNodes.forEach { $0.removeFromParentNode() }
    board.label("x = " + expression, operation, 0, 10, board.amber,
                size: expression.count > 28 ? 15 : 18, centered: true)
    let output = results[1]
    output.childNodes.forEach { $0.removeFromParentNode() }
    for block in 0..<5 {
      let text = String(math.outputs[block*32+lane])
      board.label(text, output, 221, CGFloat(130-block*22), .white,
                  size: min(15, 85 / CGFloat(text.count)), centered: true)
    }
    legend.childNodes.forEach { $0.removeFromParentNode() }
    if valueColors {
      board.label("|x|  0", legend, -147, -216, board.muted, size: 14, centered: true)
      for i in 0...31 {
        let swatch = SCNPlane(width: 6.5, height: 9)
        swatch.firstMaterial = board.material(math.shade(i * math.peak / 31))
        let node = SCNNode(geometry: swatch)
        node.position = SCNVector3(CGFloat(i*6-93), -216, 1)
        legend.addChildNode(node)
      }
      board.label(String(math.peak), legend, 165, -216, board.muted, size: 14, centered: true)
    }
    painted = nil
  }

  private func paint(_ after: Bool) {
    guard painted != after else { return }
    painted = after
    var palette = [Int: [SCNMaterial]]()
    func materials(_ value: Int, _ block: Int) -> [SCNMaterial] {
      let key = valueColors ? abs(value) : block
      if let cached = palette[key] { return cached }
      let tint = valueColors ? math.shade(value) : colors[block]
      let faces = [1.0,0.55,0.6,0.7,0.9,0.45].map {
        board.material(tint.blended(withFraction: 1 - $0, of: .black)!)
      }
      palette[key] = faces
      return faces
    }
    for i in threads.indices {
      let original = materials(i%32, i/32)
      let current = after ? materials(math.outputs[i], i/32) : original
      threads[i].geometry?.materials = current
      packets[i].geometry?.materials = current
      before[i].geometry?.materials = original
    }
  }

  private func x(_ i: Int) -> CGFloat { CGFloat(i*12 - 186) }
  @objc private func scrub() { seek(slider.doubleValue) }
  private func seek(_ t: Double, pause: Bool = true) {
    paused = pause
    last = ProcessInfo.processInfo.systemUptime
    render(t)
    onChange?()
  }

  func render(_ t: Double) {
    elapsed = t
    slider.doubleValue = t
    let phase = t < 1.5 ? 0 : t < 4.5 ? 1 : t < 6 ? 2 : 3
    let incremented = t >= 5
    paint(incremented)
    legend.isHidden = !valueColors
    for m in modes { m.childNodes.last?.isHidden = valueColors }
    let count = split ? 10 : 5
    for i in modes.indices { modes[i].isHidden = (i == 1) != split }
    for i in captions.indices { captions[i].isHidden = i != phase }
    results[0].isHidden = incremented
    results[1].isHidden = !incremented
    for r in rows.indices {
      rows[r].isHidden = r >= count
      labels[r].isHidden = r >= count
      rows[r].position.y = CGFloat(-26 - r * (split ? 15 : 29))
      labels[r].position.y = rows[r].position.y
    }
    let pulse = CGFloat(max(0, 1 - abs(t-5)*2.5))
    let cell = t >= 6 ? 1 : 0
    let u = CGFloat(max(0, min(1, (t - (cell == 0 ? 1.5 : 6)) / 1.8)))
    let travel = u*u*(3-2*u)
    for i in threads.indices {
      let block = i/32
      let selected = i%32 == lane
      let thread = threads[i]
      thread.opacity = valueColors || selected ? 1 : 0.55 + 0.45*pulse
      thread.scale.y = (selected ? 1.25 : 1) + pulse*0.42
      let stored = before[i]
      stored.isHidden = phase < 2
      if !stored.isHidden {
        let row = Self.address(block, 0, i%32, split: split)/32
        let offset = split ? 0 : CGFloat(block-2)*2
        stored.position = SCNVector3(thread.position.x+offset, rows[row].position.y, 12)
        stored.scale.x = split ? 1 : 0.22
      }
      let packet = packets[i]
      packet.isHidden = phase == 0 || phase == 2
      if packet.isHidden { continue }
      let row = Self.address(block, cell, i%32, split: split)/32
      let pos = thread.position
      let y = pos.y + (rows[row].position.y-pos.y)*travel
      // Keep all five writers visible inside a contested cell.
      let offset = split ? 0 : CGFloat(block-2)*2*travel
      packet.opacity = min(1, abs(y-10)/20)
      packet.position = SCNVector3(pos.x+offset, y, 15 + CGFloat(block))
      packet.scale.x = split ? 1 : 1 - 0.78*travel
    }
    status.stringValue = [
      "Lane 7 starts at 7 in every block",
      split ? "Before → rows 0, 2, 4, 6, 8" : "Before → all five blocks target row 0, lane 7",
      "Each thread computes its new x",
      split ? "After → rows 1, 3, 5, 7, 9" : "After → all five blocks target row 1, lane 7"
    ][phase]
  }

  func tick() {
    guard !paused else { return }
    let now = ProcessInfo.processInfo.systemUptime
    let t = elapsed + now - last
    last = now
    if t >= 10 { split.toggle() }
    render(t.truncatingRemainder(dividingBy: 10))
  }

  func handle(_ event: NSEvent) -> Bool {
    switch event.keyCode {
    case 14: formula.selectText(nil)
    case 9: if !event.isARepeat { toggleColors() }
    case 11:
      if !event.isARepeat { split.toggle(); render(elapsed) }
    case 15: seek(0, pause: false)
    case 49:
      if !event.isARepeat { seek(elapsed, pause: !paused) }
    case 123, 124:
      let steps = [0.0, 2.4, 3.5, 5.1, 6.9, 8.0]
      seek(event.keyCode == 123 ? steps.last { $0 < elapsed } ?? 0 : steps.first { $0 > elapsed } ?? 8)
    default: return false
    }
    return true
  }
}
