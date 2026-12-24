import SceneKit

@main
struct TokensTest {
  static func main() {
    _ = NSApplication.shared
    let hands = Hands()
    let lab = TokenLab(hands: hands)
    func press(_ key: UInt16) {
      let event = NSEvent.keyEvent(with: .keyDown, location: .zero, modifierFlags: [],
        timestamp: 0, windowNumber: 0, context: nil, characters: "", charactersIgnoringModifiers: "",
        isARepeat: false, keyCode: key)!
      precondition(lab.handle(event))
    }
    func tokens(_ node: SCNNode) -> Int {
      if node.isHidden { return 0 }
      switch node.name {
      case "layer": return 1000
      case "row": return 40
      case "token": return 1
      default: return node.childNodes.reduce(0) { $0 + tokens($1) }
      }
    }
    func check(_ read: Int, _ written: Int) {
      precondition(tokens(hands.scene.rootNode) == read + written)
    }
    lab.seek(0.5)
    check(15000, 350)
    press(124)
    check(18000, 420)
    lab.seek(1)
    check(30000, 700)
    press(3)
    check(0, 0)
    lab.seek(50)
    check(30000, 30000)
    precondition(abs(lab.elapsed - 30000.0 / 700) < 0.00001)
    press(15)
    precondition(!lab.paused)
    check(0, 0)
  }
}
