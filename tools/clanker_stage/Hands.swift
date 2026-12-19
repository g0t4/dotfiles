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
      node.look(at: SCNVector3Zero)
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
