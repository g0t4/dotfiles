import SceneKit

// Draw the ink in reading order. Each pair of triangles adds one short
// stroke, so revealing a prefix also works when the clock skips frames.
private final class Handwriting {
  private let strokes: SCNGeometryElement
  private let nib = SCNNode()
  private var points = [SCNVector3]()

  init(on page: SCNNode, board: LessonBoard, ink: NSColor) {
    var edges = [SCNVector3]()
    var indices = [Int32]()
    for line in 0..<10 {
      let width: CGFloat = line == 9 ? 26 : 39
      for i in 0...80 {
        let x = width * CGFloat(i) / 80 - 19.5
        let phase = CGFloat(i) + CGFloat(line) * 3.7
        let y = CGFloat(17 - 5*line) + sin(phase * 1.2) * (0.9 + 0.6*cos(phase*0.35))
        let n = Int32(edges.count)
        edges.append(SCNVector3(x, y-0.55, 0.5))
        edges.append(SCNVector3(x, y+0.55, 0.5))
        if i == 0 { continue }
        indices += [n-2, n-1, n, n, n-1, n+1]
        points.append(SCNVector3(x, y, 1))
      }
    }
    strokes = SCNGeometryElement(indices: indices, primitiveType: .triangles)
    let lines = SCNGeometry(sources: [SCNGeometrySource(vertices: edges)], elements: [strokes])
    lines.firstMaterial = board.material(ink)
    lines.firstMaterial?.isDoubleSided = true
    let node = SCNNode(geometry: lines)
    node.name = "handwriting"
    page.addChildNode(node)
    nib.geometry = SCNPlane(width: 2.8, height: 2.8)
    nib.geometry?.firstMaterial = board.material(.systemOrange)
    nib.eulerAngles.z = .pi / 4
    page.addChildNode(nib)
  }

  func show(_ fraction: CGFloat) {
    let count = Int(CGFloat(points.count) * fraction)
    strokes.primitiveRange = NSRange(location: 0, length: 2 * count)
    nib.isHidden = fraction >= 1
    nib.position = points[max(0, count-1)]
  }
}

// A page takes less than one writing interval to land. At the reading
// rate, many sheets are airborne at once. Reuse the same nodes on replay.
private final class OpenBook {
  static let pagesPerBook = 300.0
  private let flight = 0.44
  private let writing: Bool
  let rate: Double
  private var handwriting: Handwriting?
  private var sheets = [SCNNode]()
  private let counter = SCNNode()
  private var previous = -1
  private let board: LessonBoard
  private let color: NSColor

  init(_ b: LessonBoard, column: SCNNode, writing: Bool, color: NSColor) {
    board = b
    self.color = color
    self.writing = writing
    rate = (writing ? 700.0 : 30000.0) * Self.pagesPerBook / 100000
    column.addChildNode(counter)
    b.label(writing ? "PAGES WRITTEN" : "PAGES READ", column, 0, 217, color, size: 16, centered: true)
    b.label(rate.formatted() + " pages/s", column, 0, 153, b.muted, size: 16, centered: true)

    let paper = NSColor(srgbRed: 1, green: 0.96, blue: 0.85, alpha: 1)
    let ink = NSColor(srgbRed: 0.29, green: 0.26, blue: 0.36, alpha: 1)
    func rect(_ parent: SCNNode, _ w: CGFloat, _ h: CGFloat, _ x: CGFloat,
              _ y: CGFloat, _ z: CGFloat, _ tint: NSColor) {
      let plane = SCNPlane(width: w, height: h)
      plane.cornerRadius = min(2, h/2)
      plane.firstMaterial = b.material(tint)
      plane.firstMaterial?.isDoubleSided = true
      let node = SCNNode(geometry: plane)
      node.position = SCNVector3(x, y, z)
      parent.addChildNode(node)
    }
    let page = SCNNode()
    rect(page, 50, 62, 0, 0, 0, ink)
    rect(page, 49, 61, 0, 0, 0.2, paper)
    rect(page, 20, 3, -9, 24, 0.5, color.blended(withFraction: 0.4, of: ink)!)
    let blank = page.flattenedClone()
    for i in 0..<8 {
      let w: CGFloat = i == 3 || i == 7 ? 24 : 38
      rect(page, w, 1.6, w/2-19, CGFloat(14-5*i), 0.5, ink)
    }
    let sheet = page.flattenedClone()
    let y: CGFloat = writing ? 13 : 98
    for side: CGFloat in [-1, 1] {
      let cover = SCNNode()
      column.addChildNode(cover)
      cover.position = SCNVector3(side*26, y, 0)
      cover.eulerAngles.z = side * 0.09
      rect(cover, 55, 69, 0, -2, -3, color)
      rect(cover, 51, 64, 0, -1, -1, .lightGray)
      if writing {
        let filled = blank.clone()
        Handwriting(on: filled, board: b, ink: ink).show(1)
        cover.addChildNode(filled)
      } else {
        cover.addChildNode(sheet.clone())
      }
    }
    for _ in 0..<Int(ceil(rate * flight)) {
      let leaf = writing ? blank : sheet.clone()
      if writing { handwriting = Handwriting(on: leaf, board: b, ink: ink) }
      leaf.name = writing ? "incoming" : "outgoing"
      column.addChildNode(leaf)
      sheets.append(leaf)
    }
  }

  func show(_ seconds: Double) {
    let pages = seconds * rate
    let done = Int(pages)
    if done != previous {
      previous = done
      counter.childNodes.forEach { $0.removeFromParentNode() }
      board.label(done.formatted(), counter, 0, 185, color, size: done < 10000000 ? 34 : 26, centered: true)
    }
    for (offset, leaf) in sheets.enumerated() {
      // Count a read page at release and a written page on landing.
      let number = writing ? done + 1 : done - offset
      let t = CGFloat((pages - Double(number)) / (rate * flight) + (writing ? 1 : 0))
      leaf.isHidden = number < 1 || t < 0 || t >= 1
      if leaf.isHidden { continue }
      handwriting?.show(min(1, t / 0.96))
      let arc = sin(.pi*t)
      let side: CGFloat = number.isMultiple(of: 2) ? 1 : -1
      let spread = CGFloat((number * 37) % 97) / 96 * 2 - 1
      let x = writing ? side * (26 + 30*arc) : side*26*(1-t) + spread*96*t
      let y = writing ? 13 + 76*(1-t*t*t) : 98 - 118*t*t
      let scale = writing ? 1 + 0.5*arc : 1 - 0.78*sqrt(t)
      leaf.position = SCNVector3(x, y, 45 + CGFloat(sheets.count-offset))
      leaf.scale = SCNVector3(scale, scale, scale)
      let tilt = writing ? arc*0.14 : arc
      leaf.eulerAngles = SCNVector3(tilt*0.52, side*tilt*0.7, side*0.09 + spread*tilt*0.9)
    }
  }
}

private final class BookShelf {
  private let total = SCNNode()
  private let openBook: OpenBook
  private let progress = SCNNode()
  private var books = [SCNNode]()
  private var previous = ""
  private let board: LessonBoard
  private let color: NSColor

  init(_ b: LessonBoard, x: CGFloat, writing: Bool, rate: String, color: NSColor) {
    board = b
    self.color = color
    let column = SCNNode()
    column.position.x = x
    b.stage.addChildNode(column)
    openBook = OpenBook(b, column: column, writing: writing, color: color)
    b.label(rate, column, 0, -218, b.muted, size: 14, centered: true)
    column.addChildNode(total)
    b.label("books", column, 56, -41, b.muted, size: 15, centered: true)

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
    shelf.position = SCNVector3(0, -133, 60)
    shelf.scale = SCNVector3(0.84, 0.49, 0.6)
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
    _ = box(column, 200, 6, 1, 0, -58, 1, wood)
    column.addChildNode(progress)
    progress.position = SCNVector3(-100,-58,4)
    _ = box(progress, 200, 6, 1, 100, 0, 0, color)
  }

  func show(_ seconds: Double) {
    openBook.show(seconds)
    let count = seconds * openBook.rate / OpenBook.pagesPerBook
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
    board.label(value, total, -30, -41, color, size: 18, centered: true)
  }
}

final class BooksLab: NSView, InteractiveLab {
  var onChange: (() -> Void)?
  let instruction = "300 pages/book  ·  ≈250 words/page\n50 books per case   ·   R restart"
  private(set) var paused = false
  private(set) var elapsed = 0.0
  private var last = ProcessInfo.processInfo.systemUptime
  private let read, written: BookShelf
  private var lastTenths = -1
  private let clock = NSTextField(labelWithString: "")

  required init?(coder: NSCoder) { fatalError() }
  init(hands: Hands) {
    let b = LessonBoard(hands)
    read = BookShelf(b, x: -124, writing: false, rate: "30,000 tokens/s", color: b.mint)
    written = BookShelf(b, x: 124, writing: true, rate: "700 tokens/s", color: b.amber)
    super.init(frame: NSRect(x: 0, y: 26, width: 520, height: 45))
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
    read.show(seconds)
    written.show(seconds)
    let tenths = Int(seconds * 10)
    guard tenths != lastTenths else { return }
    lastTenths = tenths
    clock.stringValue = String(format: "%02d:%02d:%02d.%d", tenths/36000, tenths/600%60,
      tenths/10%60, tenths%10)
  }

  func tick() {
    let now = ProcessInfo.processInfo.systemUptime
    guard !paused else { return }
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
