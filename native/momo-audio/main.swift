import AVFoundation
import Foundation

final class MomoAudio {
    private let engine = AVAudioEngine()
    private let player = AVAudioPlayerNode()
    private let timePitch = AVAudioUnitTimePitch()
    private let state = DispatchQueue(label: "local.momo.audio.state")

    private var file: AVAudioFile?
    private var duration: Double = 0
    private var pausedPosition: Double = 0
    private var segmentStart: Double = 0
    private var playing = false
    private var ended = false
    private var volume: Double = 1
    private var rate: Double = 1
    private var pitch: Float = 0
    private var loopActive = false
    private var loopStart: Double = 0
    private var loopEnd: Double = 0
    private var loopFrom: Double = 0
    private var loopLeadIn: Double = 0
    private var loopBuffer: AVAudioPCMBuffer?
    private var scheduleToken = 0
    private var activity: NSObjectProtocol?

    init() {
        engine.attach(player)
        engine.attach(timePitch)
        timePitch.rate = 1
        timePitch.pitch = 0
        engine.mainMixerNode.outputVolume = Float(volume)
    }

    private func keepAwakeLocked(_ on: Bool) {
        if on, activity == nil {
            activity = ProcessInfo.processInfo.beginActivity(
                options: .userInitiatedAllowingIdleSystemSleep,
                reason: "Momo audio playback")
        } else if !on, let a = activity {
            ProcessInfo.processInfo.endActivity(a)
            activity = nil
        }
    }

    private func currentLocked() -> Double {
        guard playing else { return pausedPosition }
        guard let nodeTime = player.lastRenderTime,
              let playerTime = player.playerTime(forNodeTime: nodeTime) else {
            return pausedPosition
        }
        let rate = playerTime.sampleRate > 0
            ? playerTime.sampleRate
            : (file?.processingFormat.sampleRate ?? 0)
        guard rate > 0 else { return pausedPosition }
        let rendered = Double(playerTime.sampleTime) / rate
        if loopActive {
            if loopLeadIn > 0.001 && rendered < loopLeadIn {
                return min(loopEnd, loopFrom + rendered)
            }
            let after = max(0, rendered - loopLeadIn)
            let span = max(0.001, loopEnd - loopStart)
            let within = after.truncatingRemainder(dividingBy: span)
            return min(loopEnd, loopStart + within)
        }
        return min(duration, max(0, segmentStart + rendered))
    }

    private func statusLocked(ok: Bool = true) -> [String: Any] {
        var d: [String: Any] = [
            "ok": ok,
            "state": playing ? "playing" : (ended ? "ended" : "paused"),
            "current": currentLocked(),
            "duration": duration,
            "volume": volume,
            "rate": rate,
            "pitch": pitch,
            "loop": loopActive,
            "loop_start": loopStart,
            "loop_end": loopEnd,
            "ended": ended,
            "engine": engine.isRunning,
        ]
        if let f = file { d["path"] = f.url.path }
        return d
    }

    private func ensureEngineLocked() throws {
        if !engine.isRunning {
            engine.prepare()
            try engine.start()
        }
    }

    private func scheduleLocked(_ at: Double) {
        guard let f = file else { return }
        loopActive = false
        loopBuffer = nil
        scheduleToken += 1
        let token = scheduleToken
        player.stop()
        let rate = f.processingFormat.sampleRate
        let start = AVAudioFramePosition(max(0, min(duration, at)) * rate)
        let remaining = f.length - start
        guard remaining > 0 else {
            segmentStart = duration
            pausedPosition = duration
            ended = true
            playing = false
            keepAwakeLocked(false)
            return
        }
        segmentStart = at
        pausedPosition = at
        ended = false
        player.scheduleSegment(f, startingFrame: start,
                               frameCount: AVAudioFrameCount(remaining),
                               at: nil) { [weak self] in
            guard let self else { return }
            self.state.async {
                guard token == self.scheduleToken else { return }
                self.ended = true
                self.playing = false
                self.pausedPosition = self.duration
                self.keepAwakeLocked(false)
            }
        }
    }

    private func loadLocked(_ path: String) -> [String: Any] {
        player.stop()
        playing = false
        ended = false
        pausedPosition = 0
        segmentStart = 0
        keepAwakeLocked(false)
        do {
            let f = try AVAudioFile(forReading: URL(fileURLWithPath: path))
            file = f
            duration = Double(f.length) / f.processingFormat.sampleRate
            if !engine.isRunning {
                engine.connect(player, to: timePitch, format: f.processingFormat)
                engine.connect(timePitch, to: engine.mainMixerNode,
                               format: f.processingFormat)
                engine.prepare()
                try engine.start()
            }
            rate = 1
            pitch = 0
            loopActive = false
            loopBuffer = nil
            loopLeadIn = 0
            timePitch.rate = 1
            timePitch.pitch = 0
            scheduleLocked(0)
            return statusLocked()
        } catch {
            file = nil
            duration = 0
            return ["ok": false, "error": String(describing: error)]
        }
    }

    private func playLocked() -> [String: Any] {
        guard file != nil else { return ["ok": false, "error": "not loaded"] }
        do {
            try ensureEngineLocked()
            if ended || pausedPosition >= duration { scheduleLocked(0) }
            if !playing {
                player.play()
                playing = true
                ended = false
                keepAwakeLocked(true)
            }
            return statusLocked()
        } catch {
            return ["ok": false, "error": String(describing: error)]
        }
    }

    private func pauseLocked() -> [String: Any] {
        pausedPosition = currentLocked()
        playing = false
        player.pause()
        keepAwakeLocked(false)
        return statusLocked()
    }

    private func seekLocked(_ seconds: Double) -> [String: Any] {
        guard file != nil else { return ["ok": false, "error": "not loaded"] }
        let wasPlaying = playing
        let t = max(0, min(duration, seconds))
        scheduleLocked(t)
        if wasPlaying {
            do {
                try ensureEngineLocked()
                player.play()
                playing = true
                ended = false
                keepAwakeLocked(true)
            } catch {
                return ["ok": false, "error": String(describing: error)]
            }
        } else {
            playing = false
            pausedPosition = t
        }
        return statusLocked()
    }

    private func setVolumeLocked(_ v: Double) -> [String: Any] {
        volume = max(0, min(1, v))
        engine.mainMixerNode.outputVolume = Float(volume)
        return statusLocked()
    }

    private func transformLocked(rate r: Double, key: Int) -> [String: Any] {
        rate = max(0.5, min(1.25, r))
        pitch = Float(max(-1200, min(1200, key * 100)))
        timePitch.rate = Float(rate)
        timePitch.pitch = pitch
        return statusLocked()
    }

    private func setLoopLocked(start: Double, end: Double, from: Double?) -> [String: Any] {
        guard let f = file else { return ["ok": false, "error": "not loaded"] }
        let s = max(0, min(duration, start))
        let e = max(s + 0.05, min(duration, end))
        guard e > s else { return ["ok": false, "error": "loop too short"] }
        let rate = f.processingFormat.sampleRate

        func readBuffer(_ a: Double, _ b: Double) -> AVAudioPCMBuffer? {
            let startFrame = AVAudioFramePosition(max(0, a) * rate)
            let endFrame = min(f.length, AVAudioFramePosition(max(a, b) * rate))
            let frames = endFrame - startFrame
            guard frames > 0,
                  let buffer = AVAudioPCMBuffer(pcmFormat: f.processingFormat,
                                                frameCapacity: AVAudioFrameCount(frames)) else {
                return nil
            }
            do {
                f.framePosition = startFrame
                try f.read(into: buffer, frameCount: AVAudioFrameCount(frames))
                return buffer
            } catch {
                return nil
            }
        }

        guard let buffer = readBuffer(s, e) else {
            return ["ok": false, "error": "loop buffer failed"]
        }
        let fromValue = max(0, min(duration, from ?? s))
        let leadDuration = fromValue < e ? e - fromValue : 0
        let lead = leadDuration > 0.001 ? readBuffer(fromValue, e) : nil
        if leadDuration > 0.001 && lead == nil {
            return ["ok": false, "error": "loop lead-in failed"]
        }

        let wasPlaying = playing
        scheduleToken += 1
        player.stop()
        loopStart = s
        loopEnd = e
        loopFrom = fromValue < e ? fromValue : s
        loopLeadIn = leadDuration > 0.001 ? leadDuration : 0
        loopBuffer = buffer
        pausedPosition = loopFrom
        ended = false
        loopActive = true
        if let lead {
            player.scheduleBuffer(lead, at: nil, options: [], completionHandler: nil)
        }
        player.scheduleBuffer(buffer, at: nil, options: .loops, completionHandler: nil)
        if wasPlaying {
            player.play()
            playing = true
            keepAwakeLocked(true)
        } else {
            playing = false
        }
        return statusLocked()
    }

    private func clearLoopLocked() -> [String: Any] {
        guard loopActive else { return statusLocked() }
        let wasPlaying = playing
        let pos = currentLocked()
        loopActive = false
        loopBuffer = nil
        loopLeadIn = 0
        scheduleLocked(pos)
        if wasPlaying {
            do {
                try ensureEngineLocked()
                player.play()
                playing = true
                keepAwakeLocked(true)
            } catch {
                return ["ok": false, "error": String(describing: error)]
            }
        }
        return statusLocked()
    }

    private func stopLocked() -> [String: Any] {
        player.stop()
        playing = false
        loopActive = false
        loopBuffer = nil
        loopLeadIn = 0
        pausedPosition = 0
        segmentStart = 0
        ended = false
        keepAwakeLocked(false)
        return statusLocked()
    }

    private func shutdownLocked() {
        player.stop()
        playing = false
        loopActive = false
        loopBuffer = nil
        keepAwakeLocked(false)
        engine.stop()
    }

    func load(path: String) -> [String: Any] {
        state.sync { loadLocked(path) }
    }

    func play() -> [String: Any] {
        state.sync { playLocked() }
    }

    func pause() -> [String: Any] {
        state.sync { pauseLocked() }
    }

    func seek(_ seconds: Double) -> [String: Any] {
        state.sync { seekLocked(seconds) }
    }

    func setVolume(_ v: Double) -> [String: Any] {
        state.sync { setVolumeLocked(v) }
    }

    func transform(rate: Double, key: Int) -> [String: Any] {
        state.sync { transformLocked(rate: rate, key: key) }
    }

    func setLoop(start: Double, end: Double, from: Double?) -> [String: Any] {
        state.sync { setLoopLocked(start: start, end: end, from: from) }
    }

    func clearLoop() -> [String: Any] {
        state.sync { clearLoopLocked() }
    }

    func status() -> [String: Any] {
        state.sync { statusLocked() }
    }

    func stop() -> [String: Any] {
        state.sync { stopLocked() }
    }

    func shutdown() {
        state.sync { shutdownLocked() }
    }
}

func emit(_ obj: [String: Any]) {
    guard let data = try? JSONSerialization.data(withJSONObject: obj),
          let text = String(data: data, encoding: .utf8) else { return }
    print(text)
    fflush(stdout)
}

let audio = MomoAudio()

if CommandLine.arguments.count >= 3 && CommandLine.arguments[1] == "play" {
    let load = audio.load(path: CommandLine.arguments[2])
    emit(load)
    if load["ok"] as? Bool == true {
        emit(audio.play())
        while true {
            Thread.sleep(forTimeInterval: 0.25)
            let st = audio.status()
            if st["ended"] as? Bool == true {
                emit(st)
                break
            }
        }
    }
    audio.shutdown()
    exit(0)
}

while let line = readLine() {
    guard let data = line.data(using: .utf8),
          let obj = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
          let cmd = obj["cmd"] as? String else {
        emit(["ok": false, "error": "bad json"])
        continue
    }
    let requestId = obj["id"] as? NSNumber
    func reply(_ payload: [String: Any]) {
        var out = payload
        if let requestId { out["id"] = requestId }
        emit(out)
    }
    switch cmd {
    case "load":
        guard let path = obj["path"] as? String else {
            reply(["ok": false, "error": "missing path"]); continue
        }
        reply(audio.load(path: path))
    case "play":
        reply(audio.play())
    case "pause":
        reply(audio.pause())
    case "seek":
        reply(audio.seek((obj["seconds"] as? NSNumber)?.doubleValue ?? 0))
    case "volume":
        reply(audio.setVolume((obj["value"] as? NSNumber)?.doubleValue ?? 1))
    case "transform":
        reply(audio.transform(rate: (obj["rate"] as? NSNumber)?.doubleValue ?? 1,
                              key: (obj["key"] as? NSNumber)?.intValue ?? 0))
    case "loop":
        reply(audio.setLoop(start: (obj["start"] as? NSNumber)?.doubleValue ?? 0,
                            end: (obj["end"] as? NSNumber)?.doubleValue ?? 0,
                            from: (obj["from"] as? NSNumber)?.doubleValue))
    case "clear_loop":
        reply(audio.clearLoop())
    case "status":
        reply(audio.status())
    case "stop":
        reply(audio.stop())
    case "quit":
        reply(audio.stop())
        audio.shutdown()
        exit(0)
    default:
        reply(["ok": false, "error": "unknown command"])
    }
}
audio.shutdown()
