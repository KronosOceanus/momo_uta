import AVFoundation
import AudioToolbox
import CoreMedia
import Darwin
import Foundation

private enum MediaFailure: Error {
    case inputMissing
    case unsupportedFormat
    case noAudioTrack
    case decodeFailed
    case outputFailed
    case invalidArgs
    case cancelled
    case consumerClosed

    var code: String {
        switch self {
        case .inputMissing: return "input_missing"
        case .unsupportedFormat: return "unsupported_format"
        case .noAudioTrack: return "no_audio_track"
        case .decodeFailed: return "decode_failed"
        case .outputFailed: return "output_failed"
        case .invalidArgs: return "invalid_args"
        case .cancelled: return "cancelled"
        case .consumerClosed: return "consumer_closed"
        }
    }

    var message: String {
        switch self {
        case .inputMissing: return "Input file is missing or unreadable"
        case .unsupportedFormat: return "Media type or audio codec is unsupported"
        case .noAudioTrack: return "Input contains no audio track"
        case .decodeFailed: return "Audio decoding failed"
        case .outputFailed: return "Media output failed"
        case .invalidArgs: return "Invalid command arguments"
        case .cancelled: return "Media decoding was cancelled"
        case .consumerClosed: return "PCM consumer closed the output pipe"
        }
    }
}

private struct ErrorLine: Encodable {
    let error: String
    let message: String
    let diagnostic: String?
}

private var lastDiagnostic: String?

private func recordDiagnostic(_ error: Error?) {
    guard let error else { return }
    let nsError = error as NSError
    let allowed = Set([AVFoundationErrorDomain, NSOSStatusErrorDomain,
                       NSCocoaErrorDomain, NSURLErrorDomain])
    let domain = allowed.contains(nsError.domain) ? nsError.domain : "OtherErrorDomain"
    lastDiagnostic = "\(domain):\(nsError.code)"
}

private struct ProbeLine: Encodable {
    let duration: Double
    let sampleRate: Double
    let channels: Int
}

private struct Options {
    let mode: String
    let input: URL
    let output: URL?
    let rate: Int
    let channels: Int
    let bits: Int
}

private final class TerminationHandler {
    private let lock = NSLock()
    private var wasCancelled = false
    private let source: DispatchSourceSignal

    init() {
        signal(SIGTERM, SIG_IGN)
        source = DispatchSource.makeSignalSource(signal: SIGTERM,
                                                  queue: DispatchQueue(label: "momo-media.signal"))
        source.setEventHandler { [weak self] in
            guard let self else { return }
            self.lock.lock()
            self.wasCancelled = true
            self.lock.unlock()
        }
        source.resume()
    }

    func check() throws {
        lock.lock()
        let cancelled = wasCancelled
        lock.unlock()
        if cancelled { throw MediaFailure.cancelled }
    }

    deinit { source.cancel() }
}

private func writeAll(_ fd: Int32, _ data: Data,
                      termination: TerminationHandler? = nil) throws {
    try data.withUnsafeBytes { raw in
        guard let base = raw.baseAddress else { return }
        var offset = 0
        while offset < raw.count {
            if fd == STDOUT_FILENO { try termination?.check() }
            let count = Darwin.write(fd, base.advanced(by: offset), raw.count - offset)
            if count < 0 {
                if errno == EINTR { continue }
                if fd == STDOUT_FILENO && errno == EPIPE { throw MediaFailure.consumerClosed }
                if fd == STDOUT_FILENO && (errno == EAGAIN || errno == EWOULDBLOCK) {
                    var descriptor = pollfd(fd: fd, events: Int16(POLLOUT), revents: 0)
                    let ready = Darwin.poll(&descriptor, 1, 50)
                    if ready < 0 && errno != EINTR { throw MediaFailure.outputFailed }
                    if descriptor.revents & Int16(POLLERR | POLLHUP | POLLNVAL) != 0 {
                        throw MediaFailure.consumerClosed
                    }
                    continue
                }
                throw MediaFailure.outputFailed
            }
            if count == 0 { throw MediaFailure.outputFailed }
            offset += count
        }
    }
}

private func parseInt(_ value: String?) -> Int? {
    guard let value, let result = Int(value) else { return nil }
    return result
}

private func parseOptions(_ args: [String]) throws -> Options {
    guard let mode = args.first, mode == "pcm" || mode == "wav" else {
        throw MediaFailure.invalidArgs
    }
    var values: [String: String] = [:]
    var index = 1
    while index < args.count {
        let key = args[index]
        guard key.hasPrefix("--"), index + 1 < args.count,
              values[key] == nil else { throw MediaFailure.invalidArgs }
        values[key] = args[index + 1]
        index += 2
    }
    guard let inputValue = values["--input"], !inputValue.isEmpty,
          let rate = parseInt(values["--rate"]), (8_000...192_000).contains(rate),
          let channels = parseInt(values["--channels"]), [1, 2].contains(channels) else {
        throw MediaFailure.invalidArgs
    }
    let output = values["--output"].map { URL(fileURLWithPath: $0).standardizedFileURL }
    let bits = parseInt(values["--bits"]) ?? 16
    if mode == "pcm" {
        guard channels == 1, values["--format"] == "s16le", output == nil,
              values["--bits"] == nil else { throw MediaFailure.invalidArgs }
    } else {
        guard output != nil, bits == 16, values["--format"] == nil else {
            throw MediaFailure.invalidArgs
        }
    }
    let input = URL(fileURLWithPath: inputValue).standardizedFileURL
    guard input.isFileURL else { throw MediaFailure.invalidArgs }
    return Options(mode: mode, input: input, output: output, rate: rate,
                   channels: channels, bits: bits)
}

private func parseProbeInput(_ args: [String]) throws -> URL {
    guard args.count == 2, args[0] == "--input", !args[1].isEmpty else {
        throw MediaFailure.invalidArgs
    }
    let input = URL(fileURLWithPath: args[1]).standardizedFileURL
    guard input.isFileURL,
          let attributes = try? FileManager.default.attributesOfItem(atPath: input.path),
          (attributes[.type] as? FileAttributeType) == .typeRegular,
          access(input.path, R_OK) == 0 else { throw MediaFailure.inputMissing }
    return input
}

private func probe(_ input: URL) throws -> Data {
    let asset = AVURLAsset(url: input)
    let termination = TerminationHandler()
    let tracks = try audioTracks(in: asset, termination: termination)
    guard let track = tracks.first else { throw MediaFailure.noAudioTrack }
    let seconds = CMTimeGetSeconds(asset.duration)
    guard seconds.isFinite, seconds > 0,
          let rawDescription = track.formatDescriptions.first else {
        throw MediaFailure.decodeFailed
    }
    let description = rawDescription as! CMFormatDescription
    guard let stream = CMAudioFormatDescriptionGetStreamBasicDescription(description) else {
        throw MediaFailure.decodeFailed
    }
    let asbd = stream.pointee
    let channels = Int(asbd.mChannelsPerFrame)
    guard asbd.mSampleRate.isFinite, asbd.mSampleRate > 0, channels > 0 else {
        throw MediaFailure.decodeFailed
    }
    var data = try JSONEncoder().encode(ProbeLine(duration: seconds,
                                                  sampleRate: asbd.mSampleRate,
                                                  channels: channels))
    data.append(0x0A)
    return data
}

private func knownUnsupported(_ error: Error?) -> Bool {
    guard let error else { return false }
    recordDiagnostic(error)
    let nsError = error as NSError
    if nsError.domain == AVFoundationErrorDomain {
        return nsError.code == AVError.decoderNotFound.rawValue
    }
    if let underlying = nsError.userInfo[NSUnderlyingErrorKey] as? Error {
        return knownUnsupported(underlying)
    }
    return false
}

private func audioTracks(in asset: AVURLAsset,
                         termination: TerminationHandler? = nil) throws -> [AVAssetTrack] {
    let semaphore = DispatchSemaphore(value: 0)
    asset.loadValuesAsynchronously(forKeys: ["tracks"]) { semaphore.signal() }
    while semaphore.wait(timeout: .now() + .milliseconds(50)) == .timedOut {
        try termination?.check()
    }
    try termination?.check()
    var error: NSError?
    switch asset.statusOfValue(forKey: "tracks", error: &error) {
    case .loaded:
        return asset.tracks(withMediaType: .audio)
    case .cancelled:
        throw MediaFailure.cancelled
    case .failed:
        if knownUnsupported(error) { throw MediaFailure.unsupportedFormat }
        recordDiagnostic(error)
        throw MediaFailure.decodeFailed
    default:
        recordDiagnostic(error)
        throw MediaFailure.decodeFailed
    }
}

private func failureForReader(_ reader: AVAssetReader, allowUnsupported: Bool = false) -> MediaFailure {
    if reader.status == .cancelled { return .cancelled }
    recordDiagnostic(reader.error)
    if allowUnsupported && knownUnsupported(reader.error) { return .unsupportedFormat }
    return .decodeFailed
}

private func appendLE<T: FixedWidthInteger>(_ value: T, to data: inout Data) {
    var little = value.littleEndian
    withUnsafeBytes(of: &little) { data.append(contentsOf: $0) }
}

private func convertChannels(_ input: Data, frames: Int, sourceChannels: Int,
                             targetChannels: Int, gain: Double = 1) throws -> Data {
    guard frames > 0, [1, 2].contains(sourceChannels), [1, 2].contains(targetChannels),
          gain.isFinite, gain > 0, input.count == frames * sourceChannels * 2 else {
        throw MediaFailure.decodeFailed
    }
    if sourceChannels == targetChannels && gain == 1 { return input }
    var output = Data(capacity: frames * targetChannels * 2)
    func scaled(_ sample: Int16) -> Int16 {
        Int16(max(-32_768, min(32_767, Int((Double(sample) * gain).rounded()))))
    }
    let status = input.withUnsafeBytes { raw -> Bool in
        guard raw.count == input.count else { return false }
        for frame in 0..<frames {
            let firstOffset = frame * sourceChannels * 2
            let first = Int16(littleEndian: raw.loadUnaligned(fromByteOffset: firstOffset,
                                                              as: Int16.self))
            if sourceChannels == 1 && targetChannels == 2 {
                appendLE(scaled(first), to: &output)
                appendLE(scaled(first), to: &output)
            } else if sourceChannels == 2 && targetChannels == 1 {
                let second = Int16(littleEndian: raw.loadUnaligned(fromByteOffset: firstOffset + 2,
                                                                   as: Int16.self))
                let mixed = Int16((Int32(first) + Int32(second)) / 2)
                appendLE(scaled(mixed), to: &output)
            } else if sourceChannels == 2 && targetChannels == 2 {
                let second = Int16(littleEndian: raw.loadUnaligned(fromByteOffset: firstOffset + 2,
                                                                   as: Int16.self))
                appendLE(scaled(first), to: &output)
                appendLE(scaled(second), to: &output)
            }
        }
        return true
    }
    guard status else { throw MediaFailure.decodeFailed }
    return output
}

private func wavHeader(rate: Int, channels: Int, dataBytes: UInt64) throws -> Data {
    guard dataBytes <= UInt64(UInt32.max) - 36,
          rate <= Int(UInt32.max), channels <= Int(UInt16.max) else {
        throw MediaFailure.outputFailed
    }
    let byteRate = rate * channels * 2
    guard byteRate <= Int(UInt32.max) else { throw MediaFailure.outputFailed }
    var header = Data()
    header.append(contentsOf: Array("RIFF".utf8))
    appendLE(UInt32(dataBytes + 36), to: &header)
    header.append(contentsOf: Array("WAVEfmt ".utf8))
    appendLE(UInt32(16), to: &header)
    appendLE(UInt16(1), to: &header)
    appendLE(UInt16(channels), to: &header)
    appendLE(UInt32(rate), to: &header)
    appendLE(UInt32(byteRate), to: &header)
    appendLE(UInt16(channels * 2), to: &header)
    appendLE(UInt16(16), to: &header)
    header.append(contentsOf: Array("data".utf8))
    appendLE(UInt32(dataBytes), to: &header)
    return header
}

private func temporaryFile(for output: URL) throws -> (fd: Int32, path: String) {
    let parent = output.deletingLastPathComponent()
    var isDirectory: ObjCBool = false
    guard FileManager.default.fileExists(atPath: parent.path, isDirectory: &isDirectory),
          isDirectory.boolValue,
          !FileManager.default.fileExists(atPath: output.path) else {
        throw MediaFailure.outputFailed
    }
    var template = Array(parent.appendingPathComponent(".\(output.lastPathComponent).tmp-XXXXXX").path.utf8CString)
    let fd = mkstemp(&template)
    guard fd >= 0 else { throw MediaFailure.outputFailed }
    _ = fchmod(fd, mode_t(S_IRUSR | S_IWUSR))
    return (fd, String(cString: template))
}

private func publishNoReplace(tempPath: String, output: URL) throws {
    let result = tempPath.withCString { source in
        output.path.withCString { destination in
            renamex_np(source, destination, UInt32(RENAME_EXCL))
        }
    }
    guard result == 0 else { throw MediaFailure.outputFailed }
}

private func run(_ options: Options) throws {
    let termination = TerminationHandler()
    guard let attributes = try? FileManager.default.attributesOfItem(atPath: options.input.path),
          (attributes[.type] as? FileAttributeType) == .typeRegular,
          access(options.input.path, R_OK) == 0 else { throw MediaFailure.inputMissing }

    let asset = AVURLAsset(url: options.input)
    let tracks = try audioTracks(in: asset, termination: termination)
    guard let track = tracks.first else { throw MediaFailure.noAudioTrack }
    guard let rawFormat = track.formatDescriptions.first else { throw MediaFailure.decodeFailed }
    let trackFormat = rawFormat as! CMFormatDescription
    guard let sourceStream = CMAudioFormatDescriptionGetStreamBasicDescription(trackFormat) else {
        throw MediaFailure.decodeFailed
    }
    let sourceChannelCount = Int(sourceStream.pointee.mChannelsPerFrame)
    guard sourceChannelCount > 0 else { throw MediaFailure.decodeFailed }
    // FFmpeg's default 5.1 downmix applies 1/(1+sqrt(2)) headroom after
    // AVFoundation's stereo matrix has summed center/surround channels.
    let multichannelGain = sourceChannelCount == 6 ? 1.0 / (1.0 + sqrt(2.0)) : 1.0
    let reader: AVAssetReader
    do {
        reader = try AVAssetReader(asset: asset)
    } catch {
        recordDiagnostic(error)
        if knownUnsupported(error) { throw MediaFailure.unsupportedFormat }
        throw MediaFailure.decodeFailed
    }
    let settings: [String: Any] = [
        AVFormatIDKey: kAudioFormatLinearPCM,
        AVSampleRateKey: options.rate,
        AVNumberOfChannelsKey: 2,
        AVLinearPCMBitDepthKey: options.bits,
        AVLinearPCMIsFloatKey: false,
        AVLinearPCMIsBigEndianKey: false,
        AVLinearPCMIsNonInterleaved: false,
    ]
    let output = AVAssetReaderTrackOutput(track: track, outputSettings: settings)
    output.alwaysCopiesSampleData = false
    guard reader.canAdd(output) else {
        recordDiagnostic(reader.error)
        if knownUnsupported(reader.error) { throw MediaFailure.unsupportedFormat }
        throw MediaFailure.decodeFailed
    }
    reader.add(output)
    try termination.check()
    if options.output == nil {
        let flags = fcntl(STDOUT_FILENO, F_GETFL)
        guard flags >= 0, fcntl(STDOUT_FILENO, F_SETFL, flags | O_NONBLOCK) == 0 else {
            throw MediaFailure.outputFailed
        }
    }
    guard reader.startReading() else { throw failureForReader(reader, allowUnsupported: true) }
    defer {
        if reader.status == .reading { reader.cancelReading() }
    }

    var outFD: Int32 = STDOUT_FILENO
    var tempPath: String?
    var shouldClose = false
    var dataBytes: UInt64 = 0
    if let outputURL = options.output {
        let temporary = try temporaryFile(for: outputURL)
        outFD = temporary.fd
        tempPath = temporary.path
        shouldClose = true
        do {
            try writeAll(outFD, wavHeader(rate: options.rate, channels: options.channels, dataBytes: 0))
        } catch {
            _ = close(outFD)
            _ = unlink(temporary.path)
            throw error
        }
    }
    defer {
        if shouldClose { _ = close(outFD) }
        if let tempPath { _ = unlink(tempPath) }
    }

    var sampleCount: Int64 = 0
    while reader.status == .reading {
        try termination.check()
        guard let sample = output.copyNextSampleBuffer() else { break }
        defer { CMSampleBufferInvalidate(sample) }
        try termination.check()
        let count = CMSampleBufferGetNumSamples(sample)
        guard count > 0, let block = CMSampleBufferGetDataBuffer(sample),
              let format = CMSampleBufferGetFormatDescription(sample),
              let stream = CMAudioFormatDescriptionGetStreamBasicDescription(format) else {
            throw MediaFailure.decodeFailed
        }
        let asbd = stream.pointee
        let sourceChannels = Int(asbd.mChannelsPerFrame)
        let flags = asbd.mFormatFlags
        guard [1, 2].contains(sourceChannels), asbd.mFormatID == kAudioFormatLinearPCM,
              asbd.mSampleRate == Double(options.rate), asbd.mBitsPerChannel == 16,
              asbd.mBytesPerFrame == UInt32(sourceChannels * 2),
              flags & kAudioFormatFlagIsSignedInteger != 0,
              flags & (kAudioFormatFlagIsFloat | kAudioFormatFlagIsBigEndian |
                       kAudioFormatFlagIsNonInterleaved) == 0,
              count <= Int.max / (sourceChannels * 2) else { throw MediaFailure.decodeFailed }
        let length = CMBlockBufferGetDataLength(block)
        guard length == count * sourceChannels * 2,
              Int64(count) <= Int64.max - sampleCount else { throw MediaFailure.decodeFailed }
        var sourceBytes = Data(count: length)
        let status = sourceBytes.withUnsafeMutableBytes { raw -> OSStatus in
            guard let base = raw.baseAddress else { return kCMBlockBufferBadPointerParameterErr }
            return CMBlockBufferCopyDataBytes(block, atOffset: 0, dataLength: length, destination: base)
        }
        guard status == kCMBlockBufferNoErr else { throw MediaFailure.decodeFailed }
        let bytes = try convertChannels(sourceBytes, frames: count,
                                        sourceChannels: sourceChannels,
                                        targetChannels: options.channels,
                                        gain: multichannelGain)
        guard UInt64(bytes.count) <= UInt64.max - dataBytes,
              options.output == nil || dataBytes + UInt64(bytes.count) <= UInt64(UInt32.max) - 36 else {
            throw MediaFailure.outputFailed
        }
        try writeAll(outFD, bytes, termination: termination)
        dataBytes += UInt64(bytes.count)
        sampleCount += Int64(count)
    }
    try termination.check()
    guard sampleCount > 0 else {
        if reader.status == .failed || reader.status == .cancelled {
            throw failureForReader(reader, allowUnsupported: true)
        }
        throw MediaFailure.decodeFailed
    }
    guard reader.status == .completed else { throw failureForReader(reader) }

    if let outputURL = options.output, let tempPath {
        try termination.check()
        let header = try wavHeader(rate: options.rate, channels: options.channels, dataBytes: dataBytes)
        guard lseek(outFD, 0, SEEK_SET) == 0 else { throw MediaFailure.outputFailed }
        try writeAll(outFD, header)
        guard fsync(outFD) == 0 else { throw MediaFailure.outputFailed }
        guard close(outFD) == 0 else { throw MediaFailure.outputFailed }
        shouldClose = false
        try publishNoReplace(tempPath: tempPath, output: outputURL)
    }
}

private func main() -> Int32 {
    signal(SIGPIPE, SIG_IGN)
    let args = Array(CommandLine.arguments.dropFirst())
    do {
        if args == ["--version"] {
            let version = MOMO_MEDIA_VERSION
            print("momo-media \(version) (\(ProcessInfo.processInfo.operatingSystemVersionString), \(architecture()))")
            return 0
        }
        if args.first == "probe" {
            try writeAll(STDOUT_FILENO, probe(parseProbeInput(Array(args.dropFirst()))))
            return 0
        }
        try run(parseOptions(args))
        return 0
    } catch let failure as MediaFailure {
        let payload = ErrorLine(error: failure.code, message: failure.message,
                                diagnostic: lastDiagnostic)
        if let data = try? JSONEncoder().encode(payload),
           var line = String(data: data, encoding: .utf8) {
            line.append("\n")
            try? writeAll(STDERR_FILENO, Data(line.utf8))
        }
        return 1
    } catch {
        recordDiagnostic(error)
        let payload = ErrorLine(error: "decode_failed", message: "Audio decoding failed",
                                diagnostic: lastDiagnostic)
        if let data = try? JSONEncoder().encode(payload),
           var line = String(data: data, encoding: .utf8) {
            line.append("\n")
            try? writeAll(STDERR_FILENO, Data(line.utf8))
        }
        return 1
    }
}

private func architecture() -> String {
    #if arch(arm64)
    return "arm64"
    #elseif arch(x86_64)
    return "x86_64"
    #else
    return "unknown"
    #endif
}

exit(main())
