import SceneKit

struct Orbit {
  var radius = 1.0
  var spin = 1.0
  var angle = 0.0
  var speed: Double { radius * spin }
  var inward: Double { speed * spin }
  mutating func advance(_ dt: Double) {
    angle = (angle + spin * dt).truncatingRemainder(dividingBy: 2 * .pi)
  }
}

private let velocityColor = NSColor(calibratedRed: 0.29, green: 1, blue: 0.84, alpha: 1)
private let accelerationColor = NSColor(calibratedRed: 1, green: 0.65, blue: 0.19, alpha: 1)

private class VectorArrow {
  let root = SCNNode()
  let shaft = SCNNode(geometry: SCNBox(width: 0.046, height: 1, length: 0.02, chamferRadius: 0))
  let head = SCNNode(geometry: SCNCone(topRadius: 0, bottomRadius: 0.1, height: 0.18))
  init(_ parent: SCNNode, _ color: NSColor) {
    parent.addChildNode(root)
    for node in [shaft, head] {
      root.addChildNode(node)
      let material = SCNMaterial()
      material.lightingModel = .constant
      material.diffuse.contents = color
      node.geometry!.firstMaterial = material
    }
  }
  func draw(_ length: Double, rotation: Double) {
    root.eulerAngles.z = rotation
    let s = min(1, length / 0.25)
    let h = length - 0.18 * s
    shaft.scale.y = h
    shaft.position.y = h / 2
    head.scale = SCNVector3(s, s, s)
    head.position.y = h + 0.09 * s
  }
}

final class OrbitLab: NSView, InteractiveLab {
  let instruction = "Why does doubling spin matter?\nCompare 2 and 3 at the same speed."
  var onChange: (() -> Void)?
  static let height: CGFloat = 146
  private let radius = NSSlider()
  private let spin = NSSlider()
  private let radiusLabel = NSTextField(labelWithString: "")
  private let spinLabel = NSTextField(labelWithString: "")
  private let speed = NSTextField(labelWithString: "")
  private let inward = NSTextField(labelWithString: "")
  private let ring = SCNNode()
  private let chair: SCNNode
  private let velocity: VectorArrow
  private let acceleration: VectorArrow
  private(set) var orbit = Orbit()
  private(set) var paused = false
  private var last = ProcessInfo.processInfo.systemUptime
  required init?(coder: NSCoder) { fatalError() }
  init(hands: Hands) {
    let world = hands.scene.rootNode
    for child in world.childNodes where child.camera == nil && child.light == nil {
      child.isHidden = true
    }
    hands.camera.position = SCNVector3(0, 0, 10)
    hands.camera.camera!.orthographicScale = 3.15
    func flat(_ shape: SCNGeometry, _ color: NSColor, _ parent: SCNNode) -> SCNNode {
      let node = SCNNode(geometry: shape)
      let m = SCNMaterial()
      m.lightingModel = .constant
      m.diffuse.contents = color
      shape.firstMaterial = m
      parent.addChildNode(node)
      return node
    }
    flat(
      SCNBox(width: 6.15, height: 6.15, length: 0.48, chamferRadius: 0.24),
      NSColor(calibratedRed: 0.08, green: 0.06, blue: 0.17, alpha: 1), world
    ).position.z = -0.8
    world.addChildNode(ring)
    for i in 0..<64 {
      let a = Double(i) * .pi / 32
      flat(SCNSphere(radius: 0.014), .lightGray, ring).position = SCNVector3(cos(a), sin(a), 0)
    }
    _ = flat(SCNSphere(radius: 0.064), .white, world)
    chair = world.wesSticker(size: 1.03, height: 0)
    let arrows = SCNNode()
    chair.addChildNode(arrows)
    arrows.position.z = 0.3
    velocity = VectorArrow(arrows, velocityColor)
    acceleration = VectorArrow(arrows, accelerationColor)
    super.init(frame: NSRect(x: 0, y: 26, width: 320, height: Self.height))
    appearance = NSAppearance(named: .darkAqua)
    for (i, slider) in [radius, spin].enumerated() {
      let y = 109 - i * 30
      slider.frame = NSRect(x: 156, y: y, width: 152, height: 24)
      slider.minValue = 0.5
      slider.maxValue = 2
      slider.isContinuous = true
      slider.target = self
      slider.action = #selector(change)
      slider.setAccessibilityLabel(
        i == 0 ? "Radius in meters" : "Angular speed in radians per second")
      addSubview(slider)
    }
    for (i, label) in [radiusLabel, spinLabel, speed, inward].enumerated() {
      label.font = .monospacedDigitSystemFont(ofSize: 13, weight: .semibold)
      label.frame = NSRect(
        x: i == 3 ? 147 : 12, y: [113, 83, 55, 55][i], width: i == 3 ? 172 : 145, height: 19)
      label.textColor = [.white, .white, velocityColor, accelerationColor][i]
      addSubview(label)
    }
    for (i, title) in ["1   Base", "2   2× radius", "3   2× spin"].enumerated() {
      let button = NSButton(title: title, target: self, action: #selector(preset))
      button.tag = i
      button.bezelStyle = .rounded
      button.frame = NSRect(x: 5 + i * 103, y: 13, width: 103, height: 29)
      addSubview(button)
    }
    refresh()
  }

  @objc private func change(_ slider: NSSlider) {
    let value = (slider.doubleValue * 10).rounded() / 10
    if slider === radius { orbit.radius = value } else { orbit.spin = value }
    refresh()
  }
  @objc private func preset(_ button: NSButton) { selectPreset(button.tag) }
  private func selectPreset(_ n: Int) {
    orbit.radius = n == 1 ? 2 : 1
    orbit.spin = n == 2 ? 2 : 1
    refresh()
  }
  func handle(_ event: NSEvent) -> Bool {
    switch event.keyCode {
    case 49:
      if !event.isARepeat {
        paused.toggle()
        last = ProcessInfo.processInfo.systemUptime
      }
    case 18: selectPreset(0)
    case 19: selectPreset(1)
    case 20: selectPreset(2)
    case 123, 124, 125, 126:
      let slider = event.keyCode < 125 ? radius : spin
      let up = event.keyCode == 124 || event.keyCode == 126
      slider.doubleValue = min(2, max(0.5, slider.doubleValue + (up ? 0.1 : -0.1)))
      change(slider)
    default: return false
    }
    return true
  }

  func tick() {
    let now = ProcessInfo.processInfo.systemUptime
    defer { last = now }
    if !paused {
      orbit.advance(now - last)
      drawOrbit()
    }
  }
  private func refresh() {
    radius.doubleValue = orbit.radius
    spin.doubleValue = orbit.spin
    radiusLabel.stringValue = String(format: "← →   Radius   %.1f m", orbit.radius)
    spinLabel.stringValue = String(format: "↓ ↑   Spin   %.1f rad/s", orbit.spin)
    speed.stringValue = String(format: "Speed  %.2f m/s", orbit.speed)
    inward.stringValue = String(format: "Inward  %.2f m/s²", orbit.inward)
    drawOrbit()
  }
  private func drawOrbit() {
    SCNTransaction.begin()
    SCNTransaction.disableActions = true
    ring.scale = SCNVector3(orbit.radius, orbit.radius, 1)
    chair.position = SCNVector3(
      orbit.radius * cos(orbit.angle), orbit.radius * sin(orbit.angle), 0.58)
    velocity.draw(orbit.speed * 0.5, rotation: orbit.angle)
    acceleration.draw(orbit.inward * 0.23, rotation: orbit.angle + .pi / 2)
    SCNTransaction.commit()
  }
}
