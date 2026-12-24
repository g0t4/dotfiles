import SceneKit

// Batch the 30,000 cubes into complete layers, rows and a short unfinished row.
private final class TokenStack {
  private let layer = SCNNode()
  private let row = SCNNode()
  private var layers = [SCNNode]()
  private var rows = [SCNNode]()
  private var cubes = [SCNNode]()

  init(_ board: LessonBoard, x: CGFloat, color: NSColor) {
    let tilt = SCNNode()
    board.stage.addChildNode(tilt)
    tilt.position = SCNVector3(x, -111, 90)
    tilt.eulerAngles.x = 0.46
    let root = SCNNode()
    tilt.addChildNode(root)
    root.eulerAngles.y = -0.32
    let tray = SCNBox(width: 194, height: 5, length: 125, chamferRadius: 2)
    tray.firstMaterial = board.material(NSColor(srgbRed: 0.25, green: 0.25, blue: 0.41, alpha: 1))
    let base = SCNNode(geometry: tray)
    base.position.y = -5
    root.addChildNode(base)

    let cube = SCNBox(width: 4, height: 5.3, length: 4, chamferRadius: 0)
    cube.materials = [0.74, 0.5, 0.74, 0.5, 1, 0.5].map {
      board.material(color.blended(withFraction: 1 - $0, of: .black)!)
    }
    for i in 0..<40 {
      let node = SCNNode(geometry: cube)
      node.name = "token"
      node.position.x = (CGFloat(i) - 19.5) * 4.6
      row.addChildNode(node)
      cubes.append(node)
    }
    let strip = row.flattenedClone()
    for i in 0..<25 {
      let node = strip.clone()
      node.name = "row"
      node.position.z = (CGFloat(i) - 12) * 4.6
      layer.addChildNode(node)
      rows.append(node)
    }
    let slab = layer.flattenedClone()
    for i in 0..<30 {
      let node = slab.clone()
      node.name = "layer"
      node.position.y = CGFloat(i) * 6.45
      root.addChildNode(node)
      layers.append(node)
    }
    root.addChildNode(layer)
    layer.addChildNode(row)
  }

  func show(_ count: Int) {
    let full = count / 1000
    let strips = count % 1000 / 40
    for (i, node) in layers.enumerated() { node.isHidden = i >= full }
    layer.position.y = CGFloat(full) * 6.45
    for (i, node) in rows.enumerated() { node.isHidden = i >= strips }
    row.position.z = rows[strips].position.z
    for (i, node) in cubes.enumerated() { node.isHidden = i >= count % 40 }
  }
}

final class TokenLab: NSView, InteractiveLab {
  var onChange: (() -> Void)?
  private(set) var paused = false
  private(set) var elapsed = 0.0
  private var last = ProcessInfo.processInfo.systemUptime
  private var fill = false
  private var duration: Double { fill ? 30000.0 / 700 : 1 }
  private let input, output: TokenStack
  private let clock = NSTextField(labelWithString: "")
  private let slider = NSSlider(value: 0, minValue: 0, maxValue: 1, target: nil, action: nil)
  var instruction: String {
    fill ? "30,000 tokens each   ·   1 s in, 42.86 s out\nF   Compare one second each     R   Replay"
      : "One second each   ·   42.9× as many tokens in\nF   Fill both stacks     R   Replay"
  }

  required init?(coder: NSCoder) { fatalError() }
  init(hands: Hands) {
    let b = LessonBoard(hands)
    input = TokenStack(b, x: -124, color: b.mint)
    output = TokenStack(b, x: 124, color: b.amber)
    super.init(frame: NSRect(x: 0, y: 26, width: 520, height: 54))
    b.label("HOW FAST CAN AI READ AND WRITE?", b.header, 0, 0, .white, size: 21, centered: true)
    for (x, title, rate, color) in [
      (CGFloat(-124), "PREFILL · READ", "30,000", b.mint), (CGFloat(124), "DECODE · WRITE", "700", b.amber)
    ] {
      b.label(title, b.stage, x, 173, color, size: 16, centered: true)
      b.label(rate, b.stage, x, 141, color, size: 36, centered: true)
      b.label("tokens / second", b.stage, x, 112, b.muted, size: 14, centered: true)
    }
    b.label("1 cube = 1 token    ·    1 layer = 1,000", b.footer, 0, -3, .white,
      size: 16, centered: true)
    b.label("A token is a piece of text, like part of a word.", b.footer, 0, 23, b.muted,
      size: 14, centered: true)
    appearance = NSAppearance(named: .darkAqua)
    clock.frame = NSRect(x: 0, y: 27, width: 520, height: 22)
    clock.alignment = .center
    clock.font = .monospacedSystemFont(ofSize: 16, weight: .semibold)
    clock.textColor = .white
    addSubview(clock)
    slider.frame = NSRect(x: 16, y: 2, width: 488, height: 22)
    slider.target = self
    slider.action = #selector(scrub)
    slider.isContinuous = true
    slider.setAccessibilityLabel("Seconds per phase")
    addSubview(slider)
    seek(0, pause: false)
  }

  @objc private func scrub() { seek(slider.doubleValue) }

  func seek(_ seconds: Double, pause: Bool = true) {
    elapsed = max(0, min(seconds, duration))
    paused = pause
    last = ProcessInfo.processInfo.systemUptime
    refresh()
    onChange?()
  }

  private func refresh() {
    let t = min(elapsed, duration)
    let read = min(30000, Int((t * 30000).rounded()))
    let written = Int((t * 700).rounded())
    input.show(read)
    output.show(written)
    slider.doubleValue = t
    clock.stringValue = String(format: "%d in    •    %.2f s    •    %d out", read, t, written)
  }

  func tick() {
    guard !paused else { return }
    let now = ProcessInfo.processInfo.systemUptime
    let previous = elapsed
    elapsed = (elapsed + (now - last)).truncatingRemainder(dividingBy: duration + 3)
    last = now
    if previous < duration || elapsed < previous { refresh() }
  }

  func handle(_ event: NSEvent) -> Bool {
    switch event.keyCode {
    case 3:
      guard !event.isARepeat else { return true }
      fill.toggle()
      slider.maxValue = duration
      seek(0, pause: false)
    case 15: seek(0, pause: false)
    case 49:
      if !event.isARepeat { seek(paused && elapsed >= duration ? 0 : elapsed, pause: !paused) }
    case 123, 124:
      let step = fill ? 1.0 : 0.1
      seek(min(duration, elapsed) + (event.keyCode == 123 ? -step : step))
    default: return false
    }
    return true
  }
}
