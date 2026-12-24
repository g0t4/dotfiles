import SceneKit

private final class BookShelf {
  private let total = SCNNode()
  private let progress = SCNNode()
  private var books = [SCNNode]()
  private var previous = ""
  private let board: LessonBoard
  private let color: NSColor

  init(_ b: LessonBoard, x: CGFloat, title: String, rate: String, color: NSColor) {
    board = b
    self.color = color
    let column = SCNNode()
    column.position.x = x
    b.stage.addChildNode(column)
    b.label(title, column, 0, 207, color, size: 19, centered: true)
    b.label(rate, column, 0, 134, b.muted, size: 14, centered: true)
    column.addChildNode(total)

    func box(_ parent: SCNNode, _ w: CGFloat, _ h: CGFloat, _ d: CGFloat,
      _ x: CGFloat, _ y: CGFloat, _ z: CGFloat, _ tint: NSColor) -> SCNNode {
      let shape = SCNBox(width: w, height: h, length: d, chamferRadius: min(0.6,h/2))
      shape.materials = [1,0.62,0.6,0.65,0.9,0.5].map {
        b.material(tint.blended(withFraction: 1 - $0, of: .black)!)
      }
      let node = SCNNode(geometry: shape)
      node.position = SCNVector3(x,y,z)
      parent.addChildNode(node)
      return node
    }
    let wood = NSColor(srgbRed: 0.26, green: 0.24, blue: 0.4, alpha: 1)
    let shelf = SCNNode()
    shelf.position = SCNVector3(0, -21, 60)
    shelf.eulerAngles.x = 0.14
    column.addChildNode(shelf)
    for i in 0...5 {
      _ = box(shelf, 217, 4, 36, 0, CGFloat(i * 50 - 125), 0, wood)
    }
    for x: CGFloat in [-106,106] {
      _ = box(shelf, 5, 250, 36, x, 0, 0, wood)
    }
    for i in 0..<50 {
      let book = SCNNode()
      let h = CGFloat([39,43,36,41,38][i % 5])
      let cover = color.blended(withFraction: CGFloat((i * 7) % 5) * 0.09, of: .black)!
      _ = box(book, 17, h, 27, 0, h/2, 0, cover)
      _ = box(book, 14, 1, 23, 0, h, 0, .white)
      for y in [5, h-6, h-10] {
        _ = box(book, 13, 1.6, 1, 0, y, 13.5, wood)
      }
      let volume = book.flattenedClone()
      volume.position = SCNVector3(CGFloat(i % 10 * 20 - 90), CGFloat(i / 10 * 50 - 123), 0)
      shelf.addChildNode(volume)
      books.append(volume)
    }
    _ = box(column, 200, 6, 1, 0, -171, 1, wood)
    column.addChildNode(progress)
    progress.position = SCNVector3(-100,-171,4)
    _ = box(progress, 200, 6, 1, 100, 0, 0, color)
  }

  func show(_ count: Double) {
    let whole = Int(count)
    let fraction = count - Double(whole)
    let current = whole % books.count
    let full = current == 0 && whole > 0 && fraction == 0
    for (i, book) in books.enumerated() {
      book.isHidden = !full && i > current
      book.scale.y = !full && i == current ? max(0.0001, fraction) : 1
    }
    progress.scale.x = max(0.0001, fraction)
    let value = String(format: "%.3f", floor(count * 1000) / 1000)
    guard previous != value else { return }
    previous = value
    total.childNodes.forEach { $0.removeFromParentNode() }
    board.label(value, total, 0, 169, color, size: 36, centered: true)
  }
}

final class BooksLab: NSView, InteractiveLab {
  var onChange: (() -> Void)?
  let instruction = "1 book ≈ 75,000 words ≈ 100,000 tokens\n50 books per case   ·   R restart"
  private(set) var paused = false
  private(set) var elapsed = 0.0
  private var last = ProcessInfo.processInfo.systemUptime
  private let read, written: BookShelf
  private let clock = NSTextField(labelWithString: "")

  required init?(coder: NSCoder) { fatalError() }
  init(hands: Hands) {
    let b = LessonBoard(hands)
    read = BookShelf(b, x: -124, title: "BOOKS READ", rate: "30,000 tokens/s", color: b.mint)
    written = BookShelf(b, x: 124, title: "BOOKS WRITTEN", rate: "700 tokens/s", color: b.amber)
    super.init(frame: NSRect(x: 0, y: 26, width: 520, height: 45))
    b.label("Progress through the current book", b.footer, 0, 13, b.muted, size: 15, centered: true)
    b.label("3.33 s per book", b.footer, -124, -12, b.mint, size: 16, centered: true)
    b.label("2 min 23 s per book", b.footer, 124, -12, b.amber, size: 16, centered: true)
    clock.frame = NSRect(x: 0, y: 3, width: 520, height: 37)
    clock.font = .monospacedDigitSystemFont(ofSize: 29, weight: .bold)
    clock.textColor = .white
    clock.alignment = .center
    addSubview(clock)
    last = ProcessInfo.processInfo.systemUptime
    render(0)
  }

  func render(_ seconds: Double) {
    elapsed = seconds
    read.show(seconds * 30000 / 100000)
    written.show(seconds * 700 / 100000)
    let tenths = Int(seconds * 10)
    clock.stringValue = String(format: "%02d:%02d:%02d.%d", tenths/36000, tenths/600%60,
      tenths/10%60, tenths%10)
  }

  func tick() {
    let now = ProcessInfo.processInfo.systemUptime
    guard !paused, now - last >= 0.1 else { return }
    render(elapsed + (now - last))
    last = now
  }

  func handle(_ event: NSEvent) -> Bool {
    guard event.keyCode == 49 || event.keyCode == 15 else { return false }
    if event.isARepeat { return true }
    if event.keyCode == 49 { paused.toggle() }
    else { paused = false; render(0) }
    last = ProcessInfo.processInfo.systemUptime
    return true
  }
}
