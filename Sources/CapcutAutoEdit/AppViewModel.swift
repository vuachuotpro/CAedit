import AppKit
import Foundation
import SwiftUI
import UniformTypeIdentifiers

struct DBBackupItem: Identifiable, Hashable {
    let id: String
    let url: URL
    let displayName: String
}

struct AgentLiveEvent: Codable, Hashable {
    let time: String
    let stage: String
    let text: String
}

struct AgentLiveStatus: Codable, Equatable {
    let active: Bool
    let updated_at: Double
    let stage: String
    let step_index: Int
    let title: String
    let detail: String
    let progress: Double
    let project_name: String?
    let preview_image: String?
    let plan_path: String?
    let qc_passed: Bool?
    let recent_events: [AgentLiveEvent]?
}

@MainActor
final class AppViewModel: ObservableObject {
    @Published var sourceDirectory: String = ""
    @Published var sourceClipCount: Int = 0
    @Published var selectedMode: DirectorMode = .review {
        didSet {
            rebuildContextCache()
            if oldValue != selectedMode, !sourceDirectory.isEmpty, !isRunning {
                loadCachedAnalysisIfAvailable()
            }
        }
    }
    @Published var appLanguage: AppLanguage = AppLanguage.loadInitial() {
        didSet {
            appLanguage.save()
        }
    }
    func t(_ vi: String, _ en: String) -> String {
        appLanguage == .en ? en : vi
    }
    @Published var selectedThemePackId: String = UserDefaults.standard.string(forKey: "caedit_selected_theme_pack_id") ?? "auto" {
        didSet {
            UserDefaults.standard.set(selectedThemePackId, forKey: "caedit_selected_theme_pack_id")
        }
    }
    @Published var autoGainEnabled: Bool = (UserDefaults.standard.object(forKey: "caedit_auto_gain_enabled") as? Bool) ?? true {
        didSet {
            UserDefaults.standard.set(autoGainEnabled, forKey: "caedit_auto_gain_enabled")
            syncAutoGainPrefToSharedCache(autoGainEnabled)
        }
    }
    private func syncAutoGainPrefToSharedCache(_ enabled: Bool) {
        let prefsURL = caeditDataRootURL.appendingPathComponent("Cache/ui_prefs.json")
        try? FileManager.default.createDirectory(at: prefsURL.deletingLastPathComponent(), withIntermediateDirectories: true)
        var obj: [String: Any] = [:]
        if let raw = try? Data(contentsOf: prefsURL),
           let parsed = try? JSONSerialization.jsonObject(with: raw) as? [String: Any] {
            obj = parsed
        }
        obj["auto_gain"] = enabled
        if let out = try? JSONSerialization.data(withJSONObject: obj, options: [.prettyPrinted]) {
            try? out.write(to: prefsURL, options: .atomic)
        }
    }
    @Published var directorTarget: DirectorOutputTarget = .aiAgent
    @Published var selectedVLMTier: String = UserDefaults.standard.string(forKey: "caedit_vlm_tier") ?? "4b" {
        didSet {
            UserDefaults.standard.set(selectedVLMTier, forKey: "caedit_vlm_tier")
        }
    }
    var hostRAMGB: Double {
        Double(ProcessInfo.processInfo.physicalMemory) / (1024.0 * 1024.0 * 1024.0)
    }
    var canUpgradeVLM9B: Bool {
        hostRAMGB >= 31.0
    }
    @Published var brollDensity: Double = 0.75
    @Published var customBriefPrompt: String = ""
    @Published var freeSpaceGB: Double = StorageChecker.freeDiskSpaceGB()
    @Published var consoleLogs: [String] = [
        "[SYS] CAedit v2.2 (Private Archive · AI Agent) · ~/Documents/CAedit_Data"
    ]
    @Published var agentLive: AgentLiveStatus? = nil
    @Published var agentLiveDismissedAt: Double = 0
    @Published var isRunning: Bool = false
    @Published var isPreprocessDone: Bool = false
    @Published var isLoadedFromCache: Bool = false
    @Published var cacheBadgeText: String = ""
    @Published var cacheClipCountMismatch: Bool = false
    @Published var progressCurrent: Int = 0
    @Published var progressTotal: Int = 0
    @Published var currentPhaseLabel: String = ""
    @Published var currentStageText: String = ""
    @Published var missingLUTs: [String] = []
    @Published var detectedLogProfiles: [String] = []
    @Published var showMissingDeLogAlert: Bool = false
    @Published var aiResponseJSON: String = "" {
        didSet { rebuildPlanCache() }
    }
    @Published var lastContextJSON: String = "" {
        didSet { rebuildContextCache() }
    }
    private var cachedAnalyzedSummary: FootageSummary? = nil
    private var cachedSanitizedJSON: String? = nil
    private var cachedPlanTexts: [PlanTextItem] = []
    private var cachedPlanSummary: JSONSanitizer.PlanSummary? = nil
    @Published var copyFeedback: Bool = false
    @Published var copyFeedbackLabel: String = ""
    @Published var statusBanner: String? = nil
    @Published var statusBannerIsError: Bool = false
    @Published var lastQCReport: String = ""
    @Published var availableDBBackups: [DBBackupItem] = []

    private var activeProcess: Process?
    private var phaseStartDate: Date?
    private var agentLiveTimer: Timer?
    private var lastAgentLiveMtime: Date?
    private var lastLoadedAgentPlanPath: String = ""
    private var seenAgentLiveEventKeys: Set<String> = []

    let minRequiredStorageGB: Double = 50.0

    init() {
        let src = projectRootURL
        let root = caeditDataRootURL
        DispatchQueue.global(qos: .utility).async {
            AppViewModel.bootstrapSharedDataFolder(src: src, root: root)
        }
        refreshDBBackups()
        startAgentLiveWatcher()
        NotificationCenter.default.addObserver(
            forName: NSApplication.willTerminateNotification,
            object: nil,
            queue: .main
        ) { [weak self] _ in
            Task { @MainActor in
                self?.stopActiveProcess()
            }
        }
    }

    var isAgentLiveVisible: Bool {
        guard let st = agentLive else { return false }
        if st.updated_at <= agentLiveDismissedAt { return false }
        let age = Date().timeIntervalSince1970 - st.updated_at
        return st.active ? (age < 900) : (age < 420)
    }

    func dismissAgentLiveBanner() {
        if let st = agentLive {
            agentLiveDismissedAt = st.updated_at
        }
    }

    private func startAgentLiveWatcher() {
        agentLiveTimer?.invalidate()
        agentLiveTimer = Timer.scheduledTimer(withTimeInterval: 0.9, repeats: true) { [weak self] _ in
            Task { @MainActor in
                self?.pollAgentLiveStatus()
            }
        }
    }

    private func pollAgentLiveStatus() {
        let liveURL = caeditDataRootURL.appendingPathComponent("Cache/agent_live.json")
        let fm = FileManager.default
        guard fm.fileExists(atPath: liveURL.path),
              let attrs = try? fm.attributesOfItem(atPath: liveURL.path),
              let mtime = attrs[.modificationDate] as? Date else {
            return
        }
        if let prevMtime = lastAgentLiveMtime, prevMtime == mtime {
            return
        }
        lastAgentLiveMtime = mtime
        guard let data = try? Data(contentsOf: liveURL),
              let decoded = try? JSONDecoder().decode(AgentLiveStatus.self, from: data) else {
            return
        }
        let age = Date().timeIntervalSince1970 - decoded.updated_at
        guard age < 900 else { return }
        agentLive = decoded
        // Mirror every new AI Agent action directly into CAedit's Console Log & Progress Bar
        if let events = decoded.recent_events {
            for ev in events {
                let key = "\(ev.time)|\(ev.stage)|\(ev.text)"
                if !seenAgentLiveEventKeys.contains(key) {
                    seenAgentLiveEventKeys.insert(key)
                    appendLog("[AGENT \(ev.time)] \(ev.text)")
                }
            }
            if seenAgentLiveEventKeys.count > 200 {
                seenAgentLiveEventKeys.removeAll()
            }
        }
        if !isRunning {
            currentPhaseLabel = decoded.title
            currentStageText = decoded.detail
            progressTotal = 100
            progressCurrent = max(0, min(100, Int((decoded.progress * 100.0).rounded())))
        }
        // Auto-load exported Agent director plan into CAedit so Timeline Draft unlocks automatically!
        if let pPath = decoded.plan_path, !pPath.isEmpty, pPath != lastLoadedAgentPlanPath,
           fm.fileExists(atPath: pPath),
           let planStr = try? String(contentsOfFile: pPath, encoding: .utf8),
           JSONSanitizer.extractValidJSON(from: planStr) != nil {
            lastLoadedAgentPlanPath = pPath
            if !isRunning {
                aiResponseJSON = planStr
                appendLog("[AI AGENT] Tự động nạp kịch bản '\(decoded.project_name ?? "Dự án mới")' vào Timeline Draft!")
            }
        }
    }

    /// Seed ~/Documents/CAedit_Data/ (Skills, Style_Profiles, Models.nosync, Theme_Packs, Shared_Assets, Cache)
    /// from app bundle/workspace without overwriting user edits. Also installs bundled Oswald & iCiel Panton fonts.
    func bootstrapSharedDataFolderIfNeeded() {
        AppViewModel.bootstrapSharedDataFolder(src: projectRootURL, root: caeditDataRootURL)
    }

    nonisolated private static func bootstrapSharedDataFolder(src: URL, root: URL) {
        let fm = FileManager.default
        let subdirs = [
            "Models.nosync/hub",
            "Theme_Packs",
            "Style_Profiles",
            "Skills/caedit-director",
            "CapCut_Templates",
            "Shared_Assets/LUTS",
            "Shared_Assets/Fonts",
            "Cache/CapCut_Backups",
        ]
        for s in subdirs {
            try? fm.createDirectory(at: root.appendingPathComponent(s, isDirectory: true), withIntermediateDirectories: true)
        }
        func copyMissingTree(from srcDir: URL, to dstDir: URL) {
            guard fm.fileExists(atPath: srcDir.path),
                  let items = try? fm.contentsOfDirectory(at: srcDir, includingPropertiesForKeys: [.isDirectoryKey], options: [.skipsHiddenFiles]) else { return }
            for item in items {
                if item.lastPathComponent == "__pycache__" || item.lastPathComponent == ".snapshots" { continue }
                let target = dstDir.appendingPathComponent(item.lastPathComponent)
                var isDir: ObjCBool = false
                if fm.fileExists(atPath: item.path, isDirectory: &isDir), isDir.boolValue {
                    try? fm.createDirectory(at: target, withIntermediateDirectories: true)
                    copyMissingTree(from: item, to: target)
                } else if !fm.fileExists(atPath: target.path) {
                    try? fm.copyItem(at: item, to: target)
                }
            }
        }
        copyMissingTree(from: src.appendingPathComponent("Workspace/Style_Profiles"), to: root.appendingPathComponent("Style_Profiles"))
        copyMissingTree(from: src.appendingPathComponent("Workspace/CapCut_Templates"), to: root.appendingPathComponent("CapCut_Templates"))
        copyMissingTree(from: src.appendingPathComponent("Workspace/Shared_Assets"), to: root.appendingPathComponent("Shared_Assets"))
        let userFonts = fm.homeDirectoryForCurrentUser.appendingPathComponent("Library/Fonts", isDirectory: true)
        try? fm.createDirectory(at: userFonts, withIntermediateDirectories: true)
        copyMissingTree(from: src.appendingPathComponent("Workspace/Shared_Assets/Fonts"), to: userFonts)
        let skillCand1 = src.appendingPathComponent(".agents/skills/caedit-director")
        let skillCand2 = src.appendingPathComponent("Skills/caedit-director")
        if fm.fileExists(atPath: skillCand1.path) {
            copyMissingTree(from: skillCand1, to: root.appendingPathComponent("Skills/caedit-director"))
        } else if fm.fileExists(atPath: skillCand2.path) {
            copyMissingTree(from: skillCand2, to: root.appendingPathComponent("Skills/caedit-director"))
        }
    }

    var progressFraction: Double {
        guard progressTotal > 0 else { return 0 }
        return min(1.0, Double(progressCurrent) / Double(progressTotal))
    }

    var estimatedRemainingText: String {
        guard isRunning, progressCurrent >= 2, progressTotal > progressCurrent, let start = phaseStartDate else {
            return ""
        }
        let elapsed = Date().timeIntervalSince(start)
        guard elapsed > 1.5 else { return "" }
        let rate = Double(progressCurrent) / elapsed
        guard rate > 0 else { return "" }
        let remainSec = Int((Double(progressTotal - progressCurrent) / rate).rounded())
        if remainSec >= 60 {
            return "còn ~\(remainSec / 60)p \(remainSec % 60)s"
        }
        return "còn ~\(max(1, remainSec))s"
    }

    var latestActivityLine: String {
        for line in consoleLogs.reversed() {
            if !line.hasPrefix("[PROGRESS]") && !line.hasPrefix("[PHASE]") {
                return line
            }
        }
        return "Sẵn sàng xử lý"
    }

    var sourceFolderName: String {
        guard !sourceDirectory.isEmpty else { return "" }
        return URL(fileURLWithPath: sourceDirectory).lastPathComponent
    }

    var isStorageLow: Bool {
        freeSpaceGB < minRequiredStorageGB
    }

    var canRunPreprocess: Bool {
        !isRunning && !isStorageLow && !sourceDirectory.isEmpty
    }

    struct FootageSummary {
        let aRollCount: Int
        let bRollCount: Int
        let asmrCount: Int
        let autoDensityPct: Int
        let autoVibeLabel: String
    }

    private func rebuildContextCache() {
        guard !lastContextJSON.isEmpty,
              let data = lastContextJSON.data(using: .utf8),
              let obj = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
              let clips = obj["clips"] as? [[String: Any]] else {
            cachedAnalyzedSummary = nil
            return
        }
        let aRoll = clips.filter { ($0["roll_type"] as? String) == "a_roll" }.count
        let isArchive = (obj["archive_mode"] as? Bool) ?? false
        let bRoll: Int
        if isArchive, let folderSummaries = obj["folder_summaries"] as? [[String: Any]] {
            bRoll = folderSummaries.reduce(0) { acc, item in
                acc + ((item["clip_count"] as? Int) ?? 0)
            }
        } else {
            bRoll = max(0, clips.count - aRoll)
        }
        let asmr = clips.filter {
            if let peaks = $0["asmr_peaks_ms"] as? [[String: Any]], !peaks.isEmpty { return true }
            return false
        }.count
        let autoPct: Int
        switch selectedMode {
        case .review:
            if bRoll == 0 { autoPct = 0 }
            else if bRoll <= 3 { autoPct = 45 }
            else if bRoll <= 8 { autoPct = 65 }
            else { autoPct = 80 }
        case .vlog:
            if bRoll == 0 { autoPct = 0 }
            else if bRoll <= 5 { autoPct = 50 }
            else { autoPct = 70 }
        case .recap, .foodSilent:
            autoPct = 100
        }
        let vibeObj = obj["auto_emotional_vibe"] as? [String: Any]
        let vibeLabel = (vibeObj?["label"] as? String) ?? ""
        cachedAnalyzedSummary = FootageSummary(
            aRollCount: aRoll,
            bRollCount: bRoll,
            asmrCount: asmr,
            autoDensityPct: autoPct,
            autoVibeLabel: vibeLabel
        )
    }

    private func rebuildPlanCache() {
        let valid = JSONSanitizer.extractValidJSON(from: aiResponseJSON)
        cachedSanitizedJSON = valid
        guard let valid = valid else {
            cachedPlanTexts = []
            cachedPlanSummary = nil
            return
        }
        cachedPlanSummary = JSONSanitizer.summarizePlan(from: valid)
        if let data = valid.data(using: .utf8),
           let obj = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
           let tl = obj["timeline"] as? [String: Any],
           let segs = tl["text_segments"] as? [[String: Any]] {
            cachedPlanTexts = segs.enumerated().map { idx, seg in
                let stMs = (seg["start_ms"] as? NSNumber)?.doubleValue ?? 0
                let txt = (seg["text"] as? String) ?? ""
                return PlanTextItem(id: idx, startSec: stMs / 1000.0, text: txt)
            }
        } else {
            cachedPlanTexts = []
        }
    }

    var analyzedFootageSummary: FootageSummary? {
        cachedAnalyzedSummary
    }

    var sanitizedJSON: String? {
        cachedSanitizedJSON
    }

    struct PlanTextItem: Identifiable {
        let id: Int
        let startSec: Double
        let text: String
    }

    var currentPlanTexts: [PlanTextItem] {
        cachedPlanTexts
    }

    func updatePlanText(at index: Int, newText: String) {
        guard let valid = sanitizedJSON,
              let data = valid.data(using: .utf8),
              var obj = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
              var tl = obj["timeline"] as? [String: Any],
              var segs = tl["text_segments"] as? [[String: Any]],
              index >= 0 && index < segs.count else {
            return
        }
        segs[index]["text"] = newText
        tl["text_segments"] = segs
        obj["timeline"] = tl
        if let outData = try? JSONSerialization.data(withJSONObject: obj, options: [.prettyPrinted]),
           let outStr = String(data: outData, encoding: .utf8) {
            aiResponseJSON = outStr
        }
    }

    var currentPlanSummary: JSONSanitizer.PlanSummary? {
        cachedPlanSummary
    }

    var jsonEditorPlaceholder: String {
        if directorTarget == .aiAgent {
            return t(
                "AI Agent sẽ tự động xuất thẳng sang CapCut. (Hoặc dán JSON thủ công vào đây nếu cần)",
                "AI Agent exports directly to CapCut automatically. (Or paste a manual JSON script here)"
            )
        }
        return t(
            "Bấm 'Copy Yêu Cầu Đạo Diễn' -> gửi AI -> dán kịch bản JSON vào đây.",
            "Click 'Copy Director Prompt' -> send to AI -> paste JSON script here."
        )
    }

    var canGenerateProject: Bool {
        !isRunning && sanitizedJSON != nil
    }

    var projectRootURL: URL {
        // 1. Standalone All-in-One CAedit.app bundle (100% portable across Apple Silicon Macs!)
        if let resURL = Bundle.main.resourceURL,
           FileManager.default.fileExists(atPath: resURL.appendingPathComponent("Engine/pipeline.py").path) {
            return resURL
        }
        // 2. Development workspace (swift run from source folder)
        let cwd = URL(fileURLWithPath: FileManager.default.currentDirectoryPath)
        if FileManager.default.fileExists(atPath: cwd.appendingPathComponent("Engine/pipeline.py").path) {
            return cwd
        }
        let bundleParent = Bundle.main.bundleURL.deletingLastPathComponent()
        if FileManager.default.fileExists(atPath: bundleParent.appendingPathComponent("Engine/pipeline.py").path) {
            return bundleParent
        }
        return cwd
    }

    var isBundledApp: Bool {
        if let resURL = Bundle.main.resourceURL,
           FileManager.default.fileExists(atPath: resURL.appendingPathComponent("Engine/pipeline.py").path) {
            return true
        }
        return false
    }

    /// Unified editable shared data folder in ~/Documents/CAedit_Data (Models.nosync, HyperFrames_Library, Theme_Packs, Style_Profiles, Skills, Cache)
    var caeditDataRootURL: URL {
        let docs = FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent("Documents", isDirectory: true)
        let dir = docs.appendingPathComponent("CAedit_Data", isDirectory: true)
        try? FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
        return dir
    }

    var writableStyleProfilesURL: URL {
        let dst = caeditDataRootURL.appendingPathComponent("Style_Profiles", isDirectory: true)
        let fm = FileManager.default
        try? fm.createDirectory(at: dst, withIntermediateDirectories: true)
        let bundled = projectRootURL.appendingPathComponent("Workspace/Style_Profiles", isDirectory: true)
        if let items = try? fm.contentsOfDirectory(at: bundled, includingPropertiesForKeys: nil) {
            for item in items {
                let target = dst.appendingPathComponent(item.lastPathComponent)
                if !fm.fileExists(atPath: target.path) {
                    try? fm.copyItem(at: item, to: target)
                }
            }
        }
        return dst
    }

    var writableMotionCacheURL: URL {
        let dst = caeditDataRootURL.appendingPathComponent("Cache/Motion_Overlays", isDirectory: true)
        try? FileManager.default.createDirectory(at: dst, withIntermediateDirectories: true)
        return dst
    }

    var capCutDraftsRootURL: URL {
        FileManager.default.homeDirectoryForCurrentUser
            .appendingPathComponent("Movies/CapCut/User Data/Projects/com.lveditor.draft")
    }

    var capCutBackupsDirURL: URL {
        let dst = caeditDataRootURL.appendingPathComponent("Cache/CapCut_Backups", isDirectory: true)
        try? FileManager.default.createDirectory(at: dst, withIntermediateDirectories: true)
        return dst
    }

    /// Cache subfolder stored directly inside the user's source footage folder: `<source>/Analysis_Cache/`.
    func analysisCacheDirURL(for directory: String) -> URL {
        URL(fileURLWithPath: directory).appendingPathComponent("Analysis_Cache", isDirectory: true)
    }

    /// Cache JSON file URL inside `<source>/Analysis_Cache/analysis_<mode>.json`.
    func analysisCacheURL(for directory: String, mode: DirectorMode) -> URL {
        analysisCacheDirURL(for: directory).appendingPathComponent("analysis_\(mode.rawValue).json")
    }

    /// Checks Workspace/Analysis_Cache/ and immediately loads saved JSON analysis if present.
    @discardableResult
    func loadCachedAnalysisIfAvailable() -> Bool {
        guard !sourceDirectory.isEmpty else {
            isLoadedFromCache = false
            cacheBadgeText = ""
            cacheClipCountMismatch = false
            return false
        }
        let cacheURL = analysisCacheURL(for: sourceDirectory, mode: selectedMode)
        guard FileManager.default.fileExists(atPath: cacheURL.path),
              let content = try? String(contentsOf: cacheURL, encoding: .utf8),
              let data = content.data(using: .utf8),
              let obj = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
              let clips = obj["clips"] as? [[String: Any]] else {
            lastContextJSON = ""
            isPreprocessDone = false
            isLoadedFromCache = false
            cacheBadgeText = ""
            cacheClipCountMismatch = false
            return false
        }

        lastContextJSON = content
        isPreprocessDone = true
        isLoadedFromCache = true
        var foundLogs = Set<String>()
        if let arr = obj["detected_log_profiles"] as? [String] {
            for p in arr where !p.isEmpty { foundLogs.insert(p) }
        }
        for c in clips {
            if let m = c["metadata"] as? [String: Any],
               (m["color_space"] as? String) == "LOG",
               let lp = m["log_profile"] as? String, !lp.isEmpty {
                foundLogs.insert(lp)
            }
        }
        detectedLogProfiles = Array(foundLogs).sorted()
        if let miss = obj["missing_luts"] as? [String], !miss.isEmpty {
            missingLUTs = miss
            showMissingDeLogAlert = true
        } else {
            missingLUTs = []
        }
        resetTwoPassState()
        aiResponseJSON = ""
        progressCurrent = clips.count
        progressTotal = clips.count
        currentPhaseLabel = ""

        var timeLabel = ""
        if let attrs = try? FileManager.default.attributesOfItem(atPath: cacheURL.path),
           let modDate = attrs[.modificationDate] as? Date {
            let fmt = DateFormatter()
            fmt.dateFormat = "dd/MM HH:mm"
            timeLabel = fmt.string(from: modDate)
        }
        let cachedCount = clips.count
        let mismatch = (sourceClipCount > 0 && cachedCount != sourceClipCount)
        cacheClipCountMismatch = mismatch
        if mismatch {
            cacheBadgeText = "Dữ liệu cũ (\(cachedCount)→\(sourceClipCount) clip) · nên phân tích lại"
            showBanner("Thư mục vừa thay đổi (\(cachedCount)→\(sourceClipCount) clip) — bạn nên phân tích lại", isError: true)
        } else {
            cacheBadgeText = timeLabel.isEmpty
                ? "Đã phân tích (\(cachedCount) clip)"
                : "Đã phân tích · \(cachedCount) clip · \(timeLabel)"
            showBanner("Đã có sẵn dữ liệu phân tích (\(cachedCount) clip) — dùng ngay được rồi!")
        }
        appendLog("[Cache] Đã nạp dữ liệu phân tích (\(cacheURL.lastPathComponent)).")
        return true
    }

    var hasLearnedTextDNAForSelectedMode: Bool {
        let dir = writableStyleProfilesURL
        let dna = dir.appendingPathComponent("learned_text_dna_\(selectedMode.rawValue).json").path
        let ref = dir.appendingPathComponent("ref_blueprint_\(selectedMode.rawValue).json").path
        return FileManager.default.fileExists(atPath: dna) || FileManager.default.fileExists(atPath: ref)
    }

    func resetTwoPassState() {
        // No-op kept for clean call sites
    }

    func showBanner(_ message: String, isError: Bool = false) {
        statusBanner = message
        statusBannerIsError = isError
        DispatchQueue.main.asyncAfter(deadline: .now() + 5.0) {
            if self.statusBanner == message {
                self.statusBanner = nil
            }
        }
    }

    func refreshStorage() {
        freeSpaceGB = StorageChecker.freeDiskSpaceGB()
        if isStorageLow {
            appendLog("[WARN] Dung lượng SSD thấp: \(String(format: "%.1f", freeSpaceGB)) GB (< 50 GB).")
        }
    }

    func refreshDBBackups() {
        let dir = capCutBackupsDirURL
        guard let files = try? FileManager.default.contentsOfDirectory(
            at: dir,
            includingPropertiesForKeys: [.contentModificationDateKey],
            options: [.skipsHiddenFiles]
        ) else {
            availableDBBackups = []
            return
        }
        let sorted = files
            .filter { $0.lastPathComponent.hasPrefix("root_meta_info_") && $0.pathExtension == "json" }
            .sorted { $0.lastPathComponent > $1.lastPathComponent }

        availableDBBackups = sorted.map { url in
            let raw = url.deletingPathExtension().lastPathComponent
                .replacingOccurrences(of: "root_meta_info_", with: "")
            let pretty = Self.formatBackupTimestamp(raw)
            return DBBackupItem(id: url.path, url: url, displayName: pretty)
        }
    }

    private static func formatBackupTimestamp(_ raw: String) -> String {
        // Expect YYYYMMDD_HHMMSS
        let parts = raw.split(separator: "_")
        guard parts.count == 2, parts[0].count == 8, parts[1].count == 6 else { return raw }
        let d = String(parts[0])
        let t = String(parts[1])
        let yyyy = d.prefix(4)
        let mm = d.dropFirst(4).prefix(2)
        let dd = d.dropFirst(6).prefix(2)
        let hh = t.prefix(2)
        let mi = t.dropFirst(2).prefix(2)
        let ss = t.dropFirst(4).prefix(2)
        return "\(dd)/\(mm)/\(yyyy) · \(hh):\(mi):\(ss)"
    }

    func restoreLatestCapCutBackup() {
        refreshDBBackups()
        guard let latest = availableDBBackups.first else {
            showBanner("Chưa có bản sao lưu Database CapCut nào.", isError: true)
            appendLog("[WARN] No CapCut database backup found to restore.")
            return
        }
        restoreCapCutDatabase(from: latest)
    }

    func restoreCapCutDatabase(from backup: DBBackupItem) {
        let targetDB = capCutDraftsRootURL.appendingPathComponent("root_meta_info.json")
        guard FileManager.default.fileExists(atPath: backup.url.path) else {
            showBanner("Không tìm thấy file sao lưu.", isError: true)
            return
        }

        // Safely quit CapCut if currently running before overwriting root_meta_info.json
        let quitProc = Process()
        quitProc.executableURL = URL(fileURLWithPath: "/usr/bin/osascript")
        quitProc.arguments = ["-e", "if application \"CapCut\" is running then tell application \"CapCut\" to quit"]
        try? quitProc.run()
        quitProc.waitUntilExit()
        Thread.sleep(forTimeInterval: 0.6)

        do {
            let tempURL = capCutDraftsRootURL.appendingPathComponent("root_meta_info.restoring.tmp")
            if FileManager.default.fileExists(atPath: tempURL.path) {
                try FileManager.default.removeItem(at: tempURL)
            }
            try FileManager.default.copyItem(at: backup.url, to: tempURL)
            if FileManager.default.fileExists(atPath: targetDB.path) {
                try FileManager.default.removeItem(at: targetDB)
            }
            try FileManager.default.moveItem(at: tempURL, to: targetDB)
            appendLog("[OK] Đã khôi phục Database CapCut về mốc \(backup.displayName).")
            showBanner("Đã khôi phục Database CapCut (\(backup.displayName))")
        } catch {
            appendLog("[ERROR] Khôi phục Database thất bại: \(error.localizedDescription)")
            showBanner("Lỗi khôi phục Database: \(error.localizedDescription)", isError: true)
        }
    }

    func openCapCutProjectsFolder() {
        NSWorkspace.shared.open(capCutDraftsRootURL)
    }

    var contactSheetURLs: [URL] {
        guard !sourceDirectory.isEmpty else { return [] }
        let cacheDir = URL(fileURLWithPath: sourceDirectory).appendingPathComponent("Analysis_Cache")
        let rootItems = (try? FileManager.default.contentsOfDirectory(at: cacheDir, includingPropertiesForKeys: nil)) ?? []
        let rootSheets = rootItems
            .filter { $0.lastPathComponent.hasPrefix("director_contact_sheet") && $0.pathExtension.lowercased() == "jpg" }
            .sorted { $0.lastPathComponent < $1.lastPathComponent }
        if !rootSheets.isEmpty {
            return rootSheets
        }
        // Archive mode: per-folder contact sheets live under Analysis_Cache/folders/<slug>/contact_sheet*.jpg
        let foldersDir = cacheDir.appendingPathComponent("folders", isDirectory: true)
        guard let subdirs = try? FileManager.default.contentsOfDirectory(at: foldersDir, includingPropertiesForKeys: [.isDirectoryKey], options: [.skipsHiddenFiles]) else {
            return []
        }
        var archiveSheets: [URL] = []
        for sub in subdirs.sorted(by: { $0.lastPathComponent < $1.lastPathComponent }) {
            let subItems = (try? FileManager.default.contentsOfDirectory(at: sub, includingPropertiesForKeys: nil)) ?? []
            archiveSheets += subItems
                .filter { $0.lastPathComponent.hasPrefix("contact_sheet") && $0.pathExtension.lowercased() == "jpg" }
                .sorted { $0.lastPathComponent < $1.lastPathComponent }
        }
        return archiveSheets
    }

    var contactSheetURL: URL? { contactSheetURLs.first }

    func revealContactSheetInFinder() {
        let urls = contactSheetURLs
        guard !urls.isEmpty else {
            showBanner("Chưa có ảnh Contact Sheet — hãy phân tích footage trước.", isError: true)
            return
        }
        NSWorkspace.shared.activateFileViewerSelecting(urls)
    }

    func openCapCutApp() {
        if let appURL = NSWorkspace.shared.urlForApplication(withBundleIdentifier: "com.lemon.lvoverseas") {
            NSWorkspace.shared.openApplication(at: appURL, configuration: NSWorkspace.OpenConfiguration())
        } else {
            let fallback = URL(fileURLWithPath: "/Applications/CapCut.app")
            NSWorkspace.shared.open(fallback)
        }
    }

    func setSourceDirectory(_ url: URL) {
        var isDir: ObjCBool = false
        guard FileManager.default.fileExists(atPath: url.path, isDirectory: &isDir), isDir.boolValue else { return }
        if sourceDirectory != url.path {
            resetTwoPassState()
            aiResponseJSON = ""
            isPreprocessDone = false
            isLoadedFromCache = false
            cacheBadgeText = ""
            cacheClipCountMismatch = false
            progressCurrent = 0
            progressTotal = 0
            currentPhaseLabel = ""
        }
        sourceDirectory = url.path
        sourceClipCount = countMediaFiles(in: url)
        appendLog("[IO] Đã chọn nguồn: \(url.lastPathComponent) (\(sourceClipCount) files)")
        loadCachedAnalysisIfAvailable()
    }

    private func countMediaFiles(in dir: URL) -> Int {
        let exts: Set<String> = ["mp4", "mov", "m4v", "mkv", "mxf", "wav", "mp3", "m4a"]
        guard let enumerator = FileManager.default.enumerator(
            at: dir,
            includingPropertiesForKeys: [.isRegularFileKey],
            options: [.skipsHiddenFiles]
        ) else { return 0 }
        var count = 0
        for case let fileURL as URL in enumerator {
            if fileURL.pathComponents.contains("Analysis_Cache") {
                continue
            }
            if exts.contains(fileURL.pathExtension.lowercased()) {
                count += 1
            }
        }
        return count
    }

    func browseSourceDirectory() {
        let panel = NSOpenPanel()
        panel.canChooseFiles = false
        panel.canChooseDirectories = true
        panel.allowsMultipleSelection = false
        panel.prompt = "Chọn thư mục"
        if panel.runModal() == .OK, let url = panel.url {
            setSourceDirectory(url)
        }
    }

    func learnStyleFromCapCutProjects() {
        guard !isRunning else { return }
        let panel = NSOpenPanel()
        panel.canChooseFiles = true
        panel.canChooseDirectories = true
        panel.allowsMultipleSelection = true
        panel.allowedContentTypes = [.folder, .movie, .mpeg4Movie, .quickTimeMovie]
        panel.prompt = "Học Style"
        panel.message = "Chọn dự án CapCut mẫu (hoặc dự án EROS đã sửa tay) HOẶC video mẫu (.mp4/.mov) cho '\(selectedMode.label)'"
        if FileManager.default.fileExists(atPath: capCutDraftsRootURL.path) {
            panel.directoryURL = capCutDraftsRootURL
        }
        guard panel.runModal() == .OK, !panel.urls.isEmpty else { return }
        learnFromURLs(panel.urls)
    }

    func learnFromURLs(_ urls: [URL]) {
        guard !isRunning, !urls.isEmpty else { return }
        let root = projectRootURL
        let scriptPath = root.appendingPathComponent("Engine/smart_learner.py").path
        let profilesDir = writableStyleProfilesURL.path
        var args = [scriptPath, "--mode", selectedMode.rawValue, "--profiles-dir", profilesDir, "--inputs"]
        args += urls.map { $0.path }

        isRunning = true
        progressCurrent = 0
        progressTotal = 0
        currentPhaseLabel = "Đang học phong cách '\(selectedMode.label)'..."
        currentStageText = urls.map { $0.lastPathComponent }.joined(separator: ", ")
        appendLog("[Learn] Smart-learning '\(selectedMode.label)' from \(currentStageText)...")
        runPythonProcess(arguments: args) { [weak self] exitCode in
            guard let self else { return }
            self.isRunning = false
            self.currentPhaseLabel = ""
            self.objectWillChange.send()
            if exitCode == 0 {
                self.appendLog("[OK] Đã học xong Style '\(self.selectedMode.label)'!")
                self.showBanner("Đã học xong Style '\(self.selectedMode.label)'")
            } else {
                self.appendLog("[ERROR] Smart Learner exited with code \(exitCode).")
                self.showBanner("Học Style thất bại (mã \(exitCode))", isError: true)
            }
        }
    }

    func appendLog(_ line: String) {
        let clean = line.trimmingCharacters(in: .newlines)
        guard !clean.isEmpty else { return }

        if clean.hasPrefix("[PHASE] ") {
            let label = String(clean.dropFirst("[PHASE] ".count)).trimmingCharacters(in: .whitespaces)
            currentPhaseLabel = label
            progressCurrent = 0
            phaseStartDate = Date()
            return
        }

        if clean.hasPrefix("[PROGRESS] ") {
            let payload = String(clean.dropFirst("[PROGRESS] ".count))
            let parts = payload.split(separator: " ", maxSplits: 1)
            if let ratio = parts.first {
                let nums = ratio.split(separator: "/")
                if nums.count == 2, let cur = Int(nums[0]), let tot = Int(nums[1]) {
                    if cur == 0 || tot != progressTotal {
                        phaseStartDate = Date()
                    }
                    progressCurrent = cur
                    progressTotal = tot
                }
            }
            currentStageText = parts.count > 1 ? String(parts[1]) : payload
            return
        }

        if clean.hasPrefix("[QC] ") {
            lastQCReport = String(clean.dropFirst("[QC] ".count)).trimmingCharacters(in: .whitespaces)
            consoleLogs.append(clean)
            return
        }

        if clean.hasPrefix("[LOG_DETECTED] ") {
            let listStr = String(clean.dropFirst("[LOG_DETECTED] ".count))
            let profiles = listStr.split(separator: ",").map { $0.trimmingCharacters(in: .whitespaces) }.filter { !$0.isEmpty }
            detectedLogProfiles = profiles
            consoleLogs.append("[Color] Phát hiện footage LOG: \(profiles.joined(separator: ", ")).")
            return
        }

        if clean.hasPrefix("[LUT_MISSING] ") {
            let listStr = String(clean.dropFirst("[LUT_MISSING] ".count))
            let profiles = listStr.split(separator: ",").map { $0.trimmingCharacters(in: .whitespaces) }.filter { !$0.isEmpty }
            missingLUTs = profiles
            if !profiles.isEmpty {
                showMissingDeLogAlert = true
            }
            consoleLogs.append("[WARN] Thiếu LUT .cube cho footage LOG: \(profiles.joined(separator: ", ")).")
            return
        }

        consoleLogs.append(clean)
        if consoleLogs.count > 400 {
            consoleLogs.removeFirst(consoleLogs.count - 400)
        }
    }

    func importLUTFile(for profile: String) {
        let panel = NSOpenPanel()
        panel.canChooseFiles = true
        panel.canChooseDirectories = false
        panel.allowsMultipleSelection = false
        panel.allowedContentTypes = [.init(filenameExtension: "cube")!].compactMap { $0 }
        panel.prompt = t("Import LUT (.cube)", "Import LUT (.cube)")
        panel.message = t("Chọn file .cube LUT cho \(profile)", "Select .cube LUT file for \(profile)")

        guard panel.runModal() == .OK, let sourceURL = panel.url else { return }

        let targetFilename: String
        switch profile {
        case "Sony S-Log3": targetFilename = "Sony_SLog3_to_Rec709.cube"
        case "Apple Log": targetFilename = "Apple_Log_to_Rec709.cube"
        case "DJI D-Log M": targetFilename = "DJI_DLogM_to_Rec709.cube"
        default: targetFilename = profile.replacingOccurrences(of: " ", with: "_") + ".cube"
        }

        let sharedDir = caeditDataRootURL.appendingPathComponent("Shared_Assets/LUTS")
        let bundleDir = projectRootURL.appendingPathComponent("Workspace/Shared_Assets/LUTS")
        do {
            // Always write to ~/Documents/CAedit_Data/Shared_Assets/LUTS first (guaranteed writable)
            try FileManager.default.createDirectory(at: sharedDir, withIntermediateDirectories: true)
            let sharedDest = sharedDir.appendingPathComponent(targetFilename)
            if FileManager.default.fileExists(atPath: sharedDest.path) {
                try FileManager.default.removeItem(at: sharedDest)
            }
            try FileManager.default.copyItem(at: sourceURL, to: sharedDest)

            // Best-effort mirror to workspace/bundle dir (ignore read-only .app bundle errors)
            if bundleDir.standardizedFileURL != sharedDir.standardizedFileURL {
                try? FileManager.default.createDirectory(at: bundleDir, withIntermediateDirectories: true)
                let bundleDest = bundleDir.appendingPathComponent(targetFilename)
                try? FileManager.default.removeItem(at: bundleDest)
                try? FileManager.default.copyItem(at: sourceURL, to: bundleDest)
            }

            missingLUTs.removeAll { $0 == profile }
            if missingLUTs.isEmpty { showMissingDeLogAlert = false }
            showBanner(t("Đã cập nhật file DeLog (.cube) cho \(profile)", "Updated DeLog LUT (.cube) for \(profile)"))
            appendLog("[OK] Saved DeLog LUT (\(sourceURL.lastPathComponent)) for \(profile)")
        } catch {
            appendLog("[ERROR] Failed to save LUT: \(error.localizedDescription)")
        }
    }

    func stopActiveProcess() {
        guard let proc = activeProcess else { return }
        let pid = proc.processIdentifier
        if proc.isRunning {
            // Terminate child processes (e.g. ffmpeg workers) before terminating Python parent
            if pid > 0 {
                let killer = Process()
                killer.executableURL = URL(fileURLWithPath: "/usr/bin/pkill")
                killer.arguments = ["-TERM", "-P", "\(pid)"]
                try? killer.run()
                killer.waitUntilExit()
            }
            proc.terminate()
        }
        activeProcess = nil
        isRunning = false
        currentPhaseLabel = ""
        currentStageText = t("Đã dừng", "Stopped")
        appendLog(t("[WARN] Đã dừng tiến trình theo yêu cầu.", "[WARN] Process stopped by user."))
    }

    func runPreprocessingAndVAD() {
        refreshStorage()
        guard canRunPreprocess else { return }
        isRunning = true
        isPreprocessDone = false
        progressCurrent = 0
        progressTotal = 0
        detectedLogProfiles = []
        missingLUTs = []
        showMissingDeLogAlert = false
        resetTwoPassState()
        aiResponseJSON = ""
        phaseStartDate = Date()
        currentPhaseLabel = "Đang chuẩn bị phân tích..."
        currentStageText = "Đang kiểm tra tệp media..."

        let root = projectRootURL
        let scriptPath = root.appendingPathComponent("Engine/pipeline.py").path
        let modeStyleFile: String
        switch selectedMode {
        case .review:     modeStyleFile = "EROS_Style_Review.json"
        case .recap:      modeStyleFile = "EROS_Style_Recap.json"
        case .vlog:       modeStyleFile = "EROS_Style_Vlog.json"
        case .foodSilent: modeStyleFile = "EROS_Style_Food_Silent.json"
        }
        let styleDir = writableStyleProfilesURL
        let modeStyleURL = styleDir.appendingPathComponent(modeStyleFile)
        let fallbackStyleURL = styleDir.appendingPathComponent("EROS_Real_Style.json")
        let stylePath = FileManager.default.fileExists(atPath: modeStyleURL.path) ? modeStyleURL.path : fallbackStyleURL.path
        let cacheDirURL = analysisCacheDirURL(for: sourceDirectory)
        let outContextURL = analysisCacheURL(for: sourceDirectory, mode: selectedMode)
        try? FileManager.default.createDirectory(at: cacheDirURL, withIntermediateDirectories: true)
        let lutsDirURL = caeditDataRootURL.appendingPathComponent("Shared_Assets/LUTS", isDirectory: true)
        try? FileManager.default.createDirectory(at: lutsDirURL, withIntermediateDirectories: true)
        let lutsDir = lutsDirURL.path

        var args = [
            scriptPath,
            "--source", sourceDirectory,
            "--mode", selectedMode.rawValue,
            "--density", String(format: "%.2f", brollDensity),
            "--style", stylePath,
            "--out", outContextURL.path,
            "--luts-dir", lutsDir,
            "--lang", "auto"
        ]
        let trimmedBrief = customBriefPrompt.trimmingCharacters(in: .whitespacesAndNewlines)
        if !trimmedBrief.isEmpty {
            args += ["--brief", trimmedBrief]
        }

        appendLog("[SYS] Bắt đầu phân tích (\(selectedMode.label))...")
        runPythonProcess(arguments: args) { [weak self] exitCode in
            guard let self else { return }
            self.isRunning = false
            if exitCode == 0,
               let contextStr = try? String(contentsOf: outContextURL, encoding: .utf8) {
                self.lastContextJSON = contextStr
                self.isPreprocessDone = true
                self.isLoadedFromCache = true
                self.cacheClipCountMismatch = false
                let fmt = DateFormatter()
                fmt.dateFormat = "dd/MM HH:mm"
                self.cacheBadgeText = "Đã phân tích · \(self.sourceClipCount) clip · \(fmt.string(from: Date()))"
                self.currentPhaseLabel = "Phân tích hoàn tất"
                self.showBanner("Phân tích hoàn tất — sẵn sàng tạo kịch bản!")
                self.appendLog("[DONE] Đã lưu dữ liệu phân tích tại Analysis_Cache/\(outContextURL.lastPathComponent).")
            } else {
                self.currentPhaseLabel = ""
                self.appendLog("[ERROR] Pipeline kết thúc với mã lỗi \(exitCode).")
            }
        }
    }

    func copyDirectorPromptToClipboard() {
        let context = lastContextJSON.isEmpty ? "{}" : lastContextJSON
        if directorTarget == .aiAgent {
            let analysisPath = sourceDirectory.isEmpty
                ? "<Thư mục footage>/Analysis_Cache/analysis_\(selectedMode.rawValue).json"
                : analysisCacheURL(for: sourceDirectory, mode: selectedMode).path
            let sheetPaths = contactSheetURLs.map { $0.path }
            let agentPrompt = PromptBuilder.buildAgentOrchestrationPrompt(
                mode: selectedMode,
                sourceDirectory: sourceDirectory,
                analysisJSONPath: analysisPath,
                contactSheetPaths: sheetPaths,
                workspacePath: projectRootURL.path,
                capCutOutputRoot: capCutDraftsRootURL.path,
                contextJSON: context,
                customBrief: customBriefPrompt,
                themePackId: selectedThemePackId
            )
            writeClipboard(
                agentPrompt,
                label: "Đã copy Lệnh AI Agent (Antigravity) — dán vào phiên mới để dựng A–Z!",
                logMsg: "[AGENT] Đã copy Lệnh điều phối Antigravity (\(agentPrompt.count) ký tự · trỏ thẳng Analysis_Cache)."
            )
            return
        }

        let effectiveDensity = analyzedFootageSummary.map { Double($0.autoDensityPct) / 100.0 } ?? brollDensity
        let prompt = PromptBuilder.buildDirectorPrompt(
            mode: selectedMode,
            brollDensity: effectiveDensity,
            contextJSON: context,
            customBrief: customBriefPrompt,
            themePackId: selectedThemePackId
        )
        writeClipboard(
            prompt,
            label: "Đã copy yêu cầu Đạo diễn — gửi Gemini rồi dán kịch bản vào đây",
            logMsg: "[BRIDGE] Đã copy Yêu cầu Đạo diễn (\(prompt.count) ký tự — đã nén gọn Context)."
        )
    }

    func pasteFromClipboard() {
        if let pasted = NSPasteboard.general.string(forType: .string), !pasted.isEmpty {
            aiResponseJSON = pasted
        }
    }

    private func writeClipboard(_ text: String, label: String, logMsg: String) {
        let pb = NSPasteboard.general
        pb.clearContents()
        pb.setString(text, forType: .string)
        appendLog(logMsg)

        copyFeedbackLabel = label
        copyFeedback = true
        DispatchQueue.main.asyncAfter(deadline: .now() + 2.6) {
            self.copyFeedback = false
        }
    }

    func generateCapCutProject() {
        guard let validJSON = sanitizedJSON else {
            appendLog("[ERROR] JSON chưa hợp lệ.")
            return
        }
        isRunning = true
        lastQCReport = ""
        currentPhaseLabel = "Đang tạo dự án CapCut..."
        currentStageText = "Đang sao lưu & xuất timeline..."

        let root = projectRootURL
        let scriptPath = root.appendingPathComponent("Engine/capcut_engine.py").path
        let templatePath = root.appendingPathComponent("Workspace/CapCut_Templates/base_draft_content.json").path
        let outputRoot = capCutDraftsRootURL.path

        let planURL = FileManager.default.temporaryDirectory.appendingPathComponent("eros_ai_plan_\(UUID().uuidString).json")
        do {
            try validJSON.write(to: planURL, atomically: true, encoding: .utf8)
        } catch {
            appendLog("[ERROR] Lỗi ghi file tạm: \(error.localizedDescription)")
            isRunning = false
            return
        }

        let args = [
            scriptPath,
            "--plan", planURL.path,
            "--template", templatePath,
            "--output-root", outputRoot,
            "--live"
        ]

        let projTitle = currentPlanSummary?.projectName ?? "Dự án mới"
        appendLog("[ENGINE] Đang sao lưu root_meta_info.json & tạo dự án '\(projTitle)' vào CapCut...")
        runPythonProcess(arguments: args) { [weak self] exitCode in
            guard let self else { return }
            try? FileManager.default.removeItem(at: planURL)
            self.isRunning = false
            self.currentPhaseLabel = ""
            self.refreshDBBackups()
            if exitCode == 0 {
                self.appendLog("[OK] Đã tạo dự án '\(projTitle)' trong CapCut (đã sao lưu DB an toàn).")
                self.showBanner("Đã tạo '\(projTitle)' trong CapCut!")
            } else {
                self.appendLog("[ERROR] Tạo dự án thất bại (mã \(exitCode)).")
                self.showBanner("Tạo dự án thất bại (mã \(exitCode))", isError: true)
            }
        }
    }

    private var resolvedPythonURL: URL? {
        let candidates: [URL] = [
            Bundle.main.resourceURL?.appendingPathComponent("python_runtime/bin/python3.15"),
            Bundle.main.resourceURL?.appendingPathComponent("python_runtime/bin/python3"),
            projectRootURL.appendingPathComponent(".venv/bin/python3"),
            Bundle.main.resourceURL?.appendingPathComponent(".venv/bin/python3")
        ].compactMap { $0 }

        for candidate in candidates {
            if FileManager.default.isExecutableFile(atPath: candidate.path) {
                return candidate
            }
        }
        return nil
    }

    private func runPythonProcess(arguments: [String], completion: @escaping (Int32) -> Void) {
        let process = Process()
        var env = ProcessInfo.processInfo.environment
        let dataRoot = caeditDataRootURL
        let modelsDir = dataRoot.appendingPathComponent("Models.nosync", isDirectory: true)
        let modelsHub = modelsDir.appendingPathComponent("hub", isDirectory: true)
        try? FileManager.default.createDirectory(at: modelsHub, withIntermediateDirectories: true)
        env["PYTHONUNBUFFERED"] = "1"
        env["CAEDIT_DATA_DIR"] = dataRoot.path
        env["CAEDIT_MODELS_DIR"] = modelsDir.path
        env["HF_HOME"] = modelsDir.path
        env["HUGGINGFACE_HUB_CACHE"] = modelsHub.path
        env["CAEDIT_THEME_PACKS_DIR"] = dataRoot.appendingPathComponent("Theme_Packs").path
        env["CAEDIT_MOTION_CACHE_DIR"] = writableMotionCacheURL.path
        env["CAEDIT_STYLE_PROFILES_DIR"] = writableStyleProfilesURL.path
        env["CAEDIT_THEME_PACK_ID"] = selectedThemePackId
        env["CAEDIT_AUTO_GAIN"] = autoGainEnabled ? "1" : "0"
        env["CAEDIT_VLM_TIER"] = selectedVLMTier
        env["CAEDIT_LIVE_FROM_GUI"] = "1"

        // Inject bundled static ffmpeg/ffprobe & relocated Python runtime when running standalone CAedit.app
        if let resURL = Bundle.main.resourceURL {
            let bundledBin = resURL.appendingPathComponent("bin").path
            let existingPath = env["PATH"] ?? "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin"
            env["PATH"] = "\(bundledBin):/opt/homebrew/bin:/usr/local/bin:\(existingPath)"

            let pyHome = resURL.appendingPathComponent("python_runtime")
            if FileManager.default.fileExists(atPath: pyHome.appendingPathComponent("bin/python3.15").path)
                || FileManager.default.fileExists(atPath: pyHome.appendingPathComponent("bin/python3").path) {
                env["PYTHONHOME"] = pyHome.path
                let pySite = resURL.appendingPathComponent("python_site").path
                let engineDir = resURL.appendingPathComponent("Engine").path
                env["PYTHONPATH"] = "\(pySite):\(engineDir)"
                env["PYTHONNOUSERSITE"] = "1"
                env["PYTHONDONTWRITEBYTECODE"] = "1"
            }
        }
        process.environment = env

        if let venvPython = resolvedPythonURL {
            process.executableURL = venvPython
            process.arguments = ["-u"] + arguments
        } else {
            process.executableURL = URL(fileURLWithPath: "/usr/bin/env")
            process.arguments = ["python3", "-u"] + arguments
        }

        let pipe = Pipe()
        process.standardOutput = pipe
        process.standardError = pipe
        activeProcess = process

        final class StdoutLineBuffer: @unchecked Sendable {
            private let lock = NSLock()
            private var data = Data()

            func appendAndDrain(_ chunk: Data) -> [String] {
                var out: [String] = []
                lock.lock()
                data.append(chunk)
                while let nlIndex = data.firstIndex(of: 0x0A) {
                    let lineData = data.subdata(in: data.startIndex..<nlIndex)
                    data.removeSubrange(data.startIndex...nlIndex)
                    let s = String(decoding: lineData, as: UTF8.self)
                        .trimmingCharacters(in: CharacterSet(charactersIn: "\r"))
                    if !s.isEmpty { out.append(s) }
                }
                lock.unlock()
                return out
            }

            func flush(_ extra: Data) -> [String] {
                var out: [String] = []
                lock.lock()
                if !extra.isEmpty { data.append(extra) }
                if !data.isEmpty {
                    let tail = String(decoding: data, as: UTF8.self)
                    data.removeAll()
                    for raw in tail.components(separatedBy: .newlines) {
                        let s = raw.trimmingCharacters(in: CharacterSet(charactersIn: "\r"))
                        if !s.isEmpty { out.append(s) }
                    }
                }
                lock.unlock()
                return out
            }
        }

        let lineBuffer = StdoutLineBuffer()

        pipe.fileHandleForReading.readabilityHandler = { [weak self] handle in
            let chunk = handle.availableData
            guard !chunk.isEmpty else { return }
            let batch = lineBuffer.appendAndDrain(chunk)
            if !batch.isEmpty {
                Task { @MainActor in
                    for line in batch {
                        self?.appendLog(line)
                    }
                }
            }
        }

        process.terminationHandler = { [weak self] proc in
            pipe.fileHandleForReading.readabilityHandler = nil
            let rest = (try? pipe.fileHandleForReading.readToEnd()) ?? Data()
            let finalBatch = lineBuffer.flush(rest)
            Task { @MainActor in
                for line in finalBatch {
                    self?.appendLog(line)
                }
                self?.activeProcess = nil
                completion(proc.terminationStatus)
            }
        }

        do {
            try process.run()
        } catch {
            activeProcess = nil
            appendLog("[ERROR] Không thể chạy python3: \(error.localizedDescription)")
            completion(-1)
        }
    }
}
