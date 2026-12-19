import SceneKit

enum Easing: Int, CaseIterable {
  case easeIn, smooth, overshoot

  func position(_ t: Double) -> Double {
    switch self {
    case .easeIn: return t * t
    case .smooth: return t * t * (3 - 2 * t)
    case .overshoot:
      let u = t - 1
      return 1 + u * u * (3 * u + 2)
    }
  }

  var lesson: String {
    switch self {
    case .easeIn: return "1   Ease in\nAt 1 second, who’s halfway?"
    case .smooth: return "2   Ease in and out\nWide gaps mean faster motion."
    case .overshoot: return "3   Overshoot\nWatch the right chair pass 100%."
    }
  }
}

final class EasingLab: NSView, InteractiveLab {
  var onChange: (() -> Void)?
  var instruction: String { curve.lesson }
  private(set) var paused = false
  private(set) var curve = Easing.easeIn
  private var elapsed = 0.0
  private var last = ProcessInfo.processInfo.systemUptime
  private let slider = NSSlider(value: 0, minValue: 0, maxValue: 2, target: nil, action: nil)
  private let samples = NSTextField(labelWithString: "")
  private let time = NSTextField(labelWithString: "")
  private let left = NSTextField(labelWithString: "")
  private let right = NSTextField(labelWithString: "")
  private var chairs = [SCNNode]()
  private var markers = [SCNNode]()
  private var buttons = [NSButton]()
  private let mint = NSColor(calibratedRed: 0.32, green: 1, blue: 0.82, alpha: 1)
  private let orange = NSColor(calibratedRed: 1, green: 0.67, blue: 0.23, alpha: 1)

  required init?(coder: NSCoder) { fatalError() }
  init(hands: Hands) {
    super.init(frame: NSRect(x: 0, y: 26, width: 320, height: 139))
    appearance = NSAppearance(named: .darkAqua)
    let world = hands.scene.rootNode
    for child in world.childNodes where child.camera == nil && child.light == nil {
      child.isHidden = true
    }
    hands.camera.position = SCNVector3(0, 0, 10)
    hands.camera.camera!.orthographicScale = 3.2
    @discardableResult func shape(
      _ geo: SCNGeometry, _ x: Double, _ y: Double, _ z: Double, _ color: NSColor
    ) -> SCNNode {
      let node = SCNNode(geometry: geo)
      let m = SCNMaterial()
      m.lightingModel = .constant
      m.diffuse.contents = color
      geo.firstMaterial = m
      node.position = SCNVector3(x, y, z)
      world.addChildNode(node)
      return node
    }
    shape(
      SCNBox(width: 6.28, height: 6.28, length: 0.42, chamferRadius: 0.21), 0, 0, -0.65,
      NSColor(calibratedRed: 0.09, green: 0.07, blue: 0.18, alpha: 1))
    for i in 0...4 {
      shape(
        SCNBox(width: 5.93, height: i % 2 == 0 ? 0.022 : 0.012, length: 0.01, chamferRadius: 0), 0,
        Self.y(Double(i) / 4), -0.2, i % 2 == 0 ? .gray : .darkGray)
    }
    for (lane, color) in [mint, orange].enumerated() {
      let x: Double = lane == 0 ? -1.55 : 1.55
      let chair = world.wesSticker(size: 1.38, height: 0)
      chair.eulerAngles.z = .pi / 2
      chair.position.x = x
      chairs.append(chair)
      for i in 0...10 {
        let dot = shape(SCNSphere(radius: 0.054), x - 0.9, Self.y(Double(i) / 10), 0, color)
        if lane == 1 { markers.append(dot) }
      }
    }
    for (i, label) in [left, right, time, samples].enumerated() {
      label.font = .monospacedDigitSystemFont(ofSize: i < 2 ? 14 : 12, weight: .semibold)
      label.textColor = [mint, orange, .white, .lightGray][i]
      label.alignment = .center
      label.frame = NSRect(
        x: [0, 160, 220, 0][i], y: [115, 115, 56, 91][i], width: [160, 160, 96, 320][i], height: 19)
      addSubview(label)
    }
    samples.stringValue = "Dots every 0.2 s   ·   M midpoint   ·   R replay"
    slider.frame = NSRect(x: 12, y: 54, width: 210, height: 24)
    slider.setAccessibilityLabel("Elapsed seconds")
    slider.isContinuous = true
    slider.target = self
    slider.action = #selector(scrub)
    addSubview(slider)
    for (i, title) in ["1   Ease in", "2   Smooth", "3   Overshoot"].enumerated() {
      let b = NSButton(title: title, target: self, action: #selector(choose))
      b.tag = i
      b.bezelStyle = .rounded
      b.frame = NSRect(x: [6, 102, 201][i], y: 10, width: [95, 98, 113][i], height: 30)
      addSubview(b)
      buttons.append(b)
    }
    select(.easeIn)
  }

  private static func y(_ fraction: Double) -> Double { -2.32 + 4.05 * fraction }

  private func select(_ which: Easing) {
    curve = which
    for b in buttons { b.contentTintColor = b.tag == which.rawValue ? orange : .white }
    for (i, dot) in markers.enumerated() { dot.position.y = Self.y(curve.position(Double(i) / 10)) }
    if !paused { elapsed = 0 }
    last = ProcessInfo.processInfo.systemUptime
    refresh()
    onChange?()
  }
  @objc private func choose(_ button: NSButton) { select(Easing(rawValue: button.tag)!) }
  @objc private func scrub() { seek(slider.doubleValue) }
  private func seek(_ seconds: Double) {
    paused = true
    elapsed = min(2, max(0, seconds))
    refresh()
    onChange?()
  }
  func handle(_ event: NSEvent) -> Bool {
    switch event.keyCode {
    case 46: seek(1)
    case 18: select(.easeIn)
    case 19: select(.smooth)
    case 20: select(.overshoot)
    case 123, 124: seek(min(elapsed, 2) + (event.keyCode == 123 ? -0.1 : 0.1))
    case 15:
      paused = false
      select(curve)
    case 49:
      if !event.isARepeat {
        paused.toggle()
        last = ProcessInfo.processInfo.systemUptime
      }
    default: return false
    }
    return true
  }
  func tick() {
    guard !paused else { return }
    let now = ProcessInfo.processInfo.systemUptime
    elapsed = (elapsed + now - last).truncatingRemainder(dividingBy: 2.65)
    last = now
    refresh()
  }
  private func refresh() {
    let t = min(1, elapsed / 2)
    let fraction = curve.position(t)
    SCNTransaction.begin()
    SCNTransaction.disableActions = true
    chairs[0].position.y = Self.y(t)
    chairs[1].position.y = Self.y(fraction)
    SCNTransaction.commit()
    left.stringValue = String(format: "Linear   %.1f%%", 100 * t)
    right.stringValue = String(format: "Eased   %.1f%%", 100 * fraction)
    time.stringValue = String(format: "←  %.2f s  →", 2 * t)
    slider.doubleValue = 2 * t
  }
}
