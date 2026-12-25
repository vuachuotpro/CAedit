import Foundation

enum AppLanguage: String, CaseIterable, Identifiable {
    case en = "en"
    case vi = "vi"

    var id: String { rawValue }
    var shortLabel: String { self == .en ? "EN" : "VI" }

    static func systemDefault() -> AppLanguage {
        let preferred = Locale.preferredLanguages.first?.lowercased() ?? "en"
        return preferred.hasPrefix("vi") ? .vi : .en
    }

    static func loadInitial() -> AppLanguage {
        let key = "caedit_app_language_v1"
        if let saved = UserDefaults.standard.string(forKey: key),
           let lang = AppLanguage(rawValue: saved) {
            return lang
        }
        return systemDefault()
    }

    func save() {
        UserDefaults.standard.set(rawValue, forKey: "caedit_app_language_v1")
    }
}

enum DirectorOutputTarget: String, CaseIterable, Identifiable {
    case aiChat = "ai_chat"
    case aiAgent = "ai_agent"

    var id: String { rawValue }

    var title: String {
        switch self {
        case .aiChat: return "AI Chat"
        case .aiAgent: return "AI Agent"
        }
    }

    var subtitle: String {
        switch self {
        case .aiChat: return "Gemini Web"
        case .aiAgent: return "Antigravity"
        }
    }

    var icon: String {
        switch self {
        case .aiChat: return "bubble.left.and.bubble.right.fill"
        case .aiAgent: return "cpu.fill"
        }
    }
}

enum DirectorMode: String, CaseIterable, Identifiable {
    case review = "review"
    case recap = "recap"
    case vlog = "vlog"
    case foodSilent = "food_silent"

    var id: String { rawValue }

    var label: String {
        switch self {
        case .review: return "Review"
        case .recap: return "Recap/Montage"
        case .vlog: return "Vlog/Travel"
        case .foodSilent: return "Ẩm thực - Silent"
        }
    }

    var hasSpeechTrack: Bool {
        switch self {
        case .review, .vlog: return true
        case .recap, .foodSilent: return false
        }
    }

    func label(lang: AppLanguage) -> String {
        if lang == .en {
            switch self {
            case .review: return "Review"
            case .recap: return "Recap/Montage"
            case .vlog: return "Vlog/Travel"
            case .foodSilent: return "Food - Silent"
            }
        }
        return label
    }

    func shortLabel(lang: AppLanguage) -> String {
        switch self {
        case .review: return "Review"
        case .recap: return "Recap"
        case .vlog: return "Vlog"
        case .foodSilent: return lang == .en ? "Food" : "Ẩm thực"
        }
    }

    func briefPlaceholder(lang: AppLanguage) -> String {
        if lang == .en {
            switch self {
            case .review:
                return "Optional notes: key points to highlight, parts to keep or cut, proper nouns or terms..."
            case .recap:
                return "Optional notes: event sequence, key highlights, preferred pacing..."
            case .vlog:
                return "Optional notes: context, locations, mood, or natural audio moments to keep..."
            case .foodSilent:
                return "Optional notes: venue info, dish names, prices, or tasting notes to display..."
            }
        }
        return customBriefPlaceholder
    }

    var customBriefPlaceholder: String {
        switch self {
        case .review:
            return "Ghi chú thêm: điểm cần nhấn mạnh, đoạn muốn giữ hoặc cắt bỏ, tên riêng / thuật ngữ..."
        case .recap:
            return "Ghi chú thêm: thứ tự mạch sự kiện, khoảnh khắc nổi bật, nhịp dựng mong muốn..."
        case .vlog:
            return "Ghi chú thêm: bối cảnh, địa điểm, cảm xúc hoặc đoạn âm thanh tự nhiên cần giữ..."
        case .foodSilent:
            return "Ghi chú thêm: thông tin quán, tên món chính, mức giá hoặc cảm nhận vị giác muốn chèn chữ..."
        }
    }

    var systemRules: String {
        switch self {
        case .review:
            return """
            MODE 1: REVIEW
            - Core priority: craft a tight, engaging review by cleanly cutting all retakes, false starts, stutters, countdowns, crew chatter, and dead pauses while preserving the Host's authentic voice and complete story arc through the closing outro.
            - Layer B-Roll strictly where it proves or illustrates the current spoken point (trim inside `usable_segment`, keep cuts crisp, avoid pointless clip repetition, keep the Host on-screen for personal reactions and live demos).
            - Keep subtle tactile ASMR (`is_asmr: true, volume: 0.42`) only on genuine product sound moments; leave `pre_lut_id: null`.
            """
        case .recap:
            return """
            MODE 2: RECAP / MONTAGE
            - Keep on-site spoken A-Roll takes clean in logical order; group visual-only event/product shots into clear chapters (Venue -> Hero Reveal -> Highlights/Features -> Closing) using crisp trims inside `usable_segment` without needless repetition.
            - Use concise chapter/feature callouts guided by the Active Theme Pack; keep genuine crowd/stage ASMR (`is_asmr: true`) selectively and leave `pre_lut_id: null`.
            """
        case .vlog:
            return """
            MODE 3: VLOG / TRAVEL
            - Follow real chronological flow (`creation_time` shown as `@ HH:MM:SS`) with crisp, engaging jump-cuts: actively cut out long silent chewing/waiting gaps, off-topic side/crew chatter, and filler lines while keeping authentic narration and key reactions (use `start_phrase`/`end_phrase` for clean word-exact trims!).
            - Prefer layering muted B-Roll (`track: "b_roll"`, 2.5–4.5s — cooking, crowd, menu, scenery) directly OVER matching spoken narration so the Host's story flows smoothly; use standalone visual clips on `track: "a_roll"` (`mute: true` or `is_asmr: true, volume: 0.42`) only for deliberate scenic/ASMR transition beats between scenes.
            - Use `film_blur` (with subtle `swish`) ONLY on real scene/location shifts (e.g. street -> table -> tasting -> outro); keep same-scene jump cuts clean (`transition: null`).
            - Use crisp 2–5 word labels guided by the Active Theme Pack (location hook, dish/topic callouts, silent taste/feeling notes, price breakdown over menu B-Roll, closing CTA); leave `pre_lut_id: null`.
            """
        case .foodSilent:
            return """
            MODE 4: ẨM THỰC - SILENT (Visual-Only Restaurant / Food Review)
            - Select appetizing, varied shots (`WIDE -> MEDIUM -> CLOSEUP`) from `usable_segment` / `action_timeline` peaks without repeating the same dish angle; pace clips (1.5–2.2s breathable rhythm) around clear Story Beats: Hook -> Space -> Cooking/Dishes -> Flavor Notes -> Closing Location Card.
            - Use `food_hook` (`y: 0.42`), `food_dish_price` (`y: 0.62`), `food_review_note` (`y: 0.46`), `food_callout_pill` (`y: 0.54`), and `food_location_card` (`y: 0.16`) cleanly inside the TikTok 9:16 upper safe-zone (`y: 0.40..0.64`) so food in the center/lower frame and TikTok's top/right/bottom UI are NEVER covered. Keep captions concise (2–3 lines, `**keyword**` highlights) with breathing gaps, omit unknown hours/prices (never output `[Giờ mở cửa]` placeholders), and end the closing location card right with the final video frame (zero black-screen tail!).
            - Keep transitions gentle & selective (`mix`, `film_blur`, `slow_blur`, `pull_in`, `zoom_slide` on ~25–40% of cuts at dish/scene shifts); mute normal clips, keep `sfx_events: []`, and selectively unmute (`is_asmr: true, mute: false, volume: 0.44`) 2–4 genuine verified `🎧 ASMR` moments (sizzle, pour, crunch); leave `pre_lut_id: null`.
            """
        }
    }
}

struct StorageChecker {
    static func freeDiskSpaceGB() -> Double {
        let rootURL = URL(fileURLWithPath: "/")
        if let values = try? rootURL.resourceValues(forKeys: [.volumeAvailableCapacityForImportantUsageKey]),
           let capacity = values.volumeAvailableCapacityForImportantUsage {
            return Double(capacity) / 1_000_000_000.0
        }
        if let attrs = try? FileManager.default.attributesOfFileSystem(forPath: "/"),
           let freeSize = attrs[.systemFreeSize] as? NSNumber {
            return freeSize.doubleValue / 1_000_000_000.0
        }
        return 0.0
    }
}

struct JSONSanitizer {
    /// Strips markdown fences and surrounding prose ("Here is your code...") to isolate valid JSON.
    static func extractValidJSON(from raw: String) -> String? {
        let trimmed = raw.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty else { return nil }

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
              obj["timeline"] is [String: Any] else {
            return nil
        }
        return candidate
    }

    struct PlanSummary {
        let projectName: String
        let aspectRatio: String
        let totalDurationSec: Double
        let aRollCount: Int
        let bRollCount: Int
        let textCount: Int
        let transitionCount: Int
        let sfxCount: Int
        let motionCount: Int
    }

    static func summarizePlan(from validJSON: String) -> PlanSummary? {
        guard let data = validJSON.data(using: .utf8),
              let obj = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
              let timeline = obj["timeline"] as? [String: Any] else {
            return nil
        }
        let projectName = (obj["project_name"] as? String) ?? "EROS_Project"
        let aspect = (obj["project_aspect_ratio"] as? String) ?? "Auto"
        let videos = timeline["video_segments"] as? [[String: Any]] ?? []
        let aRoll = videos.filter { ($0["track"] as? String ?? "a_roll") != "b_roll" }.count
        let bRoll = videos.filter { ($0["track"] as? String) == "b_roll" }.count
        let transitions = videos.filter {
            if let tr = $0["transition"] as? String, !tr.isEmpty, tr.lowercased() != "null", tr.lowercased() != "none" {
                return true
            }
            return false
        }.count
        var maxEndMs: Double = 0
        var aRollCursorMs: Double = 0
        for v in videos {
            let track = (v["track"] as? String) ?? "a_roll"
            let rawStart = (v["timeline_start_ms"] as? NSNumber)?.doubleValue ?? 0
            let inMs = (v["in_ms"] as? NSNumber)?.doubleValue ?? 0
            let outMs = (v["out_ms"] as? NSNumber)?.doubleValue ?? 0
            let spd = max(0.25, (v["speed"] as? NSNumber)?.doubleValue ?? 1.0)
            let dur = max(0, (outMs - inMs) / spd)
            if track != "b_roll" {
                let effectiveStart = rawStart >= aRollCursorMs ? rawStart : aRollCursorMs
                aRollCursorMs = effectiveStart + dur
                maxEndMs = max(maxEndMs, aRollCursorMs)
            } else {
                maxEndMs = max(maxEndMs, rawStart + dur)
            }
        }
        let texts = (timeline["text_segments"] as? [[String: Any]] ?? []).count
        let sfx = (timeline["sfx_events"] as? [[String: Any]] ?? []).count
        let motions = (timeline["motion_overlays"] as? [[String: Any]] ?? []).count
        return PlanSummary(
            projectName: projectName,
            aspectRatio: aspect,
            totalDurationSec: maxEndMs / 1000.0,
            aRollCount: aRoll,
            bRollCount: bRoll,
            textCount: texts,
            transitionCount: transitions,
            sfxCount: sfx,
            motionCount: motions
        )
    }
}

struct PromptBuilder {
    /// Ultra-compact Local AI Context JSON before sending to Gemini:
    /// - Eliminates 3x duplication (visual actions/OCR/ASMR/motion are already in `B-ROLL / VISUAL TIMELINE INDEX`,
    ///   vibe is already in `AUTO-DETECTED EMOTIONAL VIBE`, and transitions/style rules are already in the prompt!)
    /// - Shrinks non-A-Roll clips to crisp 1-line path/duration/orientation stubs while keeping full A-Roll speech
    /// - Cuts total token usage by ~70–85% (especially in Ẩm thực - Silent & Recap with 40–60 clips!)
    static func compactContextForDirector(from contextJSON: String) -> String {
        guard let data = contextJSON.data(using: .utf8),
              var obj = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
              let clips = obj["clips"] as? [[String: Any]] else {
            return contextJSON
        }

        // Drop top-level keys already represented cleanly in the prompt header / schema
        for k in ["style_profile", "available_transitions", "auto_emotional_vibe", "available_native_sfx", "broll_density", "project_canvas", "assistant_rough_cut"] {
            obj.removeValue(forKey: k)
        }
        // Drop empty arrays/dicts
        for (k, v) in obj {
            if let arr = v as? [Any], arr.isEmpty { obj.removeValue(forKey: k) }
            else if let dict = v as? [String: Any], dict.isEmpty { obj.removeValue(forKey: k) }
        }

        var compactClips: [[String: Any]] = []
        for c in clips {
            let roll = (c["roll_type"] as? String) ?? "b_roll_mute"
            let meta = (c["metadata"] as? [String: Any]) ?? [:]
            let fpath = (meta["path"] as? String) ?? ""
            let durMs = (meta["duration_ms"] as? NSNumber)?.intValue ?? 0
            let orient = (meta["orientation"] as? String) ?? "portrait"

            if roll == "a_roll" {
                // Speech cues are printed ONCE in `A-ROLL SPEECH TIMELINE` (with exact file_path + [in_ms..out_ms])
                // to save ~45% prompt tokens and eliminate duplicate transcripts!
                var slim: [String: Any] = [
                    "file_path": fpath,
                    "roll_type": "a_roll",
                    "duration_ms": durMs,
                    "orientation": orient,
                ]
                if let demos = c["silent_action_demos"] as? [[String: Any]], !demos.isEmpty {
                    slim["silent_demos"] = demos.map { [
                        "in": ($0["start_ms"] as? NSNumber)?.intValue ?? 0,
                        "out": ($0["end_ms"] as? NSNumber)?.intValue ?? 0,
                    ] }
                }
                if let liveDemos = c["live_demo_windows_ms"] as? [[String: Any]], !liveDemos.isEmpty {
                    slim["live_demos"] = liveDemos.map { [
                        "in": ($0["in_ms"] as? NSNumber)?.intValue ?? 0,
                        "out": ($0["out_ms"] as? NSNumber)?.intValue ?? 0,
                    ] }
                }
                if let preLut = meta["pre_lut_id"] as? String, !preLut.isEmpty {
                    slim["pre_lut_id"] = preLut
                }
                compactClips.append(slim)
            } else {
                // Visual details (action_timeline, quality, motion, best_window, OCR, ASMR) are ALREADY
                // printed cleanly in `B-ROLL / VISUAL TIMELINE INDEX` above — keep only exact path & specs!
                var slim: [String: Any] = [
                    "file_path": fpath,
                    "dur_ms": durMs,
                    "orient": orient == "portrait" ? "9:16" : "16:9",
                ]
                if let preLut = meta["pre_lut_id"] as? String, !preLut.isEmpty {
                    slim["pre_lut_id"] = preLut
                }
                if let peaks = c["asmr_peaks_ms"] as? [[String: Any]], !peaks.isEmpty {
                    slim["asmr"] = peaks.map { [
                        "in": ($0["in_ms"] as? NSNumber)?.intValue ?? 0,
                        "out": ($0["out_ms"] as? NSNumber)?.intValue ?? 0,
                        "q": ($0["quality_score"] as? NSNumber)?.intValue ?? 70,
                    ] }
                }
                compactClips.append(slim)
            }
        }
        obj["clips"] = compactClips

        if let outData = try? JSONSerialization.data(withJSONObject: obj, options: []),
           let outStr = String(data: outData, encoding: .utf8) {
            return outStr
        }
        return contextJSON
    }

    /// Compact single-source A-Roll speech timeline grouped by exact `file_path` (saves ~45% tokens vs duplicating SRT + JSON!).
    static func buildSourceSRT(from contextJSON: String) -> String {
        guard let ctxData = contextJSON.data(using: .utf8),
              let ctxObj = try? JSONSerialization.jsonObject(with: ctxData) as? [String: Any],
              let clips = ctxObj["clips"] as? [[String: Any]] else {
            return ""
        }
        var lines: [String] = []
        var cueIdx = 1
        for c in clips {
            let roll = (c["roll_type"] as? String) ?? ""
            if roll != "a_roll" { continue }
            guard let ssegs = c["speech_segments"] as? [[String: Any]], !ssegs.isEmpty else { continue }
            let meta = (c["metadata"] as? [String: Any]) ?? [:]
            let fpath = (meta["path"] as? String) ?? (c["file_path"] as? String) ?? ""
            let durS = Double((meta["duration_ms"] as? NSNumber)?.intValue ?? 0) / 1000.0
            let rawCT = (meta["creation_time"] as? String) ?? ""
            let timePart = rawCT.contains("T") ? String(rawCT.split(separator: "T").last?.prefix(8) ?? "") : ""
            let ctTag = timePart.isEmpty ? "" : " · @ \(timePart)"
            lines.append("FILE: \(fpath) (\(String(format: "%.1fs", durS))\(ctTag))")
            var prevEndMs: Int? = nil
            for s in ssegs {
                if ((s["take_status"] as? String) ?? "KEEP").uppercased() == "DROP_BAD_TAKE" { continue }
                let s0 = (s["start_ms"] as? NSNumber)?.intValue ?? 0
                let s1 = (s["end_ms"] as? NSNumber)?.intValue ?? 0
                let txt = ((s["text"] as? String) ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
                if !txt.isEmpty && s1 > s0 {
                    let emp = ((s["emphasis_level"] as? String) == "high") ? " *" : ""
                    let cont = (prevEndMs != nil && (s0 - (prevEndMs ?? 0)) <= 220) ? "↳ " : ""
                    lines.append("#\(cueIdx) \(cont)[\(s0)..\(s1)]\(emp) \(txt)")
                    prevEndMs = s1
                    cueIdx += 1
                }
            }
            lines.append("")
        }
        return lines.joined(separator: "\n")
    }

    /// Builds a concise, human-readable Visual Storyboard (timestamped B-Roll / Silent action timeline)
    /// so Gemini sees exact action intervals (e.g., 2.0s–6.0s pouring cocktail) for Vlog, Recap & Food Silent!
    static func buildVisualTimelineIndex(from contextJSON: String) -> String {
        guard let ctxData = contextJSON.data(using: .utf8),
              let ctxObj = try? JSONSerialization.jsonObject(with: ctxData) as? [String: Any],
              let clips = ctxObj["clips"] as? [[String: Any]] else {
            return ""
        }
        var lines: [String] = []
        for c in clips {
            let roll = (c["roll_type"] as? String) ?? ""
            if roll == "a_roll" { continue }
            guard let meta = c["metadata"] as? [String: Any],
                  let usable = c["usable_segment"] as? [String: Any] else { continue }
            let fn = (meta["filename"] as? String) ?? "clip"
            let durMs = (meta["duration_ms"] as? NSNumber)?.intValue ?? 0
            let rec = (usable["recommended_use"] as? String) ?? "USABLE"
            let score = Int(((usable["visual_quality_score"] as? NSNumber)?.doubleValue ?? 80).rounded())
            let motion = ((usable["camera_motion"] as? [String: Any])?["direction"] as? String) ?? "static"
            let bw = usable["best_window_ms"] as? [String: Any]
            let bw0 = Double((bw?["in_ms"] as? NSNumber)?.intValue ?? 0) / 1000.0
            let bw1 = Double((bw?["out_ms"] as? NSNumber)?.intValue ?? durMs) / 1000.0
            let ocrRaw = (usable["detected_text"] as? [String] ?? []).filter { !$0.isEmpty }
            var ocrSeen = Set<String>()
            let ocr = ocrRaw.filter { ocrSeen.insert($0).inserted }
            let ocrTag = ocr.isEmpty ? "" : " · OCR: \(ocr.joined(separator: ", "))"
            var asmrTag = ""
            if let peaks = c["asmr_peaks_ms"] as? [[String: Any]], !peaks.isEmpty {
                let peakStrs = peaks.map { pk -> String in
                    let pIn = Double((pk["in_ms"] as? NSNumber)?.intValue ?? 0) / 1000.0
                    let pOut = Double((pk["out_ms"] as? NSNumber)?.intValue ?? 0) / 1000.0
                    let pKind = (pk["kind"] as? String) ?? "asmr"
                    let pScore = (pk["quality_score"] as? NSNumber)?.intValue ?? 70
                    return String(format: "%@ q=%d @ %.1f–%.1fs", pKind, pScore, pIn, pOut)
                }
                asmrTag = " · 🎧 ASMR(\(peakStrs.joined(separator: "; ")))"
            }

            let rawCT = (meta["creation_time"] as? String) ?? ""
            let timePart = rawCT.contains("T") ? String(rawCT.split(separator: "T").last?.prefix(8) ?? "") : ""
            let ctTag = timePart.isEmpty ? "" : " @ \(timePart)"
            lines.append(String(format: "[%@] %.1fs%@ (%@ q=%d · %@ · best %.1f–%.1fs%@%@)", fn, Double(durMs) / 1000.0, ctTag, rec, score, motion, bw0, bw1, ocrTag, asmrTag))
            if roll == "b_roll_with_voice", let ssegs = c["speech_segments"] as? [[String: Any]], !ssegs.isEmpty {
                let voiceBits = ssegs.compactMap { s -> String? in
                    guard ((s["take_status"] as? String) ?? "KEEP").uppercased() != "DROP_BAD_TAKE" else { return nil }
                    let txt = ((s["text"] as? String) ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
                    guard !txt.isEmpty else { return nil }
                    let s0 = Double((s["start_ms"] as? NSNumber)?.intValue ?? 0) / 1000.0
                    let s1 = Double((s["end_ms"] as? NSNumber)?.intValue ?? 0) / 1000.0
                    return String(format: "%.1f–%.1fs: \"%@\"", s0, s1, txt)
                }
                if !voiceBits.isEmpty {
                    lines.append("  🎙 SHORT VOICE (promote to Main A-Roll `mute:false` if valuable, or `mute:true` B-Roll if chatter): " + voiceBits.joined(separator: " | "))
                }
            }

            if let timeline = usable["action_timeline"] as? [[String: Any]], !timeline.isEmpty {
                // Merge consecutive identical descriptions into clean [start_s -> end_s] spans
                var spans: [(Int, Int, String)] = []
                for idx in 0..<timeline.count {
                    let t0 = (timeline[idx]["t_ms"] as? NSNumber)?.intValue ?? 0
                    let t1 = (idx + 1 < timeline.count)
                        ? ((timeline[idx + 1]["t_ms"] as? NSNumber)?.intValue ?? durMs)
                        : durMs
                    let desc = ((timeline[idx]["desc"] as? String) ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
                    if desc.isEmpty { continue }
                    if let last = spans.last, last.2 == desc {
                        spans[spans.count - 1].1 = max(last.1, t1)
                    } else {
                        spans.append((t0, max(t0 + 500, t1), desc))
                    }
                }
                for sp in spans {
                    lines.append(String(format: "  %.1f–%.1fs: %@", Double(sp.0) / 1000.0, Double(sp.1) / 1000.0, sp.2))
                }
            } else if let vd = usable["visual_description"] as? String, !vd.isEmpty {
                lines.append("  0.0–\(String(format: "%.1f", Double(durMs) / 1000.0))s: \(vd)")
            }
        }
        return lines.joined(separator: "\n")
    }

    static func buildDirectorPrompt(mode: DirectorMode, brollDensity: Double, contextJSON: String, customBrief: String = "", themePackId: String = "auto") -> String {
        let briefSection = customBrief.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
            ? ""
            : "\n        USER CUSTOM BRIEF / DIRECTOR NOTES:\n        \(customBrief.trimmingCharacters(in: .whitespacesAndNewlines))\n"
        let sourceSRT = mode == .foodSilent ? "" : buildSourceSRT(from: contextJSON)
        let srtSection = sourceSRT.isEmpty
            ? ""
            : """

        A-ROLL SPEECH TIMELINE (grouped by `file_path`, format `#cue [in_ms..out_ms] text`, `*` = vocal emphasis):
        You have full editorial authority over all cuts: remove bad takes, stutters, countdowns, crew chatter, and dead pauses; keep clean speech through the closing outro using exact `[in_ms..out_ms]` bounds.
        ```text
        \(sourceSRT)
        ```
        """
        let visualIndex = buildVisualTimelineIndex(from: contextJSON)
        let visualSection = visualIndex.isEmpty
            ? ""
            : """

        B-ROLL / VISUAL TIMELINE INDEX (EXACT TIMESTAMPED ACTIONS & VERIFIED 🎧 ASMR PER CLIP):
        Read these timestamped action spans to pick the EXACT `in_ms..out_ms` where peak visual action happens and write captions that describe THAT exact moment!
        ```text
        \(visualIndex)
        ```
        """
        // Do NOT inject hardcoded `auto_emotional_vibe` Pacing Curves / Copywriting Attitudes into the prompt:
        // AI Cloud reads the real speech transcript directly and judges pacing & tone far more accurately!
        var canvasInfo = "1080x1920 (9:16)"
        if let ctxData = contextJSON.data(using: .utf8),
           let ctxObj = try? JSONSerialization.jsonObject(with: ctxData) as? [String: Any],
           let cv = ctxObj["project_canvas"] as? [String: Any],
           let cw = (cv["width"] as? NSNumber)?.intValue,
           let ch = (cv["height"] as? NSNumber)?.intValue {
            let ar = (ctxObj["project_aspect_ratio"] as? String) ?? (ch > cw ? "9:16" : "16:9")
            canvasInfo = "\(cw)x\(ch) (\(ar))"
        }
        let isAgentAutoPack = (themePackId == "auto")
        let (themePackSection, resolvedPackId): (String, String) = isAgentAutoPack
            ? ("", "auto")
            : buildThemePackSection(mode: mode, themePackId: themePackId, contextJSON: contextJSON)
        let assetLibSection = themePackSection.isEmpty ? buildUserAssetLibrarySection(mode: mode) : ""
        return """
        SYSTEM ROLE: CAedit — CapCut AutoEdit Director AI
        DIRECTOR MODE: \(mode.label)
        REAL VIDEO CANVAS: \(canvasInfo) (CapCut Y coords: +0.72 top safe, 0.0 center, -0.72 bottom safe; X coords: -1.0 left to +1.0 right)
        VISUAL CONTACT SHEET (DYNAMIC PER-SHOT TEXT PLACEMENT):
        When `director_contact_sheet*.jpg` is attached, inspect the EXACT framing of the active clip for EVERY `text_segment` using the cyan Y-Ruler (`+0.6` upper, `0.0` center, `-0.6` lower) and X (`-0.65` left third, `0.0` center, `+0.65` right third). Place each text dynamically in **clean negative space** for THAT specific shot — NEVER hard-pin every text to the same corner and NEVER cover the Host's face, eyes, hands, or product! (e.g., empty side background beside the Host, clean lower bar `-0.72..-0.86` for chapter headers, or opposite side from where the Host/product sits). CAedit obeys your exact `(x_pos, y_pos)`.\(briefSection)\(srtSection)\(visualSection)

        CORE EDITORIAL PRINCIPLES (THINK LIKE A SENIOR HUMAN EDITOR — ZERO ROBOTIC FORMULAS):
        1. **TIGHT A-ROLL ROUGH CUT — COMPLETE STORY & VISUAL PAYOFFS (CRITICAL)**:
           - Read `A-ROLL SPEECH TIMELINE` completely from `#1` to the FINAL outro cue and **cut out ONLY** genuine false starts, stutters, countdowns (`1 2 3`, `lại`), crew chatter (`thôi cắt đi`, `em quay anh...`), boring dead pauses, and repeated retakes (keep ONLY the cleanest/final take). **NEVER drop or rush the second half of longer videos** — preserve every distinct valuable talking point through the closing outro!
           - **KEEP VISUAL ACTION PAYOFFS AFTER SETUP LINES**: Whenever the Host sets up an on-camera action (e.g. *"làm một miếng thử nhé"*, *"bây giờ mình test chống ồn"*, *"cắm mic vào xem sao"*), **DO NOT** blindly cut the 2–6s silent gap right after that line if `silent_demos` / `live_demos` or visual frames show the Host actually eating/testing/demonstrating on camera — KEEP that visual payoff!
           - **ZERO ABRUPT MID-SENTENCE CUTS**: Lines prefixed with `↳` are continuous speech with zero pause from the line above. Before ending any `a_roll` segment, read the last words of `srt_to` AND the next line — if the thought continues into the next `↳` cue, **ALWAYS include the completing cue(s)**! Avoid choppy `< 1.2s` micro-fragments unless intentionally punchy.
           - **WORD-EXACT MID-CUE TRIMMING (`start_phrase` / `end_phrase`)**: If a good `#cue` starts with a false start/countdown (e.g. `"Lại một ba ok Còn bây giờ là..."`) or ends with a false-start tail, keep that cue and set `"start_phrase"` and/or `"end_phrase"` (2–4 exact spoken words) — CAedit's ForcedAligner slices cleanly at the exact word millisecond!
        2. **MEANINGFUL B-ROLL & INTENTIONAL TRANSITIONS (NO HIDDEN TRANSITIONS UNDER B-ROLL!)**:
           - Trim every B-Roll clip (`2.5–5.0s`) inside its verified `action_timeline` peak (`in_ms..out_ms`) and anchor it to the exact spoken cue/phrase (`srt_from` + `sync_keyword`). Keep `mute: true` unless genuine tactile/food/product ASMR (`is_asmr: true, volume: 0.42`). Always leave `"pre_lut_id": null` (engine handles Sony S-Log3 automatically).
           - **INTENTIONAL B-ROLL vs TRANSITIONS**: If you cover an A-Roll cut with B-Roll (smooth L-cut/J-cut), set `"transition": null` on that hidden A-Roll cut and **do NOT** add a `Swish` SFX over an invisible cut! Only put visible CapCut Pro transitions (`film_blur`, `film_flash`, `zoom_switch`, `fast_swipe`, `glide_fade`) on open scene/chapter shifts that are NOT buried under B-Roll. Keep same-scene jump cuts clean (`transition: null`).
           - Use subtle `motion_feel` (`slow_push_in`, `slow_pull_out`, `pan_left/right`, `tilt_up/down`) sparingly on static emphasis shots; leave `null` on handheld/moving clips.
        3. **HUMAN-CENTRIC, TIGHTLY SRT-BOUND TYPOGRAPHY & SOUND (GUIDED BY ACTIVE THEME PACK)**:
           - Place crisp **2–5 word** labels wherever they genuinely help the viewer (NEVER subtitle spam):
             * **TIGHT START & END (`sync_keyword` + `end_keyword`)**: Every `text_segment` MUST disappear right when the Host finishes that specific point — ALWAYS pass **`"end_keyword"`** (2–3 closing words of that beat) or a tight `duration_ms` so text NEVER lingers past its topic, NEVER crosses a scene transition, and NEVER extends past the final video frame!
             * **Live A/B State & Demo Labels**: Whenever the Host switches or tests a live state (`"Chưa cắm mic"` → `"Đã cắm mic"`, `"Chống ồn: BẬT"` → `"Chống ồn: TẮT"`, `"Khoảng cách: 50–70m"`), add crisp silent `lower_third` state labels locked with `sync_keyword` + `end_keyword`.
             * **Concrete Product Specs, Chapters & Prices**: Add clean `chapter_title` headers on real topic shifts and concise `spec_callout` / `price_highlight` callouts evenly across the ENTIRE video (opening through outro).
           - Follow the **Active Theme Pack** below for locked visual styles, transitions, and sound restraint (keep auxiliary `lower_third` notes silent: `sfx_type: null`). Cross-check `product_hints` against ASR so brand names & numbers are spelled accurately.
        4. **PURE CAPCUT TYPOGRAPHY, VARIED TEXT ROLES & SOUND DESIGN (NO HYPERFRAMES)**:
           - Use **ONLY** `iCiel Panton` (`Black`, `Black Italic`, `Light`) and `Oswald` (`Oswald-Bold`, `Oswald-SemiBold`). Avoid boxed/pill text backgrounds (`bg_pill: false`) to keep Vietnamese typography crisp and glitch-free.
           - **HUMAN PUNCTUATION RULE (MANDATORY)**: NEVER use long dashes (`em-dash`/`en-dash`) -> always use standard `-`. NEVER use single middle dots/bullets as separators -> always use `:` (e.g. `TEST THỰC TẾ: PIN CON Ó`, `Pin 6000mAh - Sạc 100W`).
           - For **Review** videos, vary across rich text roles so the video never feels flat: `hook_title`, `chapter_title`, `popup_callout` (bouncy Popup + `pop` SFX), `spec_callout` (`cutlin`), `stat_metric` (`ding`), `pro_point` (`ding`), `con_warning` (gentle `wrong` / `wrong_soft` SFX — NEVER harsh siren), `compare_label`, `quote_highlight`, `price_highlight` (`pop`), `lower_third` (silent), `cta_badge`.
           - Priority SFX: `pop` (paired with popup text), `ding`, `cutlin`, `swish`, `camera_shutter`, `ui_hint`, `wrong` / `wrong_soft` (soft warning for cons/mistakes).
        \(themePackSection)
        \(assetLibSection)
        \(mode.systemRules)

        OUTPUT REQUIREMENT (DETERMINISTIC TIMELINE CONTRACT — ZERO DRIFT!):
        - `srt_from` / `srt_to` MUST ALWAYS be the exact 1-based integer `#cue` ID from `A-ROLL SPEECH TIMELINE` (e.g., `1`, `2`, `14`), NEVER milliseconds!
        - For EVERY `b_roll`, `text_segment`, `motion_overlay`, and standalone `sfx_event` in speech modes, ALWAYS include BOTH `"srt_from"` (cue ID) AND `"sync_keyword"` (2–4 exact spoken words from that cue) so CAedit's Deterministic Timeline Compiler locks every visual, text & sound to the exact ForcedAligner word millisecond with ZERO drift!
        Return ONLY a single valid JSON object (no commentary) matching this schema:
        {
          "project_name": "EROS_Project_Name",
          "project_aspect_ratio": "9:16 | 16:9",
          "theme_pack_id": "\(resolvedPackId)",
          "timeline": {
            "video_segments": [
              {
                "file_path": "/absolute/path/to/clip.mp4",
                "track": "a_roll | b_roll",
                "srt_from": 1,
                "srt_to": 2,
                "start_phrase": "2–4 từ bắt đầu chính xác nếu cần cắt bỏ mở đầu bị vấp trong cue (hoặc null)",
                "end_phrase": "2–4 từ kết thúc chính xác nếu cần cắt bỏ đuôi bị vấp trong cue (hoặc null)",
                "sync_keyword": "từ khóa trong thoại (tùy chọn cho B-Roll khi câu SRT dài > 7s)",
                "in_ms": 0,
                "out_ms": 4000,
                "timeline_start_ms": 0,
                "speed": 1.0,
                "scale": 1.0,
                "motion_feel": "slow_push_in | slow_pull_out | pan_left | pan_right | tilt_up | tilt_down | null",
                "mute": false,
                "is_asmr": false,
                "volume": 1.0,
                "transition": "film_blur | film_flash | lumin_flash | zoom_switch | glide_fade | fast_swipe | cluster_wipe | diagonal_wipes | glitch_blur | subtle_shake | spin_shift | pull_in | mix | black_fade | null",
                "pre_lut_id": null
              }
            ],
            "audio_segments": [],
            "sfx_events": [
              {
                "sfx_type": "pop | ding | cutlin | swish | camera_shutter | mouse_click | ui_hint | wrong | wrong_soft | whoosh | snap | lightbulb | magic_reveal | glitter | cash_register | coin | typing | correct | punch | explosion | alert | brass_ending",
                "srt_from": 1,
                "sync_keyword": "từ khóa kích hoạt âm thanh (tùy chọn)",
                "start_ms": 3900,
                "volume": 0.65
              }
            ],
            "text_segments": [
              {
                "text": "INOX 201",
                "archetype": "hook_title | chapter_title | popup_callout | spec_callout | stat_metric | pro_point | con_warning | compare_label | quote_highlight | price_highlight | lower_third | emphasis_caption | cta_badge | food_hook | food_dish_price | food_review_note | food_callout_pill | food_location_card",
                "text_style_name": "Exact name from LOCKED ROLE BLUEPRINT / LEARNED TEXT STYLES (or null)",
                "srt_from": 1,
                "srt_to": 1,
                "sync_keyword": "2–4 từ khóa bắt đầu hiển thị chữ trong thoại",
                "end_keyword": "2–4 từ khóa kết thúc hiển thị chữ trong thoại (tùy chọn, rất hữu ích cho nhãn trạng thái A/B)",
                "anim_in": "zoom_pop | bounce_in | slam_in | typewriter | wave_in | slide_up | slide_drop | wipe_lr | fade_smooth",
                "start_ms": 1000,
                "duration_ms": 2500,
                "beat_end_ms": 3500,
                "x_pos": 0.0,
                "y_pos": 0.61,
                "font_size": 15.0,
                "sfx_type": "pop",
                "animate": true,
                "is_placeholder": false
              }
            ]
          }
        }

        LOCAL AI CONTEXT DATA:
        \(compactContextForDirector(from: contextJSON))
        """
    }

    /// Build a zero-duplication, file-backed Orchestration Prompt for AI Agents (optimized for Antigravity,
    /// compatible with Claude Code / Codex) so the Agent takes over A-Z directly using CAedit's local Engine!
    static func buildAgentOrchestrationPrompt(
        mode: DirectorMode,
        sourceDirectory: String,
        analysisJSONPath: String,
        contactSheetPaths: [String],
        workspacePath: String,
        capCutOutputRoot: String,
        contextJSON: String,
        customBrief: String = "",
        themePackId: String = "auto"
    ) -> String {
        var canvasInfo = "Auto"
        var aspectRatio = "16:9"
        var totalClips = 0
        var aRollClips = 0
        var bRollClips = 0
        var isArchiveMode = false
        var archiveFolders = 0
        var archiveChapters = 0
        if let ctxData = contextJSON.data(using: .utf8),
           let ctxObj = try? JSONSerialization.jsonObject(with: ctxData) as? [String: Any] {
            if let cv = ctxObj["project_canvas"] as? [String: Any],
               let cw = (cv["width"] as? NSNumber)?.intValue,
               let ch = (cv["height"] as? NSNumber)?.intValue {
                aspectRatio = (ctxObj["project_aspect_ratio"] as? String) ?? (ch > cw ? "9:16" : "16:9")
                canvasInfo = "\(cw)x\(ch) (\(aspectRatio))"
            }
            isArchiveMode = (ctxObj["archive_mode"] as? Bool) ?? false
            if let stats = ctxObj["archive_stats"] as? [String: Any] {
                archiveFolders = (stats["total_event_folders"] as? NSNumber)?.intValue ?? 0
                archiveChapters = (stats["vo_chapter_count"] as? NSNumber)?.intValue ?? 0
            }
            if let clips = ctxObj["clips"] as? [[String: Any]] {
                aRollClips = clips.filter { ($0["roll_type"] as? String) == "a_roll" }.count
                if isArchiveMode, let fsums = ctxObj["folder_summaries"] as? [[String: Any]] {
                    bRollClips = fsums.reduce(0) { $0 + ((($1["clip_count"] as? NSNumber)?.intValue) ?? 0) }
                    totalClips = aRollClips + bRollClips
                } else {
                    totalClips = clips.count
                    bRollClips = max(0, totalClips - aRollClips)
                }
            }
        }

        let isAgentAutoPack = (themePackId == "auto")
        let (themePackSection, resolvedPackId): (String, String) = isAgentAutoPack
            ? ("", "auto")
            : buildThemePackSection(mode: mode, themePackId: themePackId, contextJSON: contextJSON)
        let folderLabel = sourceDirectory.isEmpty ? "<CHƯA CHỌN THƯ MỤC FOOTAGE>" : sourceDirectory
        let folderName = sourceDirectory.isEmpty
            ? "CAedit_Project"
            : URL(fileURLWithPath: sourceDirectory).lastPathComponent
        let sanitizedProjName = folderName
            .replacingOccurrences(of: #"^\d{6,8}[_\-\s]*"#, with: "", options: .regularExpression)
            .replacingOccurrences(of: #"[^A-Za-z0-9_\-]+"#, with: "_", options: .regularExpression)
            .trimmingCharacters(in: CharacterSet(charactersIn: "_"))
        let suggestedProjectName = sanitizedProjName.isEmpty ? "CAedit_Agent_Edit" : sanitizedProjName
        let planSavePath = sourceDirectory.isEmpty
            ? "<Thư mục footage>/Analysis_Cache/director_plan_\(mode.rawValue).json"
            : URL(fileURLWithPath: sourceDirectory)
                .appendingPathComponent("Analysis_Cache/director_plan_\(mode.rawValue).json").path
        let contactSheetBlock: String
        if contactSheetPaths.isEmpty {
            contactSheetBlock = "  (Chưa tạo — kiểm tra `<Thư mục footage>/Analysis_Cache/director_contact_sheet*.jpg` sau khi chạy pipeline)"
        } else {
            contactSheetBlock = contactSheetPaths.map { "  - `\($0)`" }.joined(separator: "\n")
        }
        let briefTrimmed = customBrief.trimmingCharacters(in: .whitespacesAndNewlines)
        let briefBlock = briefTrimmed.isEmpty ? "(Không có ghi chú thêm — dựng theo đúng mạch nội dung tự nhiên của footage)" : briefTrimmed
        let statsLine = totalClips > 0
            ? (isArchiveMode
                ? "LARGE ARCHIVE: \(totalClips) clips (\(aRollClips) VO/A-Roll · \(bRollClips) B-Roll trên \(archiveFolders) thư mục sự kiện · \(archiveChapters) chương VO) · Canvas \(canvasInfo)"
                : "\(totalClips) clips (\(aRollClips) A-Roll thoại · \(bRollClips) B-Roll/Hình) · Canvas \(canvasInfo)")
            : "Chưa tải cache (cần kiểm tra hoặc chạy `Engine/pipeline.py`)"

        let sharedDataDir = FileManager.default.homeDirectoryForCurrentUser
            .appendingPathComponent("Documents/CAedit_Data").path
        let skillDocPath = "\(sharedDataDir)/Skills/caedit-director/SKILL.md"
        let pyBinPath = FileManager.default.isExecutableFile(atPath: "\(workspacePath)/python_runtime/bin/python3")
            ? "\(workspacePath)/python_runtime/bin/python3"
            : "\(workspacePath)/.venv/bin/python3"

        let archiveDrillDownBlock = isArchiveMode ? """
        - **QUY TRÌNH KHO LỚN (PROGRESSIVE DRILL-DOWN · TỐI ƯU TOKEN)**:
          * KHÔNG đọc hết tất cả `folder_index.json` cùng lúc!
          * Tầng 0 (Đề xuất tổng): `"\(pyBinPath)" "\(workspacePath)/Engine/agent_toolkit.py" archive-overview --analysis "\(analysisJSONPath)"`
          * Tầng 1 (Tìm kiếm Vector đa ngôn ngữ): `"\(pyBinPath)" "\(workspacePath)/Engine/agent_toolkit.py" vector-search --analysis "\(analysisJSONPath)" --query "<mô tả cảnh>" --level both --top 25`
          * Tầng 2 (Soi chi tiết đúng thư mục liên quan): `"\(pyBinPath)" "\(workspacePath)/Engine/agent_toolkit.py" inspect-folder-detail --analysis "\(analysisJSONPath)" --folder "<folder_id>"`
          * Tầng 3 (Gộp kịch bản chương): `"\(pyBinPath)" "\(workspacePath)/Engine/agent_toolkit.py" merge-plans --plans plan_ch_01.json ... --out "\(planSavePath)" --project-name "\(suggestedProjectName)"`
        """ : ""

        return """
        # CAedit v2.2 × Antigravity — LỆNH ĐIỀU PHỐI DỰNG VIDEO TỰ ĐỘNG (A → Z)

        Hãy đóng vai **Đạo diễn & Tổng biên tập dựng phim chuyên nghiệp**, sử dụng trực tiếp bộ công cụ `CAedit` có sẵn trên máy để phân tích sâu, lên kịch bản dựng hoàn chỉnh (không cụt câu, không ảo giác), xuất thẳng ra dự án **CapCut Pro** và tự kiểm chứng chất lượng (QC) trước khi bàn giao.

        ## 1. THÔNG TIN DỰ ÁN & ĐƯỜNG DẪN THẬT TRÊN MÁY
        - **CAedit Engine / App Path**: `\(workspacePath)`
        - **Thư mục Dữ liệu chung (Templates · Skills · Theme Packs · Models)**: `\(sharedDataDir)`
        - **Thư mục Footage**: `\(folderLabel)`
        - **Chế độ dựng (`mode`)**: `\(mode.rawValue)` (\(mode.label))
        - **Thống kê sơ bộ**: \(statsLine)
        - **Tên dự án CapCut đề xuất**: `\(suggestedProjectName)`
        - **File phân tích CAedit (SRT + ForcedAligner words + VLM action_timeline + OCR + ASMR)**:
          `\(analysisJSONPath)`
        - **Ảnh Contact Sheet (có thước Y `+0.6 / 0.0 / -0.6` để đặt chữ né mặt/chủ thể)**:
        \(contactSheetBlock)
        - **File kịch bản JSON đầu ra**: `\(planSavePath)`
        - **Thư mục CapCut Drafts**: `\(capCutOutputRoot)`
        - **Ghi chú / Brief của chủ kênh**:
          \(briefBlock)
        \(archiveDrillDownBlock)

        ## 2. BỘ CHỦ ĐỀ & QUY TẮC DỰNG ÁP DỤNG
        - **`theme_pack_id`**: `\(resolvedPackId)`
        - **Quy tắc dấu câu Text (BẮT BUỘC)**: KHÔNG dùng dấu gạch dài (luôn thay bằng `-`), KHÔNG dùng dấu chấm đơn ngăn cách ý (luôn thay bằng `:`, ví dụ `TEST THỰC TẾ: PIN CON Ó`).
        \(themePackSection.isEmpty ? "- **Toàn quyền AI Agent tự đề xuất**: Chủ kênh đang để `Tự động` — hãy tự xem tỷ lệ khung hình (`\(aspectRatio)`), nội dung thoại và chạy `inspect-catalog` để chọn 1 trong 4 Bộ Chủ Đề chuẩn (`review`, `vlog`, `recap`, `am_thuc`) phù hợp nhất!" : themePackSection)
        - **Nguyên tắc chế độ `\(mode.label)`**:
        \(mode.systemRules)

        ## 3. QUY TRÌNH ĐIỀU PHỐI BẮT BUỘC (ANTIGRAVITY AGENT × PURE CAPCUT)
        0. **Đọc Skill Đạo diễn & Tra danh mục tài nguyên trước tiên**:
           - Đọc ngay `\(skillDocPath)` (hoặc `\(workspacePath)/.agents/skills/caedit-director/SKILL.md`) để nắm trọn bộ quy chuẩn phối chữ (chỉ dùng `iCiel Panton` & `Oswald`, hạn chế đóng khung), hiệu ứng CapCut thuần (100% native — HyperFrames đang tạm gỡ để tối ưu), SFX ưu tiên (`pop`, `ding`, `cutlin`, `swish`, `wrong` dịu tai) và vòng lặp QC.
           - Chạy `"\(pyBinPath)" "\(workspacePath)/Engine/agent_toolkit.py" inspect-catalog` để xem 4 Bộ Chủ Đề (`review`, `vlog`, `recap`, `am_thuc`), font `FULL_VN`, Transition Pro và SFX.
        1. **Kiểm tra dữ liệu CAedit (KHÔNG phân tích lại nếu đã có sẵn)**:
           - Kiểm tra `\(analysisJSONPath)`. Nếu file đã tồn tại và đủ clip thì dùng ngay.
           - Chỉ chạy lại `Engine/pipeline.py` nếu file chưa có hoặc thiếu clip mới:
             `"\(pyBinPath)" "\(workspacePath)/Engine/pipeline.py" --source "\(folderLabel)" --mode \(mode.rawValue) --style "\(sharedDataDir)/Style_Profiles/EROS_Style_\(mode == .review ? "Review" : mode == .vlog ? "Vlog" : mode == .recap ? "Recap" : "Food_Silent").json" --out "\(analysisJSONPath)"`
        2. **Đọc sâu dữ liệu & soi khung hình có lưới tọa độ CapCut**:
           - Dùng Python đọc trọn vẹn `\(analysisJSONPath)`: toàn bộ `speech_segments` (từ câu `#1` đến tận câu kết, đánh số `#1..#N` theo đúng thứ tự clip `roll_type == "a_roll"` giống `Engine/srt_helper.py`), toàn bộ `action_timeline` từng giây của mọi clip B-Roll, `detected_text` (OCR), `asmr_peaks_ms`, và `creation_time`.
           - Mở xem trực tiếp bằng `read_file` tất cả ảnh `director_contact_sheet*.jpg`. Với các cảnh quan trọng cần đặt chữ nổi bật, trích xuất frame nét kèm lưới tọa độ X/Y CapCut bằng:
             `"\(pyBinPath)" "\(workspacePath)/Engine/agent_toolkit.py" extract-frame --video "<clip_path>" --sec <giây> --out "<scratch>/frame.png"`
             rồi mở xem bằng `read_file` để căn vị trí chính xác, tuyệt đối không che mặt hay chi tiết sản phẩm.
        3. **Biên tập kịch bản JSON chất lượng cao (`\(planSavePath)`) — 100% Hiệu ứng CapCut thuần**:
           - Nếu video dài (> 10 phút hoặc nhiều chục clip), hãy **chia theo từng chương/phần** rồi ghép bằng Python thành file JSON hoàn chỉnh — tuyệt đối không bỏ sót hay làm qua loa nửa sau video.
           - **Cắt A-Roll chặt gọn nhưng KHÔNG BAO GIỜ CỤT GIỮA CÂU**:
             * Bỏ vấp, đếm nhịp (`1 2 3`, `lại`), khoảng nhai/chờ im lặng, chuyện hậu trường, câu nói lặp take hỏng; giữ trọn mạch nội dung hay đến hết outro.
             * Nếu một câu tốt dính mở đầu hoặc đuôi vấp trong cùng `#cue`, giữ nguyên cue đó và truyền **`"start_phrase"`** / **`"end_phrase"`** (2–4 từ gốc chính xác) — `Engine/timeline_compiler.py` sẽ cắt chuẩn tới từng mili-giây!
           - **Phủ B-Roll đúng câu thoại & phối Transition/Motion sáng tạo có tiết chế**:
             * Neo từng `b_roll` bằng `"srt_from"` (1-based cue ID) + `"sync_keyword"`, trim `"in_ms".."out_ms"` ngay khoảnh khắc hành động đẹp nhất, `mute: true` (trừ ASMR thật: `is_asmr: true, volume: 0.42`), luôn để `"pre_lut_id": null`.
             * Chỉ đặt CapCut Pro `transition` (`pull_in`, `slide_zoom`, `film_blur`, `mix`, `black_fade`) tại điểm chuyển chương/đổi bối cảnh lớn; jump-cut cùng cảnh để `null`; dùng `motion_feel` (`slow_push_in` / `slow_pull_out`) tinh tế ở câu nhấn quan trọng.
           - **Phối chữ đa dạng, sạch đẹp (CHỈ font `iCiel Panton` & `Oswald`, hạn chế đóng khung) + SFX chuẩn gu**:
             * Đặc biệt với **Review**: dùng luân phiên nhiều role (`hook_title`, `chapter_title`, `popup_callout` + âm `pop`, `spec_callout` + `cutlin`, `stat_metric` + `ding`, `pro_point` + `ding`, `con_warning` + âm `wrong`/`wrong_soft` dịu tai, `compare_label`, `quote_highlight`, `price_highlight`, `lower_third` im lặng) để video sinh động, không bị nhạt.
             * Neo từng `text_segment` bằng `"srt_from"` + `"sync_keyword"` (+ `"end_keyword"` hoặc `"srt_to"` để tắt đúng nhịp nói), đặt `"x_pos"`/`"y_pos"` linh hoạt vào khoảng trống sạch.
           - **Cấu trúc JSON chuẩn cho `Engine/capcut_engine.py`**:
             * Root: `{"project_name": "\(suggestedProjectName)", "project_aspect_ratio": "\(aspectRatio)", "theme_pack_id": "\(resolvedPackId)", "mode": "\(mode.rawValue)", "timeline": {"video_segments": [...], "audio_segments": [], "sfx_events": [...], "text_segments": [...]}}`.
        4. **Xuất dự án CapCut & Tự kiểm tra QC tự động**:
           - Xuất trực tiếp bằng lệnh (chạy với `BypassSandbox: true` vì ghi vào `~/Movies/CapCut/`):
             `"\(pyBinPath)" "\(workspacePath)/Engine/capcut_engine.py" --plan "\(planSavePath)" --template "\(workspacePath)/Workspace/CapCut_Templates/Sample_Draft" --output-root "\(capCutOutputRoot)" --live`
           - Ngay sau khi xuất, bắt buộc chạy công cụ kiểm lỗi tự động:
             `"\(pyBinPath)" "\(workspacePath)/Engine/agent_toolkit.py" qc-draft --draft "\(capCutOutputRoot)/\(suggestedProjectName)" --analysis "\(analysisJSONPath)"`
           - Nếu còn bất kỳ cảnh báo nào (`warnings` không rỗng), tự sửa `\(planSavePath)` và xuất lại đến khi `qc_passed: true`.
           - Báo cáo ngắn gọn bằng **tiếng Việt**: tên dự án CapCut, tổng thời lượng, tóm tắt các chương, số lượng A-Roll / B-Roll / Text / Transition / SFX, và sẵn sàng chỉnh sửa ngay theo góp ý của mình!
        """
    }

    /// Load saved Theme Packs from CAedit_Data and build an active Theme Pack directive for AI Cloud.
    private static func buildThemePackSection(mode: DirectorMode, themePackId: String, contextJSON: String) -> (String, String) {
        let fm = FileManager.default
        let sharedPacks = fm.homeDirectoryForCurrentUser
            .appendingPathComponent("Documents/CAedit_Data/Theme_Packs")
        let legacyPacks = fm.homeDirectoryForCurrentUser
            .appendingPathComponent("Library/Application Support/CAedit/Style_Profiles/Theme_Packs")
        let packsDir = fm.fileExists(atPath: sharedPacks.path) ? sharedPacks : legacyPacks
        guard fm.fileExists(atPath: packsDir.path),
              let files = try? fm.contentsOfDirectory(at: packsDir, includingPropertiesForKeys: nil) else {
            return ("", themePackId)
        }
        var packs: [ThemePackItem] = []
        for f in files where f.pathExtension == "json" && !f.lastPathComponent.hasPrefix("_") {
            if let data = try? Data(contentsOf: f),
               let item = try? JSONDecoder().decode(ThemePackItem.self, from: data) {
                packs.append(item)
            }
        }
        guard !packs.isEmpty else { return ("", themePackId) }

        let chosenPack: ThemePackItem?
        let reason: String
        if themePackId != "auto", let explicit = packs.first(where: { $0.id == themePackId }) {
            chosenPack = explicit
            reason = "USER SELECTED"
        } else {
            let autoRes = ThemePackStore.autoMatchPack(packs: packs, mode: mode, contextJSON: contextJSON)
            chosenPack = autoRes.pack
            reason = autoRes.reason
        }
        guard let pack = chosenPack else { return ("", "auto") }

        var lines: [String] = []
        lines.append("- **ACTIVE THEME PACK (`\(pack.name)` · id=`\(pack.id)` · \(reason)) — FOLLOW THIS HARMONIZED VISUAL + AUDIO KIT ACROSS THE ENTIRE VIDEO**:")
        if !pack.copywriting_vibe.isEmpty {
            lines.append("  * Copywriting & Aesthetic Vibe: \(pack.copywriting_vibe)")
        }
        let chTr = pack.transitions.chapter.joined(separator: ", ")
        let brTr = pack.transitions.broll.joined(separator: ", ")
        lines.append("  * Preferred Transitions (CAPCUT PRO UNLOCKED — CAedit auto-pulls any Pro transition from CapCut!): chapter=[\(chTr)], b_roll=[\(brTr)]")
        lines.append("  * Sound Profile: style=`\(pack.sound_profile.style)`, cooldown=\(pack.sound_profile.sfx_cooldown_ms)ms, max_vol=\(String(format: "%.2f", pack.sound_profile.max_volume))")

        var roleParts: [String] = []
        for rkey in ["hook_title", "chapter_title", "popup_callout", "spec_callout", "stat_metric", "pro_point", "con_warning", "compare_label", "quote_highlight", "price_highlight", "lower_third", "emphasis_caption", "cta_badge"] {
            if let rc = pack.text_roles[rkey] {
                let sfx = (rc.sfx_type == nil || rc.sfx_type?.isEmpty == true || rc.sfx_type == "none") ? "null (SILENT)" : "\"\(rc.sfx_type!)\""
                let styleTag = (rc.render_mode == "asset_or_native" && !(rc.asset_name ?? "").isEmpty) ? "style=\"\(rc.asset_name!)\"" : "font=\(rc.font_name ?? "iCiel Panton Black")"
                roleParts.append("`\(rkey)`(\(styleTag), anim=`\(rc.anim_in ?? "fade_smooth")`, sfx=\(sfx))")
            }
        }
        if !roleParts.isEmpty {
            lines.append("  * Locked 7-Tier Text Styles & SFX (choose `x_pos`/`y_pos` dynamically per shot from `director_contact_sheet*.jpg` — NEVER pin a fixed corner!): \(roleParts.joined(separator: " | "))")
        }
        return (lines.joined(separator: "\n"), pack.id)
    }

    /// Estimate total target timeline duration (seconds) from contextJSON speech/clip metadata.
    private static func estimateVideoDurationSec(from contextJSON: String) -> Double {
        guard let data = contextJSON.data(using: .utf8),
              let obj = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
              let clips = obj["clips"] as? [[String: Any]] else {
            return 120.0
        }
        var aRollKeepMs: Double = 0
        var totalClipSec: Double = 0
        for clip in clips {
            let meta = clip["metadata"] as? [String: Any]
            let durS = (meta?["duration_sec"] as? NSNumber)?.doubleValue ?? 0
            totalClipSec += durS
            if let segs = clip["speech_segments"] as? [[String: Any]], !segs.isEmpty {
                for s in segs {
                    let status = ((s["take_status"] as? String) ?? "KEEP").uppercased()
                    if status == "DISCARD" || status == "FALSE_START" { continue }
                    let s0 = (s["start_ms"] as? NSNumber)?.doubleValue ?? 0
                    let s1 = (s["end_ms"] as? NSNumber)?.doubleValue ?? s0
                    if s1 > s0 { aRollKeepMs += (s1 - s0) }
                }
            }
        }
        if aRollKeepMs > 5000 {
            return aRollKeepMs / 1000.0
        }
        return max(30.0, min(totalClipSec, 1800.0))
    }

    /// Build explicit duration-scaled text quota so AI Cloud covers the ENTIRE timeline evenly (not just the first 3 minutes).
    private static func buildTextQuotaInstruction(durationSec: Double, mode: DirectorMode) -> String {
        if mode == .foodSilent {
            return "Target 65–75% readable story-beat coverage with 25–35% clean breathing space using food_* archetypes."
        }
        let mins = durationSec / 60.0
        let minTexts = max(5, Int((durationSec / 38.0).rounded()))
        let maxTexts = max(minTexts + 4, Int((durationSec / 22.0).rounded()))
        let chapters = max(3, min(10, Int((mins * 0.65).rounded()) + 2))
        let durStr = String(format: "%.1f", mins)
        return "ESTIMATED VIDEO LENGTH = ~\(durStr) min -> OUTPUT **\(minTexts)–\(maxTexts) `text_segments`** distributed evenly from 00:00 to the FINAL minute (~1 key text every 22–38s, NEVER leaving >90s blank without a chapter/spec/label!). Structure across ~\(chapters) chapters: 1 `hook_title` + \(chapters - 1)–\(chapters) `chapter_title`s + rich `spec_callout` / `price_highlight` / silent `lower_third` labels + 1 closing `cta_badge`. Do NOT spam subtitles — pick meaningful ideas!"
    }

    /// Pick the single locked style/template name for a canonical role (mirrors Engine/text_system.py).
    private static func pickLockedStyleName(role: String, texts: [[String: Any]], usedHook: String = "") -> String? {
        func blob(_ it: [String: Any]) -> String {
            let n = (it["name"] as? String) ?? ""
            let r = (it["ai_role"] as? String) ?? ""
            let note = (it["ai_note"] as? String) ?? ""
            let sum = (it["summary"] as? String) ?? ""
            return "\(n) \(r) \(note) \(sum)".lowercased()
        }
        func score(_ it: [String: Any]) -> Double {
            let n = ((it["name"] as? String) ?? "").lowercased()
            let sub = ((it["subtype"] as? String) ?? "").lowercased()
            let r = ((it["ai_role"] as? String) ?? "").lowercased()
            let b = blob(it)
            var s = 0.0
            switch role {
            case "hook_title":
                if r == "hook_title" { s += 6.0 }
                if sub == "text_template" { s += 2.5 }
                if n.contains("movie titles") || n.contains("title here") || n.contains("title 1") { s += 2.5 }
                if b.contains("tắt để giảm nhiễu") { s -= 1.5 }
            case "chapter_title":
                if r == "hook_title" || r == "chapter_title" { s += 4.5 }
                if n.contains("title 1") || n.contains("title here") || b.contains("heading") || b.contains("uy tín") { s += 4.5 }
                if sub == "text_style" && n.contains("title") { s += 2.0 }
                if n.contains("movie titles") || n.contains("sparkle") { s -= 4.0 }
                if !usedHook.isEmpty && n == usedHook.lowercased() { s -= 2.5 }
            case "spec_callout":
                if r == "spec_callout" { s += 6.0 }
                if n.contains("callout") || n.contains("lower third 2") || b.contains("glitch") || b.contains("trỏ thẳng") { s += 4.0 }
                if b.contains("vàng") || b.contains("#ffe02e") || b.contains("giá bán") { s -= 2.0 }
            case "price_highlight":
                if b.contains("giá") || b.contains("#ffe02e") || b.contains("vàng") { s += 10.0 }
                else if b.contains("sparkle") || b.contains("bắt mắt") { s += 6.0 }
                if r == "price_highlight" || r == "spec_callout" || r == "emphasis_caption" { s += 2.0 }
            case "lower_third":
                if r == "lower_third" { s += 6.0 }
                if b.contains("cơ bản") || b.contains("minimalist") || b.contains("gọn gàng") || n.contains("lower third 1") || n.contains("black and white") { s += 4.5 }
                if b.contains("glitch") || b.contains("sparkle") || b.contains("vàng") || b.contains("movie") { s -= 4.0 }
            case "emphasis_caption":
                if r == "emphasis_caption" { s += 6.0 }
                if n.contains("black and white") || b.contains("minimalist") { s += 3.0 }
            default:
                if r == "cta_badge" || r == "spec_callout" { s += 4.5 }
                if b.contains("giá") || b.contains("vàng") || b.contains("callout") { s += 2.5 }
            }
            return s
        }
        guard let best = texts.max(by: { score($0) < score($1) }), score(best) > 0 else { return nil }
        return best["name"] as? String
    }

    /// Read enabled user-curated Text Styles, Video Effects, Transitions & SFX for the active DirectorMode.
    private static func buildUserAssetLibrarySection(mode: DirectorMode) -> String {
        let fm = FileManager.default
        let sharedLib = fm.homeDirectoryForCurrentUser
            .appendingPathComponent("Documents/CAedit_Data/Style_Profiles/caedit_asset_library.json")
        let appSupport = fm.homeDirectoryForCurrentUser
            .appendingPathComponent("Library/Application Support/CAedit/Style_Profiles/caedit_asset_library.json")
        let workspaceFallback = URL(fileURLWithPath: fm.currentDirectoryPath)
            .appendingPathComponent("Workspace/Style_Profiles/caedit_asset_library.json")

        let libURL = fm.fileExists(atPath: sharedLib.path)
            ? sharedLib
            : (fm.fileExists(atPath: appSupport.path) ? appSupport : workspaceFallback)
        guard fm.fileExists(atPath: libURL.path),
              let data = try? Data(contentsOf: libURL),
              let obj = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
              let items = obj["items"] as? [[String: Any]] else {
            return ""
        }

        let modeKey = mode.rawValue
        let active = items.filter { it in
            let enabled = (it["enabled"] as? Bool) ?? true
            let modes = (it["modes"] as? [String]) ?? []
            return enabled && modes.contains(modeKey)
        }
        guard !active.isEmpty else { return "" }

        let texts = active.filter { ($0["kind"] as? String) == "text" }
        let vfxs  = active.filter { ($0["kind"] as? String) == "video_effect" }
        let trns  = active.filter { ($0["kind"] as? String) == "transition" }
        let sfxs  = active.filter { ($0["kind"] as? String) == "sfx" }

        var lines: [String] = []
        lines.append("- USER CURATED CAPCUT ASSET LIBRARY (ACTIVE FOR \(mode.rawValue.uppercased()) — PREFER THESE LEARNED ASSETS!):")
        if !texts.isEmpty {
            if mode != .foodSilent {
                let hookName = pickLockedStyleName(role: "hook_title", texts: texts) ?? ""
                let chapName = pickLockedStyleName(role: "chapter_title", texts: texts, usedHook: hookName) ?? ""
                let specName = pickLockedStyleName(role: "spec_callout", texts: texts) ?? ""
                let priceName = pickLockedStyleName(role: "price_highlight", texts: texts) ?? ""
                let ltName = pickLockedStyleName(role: "lower_third", texts: texts) ?? ""
                let empName = pickLockedStyleName(role: "emphasis_caption", texts: texts) ?? ""
                var bp: [String] = []
                if !hookName.isEmpty  { bp.append("`hook_title` -> `\(hookName)` + `magic_reveal`") }
                if !chapName.isEmpty  { bp.append("`chapter_title` -> `\(chapName)` + `popup`") }
                if !specName.isEmpty  { bp.append("`spec_callout` -> `\(specName)` + `ui_hint`") }
                if !priceName.isEmpty { bp.append("`price_highlight` -> `\(priceName)` + `ding`") }
                if !ltName.isEmpty    { bp.append("`lower_third` -> `\(ltName)` + `sfx_type: null` (SILENT)") }
                if !empName.isEmpty   { bp.append("`emphasis_caption` -> `\(empName)` + `lightbulb`/silent") }
                if !bp.isEmpty {
                    lines.append("  * **LOCKED ROLE BLUEPRINT (USE THESE EXACT `text_style_name` VALUES FOR VISUAL CONSISTENCY ACROSS THE ENTIRE VIDEO)**: \(bp.joined(separator: " | "))")
                }
            }
            let names = texts.compactMap { it -> String? in
                guard let n = it["name"] as? String else { return nil }
                let role = (it["ai_role"] as? String) ?? ""
                let note = (it["ai_note"] as? String) ?? ""
                let sum = (it["summary"] as? String) ?? ""
                var meta: [String] = []
                if !role.isEmpty { meta.append("role=\(role)") }
                if !note.isEmpty { meta.append(note) }
                else if !sum.isEmpty { meta.append(sum) }
                return meta.isEmpty ? "`\(n)`" : "`\(n)` (\(meta.joined(separator: " · ")))"
            }
            lines.append("  * LEARNED TEXT STYLES (inspect attached `text_styles_sheet_\(modeKey).png`): \(names.joined(separator: "; "))")
        }
        if !vfxs.isEmpty {
            let names = vfxs.compactMap { $0["name"] as? String }.map { "`\($0)`" }
            lines.append("  * LEARNED VIDEO EFFECTS (optional `video_effect` field on video_segments): \(names.joined(separator: ", "))")
        }
        if !trns.isEmpty {
            let names = trns.compactMap { $0["name"] as? String }.map { "`\($0)`" }
            lines.append("  * LEARNED TRANSITIONS (use in `transition`, or request any CapCut transition name — CAedit auto-pulls new ones!): \(names.joined(separator: ", "))")
        }
        if !sfxs.isEmpty {
            let names = sfxs.compactMap { $0["name"] as? String }.map { "`\($0)`" }
            lines.append("  * LEARNED SOUND EFFECTS (use in `sfx_events[].sfx_type` / `text_segments[].sfx_type`): \(names.joined(separator: ", "))")
        }
        return lines.joined(separator: "\n")
    }
}
