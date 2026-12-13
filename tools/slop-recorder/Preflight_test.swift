import AVFoundation
import Foundation

func testPreflight(microphone: URL) async throws {
    func device(_ name: String, _ address: String, _ children: [[String: Any]] = []) -> [String: Any] {
        ["IORegistryEntryName": name, "IORegistryEntryLocation": address, "IORegistryEntryChildren": children]
    }
    let cam = device("Cam Link 4K", "20314000")
    let mic = device("MixPre-6 II", "02120000")
    let root = device("Root", "", [
        device("AppleUSBXHCITR", "20000000", [device("Hub", "20300000", [cam])]),
        device("AppleT6000USBXHCI", "02000000", [mic])
    ])
    let baseline = Setup(usb: USBPath.devices(in: root), mic: "MixPre-6 II", micRate: 44100, hdmiRate: 48000,
                         displays: ["main 1920×1080 60.00 Hz"], outerRecorder: false)
    let saved = try JSONDecoder().decode(Setup.self, from: JSONEncoder().encode(baseline))
    precondition(saved.problems.isEmpty && saved.changes(from: baseline).isEmpty)
    var moved = baseline
    moved.usb = USBPath.devices(in: device("Root", "", [
        device("AppleT6000USBXHCI", "02000000", [device("Cam Link 4K", "02130000"), mic])
    ]))
    let message = moved.changes(from: saved).joined()
    precondition(message.contains("Cam Link 4K") && message.contains("20314000") && message.contains("02130000"))
    precondition(moved.problems.contains { $0.contains("share") })
    moved.usb["Cam Link 4K"] = nil
    moved.mic = "Other"
    moved.micRate = 48000
    moved.displays = []
    moved.outerRecorder = true
    precondition(moved.problems.count == 3 && moved.changes(from: saved).count == 2)
    print("PASS  USB moves, shared controller, missing input, default mic, rates, display mode and competing recorder")

    let asset = AVURLAsset(url: microphone)
    let tracks = try await asset.loadTracks(withMediaType: .audio)
    let reader = try AVAssetReader(asset: asset)
    let output = AVAssetReaderTrackOutput(track: tracks[0], outputSettings: nil)
    reader.add(output)
    precondition(reader.startReading())
    var live = LiveMic()
    while let sample = output.copyNextSampleBuffer() { live.observe(sample) }
    precondition(!live.unsupported && live.gaps == 1 && !live.silent)
    let loop = [0, 0] + Array(1...60) + Array(1...60)
    try LiveTest.validate(loop, expectedFrames: loop.count, expectedMarkers: 120)
    do {
        try LiveTest.validate(Array(loop.dropLast(60)), expectedFrames: 62, expectedMarkers: 120)
        fatalError("Missing marker cycle passed")
    } catch is RecorderError {}
    print("PASS  Live mic gap counter and repeated marker cycles")
}
