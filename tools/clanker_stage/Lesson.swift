import AppKit

struct LessonClock {
  let length: Double
  private(set) var position = 0.0
  private(set) var paused = false
  private var last: Double

  init(now: Double, length: Double = 35) {
    last = now
    self.length = length
  }

  mutating func tick(_ now: Double) {
    if !paused {
      position = min(length, position + now - last)
      paused = position >= length
    }
    last = now
  }

  mutating func toggle(_ now: Double) {
    last = now
    if position >= length { position = 0 }
    paused.toggle()
  }

  mutating func seek(_ seconds: Double, now: Double) {
    position = min(length, max(0, seconds))
    if position == length { paused = true }
    last = now
  }

  mutating func step(_ direction: Int, now: Double) {
    let start = floor(min(position, length.nextDown) / 5) * 5
    let replay = direction < 0 && position - start >= 0.8
    seek(replay ? start : start + Double(direction) * 5, now: now)
  }
}

protocol InteractiveLab: NSView {
  var instruction: String { get }
  var paused: Bool { get }
  var onChange: (() -> Void)? { get set }
  func handle(_ event: NSEvent) -> Bool
  func tick()
}

private final class LessonCaption: NSTextField {
  override func resetCursorRects() {
    addCursorRect(bounds, cursor: .openHand)
  }
}

// Only the caption takes keyboard focus. The 3D window stays click-through.
final class LessonPanel: NSPanel {
  override var canBecomeKey: Bool { true }
  private let caption = LessonCaption(labelWithString: "")
  private let hints = NSTextField(labelWithString: "")
  private let slider = NSSlider(
    value: 0, minValue: 0, maxValue: 35, target: nil, action: nil)
  private let time = NSTextField(labelWithString: "")
  private var grabOffset: NSPoint?
  private let scenePanel: NSPanel
  private let lab: (any InteractiveLab)?
  private let hands: Hands
  private var clock: LessonClock
  private var now: Double { ProcessInfo.processInfo.systemUptime }

  init(scenePanel: NSPanel, hands: Hands, lab: (any InteractiveLab)? = nil) {
    self.clock = LessonClock(
      now: ProcessInfo.processInfo.systemUptime,
      length: hands.diffLesson?.duration ?? 35)
    self.lab = lab
    self.scenePanel = scenePanel
    let width = scenePanel.frame.width
    let frame = NSRect(
      origin: scenePanel.frame.origin,
      size: NSSize(width: width, height: 76 + (lab?.frame.height ?? 0)))
    self.hands = hands
    super.init(
      contentRect: frame, styleMask: [.nonactivatingPanel, .borderless], backing: .buffered,
      defer: false)
    level = .floating
    isOpaque = false
    backgroundColor = .clear
    hidesOnDeactivate = false
    collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary, .ignoresCycle]
    let box = contentView!
    box.wantsLayer = true
    box.layer?.backgroundColor =
      NSColor(calibratedRed: 0.11, green: 0.07, blue: 0.22, alpha: 0.97).cgColor
    box.layer?.cornerRadius = 12
    for label in [caption, hints, time] {
      label.alignment = .center
      label.textColor = .white
      box.addSubview(label)
    }
    caption.font = .systemFont(ofSize: 16, weight: .semibold)
    caption.maximumNumberOfLines = 2
    caption.lineBreakMode = .byWordWrapping
    caption.frame = NSRect(x: 0, y: 28, width: width, height: 42)
    hints.frame = NSRect(x: 0, y: 7, width: width, height: 17)
    hints.font = .systemFont(ofSize: 12, weight: .medium)
    hints.textColor = .init(calibratedRed: 0.51, green: 0.98, blue: 0.85, alpha: 1)
    time.font = .monospacedDigitSystemFont(ofSize: 11, weight: .medium)
    time.frame = NSRect(x: width - 80, y: 4, width: 78, height: 18)
    slider.frame = NSRect(x: 10, y: 3, width: width - 94, height: 22)
    slider.maxValue = clock.length
    slider.isContinuous = true
    slider.target = self
    slider.action = #selector(scrub)
    box.addSubview(slider)

    caption.toolTip = "Drag to move the lesson · C to center"
    addChildWindow(scenePanel, ordered: .below)
    if let lab {
      slider.isHidden = true
      time.isHidden = true
      box.addSubview(lab)
      caption.frame.origin.y += lab.frame.height
      lab.onChange = { [weak self] in self?.updateHints() }
      updateHints()
    } else {
      render()
    }
  }

  // Keep the draggable caption and its click-through child on the same display.
  func resizeScene(to size: CGSize, view: NSView) {
    guard let screen = screen ?? NSScreen.main else { return }
    let bounds = screen.visibleFrame
    let scale = min(1, bounds.width / size.width, (bounds.height - 84) / size.height)
    let canvas = NSSize(width: size.width * scale, height: size.height * scale)
    let center = NSPoint(x: frame.midX, y: scenePanel.frame.midY)
    scenePanel.setContentSize(NSSize(width: canvas.width, height: canvas.height + 84))
    view.frame = NSRect(origin: NSPoint(x: 0, y: 84), size: canvas)
    setContentSize(NSSize(width: canvas.width, height: frame.height))
    caption.frame.size.width = canvas.width
    hints.frame.size.width = canvas.width
    scenePanel.setFrameOrigin(frame.origin)
    moveLesson(to: NSPoint(x: center.x - canvas.width / 2,
                           y: center.y - scenePanel.frame.height / 2), on: screen)
  }

  private func moveLesson(to origin: NSPoint, on screen: NSScreen) {
    let bounds = screen.visibleFrame
    let size = scenePanel.frame.size
    setFrameOrigin(
      NSPoint(
        x: max(bounds.minX, min(origin.x, bounds.maxX - size.width)),
        y: max(bounds.minY, min(origin.y, bounds.maxY - size.height))))
  }

  override func sendEvent(_ event: NSEvent) {
    switch event.type {
    case .leftMouseDown:
      makeKey()
      if (lab?.frame.contains(event.locationInWindow) != true)
        && (slider.isHidden || event.locationInWindow.y >= slider.frame.maxY)
      {
        grabOffset = event.locationInWindow
        NSCursor.closedHand.push()
        return
      }
    case .leftMouseDragged:
      if let grabOffset {
        let mouse = convertPoint(toScreen: event.locationInWindow)
        if let display = NSScreen.screens.first(where: { $0.frame.contains(mouse) }) {
          moveLesson(to: NSPoint(x: mouse.x - grabOffset.x, y: mouse.y - grabOffset.y), on: display)
        }
        return
      }
    case .leftMouseUp:
      if grabOffset != nil {
        grabOffset = nil
        NSCursor.pop()
        return
      }
    default: break
    }
    if event.type == .keyDown, firstResponder is NSTextView {
      super.sendEvent(event)
      return
    }
    if event.type == .keyDown
      && event.modifierFlags.intersection([.command, .control, .option]).isEmpty
    {
      if let lab, event.keyCode != 8 && event.keyCode != 53 {
        if lab.handle(event) { updateHints() } else { super.sendEvent(event) }
        return
      }
      switch event.keyCode {
      case 8:
        if let screen {
          let bounds = screen.visibleFrame
          moveLesson(
            to: NSPoint(
              x: bounds.midX - scenePanel.frame.width / 2,
              y: bounds.midY - scenePanel.frame.height / 2), on: screen)
        }
        return
      case 18, 19, 20, 21, 23:
        let chapter = event.keyCode == 23 ? 4 : Int(event.keyCode) - 18
        guard clock.length > 35, chapter < (hands.diffLesson?.chapters ?? 1) else {
          super.sendEvent(event)
          return
        }
        clock.seek(35 * Double(chapter), now: now)
      case 53:
        NSApp.terminate(nil)
        return
      case 49: if !event.isARepeat { clock.toggle(now) }
      case 123: clock.step(-1, now: now)
      case 124: clock.step(1, now: now)
      default:
        super.sendEvent(event)
        return
      }
      render()
      return
    }
    super.sendEvent(event)
  }

  override func becomeKey() {
    super.becomeKey()
    updateHints()
  }
  override func resignKey() {
    super.resignKey()
    updateHints()
  }

  private func updateHints() {
    if let lab {
      if caption.stringValue != lab.instruction { caption.stringValue = lab.instruction }
      hints.stringValue =
        isKeyWindow
        ? "Space \(lab.paused ? "play" : "pause")     C center     Esc close"
        : "Click the title for keyboard controls"
      return
    }
    let chapters =
      hands.diffLesson?.algorithms != nil
      ? "1–5 chapter    " : clock.length > 35 ? "1–4 sample    " : ""
    let action = clock.position == clock.length ? "replay" : clock.paused ? "play" : "pause"
    hints.stringValue =
      isKeyWindow
      ? "\(chapters)← back   → next   Space \(action)   C center   Esc close"
      : "Click here for keyboard controls"
  }

  @objc private func scrub() {
    clock.seek(slider.doubleValue, now: now)
    render()
  }

  func tick() {
    if let lab {
      lab.tick()

      return
    }
    guard !clock.paused else { return }
    clock.tick(now)
    render()
  }

  private func render() {
    // A paused step should show all links immediately, before any animation.
    let position =
      clock.paused && clock.length > 35 && clock.position.truncatingRemainder(dividingBy: 5) == 0
        && clock.position < clock.length ? clock.position + 1.4 : clock.position
    let text = hands.lessonFrame(min(position, clock.length.nextDown))!
    if caption.stringValue != text { caption.stringValue = text }
    let offset: CGFloat = clock.paused ? 26 : 0
    if frame.height != 76 + offset {
      var rect = frame
      rect.size.height = 76 + offset
      setFrame(rect, display: true)
      caption.frame.origin.y = 28 + offset
      hints.frame.origin.y = 7 + offset
    }
    slider.isHidden = !clock.paused
    time.isHidden = !clock.paused
    if clock.paused {
      slider.doubleValue = clock.position
      time.stringValue = String(format: "%.1f / %.0f s", clock.position, clock.length)
    }
    updateHints()
  }
}
