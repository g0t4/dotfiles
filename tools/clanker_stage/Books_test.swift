import SceneKit

@main
struct BooksTest {
  static func main() {
    _ = NSApplication.shared
    let hands = Hands()
    let lab = BooksLab(hands: hands)
    func check(_ seconds: Double, _ read: String, _ written: String) {
      lab.render(seconds)
      var labels = [String]()
      hands.scene.rootNode.enumerateChildNodes { node, _ in
        if let label = (node.geometry as? SCNText)?.string as? String {
          labels.append(label)
        }
      }
      precondition(labels.contains(read) && labels.contains(written))
    }
    check(75, "22.500", "0.525")
    check(200, "60.000", "1.400")
    check(3600, "1080.000", "25.200")
    func press(_ key: UInt16) {
      let event = NSEvent.keyEvent(with: .keyDown, location: .zero, modifierFlags: [],
        timestamp: 0, windowNumber: 0, context: nil, characters: "", charactersIgnoringModifiers: "",
        isARepeat: false, keyCode: key)!
      precondition(lab.handle(event))
    }
    press(49)
    lab.tick()
    precondition(lab.paused && lab.elapsed == 3600)
    press(15)
    precondition(!lab.paused && lab.elapsed == 0)
  }
}
