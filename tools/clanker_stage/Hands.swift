import SceneKit

private let gold = NSColor(calibratedRed: 1, green: 0.65, blue: 0.035, alpha: 1)
private let purple = NSColor(calibratedRed: 0.29, green: 0.12, blue: 0.7, alpha: 1)
private let ink = NSColor(calibratedRed: 0.11, green: 0.065, blue: 0.24, alpha: 1)
private let mint = NSColor(calibratedRed: 0.19, green: 1, blue: 0.83, alpha: 1)

extension SCNNode {
  @discardableResult fileprivate func part(
    _ shape: SCNGeometry? = nil, _ x: CGFloat = 0, _ y: CGFloat = 0,
    _ z: CGFloat = 0, _ color: NSColor = gold
  ) -> SCNNode {
    let node = SCNNode(geometry: shape)
    if let shape {
      let material = SCNMaterial()
      material.diffuse.contents = color
      material.specular.contents = NSColor(white: 0.32, alpha: 1)
      material.shininess = 0.42
      material.lightingModel = .blinn
      shape.materials = [material]
    }
    node.position = SCNVector3(x, y, z)
    addChildNode(node)
    return node
  }

  @discardableResult fileprivate func pill(
    _ radius: CGFloat, _ height: CGFloat, _ x: CGFloat,
    _ y: CGFloat, _ z: CGFloat
  ) -> SCNNode {
    part(SCNCapsule(capRadius: radius, height: height), x, y, z)
  }
}

private class Hand {
  let root: SCNNode
  let side: CGFloat
  var fingers = [[SCNNode]]()
  var rays = [SCNNode]()

  init(_ parent: SCNNode, side: CGFloat) {
    self.side = side
    root = parent.part()
    let palm = root.part(SCNBox(width: 1.63, height: 1.66, length: 0.84, chamferRadius: 0.41))
    palm.scale = SCNVector3(1, 1, 1.06)
    root.pill(0.56, 1.3, 0, -0.58, 0).scale = SCNVector3(1, 1, 0.71)
    for (y, r, h, c) in [
      (-1.16, 0.69, 0.46, ink), (-1.12, 0.72, 0.30, purple), (-0.94, 0.67, 0.075, mint),
    ] {
      let ring = SCNTube(innerRadius: 0.38, outerRadius: r, height: h)
      root.part(ring, 0, y, 0, c).scale = SCNVector3(1, 1, 0.83)
    }
    for i in -1...1 {
      let light = root.part(
        SCNBox(width: 0.075, height: 0.16, length: 0.05, chamferRadius: 0.024),
        CGFloat(i) * 0.17, -1.12, 0.59 - abs(CGFloat(i)) * 0.016, mint)
      light.eulerAngles.z = -0.29
    }
    // From little finger to index. Each phalanx pivots at its proximal joint.
    for i in 0..<4 {
      let r: CGFloat = [0.188, 0.207, 0.218, 0.204][i]
      let x = (1.5 - CGFloat(i)) * 0.403 * side
      let base = root.part(nil, x, i == 0 ? 0.48 : 0.61, 0.10)
      base.eulerAngles.z = (CGFloat(i) - 1.5) * side * 0.046
      var joint = base
      var chain = [SCNNode]()
      for length in [0.67, 0.51, 0.36] {
        let h = CGFloat(length) * [0.73, 0.91, 1.08, 0.91][i]
        chain.append(joint)
        joint.pill(r, h + 2 * r, 0, h / 2, 0)
        joint = joint.part(nil, 0, h, 0)
      }
      fingers.append(chain)
    }
    let thumb = root.part(nil, -side * 0.49, -0.39, 0.31)
    thumb.eulerAngles.z = side * 0.41
    thumb.eulerAngles.x = 1.14
    thumb.pill(0.305, 1.15, 0, 0.27, 0)
    let tip = thumb.part(nil, 0, 0.55, 0)
    tip.eulerAngles.z = -side * 1.25
    tip.pill(0.227, 1.15, 0, 0.34, 0)
    for i in -1...1 {
      let pivot = root.part(nil, -0.24 * side, 2.43, 0)
      pivot.eulerAngles.z = CGFloat(i) * 0.94
      pivot.part(SCNCapsule(capRadius: 0.054, height: 0.37), 0, 0.43, 0, mint)
      rays.append(pivot)
    }
  }

  func pose(_ t: CGFloat) {
    func ramp(_ start: CGFloat, _ duration: CGFloat) -> CGFloat {
      let x = min(1, max(0, (t - start) / duration))
      return x * x * (3 - 2 * x)
    }
    let up = ramp(0, 0.38)
    let flip = ramp(0.42, 0.27) - ramp(2.02, 0.38)
    let pop = sin(ramp(0.53, 0.31) * .pi)
    let windup = sin(ramp(0.23, 0.32) * .pi)
    root.position = SCNVector3(
      side * (1.17 + 0.11 * pop), -0.72 + 0.30 * up - 0.2 * windup + 0.16 * pop, 0)
    root.eulerAngles = SCNVector3(
      0.25 * windup - 0.12 * pop,
      side * (0.28 - 0.48 * flip + 0.22 * sin(3 * t) * flip),
      side * (-0.17 + 0.12 * flip - 0.08 * pop))
    for (i, chain) in fingers.enumerated() {
      let curl = i == 2 ? 1 - flip : 1
      chain[0].eulerAngles.x = 1.05 * curl
      chain[1].eulerAngles.x = 1.62 * curl
      chain[2].eulerAngles.x = 1.1 * curl
    }
    let flash = sin(ramp(0.62, 0.44) * .pi)
    for ray in rays { ray.scale = SCNVector3(flash, flash, flash) }
  }
}

class Hands {
  let scene = SCNScene()
  let camera = SCNNode()
  private var hands = [Hand]()
  private var coordinates: CoordinateLesson?
  var diffLesson: DiffLesson?
  init() {
    camera.camera = SCNCamera()
    camera.camera!.usesOrthographicProjection = true
    camera.camera!.orthographicScale = 2.76
    camera.camera!.screenSpaceAmbientOcclusionIntensity = 0.26
    camera.camera!.screenSpaceAmbientOcclusionRadius = 0.36
    camera.position = SCNVector3(0, 0.18, 10)
    scene.rootNode.addChildNode(camera)
    for side: CGFloat in [-1, 1] { hands.append(Hand(scene.rootNode, side: side)) }
    func light(
      _ type: SCNLight.LightType, _ intensity: CGFloat, _ x: CGFloat, _ y: CGFloat, _ z: CGFloat
    ) {
      let node = scene.rootNode.part(nil, x, y, z)
      node.light = SCNLight()
      node.light!.type = type
      node.light!.intensity = intensity
      node.look(at: SCNVector3Zero, up: SCNVector3(0, 1, 0), localFront: SCNVector3(0, 0, -1))
    }
    light(.ambient, 350, 0, 0, 5)
    light(.directional, 830, -4, 7, 5)
    light(.directional, 580, 4, 1, -4)
    light(.directional, 225, 3, -1, 4)
    pose(0)
  }

  func pose(_ time: CGFloat, turn: CGFloat = 0) {
    SCNTransaction.begin()
    SCNTransaction.disableActions = true
    for (i, hand) in hands.enumerated() {
      hand.pose(max(0, time - CGFloat(i) * 0.065))
      hand.root.eulerAngles.y += turn
    }
    SCNTransaction.commit()
  }
}

// A lesson owns its scene for the entire run, so it can dissect the real rig.
extension Hands {
  func lessonFrame(_ time: Double) -> String? {
    let step = Int(time / 5)
    guard step < 7 || diffLesson != nil else { return nil }
    let phase = (time - Double(step) * 5) / 5
    let wave = (1 - cos(phase * 2 * .pi)) / 2
    SCNTransaction.begin()
    SCNTransaction.disableActions = true
    defer { SCNTransaction.commit() }
    if let diffLesson { return diffLesson.frame(time) }
    if let coordinates { return coordinates.draw(step, wave: wave, phase: phase) }
    pose(step == 6 ? phase * 2.55 : 1.3)
    let hand = hands[0]
    let finger = hand.fingers[2]
    let colors = [gold, NSColor.systemPink, mint]
    for (i, joint) in finger.enumerated() {
      let shape = joint.childNodes.first { $0.geometry != nil }!
      shape.scale = step < 4 && i == 2 ? SCNVector3(0.975, 0.975, 0.975) : SCNVector3(1, 1, 1)
      shape.geometry!.firstMaterial!.diffuse.contents = step < 4 ? colors[i] : gold
      shape.position.z = step == 0 ? CGFloat(i - 1) * 0.84 * (1 - min(phase * 1.35, 1)) : 0
    }
    hands[1].root.isHidden = step < 5
    for node in hand.root.childNodes { node.isHidden = step < 3 && node !== finger[0] }
    camera.camera!.orthographicScale = step < 3 ? 1.58 : 2.76
    if step < 3 {
      hand.root.position = SCNVector3(step == 2 ? 0.40 : -0.2, -1.23, 0)
      hand.root.eulerAngles = SCNVector3(0, -1.2, 0)
      if step == 1 { finger[2].eulerAngles.x = 1.65 * wave }
      if step == 2 { finger[0].eulerAngles.x = 1.15 * wave }
    } else if step < 5 {
      hand.root.position.x = 0
      if step == 3 { hand.root.eulerAngles.y += wave * .pi * 2 }
    }
    if let light = scene.rootNode.childNodes.first(where: { $0.light?.type == .directional }) {
      let travel = step == 4 ? wave : 0
      light.position = SCNVector3(-4 + 8 * travel, 7 - 11 * travel, 5)
      light.look(at: SCNVector3Zero, up: SCNVector3(0, 1, 0), localFront: SCNVector3(0, 0, -1))
    }
    do {
      let angle = step == 5 ? wave * 1.24 : 0
      camera.position = SCNVector3(10 * sin(angle), 0.18, 10 * cos(angle))
      camera.eulerAngles = SCNVector3(0, angle, 0)
    }
    return [
      "1   Geometry\nThree capsules make one finger.",
      "2   Rotate the last joint\nOnly the mint tip moves.",
      "3   Rotate the first joint\nIt carries both children with it.",
      "4   Rotate the hand\nEvery finger comes along.",
      "5   Move one light\nWatch the shadows on the palm.",
      "6   Orbit the camera\nBoth hands stay put in the scene.",
      "7   Animation\nChange those angles over time.",
    ][step]
  }
}

extension Hands {
  func showPivot() {
    showCoordinates()
    coordinates?.showChair()
  }
  func showCoordinates(label: String? = nil) {
    for hand in hands { hand.root.isHidden = true }
    camera.position = SCNVector3(0, 0, 10)
    camera.camera!.orthographicScale = 3.1
    coordinates = CoordinateLesson(scene.rootNode, finger: hands[0].fingers[2])
    if let label { coordinates?.attach(label) }
  }
}

private final class CoordinateLesson {
  let pivot: SCNNode
  let tip: SCNNode
  let fixed: SCNNode
  let attached: SCNNode

  init(_ world: SCNNode, finger: [SCNNode]) {
    func flat(_ node: SCNNode) {
      node.geometry?.firstMaterial?.lightingModel = .constant
    }
    flat(world.part(SCNBox(width: 6, height: 6, length: 0.4, chamferRadius: 0.2), 0, 0, -0.7, ink))
    for i in -2...2 {
      let color = NSColor.white.withAlphaComponent(i == 0 ? 0.5 : 0.17)
      flat(
        world.part(
          SCNBox(width: 5.8, height: 0.019, length: 0.01, chamferRadius: 0), 0, CGFloat(i), -0.43,
          color))
      flat(
        world.part(
          SCNBox(width: 0.019, height: 5.8, length: 0.01, chamferRadius: 0), CGFloat(i), 0, -0.42,
          color))
    }
    pivot = world.part()
    let base = finger[0]
    pivot.addChildNode(base)
    base.transform = SCNMatrix4Identity
    for (i, joint) in finger.enumerated() {
      joint.eulerAngles = SCNVector3Zero
      joint.childNodes.first { $0.geometry != nil }?.geometry?.firstMaterial?.diffuse.contents =
        [gold, NSColor.systemPink, mint][i]
    }
    // Normalize the length from the base pivot to the tip to two grid units.
    let length = finger[2].convertPosition(SCNVector3(0, 0.36 * 1.08 + 0.218, 0), to: base).y
    base.scale = SCNVector3(2 / length, 2 / length, 2 / length)
    flat(pivot.part(SCNSphere(radius: 0.105), 0, 0, 0.28, .white))
    tip = pivot.part(nil, 0, 2, 0)
    flat(tip.part(SCNSphere(radius: 0.075), 0, 0, 0.27, .white))
    func ring(_ parent: SCNNode, _ radius: CGFloat, _ color: NSColor) -> SCNNode {
      let node = parent.part(SCNTorus(ringRadius: radius, pipeRadius: 0.044), 0, 0, 0.4, color)
      node.eulerAngles.x = .pi / 2
      flat(node)
      return node
    }
    fixed = ring(world, 0.37, .systemOrange)
    fixed.position.y = 2
    attached = ring(tip, 0.28, mint)
  }

  private var chair: ChairLesson?
  func showChair() {
    pivot.isHidden = true
    fixed.isHidden = true
    chair = ChairLesson(pivot.parent!)
  }

  private var badge: SCNNode?

  func attach(_ label: String) {
    let anchor = tip.part()
    badge = anchor
    if [":wes:", ":wes-floor:", ":person-falling-off-chair-laughing:"].contains(label) {
      pivot.scale = SCNVector3(0.8, 0.8, 0.8)
      _ = anchor.wesSticker(size: 2, height: 0.65, floor: label == ":wes-floor:")
      return
    }
    let text = SCNText(string: label, extrusionDepth: 0)
    text.font = .monospacedSystemFont(ofSize: 24, weight: .heavy)
    text.flatness = 0.1
    let letters = anchor.part(text, 0, 0.64, 0.63, ink)
    let (lo, hi) = letters.boundingBox
    let scale = min(0.016, 1.36 / max(1, hi.x - lo.x))
    letters.pivot = SCNMatrix4MakeTranslation((lo.x + hi.x) / 2, (lo.y + hi.y) / 2, 0)
    letters.scale = SCNVector3(scale, scale, scale)
    let plate = anchor.part(
      SCNBox(width: (hi.x - lo.x) * scale + 0.30, height: 0.52, length: 0.16, chamferRadius: 0.08),
      0, 0.64, 0.5, mint)
    let pin = anchor.part(SCNCapsule(capRadius: 0.035, height: 0.46), 0, 0.21, 0.46, mint)
    for node in [letters, plate, pin] { node.geometry?.firstMaterial?.lightingModel = .constant }
  }

  func draw(_ step: Int, wave: Double, phase: Double) -> String {
    if let chair { return chair.draw(step, wave: wave, phase: phase) }
    if let badge {
      fixed.isHidden = true
      attached.isHidden = true
      let turn: Double = step == 0 ? 0 : step == 2 || step == 3 ? 1 : wave
      let undo: Double = step < 3 ? 0 : step == 6 ? 2 * wave : wave
      pivot.position.x = step == 0 ? -1.6 * wave : step == 5 ? -1.6 * wave : 0
      pivot.eulerAngles.z = -turn * .pi / 2
      badge.eulerAngles.z = undo * .pi / 2
      let degrees = Int((turn * 90).rounded())
      let correction = Int((undo * 90).rounded())
      return [
        "1   Move the parent\nSlide the finger. The tag follows.",
        "2   It inherits rotation too\nWatch the tag tilt with the tip.",
        "3   Hold a quarter turn\nFinger −90°    Local 0°    Result −90°",
        "4   Turn just the tag back\nFinger −90°    Local +\(correction)°    Result \(correction-90)°",
        "5   Cancel the turn as it happens\nFinger −\(degrees)°    Local +\(correction)°    Result 0°",
        "6   Slide and turn together\nThe tag stays level as it travels.",
        "7   Double the correction\nNow the tag tilts the other way.",
      ][step]
    }
    let shift = step == 0 ? -2 * wave : step == 2 || step == 4 || step == 5 ? 2 * wave : 0
    pivot.position.x = shift
    pivot.eulerAngles.z = step == 3 || step == 6 ? -.pi / 2 * wave : 0
    fixed.isHidden = step < 4 || step == 5
    attached.isHidden = step < 5 && step != 1
    attached.scale = SCNVector3(1, 1, 1)
    if step == 1 { attached.scale = SCNVector3(1 + wave, 1, 1 + wave) }
    let point = tip.worldPosition
    let readout = String(
      format: "Local (0, 2)    World (%.1f, %.1f)", max(0, point.x), max(0, point.y))
    return [
      "1   World space\nEach square is one unit wide.",
      "2   Local space\nThe tip is 2 units above its base.",
      "3   Slide the base to the right\n" + readout,
      "4   Turn the base 90°\n" + readout,
      "5   Pin orange to the world\nThe finger leaves the ring behind.",
      "6   Pin mint to the fingertip\nThe ring rides along.",
      "7   Same start. Different parents.\nOrange stays. Mint follows the tip.",
    ][step]
  }
}

extension SCNNode {
  func wesSticker(size: CGFloat, height: CGFloat, floor: Bool = false) -> SCNNode {
    let url = FileManager.default.homeDirectoryForCurrentUser
      .appendingPathComponent(".local/sync/emoji")
      .appendingPathComponent(floor ? "wes-floor.png" : "person-falling-off-chair-laughing.png")
    let sticker = part(SCNPlane(width: size, height: size), 0, height, 0.58)
    let material = sticker.geometry!.firstMaterial!
    material.diffuse.contents = NSImage(contentsOf: url) ?? fallbackChair()
    material.lightingModel = .constant
    return sticker
  }
}

// Match the rear caster to the pivot in the optional sticker.
private func fallbackChair() -> NSImage {
  NSImage(size: NSSize(width: 100, height: 100), flipped: false) { _ in
    NSColor.systemPurple.setFill()
    for rect in [NSRect(x: 23, y: 36, width: 60, height: 13),
                 NSRect(x: 70, y: 36, width: 13, height: 57),
                 NSRect(x: 47, y: 12, width: 10, height: 27),
                 NSRect(x: 30, y: 9, width: 44, height: 8)] {
      NSBezierPath(roundedRect: rect, xRadius: 5, yRadius: 5).fill()
    }
    mint.setFill()
    for x in [31, 61] {
      NSBezierPath(ovalIn: NSRect(x: x, y: 0, width: 12, height: 12)).fill()
    }
    return true
  }
}

private final class ChairLesson {
  let origin = CGPoint(x: -0.65, y: 0.05)
  let wheel = CGPoint(x: 0.47, y: -1.21)
  let hinge: SCNNode
  let chair: SCNNode
  let center: SCNNode
  var trail = [SCNNode]()
  init(_ world: SCNNode) {
    hinge = world.part()
    chair = hinge.wesSticker(size: 2.75, height: 0)
    func dot(_ node: SCNNode, _ radius: CGFloat, _ color: NSColor) -> SCNNode {
      let n = node.part(SCNSphere(radius: radius), 0, 0, 1, color)
      n.geometry!.firstMaterial!.lightingModel = .constant
      return n
    }
    _ = dot(hinge, 0.112, mint)
    center = dot(chair, 0.084, .systemOrange)
    for i in 0...18 {
      let a = CGFloat(i) * .pi / 36
      let n = dot(world, 0.032, .systemOrange)
      n.position = SCNVector3(
        origin.x + wheel.x * (1 - cos(a)) - wheel.y * sin(a),
        origin.y + wheel.y * (1 - cos(a)) + wheel.x * sin(a), 0.88)
      trail.append(n)
    }
  }

  func draw(_ step: Int, wave: Double, phase: Double) -> String {
    let ease = (1 - cos(phase * .pi)) / 2
    let progress = step == 2 ? ease : step > 2 ? 1.0 : 0
    let turn = step == 0 || step == 2 ? 0 : step == 6 ? 1 - ease : step == 5 ? ease : wave
    let x = wheel.x * progress
    let y = wheel.y * progress
    hinge.position = SCNVector3(origin.x + x, origin.y + y, 0)
    chair.position = SCNVector3(-x, -y, 0.58)
    hinge.eulerAngles.z = -turn * .pi / 2
    center.isHidden = step < 4
    for (i, n) in trail.enumerated() { n.isHidden = step < 4 || Double(i) > turn * 18 }
    let angle = Int((turn * 90).rounded())
    return [
      "1   Meet the pivot\nMint marks the center of rotation.",
      "2   Spin around the center\nClockwise \(angle)°   ·   Watch the wheels.",
      "3   Move the pivot to a wheel\nOnly the mint dot moves.",
      "4   Same turn, new pivot\nClockwise \(angle)°   ·   Wheel fixed.",
      "5   Track the orange center\nIt travels in a circular arc.",
      "6   A quarter turn is π/2 radians\n\(angle)°   ≈   \(String(format:"%.2f",turn * .pi/2)) radians",
      "7   Undo the fall\n\(angle)° from upright   ·   Same pivot.",
    ][step]
  }
}
