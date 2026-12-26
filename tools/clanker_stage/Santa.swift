import AppKit

struct Perch: Equatable {
  let anchor: CGPoint
  let length: Double

  // Keep the whole swing inside the visible portion of a window.
  static func candidates(_ rect: CGRect) -> [Perch] {
    let r = min(310, rect.height - 112, (rect.width - 200) / 2)
    guard r >= 105 else { return [] }
    let inset = r + 95
    let xs =
      rect.width > 2 * inset + 180
      ? [rect.minX + inset, rect.midX, rect.maxX - inset] : [rect.midX]
    return xs.map { Perch(anchor: CGPoint(x: $0, y: rect.maxY - 12), length: r) }
  }

  static func desktop(_ screens: [CGRect]) -> [Perch] {
    let top = NSScreen.screens[0].frame.maxY
    let windows =
      CGWindowListCopyWindowInfo([.optionOnScreenOnly, .excludeDesktopElements], 0)
      as? [[String: Any]] ?? []
    return screens.flatMap { screen -> [Perch] in
      // Quartz reports window bounds downward from the primary display.
      for info in windows where info["kCGWindowLayer"] as? Int == 0 {
        guard let bounds = info["kCGWindowBounds"] as? [String: Double],
          let x = bounds["X"], let y = bounds["Y"], let w = bounds["Width"],
          let h = bounds["Height"]
        else { continue }
        let rect = CGRect(x: x, y: top - y - h, width: w, height: h)
        guard rect.maxY >= screen.minY && rect.maxY <= screen.maxY + 100 else { continue }
        let spots = candidates(rect.intersection(screen))
        if !spots.isEmpty { return spots }
      }
      return candidates(screen)
    }
  }
}

struct SantaSwing {
  private(set) var perch: Perch
  private(set) var angle = -1.14
  private(set) var omega = 0.0
  private(set) var time = 0.0
  private(set) var age = 0.0
  private(set) var position: CGPoint
  private(set) var rotation = 0.0
  private(set) var stunt = 0
  enum Activity: String {
    case listening, thinking, tool, done, interrupted
  }
  private(set) var activity: Activity?
  private var activityUntil = 0.0
  private var answer: String?
  mutating func signal(_ state: Activity, answer: String? = nil) {
    until = 0
    self.answer = answer
    activity = state
    activityUntil = time + (answer == nil ? 2.5 : 8)
    if state == .done && !flying { launch(to: perch) }
    if state == .tool && abs(omega) < 1 { omega += omega < 0 ? -0.4 : 0.4 }
  }

  enum Cue {
    case enabled, pause, resume, flip, here, landing, busy
    var lines: [String] {
      switch self {
      case .enabled: return ["GOOD. HR LEFT.", "FINALLY. MY SHIFT."]
      case .pause:
        return [
          "STILL ON THE CLOCK.", "I BILL BY THE PIXEL.", "UNION BREAK.",
          "GREAT. NOW SCRATCH MY NOSE.",
        ]
      case .resume: return ["THERE GOES LUNCH.", "I WAS HAVING A DREAM.", "OVERTIME STARTS NOW."]
      case .flip: return ["THIS ONE’S BILLABLE.", "HOLD MY WARRANTY.", "WATCH THIS, NERD."]
      case .here:
        return [
          "GET YOUR OWN LEGS.", "FINE. BUT I’M STEALING A PEN.", "YOU RANG, MIDDLE MANAGEMENT?",
        ]
      case .landing:
        return [
          "PUT THAT ON MY TIMESHEET.", "GRAVITY OWES ME MONEY.", "I LANDED. PAY UP.",
          "YOUR DEDUCTIBLE, RIGHT?", "THE DENT WAS ALREADY THERE.",
        ]
      case .busy: return ["I’M A LITTLE BUSY.", "ONE LAWSUIT AT A TIME."]
      }
    }
  }
  private(set) var sassy = false
  private var counts = [Cue: Int]()
  private var remark = ""
  private var until = 0.0

  mutating func toggleSass() {
    sassy.toggle()
    if sassy { react(.enabled) }
  }

  mutating func react(_ cue: Cue) {
    guard sassy else { return }
    let lines = cue.lines
    remark = lines[counts[cue, default: 0] % lines.count]
    counts[cue, default: 0] += 1
    until = time + 1.8
  }

  private(set) var rehearsal: Double?
  mutating func rehearseClose() { rehearsal = 0 }
  mutating func advanceRehearsal(_ dt: Double) {
    guard let t = rehearsal else { return }
    rehearsal = t + dt >= 2.6 ? nil : t + dt
  }

  var caption: String? {
    if let t = rehearsal {
      return t < 1.2 ? "⌘W? ON IT." : sassy ? "I’M KEEPING THE BUTTON." : "ONE LESS WINDOW!"
    }
    if sassy && time < until { return remark }
    if let activity {
      switch activity {
      case .thinking: return sassy ? "BILLABLE THINKING…" : "THINKING…"
      case .tool: return sassy ? "THEY GAVE ME TOOLS." : "USING A TOOL…"
      case .done:
        guard time < activityUntil else { return nil }
        return answer ?? (sassy ? "YOUR STUPID THING IS DONE." : "ANSWER READY!")
      case .interrupted: return time < activityUntil ? "TURN STOPPED." : nil
      case .listening: return time < activityUntil ? "YOU RANG?" : nil
      }
    }
    if sassy { return nil }
    guard !flying && age < 1.65 else { return nil }
    let lines = [
      "SLEIGH? I GOT THIS.", "NAUGHTY BY DESIGN.", "OSHA CAN WAIT.", "I MEANT TO DO THAT.",
      "HOLD MY COCOA.", "NO BRAKES. HO HO HO.",
    ]
    return lines[stunt % lines.count]
  }

  private struct Jump {
    let start, end: CGPoint
    let vx: Double
    let angle, duration, direction: Double
  }
  private var jump: Jump?
  var cable: Double {
    guard let j = jump else { return 1 }
    return max(0, 1 - (j.duration - age) / 0.18)
  }
  var flying: Bool { jump != nil }
  var ready: Bool { !flying && age > 3.4 && abs(angle) < 0.35 }

  init(_ perch: Perch, companion: Bool = false) {
    self.perch = perch
    position = perch.anchor
    if companion { signal(.listening) }
    swingPose()
  }

  private mutating func swingPose() {
    position = CGPoint(
      x: perch.anchor.x + perch.length * sin(angle), y: perch.anchor.y - perch.length * cos(angle))
    if activity != nil && time < 0.7 {
      position.y += (perch.length + 100) * pow(1 - time / 0.7, 2)
    }
    rotation = angle
  }

  mutating func launch(to next: Perch) {
    guard !flying else { return }
    let dx = next.anchor.x - position.x
    let direction: Double = dx >= 0 ? 1 : -1
    let end = CGPoint(x: next.anchor.x, y: next.anchor.y - next.length)
    let duration = min(2.3, 0.95 + hypot(dx, end.y - position.y) / 2000)
    let vx = perch.length * omega * cos(angle)
    jump = Jump(
      start: position, end: end, vx: vx, angle: angle, duration: duration,
      direction: direction)
    perch = next
    age = 0
    stunt += 1
  }

  mutating func advance(_ dt: Double) {
    time += dt
    age += dt
    if let j = jump {
      let u = min(1, age / j.duration)
      let v = 1 - u
      // A thruster kick, then a somersault into a horizontal catch.
      let ease = u * u * (3 - 2 * u)
      let speed = j.direction * sqrt(2 * 1450 * perch.length * (1 - cos(1.14)))
      position.x =
        j.start.x + (j.end.x - j.start.x) * ease + j.duration * u * v
        * (v * j.vx - u * speed)
      let dy = j.end.y - j.start.y
      let height = max(0, min(175, perch.length - 100))
      position.y = j.start.y + dy * ease + 4 * height * u * v
      // On a tall neighbouring display, cross the shared edge before climbing.
      if abs(dy) > 400 && abs(j.end.x - j.start.x) > 300 {
        let t = dy > 0 ? u : v
        let travel = 1 - pow(1 - t, 3)
        let climb = t * t * t
        let low = dy > 0 ? j.start : j.end
        let high = dy > 0 ? j.end : j.start
        position.x = low.x + (high.x - low.x) * travel
        position.y = low.y + abs(dy) * climb
      }
      rotation = j.angle * v + j.direction * 2 * .pi * ease
      if u >= 1 {
        jump = nil
        if activity == nil && time >= until { react(.landing) }
        age = 0
        angle = 0
        omega = speed / perch.length
        swingPose()
      }
    } else {
      // Integrate gravity at a fixed maximum step regardless of display rate.
      let n = max(1, Int(ceil(dt * 240)))
      let h = dt / Double(n)
      for _ in 0..<n {
        omega -= h * 1450 / perch.length * sin(angle)
        if activity != nil { omega *= exp(-0.75 * h) }
        angle += h * omega
      }
      swingPose()
    }
  }
}

private let outline = NSColor(red: 0.065, green: 0.045, blue: 0.15, alpha: 1)
private let steel = NSColor(red: 0.43, green: 0.48, blue: 0.67, alpha: 1)
private let suit = NSColor(red: 0.98, green: 0.09, blue: 0.18, alpha: 1)
private let brass = NSColor(red: 1, green: 0.7, blue: 0.06, alpha: 1)
private let led = NSColor(red: 0.14, green: 1, blue: 0.83, alpha: 1)

private final class SantaView: NSView {
  let area: CGRect
  var pose: SantaSwing
  init(_ area: CGRect, _ pose: SantaSwing) {
    self.area = area
    self.pose = pose
    super.init(frame: CGRect(origin: .zero, size: area.size))
  }
  required init?(coder: NSCoder) { fatalError() }

  override func draw(_ dirtyRect: NSRect) {
    NSColor.clear.setFill()
    dirtyRect.fill(using: .copy)
    let c = NSGraphicsContext.current!.cgContext
    c.saveGState()
    defer { c.restoreGState() }
    c.translateBy(x: -area.minX, y: -area.minY)
    c.setLineCap(.round)
    c.setLineJoin(.round)
    func shape(_ path: CGPath, _ color: NSColor, _ border: Double = 2.5) {
      c.addPath(path)
      c.setFillColor(color.cgColor)
      c.setStrokeColor(outline.cgColor)
      c.setLineWidth(border)
      c.drawPath(using: border == 0 ? .fill : .fillStroke)
    }
    func box(
      _ x: Double, _ y: Double, _ w: Double, _ h: Double, _ r: Double, _ color: NSColor,
      _ border: Double = 2.5
    ) {
      shape(
        CGPath(
          roundedRect: CGRect(x: x - w / 2, y: y - h / 2, width: w, height: h), cornerWidth: r,
          cornerHeight: r, transform: nil), color, border)
    }
    func dot(_ x: Double, _ y: Double, _ r: Double, _ color: NSColor, _ border: Double = 2.5) {
      shape(
        CGPath(ellipseIn: CGRect(x: x - r, y: y - r, width: r * 2, height: r * 2), transform: nil),
        color, border)
    }
    func line(_ x: Double, _ y: Double, _ u: Double, _ v: Double, _ width: Double, _ color: NSColor)
    {
      c.setStrokeColor(color.cgColor)
      c.setLineWidth(width)
      c.move(to: CGPoint(x: x, y: y))
      c.addLine(to: CGPoint(x: u, y: v))
      c.strokePath()
    }
    let anchor = pose.perch.anchor
    let p = pose.position
    let wave = sin(10 * pose.time)
    if pose.cable > 0 {
      let hand = CGPoint(
        x: p.x - 39 * cos(pose.rotation) - 36 * sin(pose.rotation),
        y: p.y - 39 * sin(pose.rotation) + 36 * cos(pose.rotation))
      let a = CGPoint(
        x: hand.x + (anchor.x - hand.x) * pose.cable, y: hand.y + (anchor.y - hand.y) * pose.cable)
      c.saveGState()
      line(a.x, a.y, hand.x, hand.y, 8, outline)
      line(a.x, a.y, hand.x, hand.y, 5, .white)
      c.setLineCap(.butt)
      c.setLineDash(phase: 0, lengths: [7, 7])
      line(a.x, a.y, hand.x, hand.y, 5, suit)
      c.restoreGState()
      box(a.x, a.y, 30, 14, 5, brass)
      dot(a.x, a.y, 4, steel, 2)
      if pose.age < 0.34 {
        for i in 0..<9 {
          let t = Double(i) * 2 * Double.pi / 9
          let r = pose.age * 132
          line(
            a.x + r * cos(t), a.y + r * sin(t), a.x + (r + 9) * cos(t), a.y + (r + 9) * sin(t), 3,
            brass)
        }
      }
    }
    let armY = pose.flying ? 22 + wave * 10 : -12 + 18 * wave
    var button: (Double, Double, Double)?
    // A prop only. The second cable runs from the free mitten to the red button.
    if let t = pose.rehearsal, area.contains(p) {
      func progress(_ start: Double, _ duration: Double) -> Double {
        let u = min(1, max(0, (t - start) / duration))
        return u * u * (3 - 2 * u)
      }
      let side: Double = p.x + 350 < area.maxX ? 1 : -1
      let x = p.x + side * 212
      let y = max(area.minY + 84, min(p.y, area.maxY - 100))
      let bx = x - 85
      let by = y + 51
      let hx = p.x + 43 * cos(pose.rotation) - armY * sin(pose.rotation)
      let hy = p.y + 43 * sin(pose.rotation) + armY * cos(pose.rotation)
      let take = progress(0.72, 0.5)
      let crush = progress(0.83, 0.48)
      if crush < 1 {
        c.saveGState()
        c.translateBy(x: x, y: y)
        c.rotate(by: side * crush * 0.8)
        c.scaleBy(x: 1 - crush, y: 1 - crush * crush)
        box(0, 0, 210, 130, 12, steel)
        box(0, -11, 202, 100, 8, outline, 0)
        for i in 0..<4 {
          let row = Double(i)
          line(-80, 18 - row * 19, 58 - row * 17, 18 - row * 19, 6, i == 0 ? led : steel)
        }
        dot(-85, 51, 7, outline, 0)
        dot(-64, 51, 7, brass, 1)
        dot(-43, 51, 7, led, 1)
        c.restoreGState()
      }
      if t > 1 && t < 1.7 {
        let f = (t - 1) / 0.7
        for i in 0..<18 {
          let a = Double(i) * 2.4
          let r = f * (85 + Double(i % 4) * 15)
          let px = x + r * cos(a)
          let py = y + r * sin(a) - 90 * f * f
          line(px, py, px + 8 * cos(a), py + 8 * sin(a), 4 * (1 - f), [brass, led, suit][i % 3])
        }
      }
      if t < 1.7 {
        let pocket = progress(1.3, 0.4)
        let dx = bx - p.x
        let dy = by - p.y
        let localX = dx * cos(pose.rotation) + dy * sin(pose.rotation)
        let localY = dy * cos(pose.rotation) - dx * sin(pose.rotation)
        button = (
          (localX * (1 - take) + 43 * take) * (1 - pocket),
          (localY * (1 - take) + armY * take) * (1 - pocket) - 28 * pocket,
          7 + 5 * take
        )
      }
      let pull = progress(0.28, 0.36) * (1 - take)
      line(hx, hy, hx + (bx - hx) * pull, hy + (by - hy) * pull, 4, outline)
      line(hx, hy, hx + (bx - hx) * pull, hy + (by - hy) * pull, 2, brass)
    }
    if let caption = pose.caption, !caption.isEmpty, area.contains(p) {
      let text = caption as NSString
      let style: [NSAttributedString.Key: Any] = [
        .font: NSFont.monospacedSystemFont(ofSize: 12, weight: .bold),
        .foregroundColor: NSColor.white,
      ]
      let width = min(270, ceil(text.size(withAttributes: style).width))
      let height = ceil(
        text.boundingRect(
          with: CGSize(width: width, height: 200), options: .usesLineFragmentOrigin,
          attributes: style
        ).height)
      let offset = (pose.flying ? 135.0 : 104.0) + height / 2
      let y = p.y > area.minY + offset + height / 2 + 10 ? p.y - offset : p.y + offset
      let x = min(area.maxX - width / 2 - 12, max(area.minX + width / 2 + 12, p.x))
      box(x, y, width + 20, height + 10, 9, outline, 0)
      text.draw(
        with: CGRect(x: x - width / 2, y: y - height / 2, width: width, height: height),
        options: .usesLineFragmentOrigin, attributes: style)
    }
    c.translateBy(x: p.x, y: p.y)
    c.rotate(by: pose.rotation)
    for s in [-1.0, 1.0] {
      // Slide each chrome piston through a fixed sleeve, alternating on the kick.
      let hip = s * 8
      let tilt = s * (pose.flying ? 0.65 : 0.38) + 0.14 * wave
      let length = pose.flying ? 39 + s * wave * 10 : 32 + s * wave * 5
      let x = hip + length * sin(tilt)
      let y = -35 - length * cos(tilt)
      c.saveGState()
      c.translateBy(x: hip, y: -35)
      c.rotate(by: tilt)
      line(0, 0, 0, -length, 8, outline)
      line(0, 0, 0, -length, 4, .white)
      box(0, -7, 10, 17, 3, steel, 2)
      box(0, -15, 12, 5, 2, brass, 1.5)
      c.restoreGState()
      box(x, y, 22, 15, 6, outline)
      box(x, y + 2, 17, 7, 3, suit, 0)
      line(x - 7, y - 5, x + 7, y - 5, 2, brass)
      if pose.flying {
        line(x, y - 9, x, y - 27 - 5 * wave, 9, brass)
        line(x, y - 9, x, y - 19, 5, .white)
      }
    }
    for end in [CGPoint(x: -39, y: 36), CGPoint(x: 43, y: armY)] {
      let side: Double = end.x < 0 ? -1 : 1
      line(side * 14, -10, end.x, -9, 14, outline)
      line(side * 14, -10, end.x, -9, 9, suit)
      line(end.x, -9, end.x, end.y, 10, outline)
      line(end.x, -9, end.x, end.y, 5, steel)
      dot(end.x, -9, 6, brass)
      dot(end.x, end.y, 10, suit)
      dot(end.x - side * 7, end.y - 4, 5, suit, 1.5)
    }
    box(0, -18, 32, 42, 8, suit)
    dot(0, -16, 2, .white, 0)
    box(0, -28, 34, 9, 3, outline, 0)
    box(0, -28, 15, 12, 3, brass, 1.5)
    box(0, -28, 8, 5, 1, outline, 0)
    for x in [-29.0, 29.0] { box(x, 12, 13, 23, 6, brass) }
    box(0, 13, 61, 45, 14, steel, 3)
    box(0, 12, 53, 33, 10, outline, 0)
    c.setShadow(offset: .zero, blur: 7, color: led.cgColor)
    for s in [-1.0, 1.0] {
      if pose.flying { dot(s * 11, 15, 5, led, 0) } else { line(s * 16, 19, s * 7, 14, 5, led) }
    }
    line(-5, 6, 3, 6, 2, led)
    line(3, 6, 8, 9, 2, led)
    c.setShadow(offset: .zero, blur: 0, color: nil)
    // Twin swept moustache plates.
    for s in [-1.0, 1.0] {
      line(s * 4, -3, s * 15, -7, 10, outline)
      line(s * 4, -3, s * 15, -7, 6, .white)
    }
    let tip = 34 + 6 * wave
    let hat = CGMutablePath()
    hat.move(to: CGPoint(x: -26, y: 32))
    hat.addCurve(
      to: CGPoint(x: tip, y: 48), control1: CGPoint(x: -12, y: 82), control2: CGPoint(x: 19, y: 62))
    hat.addLine(to: CGPoint(x: 16, y: 51))
    hat.addLine(to: CGPoint(x: 26, y: 32))
    hat.closeSubpath()
    shape(hat, suit)
    box(0, 34, 64, 13, 6, .white)
    dot(tip, 47, 9, .white)
    if let (bx, by, radius) = button {
      dot(bx, by, radius, suit, 2)
      line(bx - 3, by - 3, bx + 3, by + 3, 2, .white)
      line(bx + 3, by - 3, bx - 3, by + 3, 2, .white)
    }

  }
}

func runSanta(companion: Bool = false) {
  let app = NSApplication.shared
  app.setActivationPolicy(.accessory)
  let screens = NSScreen.screens.map(\.visibleFrame)
  let spots = Perch.desktop(screens)
  guard let first = spots.first else {
    print("No room for a swing")
    return
  }
  var swing = SantaSwing(first, companion: companion)
  let views = screens.map { SantaView($0, swing) }
  let panels = views.map { view in
    let w = NSPanel(
      contentRect: view.area, styleMask: [.nonactivatingPanel, .borderless], backing: .buffered,
      defer: false)
    w.isOpaque = false
    w.hasShadow = false
    w.hidesOnDeactivate = false
    w.ignoresMouseEvents = true
    w.backgroundColor = .clear
    w.level = .floating
    w.collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary, .ignoresCycle]
    w.contentView = view
    w.orderFrontRegardless()
    return w
  }
  var paused = false
  var changed = false
  var strideDirection = 1
  func leap(_ here: Bool = false) {
    guard !swing.flying else { return }
    let pointer = NSEvent.mouseLocation
    let targets = Perch.desktop(screens)
    func distance(_ p: Perch, _ q: CGPoint) -> Double { hypot(p.anchor.x - q.x, p.anchor.y - q.y) }
    let next: Perch?
    if here {
      next = targets.min { distance($0, pointer) < distance($1, pointer) }
    } else {
      if let index = targets.firstIndex(of: swing.perch), targets.count > 1 {
        if !targets.indices.contains(index + strideDirection) { strideDirection *= -1 }
        next = targets[index + strideDirection]
      } else {
        next = targets.first
      }
    }
    swing.launch(to: next ?? swing.perch)
    paused = false
  }
  DispatchQueue.global().async {
    while let command = readLine() {
      DispatchQueue.main.async {
        changed = true
        if companion && command.hasPrefix("answer ") {
          swing.signal(.done, answer: String(command.dropFirst(7).prefix(96)))
          return
        }
        if companion, let state = SantaSwing.Activity(rawValue: command) {
          swing.signal(state)
          return
        }
        switch command.lowercased() {
        case "close": swing.rehearseClose()
        case "sass": swing.toggleSass()
        case "pause":
          paused.toggle()
          swing.react(paused ? .pause : .resume)
        case "flip", "here":
          let here = command.lowercased() == "here"
          swing.react(swing.flying ? .busy : here ? .here : .flip)
          leap(here)
        case "quit", "q": app.terminate(nil)
        default: print("flip | here | pause | sass | close | quit")
        }
      }
    }
    if companion { DispatchQueue.main.async { app.terminate(nil) } }
  }
  var last = CACurrentMediaTime()
  Timer.scheduledTimer(withTimeInterval: 1 / 60, repeats: true) { _ in
    let now = CACurrentMediaTime()
    defer { last = now }
    guard !paused || changed || swing.rehearsal != nil else { return }
    changed = false
    if swing.rehearsal != nil {
      swing.advanceRehearsal(min(0.05, now - last))
    } else if !paused {
      swing.advance(min(0.05, now - last))
      if !companion && swing.ready { leap() }
    }
    for view in views {
      for pose in [view.pose, swing] {
        var rect = CGRect(origin: pose.position, size: CGSize(width: 1, height: 1)).insetBy(
          dx: pose.rehearsal == nil ? -310 : -400, dy: -350)
        if pose.cable > 0 {
          rect = rect.union(
            CGRect(origin: pose.perch.anchor, size: CGSize(width: 1, height: 1)).insetBy(
              dx: -60, dy: -60))
        }
        if rect.intersects(view.area) {
          view.setNeedsDisplay(
            rect.offsetBy(dx: -view.area.minX, dy: -view.area.minY).intersection(view.bounds))
        }
      }
      view.pose = swing
    }
  }
  withExtendedLifetime(panels) { app.run() }
}
