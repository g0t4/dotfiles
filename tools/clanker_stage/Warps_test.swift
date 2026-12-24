import SceneKit

@main
struct WarpsTest {
  static func main() {
    _ = NSApplication.shared
    for split in [false, true] {
      var writes = [Int: Int]()
      for block in 0..<5 {
        for checkpoint in 0..<2 {
          for lane in 0..<32 {
            let cell = WarpsLab.address(block, checkpoint, lane, split: split)
            precondition(cell % 32 == lane && cell / 32 % 2 == checkpoint)
            writes[cell, default: 0] += 1
          }
        }
      }
      precondition(writes.count == (split ? 320 : 64))
      precondition(writes.values.allSatisfy { $0 == (split ? 1 : 5) })
    }
    let reverse = WarpMath("31 - x")!
    precondition(reverse.outputs[0] == 31 && reverse.outputs[159] == 0)
    let linear = WarpMath("b * 32 + x")!
    precondition(linear.outputs == Array(0..<160) && linear.peak == 159)
    precondition(linear.shade(-7) == linear.shade(7))
    precondition(linear.shade(0).greenComponent < linear.shade(7).greenComponent)
    precondition(WarpMath("(x + 1) * -2")!.outputs[7] == -16)
    for bad in ["", "x / b", "x % 0", "b ** x", "x + 2147483647", "(x", "x x"] {
      precondition(WarpMath(bad) == nil)
    }
    let hands = Hands()
    let lab = WarpsLab(hands: hands)
    func press(_ key: UInt16) {
      let event = NSEvent.keyEvent(with: .keyDown, location: .zero, modifierFlags: [],
        timestamp: 0, windowNumber: 0, context: nil, characters: "", charactersIgnoringModifiers: "",
        isARepeat: false, keyCode: key)!
      precondition(lab.handle(event))
    }
    let editor = lab.subviews.compactMap { $0 as? NSTextField }.first { $0.isEditable }!
    editor.stringValue = "b * 32 + x"
    precondition(editor.sendAction(editor.action, to: editor.target))
    lab.render(8)
    var found = false
    hands.scene.rootNode.enumerateChildNodes { node, _ in
      if (node.geometry as? SCNText)?.string as? String == "135" { found = true }
    }
    precondition(found)
    press(9)
    press(9)
    press(15)
    press(124)
    precondition(lab.paused && lab.elapsed == 2.4)
    press(11)
    precondition(lab.split && lab.elapsed == 2.4)
    press(123)
    precondition(lab.elapsed == 0)
    press(15)
    precondition(!lab.paused && lab.elapsed == 0)
  }
}
