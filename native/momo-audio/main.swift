import AVFoundation
import CoreFoundation
import Foundation

final class MomoAudio {
    private let engine = AVAudioEngine()
    private let player = AVAudioPlayerNode()
    private let timePitch = AVAudioUnitTimePitch()
    private let state = DispatchQueue(label: "local.momo.audio.state")

    private var file: AVAudioFile?
    private var playbackFormat: AVAudioFormat?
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
    private var activeLoadID: Int?
    private var sequence = 0
    private var observedEngineRunning = false
    private var stoppedV1 = false
    private var needsScheduleV1 = false
    private var waitingForEndV1 = false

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
        // The render timestamp can precede the scheduled start just after play().
        let rendered = Double(max(0, playerTime.sampleTime)) / rate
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

    private func statusLocked() -> [String: Any] {
        return [
            "ok": true,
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
        waitingForEndV1 = false
        needsScheduleV1 = false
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
        waitingForEndV1 = true
        let completion: (AVAudioPlayerNodeCompletionCallbackType) -> Void = { [weak self] _ in
            guard let self else { return }
            self.state.async {
                guard token == self.scheduleToken, self.waitingForEndV1, !self.stoppedV1 else { return }
                if !self.engine.isRunning {
                    self.observeEngineV1Locked()
                    return
                }
                self.waitingForEndV1 = false
                self.ended = true
                self.playing = false
                self.pausedPosition = self.duration
                self.keepAwakeLocked(false)
                self.emitEventV1Locked("ended", snapshot: self.v1SnapshotLocked())
            }
        }
        player.scheduleSegment(f, startingFrame: start,
                               frameCount: AVAudioFrameCount(remaining), at: nil,
                               completionCallbackType: .dataPlayedBack, completionHandler: completion)
    }

    private func loadLocked(_ path: String?) -> [String: Any] {
        scheduleToken += 1
        waitingForEndV1 = false
        needsScheduleV1 = false
        loopActive = false
        loopBuffer = nil
        loopStart = 0
        loopEnd = 0
        loopLeadIn = 0
        player.stop()
        playing = false
        ended = false
        pausedPosition = 0
        segmentStart = 0
        keepAwakeLocked(false)
        guard let path else {
            file = nil
            duration = 0
            return ["ok": false, "error": "missing path"]
        }
        do {
            let f = try AVAudioFile(forReading: URL(fileURLWithPath: path))
            file = f
            duration = Double(f.length) / f.processingFormat.sampleRate
            // Loop buffers are read in the file's format and must match the player node.
            let format = f.processingFormat
            if playbackFormat != format || !engine.isRunning {
                if engine.isRunning { engine.stop() }
                if playbackFormat != nil {
                    engine.disconnectNodeOutput(player)
                    engine.disconnectNodeOutput(timePitch)
                }
                engine.connect(player, to: timePitch, format: format)
                engine.connect(timePitch, to: engine.mainMixerNode, format: format)
                playbackFormat = format
                try ensureEngineLocked()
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
            if ended || pausedPosition >= duration {
                scheduleLocked(0)
            } else if needsScheduleV1 {
                scheduleLocked(pausedPosition)
            }
            if duration == 0 { return statusLocked() }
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
        if wasPlaying && !ended {
            do {
                try ensureEngineLocked()
                player.play()
                playing = true
                ended = false
                keepAwakeLocked(true)
            } catch {
                playing = false
                keepAwakeLocked(false)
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
        waitingForEndV1 = false
        needsScheduleV1 = false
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
        if wasPlaying && !ended {
            do {
                try ensureEngineLocked()
                player.play()
                playing = true
                keepAwakeLocked(true)
            } catch {
                playing = false
                keepAwakeLocked(false)
                return ["ok": false, "error": String(describing: error)]
            }
        }
        return statusLocked()
    }

    private func stopLocked() -> [String: Any] {
        scheduleToken += 1
        waitingForEndV1 = false
        needsScheduleV1 = file != nil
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
        stoppedV1 = true
        scheduleToken += 1
        player.stop()
        playing = false
        loopActive = false
        loopBuffer = nil
        keepAwakeLocked(false)
        engine.stop()
    }

    private func v1SnapshotLocked(_ result: [String: Any]? = nil) -> [String: Any] {
        var snapshot = result ?? statusLocked()
        snapshot.removeValue(forKey: "ok")
        return snapshot
    }

    // Commands, callbacks, and the timer all write from the state queue. The
    // snapshot and its position in the stream cannot be separated by a command.
    private func emitV1Locked(_ type: String, fields: [String: Any]) {
        dispatchPrecondition(condition: .onQueue(state))
        var frame = fields
        frame["v"] = 1
        frame["type"] = type
        frame["seq"] = sequence + 1
        frame["load_id"] = (activeLoadID as Any?) ?? NSNull()
        guard JSONSerialization.isValidJSONObject(frame),
              var data = try? JSONSerialization.data(withJSONObject: frame) else {
            fputs("native audio could not encode a v1 frame\n", stderr)
            exit(1)
        }
        sequence += 1
        data.append(0x0A)
        do {
            // FileHandle writes directly to the pipe without stdio buffering.
            try FileHandle.standardOutput.write(contentsOf: data)
        } catch {
            fputs("native audio could not write a v1 frame\n", stderr)
            exit(1)
        }
    }

    private func emitEventV1Locked(_ name: String, snapshot: [String: Any],
                                   extra: [String: Any] = [:]) {
        var frame = snapshot
        frame["event"] = name
        frame.merge(extra) { _, new in new }
        emitV1Locked("event", fields: frame)
    }

    private func observeEngineV1Locked() {
        let running = engine.isRunning
        guard running != observedEngineRunning else { return }
        observedEngineRunning = running
        let interrupted = !running && playing
        if !running {
            pausedPosition = currentLocked()
            scheduleToken += 1
            waitingForEndV1 = false
            needsScheduleV1 = file != nil
            player.stop()
            playing = false
            loopActive = false
            loopBuffer = nil
            keepAwakeLocked(false)
        }
        let snapshot = v1SnapshotLocked()
        emitEventV1Locked("engine", snapshot: snapshot, extra: ["running": running])
        if interrupted {
            emitEventV1Locked("error", snapshot: snapshot,
                              extra: ["code": "native_engine_stopped", "error": "audio engine stopped"])
        }
    }

    private func publicErrorV1(_ error: Any?, command: String) -> String {
        switch error as? String {
        case "not loaded": return "not loaded"
        case "loop too short": return "loop too short"
        case "loop buffer failed": return "loop buffer failed"
        case "loop lead-in failed": return "loop lead-in failed"
        case "missing path": return "missing path"
        case "unknown command": return "unknown command"
        default: return command == "load" ? "load failed" : "native audio operation failed"
        }
    }

    private func processV1Locked(_ request: [String: Any], id: Int) -> Bool {
        let command = request["cmd"] as? String ?? ""
        func number(_ key: String) -> Double? {
            guard let value = (request[key] as? NSNumber)?.doubleValue, value.isFinite else { return nil }
            return value
        }
        let result: [String: Any]
        switch command {
        case "load":
            result = loadLocked(request["path"] as? String)
            activeLoadID = result["ok"] as? Bool == true ? id : nil
        case "play": result = playLocked()
        case "pause": result = pauseLocked()
        case "seek": result = seekLocked(number("seconds") ?? 0)
        case "volume": result = setVolumeLocked(number("value") ?? 1)
        case "transform":
            // Clamp before integer conversion and cents multiplication.
            let key = Int(max(-12, min(12, number("key") ?? 0)))
            result = transformLocked(rate: number("rate") ?? 1, key: key)
        case "loop":
            result = setLoopLocked(start: number("start") ?? 0, end: number("end") ?? 0,
                                   from: number("from"))
        case "clear_loop": result = clearLoopLocked()
        case "status": result = statusLocked()
        case "stop", "quit": result = stopLocked()
        default: result = ["ok": false, "error": "unknown command"]
        }
        let ok = result["ok"] as? Bool == true
        let snapshot = v1SnapshotLocked(ok ? result : nil)
        if ok && command != "status" {
            // Command-induced engine changes are already part of this snapshot.
            observedEngineRunning = snapshot["engine"] as? Bool ?? false
            emitEventV1Locked("state", snapshot: snapshot, extra: ["cause_id": id])
        }
        var reply = snapshot
        reply["id"] = id
        reply["ok"] = ok
        if !ok { reply["error"] = publicErrorV1(result["error"], command: command) }
        emitV1Locked("reply", fields: reply)
        if command == "quit" { shutdownLocked() }
        return command == "quit"
    }

    func runV1() -> Int32 {
        let timer = DispatchSource.makeTimerSource(queue: state)
        timer.schedule(deadline: .now() + .milliseconds(250), repeating: .milliseconds(250))
        timer.setEventHandler { [weak self] in
            guard let self, !self.stoppedV1 else { return }
            self.observeEngineV1Locked()
            if self.playing {
                self.emitEventV1Locked("current", snapshot: self.v1SnapshotLocked())
            }
        }
        timer.resume()
        defer { timer.cancel() }
        while let line = readLine() {
            guard let request = (try? JSONSerialization.jsonObject(with: Data(line.utf8))) as? [String: Any],
                  let rawID = request["id"] as? NSNumber, CFGetTypeID(rawID) != CFBooleanGetTypeID(),
                  let id = Int(rawID.stringValue), id > 0 else {
                fputs("native audio received an invalid v1 request ID\n", stderr)
                shutdown()
                return 1
            }
            if state.sync(execute: { processV1Locked(request, id: id) }) { return 0 }
        }
        shutdown()
        return 0
    }

    private func shutdown() {
        state.sync { shutdownLocked() }
    }
}

let audio = MomoAudio()
exit(audio.runV1())
