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
    func checkPages(_ seconds: Double, _ read: String, _ written: String, incoming: Int, outgoing: Int) {
      lab.render(seconds)
      var names = [String]()
      var labels = [String]()
      hands.scene.rootNode.enumerateChildNodes { node, _ in
        if !node.isHidden, let name = node.name { names.append(name) }
        if let text = (node.geometry as? SCNText)?.string as? String { labels.append(text) }
      }
      precondition(names.filter { $0 == "incoming" }.count == incoming)
      precondition(names.filter { $0 == "outgoing" }.count == outgoing)
      precondition(labels.contains(read) && labels.contains(written))
    }
    checkPages(0, "0", "0", incoming: 0, outgoing: 0)
    checkPages(0.25, "22", "0", incoming: 1, outgoing: 22)
    checkPages(0.5, "45", "1", incoming: 0, outgoing: 40)
    checkPages(10, "900", "21", incoming: 0, outgoing: 40)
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
