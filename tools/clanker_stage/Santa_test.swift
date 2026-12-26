import AppKit

@main
struct SantaTest {
  static func main() {
    let left = CGRect(x: 0, y: 0, width: 1920, height: 1080)
    let right = CGRect(x: 1920, y: -363, width: 1440, height: 2560)
    let spots = Perch.candidates(left) + Perch.candidates(right)
    precondition(spots.count == 6 && Perch.candidates(.zero).isEmpty)
    var companion = SantaSwing(spots[0], companion: true)
    precondition(companion.position.y > left.maxY)
    companion.advance(1)
    companion.toggleSass()
    companion.signal(.thinking)
    precondition(companion.caption == "BILLABLE THINKING…")
    companion.signal(.done)
    precondition(companion.flying && companion.caption == "YOUR STUPID THING IS DONE.")
    companion.signal(.done, answer: "42")
    companion.advance(2)
    precondition(companion.caption == "42")
    companion.advance(7)
    precondition(companion.caption == nil)
    var bot = SantaSwing(spots[0])
    let original = bot.caption
    bot.toggleSass()
    bot.react(.pause)
    let complaint = bot.caption
    bot.react(.resume)
    precondition(bot.caption != complaint)
    bot.react(.pause)
    precondition(bot.caption != complaint)
    bot.toggleSass()
    precondition(bot.caption == original)
    bot.toggleSass()
    let previous = bot.position
    bot.rehearseClose()
    bot.advanceRehearsal(1.4)
    precondition(bot.caption == "I’M KEEPING THE BUTTON.")
    bot.advanceRehearsal(1.4)
    precondition(bot.rehearsal == nil && bot.position == previous && bot.time == 0)
    for target in Array(spots.dropFirst()) + Array(spots.dropLast().reversed()) {
      for _ in 0..<400 {
        bot.advance(1 / 60)
        let a = bot.perch.anchor
        precondition(
          abs(hypot(bot.position.x - a.x, bot.position.y - a.y) - bot.perch.length) < 0.001)
        if bot.ready { break }
      }
      precondition(bot.ready)
      let sign: Double = target.anchor.x > bot.position.x ? 1 : -1
      bot.launch(to: target)
      var inverted = false
      var hook = false
      for _ in 0..<200 {
        bot.advance(1 / 60)
        precondition(left.contains(bot.position) || right.contains(bot.position))
        if !bot.flying { break }
        if sign * bot.rotation > Double.pi { inverted = true }
        if bot.cable > 0 && bot.cable < 1 { hook = true }
      }
      precondition(inverted && hook && !bot.flying && bot.perch == target)
      precondition(bot.position == CGPoint(x: target.anchor.x, y: target.anchor.y - target.length))
    }
    print("Passed ten swings, backflips and catches across two displays")
  }
}
