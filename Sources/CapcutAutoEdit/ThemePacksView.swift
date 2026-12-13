import AppKit
import SwiftUI

// MARK: - Helper Hex Color Parser
private func colorFromHex(_ hex: String, fallback: Color = .white) -> Color {
    let clean = hex.trimmingCharacters(in: .whitespacesAndNewlines).replacingOccurrences(of: "#", with: "")
    guard clean.count >= 6, let rgb = UInt64(clean.prefix(6), radix: 16) else { return fallback }
    let r = Double((rgb >> 16) & 0xFF) / 255.0
    let g = Double((rgb >> 8) & 0xFF) / 255.0
    let b = Double(rgb & 0xFF) / 255.0
    return Color(red: r, green: g, blue: b)
}

// MARK: - Full-Window Theme Packs Manager View (Tab 1: Bộ Chủ Đề)
struct ThemePacksView: View {
    @ObservedObject var vm: AppViewModel
    @ObservedObject var store: ThemePackStore
    let styleAccent: Color

    @State private var filterMode: String = "all"
    @State private var inspectedPackId: String? = nil
    @State private var showLearnSheet: Bool = false
    @State private var renameDraft: String = ""
    @State private var isEditingName: Bool = false

    private var filteredPacks: [ThemePackItem] {
        if filterMode == "all" { return store.packs }
        return store.packs.filter { $0.target_modes.contains(filterMode) }
    }

    private var inspectedPack: ThemePackItem? {
        if let pid = inspectedPackId, let p = store.packs.first(where: { $0.id == pid }) {
            return p
        }
        if vm.selectedThemePackId != "auto", let p = store.packs.first(where: { $0.id == vm.selectedThemePackId }) {
            return p
        }
        return filteredPacks.first ?? store.packs.first
    }

    var body: some View {
        VStack(spacing: 10) {
            topToolbar

            if let err = store.errorText {
                HStack(spacing: 8) {
                    Image(systemName: "exclamationmark.triangle.fill")
                        .foregroundColor(.orange)
                    Text(err)
                        .font(.system(size: 11.5, weight: .medium))
                        .foregroundColor(.white)
                    Spacer()
                    Button(vm.t("Đóng", "Close")) { store.errorText = nil }
                        .buttonStyle(.plain)
                        .font(.system(size: 11, weight: .semibold))
                        .foregroundColor(.white.opacity(0.7))
                }
                .padding(.horizontal, 12)
                .padding(.vertical, 8)
                .background(RoundedRectangle(cornerRadius: 10).fill(Color.orange.opacity(0.16)))
                .overlay(RoundedRectangle(cornerRadius: 10).strokeBorder(Color.orange.opacity(0.45), lineWidth: 0.8))
            }

            if showLearnSheet {
                learnFromVideoPanel
                    .transition(.opacity.combined(with: .move(edge: .top)))
            }

            // Main Split: Left Pack Grid + Right 7-Tier Blueprint Inspector
            HStack(spacing: 12) {
                packGridColumn
                    .frame(maxWidth: .infinity, maxHeight: .infinity)

                if let activePack = inspectedPack {
                    packDetailInspector(activePack)
                        .frame(width: 340)
                        .frame(maxHeight: .infinity)
                }
            }
        }
        .onAppear {
            if store.packs.isEmpty {
                store.loadPacks()
            }
        }
    }

    // MARK: - Top Toolbar (Monochrome High-Contrast, Zero-GPU)
    private var topToolbar: some View {
        HStack(spacing: 10) {
            VStack(alignment: .leading, spacing: 2) {
                HStack(spacing: 8) {
                    Text(vm.t("Bộ Chủ Đề Đồng Bộ", "Unified Theme Packs"))
                        .font(.system(size: 14, weight: .bold, design: .rounded))
                        .foregroundColor(.white)
                    Text("\(store.packs.count) \(vm.t("bộ", "packs"))")
                        .font(.system(size: 10.5, weight: .bold, design: .monospaced))
                        .foregroundColor(.white.opacity(0.65))
                        .padding(.horizontal, 7)
                        .padding(.vertical, 2)
                        .background(Capsule().fill(Color.white.opacity(0.10)))
                }
                Text(vm.t("Mỗi bộ gồm trọn gói Text + Hiệu ứng + Chuyển cảnh + Âm thanh đồng bộ toàn video.", "Each pack bundles coordinated Text, Effects, Transitions, and SFX across the video."))
                    .font(.system(size: 11))
                    .foregroundColor(.white.opacity(0.56))
            }

            Spacer()

            // Filter pills
            HStack(spacing: 3) {
                ForEach([("all", vm.t("Tất cả", "All")), ("review", "Review"), ("recap", "Recap"), ("vlog", "Vlog")], id: \.0) { key, label in
                    let sel = filterMode == key
                    Button {
                        filterMode = key
                    } label: {
                        Text(label)
                            .font(.system(size: 11, weight: sel ? .bold : .medium))
                            .foregroundColor(sel ? .black : .white.opacity(0.75))
                            .padding(.horizontal, 10)
                            .padding(.vertical, 5)
                            .background(Capsule().fill(sel ? Color.white : Color.clear))
                    }
                    .buttonStyle(.plain)
                }
            }
            .padding(3)
            .background(Capsule().fill(Color(red: 0.13, green: 0.135, blue: 0.155)))
            .overlay(Capsule().strokeBorder(Color.white.opacity(0.18), lineWidth: 0.8))

            // Quick Auto-Match Toggle
            let isAuto = vm.selectedThemePackId == "auto"
            Button {
                vm.selectedThemePackId = "auto"
            } label: {
                HStack(spacing: 5) {
                    Image(systemName: "sparkles")
                        .font(.system(size: 10.5, weight: .bold))
                    Text(vm.t("Tự động theo Sub", "Auto by Sub"))
                        .font(.system(size: 11.5, weight: .bold))
                }
                .foregroundColor(isAuto ? .black : .white.opacity(0.85))
                .padding(.horizontal, 12)
                .padding(.vertical, 6.5)
                .background(Capsule().fill(isAuto ? Color.white : Color.white.opacity(0.08)))
                .overlay(Capsule().strokeBorder(Color.white.opacity(isAuto ? 0 : 0.22), lineWidth: 0.9))
            }
            .buttonStyle(.plain)
            .help(vm.t("Khi bật, CAedit tự đọc file sub (SRT) và mood video để chọn Bộ Chủ Đề phù hợp nhất", "Automatically selects the best Theme Pack based on transcript & video mood"))

            // Primary Action: Learn New Theme Pack from Reference Video
            Button {
                withAnimation(.easeInOut(duration: 0.18)) {
                    showLearnSheet.toggle()
                }
            } label: {
                HStack(spacing: 5) {
                    Image(systemName: showLearnSheet ? "xmark" : "plus.circle.fill")
                        .font(.system(size: 11.5, weight: .bold))
                    Text(showLearnSheet ? vm.t("Đóng bảng học", "Close Panel") : vm.t("Học từ Video mẫu", "Learn from Video"))
                        .font(.system(size: 11.5, weight: .bold))
                }
                .foregroundColor(.black)
                .padding(.horizontal, 13)
                .padding(.vertical, 6.5)
                .background(Capsule().fill(Color.white))
            }
            .buttonStyle(.plain)
        }
        .padding(.horizontal, 14)
        .padding(.vertical, 10)
        .liquidGlass(cornerRadius: 14, highlight: 0.18)
    }

    // MARK: - 3-Step Deep Learning Panel (Video -> AI Cloud -> Name & Save)
    private var learnFromVideoPanel: some View {
        VStack(alignment: .leading, spacing: 10) {
            HStack {
                HStack(spacing: 6) {
                    Image(systemName: "film.stack")
                        .font(.system(size: 12, weight: .bold))
                        .foregroundColor(.white)
                    Text(vm.t("Học Bộ Chủ Đề mới từ Video mẫu (qua AI Cloud)", "Learn New Theme Pack from Reference Video (via AI Cloud)"))
                        .font(.system(size: 12.5, weight: .bold))
                        .foregroundColor(.white)
                }
                Spacer()
                if !store.statusText.isEmpty {
                    Text(store.statusText)
                        .font(.system(size: 11, weight: .medium))
                        .foregroundColor(Color(red: 0.35, green: 0.92, blue: 0.60))
                        .lineLimit(1)
                }
            }

            HStack(alignment: .top, spacing: 12) {
                // Step 1: Pick Reference Video & Preview Extracted 4x4 Sheet
                VStack(alignment: .leading, spacing: 8) {
                    Text(vm.t("BƯỚC 1 · CHỌN VIDEO MẪU", "STEP 1 · REFERENCE VIDEO"))
                        .font(.system(size: 10, weight: .bold, design: .monospaced))
                        .foregroundColor(.white.opacity(0.58))

                    Button {
                        store.pickReferenceVideoAndExtract()
                    } label: {
                        HStack(spacing: 6) {
                            Image(systemName: store.isExtractingRef ? "hourglass" : "video.badge.plus")
                                .font(.system(size: 12, weight: .semibold))
                            Text(store.refVideoName.isEmpty ? vm.t("Chọn file video (.mp4 / .mov)", "Select video (.mp4 / .mov)") : store.refVideoName)
                                .font(.system(size: 11.5, weight: .semibold))
                                .lineLimit(1)
                            Spacer()
                        }
                        .foregroundColor(.white)
                        .padding(.horizontal, 10)
                        .padding(.vertical, 8)
                        .background(RoundedRectangle(cornerRadius: 9).fill(Color.white.opacity(0.08)))
                        .overlay(RoundedRectangle(cornerRadius: 9).strokeBorder(Color.white.opacity(0.22), lineWidth: 0.8))
                    }
                    .buttonStyle(.plain)
                    .disabled(store.isExtractingRef)

                    if !store.refSheetPath.isEmpty, let nsImg = NSImage(contentsOfFile: store.refSheetPath) {
                        HStack(spacing: 8) {
                            Image(nsImage: nsImg)
                                .resizable()
                                .aspectRatio(contentMode: .fill)
                                .frame(width: 96, height: 56)
                                .clipShape(RoundedRectangle(cornerRadius: 6))
                                .overlay(RoundedRectangle(cornerRadius: 6).strokeBorder(Color.white.opacity(0.25), lineWidth: 0.8))

                            VStack(alignment: .leading, spacing: 4) {
                                Text(vm.t("Đã trích 16 khung hình", "Extracted 16 frames"))
                                    .font(.system(size: 11, weight: .semibold))
                                    .foregroundColor(.white)
                                Button(vm.t("Mở ảnh trong Finder", "Reveal in Finder")) {
                                    store.revealRefSheetInFinder()
                                }
                                .buttonStyle(.plain)
                                .font(.system(size: 10.5, weight: .bold))
                                .foregroundColor(.black)
                                .padding(.horizontal, 8)
                                .padding(.vertical, 4)
                                .background(Capsule().fill(Color.white))
                            }
                        }
                    } else {
                        Text(vm.t("Có thể bỏ qua Bước 1 nếu bạn muốn gửi thẳng link YouTube lên AI Cloud kèm Prompt ở Bước 2.", "Optional: skip Step 1 if you send a video link directly with the Prompt in Step 2."))
                            .font(.system(size: 10.5))
                            .foregroundColor(.white.opacity(0.48))
                            .fixedSize(horizontal: false, vertical: true)
                    }
                }
                .frame(width: 245)

                Divider().background(Color.white.opacity(0.14))

                // Step 2: Copy Deep-Learning Prompt
                VStack(alignment: .leading, spacing: 8) {
                    Text(vm.t("BƯỚC 2 · COPY LÊN AI CLOUD", "STEP 2 · COPY PROMPT"))
                        .font(.system(size: 10, weight: .bold, design: .monospaced))
                        .foregroundColor(.white.opacity(0.58))

                    Button {
                        store.copyLearnPackPrompt()
                    } label: {
                        HStack(spacing: 6) {
                            Image(systemName: "doc.on.doc.fill")
                                .font(.system(size: 11.5, weight: .bold))
                            Text(vm.t("Copy Prompt Học Sâu", "Copy Deep-Learn Prompt"))
                                .font(.system(size: 11.5, weight: .bold))
                        }
                        .foregroundColor(.black)
                        .frame(maxWidth: .infinity)
                        .padding(.vertical, 8.5)
                        .background(RoundedRectangle(cornerRadius: 9).fill(Color.white))
                    }
                    .buttonStyle(.plain)

                    Text(vm.t("Dán Prompt + ảnh 16 khung hình (hoặc link video) vào Gemini / Claude để AI trích xuất đủ Text, Font, Animation, Transition & SFX.", "Paste Prompt + 16-frame sheet (or video link) into Gemini / Claude to extract Text, Font, Animation, Transitions & SFX."))
                        .font(.system(size: 10.5))
                        .foregroundColor(.white.opacity(0.55))
                        .fixedSize(horizontal: false, vertical: true)
                }
                .frame(width: 215)

                Divider().background(Color.white.opacity(0.14))

                // Step 3: Paste JSON -> Name -> Save Pack
                VStack(alignment: .leading, spacing: 7) {
                    HStack {
                        Text(vm.t("BƯỚC 3 · DÁN JSON & ĐẶT TÊN LƯU TRỮ", "STEP 3 · PASTE JSON & SAVE"))
                            .font(.system(size: 10, weight: .bold, design: .monospaced))
                            .foregroundColor(.white.opacity(0.58))
                        Spacer()
                        Button(vm.t("Dán nhanh", "Quick Paste")) {
                            if let s = NSPasteboard.general.string(forType: .string) {
                                store.learnedJSONInput = s
                            }
                        }
                        .buttonStyle(.plain)
                        .font(.system(size: 10.5, weight: .bold))
                        .foregroundColor(.white.opacity(0.85))
                    }

                    TextEditor(text: $store.learnedJSONInput)
                        .font(.system(size: 10.5, design: .monospaced))
                        .scrollContentBackground(.hidden)
                        .padding(6)
                        .frame(height: 62)
                        .background(RoundedRectangle(cornerRadius: 8).fill(Color.black.opacity(0.45)))
                        .overlay(RoundedRectangle(cornerRadius: 8).strokeBorder(Color.white.opacity(0.20), lineWidth: 0.8))

                    HStack(spacing: 8) {
                        TextField(vm.t("Tên Bộ Chủ Đề...", "Theme Pack name..."), text: $store.newPackName)
                            .textFieldStyle(.plain)
                            .font(.system(size: 11.5, weight: .semibold))
                            .padding(.horizontal, 9)
                            .padding(.vertical, 6)
                            .background(RoundedRectangle(cornerRadius: 8).fill(Color.white.opacity(0.08)))
                            .overlay(RoundedRectangle(cornerRadius: 8).strokeBorder(Color.white.opacity(0.20), lineWidth: 0.8))

                        // Mode multi-select toggles
                        HStack(spacing: 3) {
                            ForEach([("review", "Rev"), ("recap", "Rec"), ("vlog", "Vlog")], id: \.0) { mk, ml in
                                let on = store.newPackModes.contains(mk)
                                Button {
                                    if on && store.newPackModes.count > 1 { store.newPackModes.remove(mk) }
                                    else { store.newPackModes.insert(mk) }
                                } label: {
                                    Text(ml)
                                        .font(.system(size: 10, weight: .bold))
                                        .foregroundColor(on ? .black : .white.opacity(0.7))
                                        .padding(.horizontal, 7)
                                        .padding(.vertical, 5)
                                        .background(Capsule().fill(on ? Color.white : Color.white.opacity(0.08)))
                                }
                                .buttonStyle(.plain)
                            }
                        }

                        Button {
                            store.saveLearnedPack { saved in
                                if let s = saved {
                                    inspectedPackId = s.id
                                    vm.selectedThemePackId = s.id
                                    withAnimation { showLearnSheet = false }
                                }
                            }
                        } label: {
                            Text(vm.t("Lưu Bộ", "Save Pack"))
                                .font(.system(size: 11.5, weight: .bold))
                                .foregroundColor(.black)
                                .padding(.horizontal, 14)
                                .padding(.vertical, 6.5)
                                .background(Capsule().fill(store.learnedJSONInput.isEmpty ? Color.white.opacity(0.35) : Color.white))
                        }
                        .buttonStyle(.plain)
                        .disabled(store.learnedJSONInput.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
                    }
                }
                .frame(maxWidth: .infinity)
            }
        }
        .padding(14)
        .liquidGlass(cornerRadius: 14, highlight: 0.28)
    }

    // MARK: - Left Pack Cards Grid
    private var packGridColumn: some View {
        ScrollView {
            LazyVGrid(columns: [GridItem(.adaptive(minimum: 250, maximum: 340), spacing: 12)], spacing: 12) {
                ForEach(filteredPacks) { pack in
                    packCard(pack)
                }
            }
            .padding(12)
        }
        .liquidGlass(cornerRadius: 16, highlight: 0.16)
    }

    private func packCard(_ pack: ThemePackItem) -> some View {
        let isSelectedForProject = (vm.selectedThemePackId == pack.id)
        let isInspected = (inspectedPack?.id == pack.id)
        let bgCol = colorFromHex(pack.preview_palette.bg, fallback: Color(red: 0.08, green: 0.085, blue: 0.10))
        let primCol = colorFromHex(pack.preview_palette.primary, fallback: .white)
        let accCol = colorFromHex(pack.preview_palette.accent, fallback: .yellow)
        let secCol = colorFromHex(pack.preview_palette.secondary, fallback: .white.opacity(0.7))

        return VStack(alignment: .leading, spacing: 9) {
            // Zero-GPU Native Typography Specimen Preview
            ZStack {
                RoundedRectangle(cornerRadius: 10, style: .continuous)
                    .fill(bgCol)
                    .overlay(
                        RoundedRectangle(cornerRadius: 10, style: .continuous)
                            .strokeBorder(Color.white.opacity(0.14), lineWidth: 0.8)
                    )

                VStack(spacing: 6) {
                    let hookSpec = pack.text_roles["hook_title"]
                    let isUpper = hookSpec?.uppercase ?? true
                    let tracking = CGFloat((hookSpec?.letter_spacing ?? 0.06) * 24.0)
                    Text(isUpper ? vm.t("TIÊU ĐỀ CHÍNH", "MAIN HEADLINE") : vm.t("Tiêu đề chính", "Main Headline"))
                        .font(.system(size: 16, weight: .heavy, design: .default))
                        .tracking(min(4.0, tracking))
                        .foregroundColor(primCol)

                    HStack(spacing: 6) {
                        Text(vm.t("2.990.000đ", "$99.00"))
                            .font(.system(size: 11.5, weight: .bold))
                            .foregroundColor(accCol)
                        Text("·")
                            .foregroundColor(secCol.opacity(0.6))
                        Text(vm.t("Nhãn bổ trợ im lặng", "Silent subtitle label"))
                            .font(.system(size: 10.5, weight: .medium))
                            .foregroundColor(secCol)
                    }
                }
                .padding(.vertical, 14)

                // Top-left active badge
                VStack {
                    HStack {
                        if isSelectedForProject {
                            Text(vm.t("ĐANG CHỌN", "ACTIVE"))
                                .font(.system(size: 9, weight: .black, design: .monospaced))
                                .foregroundColor(.black)
                                .padding(.horizontal, 7)
                                .padding(.vertical, 3)
                                .background(Capsule().fill(Color.white))
                        } else if !pack.builtin {
                            Text(vm.t("TỰ HỌC", "CUSTOM"))
                                .font(.system(size: 9, weight: .bold, design: .monospaced))
                                .foregroundColor(.white.opacity(0.85))
                                .padding(.horizontal, 7)
                                .padding(.vertical, 3)
                                .background(Capsule().fill(Color.white.opacity(0.16)))
                        }
                        Spacer()
                        // Color swatches
                        HStack(spacing: 3) {
                            Circle().fill(primCol).frame(width: 8, height: 8)
                            Circle().fill(accCol).frame(width: 8, height: 8)
                        }
                        .padding(4)
                        .background(Capsule().fill(Color.black.opacity(0.45)))
                    }
                    Spacer()
                }
                .padding(7)
            }
            .frame(height: 92)

            // Title & Description
            VStack(alignment: .leading, spacing: 3) {
                Text(pack.name)
                    .font(.system(size: 13.5, weight: .bold))
                    .foregroundColor(.white)
                    .lineLimit(1)
                Text(pack.subtitle)
                    .font(.system(size: 11))
                    .foregroundColor(.white.opacity(0.60))
                    .lineLimit(2)
                    .frame(height: 30, alignment: .topLeading)
            }

            // Mode + Transition Pills
            HStack(spacing: 5) {
                ForEach(pack.target_modes, id: \.self) { m in
                    Text(modeDisplayName(m))
                        .font(.system(size: 9.5, weight: .bold))
                        .foregroundColor(.white.opacity(0.85))
                        .padding(.horizontal, 7)
                        .padding(.vertical, 3)
                        .background(Capsule().fill(Color.white.opacity(0.10)))
                }
                Spacer()
                if let firstTr = pack.transitions.chapter.first {
                    Text(firstTr)
                        .font(.system(size: 9.5, weight: .medium, design: .monospaced))
                        .foregroundColor(.white.opacity(0.55))
                }
            }

            // Action Row
            HStack(spacing: 8) {
                Button {
                    vm.selectedThemePackId = isSelectedForProject ? "auto" : pack.id
                    inspectedPackId = pack.id
                } label: {
                    Text(isSelectedForProject ? vm.t("Đang dùng (Bấm để về Tự động)", "Active (Click for Auto)") : vm.t("Chọn bộ này", "Select Pack"))
                        .font(.system(size: 11, weight: .bold))
                        .foregroundColor(isSelectedForProject ? .black : .white)
                        .frame(maxWidth: .infinity)
                        .padding(.vertical, 6)
                        .background(
                            RoundedRectangle(cornerRadius: 8)
                                .fill(isSelectedForProject ? Color.white : Color.white.opacity(0.10))
                        )
                }
                .buttonStyle(.plain)

                if !pack.builtin {
                    Button {
                        if vm.selectedThemePackId == pack.id { vm.selectedThemePackId = "auto" }
                        store.deletePack(pack)
                    } label: {
                        Image(systemName: "trash")
                            .font(.system(size: 11, weight: .semibold))
                            .foregroundColor(.white.opacity(0.65))
                            .padding(6.5)
                            .background(RoundedRectangle(cornerRadius: 8).fill(Color.white.opacity(0.08)))
                    }
                    .buttonStyle(.plain)
                    .help(vm.t("Xóa bộ chủ đề này", "Delete this theme pack"))
                }
            }
        }
        .padding(11)
        .background(
            RoundedRectangle(cornerRadius: 13, style: .continuous)
                .fill(Color(red: 0.125, green: 0.13, blue: 0.145))
        )
        .overlay(
            RoundedRectangle(cornerRadius: 13, style: .continuous)
                .strokeBorder(
                    isSelectedForProject ? Color.white : (isInspected ? Color.white.opacity(0.45) : Color.white.opacity(0.14)),
                    lineWidth: isSelectedForProject ? 1.5 : 0.9
                )
        )
        .contentShape(Rectangle())
        .onTapGesture {
            inspectedPackId = pack.id
            isEditingName = false
        }
    }

    // MARK: - Right Detail Inspector (7-Tier Text + Sound + Transitions + Keywords)
    private func packDetailInspector(_ pack: ThemePackItem) -> some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 12) {
                // Header + Rename
                HStack(spacing: 8) {
                    if isEditingName {
                        TextField(vm.t("Tên bộ chủ đề", "Theme Pack name"), text: $renameDraft)
                            .textFieldStyle(.plain)
                            .font(.system(size: 13.5, weight: .bold))
                            .padding(.horizontal, 8)
                            .padding(.vertical, 5)
                            .background(RoundedRectangle(cornerRadius: 7).fill(Color.white.opacity(0.10)))
                        Button(vm.t("Lưu", "Save")) {
                            store.updatePackName(pack, newName: renameDraft)
                            isEditingName = false
                        }
                        .buttonStyle(.plain)
                        .font(.system(size: 11, weight: .bold))
                        .foregroundColor(.black)
                        .padding(.horizontal, 10)
                        .padding(.vertical, 5)
                        .background(Capsule().fill(Color.white))
                    } else {
                        Text(pack.name)
                            .font(.system(size: 14.5, weight: .bold))
                            .foregroundColor(.white)
                        Spacer()
                        Button {
                            renameDraft = pack.name
                            isEditingName = true
                        } label: {
                            Image(systemName: "pencil")
                                .font(.system(size: 11, weight: .semibold))
                                .foregroundColor(.white.opacity(0.75))
                                .padding(6)
                                .background(Circle().fill(Color.white.opacity(0.10)))
                        }
                        .buttonStyle(.plain)
                        .help(vm.t("Đổi tên bộ chủ đề", "Rename theme pack"))
                    }
                }

                if !pack.copywriting_vibe.isEmpty {
                    Text(pack.copywriting_vibe)
                        .font(.system(size: 11))
                        .foregroundColor(.white.opacity(0.68))
                        .fixedSize(horizontal: false, vertical: true)
                }

                Divider().background(Color.white.opacity(0.14))

                // 7-Tier Text + Sound Breakdown
                Text(vm.t("CÁC TẦNG TEXT & ÂM THANH ĐỒNG BỘ", "TEXT ROLES & SYNCED AUDIO"))
                    .font(.system(size: 10, weight: .bold, design: .monospaced))
                    .foregroundColor(.white.opacity(0.55))

                let roleOrder: [(String, String)] = [
                    ("hook_title", vm.t("1. Tiêu đề chính (Hook)", "1. Main Headline (Hook)")),
                    ("chapter_title", vm.t("2. Chuyển chương", "2. Chapter Title")),
                    ("spec_callout", vm.t("3. Thông số / Tính năng", "3. Spec / Feature Callout")),
                    ("price_highlight", vm.t("4. Giá bán / Con số", "4. Price / Metric Highlight")),
                    ("lower_third", vm.t("5. Chữ phụ / Nhãn test", "5. Lower Third / Label")),
                    ("emphasis_caption", vm.t("6. Nhận xét cảm xúc", "6. Emphasis Caption")),
                    ("cta_badge", vm.t("7. Chốt / CTA", "7. Closing / CTA Badge")),
                ]

                VStack(spacing: 6) {
                    ForEach(roleOrder, id: \.0) { rkey, rlabel in
                        if let spec = pack.text_roles[rkey] {
                            let swCol = colorFromHex(spec.text_color ?? "#FFFFFF")
                            let fontOrAsset = (spec.render_mode == "asset_or_native" && !(spec.asset_name ?? "").isEmpty)
                                ? (spec.asset_name ?? "")
                                : (spec.font_name ?? "Oswald-Bold")
                            let silentLbl = vm.t("Im lặng", "Silent")
                            let isSilent = (spec.sfx_type == nil || spec.sfx_type?.isEmpty == true)
                            let sfxLabel = isSilent ? silentLbl : (spec.sfx_type ?? "")
                            VStack(alignment: .leading, spacing: 3) {
                                HStack {
                                    Circle().fill(swCol).frame(width: 7, height: 7)
                                    Text(rlabel)
                                        .font(.system(size: 11, weight: .bold))
                                        .foregroundColor(.white)
                                    Spacer()
                                    Text(sfxLabel)
                                        .font(.system(size: 9.5, weight: .semibold, design: .monospaced))
                                        .foregroundColor(isSilent ? .white.opacity(0.42) : .white.opacity(0.85))
                                        .padding(.horizontal, 6)
                                        .padding(.vertical, 2)
                                        .background(Capsule().fill(Color.white.opacity(isSilent ? 0.05 : 0.12)))
                                }
                                Text("\(fontOrAsset) · \(spec.anim_in ?? "fade_smooth") · Y=\(String(format: "%+.2f", spec.y_land ?? 0))")
                                    .font(.system(size: 10, design: .monospaced))
                                    .foregroundColor(.white.opacity(0.58))
                                    .lineLimit(1)
                            }
                            .padding(.horizontal, 9)
                            .padding(.vertical, 6.5)
                            .background(RoundedRectangle(cornerRadius: 8).fill(Color.white.opacity(0.05)))
                        }
                    }
                }

                Divider().background(Color.white.opacity(0.14))

                // Transitions & Sound Profile
                VStack(alignment: .leading, spacing: 5) {
                    Text("CHUYỂN CẢNH & NHỊP ÂM THANH")
                        .font(.system(size: 10, weight: .bold, design: .monospaced))
                        .foregroundColor(.white.opacity(0.55))
                    Text("Chuyển chương: \(pack.transitions.chapter.joined(separator: ", "))")
                        .font(.system(size: 11))
                        .foregroundColor(.white.opacity(0.82))
                    Text("B-Roll: \(pack.transitions.broll.joined(separator: ", ")) · Cooldown SFX: \(pack.sound_profile.sfx_cooldown_ms)ms")
                        .font(.system(size: 11))
                        .foregroundColor(.white.opacity(0.62))
                }

                if !pack.topic_keywords.isEmpty {
                    Divider().background(Color.white.opacity(0.14))
                    VStack(alignment: .leading, spacing: 5) {
                        Text("TỪ KHÓA TỰ ĐỘNG KHỚP FILE SUB (SRT)")
                            .font(.system(size: 10, weight: .bold, design: .monospaced))
                            .foregroundColor(.white.opacity(0.55))
                        Text(pack.topic_keywords.prefix(14).joined(separator: " · "))
                            .font(.system(size: 10.5))
                            .foregroundColor(.white.opacity(0.65))
                            .fixedSize(horizontal: false, vertical: true)
                    }
                }
            }
            .padding(14)
        }
        .liquidGlass(cornerRadius: 16, highlight: 0.18)
    }

    private func modeDisplayName(_ key: String) -> String {
        switch key.lowercased() {
        case "review": return "Review"
        case "recap": return "Recap"
        case "vlog": return "Vlog"
        case "food_silent": return "Ẩm thực"
        default: return key.capitalized
        }
    }
}
