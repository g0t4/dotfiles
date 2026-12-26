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
    let island = right.offsetBy(dx: 200, dy: 0)
    let spores = Colony([left, island], mode: .spores, seed: 42)
    var landed = false
    for _ in 0..<500 {
      spores.tick { _, p, _ in if island.contains(p) { landed = true } }
    }
    precondition(landed && spores.spores > 0)
    print("Passed origin loss, shared edge, containment, exhaustion and airborne colonization")
  }
}
