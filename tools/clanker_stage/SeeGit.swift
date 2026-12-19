import SceneKit

// Each stop captures the actual objects before the next command moves a ref.
struct GitFrame {
  let command, explanation, head, tree: String
  let parents: [String]
  let blobs: [String: String]
  let branches: [String: String]
  let branch: String
}

final class GitDemo {
  let folder = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
  private(set) var frames = [GitFrame]()
  private(set) var contents = [String: String]()
  let last = 6

  init() throws {
    try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: false)
    try git("init", "-q", "-b", "main")
    try advance()
  }

  func cleanUp() { try? FileManager.default.removeItem(at: folder) }
  deinit { cleanUp() }

  @discardableResult
  private func git(_ args: String...) throws -> String {
    let task = Process()
    task.executableURL = URL(fileURLWithPath: "/usr/bin/git")
    task.currentDirectoryURL = folder
    // Do not inherit GIT_DIR, index overrides, hooks or the user's signing config.
    task.environment = ["HOME": folder.path, "PATH": "/usr/bin:/bin", "GIT_CONFIG_NOSYSTEM": "1"]
    task.arguments = ["-c", "user.name=SeeGit", "-c", "user.email=demo@example.invalid"] + args
    let output = Pipe()
    task.standardOutput = output
    try task.run()
    let data = output.fileHandleForReading.readDataToEndOfFile()
    task.waitUntilExit()
    if task.terminationStatus != 0 {
      throw NSError(domain: "SeeGit", code: Int(task.terminationStatus),
        userInfo: [NSLocalizedDescriptionKey: "git " + args.joined(separator: " ") + " failed"])
    }
    return String(decoding: data, as: UTF8.self).trimmingCharacters(in: .newlines)
  }

  func advance() throws {
    func write(_ file: String, _ text: String) throws {
      try text.write(to: folder.appendingPathComponent(file), atomically: true, encoding: .utf8)
    }
    let command, explanation: String
    switch frames.count {
    case 0:
      try write("title.txt", "SeeGit\n")
      try write("color.txt", "indigo\n")
      try write("icon.txt", "apple\n")
      try git("add", "title.txt", "color.txt", "icon.txt")
      try git("commit", "-qm", "Start")
      command = "git commit -m Start"
      explanation = "One commit holds three files. Press T to look inside."
    case 1:
      try git("switch", "-qc", "paint")
      command = "git switch -c paint"
      explanation = "Two branch names now point to the same commit."
    case 2:
      try write("color.txt", "mint\n")
      try git("commit", "-qam", "Mint")
      command = "git commit -am Mint"
      explanation = "Change color.txt to mint. Only paint moves."
    case 3:
      try git("switch", "-q", "main")
      command = "git switch main"
      explanation = "HEAD is back at Start. The color is indigo again."
    case 4:
      try write("icon.txt", "worm\n")
      try git("commit", "-qam", "Worm")
      command = "git commit -am Worm"
      explanation = "Edit icon.txt on main. Both commits share Start."
    case 5:
      try git("merge", "-q", "paint", "-m", "Blend")
      command = "git merge paint -m Blend"
      explanation = "One commit, two parents. Press T to follow the files."
    case 6:
      try git("commit", "-q", "--allow-empty", "-m", "Encore")
      command = "git commit --allow-empty -m Encore"
      explanation = "A new commit can reuse the entire tree. Try T."
    default: return
    }
    let ids = try git("show", "-s", "--format=%H %T %P", "HEAD").split(separator: " ").map(String.init)
    var blobs = [String: String]()
    for line in try git("ls-tree", "HEAD").split(separator: "\n") {
      let parts = line.split { $0 == " " || $0 == "\t" }
      let id = String(parts[2])
      blobs[String(parts[3])] = id
      if contents[id] == nil { contents[id] = try git("cat-file", "blob", id) }
    }
    var refs = [String: String]()
    for line in try git("for-each-ref", "--format=%(refname:short) %(objectname)", "refs/heads")
      .split(separator: "\n") {
      let pair = line.split(separator: " ")
      refs[String(pair[0])] = String(pair[1])
    }
    frames.append(GitFrame(command: command, explanation: explanation, head: ids[0], tree: ids[1],
      parents: Array(ids.dropFirst(2)), blobs: blobs, branches: refs, branch: try git("branch", "--show-current")))
  }
}

final class SeeGitLab: NSView, InteractiveLab, NSApplicationDelegate {
  let demo: GitDemo
  let board: LessonBoard
  var onChange: (() -> Void)?
  private(set) var paused = true
  private(set) var index = 0
  private(set) var expanded = false
  private var nextTime = 0.0
  private weak var entering: SCNNode?
  private var enteredAt = 0.0
  private var running = false
  private var failure: String?
  private var now: Double { ProcessInfo.processInfo.systemUptime }
  // Slots follow the fixed teaching script. Edges and labels come from Git.
  private let slots = [CGPoint(x: 0, y: -126), CGPoint(x: 0, y: -126),
    CGPoint(x: 124, y: -12), CGPoint(x: 0, y: -126), CGPoint(x: -124, y: -12),
    CGPoint(x: 0, y: 87), CGPoint(x: 0, y: 157)]
  private let names = ["Start", "Start", "Mint", "Start", "Worm", "Blend", "Encore"]
  var instruction: String {
    if let failure { return failure }
    let frame = demo.frames[index]
    if !expanded { return frame.command + "\n" + frame.explanation }
    let note: String
    switch frame.parents.count {
    case 0: note = "The tree pairs each filename with a blob ID."
    case 2: note = "Mint from paint, worm from main. Both kept the title."
    default:
      note = index == demo.last ? "Same tree ID as Blend. Only the history changed."
        : "Pink changed. The other two blobs are shared."
    }
    return frame.command + "\n" + note
  }

  init(hands: Hands) throws {
    demo = try GitDemo()
    board = LessonBoard(hands)
    super.init(frame: .zero)
    draw()
  }

  required init?(coder: NSCoder) { fatalError() }

  func applicationWillTerminate(_ notification: Notification) { demo.cleanUp() }

  func handle(_ event: NSEvent) -> Bool {
    if running { return true }
    switch event.keyCode {
    case 123: paused = true; move(-1)
    case 124: paused = true; move(1)
    case 17:
      if !event.isARepeat { expanded.toggle(); paused = true; draw() }
    case 49:
      if !event.isARepeat {
        if index == demo.last { index = 0; draw() }
        paused.toggle()
        nextTime = now + 4
      }
    default: return false
    }
    return true
  }

  func tick() {
    if let node = entering {
      let t = min(1, (now - enteredAt) / 0.25)
      let scale = 1 - 0.35 * pow(1 - t, 3)
      node.scale = SCNVector3(scale, scale, scale)
      if t == 1 { entering = nil }
    }
    if !running && !paused && now >= nextTime {
      move(1)
      nextTime = now + 4
      onChange?()
    }
  }

  func move(_ delta: Int) {
    let target = min(demo.last, max(0, index + delta))
    guard failure == nil, target != index else { return }
    if target == demo.frames.count {
      running = true
      defer { running = false }
      do { try demo.advance() }
      catch {
        paused = true
        failure = "Git command failed. See the terminal for details."
        return
      }
    }
    index = target
    if index == demo.last { paused = true }
    draw()
  }

  private func draw() {
    let frame = demo.frames[index]
    let b = board
    b.stage.childNodes.forEach { $0.removeFromParentNode() }
    b.label("SeeGit    \(index + 1)/\(demo.last + 1)      HEAD → \(frame.branch)", b.stage, 0, 211,
      b.mint, size: 19, centered: true)
    b.label("← back    → next    T " + (expanded ? "graph" : "files"), b.stage, 0, -213,
      b.muted, size: 16, centered: true)
    let body = SCNNode()
    b.stage.addChildNode(body)
    if expanded { tree(frame, body) } else { graph(frame, body) }
  }

  private func line(_ a: CGPoint, _ z: CGPoint, _ root: SCNNode, _ color: NSColor) {
    let dx = z.x - a.x, dy = z.y - a.y
    let shape = SCNBox(width: hypot(dx, dy), height: 3, length: 2, chamferRadius: 1)
    shape.firstMaterial = board.material(color)
    let edge = SCNNode(geometry: shape)
    edge.position = SCNVector3((a.x + z.x) / 2, (a.y + z.y) / 2, -18)
    edge.eulerAngles.z = atan2(dy, dx)
    root.addChildNode(edge)
  }

  private func card(_ point: CGPoint, width: CGFloat, height: CGFloat, color: NSColor,
                    in root: SCNNode) -> SCNNode {
    let box = SCNBox(width: width, height: height, length: 12, chamferRadius: 6)
    box.firstMaterial = board.material(color)
    let node = SCNNode(geometry: box)
    node.position = SCNVector3(point.x, point.y, 0)
    root.addChildNode(node)
    return node
  }

  private func graph(_ frame: GitFrame, _ root: SCNNode) {
    let b = board
    var positions = [String: CGPoint]()
    for i in 0...index {
      let commit = demo.frames[i]
      guard positions[commit.head] == nil else { continue }
      let p = slots[i]
      positions[commit.head] = p
      for parent in commit.parents {
        if let end = positions[parent] { line(p, end, root, b.muted) }
      }
      let selected = commit.head == frame.head
      let node = card(p, width: 144, height: 54, color: selected ? b.mint : b.muted, in: root)
      let ink = NSColor(srgbRed: 0.06, green: 0.04, blue: 0.17, alpha: 1)
      b.label(names[i], node, 0, 10, ink, size: 18, centered: true)
      b.label(String(commit.head.prefix(7)), node, 0, -11, ink, size: 14, centered: true)
      let refs = frame.branches.keys.filter { frame.branches[$0] == commit.head }.sorted()
      if !refs.isEmpty {
        if p.y > 0 {
          b.label(refs.joined(separator: " · "), root, p.x - 122, p.y, b.amber, centered: true)
        } else {
          b.label(refs.joined(separator: " · "), root, p.x, p.y - 44, b.amber, centered: true)
        }
      }
      if selected {
        entering = node
        enteredAt = now
        node.scale = SCNVector3(0.65, 0.65, 0.65)
      }
    }
  }

  private func tree(_ frame: GitFrame, _ root: SCNNode) {
    let b = board
    let files = frame.blobs.keys.sorted()
    let parents = frame.parents.compactMap { id in demo.frames.first { $0.head == id } }
    func text(_ value: String, _ x: CGFloat, _ y: CGFloat, _ color: NSColor, _ size: CGFloat = 16) {
      b.label(value, root, x, y, color, size: size, centered: true)
    }
    let treeID = String(frame.tree.prefix(7))
    text("\(names[index])  \(frame.head.prefix(7))", 0, 162, .white, 20)
    line(CGPoint(x: 0, y: 145), CGPoint(x: 0, y: 125), root, b.mint)
    text("tree  " + treeID, 0, 108, b.mint, 18)
    for (i, file) in files.enumerated() {
      let x = CGFloat(i - 1) * 160
      line(CGPoint(x: 0, y: 90), CGPoint(x: x, y: 55), root, b.muted)
      text(file, x, 39, .white)
      let blob = frame.blobs[file]!
      let match = parents.map { $0.blobs[file] == blob }
      let color = match.allSatisfy { $0 } ? b.mint : match.first == true ? b.amber : b.rose
      text(demo.contents[blob]!, x, 11, color, 19)
      text(String(blob.prefix(7)), x, -12, color, 15)
      for (j, parent) in parents.enumerated() {
        let y = -76 - CGFloat(j) * 83
        let old = parent.blobs[file]!
        let tint = match[j] ? color : b.muted
        text(demo.contents[old]!, x, y, tint)
        text(String(old.prefix(7)), x, y - 21, tint, 14)
      }
    }
    if parents.isEmpty {
      text("Each ID names a blob of file contents.", 0, -82, b.muted)
      text("Branches can share those blobs.", 0, -116, b.mint)
    }
    for (j, parent) in parents.enumerated() {
      let y = -48 - CGFloat(j) * 83
      let name = names[demo.frames.firstIndex { $0.head == parent.head }!]
      text("Parent   \(name)   ·   tree \(parent.tree.prefix(7))", 0, y, .white, 14)
    }
  }
}
