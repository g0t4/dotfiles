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
    let hands = Hands()
    let lab = WarpsLab(hands: hands)
    func press(_ key: UInt16) {
      let event = NSEvent.keyEvent(with: .keyDown, location: .zero, modifierFlags: [],
        timestamp: 0, windowNumber: 0, context: nil, characters: "", charactersIgnoringModifiers: "",
        isARepeat: false, keyCode: key)!
      precondition(lab.handle(event))
    }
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
