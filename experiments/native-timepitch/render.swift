import AVFoundation
import Foundation

func fail(_ message: String) -> Never {
    FileHandle.standardError.write((message + "\n").data(using: .utf8)!)
    exit(1)
}

guard CommandLine.arguments.count >= 5 else {
    fail("usage: render <in> <out> <speed> <key>")
}
let inURL = URL(fileURLWithPath: CommandLine.arguments[1])
let outURL = URL(fileURLWithPath: CommandLine.arguments[2])
let speed = Float(CommandLine.arguments[3]) ?? 1
let key = Float(CommandLine.arguments[4]) ?? 0

let input: AVAudioFile
do {
    input = try AVAudioFile(forReading: inURL)
} catch {
    fail("open input failed: \(error)")
}

let engine = AVAudioEngine()
let player = AVAudioPlayerNode()
let timePitch = AVAudioUnitTimePitch()
timePitch.rate = max(0.5, min(2.0, speed))
timePitch.pitch = key * 100
engine.attach(player)
engine.attach(timePitch)

let format = input.processingFormat
engine.connect(player, to: timePitch, format: format)
engine.connect(timePitch, to: engine.mainMixerNode, format: format)

do {
    try engine.enableManualRenderingMode(.offline, format: format,
                                         maximumFrameCount: 4096)
    try engine.start()
} catch {
    fail("start offline engine failed: \(error)")
}

let outputSettings: [String: Any] = [
    AVFormatIDKey: kAudioFormatLinearPCM,
    AVSampleRateKey: format.sampleRate,
    AVNumberOfChannelsKey: format.channelCount,
    AVLinearPCMBitDepthKey: 16,
    AVLinearPCMIsFloatKey: false,
    AVLinearPCMIsBigEndianKey: false,
    AVLinearPCMIsNonInterleaved: false,
]
let output: AVAudioFile
do {
    output = try AVAudioFile(forWriting: outURL, settings: outputSettings)
} catch {
    fail("open output failed: \(error)")
}

guard let buffer = AVAudioPCMBuffer(pcmFormat: engine.manualRenderingFormat,
                                    frameCapacity: 4096) else {
    fail("create render buffer failed")
}

player.scheduleFile(input, at: nil)
player.play()

var total: AVAudioFramePosition = 0
let expected = Double(input.length) / Double(max(0.5, speed))
let maxFrames = AVAudioFramePosition(expected + format.sampleRate * 0.5)
while total < maxFrames {
    do {
        let status = try engine.renderOffline(4096, to: buffer)
        switch status {
        case .success:
            if buffer.frameLength == 0 { break }
            try output.write(from: buffer)
            total += AVAudioFramePosition(buffer.frameLength)
        case .insufficientDataFromInputNode:
            continue
        case .cannotDoInCurrentContext:
            continue
        case .error:
            fail("offline render failed")
        @unknown default:
            fail("unknown render status")
        }
    } catch {
        fail("render/write failed: \(error)")
    }
}
print("wrote \(outURL.path) frames=\(total) rate=\(format.sampleRate)")
