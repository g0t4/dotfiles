import AppKit

enum Growth: String { case hub, peers, spores }

struct Tendril {
  var point: CGPoint
  var angle: Double
  var width: Double
  var hue: Double
  var untilFork: Int
  var bend = 0.0
  var rest = 0
}

extension CGPoint {
  fileprivate func along(_ angle: Double, _ distance: Double) -> CGPoint {
    CGPoint(x: x + cos(angle) * distance, y: y + sin(angle) * distance)
  }
}

final class Colony {
  let screens: [CGRect]
  let origin: CGPoint
  let mode: Growth
  private(set) var alive = true
  private(set) var tips = [Tendril]()
  private(set) var ticks = 0
  private(set) var steps = 0
  private(set) var spores = 0
  private var occupied = Set<Cell>()
  // Mature tissue can bud again after a disturbance, even after all tips stop.
  private var stems = [Cell: Tendril]()
  private var walls = Set<Cell>()
  private var seed: UInt64

  // A sparse map also works with negative display coordinates and empty gaps.
  private struct Cell: Hashable {
    let x, y: Int
    init(x: Int, y: Int) {
      self.x = x
      self.y = y
    }
    init(_ p: CGPoint) {
      x = Int(floor(p.x / 5))
      y = Int(floor(p.y / 5))
    }
  }

  init(_ screens: [CGRect], mode: Growth, seed: UInt64) {
    self.screens = screens
    self.mode = mode
    self.seed = seed
    origin = CGPoint(x: screens[0].midX, y: screens[0].midY)
    sprout(origin, count: 7, hue: 0.47)
  }

  private func random() -> Double {
    seed = seed &* 6_364_136_223_846_793_005 &+ 1_442_695_040_888_963_407
    return Double(seed >> 11) / 9_007_199_254_740_992
  }

  private func sprout(_ p: CGPoint, count: Int, hue: Double) {
    occupied.insert(Cell(p))
    let offset = random() * 6.28
    for i in 0..<count {
      tips.append(
        Tendril(
          point: p, angle: offset + Double(i) * 2 * .pi / Double(count),
          width: count == 7 ? 4 : 2, hue: hue + random() * 0.09, untilFork: 8 + Int(random() * 14)))
    }
  }

  func removeOrigin() {
    guard alive else { return }
    alive = false
    if mode == .hub {
      tips.removeAll()
    } else {
      tips.removeAll { hypot($0.point.x - origin.x, $0.point.y - origin.y) < 36 }
    }
  }

  static let radius = 100.0

  func footprint(_ p: CGPoint) {
    let radius = Self.radius
    if hypot(p.x - origin.x, p.y - origin.y) <= radius { removeOrigin() }
    tips.removeAll { hypot($0.point.x - p.x, $0.point.y - p.y) <= radius }
    let center = Cell(p)
    let reach = Int(ceil((radius + 12) / 5))
    var rim = [Tendril]()
    for x in (center.x - reach)...(center.x + reach) {
      for y in (center.y - reach)...(center.y + reach) {
        let cell = Cell(x: x, y: y)
        if hypot(Double(x) * 5 + 2.5 - p.x, Double(y) * 5 + 2.5 - p.y) <= radius {
          occupied.remove(cell)
          walls.remove(cell)
        }
        guard let stem = stems[cell] else { continue }
        let distance = hypot(stem.point.x - p.x, stem.point.y - p.y)
        if distance <= radius {
          stems.removeValue(forKey: cell)
        } else if distance < radius + 8 {
          rim.append(stem)
        }
      }
    }
    guard alive || mode != .hub else { return }
    var active = Set(tips.map { Cell($0.point) })
    for var bud in rim {
      let cell = Cell(bud.point)
      guard !walls.contains(cell), active.insert(cell).inserted else { continue }
      bud.angle = atan2(p.y - bud.point.y, p.x - bud.point.x)
      guard open(bud.point.along(bud.angle, 8)) else { continue }
      bud.untilFork = 5 + Int(random() * 9)
      bud.rest = 2 + Int(random() * 18)
      tips.append(bud)
    }
  }

  func barrier(_ p: CGPoint) {
    for x in -5...5 {
      for y in -5...5 where x * x + y * y <= 25 {
        walls.insert(Cell(CGPoint(x: p.x + Double(x * 5), y: p.y + Double(y * 5))))
      }
    }
    tips.removeAll { walls.contains(Cell($0.point)) }
  }

  private func open(_ p: CGPoint) -> Bool {
    screens.contains { $0.contains(p) } && !walls.contains(Cell(p)) && !occupied.contains(Cell(p))
  }

  // Probe short and long range clearance. An abrupt turn beats a dead end.
  private func steer(_ tip: Tendril) -> Double? {
    var best: Double?
    var high = -Double.infinity
    for turn in [0.0, -0.33, 0.33, -0.75, 0.75, -1.25, 1.25, -1.85, 1.85] {
      let angle = tip.angle + tip.bend + turn
      guard open(tip.point.along(angle, 8)) else { continue }
      var score = random() * 0.46 - abs(turn) * 0.93
      for reach in [15.0, 25, 40, 62] {
        if !open(tip.point.along(angle, reach)) { break }
        score += 0.56
      }
      if score > high {
        high = score
        best = angle
      }
    }
    return best
  }

  func tick(draw: (Tendril, CGPoint, Bool) -> Void) {
    guard !tips.isEmpty else { return }
    ticks += 1
    let current = tips
    tips = []
    for var t in current {
      if t.rest > 0 {
        t.rest -= 1
        tips.append(t)
        continue
      }
      t.bend = t.bend * 0.72 + (random() - 0.5) * 0.19
      guard let angle = steer(t) else { continue }
      let next = t.point.along(angle, 8)
      occupied.insert(Cell(next))
      let middle = t.point.along(angle, 4)
      for dx in -1...1 {
        for dy in -1...1 {
          occupied.insert(Cell(CGPoint(x: middle.x + Double(dx * 5), y: middle.y + Double(dy * 5))))
        }
      }
      steps += 1
      t.untilFork -= 1
      draw(t, next, t.untilFork == 0)
      t.angle = angle
      t.point = next
      stems[Cell(next)] = t
      t.width = max(0.95, t.width * 0.994)
      if random() < 0.11 { t.rest = 1 + Int(random() * 4) }
      if t.untilFork == 0 {
        let side = random() < 0.5 ? -1.0 : 1.0
        t.untilFork = 7 + Int(random() * 12)
        var child = t
        child.angle += side * (0.55 + random() * 0.72)
        child.width = max(0.95, t.width * 0.72)
        child.hue = min(0.78, max(0.31, t.hue + (random() - 0.5) * 0.18))
        child.untilFork = max(5, Int(Double(t.untilFork) * 0.72))
        child.rest = Int(random() * 6)
        tips.append(child)
        t.angle -= side * 0.22
        if mode == .spores && random() < 0.04 {
          let s = screens[Int(random() * Double(screens.count))]
          let p = CGPoint(x: s.minX + random() * s.width, y: s.minY + random() * s.height)
          if open(p) {
            sprout(p, count: 3, hue: child.hue)
            spores += 1
          }
        }
      }
      tips.append(t)
    }
  }
}

private final class Habitat: NSView {
  let area: CGRect
  let ink: CGContext
  var colony: Colony
  var hints = true
  var speed = 1.0
  var unlimited = false
  var rates = ""
  var paused = false
  private var previous: CGPoint?
  private var dragging = false
  private var walking = false
  private let soil = CGColor(red: 0.012, green: 0.036, blue: 0.066, alpha: 1)

  init(_ area: CGRect, _ colony: Colony) {
    self.area = area
    self.colony = colony
    ink = CGContext(
      data: nil, width: Int(area.width), height: Int(area.height), bitsPerComponent: 8,
      bytesPerRow: 0, space: CGColorSpaceCreateDeviceRGB(),
      bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue)!
    super.init(frame: CGRect(origin: .zero, size: area.size))
    ink.translateBy(x: -area.minX, y: -area.minY)
    ink.setLineCap(.round)
    reset(colony)
  }
  required init?(coder: NSCoder) { fatalError() }

  func reset(_ colony: Colony) {
    self.colony = colony
    ink.setFillColor(soil)
    ink.fill(area)
    previous = nil
    needsDisplay = true
  }

  func paint(_ t: Tendril, _ end: CGPoint, _ fork: Bool) {
    guard area.insetBy(dx: -12, dy: -12).contains(end) else { return }
    let color = NSColor(calibratedHue: t.hue, saturation: 0.66, brightness: 0.96, alpha: 1)
    for (width, alpha) in [(t.width + 5, 0.08), (t.width, 0.92)] {
      ink.setStrokeColor(color.withAlphaComponent(alpha).cgColor)
      ink.setLineWidth(width)
      ink.move(to: t.point)
      ink.addLine(to: end)
      ink.strokePath()
    }
    if fork {
      ink.setFillColor(color.cgColor)
      ink.fillEllipse(in: CGRect(x: end.x - 2, y: end.y - 2, width: 4, height: 4))
    }
  }

  override func draw(_ dirtyRect: NSRect) {
    let c = NSGraphicsContext.current!.cgContext
    c.draw(ink.makeImage()!, in: bounds)
    c.saveGState()
    c.translateBy(x: -area.minX, y: -area.minY)
    func glow(_ point: CGPoint, _ radius: Double, _ color: NSColor) {
      for (scale, alpha) in [(4.5, 0.06), (2.2, 0.19), (1.0, 1.0)] {
        let r = radius * scale
        c.setFillColor(color.withAlphaComponent(alpha).cgColor)
        c.fillEllipse(in: CGRect(x: point.x - r, y: point.y - r, width: 2 * r, height: 2 * r))
      }
    }
    if colony.alive {
      glow(colony.origin, 8, .systemOrange)
    }
    for tip in colony.tips where area.insetBy(dx: -14, dy: -14).contains(tip.point) {
      glow(tip.point, tip.rest > 0 ? 1.6 : 2.6, .init(red: 0.87, green: 1, blue: 0.67, alpha: 1))
    }
    c.restoreGState()
    if hints && area == colony.screens[0] {
      let state =
        paused ? "paused" : colony.tips.isEmpty ? "still" : unlimited ? "uncapped" : "\(speed)×"
      let status =
        "\(colony.mode.rawValue.uppercased())    /    \(colony.alive ? "origin alive" : "origin lost")    /    \(colony.tips.count) tips    /    tick \(colony.ticks)    /    \(state)"
        + (paused || colony.tips.isEmpty ? "" : rates)
      let keys =
        "1 hub   2 peers   3 spores   X cut origin   Click clear   ⇧drag walk   Drag block   Space pause   ↑↓ speed   U uncapped   R reset   H hide   Esc quit"
      for (text, y) in [(status, 48.0), (keys, 22.0)] {
        (text as NSString).draw(
          at: CGPoint(x: 24, y: y),
          withAttributes: [
            .font: NSFont.monospacedSystemFont(ofSize: 14, weight: .medium),
            .foregroundColor: NSColor.white,
            .backgroundColor: NSColor.black.withAlphaComponent(0.84),
          ])
      }
    }
  }

  override func mouseDown(with event: NSEvent) {
    previous = window!.convertPoint(toScreen: event.locationInWindow)
    dragging = false
    walking = event.modifierFlags.contains(.shift)
    if walking { onFootprint?(previous!) }
  }

  override func mouseUp(with event: NSEvent) {
    if let previous, !dragging && !walking { onFootprint?(previous) }
    previous = nil
  }
  override func mouseDragged(with event: NSEvent) {
    let p = window!.convertPoint(toScreen: event.locationInWindow)
    guard let start = previous else { return }
    let d = hypot(p.x - start.x, p.y - start.y)
    guard dragging || d >= 4 else { return }
    dragging = true
    let angle = atan2(p.y - start.y, p.x - start.x)
    if walking {
      let spacing = Colony.radius * 1.45
      for distance in stride(from: spacing, through: d, by: spacing) {
        let step = start.along(angle, distance)
        onFootprint?(step)
        previous = step
      }
      return
    }
    for distance in stride(from: 0.0, through: d, by: 8) {
      colony.barrier(start.along(angle, distance))
    }
    onBarrier?(start, p)
    previous = p
  }

  var onFootprint: ((CGPoint) -> Void)?
  func clearPatch(_ p: CGPoint) {
    let r = Colony.radius
    ink.setFillColor(soil)
    ink.fillEllipse(in: CGRect(x: p.x - r, y: p.y - r, width: 2 * r, height: 2 * r))
    needsDisplay = true
  }

  var onBarrier: ((CGPoint, CGPoint) -> Void)?
  func paintBarrier(_ start: CGPoint, _ p: CGPoint) {
    ink.setStrokeColor(NSColor.systemPink.withAlphaComponent(0.66).cgColor)
    ink.setLineWidth(50)
    ink.move(to: start)
    ink.addLine(to: p)
    ink.strokePath()
    needsDisplay = true
  }
}

private final class HabitatWindow: NSWindow {
  override var canBecomeKey: Bool { true }
}

func runFractal() {
  let app = NSApplication.shared
  app.setActivationPolicy(.accessory)
  let screens = NSScreen.screens.map(\.frame)
  var seed = UInt64.random(in: 0...UInt64.max)
  var colony = Colony(screens, mode: .peers, seed: seed)
  let views = screens.map { Habitat($0, colony) }
  for view in views {
    view.onFootprint = { point in
      colony.footprint(point)
      for window in app.windows {
        (window.contentView as? Habitat)?.clearPatch(point)
      }
    }
    view.onBarrier = { start, end in
      for window in app.windows {
        (window.contentView as? Habitat)?.paintBarrier(start, end)
      }
    }
  }
  let windows = views.map { view in
    let w = HabitatWindow(
      contentRect: view.area, styleMask: .borderless, backing: .buffered, defer: false)
    w.contentView = view
    w.level = .statusBar
    w.hidesOnDeactivate = true
    w.collectionBehavior = [.fullScreenAuxiliary]
    w.orderFrontRegardless()
    return w
  }
  app.activate(ignoringOtherApps: true)
  windows[0].makeKeyAndOrderFront(nil)
  let main = views[0]
  var credit = 0.0
  var sample = (time: CACurrentMediaTime(), ticks: 0, steps: 0)
  func resetRates() {
    main.rates = ""
    sample = (CACurrentMediaTime(), colony.ticks, colony.steps)
  }
  func restart(_ mode: Growth, _ newSeed: UInt64) {
    seed = newSeed
    colony = Colony(screens, mode: mode, seed: newSeed)
    views.forEach { $0.reset(colony) }
    main.paused = false
    credit = 0
    resetRates()
  }
  NSEvent.addLocalMonitorForEvents(matching: .keyDown) { event in
    switch event.keyCode {
    case 53: app.terminate(nil)
    case 126:
      main.unlimited = false
      if (main.speed * 2).isFinite { main.speed *= 2 }
      resetRates()
    case 125:
      main.unlimited = false
      main.speed = max(0.125, main.speed / 2)
      resetRates()
    default:
      switch event.charactersIgnoringModifiers?.lowercased() {
      case "q": app.terminate(nil)
      case "1": restart(.hub, seed)
      case "2": restart(.peers, seed)
      case "3": restart(.spores, seed)
      case "r": restart(colony.mode, .random(in: 0...UInt64.max))
      case "x": colony.removeOrigin()
      case " ":
        main.paused.toggle()
        resetRates()
      case "u":
        main.unlimited.toggle()
        resetRates()
      case "h": main.hints.toggle()
      default: return event
      }
    }
    views.forEach { $0.needsDisplay = true }
    return nil
  }
  Timer.scheduledTimer(withTimeInterval: 1 / 30, repeats: true) { _ in
    guard !main.paused && !colony.tips.isEmpty && app.isActive else { return }
    // Yield to input and painting even at an impossible requested rate.
    // Keep only fractional credit so slowing down takes effect immediately.
    let deadline = CACurrentMediaTime() + 0.025
    credit += main.speed * 0.6
    guard main.unlimited || credit >= 1 else { return }
    repeat {
      colony.tick { tip, end, fork in views.forEach { $0.paint(tip, end, fork) } }
      credit -= 1
    } while (main.unlimited || credit >= 1) && !colony.tips.isEmpty
      && CACurrentMediaTime() < deadline
    credit = main.unlimited ? 0 : credit.truncatingRemainder(dividingBy: 1)
    let now = CACurrentMediaTime()
    let elapsed = now - sample.time
    if elapsed >= 0.5 {
      main.rates = String(
        format: "    /    %.1f ticks/s    %.0f segments/s",
        Double(colony.ticks - sample.ticks) / elapsed, Double(colony.steps - sample.steps) / elapsed
      )
      sample = (now, colony.ticks, colony.steps)
    }
    views.forEach { $0.needsDisplay = true }
  }
  withExtendedLifetime(windows) { app.run() }
}
