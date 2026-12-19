import SceneKit

@main
struct LessonTest {
  static func main() {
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
    precondition(coordinates.lessonFrame(17.5)?.contains("Local (0, 2)    World (2.0, 0.0)") == true)
    _ = coordinates.lessonFrame(32.5)
    precondition(coordinates.lessonFrame(12.5) == shifted)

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
