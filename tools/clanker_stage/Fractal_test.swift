import AppKit

@main
struct FractalTest {
  static func main() {
    let left = CGRect(x: 0, y: 0, width: 960, height: 540)
    let right = CGRect(x: 960, y: -180, width: 720, height: 1280)
    let screens = [left, right]
    func advance(_ colony: Colony, _ ticks: Int) {
      for _ in 0..<ticks {
        colony.tick { _, p, _ in
          precondition(colony.screens.contains { $0.contains(p) })
        }
      }
    }
    testSeams(left, right)
    testWorlds(screens)
    let peers = Colony(screens, mode: .peers, seed: 42)
    let hub = Colony(screens, mode: .hub, seed: 42)
    advance(peers, 40)
    advance(hub, 40)
    precondition(peers.tips.map(\.point) == hub.tips.map(\.point))
    let before = peers.steps
    peers.removeOrigin()
    hub.removeOrigin()
    advance(hub, 10)
    advance(peers, 10)
    precondition(hub.steps == before && peers.steps > before)

    let blocked = Colony(screens, mode: .peers, seed: 42)
    for y in stride(from: 0, through: 540, by: 10) {
      blocked.barrier(CGPoint(x: 900, y: y))
    }
    var crossed = false
    for _ in 0..<1000 {
      peers.tick { _, p, _ in if right.contains(p) { crossed = true } }
      blocked.tick { _, p, _ in precondition(p.x < 900) }
    }
    precondition(crossed && blocked.tips.isEmpty && peers.tips.isEmpty)
    let patch = CGPoint(x: 960, y: 270)
    let settled = peers.steps
    peers.footprint(patch)
    precondition(!peers.tips.isEmpty && peers.steps == settled)
    var inner = 0
    for _ in 0..<100 {
      peers.tick { _, p, _ in
        if hypot(p.x - patch.x, p.y - patch.y) < 50 { inner += 1 }
      }
    }
    precondition(inner > 0)
    print("Reclaimed the inner half of a footprint across the seam with \(inner) segments")
    blocked.footprint(CGPoint(x: 900, y: 270))
    var escaped = false
    for _ in 0..<500 {
      blocked.tick { _, p, _ in if right.contains(p) { escaped = true } }
    }
    precondition(escaped)
    let central = Colony(screens, mode: .hub, seed: 42)
    advance(central, 80)
    central.footprint(central.origin)
    precondition(!central.alive && central.tips.isEmpty)
    central.footprint(patch)
    precondition(central.tips.isEmpty)
    let island = right.offsetBy(dx: 200, dy: 0)
    let spores = Colony([left, island], mode: .spores, seed: 42)
    var landed = false
    for _ in 0..<500 {
      spores.tick { _, p, _ in if island.contains(p) { landed = true } }
    }
    precondition(landed && spores.spores > 0)
    print("Passed origin loss, shared edge, containment, exhaustion and airborne colonization")
  }

  static func testSeams(_ left: CGRect, _ right: CGRect) {
    let seam = Seam(left, right, .porous)!
    let a = CGPoint(x: 956, y: 90)
    let b = CGPoint(x: 964, y: 90)
    precondition(seam.permits(a, b) && seam.permits(b, a))
    precondition(!seam.permits(CGPoint(x: 956, y: 75), CGPoint(x: 964, y: 79)))
    // A diagonal step must not cut through the space outside the displays.
    precondition(!Seam(left, right, .open)!.permits(CGPoint(x: 958, y: 1), CGPoint(x: 963, y: -5)))
    let stacked = Seam(left, left.offsetBy(dx: 0, dy: 540), .narrow)!
    precondition(stacked.permits(CGPoint(x: 480, y: 537), CGPoint(x: 480, y: 545)))
    precondition(!stacked.permits(CGPoint(x: 486, y: 537), CGPoint(x: 486, y: 545)))
    let c = Colony([left, right], mode: .peers, seed: 42)
    c.footprint(CGPoint(x: 960, y: 50))
    var crossings = 0
    for _ in 0..<600 {
      c.tick { t, p, _ in
        guard left.contains(t.point) != left.contains(p) else { return }
        let y = t.point.y + (960 - t.point.x) * (p.y - t.point.y) / (p.x - t.point.x)
        precondition([90.0, 270, 450].contains { abs(y - $0) <= 12 })
        crossings += 1
      }
    }
    precondition(crossings > 0)
    print("Verified \(crossings) crossings through shared-edge openings")
  }

  static func testWorlds(_ screens: [CGRect]) {
    let w = Worlds(screens, seed: 42)
    let home = w.planets[0]
    let other = w.planets[1]
    func run(_ n: Int) {
      for _ in 0..<n {
        w.tick { i, t, p, _ in
          precondition(screens[i].contains(t.point) && screens[i].contains(p))
        }
      }
    }
    w.travel = false
    run(250)
    precondition(home.buried && !other.surface.inhabited)
    home.clear()
    precondition(!w.extinct && home.buried)
    for resource in [\Worlds.Planet.water, \.energy, \.matter] {
      home[keyPath: resource] = false
      run(200)
      precondition(!home.surface.inhabited && !w.running)
      home[keyPath: resource] = true
    }
    run(44)
    precondition(!home.surface.inhabited)
    run(1)
    precondition(home.source == .buried && home.surface.inhabited && !home.buried)
    run(50)
    precondition(home.buried)
    w.travel = true
    run(89)
    precondition(!other.surface.inhabited)
    run(1)
    precondition(other.surface.inhabited && other.source == .arrival(0))
    run(50)
    home.clear()
    home.buried = false
    run(90)
    precondition(home.surface.inhabited && home.source == .arrival(1))
    for p in w.planets {
      p.clear()
      p.buried = false
    }
    run(500)
    precondition(w.extinct && !w.running)
    w.emergence = true
    other.water = false
    run(179)
    precondition(w.extinct && w.running)
    run(1)
    precondition(!w.extinct && home.source == .newLife && !other.surface.inhabited)
    print(
      "Passed isolation, resource loss, dormancy, return travel, extinction and optional origins")
  }
}
