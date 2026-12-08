import AVFoundation
import Foundation
import SwiftUI

// MARK: - Editable Draft Timeline Models (Lossless Round-Trip JSON)

struct DraftVideoClip: Identifiable {
    let id: UUID
    var track: String // "a_roll" | "b_roll"
    var filePath: String
    var inMs: Int
    var outMs: Int
    var timelineStartMs: Int
    var speed: Double
    var mute: Bool
    var manualLocked: Bool
    var raw: [String: Any]

    var fileName: String {
        URL(fileURLWithPath: filePath).lastPathComponent
    }

    var isBRoll: Bool {
        track == "b_roll"
    }

    var timelineDurationMs: Int {
        let spd = max(0.25, speed)
        return max(100, Int((Double(max(100, outMs - inMs)) / spd).rounded()))
    }

    var timelineEndMs: Int {
        timelineStartMs + timelineDurationMs
    }

    func toDict() -> [String: Any] {
        var d = raw
        d["file_path"] = filePath
        d["track"] = track
        d["in_ms"] = inMs
        d["out_ms"] = outMs
        d["timeline_start_ms"] = timelineStartMs
        d["speed"] = speed
        d["mute"] = mute
        if manualLocked {
            d["manual_locked"] = true
            d.removeValue(forKey: "srt_from")
            d.removeValue(forKey: "srt_to")
            d.removeValue(forKey: "sync_keyword")
        }
        return d
    }
}

struct DraftTextClip: Identifiable {
    let id: UUID
    var startMs: Int
    var durationMs: Int
    var text: String
    var yPos: Double
    var archetype: String
    var manualLocked: Bool
    var raw: [String: Any]

    var endMs: Int { startMs + max(300, durationMs) }

    func toDict() -> [String: Any] {
        var d = raw
        d["start_ms"] = startMs
        d["duration_ms"] = max(300, durationMs)
        d["text"] = text
        d["y_pos"] = (yPos * 1000).rounded() / 1000
        if manualLocked {
            d["manual_locked"] = true
            d.removeValue(forKey: "srt_from")
            d.removeValue(forKey: "srt_to")
            d.removeValue(forKey: "sync_keyword")
        }
        return d
    }
}

struct DraftMotionClip: Identifiable {
    let id: UUID
    var startMs: Int
    var durationMs: Int
    var template: String
    var title: String
    var yPos: Double
    var manualLocked: Bool
    var raw: [String: Any]

    var endMs: Int { startMs + max(400, durationMs) }

    func toDict() -> [String: Any] {
        var d = raw
        d["start_ms"] = startMs
        d["duration_ms"] = max(400, durationMs)
        d["y_pos"] = (yPos * 1000).rounded() / 1000
        if manualLocked {
            d["manual_locked"] = true
            d.removeValue(forKey: "srt_from")
            d.removeValue(forKey: "srt_to")
            d.removeValue(forKey: "sync_keyword")
        }
        return d
    }
}

struct DraftSFXClip: Identifiable {
    let id: UUID
    var startMs: Int
    var sfxType: String
    var volume: Double
    var raw: [String: Any]

    func toDict() -> [String: Any] {
        var d = raw
        d["start_ms"] = startMs
        d["sfx_type"] = sfxType
        d["volume"] = volume
        return d
    }
}

enum DraftSelection: Equatable {
    case none
    case video(UUID)
    case text(UUID)
    case motion(UUID)
}

private struct DraftSnapshot {
    let videos: [DraftVideoClip]
    let texts: [DraftTextClip]
    let motions: [DraftMotionClip]
    let sfx: [DraftSFXClip]
}

// MARK: - Draft Timeline Store & Dual-AVPlayer Controller

@MainActor
final class DraftTimelineStore: ObservableObject {
    @Published var projectName: String = "Draft_Project"
    @Published var isPortrait: Bool = true
    @Published var videos: [DraftVideoClip] = []
    @Published var texts: [DraftTextClip] = []
    @Published var motions: [DraftMotionClip] = []
    @Published var sfxEvents: [DraftSFXClip] = []

    @Published var selection: DraftSelection = .none
    @Published var playheadMs: Int = 0
    @Published var isPlaying: Bool = false
    @Published var pixelsPerSecond: CGFloat = 54.0
    @Published var isShowingBRoll: Bool = false
    @Published var activeVideoLabel: String = ""
    @Published var hasUnsavedManualEdits: Bool = false

    // Dual AVPlayers: A-Roll (video + audio) and B-Roll (muted video overlay)
    let aRollPlayer = AVPlayer()
    let bRollPlayer = AVPlayer()

    private var rootRaw: [String: Any] = [:]
    private var timelineRaw: [String: Any] = [:]
    private var undoStack: [DraftSnapshot] = []
    private var redoStack: [DraftSnapshot] = []
    private var sourceDurationCache: [String: Int] = [:]

    private var currentARollPath: String = ""
    private var currentBRollPath: String = ""
    private var playbackTimer: Timer?
    private var lastTickDate: Date = Date()
    private var lastLoadedJSONHash: Int = 0

    var onJSONExported: ((String) -> Void)?

    var canUndo: Bool { !undoStack.isEmpty }
    var canRedo: Bool { !redoStack.isEmpty }

    var aRollClips: [DraftVideoClip] {
        videos.filter { !$0.isBRoll }.sorted { $0.timelineStartMs < $1.timelineStartMs }
    }

    var bRollClips: [DraftVideoClip] {
        videos.filter { $0.isBRoll }.sorted { $0.timelineStartMs < $1.timelineStartMs }
    }

    var totalDurationMs: Int {
        let vMax = videos.map(\.timelineEndMs).max() ?? 0
        let tMax = texts.map(\.endMs).max() ?? 0
        let mMax = motions.map(\.endMs).max() ?? 0
        return max(5000, max(vMax, max(tMax, mMax)))
    }

    var activeTextsAtPlayhead: [DraftTextClip] {
        texts.filter { playheadMs >= $0.startMs && playheadMs <= $0.endMs }
    }

    var activeMotionsAtPlayhead: [DraftMotionClip] {
        motions.filter { playheadMs >= $0.startMs && playheadMs <= $0.endMs }
    }

    init() {
        bRollPlayer.isMuted = true
        aRollPlayer.automaticallyWaitsToMinimizeStalling = false
        bRollPlayer.automaticallyWaitsToMinimizeStalling = false
    }

    // MARK: - Load & Export JSON

    func loadIfNeeded(fromJSON jsonString: String, mode: String = "review", force: Bool = false) {
        let h = jsonString.hashValue
        if !force && h == lastLoadedJSONHash && !videos.isEmpty {
            return
        }
        // Load immediately for instant responsiveness, then run deterministic Python Timeline Compiler
        // if not already compiled so Draft Preview matches CapCut Export to the exact ForcedAligner millisecond!
        load(fromJSON: jsonString)
        if let data = jsonString.data(using: .utf8),
           let root = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
           (root["_timeline_compiled"] as? Bool) == true {
            return
        }
        Task { [weak self] in
            guard let self else { return }
            if let compiled = await self.runPythonTimelineCompiler(rawJSON: jsonString, mode: mode) {
                self.load(fromJSON: compiled)
                self.onJSONExported?(compiled)
            }
        }
    }

    private func runPythonTimelineCompiler(rawJSON: String, mode: String) async -> String? {
        let fm = FileManager.default
        let engineDir: URL = {
            if let res = Bundle.main.resourceURL {
                let bundled = res.appendingPathComponent("Engine")
                if fm.fileExists(atPath: bundled.appendingPathComponent("timeline_compiler.py").path) {
                    return bundled
                }
            }
            return URL(fileURLWithPath: fm.currentDirectoryPath).appendingPathComponent("Engine")
        }()
        let scriptPath = engineDir.appendingPathComponent("timeline_compiler.py").path
        guard fm.fileExists(atPath: scriptPath) else { return nil }

        var env = ProcessInfo.processInfo.environment
        env["PYTHONUNBUFFERED"] = "1"
        let pyURL: URL
        if let res = Bundle.main.resourceURL,
           fm.isExecutableFile(atPath: res.appendingPathComponent("python_runtime/bin/python3.15").path) {
            let pyHome = res.appendingPathComponent("python_runtime")
            env["PYTHONHOME"] = pyHome.path
            env["PYTHONPATH"] = "\(res.appendingPathComponent("python_site").path):\(engineDir.path)"
            env["PYTHONNOUSERSITE"] = "1"
            env["PYTHONDONTWRITEBYTECODE"] = "1"
            pyURL = pyHome.appendingPathComponent("bin/python3.15")
        } else if fm.isExecutableFile(atPath: URL(fileURLWithPath: fm.currentDirectoryPath).appendingPathComponent(".venv/bin/python3").path) {
            env["PYTHONPATH"] = engineDir.path
            pyURL = URL(fileURLWithPath: fm.currentDirectoryPath).appendingPathComponent(".venv/bin/python3")
        } else {
            env["PYTHONPATH"] = engineDir.path
            pyURL = URL(fileURLWithPath: "/usr/bin/python3")
        }

        return await withCheckedContinuation { cont in
            DispatchQueue.global(qos: .userInitiated).async {
                let proc = Process()
                proc.executableURL = pyURL
                proc.arguments = ["-u", scriptPath, "--mode", mode]
                proc.environment = env
                let inPipe = Pipe()
                let outPipe = Pipe()
                proc.standardInput = inPipe
                proc.standardOutput = outPipe
                proc.standardError = Pipe()
                do {
                    try proc.run()
                    if let d = rawJSON.data(using: .utf8) {
                        inPipe.fileHandleForWriting.write(d)
                    }
                    try? inPipe.fileHandleForWriting.close()
                    let outData = outPipe.fileHandleForReading.readDataToEndOfFile()
                    proc.waitUntilExit()
                    if proc.terminationStatus == 0,
                       let str = String(data: outData, encoding: .utf8),
                       str.trimmingCharacters(in: .whitespacesAndNewlines).hasPrefix("{") {
                        cont.resume(returning: str)
                    } else {
                        cont.resume(returning: nil)
                    }
                } catch {
                    cont.resume(returning: nil)
                }
            }
        }
    }

    func load(fromJSON jsonString: String) {
        pause()
        guard let data = jsonString.data(using: .utf8),
              let root = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
              let tl = root["timeline"] as? [String: Any] else {
            return
        }

        lastLoadedJSONHash = jsonString.hashValue
        rootRaw = root
        timelineRaw = tl
        projectName = (root["project_name"] as? String) ?? "Draft_Project"
        let aspect = (root["project_aspect_ratio"] as? String) ?? "9:16"
        isPortrait = (aspect != "16:9")

        // Parse video segments: ALWAYS pack A-Roll sequentially if AI set timeline_start_ms=0 or overlapped!
        let rawVids = (tl["video_segments"] as? [[String: Any]]) ?? []
        var parsedVideos: [DraftVideoClip] = []
        var aCursor = 0
        for item in rawVids {
            let fp = (item["file_path"] as? String) ?? ""
            let track = (item["track"] as? String) ?? "a_roll"
            let inMs = max(0, (item["in_ms"] as? NSNumber)?.intValue ?? 0)
            let outMs = max(inMs + 300, (item["out_ms"] as? NSNumber)?.intValue ?? (inMs + 3000))
            let spd = max(0.25, (item["speed"] as? NSNumber)?.doubleValue ?? 1.0)
            let durMs = max(100, Int((Double(outMs - inMs) / spd).rounded()))
            let explicitStart = (item["timeline_start_ms"] as? NSNumber)?.intValue
            let tlStart: Int
            if track == "b_roll" {
                tlStart = max(0, explicitStart ?? 0)
            } else {
                // If AI output timeline_start_ms=0 on every A-Roll clip (or overlapped previous A-Roll), auto-repack!
                if let exp = explicitStart, exp >= aCursor {
                    tlStart = exp
                } else {
                    tlStart = aCursor
                }
                aCursor = tlStart + durMs
            }
            let mute = (item["mute"] as? Bool) ?? (track == "b_roll")
            let locked = (item["manual_locked"] as? Bool) ?? false
            parsedVideos.append(DraftVideoClip(
                id: UUID(),
                track: track,
                filePath: fp,
                inMs: inMs,
                outMs: outMs,
                timelineStartMs: tlStart,
                speed: spd,
                mute: mute,
                manualLocked: locked,
                raw: item
            ))
        }

        // Auto-place B-Roll clips that AI left at timeline_start_ms=0 by mapping source-ms `srt_from` onto the matching A-Roll!
        let aRollsLoaded = parsedVideos.filter { !$0.isBRoll }
        for i in parsedVideos.indices where parsedVideos[i].isBRoll && parsedVideos[i].timelineStartMs == 0 {
            if let sf = (parsedVideos[i].raw["srt_from"] as? NSNumber)?.intValue, sf >= 1000 {
                // Find the A-Roll segment whose [inMs, outMs] contains this source timestamp (preferring closest preceding A-Roll)
                let precedingA = parsedVideos[0..<i].last(where: { !$0.isBRoll && sf >= $0.inMs - 1000 && sf <= $0.outMs + 1000 })
                let matchedA = precedingA ?? aRollsLoaded.first(where: { sf >= $0.inMs - 1000 && sf <= $0.outMs + 1000 })
                if let a = matchedA {
                    let offset = max(0, min(a.timelineDurationMs - 500, Int((Double(max(0, sf - a.inMs)) / max(0.25, a.speed)).rounded())))
                    parsedVideos[i].timelineStartMs = a.timelineStartMs + offset
                }
            }
        }

        // Parse text segments
        let rawTexts = (tl["text_segments"] as? [[String: Any]]) ?? []
        let parsedTexts: [DraftTextClip] = rawTexts.map { item in
            let st = max(0, (item["start_ms"] as? NSNumber)?.intValue ?? 0)
            let dur = max(400, (item["duration_ms"] as? NSNumber)?.intValue ?? 2200)
            let txt = (item["text"] as? String) ?? ""
            let arch = (item["archetype"] as? String) ?? (item["style"] as? String) ?? "emphasis_caption"
            let defY: Double = (arch == "emphasis_caption" || arch == "food_review_note") ? -0.60 : 0.62
            let yVal = (item["y_pos"] as? NSNumber)?.doubleValue ?? defY
            let locked = (item["manual_locked"] as? Bool) ?? false
            return DraftTextClip(
                id: UUID(),
                startMs: st,
                durationMs: dur,
                text: txt,
                yPos: yVal,
                archetype: arch,
                manualLocked: locked,
                raw: item
            )
        }

        // Parse motion overlays
        let rawMotions = (tl["motion_overlays"] as? [[String: Any]]) ?? []
        let parsedMotions: [DraftMotionClip] = rawMotions.map { item in
            let st = max(0, (item["start_ms"] as? NSNumber)?.intValue ?? 0)
            let dur = max(500, (item["duration_ms"] as? NSNumber)?.intValue ?? 3000)
            let tpl = (item["template"] as? String) ?? "motion"
            let title = (item["title"] as? String) ?? (item["label"] as? String) ?? tpl
            let yVal = (item["y_pos"] as? NSNumber)?.doubleValue ?? 0.0
            let locked = (item["manual_locked"] as? Bool) ?? false
            return DraftMotionClip(
                id: UUID(),
                startMs: st,
                durationMs: dur,
                template: tpl,
                title: title,
                yPos: yVal,
                manualLocked: locked,
                raw: item
            )
        }

        // Parse SFX events
        let rawSfx = (tl["sfx_events"] as? [[String: Any]]) ?? []
        let parsedSfx: [DraftSFXClip] = rawSfx.map { item in
            let st = max(0, (item["start_ms"] as? NSNumber)?.intValue ?? 0)
            let kind = (item["sfx_type"] as? String) ?? "sfx"
            let vol = (item["volume"] as? NSNumber)?.doubleValue ?? 0.6
            return DraftSFXClip(id: UUID(), startMs: st, sfxType: kind, volume: vol, raw: item)
        }

        videos = parsedVideos
        texts = parsedTexts
        motions = parsedMotions
        sfxEvents = parsedSfx
        undoStack.removeAll()
        redoStack.removeAll()
        selection = .none
        hasUnsavedManualEdits = false
        playheadMs = 0

        // Probe real source durations in background for safe trimming
        let uniquePaths = Set(parsedVideos.map(\.filePath).filter { !$0.isEmpty })
        Task { [weak self] in
            for path in uniquePaths {
                guard let self else { return }
                if self.sourceDurationCache[path] != nil { continue }
                let url = URL(fileURLWithPath: path)
                guard FileManager.default.fileExists(atPath: path) else { continue }
                let asset = AVURLAsset(url: url)
                if let dur = try? await asset.load(.duration) {
                    let ms = Int((CMTimeGetSeconds(dur) * 1000.0).rounded())
                    if ms > 0 {
                        self.sourceDurationCache[path] = ms
                    }
                }
            }
        }

        syncPreviewPlayers(forceSeek: true)
    }

    func exportJSONString() -> String? {
        var tl = timelineRaw
        // Keep A-Roll ordered first, then B-Roll ordered by timelineStartMs
        let orderedVideos = aRollClips + bRollClips
        tl["video_segments"] = orderedVideos.map { $0.toDict() }
        tl["text_segments"] = texts.sorted { $0.startMs < $1.startMs }.map { $0.toDict() }
        tl["motion_overlays"] = motions.sorted { $0.startMs < $1.startMs }.map { $0.toDict() }
        tl["sfx_events"] = sfxEvents.sorted { $0.startMs < $1.startMs }.map { $0.toDict() }

        var root = rootRaw
        root["timeline"] = tl
        guard let data = try? JSONSerialization.data(withJSONObject: root, options: [.prettyPrinted]),
              let str = String(data: data, encoding: .utf8) else {
            return nil
        }
        lastLoadedJSONHash = str.hashValue
        return str
    }

    private func notifyChanged() {
        hasUnsavedManualEdits = true
        if let out = exportJSONString() {
            onJSONExported?(out)
        }
    }

    // MARK: - Undo / Redo

    func pushUndoSnapshot() {
        undoStack.append(DraftSnapshot(videos: videos, texts: texts, motions: motions, sfx: sfxEvents))
        if undoStack.count > 40 {
            undoStack.removeFirst()
        }
        redoStack.removeAll()
    }

    func undo() {
        guard let snap = undoStack.popLast() else { return }
        redoStack.append(DraftSnapshot(videos: videos, texts: texts, motions: motions, sfx: sfxEvents))
        videos = snap.videos
        texts = snap.texts
        motions = snap.motions
        sfxEvents = snap.sfx
        selection = .none
        notifyChanged()
        syncPreviewPlayers(forceSeek: true)
    }

    func redo() {
        guard let snap = redoStack.popLast() else { return }
        undoStack.append(DraftSnapshot(videos: videos, texts: texts, motions: motions, sfx: sfxEvents))
        videos = snap.videos
        texts = snap.texts
        motions = snap.motions
        sfxEvents = snap.sfx
        selection = .none
        notifyChanged()
        syncPreviewPlayers(forceSeek: true)
    }

    // MARK: - Basic Editing Operations

    func maxSourceMs(for path: String, fallback: Int) -> Int {
        sourceDurationCache[path] ?? max(fallback + 60_000, 600_000)
    }

    func moveVideo(id: UUID, newStartMs: Int, recordUndo: Bool = true) {
        guard let idx = videos.firstIndex(where: { $0.id == id }) else { return }
        if recordUndo { pushUndoSnapshot() }
        videos[idx].timelineStartMs = max(0, newStartMs)
        videos[idx].manualLocked = true
        notifyChanged()
        syncPreviewPlayers(forceSeek: true)
    }

    func trimVideoLeft(id: UUID, deltaMs: Int, recordUndo: Bool = true) {
        guard let idx = videos.firstIndex(where: { $0.id == id }) else { return }
        let clip = videos[idx]
        let spd = max(0.25, clip.speed)
        let srcDelta = Int((Double(deltaMs) * spd).rounded())
        let newIn = max(0, min(clip.outMs - 300, clip.inMs + srcDelta))
        let actualSrcDelta = newIn - clip.inMs
        let actualTlDelta = Int((Double(actualSrcDelta) / spd).rounded())
        if actualSrcDelta == 0 { return }

        if recordUndo { pushUndoSnapshot() }
        videos[idx].inMs = newIn
        videos[idx].manualLocked = true
        if clip.isBRoll {
            videos[idx].timelineStartMs = max(0, clip.timelineStartMs + actualTlDelta)
        } else {
            repackARollInternal()
        }
        notifyChanged()
        syncPreviewPlayers(forceSeek: true)
    }

    func trimVideoRight(id: UUID, deltaMs: Int, recordUndo: Bool = true) {
        guard let idx = videos.firstIndex(where: { $0.id == id }) else { return }
        let clip = videos[idx]
        let spd = max(0.25, clip.speed)
        let srcDelta = Int((Double(deltaMs) * spd).rounded())
        let maxSrc = maxSourceMs(for: clip.filePath, fallback: clip.outMs)
        let newOut = max(clip.inMs + 300, min(maxSrc, clip.outMs + srcDelta))
        if newOut == clip.outMs { return }

        if recordUndo { pushUndoSnapshot() }
        videos[idx].outMs = newOut
        videos[idx].manualLocked = true
        if !clip.isBRoll {
            repackARollInternal()
        }
        notifyChanged()
        syncPreviewPlayers(forceSeek: true)
    }

    func moveText(id: UUID, newStartMs: Int, recordUndo: Bool = true) {
        guard let idx = texts.firstIndex(where: { $0.id == id }) else { return }
        if recordUndo { pushUndoSnapshot() }
        texts[idx].startMs = max(0, newStartMs)
        texts[idx].manualLocked = true
        notifyChanged()
    }

    func trimTextLeft(id: UUID, deltaMs: Int, recordUndo: Bool = true) {
        guard let idx = texts.firstIndex(where: { $0.id == id }) else { return }
        let cur = texts[idx]
        let newStart = max(0, min(cur.endMs - 400, cur.startMs + deltaMs))
        let newDur = cur.endMs - newStart
        if newStart == cur.startMs { return }
        if recordUndo { pushUndoSnapshot() }
        texts[idx].startMs = newStart
        texts[idx].durationMs = newDur
        texts[idx].manualLocked = true
        notifyChanged()
    }

    func trimTextRight(id: UUID, deltaMs: Int, recordUndo: Bool = true) {
        guard let idx = texts.firstIndex(where: { $0.id == id }) else { return }
        let newDur = max(400, texts[idx].durationMs + deltaMs)
        if newDur == texts[idx].durationMs { return }
        if recordUndo { pushUndoSnapshot() }
        texts[idx].durationMs = newDur
        texts[idx].manualLocked = true
        notifyChanged()
    }

    func updateText(id: UUID, text: String, yPos: Double) {
        guard let idx = texts.firstIndex(where: { $0.id == id }) else { return }
        texts[idx].text = text
        texts[idx].yPos = max(-0.75, min(0.75, yPos))
        texts[idx].manualLocked = true
        notifyChanged()
    }

    func moveMotion(id: UUID, newStartMs: Int, recordUndo: Bool = true) {
        guard let idx = motions.firstIndex(where: { $0.id == id }) else { return }
        if recordUndo { pushUndoSnapshot() }
        motions[idx].startMs = max(0, newStartMs)
        motions[idx].manualLocked = true
        notifyChanged()
    }

    func trimMotionRight(id: UUID, deltaMs: Int, recordUndo: Bool = true) {
        guard let idx = motions.firstIndex(where: { $0.id == id }) else { return }
        let newDur = max(500, motions[idx].durationMs + deltaMs)
        if newDur == motions[idx].durationMs { return }
        if recordUndo { pushUndoSnapshot() }
        motions[idx].durationMs = newDur
        motions[idx].manualLocked = true
        notifyChanged()
    }

    /// Split the selected video clip (or the active B-Roll / A-Roll under playhead) into two clips at `playheadMs`.
    func splitAtPlayhead() {
        var targetIdx: Int? = nil
        if case .video(let vid) = selection,
           let idx = videos.firstIndex(where: { $0.id == vid }),
           playheadMs > videos[idx].timelineStartMs + 250 && playheadMs < videos[idx].timelineEndMs - 250 {
            targetIdx = idx
        } else if let bIdx = videos.firstIndex(where: { $0.isBRoll && playheadMs > $0.timelineStartMs + 250 && playheadMs < $0.timelineEndMs - 250 }) {
            targetIdx = bIdx
        } else if let aIdx = videos.firstIndex(where: { !$0.isBRoll && playheadMs > $0.timelineStartMs + 250 && playheadMs < $0.timelineEndMs - 250 }) {
            targetIdx = aIdx
        }

        guard let idx = targetIdx else { return }
        let orig = videos[idx]
        let offsetTl = playheadMs - orig.timelineStartMs
        let srcSplit = orig.inMs + Int((Double(offsetTl) * max(0.25, orig.speed)).rounded())
        guard srcSplit > orig.inMs + 200 && srcSplit < orig.outMs - 200 else { return }

        pushUndoSnapshot()
        var left = orig
        left.outMs = srcSplit
        left.manualLocked = true

        var right = orig
        right = DraftVideoClip(
            id: UUID(),
            track: orig.track,
            filePath: orig.filePath,
            inMs: srcSplit,
            outMs: orig.outMs,
            timelineStartMs: playheadMs,
            speed: orig.speed,
            mute: orig.mute,
            manualLocked: true,
            raw: orig.raw
        )

        videos[idx] = left
        videos.insert(right, at: idx + 1)
        if !orig.isBRoll {
            repackARollInternal()
        }
        selection = .video(right.id)
        notifyChanged()
        syncPreviewPlayers(forceSeek: true)
    }

    func deleteSelected() {
        switch selection {
        case .none:
            return
        case .video(let id):
            guard let idx = videos.firstIndex(where: { $0.id == id }) else { return }
            let wasARoll = !videos[idx].isBRoll
            pushUndoSnapshot()
            videos.remove(at: idx)
            if wasARoll {
                repackARollInternal()
            }
            selection = .none
            notifyChanged()
            syncPreviewPlayers(forceSeek: true)
        case .text(let id):
            guard let idx = texts.firstIndex(where: { $0.id == id }) else { return }
            pushUndoSnapshot()
            texts.remove(at: idx)
            selection = .none
            notifyChanged()
        case .motion(let id):
            guard let idx = motions.firstIndex(where: { $0.id == id }) else { return }
            pushUndoSnapshot()
            motions.remove(at: idx)
            selection = .none
            notifyChanged()
        }
    }

    func repackARoll() {
        pushUndoSnapshot()
        repackARollInternal()
        notifyChanged()
        syncPreviewPlayers(forceSeek: true)
    }

    private func repackARollInternal() {
        let sortedA = videos.enumerated()
            .filter { !$0.element.isBRoll }
            .sorted { $0.element.timelineStartMs < $1.element.timelineStartMs }
        var cursor = 0
        for (origIdx, _) in sortedA {
            videos[origIdx].timelineStartMs = cursor
            cursor += videos[origIdx].timelineDurationMs
        }
    }

    // MARK: - Playback & Scrubbing Engine

    func togglePlay() {
        if isPlaying {
            pause()
        } else {
            play()
        }
    }

    func play() {
        if playheadMs >= totalDurationMs - 100 {
            playheadMs = 0
        }
        isPlaying = true
        lastTickDate = Date()
        syncPreviewPlayers(forceSeek: true)
        playbackTimer?.invalidate()
        playbackTimer = Timer.scheduledTimer(withTimeInterval: 1.0 / 30.0, repeats: true) { [weak self] _ in
            Task { @MainActor [weak self] in
                self?.handlePlaybackTick()
            }
        }
    }

    func pause() {
        isPlaying = false
        playbackTimer?.invalidate()
        playbackTimer = nil
        aRollPlayer.pause()
        bRollPlayer.pause()
    }

    func seek(toMs targetMs: Int) {
        let clamped = max(0, min(totalDurationMs, targetMs))
        playheadMs = clamped
        lastTickDate = Date()
        syncPreviewPlayers(forceSeek: true)
    }

    func step(deltaMs: Int) {
        pause()
        seek(toMs: playheadMs + deltaMs)
    }

    private func handlePlaybackTick() {
        guard isPlaying else { return }
        let now = Date()
        let dtMs = Int((now.timeIntervalSince(lastTickDate) * 1000.0).rounded())
        lastTickDate = now
        let nextMs = playheadMs + max(16, min(120, dtMs))
        if nextMs >= totalDurationMs {
            playheadMs = totalDurationMs
            pause()
            return
        }
        playheadMs = nextMs
        syncPreviewPlayers(forceSeek: false)
    }

    private func activeClip(in list: [DraftVideoClip], at ms: Int) -> DraftVideoClip? {
        list.first { ms >= $0.timelineStartMs && ms < $0.timelineEndMs }
    }

    func syncPreviewPlayers(forceSeek: Bool) {
        let activeA = activeClip(in: aRollClips, at: playheadMs)
        let activeB = activeClip(in: bRollClips, at: playheadMs)

        // 1. Update A-Roll player (drives continuous audio + base video)
        if let a = activeA, FileManager.default.fileExists(atPath: a.filePath) {
            let srcSec = (Double(a.inMs) + Double(playheadMs - a.timelineStartMs) * a.speed) / 1000.0
            let switchedFile = (currentARollPath != a.filePath)
            if switchedFile {
                currentARollPath = a.filePath
                let item = AVPlayerItem(url: URL(fileURLWithPath: a.filePath))
                aRollPlayer.replaceCurrentItem(with: item)
            }
            aRollPlayer.isMuted = a.mute
            let curSec = CMTimeGetSeconds(aRollPlayer.currentTime())
            let drift = curSec.isFinite ? abs(curSec - srcSec) : 99.0
            if forceSeek || switchedFile || drift > 0.28 {
                let target = CMTime(seconds: max(0, srcSec), preferredTimescale: 600)
                let tol = CMTime(value: 1, timescale: 30)
                aRollPlayer.seek(to: target, toleranceBefore: tol, toleranceAfter: tol)
            }
            if isPlaying {
                if aRollPlayer.rate == 0 {
                    aRollPlayer.rate = Float(max(0.25, min(2.0, a.speed)))
                }
            } else {
                aRollPlayer.pause()
            }
        } else {
            aRollPlayer.pause()
        }

        // 2. Update B-Roll player (muted video overlay)
        if let b = activeB, FileManager.default.fileExists(atPath: b.filePath) {
            isShowingBRoll = true
            activeVideoLabel = "B-ROLL · \(b.fileName)"
            let srcSec = (Double(b.inMs) + Double(playheadMs - b.timelineStartMs) * b.speed) / 1000.0
            let switchedFile = (currentBRollPath != b.filePath)
            if switchedFile {
                currentBRollPath = b.filePath
                let item = AVPlayerItem(url: URL(fileURLWithPath: b.filePath))
                bRollPlayer.replaceCurrentItem(with: item)
            }
            bRollPlayer.isMuted = true
            let curSec = CMTimeGetSeconds(bRollPlayer.currentTime())
            let drift = curSec.isFinite ? abs(curSec - srcSec) : 99.0
            if forceSeek || switchedFile || drift > 0.28 {
                let target = CMTime(seconds: max(0, srcSec), preferredTimescale: 600)
                let tol = CMTime(value: 1, timescale: 30)
                bRollPlayer.seek(to: target, toleranceBefore: tol, toleranceAfter: tol)
            }
            if isPlaying {
                if bRollPlayer.rate == 0 {
                    bRollPlayer.rate = Float(max(0.25, min(2.0, b.speed)))
                }
            } else {
                bRollPlayer.pause()
            }
        } else {
            isShowingBRoll = false
            bRollPlayer.pause()
            if let a = activeA {
                activeVideoLabel = "A-ROLL · \(a.fileName)"
            } else {
                activeVideoLabel = "Khoảng trống"
            }
        }
    }
}
