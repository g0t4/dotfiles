import AppKit

@MainActor
func testScreenGeometry() throws {
    let frame = CGRect(x: -1920, y: 50, width: 1920, height: 1080)
    let retina = ScreenGeometry(bounds: frame, backingScale: 2)
    precondition(retina.width == 3840 && retina.height == 2160)
    let middle = CGPoint(x: -960, y: 590)
    precondition(retina.position(middle) == CGPoint(x: 1920, y: 1080))
    precondition(retina.position(CGPoint(x: 10, y: 90)).x > 3840)
    precondition(retina.hotspot(CGPoint(x: 5, y: 7)) == CGPoint(x: 10, y: 14))
    let logical = ScreenGeometry(bounds: frame, backingScale: 2, logical: true)
    precondition(logical.position(middle) == CGPoint(x: 960, y: 540))
    precondition(ScreenGeometry(bounds: frame, backingScale: 1) == logical)
    let big = ScreenGeometry(bounds: CGRect(x: 0, y: 0, width: 3072, height: 1728), backingScale: 2)
    precondition(big.width == 3840 && big.height == 2160)
    let image = NSImage(size: NSSize(width: 32, height: 32))
    for size in [32, 64] {
        let rep = NSBitmapImageRep(bitmapDataPlanes: nil, pixelsWide: size, pixelsHigh: size, bitsPerSample: 8,
                                   samplesPerPixel: 4, hasAlpha: true, isPlanar: false,
                                   colorSpaceName: .deviceRGB, bytesPerRow: 0, bitsPerPixel: 0)!
        rep.size = image.size
        image.addRepresentation(rep)
    }
    precondition(retina.cursor(image)?.pixelsWide == 64)
    precondition(logical.cursor(image)?.pixelsWide == 32)
    precondition(big.cursor(image)?.pixelsWide == 40)

    let width = 256, height = 256
    var pixels = [UInt8](repeating: 127, count: width * height * 4)
    func contrast(_ bytes: [UInt8]) -> (Int, Int) {
        bytes.withUnsafeBytes { LiveTest.stripeContrast($0.baseAddress!, stride: width * 4, width: width, height: height) }
    }
    precondition(contrast(pixels) == (0, 0))
    for y in 0..<height {
        for x in 0..<width {
            pixels[4 * (y * width + x)] = (x < 128 ? x : y).isMultiple(of: 2) ? 0 : 255
        }
    }
    precondition(contrast(pixels) == (255, 255))
    print("PASS  Screen pixels, Retina cursors, scaled hotspots and stripe detector")
}
