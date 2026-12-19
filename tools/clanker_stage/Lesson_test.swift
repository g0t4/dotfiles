import SceneKit

@main
struct LessonTest {
  static func main() {
    for curve in Easing.allCases {
      precondition(curve.position(0) == 0 && curve.position(1) == 1)
    }
    precondition(Easing.easeIn.position(0.5) == 0.25)
    precondition(Easing.smooth.position(0.5) == 0.5)
    precondition(Easing.overshoot.position(0.5) == 1.125)

    var wide = Orbit(radius: 2, spin: 1)
    var fast = Orbit(radius: 1, spin: 2)
    precondition(wide.speed == fast.speed && fast.inward == 2 * wide.inward)
    wide.advance(.pi / 2)
    fast.advance(.pi / 2)
    precondition(wide.angle == .pi / 2 && fast.angle == .pi)
    fast.advance(.pi / 2)
    precondition(fast.angle == 0)

    var chapters = LessonClock(now: 0, length: 140)
    chapters.seek(105, now: 1)
    chapters.step(-1, now: 1)
    precondition(chapters.position == 100)
    chapters.tick(42)
    precondition(chapters.paused && chapters.position == 140)

    var clock = LessonClock(now: 0)
    clock.tick(12)
    clock.step(-1, now: 12)
    precondition(clock.position == 10)
    clock.tick(12.25)
    clock.step(-1, now: 12.25)
    precondition(clock.position == 5)
    clock.toggle(12.25)
    clock.step(1, now: 13)
    clock.tick(60)
    precondition(clock.paused && clock.position == 10)
    clock.seek(7.5, now: 61)
    clock.toggle(62)
    clock.tick(63)
    precondition(clock.position == 8.5)
    clock.tick(100)
    precondition(clock.paused && clock.position == 35)
    clock.toggle(101)
    precondition(!clock.paused && clock.position == 0)

    let coordinates = Hands()
    coordinates.showCoordinates()
    let shifted = coordinates.lessonFrame(12.5)
    precondition(shifted?.contains("Local (0, 2)    World (2.0, 2.0)") == true)
    precondition(
      coordinates.lessonFrame(17.5)?.contains("Local (0, 2)    World (2.0, 0.0)") == true)
    _ = coordinates.lessonFrame(32.5)
    precondition(coordinates.lessonFrame(12.5) == shifted)

    let tagged = Hands()
    tagged.showCoordinates(label: ":wes:")
    let sticker = tagged.scene.rootNode.childNodes(passingTest: { node, _ in
      node.geometry is SCNPlane
    }).first!
    for (time, expected) in [(7.5, -1.0), (22.5, 0.0), (32.5, 1.0), (22.5, 0.0)] {
      _ = tagged.lessonFrame(time)
      let right = sticker.convertVector(SCNVector3(1, 0, 0), to: nil)
      let angle = atan2(right.y, right.x)
      precondition(abs(angle - expected * .pi / 2) < 0.001)
    }

    let pivot = Hands()
    pivot.showPivot()
    let chair = pivot.scene.rootNode.childNodes(passingTest: { node, _ in
      node.geometry is SCNPlane
    }).first!
    precondition(chair.geometry?.firstMaterial?.diffuse.contents is NSImage)
    _ = pivot.lessonFrame(15)
    let wheel = chair.parent!.worldPosition
    let center = chair.worldPosition
    _ = pivot.lessonFrame(17.5)
    precondition(
      chair.parent!.worldPosition.x == wheel.x && chair.parent!.worldPosition.y == wheel.y)
    precondition(chair.worldPosition.x > center.x + 1)

    let hands = Hands()
    let camera = hands.camera.transform
    let lights = hands.scene.rootNode.childNodes.filter { $0.light != nil }
    let initial = lights.map { $0.transform }
    for t in [22.5, 27.5, 7.5] { precondition(hands.lessonFrame(t) != nil) }
    precondition(SCNMatrix4EqualToMatrix4(camera, hands.camera.transform))
    for (node, original) in zip(lights, initial) {
      precondition(SCNMatrix4EqualToMatrix4(original, node.transform))
    }
  }
}
