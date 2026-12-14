import AppKit
import ScreenCaptureKit

// Cursor positions, click positions, image sizes and hotspots all use movie pixels.
struct ScreenGeometry: Codable, Equatable {
    let bounds: CGRect
    let width: Int
    let height: Int

    init(display: SCDisplay) {
        let filter = SCContentFilter(display: display, excludingWindows: [])
        self.init(bounds: display.frame, backingScale: CGFloat(filter.pointPixelScale),
                  logical: ProcessInfo.processInfo.environment["SLOP_LOGICAL"] == "1")
    }

    init(bounds: CGRect, backingScale: CGFloat, logical: Bool = false) {
        self.bounds = bounds
        let maxWidth: CGFloat = bounds.width >= bounds.height ? 3840 : 2160
        let maxHeight: CGFloat = bounds.width >= bounds.height ? 2160 : 3840
        let factor = min(logical ? 1 : max(1, backingScale), maxWidth / bounds.width, maxHeight / bounds.height)
        width = max(2, Int(bounds.width * factor / 2) * 2)
        height = max(2, Int(bounds.height * factor / 2) * 2)
    }

    var scaleX: CGFloat { CGFloat(width) / bounds.width }
    var scaleY: CGFloat { CGFloat(height) / bounds.height }

    func position(_ p: CGPoint) -> CGPoint {
        CGPoint(x: (p.x - bounds.minX) * scaleX, y: (p.y - bounds.minY) * scaleY)
    }

    func hotspot(_ p: CGPoint) -> CGPoint {
        CGPoint(x: p.x * scaleX, y: p.y * scaleY)
    }

    func cursor(_ image: NSImage) -> NSBitmapImageRep? {
        let w = max(1, Int((image.size.width * scaleX).rounded()))
        let h = max(1, Int((image.size.height * scaleY).rounded()))
        let reps = image.representations.compactMap { $0 as? NSBitmapImageRep }
        if let exact = reps.first(where: { $0.pixelsWide == w && $0.pixelsHigh == h }) { return exact }

        // Custom cursors may only supply one bitmap size.
        guard let original = reps.max(by: { $0.pixelsWide < $1.pixelsWide })?.cgImage,
              let context = CGContext(data: nil, width: w, height: h, bitsPerComponent: 8, bytesPerRow: 0,
                                      space: CGColorSpaceCreateDeviceRGB(),
                                      bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue) else { return nil }
        context.interpolationQuality = .high
        context.draw(original, in: CGRect(x: 0, y: 0, width: w, height: h))
        guard let result = context.makeImage() else { return nil }
        return NSBitmapImageRep(cgImage: result)
    }
}
