import SceneKit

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
  var instruction: String {
    "B   Compare row layouts     R   Replay\n← →   Step through the kernel"
  }

  static func address(_ block: Int, _ checkpoint: Int, _ lane: Int, split: Bool) -> Int {
    ((split ? 2 * block : 0) + checkpoint) * 32 + lane
  }

  required init?(coder: NSCoder) { fatalError() }
  init(hands: Hands) {
    let b = LessonBoard(hands)
    super.init(frame: NSRect(x: 0, y: 26, width: 520, height: 60))
    let colors: [NSColor] = [b.mint, .systemCyan, .systemPurple, b.rose, b.amber]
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
    b.label("increment<<<5, 32>>>   ·   one warp per block", b.header, 0, -25, b.muted, size: 14, centered: true)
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
        threads.append(thread)
        let packet = drop.clone()
        b.stage.addChildNode(packet)
        packets.append(packet)
        let stored = drop.clone()
        b.stage.addChildNode(stored)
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
    render(0)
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
      thread.opacity = selected ? 1 : 0.55 + 0.45*pulse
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
      "Each thread increments its own register",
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
