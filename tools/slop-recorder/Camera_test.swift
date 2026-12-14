import AVFoundation
import Foundation

// One-pixel horizontal color stripes disappear if the encoder route
// downsamples the chroma to 4:2:0. Keep luma and Cr constant.
func testCameraChroma(in directory: URL) async throws {
    let url = directory.appendingPathComponent("stripes.mov")
    let writer = try AVAssetWriter(outputURL: url, fileType: .mov)
    let input = AVAssetWriterInput(mediaType: .video, outputSettings: Camera.videoSettings)
    writer.add(input)
    guard writer.startWriting() else { throw RecorderError("Cannot start stripe fixture") }
    writer.startSession(atSourceTime: .zero)
    var image: CVPixelBuffer?
    let status = CVPixelBufferCreate(nil, 1920, 1080, CameraPixels.yuvs.type, nil, &image)
    guard status == kCVReturnSuccess, let image else { throw RecorderError("Cannot create yuvs buffer") }
    CVPixelBufferLockBaseAddress(image, [])
    let base = CVPixelBufferGetBaseAddress(image)!
    for y in 0..<1080 {
        let row = base.advanced(by: y * CVPixelBufferGetBytesPerRow(image)).assumingMemoryBound(to: UInt8.self)
        for x in stride(from: 0, to: 3840, by: 4) {
            row[x] = 128
            row[x + 1] = y.isMultiple(of: 2) ? 80 : 176
            row[x + 2] = 128
            row[x + 3] = 128
        }
    }
    CVPixelBufferUnlockBaseAddress(image, [])
    var format: CMVideoFormatDescription?
    precondition(CMVideoFormatDescriptionCreateForImageBuffer(allocator: nil, imageBuffer: image,
        formatDescriptionOut: &format) == noErr)
    var timing = CMSampleTimingInfo(duration: CMTime(value: 1, timescale: 30),
                                    presentationTimeStamp: .zero, decodeTimeStamp: .invalid)
    var frame: CMSampleBuffer?
    precondition(CMSampleBufferCreateReadyWithImageBuffer(allocator: nil, imageBuffer: image,
        formatDescription: format!, sampleTiming: &timing, sampleBufferOut: &frame) == noErr)
    guard input.append(frame!) else { throw writer.error ?? RecorderError("ProRes rejected yuvs") }
    input.markAsFinished()
    await writer.finishWriting()
    guard writer.status == .completed else { throw writer.error ?? RecorderError("ProRes encoding failed") }
}
