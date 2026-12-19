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
    func badge(_ color: String, _ icon: String) throws {
      try write("badge.py", "def color():\n    return \"\(color)\"\n\n\ndef icon():\n    return \"\(icon)\"\n")
    }
    let command, explanation: String
    switch frames.count {
    case 0:
      try write("title.txt", "SeeGit\n")
      try write("color.txt", "indigo\n")
      try write("icon.txt", "apple\n")
      try badge("indigo", "apple")
      try git("add", "title.txt", "color.txt", "icon.txt", "badge.py")
      try git("commit", "-qm", "Start")
      command = "git commit -m Start"
      explanation = "One commit holds four files. Press T to look inside."
    case 1:
      try git("switch", "-qc", "paint")
      command = "git switch -c paint"
      explanation = "Two branch names now point to the same commit."
    case 2:
      try write("color.txt", "mint\n")
      try badge("mint", "apple")
      try git("commit", "-qam", "Mint")
      command = "git commit -am Mint"
      explanation = "Change the color to mint. Only paint moves."
    case 3:
      try git("switch", "-q", "main")
      command = "git switch main"
      explanation = "HEAD is back at Start. The color is indigo again."
    case 4:
      try write("icon.txt", "worm\n")
      try badge("indigo", "worm")
      try git("commit", "-qam", "Worm")
      command = "git commit -am Worm"
      explanation = "Edit the icon on main. Both commits share Start."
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

struct SourceLine: Decodable {
  struct Token: Decodable {
    let column: Int
    let text: String
    let rgb: [CGFloat]
  }
  let tokens: [Token]
  let changes: [[Int]]

  static func render(before: String, after: String) throws -> [SourceLine] {
    let path = ProcessInfo.processInfo.environment["CLANKER_STAGE_SOURCE_DIR"]
    let folder = path.map { URL(fileURLWithPath: $0) }
      ?? URL(fileURLWithPath: #filePath).deletingLastPathComponent()
    let task = Process()
    // Preserve the venv symlink when launching Python through Foundation.
    task.executableURL = URL(fileURLWithPath: "/usr/bin/env")
    task.arguments = [folder.path + "/../../.venv/bin/python", folder.path + "/diff_lesson.py",
                      "seegit", before, after]
    let output = Pipe()
    task.standardOutput = output
    try task.run()
    let data = output.fileHandleForReading.readDataToEndOfFile()
    task.waitUntilExit()
    guard task.terminationStatus == 0 else { throw CocoaError(.fileReadUnknown) }
    return try JSONDecoder().decode([SourceLine].self, from: data)
  }
}

final class SeeGitLab: NSView, InteractiveLab, NSApplicationDelegate {
  let demo: GitDemo
  let board: LessonBoard
  var onChange: (() -> Void)?
  private(set) var paused = true
  private(set) var index = 0
  private(set) var expanded = false
  private(set) var showingCode = false
  private var sources = [String: [SourceLine]]()
  private var sourceError = false
  var onResize: ((CGSize) -> Void)?
  var canvas: CGSize {
    expanded ? CGSize(width: 1280, height: 740) : CGSize(width: 520, height: 520)
  }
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
    if sourceError { return "Could not load wes.syntax and wes-diff. Check the repo .venv." }
    if showingCode {
      return "badge.py   ·   wes.syntax + wes-diff vs Start\n" +
        (index >= 5 ? "The merge combines both changes in one new blob." :
          "Underlines mark the words that changed since Start.")
    }
    if !expanded { return frame.command + "\n" + frame.explanation }
    let note: String
    switch frame.parents.count {
    case 0: note = "The tree pairs each filename with a blob ID."
    case 2: note = "Mint from paint, worm from main. Both kept the title."
    default:
      note = index == demo.last ? "Same tree ID as Blend. Only the history changed."
        : "Follow the arrow to the files. Matching IDs mean identical contents."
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
    case 17, 2:
      if !event.isARepeat {
        sourceError = false
        showingCode = event.keyCode == 2 && !showingCode
        expanded = event.keyCode == 2 || !expanded
        paused = true
        board.resize(to: canvas)
        onResize?(canvas)
        draw()
      }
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
    if showingCode {
      running = true
      defer { running = false }
      let start = demo.frames[0].blobs["badge.py"]!
      for step in demo.frames[...index] {
        let id = step.blobs["badge.py"]!
        guard sources[id] == nil else { continue }
        do {
          sources[id] = try SourceLine.render(before: demo.contents[start]!, after: demo.contents[id]!)
        } catch {
          fputs("SeeGit: \(error)\n", stderr)
          showingCode = false
          sourceError = true
          paused = true
          break
        }
      }
    }
    let b = board
    b.stage.childNodes.forEach { $0.removeFromParentNode() }
    let margin = canvas.height / 2 - 49
    b.label("SeeGit    \(index + 1)/\(demo.last + 1)      HEAD → \(frame.branch)", b.stage, 0, margin,
      b.mint, size: 19, centered: true)
    let hints = expanded ? "T collapse    D " + (showingCode ? "files" : "badge.py") : "T files   D code"
    b.label("← back   → next   " + hints, b.stage, 0, -margin,
      b.muted, size: 16, centered: true)
    let body = SCNNode()
    b.stage.addChildNode(body)
    graph(frame, body)
  }

  private func line(_ a: CGPoint, _ z: CGPoint, _ root: SCNNode, _ color: NSColor,
                    width: CGFloat = 3, depth: CGFloat = -18) {
    let dx = z.x - a.x, dy = z.y - a.y
    let shape = SCNBox(width: hypot(dx, dy), height: width, length: 2, chamferRadius: 1)
    shape.firstMaterial = board.material(color)
    let edge = SCNNode(geometry: shape)
    edge.position = SCNVector3((a.x + z.x) / 2, (a.y + z.y) / 2, depth)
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
    let commits = (0...index).filter { i in
      !demo.frames[..<i].contains { $0.head == demo.frames[i].head }
    }
    var trees = [String: CGFloat]()
    let treeCount = Set(commits.map { demo.frames[$0].tree }).count
    let files = Set(commits.flatMap { demo.frames[$0].blobs.keys }).sorted()
    for i in commits {
      let commit = demo.frames[i]
      let selected = commit.head == frame.head
      var p = slots[i]
      if expanded {
        // A tree gets one column even if several commits point at it.
        let x = trees[commit.tree] ?? (CGFloat(trees.count) - CGFloat(treeCount - 1) / 2) * 312
        let shared = commits.filter { demo.frames[$0].tree == commit.tree }
        let offset: CGFloat = shared.count == 1 ? 0 : i == shared.first ? -90 : 90
        p = CGPoint(x: x + offset, y: i == 2 ? 120 : 226)
        if trees[commit.tree] == nil {
          tree(commit, files: files, x: x, active: commit.tree == frame.tree, root: root)
          trees[commit.tree] = x
        }
        arrow(from: p, to: CGPoint(x: x + offset / 3, y: 32),
              color: selected ? b.mint : b.muted, root: root)
      }
      positions[commit.head] = p
      for parent in commit.parents {
        if let end = positions[parent] { line(p, end, root, b.muted) }
      }
      let node = card(p, width: 144, height: 54, color: selected ? b.mint : b.muted, in: root)
      let ink = NSColor(srgbRed: 0.06, green: 0.04, blue: 0.17, alpha: 1)
      b.label(names[i], node, 0, 10, ink, size: 18, centered: true)
      b.label(String(commit.head.prefix(7)), node, 0, -11, ink, size: 14, centered: true)
      let refs = frame.branches.keys.filter { frame.branches[$0] == commit.head }.sorted()
      if !refs.isEmpty {
        let side = !expanded && p.y > 0
        b.label(refs.joined(separator: " · "), root, side ? p.x - 122 : p.x,
          side ? p.y : p.y + (expanded ? 46 : -44), b.amber, centered: true)
      }
      if selected {
        entering = node
        enteredAt = now
        node.scale = SCNVector3(0.65, 0.65, 0.65)
      }
    }
  }

  private func arrow(from start: CGPoint, to end: CGPoint, color: NSColor, root: SCNNode) {
    let arrow = SCNNode()
    arrow.name = "commit-arrow"
    root.addChildNode(arrow)
    let tail = CGPoint(x: start.x, y: start.y - 27)
    let angle = atan2(end.x - tail.x, tail.y - end.y)
    let base = CGPoint(x: end.x - 14 * sin(angle), y: end.y + 14 * cos(angle))
    // Leave a small gap where a parent edge passes under a tree arrow.
    line(tail, base, arrow, board.background, width: 13, depth: -14)
    line(tail, base, arrow, color, depth: -10)
    let tip = SCNCone(topRadius: 0, bottomRadius: 8, height: 16)
    tip.firstMaterial = board.material(color)
    let head = SCNNode(geometry: tip)
    head.position = SCNVector3(end.x - 8 * sin(angle), end.y + 8 * cos(angle), -10)
    head.eulerAngles.z = .pi + angle
    arrow.addChildNode(head)
  }

  private func tree(_ commit: GitFrame, files: [String], x: CGFloat, active: Bool, root: SCNNode) {
    let b = board
    let panel = card(CGPoint(x: x, y: -124), width: 286, height: 300,
      color: NSColor(srgbRed: 0.12, green: 0.105, blue: 0.23, alpha: 1), in: root)
    panel.name = "tree-" + commit.tree
    b.label("tree  " + commit.tree.prefix(7), panel, 0, 121, active ? b.mint : b.muted,
      size: 19, centered: true)
    if showingCode, let id = commit.blobs["badge.py"], let lines = sources[id] {
      code(lines, id: id, panel: panel)
      return
    }
    for (i, file) in files.enumerated() {
      let y = CGFloat(62 - i * 59)
      guard let blob = commit.blobs[file] else { continue }
      let value = demo.contents[blob]!
      let tint: NSColor
      switch value {
      case "mint": tint = b.mint
      case "worm": tint = b.amber
      case "apple": tint = b.rose
      case "indigo": tint = NSColor(srgbRed: 0.58, green: 0.66, blue: 1, alpha: 1)
      default: tint = .white
      }
      b.label(file, panel, -118, y + 13, b.muted, size: 16)
      if file != "badge.py" {
        b.label(value, panel, -118, y - 13, tint, size: 18)
      } else {
        b.label("D  code", panel, -118, y - 13, b.mint, size: 16)
      }
      b.label(String(blob.prefix(7)), panel, 22, y - 13, tint, size: 17)
    }
  }

  private func code(_ lines: [SourceLine], id: String, panel: SCNNode) {
    let b = board
    b.label("badge.py   " + id.prefix(7), panel, 0, 76, b.muted, size: 18, centered: true)
    let pitch: CGFloat = 12
    for (row, line) in lines.enumerated() {
      let y = CGFloat(30 - row * 28)
      for token in line.tokens {
        let rgb = token.rgb
        let color = NSColor(srgbRed: rgb[0]/255, green: rgb[1]/255, blue: rgb[2]/255, alpha: 1)
        b.label(token.text, panel, -121 + CGFloat(token.column) * pitch, y, color, size: 20)
      }
      for span in line.changes {
        let width = CGFloat(span[1] - span[0]) * pitch
        let mark = SCNNode(geometry: SCNPlane(width: width, height: 3))
        mark.geometry?.firstMaterial = b.material(b.mint)
        mark.position = SCNVector3(-121 + CGFloat(span[0]) * pitch + width/2, y - 14, 9)
        panel.addChildNode(mark)
      }
    }
  }
}
