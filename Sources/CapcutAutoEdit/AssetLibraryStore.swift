import AVFoundation
import AppKit
import Foundation
import SwiftUI

struct CapCutProjectOption: Identifiable, Hashable {
    var id: String { path }
    let name: String
    let path: String
}

enum AssetFilterKind: String, CaseIterable, Identifiable {
    case all = "all"
    case text = "text"
    case videoEffect = "video_effect"
    case transition = "transition"
    case sfx = "sfx"

    var id: String { rawValue }

    var label: String {
        switch self {
        case .all: return "Tất cả"
        case .text: return "Text & Template"
        case .videoEffect: return "Video Effects"
        case .transition: return "Transitions"
        case .sfx: return "Sound (SFX)"
        }
    }

    var icon: String {
        switch self {
        case .all: return "square.grid.2x2"
        case .text: return "textformat"
        case .videoEffect: return "sparkles"
        case .transition: return "arrow.left.arrow.right.square"
        case .sfx: return "waveform"
        }
    }
}

struct LibraryAssetItem: Identifiable {
    let id: String
    var kind: String
    var subtype: String
    var name: String
    var sourceProject: String
    var enabled: Bool
    var modes: Set<String>
    var thumbnailPath: String
    var audioPath: String
    var summary: String
    var aiRole: String
    var aiTags: [String]
    var aiNote: String
    var userRenamed: Bool
    var raw: [String: Any]

    func toDict() -> [String: Any] {
        var d = raw
        d["id"] = id
        d["kind"] = kind
        d["subtype"] = subtype
        d["name"] = name
        d["source_project"] = sourceProject
        d["enabled"] = enabled
        d["modes"] = Array(modes).sorted()
        d["thumbnail_path"] = thumbnailPath
        if !audioPath.isEmpty {
            d["audio_path"] = audioPath
        }
        d["summary"] = summary
        if !aiRole.isEmpty { d["ai_role"] = aiRole }
        if !aiTags.isEmpty { d["ai_tags"] = aiTags }
        if !aiNote.isEmpty { d["ai_note"] = aiNote }
        if userRenamed {
            d["user_renamed"] = true
        }
        return d
    }
}

@MainActor
final class AssetLibraryStore: ObservableObject {
    @Published var items: [LibraryAssetItem] = []
    @Published var localProjects: [CapCutProjectOption] = []
    @Published var selectedProjectPath: String = ""
    @Published var textSheets: [String: String] = [:]
    @Published var isExtracting: Bool = false
    @Published var statusMessage: String? = nil
    @Published var statusIsError: Bool = false
    @Published var playingSFXId: String? = nil

    private var sfxPlayer: AVPlayer?
    private var sfxEndObserver: NSObjectProtocol?
    private var rootMeta: [String: Any] = ["version": 2]

    private var appSupportProfilesDir: URL {
        let dir = FileManager.default.homeDirectoryForCurrentUser
            .appendingPathComponent("Documents/CAedit_Data/Style_Profiles")
        try? FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
        return dir
    }

    var libraryFileURL: URL {
        appSupportProfilesDir.appendingPathComponent("caedit_asset_library.json")
    }

    var thumbsDirURL: URL {
        let dir = appSupportProfilesDir.appendingPathComponent("Asset_Thumbs")
        try? FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
        return dir
    }

    private func resolveEngineDir() -> URL {
        if let res = Bundle.main.resourceURL {
            let bundled = res.appendingPathComponent("Engine")
            if FileManager.default.fileExists(atPath: bundled.appendingPathComponent("asset_library.py").path) {
                return bundled
            }
        }
        return URL(fileURLWithPath: FileManager.default.currentDirectoryPath).appendingPathComponent("Engine")
    }

    private func resolvePythonAndEnv() -> (URL, [String: String]) {
        let fm = FileManager.default
        var env = ProcessInfo.processInfo.environment
        env["PYTHONUNBUFFERED"] = "1"
        let engineDir = resolveEngineDir()

        if let res = Bundle.main.resourceURL {
            let pyHome = res.appendingPathComponent("python_runtime")
            let bundledPy = pyHome.appendingPathComponent("bin/python3.15")
            if fm.isExecutableFile(atPath: bundledPy.path) {
                env["PYTHONHOME"] = pyHome.path
                env["PYTHONPATH"] = "\(res.appendingPathComponent("python_site").path):\(engineDir.path)"
                env["PYTHONNOUSERSITE"] = "1"
                env["PYTHONDONTWRITEBYTECODE"] = "1"
                return (bundledPy, env)
            }
        }
        let venvPy = URL(fileURLWithPath: fm.currentDirectoryPath).appendingPathComponent(".venv/bin/python3")
        if fm.isExecutableFile(atPath: venvPy.path) {
            env["PYTHONPATH"] = engineDir.path
            return (venvPy, env)
        }
        env["PYTHONPATH"] = engineDir.path
        return (URL(fileURLWithPath: "/usr/bin/python3"), env)
    }

    private func runAssetScript(args: [String]) async -> (Int32, String, String) {
        let (pyURL, env) = resolvePythonAndEnv()
        let scriptPath = resolveEngineDir().appendingPathComponent("asset_library.py").path
        return await withCheckedContinuation { cont in
            DispatchQueue.global(qos: .userInitiated).async {
                let proc = Process()
                proc.executableURL = pyURL
                proc.arguments = ["-u", scriptPath] + args
                proc.environment = env
                let outPipe = Pipe()
                let errPipe = Pipe()
                proc.standardOutput = outPipe
                proc.standardError = errPipe
                do {
                    try proc.run()
                    let outData = outPipe.fileHandleForReading.readDataToEndOfFile()
                    let errData = errPipe.fileHandleForReading.readDataToEndOfFile()
                    proc.waitUntilExit()
                    let outStr = String(data: outData, encoding: .utf8) ?? ""
                    let errStr = String(data: errData, encoding: .utf8) ?? ""
                    cont.resume(returning: (proc.terminationStatus, outStr, errStr))
                } catch {
                    cont.resume(returning: (-1, "", error.localizedDescription))
                }
            }
        }
    }

    // MARK: - Load & Persist

    func refreshAll() {
        loadLibrary()
        Task {
            await refreshLocalProjects()
        }
    }

    func refreshLocalProjects() async {
        let (code, out, _) = await runAssetScript(args: ["list-projects"])
        guard code == 0,
              let data = out.data(using: .utf8),
              let arr = try? JSONSerialization.jsonObject(with: data) as? [[String: Any]] else {
            return
        }
        let list = arr.compactMap { d -> CapCutProjectOption? in
            guard let name = d["name"] as? String, let path = d["path"] as? String else { return nil }
            return CapCutProjectOption(name: name, path: path)
        }
        localProjects = list
        if selectedProjectPath.isEmpty, let first = list.first {
            selectedProjectPath = first.path
        }
    }

    func loadLibrary() {
        guard FileManager.default.fileExists(atPath: libraryFileURL.path),
              let data = try? Data(contentsOf: libraryFileURL),
              let obj = try? JSONSerialization.jsonObject(with: data) as? [String: Any] else {
            items = []
            textSheets = [:]
            return
        }
        rootMeta = obj
        textSheets = (obj["text_sheets"] as? [String: String]) ?? [:]
        let rawItems = (obj["items"] as? [[String: Any]]) ?? []
        items = rawItems.compactMap { d -> LibraryAssetItem? in
            guard let id = d["id"] as? String,
                  let kind = d["kind"] as? String,
                  let name = d["name"] as? String else {
                return nil
            }
            let modesArr = (d["modes"] as? [String]) ?? ["review", "recap", "vlog", "food_silent"]
            return LibraryAssetItem(
                id: id,
                kind: kind,
                subtype: (d["subtype"] as? String) ?? kind,
                name: name,
                sourceProject: (d["source_project"] as? String) ?? "",
                enabled: (d["enabled"] as? Bool) ?? true,
                modes: Set(modesArr),
                thumbnailPath: (d["thumbnail_path"] as? String) ?? "",
                audioPath: (d["audio_path"] as? String) ?? "",
                summary: (d["summary"] as? String) ?? "",
                aiRole: (d["ai_role"] as? String) ?? "",
                aiTags: (d["ai_tags"] as? [String]) ?? [],
                aiNote: (d["ai_note"] as? String) ?? "",
                userRenamed: (d["user_renamed"] as? Bool) ?? false,
                raw: d
            )
        }
    }

    private func saveLibrary(rebuildSheets: Bool = false) {
        var obj = rootMeta
        obj["version"] = 2
        obj["items"] = items.map { $0.toDict() }
        obj["text_sheets"] = textSheets
        if let data = try? JSONSerialization.data(withJSONObject: obj, options: [.prettyPrinted]) {
            try? data.write(to: libraryFileURL, options: .atomic)
        }
        if rebuildSheets {
            Task {
                let (code, out, _) = await runAssetScript(args: [
                    "rebuild-sheets",
                    "--library", libraryFileURL.path,
                    "--thumbs-dir", thumbsDirURL.path
                ])
                if code == 0,
                   let d = out.data(using: .utf8),
                   let sheets = try? JSONSerialization.jsonObject(with: d) as? [String: String] {
                    textSheets = sheets
                }
            }
        }
    }

    // MARK: - Extract from CapCut Project

    func extractSelectedProject() {
        guard !selectedProjectPath.isEmpty else { return }
        extractFromProject(path: selectedProjectPath)
    }

    func browseAndExtractProject() {
        let panel = NSOpenPanel()
        panel.canChooseFiles = false
        panel.canChooseDirectories = true
        panel.allowsMultipleSelection = false
        panel.message = "Chọn thư mục dự án CapCut chứa các Text Template, Effects & Sound Effects mẫu"
        let draftsDir = FileManager.default.homeDirectoryForCurrentUser
            .appendingPathComponent("Movies/CapCut/User Data/Projects/com.lveditor.draft")
        if FileManager.default.fileExists(atPath: draftsDir.path) {
            panel.directoryURL = draftsDir
        }
        if panel.runModal() == .OK, let url = panel.url {
            selectedProjectPath = url.path
            extractFromProject(path: url.path)
        }
    }

    func extractFromProject(path: String) {
        isExtracting = true
        statusMessage = "Đang trích xuất Text, Effects & Sound từ dự án CapCut..."
        statusIsError = false

        Task {
            let (code, out, err) = await runAssetScript(args: [
                "extract",
                "--project", path,
                "--library", libraryFileURL.path,
                "--thumbs-dir", thumbsDirURL.path
            ])
            isExtracting = false
            if code == 0,
               let data = out.data(using: .utf8),
               let res = try? JSONSerialization.jsonObject(with: data) as? [String: Any] {
                loadLibrary()
                let added = (res["added"] as? [String: Int]) ?? [:]
                let nText = added["text"] ?? 0
                let nVfx = added["video_effect"] ?? 0
                let nTrn = added["transition"] ?? 0
                let nSfx = added["sfx"] ?? 0
                let dups = (res["skipped_duplicates"] as? Int) ?? 0
                let projName = (res["source_project"] as? String) ?? URL(fileURLWithPath: path).lastPathComponent
                let dupNote = dups > 0 ? " (đã lọc bỏ \(dups) trùng lặp)" : ""
                statusMessage = "Trích xuất '\(projName)': +\(nText) Text · +\(nVfx) Effect · +\(nTrn) Transition · +\(nSfx) Sound\(dupNote)"
                statusIsError = false
            } else {
                statusMessage = "Lỗi trích xuất: \(err.isEmpty ? out : err)"
                statusIsError = true
            }
        }
    }

    func extractAllProjects() {
        isExtracting = true
        statusMessage = "Đang quét toàn bộ dự án CapCut cục bộ & lọc trùng lặp..."
        statusIsError = false

        Task {
            let (code, out, err) = await runAssetScript(args: [
                "extract-all",
                "--library", libraryFileURL.path,
                "--thumbs-dir", thumbsDirURL.path
            ])
            isExtracting = false
            if code == 0,
               let data = out.data(using: .utf8),
               let res = try? JSONSerialization.jsonObject(with: data) as? [String: Any] {
                loadLibrary()
                let scanned = (res["scanned_projects"] as? Int) ?? 0
                let added = (res["added"] as? [String: Int]) ?? [:]
                let nText = added["text"] ?? 0
                let nVfx = added["video_effect"] ?? 0
                let nTrn = added["transition"] ?? 0
                let nSfx = added["sfx"] ?? 0
                let dups = (res["skipped_duplicates"] as? Int) ?? 0
                let dupNote = dups > 0 ? " (đã lọc bỏ \(dups) trùng lặp)" : ""
                statusMessage = "Đã quét \(scanned) dự án: +\(nText) Text · +\(nVfx) Effect · +\(nTrn) Transition · +\(nSfx) Sound\(dupNote)"
                statusIsError = false
            } else {
                statusMessage = "Lỗi quét toàn bộ dự án: \(err.isEmpty ? out : err)"
                statusIsError = true
            }
        }
    }

    // MARK: - User Curation Actions

    func toggleEnabled(id: String) {
        guard let idx = items.firstIndex(where: { $0.id == id }) else { return }
        items[idx].enabled.toggle()
        saveLibrary(rebuildSheets: items[idx].kind == "text")
    }

    func toggleMode(id: String, mode: String) {
        guard let idx = items.firstIndex(where: { $0.id == id }) else { return }
        if items[idx].modes.contains(mode) {
            items[idx].modes.remove(mode)
        } else {
            items[idx].modes.insert(mode)
        }
        saveLibrary(rebuildSheets: items[idx].kind == "text")
    }

    func rename(id: String, newName: String) {
        let trimmed = newName.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty, let idx = items.firstIndex(where: { $0.id == id }) else { return }
        items[idx].name = trimmed
        items[idx].userRenamed = true
        saveLibrary(rebuildSheets: items[idx].kind == "text")
    }

    func delete(id: String) {
        guard let idx = items.firstIndex(where: { $0.id == id }) else { return }
        let wasText = (items[idx].kind == "text")
        if playingSFXId == id { stopSFX() }
        items.remove(at: idx)
        saveLibrary(rebuildSheets: wasText)
    }

    // MARK: - SFX Audio Preview (AVPlayer handles CapCut's M4A-in-MP3 files cleanly!)

    func togglePlaySFX(_ item: LibraryAssetItem) {
        if playingSFXId == item.id {
            stopSFX()
            return
        }
        stopSFX()
        guard !item.audioPath.isEmpty, FileManager.default.fileExists(atPath: item.audioPath) else {
            statusMessage = "Không tìm thấy file âm thanh: \(item.name)"
            statusIsError = true
            return
        }
        let url = URL(fileURLWithPath: item.audioPath)
        let playerItem = AVPlayerItem(url: url)
        let player = AVPlayer(playerItem: playerItem)
        player.volume = 1.0
        sfxPlayer = player
        playingSFXId = item.id

        let playedId = item.id
        sfxEndObserver = NotificationCenter.default.addObserver(
            forName: .AVPlayerItemDidPlayToEndTime,
            object: playerItem,
            queue: .main
        ) { [weak self] _ in
            Task { @MainActor [weak self] in
                if self?.playingSFXId == playedId {
                    self?.stopSFX()
                }
            }
        }
        player.play()
    }

    func stopSFX() {
        sfxPlayer?.pause()
        sfxPlayer = nil
        if let obs = sfxEndObserver {
            NotificationCenter.default.removeObserver(obs)
            sfxEndObserver = nil
        }
        playingSFXId = nil
    }

    func openTextStylesSheet(forMode mode: String) {
        let target = textSheets[mode] ?? textSheets["all"]
        if let path = target, FileManager.default.fileExists(atPath: path) {
            NSWorkspace.shared.open(URL(fileURLWithPath: path))
        } else {
            NSWorkspace.shared.open(thumbsDirURL)
        }
    }

    func clearLibraryAndRescanAll() {
        stopSFX()
        items = []
        textSheets = [:]
        try? FileManager.default.removeItem(at: libraryFileURL)
        extractAllProjects()
    }

    // MARK: - AI Cloud Deep Analysis & Tagging (Copy Prompt -> Paste JSON)

    func copyCloudTaggingPrompt() {
        var catalogLines: [String] = []
        for it in items {
            let modesStr = Array(it.modes).sorted().joined(separator: ",")
            catalogLines.append("- id: \"\(it.id)\" | kind: \"\(it.kind)\" | name: \"\(it.name)\" | summary: \"\(it.summary)\" | current_modes: [\(modesStr)]")
        }

        let prompt = """
        Bạn là Giám đốc Hậu kỳ (Post-Production Director) cho CAedit.
        Hãy phân tích toàn bộ danh sách Text Styles, Video Effects, Transitions và Sound Effects dưới đây (kèm ảnh `text_styles_sheet_all.png` nếu tôi đính kèm) để **gắn vai trò, phân loại chuyên mục và gắn tag chuyên sâu** cho từng tài nguyên.

        4 chuyên mục chuẩn (1 hiệu ứng có thể chọn nhiều chuyên mục cùng lúc):
        - `"review"` (Review Công nghệ / Sản phẩm — sắc nét, chuyên nghiệp, thông số)
        - `"recap"` (Sự kiện / Highlight — năng lượng cao, chuyển cảnh nhanh, bùng nổ)
        - `"vlog"` (Vlog / Đời thường / Du lịch — tự nhiên, ấm áp, tinh tế)
        - `"food_silent"` (Ẩm thực Silent — tối giản, sang, đậm vị giác)

        DANH SÁCH TÀI NGUYÊN HIỆN CÓ (\(items.count) mục):
        \(catalogLines.joined(separator: "\n"))

        YÊU CẦU OUTPUT:
        Trả về DUY NHẤT 1 JSON hợp lệ (không giải thích ngoài JSON) theo đúng cấu trúc:
        ```json
        {
          "assets": [
            {
              "id": "text_tpl_xxxx",
              "enabled": true,
              "modes": ["review", "vlog"],
              "ai_role": "hook_title | spec_callout | lower_third | emphasis_caption | cinematic_effect | fast_transition | smooth_transition | impact_sfx | ui_sfx",
              "ai_tags": ["mở đầu mạnh", "tech", "nhấn số liệu"],
              "ai_note": "Dùng cho tiêu đề mở đầu 3s đầu hoặc chốt giá sản phẩm."
            }
          ]
        }
        ```
        Lưu ý: Nếu thấy 2 mẫu Text gần giống nhau hoặc quá đơn điệu không nên dùng, đặt `"enabled": false` để tự tắt gọn bộ sưu tập.
        """

        NSPasteboard.general.clearContents()
        NSPasteboard.general.setString(prompt, forType: .string)
        statusMessage = "Đã copy Prompt gắn tag (\(items.count) mục) — hãy dán cho AI Cloud (kèm ảnh Text Styles nếu có) rồi dán JSON trả về vào nút 'Dán Tag AI'."
        statusIsError = false
    }

    @discardableResult
    func applyCloudTaggingJSON(_ rawText: String) -> Bool {
        let trimmed = rawText.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty else {
            statusMessage = "Chưa có nội dung JSON để áp dụng."
            statusIsError = true
            return false
        }

        var candidate = trimmed
        if let regex = try? NSRegularExpression(pattern: "```(?:json)?\\s*(\\{[\\s\\S]*\\})\\s*```", options: [.caseInsensitive]),
           let match = regex.firstMatch(in: trimmed, range: NSRange(trimmed.startIndex..., in: trimmed)),
           let range = Range(match.range(at: 1), in: trimmed) {
            candidate = String(trimmed[range])
        } else if let first = trimmed.firstIndex(of: "{"),
                  let last = trimmed.lastIndex(of: "}"),
                  first < last {
            candidate = String(trimmed[first...last])
        }

        guard let data = candidate.data(using: .utf8),
              let obj = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
              let arr = obj["assets"] as? [[String: Any]] else {
            statusMessage = "JSON không đúng định dạng `{\"assets\": [...]}`."
            statusIsError = true
            return false
        }

        let validModes: Set<String> = ["review", "recap", "vlog", "food_silent"]
        var updatedCount = 0
        for entry in arr {
            let eid = (entry["id"] as? String) ?? ""
            let ename = (entry["name"] as? String) ?? ""
            guard let idx = items.firstIndex(where: { $0.id == eid || (!ename.isEmpty && $0.name.lowercased() == ename.lowercased()) }) else {
                continue
            }
            if let en = entry["enabled"] as? Bool {
                items[idx].enabled = en
            }
            if let mArr = entry["modes"] as? [String] {
                let cleanModes = Set(mArr.map { $0.lowercased() }.filter { validModes.contains($0) })
                if !cleanModes.isEmpty {
                    items[idx].modes = cleanModes
                }
            }
            if let role = entry["ai_role"] as? String {
                items[idx].aiRole = role
            }
            if let tags = entry["ai_tags"] as? [String] {
                items[idx].aiTags = tags
            }
            if let note = entry["ai_note"] as? String {
                items[idx].aiNote = note
            }
            updatedCount += 1
        }

        saveLibrary(rebuildSheets: true)
        statusMessage = "Đã áp dụng phân tích & gắn tag AI Cloud cho \(updatedCount)/\(items.count) tài nguyên!"
        statusIsError = false
        return updatedCount > 0
    }
}
