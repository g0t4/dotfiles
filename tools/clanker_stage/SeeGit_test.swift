import SceneKit

@main
struct SeeGitTest {
  static func main() throws {
    _ = NSApplication.shared
    let hands = Hands()
    let lab = try SeeGitLab(hands: hands)
    defer { lab.demo.cleanUp() }
    let scene = NSPanel(contentRect: NSRect(x: 30, y: 30, width: 520, height: 604),
      styleMask: [.borderless], backing: .buffered, defer: false)
    let view = SCNView(frame: NSRect(x: 0, y: 84, width: 520, height: 520))
    scene.contentView!.addSubview(view)
    let controls = LessonPanel(scenePanel: scene, hands: hands, lab: lab)
    lab.onResize = { [weak controls] size in controls?.resizeScene(to: size, view: view) }
    func checkLayout(arrows: Int, trees: Int) {
      let nodes = lab.board.stage.childNodes.first { !$0.childNodes.isEmpty }!.childNodes
      precondition(nodes.filter { $0.name == "commit-arrow" }.count == arrows)
      precondition(nodes.filter { $0.name?.hasPrefix("tree-") == true }.count == trees)
      precondition(controls.frame.origin == scene.frame.origin)
      precondition(view.frame.width == controls.frame.width)
      precondition(view.frame.maxY == scene.frame.height)
    }
    func press(_ key: UInt16) {
      let event = NSEvent.keyEvent(with: .keyDown, location: .zero, modifierFlags: [],
        timestamp: 0, windowNumber: 0, context: nil, characters: "", charactersIgnoringModifiers: "",
        isARepeat: false, keyCode: key)!
      precondition(lab.handle(event))
    }
    for _ in 0..<5 { press(124) }
    let steps = lab.demo.frames
    precondition(steps.count == 6)
    let start = steps[0], paint = steps[2], main = steps[4], merge = steps[5]
    precondition(steps[1].head == start.head && steps[1].branch == "paint")
    precondition(steps[3].head == start.head && steps[3].branch == "main")
    precondition(paint.parents == [start.head] && main.parents == [start.head])
    precondition(merge.parents == [main.head, paint.head])
    precondition(merge.branches == ["main": merge.head, "paint": paint.head])
    precondition(merge.blobs.count == 4)
    let badge = merge.blobs["badge.py"]!
    precondition(badge != paint.blobs["badge.py"] && badge != main.blobs["badge.py"])
    precondition(lab.demo.contents[badge]!.contains("mint"))
    precondition(lab.demo.contents[badge]!.contains("worm"))
    precondition(merge.blobs["color.txt"] == paint.blobs["color.txt"])
    precondition(merge.blobs["icon.txt"] == main.blobs["icon.txt"])
    precondition(merge.blobs["title.txt"] == start.blobs["title.txt"])
    precondition(merge.tree != main.tree && merge.tree != paint.tree)
    precondition(lab.demo.contents[merge.blobs["icon.txt"]!] == "worm")
    precondition(lab.demo.contents[merge.blobs["color.txt"]!] == "mint")
    press(17)
    precondition(lab.expanded && view.frame.width > 520)
    checkLayout(arrows: 4, trees: 4)
    if ProcessInfo.processInfo.environment["CLANKER_STAGE_SOURCE_DIR"] != nil {
      press(2)
      precondition(lab.showingCode)
      checkLayout(arrows: 4, trees: 4)
      press(123)
      checkLayout(arrows: 3, trees: 3)
      press(124)
      checkLayout(arrows: 4, trees: 4)
      press(2)
      precondition(!lab.showingCode && lab.expanded)
    }
    press(124)
    checkLayout(arrows: 5, trees: 4)
    let encore = lab.demo.frames[6]
    precondition(encore.tree == merge.tree && encore.head != merge.head)
    press(123)
    precondition(lab.index == 5)
    press(124)
    precondition(lab.index == 6 && lab.demo.frames.count == 7 && lab.demo.frames.last!.head == encore.head)
    press(49)
    precondition(lab.index == 0 && !lab.paused)
    press(49)
    precondition(lab.paused)
    checkLayout(arrows: 1, trees: 1)
    press(17)
    precondition(!lab.expanded && view.frame.width == 520)
    checkLayout(arrows: 0, trees: 0)
  }
}
