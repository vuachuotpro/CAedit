import AppKit
import Foundation
import SwiftUI
import UniformTypeIdentifiers

// MARK: - Theme Pack Models

struct ThemePackPalette: Codable, Hashable {
    var bg: String
    var primary: String
    var accent: String
    var secondary: String
}

struct ThemePackTransitions: Codable, Hashable {
    var chapter: [String]
    var broll: [String]
    var preferred_vfx: [String]?
}

struct ThemePackSound: Codable, Hashable {
    var style: String
    var sfx_cooldown_ms: Int
    var max_volume: Double
    var transition_sfx: String?
}

struct ThemePackRoleSpec: Codable, Hashable {
    var render_mode: String?
    var asset_name: String?
    var font_name: String?
    var text_color: String?
    var accent_color: String?
    var font_size: Double?
    var letter_spacing: Double?
    var uppercase: Bool?
    var has_shadow: Bool?
    var stroke_width: Double?
    var bg_pill: Bool?
    var bg_color: String?
    var bg_alpha: Double?
    var x_land: Double?
    var y_land: Double?
    var y_port: Double?
    var anim_in: String?
    var anim_out: String?
    var sfx_type: String?
    var sfx_vol: Double?
    var min_dur_ms: Int?
}

struct ThemePackItem: Identifiable, Codable, Hashable {
    var id: String
    var name: String
    var subtitle: String
    var builtin: Bool
    var enabled: Bool
    var target_modes: [String]
    var mood_tags: [String]
    var topic_keywords: [String]
    var preview_palette: ThemePackPalette
    var recommended_hyperframes: [String]?
    var copywriting_vibe: String
    var transitions: ThemePackTransitions
    var sound_profile: ThemePackSound
    var text_roles: [String: ThemePackRoleSpec]
}

struct RefVideoExtractResult: Codable {
    let ok: Bool
    let error: String?
    let video_name: String?
    let duration_sec: Double?
    let frames_count: Int?
    let sheet_path: String?
}

// MARK: - ThemePackStore

@MainActor
final class ThemePackStore: ObservableObject {
    @Published var packs: [ThemePackItem] = []
    @Published var isLoading: Bool = false
    @Published var isExtractingRef: Bool = false
    @Published var statusText: String = ""
    @Published var errorText: String? = nil

    // Learning Sheet State (Step 1 -> Step 2 -> Step 3)
    @Published var refVideoPath: String = ""
    @Published var refVideoName: String = ""
    @Published var refVideoDurationSec: Double = 0
    @Published var refSheetPath: String = ""
    @Published var learnedJSONInput: String = ""
    @Published var newPackName: String = ""
    @Published var newPackModes: Set<String> = ["review"]

    private var projectRootURL: URL {
        let fm = FileManager.default
        if let res = Bundle.main.resourceURL,
           fm.fileExists(atPath: res.appendingPathComponent("Engine/theme_packs.py").path) {
            return res
        }
        return URL(fileURLWithPath: fm.currentDirectoryPath)
    }

    private var pythonURL: URL {
        let fm = FileManager.default
        let cands: [URL?] = [
            Bundle.main.resourceURL?.appendingPathComponent("python_runtime/bin/python3.15"),
            Bundle.main.resourceURL?.appendingPathComponent("python_runtime/bin/python3"),
            projectRootURL.appendingPathComponent(".venv/bin/python3"),
            URL(fileURLWithPath: "/usr/bin/python3"),
        ]
        for c in cands.compactMap({ $0 }) {
            if fm.isExecutableFile(atPath: c.path) { return c }
        }
        return URL(fileURLWithPath: "/usr/bin/python3")
    }

    private var scriptPath: String {
        projectRootURL.appendingPathComponent("Engine/theme_packs.py").path
    }

    func loadPacks() {
        isLoading = true
        errorText = nil
        let py = pythonURL
        let sc = scriptPath
        DispatchQueue.global(qos: .userInitiated).async { [weak self] in
            let out = Self.runSync(python: py, args: [sc, "list"])
            DispatchQueue.main.async {
                guard let self else { return }
                self.isLoading = false
                guard let data = out.stdout.data(using: .utf8),
                      let obj = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
                      let rawPacks = obj["packs"] else {
                    self.errorText = out.stderr.isEmpty ? "Không đọc được danh sách Bộ Chủ Đề." : out.stderr
                    return
                }
                if let pData = try? JSONSerialization.data(withJSONObject: rawPacks),
                   let decoded = try? JSONDecoder().decode([ThemePackItem].self, from: pData) {
                    self.packs = decoded
                }
            }
        }
    }

    /// Resolve active Theme Pack: either user-selected ID or auto-matched from SRT/subtitles & mood!
    func resolvePack(selectedId: String, mode: DirectorMode, contextJSON: String) -> (pack: ThemePackItem?, reason: String) {
        if mode == .foodSilent {
            return (nil, "Chế độ Ẩm thực dùng bộ chữ Silent chuyên dụng")
        }
        if selectedId != "auto", let explicit = packs.first(where: { $0.id == selectedId }) {
            return (explicit, "Đang dùng: \(explicit.name)")
        }
        return Self.autoMatchPack(packs: packs, mode: mode, contextJSON: contextJSON)
    }

    /// Fast local SRT + Mood scorer (mirrors Engine/theme_packs.py auto_select_theme_pack).
    nonisolated static func autoMatchPack(packs: [ThemePackItem], mode: DirectorMode, contextJSON: String) -> (pack: ThemePackItem?, reason: String) {
        let active = packs.filter { $0.enabled }
        guard !active.isEmpty else { return (nil, "") }
        let modeKey = mode.rawValue.lowercased()

        // Extract spoken SRT corpus + product hints + vibe from contextJSON
        var corpusParts: [String] = []
        var vibeText = ""
        if let data = contextJSON.data(using: .utf8),
           let obj = try? JSONSerialization.jsonObject(with: data) as? [String: Any] {
            if let hints = obj["product_hints"] as? [String: Any] {
                if let f = hints["source_folder_name"] as? String { corpusParts.append(f) }
                if let p = hints["extracted_product_name"] as? String { corpusParts.append(p) }
            }
            if let vibe = obj["detected_vibe"] as? [String: Any] {
                vibeText = "\((vibe["label"] as? String) ?? "") \((vibe["pacing_curve"] as? String) ?? "")".lowercased()
                corpusParts.append(vibeText)
            }
            if let clips = obj["clips"] as? [[String: Any]] {
                for clip in clips {
                    if let segs = clip["speech_segments"] as? [[String: Any]] {
                        for s in segs {
                            if let txt = s["text"] as? String { corpusParts.append(txt) }
                        }
                    }
                }
            }
        }
        let corpus = corpusParts.joined(separator: " ").lowercased()

        var bestPack = active[0]
        var bestScore = -1e9
        var bestHits: [String] = []

        for pack in active {
            var sc = 0.0
            var hits: [String] = []
            let tmodes = pack.target_modes.map { $0.lowercased() }
            if tmodes.contains(modeKey) {
                sc += 12.0
                if tmodes.count == 1 { sc += 2.0 }
            } else {
                sc -= 5.0
            }
            for kw in pack.topic_keywords {
                let k = kw.lowercased().trimmingCharacters(in: .whitespacesAndNewlines)
                if k.count >= 2 && corpus.contains(k) {
                    sc += 3.4
                    if hits.count < 4 { hits.append(k) }
                }
            }
            for tag in pack.mood_tags {
                let t = tag.lowercased().trimmingCharacters(in: .whitespacesAndNewlines)
                if t.count >= 3 && corpus.contains(t) {
                    sc += 2.0
                    if hits.count < 4 && !hits.contains(t) { hits.append(t) }
                }
            }
            if vibeText.contains("cinematic") || vibeText.contains("story") || vibeText.contains("calm") || vibeText.contains("điện ảnh") {
                if pack.id == "cinema_essay" || pack.mood_tags.contains("cinematic") { sc += 5.5 }
            }
            if sc > bestScore {
                bestScore = sc
                bestPack = pack
                bestHits = hits
            }
        }
        if !bestHits.isEmpty {
            return (bestPack, "Tự động chọn: \(bestPack.name) (khớp sub: \(bestHits.prefix(3).joined(separator: ", ")))")
        }
        return (bestPack, "Tự động chọn: \(bestPack.name)")
    }

    // MARK: - Step 1: Pick Reference Video & Extract 4x4 Frame Sheet

    func pickReferenceVideoAndExtract() {
        let panel = NSOpenPanel()
        panel.title = "Chọn Video mẫu để học Bộ Chủ Đề (Text + Sound + Effects)"
        panel.allowsMultipleSelection = false
        panel.canChooseDirectories = false
        panel.canChooseFiles = true
        panel.allowedContentTypes = [.mpeg4Movie, .quickTimeMovie, .movie, .video]
        guard panel.runModal() == .OK, let url = panel.url else { return }

        refVideoPath = url.path
        refVideoName = url.lastPathComponent
        refSheetPath = ""
        isExtractingRef = true
        errorText = nil
        statusText = "Đang trích xuất 16 khung hình từ \(url.lastPathComponent)..."

        let py = pythonURL
        let sc = scriptPath
        let vpath = url.path
        DispatchQueue.global(qos: .userInitiated).async { [weak self] in
            let out = Self.runSync(python: py, args: [sc, "extract-ref-video", "--video", vpath])
            DispatchQueue.main.async {
                guard let self else { return }
                self.isExtractingRef = false
                guard let data = out.stdout.data(using: .utf8),
                      let res = try? JSONDecoder().decode(RefVideoExtractResult.self, from: data),
                      res.ok, let sp = res.sheet_path else {
                    self.errorText = out.stderr.isEmpty ? "Không trích xuất được khung hình từ video mẫu." : out.stderr
                    self.statusText = ""
                    return
                }
                self.refSheetPath = sp
                self.refVideoDurationSec = res.duration_sec ?? 0
                self.statusText = "Đã trích \(res.frames_count ?? 16) khung hình — sẵn sàng Copy Prompt gửi AI Cloud!"
                if self.newPackName.isEmpty {
                    let base = url.deletingPathExtension().lastPathComponent
                    self.newPackName = "Bộ \(base.prefix(24))"
                }
            }
        }
    }

    func revealRefSheetInFinder() {
        guard !refSheetPath.isEmpty else { return }
        NSWorkspace.shared.activateFileViewerSelecting([URL(fileURLWithPath: refSheetPath)])
    }

    // MARK: - Step 2: Copy AI Cloud Deep-Learning Prompt

    func copyLearnPackPrompt() {
        let vidDesc = refVideoName.isEmpty ? "video mẫu đính kèm" : "\(refVideoName) (\(Int(refVideoDurationSec))s)"
        let prompt = """
        SYSTEM ROLE: CAedit Theme Pack Architect — Chuyên gia phân tích Typography, Hiệu ứng chuyển cảnh & Sound Design từ Video mẫu.

        NHIỆM VỤ:
        Quan sát kỹ ảnh tổng hợp 16 khung hình từ video mẫu (`\(vidDesc)`) đính kèm (hoặc link video nếu tôi có gửi kèm), sau đó trích xuất trọn bộ **Theme Pack (Bộ Chủ Đề đồng bộ Text + Sound + Transition + Mood)** để bơm vào CAedit cho CapCut Desktop.

        QUY TẮC FONT VIỆT HÓA (BẮT BUỘC CHỌN FONT HỖ TRỢ DẤU TIẾNG VIỆT ĐẸP TRONG CAPCUT):
        Ưu tiên chọn trong danh sách font CapCut đã xác minh (CAedit có thể tự tải từ CapCut):
        - Điện ảnh / Editorial tối giản: `Montserrat-Bold`, `PlayfairDisplay-Italic`, `Philosopher-Regular`, `Merriweather-BlackItalic`, `Inter-SB`, `Barlow`
        - Công nghệ / Recap dứt khoát: `Oswald-Bold`, `Montserrat-Bold`, `Anton`, `Rubik-Medium`
        - Vlog / Đời sống ấm áp: `Philosopher-Regular`, `Rubik-Medium`, `PlayfairDisplay-Italic`

        QUY TẮC HIỆU ỨNG & ÂM THANH ĐỒNG BỘ:
        - `anim_in`: chọn trong `"fade_smooth" | "slide_up" | "slide_drop" | "wipe_lr" | "zoom_pop" | "bounce_in" | "slam_in" | "typewriter"`
        - `anim_out`: `"fade_out"`
        - `sfx_type`: chọn trong `"magic_reveal" | "popup" | "ui_hint" | "ding" | "lightbulb" | "swish" | null`
          (LƯU Ý: `lower_third` là text bổ trợ nên để `"sfx_type": null` im lặng cho sạch âm!)
        - `transitions.chapter` / `transitions.broll`: **ĐÃ MỞ KHÓA CAPCUT PRO** — ưu tiên chọn các chuyển cảnh Pro đẹp nhất của CapCut (CAedit tự pull trực tiếp về): `"film_blur"`, `"lumin_flash"`, `"film_flash"`, `"zoom_switch"`, `"glide_fade"`, `"fast_swipe"`, `"cluster_wipe"`, `"diagonal_wipes"`, `"glitch_blur"`, `"subtle_shake"`, `"spin_shift"`, `"pull_in"`, `"mix"`, `"black_fade"`.

        TRẢ VỀ DUY NHẤT 1 KHỐI JSON HỢP LỆ (không giải thích thêm) theo đúng schema sau:
        ```json
        {
          "name": "Tên gợi ý bộ chủ đề (VD: Điện ảnh Tối giản / Review Công nghệ 2)",
          "subtitle": "Mô tả ngắn 1 dòng về cảm giác chữ, màu sắc, nhịp điệu",
          "target_modes": ["review"],
          "mood_tags": ["cinematic", "minimal", "editorial"],
          "topic_keywords": ["từ khóa tiếng Việt 1", "từ khóa 2", "từ khóa 3", "từ khóa 4", "từ khóa 5", "từ khóa 6"],
          "preview_palette": {
            "bg": "#0D0E10",
            "primary": "#F4F4F0",
            "accent": "#E8C07D",
            "secondary": "#B8B8B2"
          },
          "copywriting_vibe": "Mô tả ngắn phong cách viết text (in hoa hay thường, độ dài, khoảng thở...)",
          "transitions": {
            "chapter": ["black_fade", "blur_switch"],
            "broll": ["mix"],
            "preferred_vfx": []
          },
          "sound_profile": {
            "style": "minimal_cinematic | crisp_tech | punchy_event | warm_soft",
            "sfx_cooldown_ms": 1600,
            "max_volume": 0.38,
            "transition_sfx": "swish"
          },
          "text_roles": {
            "hook_title": {
              "render_mode": "native_style",
              "font_name": "Montserrat-Bold",
              "text_color": "#F4F4F0",
              "accent_color": "#E8C07D",
              "font_size": 15.5,
              "letter_spacing": 0.14,
              "uppercase": true,
              "has_shadow": true,
              "bg_pill": false,
              "y_land": 0.58,
              "y_port": 0.60,
              "anim_in": "fade_smooth",
              "anim_out": "fade_out",
              "sfx_type": "magic_reveal",
              "sfx_vol": 0.34,
              "min_dur_ms": 2400
            },
            "chapter_title": {
              "render_mode": "native_style",
              "font_name": "Montserrat-Bold",
              "text_color": "#F4F4F0",
              "accent_color": "#E8C07D",
              "font_size": 14.0,
              "letter_spacing": 0.12,
              "uppercase": true,
              "has_shadow": true,
              "bg_pill": false,
              "y_land": 0.64,
              "y_port": 0.65,
              "anim_in": "slide_drop",
              "anim_out": "fade_out",
              "sfx_type": "popup",
              "sfx_vol": 0.32,
              "min_dur_ms": 2200
            },
            "spec_callout": {
              "render_mode": "native_style",
              "font_name": "Montserrat-Bold",
              "text_color": "#FFFFFF",
              "accent_color": "#E8C07D",
              "font_size": 12.5,
              "letter_spacing": 0.05,
              "uppercase": false,
              "has_shadow": true,
              "bg_pill": false,
              "y_land": -0.62,
              "y_port": -0.58,
              "anim_in": "slide_up",
              "anim_out": "fade_out",
              "sfx_type": "ui_hint",
              "sfx_vol": 0.30,
              "min_dur_ms": 2200
            },
            "price_highlight": {
              "render_mode": "native_style",
              "font_name": "Oswald-Bold",
              "text_color": "#E8C07D",
              "accent_color": "#FFFFFF",
              "font_size": 15.0,
              "letter_spacing": 0.06,
              "uppercase": true,
              "has_shadow": true,
              "bg_pill": false,
              "y_land": 0.56,
              "y_port": 0.58,
              "anim_in": "zoom_pop",
              "anim_out": "fade_out",
              "sfx_type": "ding",
              "sfx_vol": 0.38,
              "min_dur_ms": 2400
            },
            "lower_third": {
              "render_mode": "native_style",
              "font_name": "Philosopher-Regular",
              "text_color": "#D6D6D0",
              "accent_color": "#E8C07D",
              "font_size": 11.2,
              "letter_spacing": 0.04,
              "uppercase": false,
              "has_shadow": true,
              "bg_pill": false,
              "y_land": -0.68,
              "y_port": -0.63,
              "anim_in": "fade_smooth",
              "anim_out": "fade_out",
              "sfx_type": null,
              "sfx_vol": 0.0,
              "min_dur_ms": 2200
            },
            "emphasis_caption": {
              "render_mode": "native_style",
              "font_name": "PlayfairDisplay-Italic",
              "text_color": "#F4F4F0",
              "accent_color": "#E8C07D",
              "font_size": 13.0,
              "letter_spacing": 0.03,
              "uppercase": false,
              "has_shadow": true,
              "bg_pill": false,
              "y_land": -0.58,
              "y_port": -0.56,
              "anim_in": "fade_smooth",
              "anim_out": "fade_out",
              "sfx_type": null,
              "sfx_vol": 0.0,
              "min_dur_ms": 2000
            },
            "cta_badge": {
              "render_mode": "native_style",
              "font_name": "Montserrat-Bold",
              "text_color": "#F4F4F0",
              "accent_color": "#E8C07D",
              "font_size": 13.5,
              "letter_spacing": 0.10,
              "uppercase": true,
              "has_shadow": true,
              "bg_pill": false,
              "y_land": 0.56,
              "y_port": 0.60,
              "anim_in": "fade_smooth",
              "anim_out": "fade_out",
              "sfx_type": "ding",
              "sfx_vol": 0.34,
              "min_dur_ms": 2400
            }
          }
        }
        ```
        """
        NSPasteboard.general.clearContents()
        NSPasteboard.general.setString(prompt, forType: .string)
        statusText = "Đã copy Prompt học sâu! Gửi kèm ảnh khung hình lên Gemini/Claude rồi dán JSON vào bước 3."
    }

    // MARK: - Step 3: Parse Pasted JSON, Apply Custom Name & Save Pack

    func saveLearnedPack(completion: @escaping (ThemePackItem?) -> Void) {
        errorText = nil
        var cleaned = learnedJSONInput.trimmingCharacters(in: .whitespacesAndNewlines)
        if let startBrace = cleaned.firstIndex(of: "{"), let endBrace = cleaned.lastIndex(of: "}") {
            cleaned = String(cleaned[startBrace...endBrace])
        }
        guard let data = cleaned.data(using: .utf8),
              var dict = (try? JSONSerialization.jsonObject(with: data)) as? [String: Any] else {
            errorText = "JSON dán vào chưa hợp lệ. Hãy kiểm tra lại khối JSON từ AI Cloud."
            completion(nil)
            return
        }

        let finalName = newPackName.trimmingCharacters(in: .whitespacesAndNewlines)
        if !finalName.isEmpty {
            dict["name"] = finalName
        } else if (dict["name"] as? String ?? "").isEmpty {
            dict["name"] = "Bộ Chủ Đề Mới"
        }
        dict["id"] = "" // Force clean unique slug on backend
        dict["builtin"] = false
        dict["enabled"] = true
        if !newPackModes.isEmpty {
            dict["target_modes"] = Array(newPackModes).sorted()
        }

        let tmpURL = FileManager.default.temporaryDirectory.appendingPathComponent("caedit_new_pack_\(UUID().uuidString).json")
        guard let outData = try? JSONSerialization.data(withJSONObject: dict, options: [.prettyPrinted]) else {
            errorText = "Lỗi đóng gói JSON."
            completion(nil)
            return
        }
        try? outData.write(to: tmpURL)

        let py = pythonURL
        let sc = scriptPath
        DispatchQueue.global(qos: .userInitiated).async { [weak self] in
            let out = Self.runSync(python: py, args: [sc, "save", "--json-file", tmpURL.path])
            try? FileManager.default.removeItem(at: tmpURL)
            DispatchQueue.main.async {
                guard let self else { return }
                guard let rdata = out.stdout.data(using: .utf8),
                      let robj = try? JSONSerialization.jsonObject(with: rdata) as? [String: Any],
                      let rawPack = robj["pack"],
                      let pdata = try? JSONSerialization.data(withJSONObject: rawPack),
                      let saved = try? JSONDecoder().decode(ThemePackItem.self, from: pdata) else {
                    self.errorText = out.stderr.isEmpty ? "Lưu Bộ Chủ Đề thất bại." : out.stderr
                    completion(nil)
                    return
                }
                self.learnedJSONInput = ""
                self.newPackName = ""
                self.refVideoPath = ""
                self.refVideoName = ""
                self.refSheetPath = ""
                self.statusText = "Đã lưu Bộ Chủ Đề '\(saved.name)'!"
                self.loadPacks()
                completion(saved)
            }
        }
    }

    func deletePack(_ pack: ThemePackItem) {
        let py = pythonURL
        let sc = scriptPath
        let pid = pack.id
        DispatchQueue.global(qos: .userInitiated).async { [weak self] in
            _ = Self.runSync(python: py, args: [sc, "delete", "--id", pid])
            DispatchQueue.main.async {
                self?.packs.removeAll { $0.id == pid }
                self?.statusText = "Đã xóa bộ '\(pack.name)'."
            }
        }
    }

    func updatePackName(_ pack: ThemePackItem, newName: String) {
        let trimmed = newName.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty else { return }
        var updated = pack
        updated.name = trimmed
        let tmpURL = FileManager.default.temporaryDirectory.appendingPathComponent("caedit_edit_pack_\(UUID().uuidString).json")
        guard let encoded = try? JSONEncoder().encode(updated) else { return }
        try? encoded.write(to: tmpURL)

        let py = pythonURL
        let sc = scriptPath
        DispatchQueue.global(qos: .userInitiated).async { [weak self] in
            _ = Self.runSync(python: py, args: [sc, "save", "--json-file", tmpURL.path])
            try? FileManager.default.removeItem(at: tmpURL)
            DispatchQueue.main.async {
                self?.loadPacks()
                self?.statusText = "Đã đổi tên thành '\(trimmed)'."
            }
        }
    }

    // MARK: - Subprocess Helper

    private nonisolated static func runSync(python: URL, args: [String]) -> (stdout: String, stderr: String, code: Int32) {
        let proc = Process()
        proc.executableURL = python
        proc.arguments = args
        var env = ProcessInfo.processInfo.environment
        env["PYTHONUNBUFFERED"] = "1"
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        if let resURL = Bundle.main.resourceURL {
            let binDir = resURL.appendingPathComponent("bin").path
            let existing = env["PATH"] ?? "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin"
            env["PATH"] = "\(binDir):/opt/homebrew/bin:/usr/local/bin:\(existing)"
            let pyHome = resURL.appendingPathComponent("python_runtime")
            if FileManager.default.fileExists(atPath: pyHome.appendingPathComponent("bin/python3.15").path) {
                env["PYTHONHOME"] = pyHome.path
                env["PYTHONPATH"] = "\(resURL.appendingPathComponent("python_site").path):\(resURL.appendingPathComponent("Engine").path)"
                env["PYTHONNOUSERSITE"] = "1"
            }
        }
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
            return (
                String(data: outData, encoding: .utf8) ?? "",
                String(data: errData, encoding: .utf8) ?? "",
                proc.terminationStatus
            )
        } catch {
            return ("", error.localizedDescription, -1)
        }
    }
}
