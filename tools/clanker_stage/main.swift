import SceneKit

let help = """
  Run from tools/clanker_stage

  Let Santa Clanker swing from your windows
    ./stage santa
    p Space pause    f Space flip    h Space here    s Space sass    ↑ ↓ history    Tab complete
    c Space close a prop window (rehearsal only)
    Or type a command and press Return in the terminal
    flip    here (near pointer)    pause (toggle)    quit    Ctrl-C exit

  Bring Clanker into the Xonsh conversation
    clank --stage
    /stage flip    /stage pause    /stage off

  Grow a living fractal across all displays
    ./stage fractal
    1 hub    2 peers    3 spores    4 worlds    X remove origin (1–3)
    P cycle shared edge (porous, narrow, open) in modes 1–3
    Click clear a patch    Shift-drag walk    Drag draw barriers
    Space pause    ↑ ↓ speed    U uncapped    R regrow    H hide controls    Esc quit

  Test whether an empty world can recover
    ./stage fractal     then press 4 and point at a display
    W water    E energy    M matter    S clear surface    D delete buried seed
    T travel between worlds    A allow new origins (off by default)

  Follow five warps writing checkpoints in slow motion
    ./stage warps
    E edit math (try 31 - x or b * 32 + x)    V color by value or block
    B compare    ← → step    Space pause    R replay    Esc close

  Watch pages fly out at 90 pages/s and land at 2.1 pages/s
    ./stage books
    R restart    Space pause    C center    Esc close

  Compare one second of prompt processing with one second of generation
    ./stage tokens
    R replay    Space pause    ← → step    F fill both stacks    C center    Esc close

  Watch Git build a history in a disposable repository
    ./stage seegit
    → run next command    ← previous view    Space play/pause    Esc close
    T expand/collapse trees    D badge.py vs Start (wes.syntax + wes-diff)

  Learn how the hands work in seven short scenes
    ./stage lesson
    ./stage algorithms           (requires nvim and sibling devtools.nvim)
    1 LCS    2 Myers    3 Patience    4 Histogram    5 devtools.nvim
    ./stage compare              (compare Git matches before wes-diff realigns them)
    1 repeated lines    2 equal edit counts    3 rn indentation    4 split hunks
    ./stage diff                 (trace wes-diff -y from files to tokens)
    ./stage coordinates    (local and world positions)
    ./stage coordinates ':wes:'    (counter-rotation with the falling-chair emoji)
    ./stage coordinates ':wes-floor:'    (after the fall)
    ./stage pivot                (move the chair’s hinge and compare angles)
    ./stage coordinates 'tip'      (use a text label)
    ← replay scene or step back within its first 0.8s    → next scene
    Space pause and scrub / resume / replay at end       Esc dismiss
    Drag the caption to move the lesson or press C to center it.
    Click the caption to reclaim the keyboard after switching apps.

  Compare two chairs moving over the same two seconds
    ./stage easing
    1 ease in    2 ease in and out    3 overshoot
    Space pause    ← → step 0.1 s    M midpoint    R replay    C center    Esc close

  Explore circular motion with the chair
    ./stage orbit
    1 baseline    2 double radius    3 double spin
    ← → radius    ↓ ↑ angular speed    Space pause    C center    Esc close

  Show a reaction by the pointer
    ./stage flip
    ./stage turntable

  Keep a live stage open and type commands into its terminal
    ./stage live
    flip
    turntable
    here
    at 700 450
    note 47 agents and you couldn’t get two goddamn columns?
    note
    hide
    quit

  Drive it from another process
    { echo turntable; sleep 7; echo flip; sleep 3; } | ./stage live

  Export transparent PNG frames at 30 fps
    ./stage frames turntable /tmp/barrel
    ./stage frames flip /tmp/flip

  Coordinates are global macOS points from the main display's top left, y down.
  In live mode the pose stays pinned until hide, quit or EOF. An empty note clears it.
  """
enum Clip: String {
  case flip, turntable
  var duration: Double { self == .flip ? 2.6 : 6.6 }
  func draw(_ hands: Hands, _ t: Double) {
    switch self {
    case .flip: hands.pose(t)
    case .turntable:
      let progress = min(1, max(0, (t - 1.3) / 4))
      let angle = Double.pi * (1 - cos(progress * .pi))
      hands.pose(t < 1.3 ? t : max(1.3, t - 4), turn: angle)
    }
  }
}

func export(_ clip: Clip, to path: String) throws {
  let folder = URL(fileURLWithPath: path, isDirectory: true)
  try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
  let hands = Hands()
  let renderer = SCNRenderer(device: MTLCreateSystemDefaultDevice(), options: nil)
  renderer.scene = hands.scene
  renderer.pointOfView = hands.camera
  for i in 0..<Int(clip.duration * 30) {
    try autoreleasepool {
      let t = Double(i) / 30
      clip.draw(hands, t)
      let image = renderer.snapshot(
        atTime: t, with: CGSize(width: 640, height: 640), antialiasingMode: .multisampling4X)
      let png = NSBitmapImageRep(data: image.tiffRepresentation!)!.representation(
        using: .png, properties: [:])!
      try png.write(
        to: folder.appendingPathComponent(String(format: "%03d.png", i)),
        options: .withoutOverwriting)
    }
  }
}

class Stage {
  let hands = Hands()
  let panel: NSPanel
  let view: SCNView
  let note = NSTextField(labelWithString: "")
  var timer: Timer?
  let live: Bool

  init(live: Bool) {
    self.live = live
    panel = NSPanel(
      contentRect: NSRect(x: 0, y: 0, width: 320, height: 358),
      styleMask: [.borderless, .nonactivatingPanel], backing: .buffered, defer: false)
    panel.level = .floating
    panel.isOpaque = false
    panel.backgroundColor = .clear
    panel.hasShadow = false
    panel.ignoresMouseEvents = true
    panel.hidesOnDeactivate = false
    panel.collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary, .ignoresCycle]
    view = SCNView(frame: NSRect(x: 0, y: 38, width: 320, height: 320))
    view.backgroundColor = .clear
    view.antialiasingMode = .multisampling4X
    view.scene = hands.scene
    view.pointOfView = hands.camera
    panel.contentView!.addSubview(view)
    note.frame = NSRect(x: 0, y: 0, width: 320, height: 60)
    note.alignment = .center
    note.font = .systemFont(ofSize: 16, weight: .semibold)
    note.textColor = .white
    note.maximumNumberOfLines = 3
    note.lineBreakMode = .byWordWrapping
    note.wantsLayer = true
    note.layer?.backgroundColor =
      NSColor(calibratedRed: 0.13, green: 0.08, blue: 0.24, alpha: 0.96).cgColor
    note.layer?.cornerRadius = 10
    note.isHidden = true
    panel.contentView!.addSubview(note)
    move(to: NSEvent.mouseLocation)
  }

  func move(to p: NSPoint) {
    guard let frame = NSScreen.screens.first(where: { $0.frame.contains(p) })?.visibleFrame else {
      print("Point is outside all screens")
      return
    }
    let size = panel.frame.size
    let x = p.x + size.width + 12 <= frame.maxX ? p.x + 12 : p.x - size.width - 12
    let y = min(frame.maxY - size.height, max(frame.minY, p.y - size.height / 2))
    panel.setFrameOrigin(NSPoint(x: max(frame.minX, x), y: y))
  }

  func teach(lab: (any InteractiveLab)? = nil) {
    let extra = lab?.frame.height ?? 0
    let size: CGFloat = hands.diffLesson != nil || lab is SeeGitLab || lab is TokenLab || lab is BooksLab || lab is WarpsLab ? 520 : 320
    panel.setContentSize(NSSize(width: size, height: size + 84 + extra))
    view.setFrameSize(NSSize(width: size, height: size))
    view.frame.origin.y = 84 + extra
    move(to: NSEvent.mouseLocation)
    let controls = LessonPanel(scenePanel: panel, hands: hands, lab: lab)
    if let git = lab as? SeeGitLab {
      git.onResize = { [weak controls, view] size in controls?.resizeScene(to: size, view: view) }
    }
    controls.makeKeyAndOrderFront(nil)
    let playback = Timer(timeInterval: 1 / 60, repeats: true) { _ in controls.tick() }
    RunLoop.main.add(playback, forMode: .common)
    timer = playback
  }

  func play(_ clip: Clip) {
    timer?.invalidate()
    clip.draw(hands, 0)
    panel.orderFrontRegardless()
    let start = ProcessInfo.processInfo.systemUptime
    timer = Timer.scheduledTimer(withTimeInterval: 1 / 60, repeats: true) { [self] timer in
      let t = ProcessInfo.processInfo.systemUptime - start
      if t >= clip.duration - (live ? 1.3 : 0) {
        timer.invalidate()
        if !live { NSApp.terminate(nil) }
        hands.pose(1.3)
      } else {
        clip.draw(hands, t)
      }
      view.needsDisplay = true
    }
  }

  func command(_ line: String) {
    let args = line.split(separator: " ", maxSplits: 1).map(String.init)
    guard let verb = args.first else { return }
    if let clip = Clip(rawValue: verb) {
      play(clip)
      return
    }
    switch verb {
    case "here": move(to: NSEvent.mouseLocation)
    case "at":
      let xy = line.split(separator: " ").dropFirst().compactMap { Double($0) }
      guard xy.count == 2 else {
        print("at X Y")
        return
      }
      move(to: NSPoint(x: xy[0], y: NSScreen.screens[0].frame.maxY - xy[1]))
    case "note":
      note.stringValue = args.count == 2 ? args[1] : ""
      note.isHidden = note.stringValue.isEmpty
      panel.orderFrontRegardless()
    case "hide":
      timer?.invalidate()
      panel.orderOut(nil)
    case "status":
      print(
        "visible=\(panel.isVisible) key=\(panel.isKeyWindow) clickThrough=\(panel.ignoresMouseEvents) frame=\(panel.frame) note=\(!note.isHidden)"
      )
      fflush(stdout)
    case "quit": NSApp.terminate(nil)
    default: print(help)
    }
  }
}

let args = Array(CommandLine.arguments.dropFirst())
if args == ["santa"] || args == ["companion"] {
  runSanta(companion: args[0] == "companion")
} else if args == ["fractal"] {
  runFractal()
} else if args.count == 3, args[0] == "frames", let clip = Clip(rawValue: args[1]) {
  try export(clip, to: args[2])
} else if args.count == 1
  || (args.count == 2 && ["coordinates", "diff", "compare", "algorithms"].contains(args[0])),
  ["live", "lesson", "coordinates", "pivot", "orbit", "seegit", "tokens", "books", "warps", "easing", "diff", "compare", "algorithms"]
    .contains(args[0])
    || Clip(rawValue: args[0]) != nil
{
  let app = NSApplication.shared
  app.setActivationPolicy(.accessory)
  let stage = Stage(live: args[0] == "live")
  if ["lesson", "coordinates", "pivot", "orbit", "seegit", "tokens", "books", "warps", "easing", "diff", "compare", "algorithms"]
    .contains(args[0])
  {
    if args[0] == "coordinates" { stage.hands.showCoordinates(label: args.dropFirst().first) }
    if ["diff", "compare", "algorithms"].contains(args[0]) {
      guard args.count == 2 else {
        print("Run ./stage \(args[0])")
        exit(1)
      }
      let data = Data(args[1].utf8)
      if args[0] == "algorithms" {
        let lesson = DiffLesson(stage.hands, lines: [])
        lesson.algorithms = try JSONDecoder().decode(AlgorithmData.self, from: data)
        stage.hands.diffLesson = lesson
      } else if args[0] == "compare" {
        let samples = try JSONDecoder().decode([Comparison].self, from: data)
        stage.hands.diffLesson = DiffLesson(stage.hands, lines: [], samples: samples)
      } else {
        let lines = try JSONDecoder().decode([DiffLine].self, from: data)
        stage.hands.diffLesson = DiffLesson(stage.hands, lines: lines)
      }
    }
    if args[0] == "pivot" { stage.hands.showPivot() }
    switch args[0] {
    case "warps": stage.teach(lab: WarpsLab(hands: stage.hands))
    case "books": stage.teach(lab: BooksLab(hands: stage.hands))
    case "tokens": stage.teach(lab: TokenLab(hands: stage.hands))
    case "seegit":
      do {
        let lab = try SeeGitLab(hands: stage.hands)
        app.delegate = lab
        stage.teach(lab: lab)
      } catch {
        fputs("SeeGit: \(error)\n", stderr)
        exit(1)
      }
    case "orbit": stage.teach(lab: OrbitLab(hands: stage.hands))
    case "easing": stage.teach(lab: EasingLab(hands: stage.hands))
    default: stage.teach()
    }
  } else if stage.live {
    print("Clanker Stage   flip | turntable | here | at X Y | note TEXT | hide | status | quit")
    DispatchQueue.global().async {
      while let line = readLine() { DispatchQueue.main.async { stage.command(line) } }
      DispatchQueue.main.async { NSApp.terminate(nil) }
    }
  } else {
    stage.command(args[0])
  }
  app.run()
} else {
  print(help)
}
