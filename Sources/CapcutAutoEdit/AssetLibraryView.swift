import AppKit
import ImageIO
import SwiftUI

/// Lightweight static thumbnail cache so idle GIF cards consume 0% GPU/CPU until hovered!
private final class StaticThumbCache {
    static let shared = StaticThumbCache()
    private let cache = NSCache<NSString, NSImage>()

    func staticFirstFrame(for path: String) -> NSImage? {
        let key = path as NSString
        if let hit = cache.object(forKey: key) {
            return hit
        }
        let url = URL(fileURLWithPath: path)
        if let src = CGImageSourceCreateWithURL(url as CFURL, nil) {
            let count = CGImageSourceGetCount(src)
            // Pick midpoint frame (peak of animation!) instead of frame 0 which is often blank before fade/zoom-in!
            let pickIdx = count > 1 ? (count / 2) : 0
            if let cg = CGImageSourceCreateImageAtIndex(src, pickIdx, nil) {
                let img = NSImage(cgImage: cg, size: NSSize(width: cg.width, height: cg.height))
                cache.setObject(img, forKey: key)
                return img
            }
        }
        if let img = NSImage(contentsOfFile: path) {
            cache.setObject(img, forKey: key)
            return img
        }
        return nil
    }
}

/// Pure-Swift GIF/WebP/PNG preview using CGImageSource:
/// - Idle (`isAnimating == false`): renders cached static first frame (0% GPU/CPU).
/// - Hovered (`isAnimating == true`): smoothly plays all decoded frames at exact GIF frame delay across EVERY filter tab!
struct AnimatedAssetImageView: View {
    let filePath: String
    let isAnimating: Bool

    @State private var frames: [NSImage] = []
    @State private var frameDelay: Double = 0.08
    @State private var frameIndex: Int = 0
    @State private var animTask: Task<Void, Never>? = nil

    var body: some View {
        Group {
            if isAnimating && !frames.isEmpty {
                Image(nsImage: frames[frameIndex % frames.count])
                    .resizable()
                    .aspectRatio(contentMode: .fit)
            } else if let staticImg = StaticThumbCache.shared.staticFirstFrame(for: filePath) {
                Image(nsImage: staticImg)
                    .resizable()
                    .aspectRatio(contentMode: .fit)
            } else {
                Color.clear
            }
        }
        .allowsHitTesting(false)
        .onChange(of: isAnimating) { active in
            if active {
                startAnimation()
            } else {
                stopAnimation()
            }
        }
        .onDisappear {
            stopAnimation()
        }
    }

    private func startAnimation() {
        stopAnimation()
        let path = filePath
        animTask = Task.detached(priority: .userInitiated) {
            let url = URL(fileURLWithPath: path)
            guard let src = CGImageSourceCreateWithURL(url as CFURL, nil) else { return }
            let count = CGImageSourceGetCount(src)
            guard count > 1 else { return }

            var decoded: [NSImage] = []
            decoded.reserveCapacity(min(count, 60))
            var firstDelay = 0.08
            for i in 0..<min(count, 60) {
                if Task.isCancelled { return }
                if let cg = CGImageSourceCreateImageAtIndex(src, i, nil) {
                    decoded.append(NSImage(cgImage: cg, size: NSSize(width: cg.width, height: cg.height)))
                    if i == 0,
                       let props = CGImageSourceCopyPropertiesAtIndex(src, 0, nil) as? [CFString: Any],
                       let gifDict = props[kCGImagePropertyGIFDictionary] as? [CFString: Any] {
                        let d = (gifDict[kCGImagePropertyGIFUnclampedDelayTime] as? Double)
                            ?? (gifDict[kCGImagePropertyGIFDelayTime] as? Double)
                            ?? 0.08
                        if d >= 0.02 { firstDelay = min(0.25, d) }
                    }
                }
            }
            guard !decoded.isEmpty, !Task.isCancelled else { return }
            let finalFrames = decoded
            let finalDelay = firstDelay
            await MainActor.run {
                frames = finalFrames
                frameDelay = finalDelay
                frameIndex = 0
            }
            let delayNs = UInt64(max(0.03, firstDelay) * 1_000_000_000)
            while !Task.isCancelled {
                try? await Task.sleep(nanoseconds: delayNs)
                if Task.isCancelled { break }
                await MainActor.run {
                    if !frames.isEmpty {
                        frameIndex = (frameIndex + 1) % frames.count
                    }
                }
            }
        }
    }

    private func stopAnimation() {
        animTask?.cancel()
        animTask = nil
        frames = []
        frameIndex = 0
    }
}

struct AssetLibraryView: View {
    @ObservedObject var vm: AppViewModel
    @ObservedObject var store: AssetLibraryStore
    var styleAccent: Color

    @State private var selectedKind: AssetFilterKind = .all
    @State private var filterMode: String = "all"
    @State private var searchText: String = ""
    @State private var showCloudTagSheet: Bool = false
    @State private var cloudTagInputJSON: String = ""

    private let modeOptions: [(id: String, label: String, color: Color)] = [
        ("review", "Review", Color(red: 0.25, green: 0.78, blue: 0.98)),
        ("recap", "Recap", Color(red: 0.68, green: 0.50, blue: 1.00)),
        ("vlog", "Vlog", Color(red: 0.22, green: 0.85, blue: 0.60)),
        ("food_silent", "Ẩm thực", Color(red: 1.00, green: 0.68, blue: 0.26)),
    ]

    private var filteredItems: [LibraryAssetItem] {
        store.items.filter { item in
            if selectedKind != .all && item.kind != selectedKind.rawValue {
                return false
            }
            if filterMode != "all" && !item.modes.contains(filterMode) {
                return false
            }
            if !searchText.trimmingCharacters(in: .whitespaces).isEmpty {
                let q = searchText.lowercased()
                return item.name.lowercased().contains(q)
                    || item.summary.lowercased().contains(q)
                    || item.sourceProject.lowercased().contains(q)
            }
            return true
        }
    }

    var body: some View {
        VStack(spacing: 10) {
            importHeaderCard
            filterBarCard
            assetsGridSection
        }
        .onAppear {
            store.refreshAll()
        }
        .onDisappear {
            store.stopSFX()
        }
        .sheet(isPresented: $showCloudTagSheet) {
            cloudTagSheetView
        }
    }

    // MARK: - AI Cloud Tagging JSON Paste Sheet

    private var cloudTagSheetView: some View {
        VStack(alignment: .leading, spacing: 12) {
            HStack {
                Image(systemName: "sparkles")
                    .foregroundColor(styleAccent)
                Text("Dán JSON Phân Tích & Gắn Tag từ AI Cloud")
                    .font(.system(size: 14, weight: .bold, design: .rounded))
                    .foregroundColor(.white)
                Spacer()
                Button("Đóng") { showCloudTagSheet = false }
                    .buttonStyle(.bordered)
                    .controlSize(.small)
            }

            Text("1. Bấm 'Copy Prompt Gắn Tag' → gửi cho AI Cloud (đính kèm ảnh Text Styles nếu có).\n2. Dán đoạn JSON kết quả vào ô dưới đây để tự động gán chuyên mục, vai trò & tag chuyên sâu.")
                .font(.system(size: 11.5))
                .foregroundColor(.white.opacity(0.7))

            TextEditor(text: $cloudTagInputJSON)
                .font(.system(size: 11.5, design: .monospaced))
                .frame(minHeight: 240)
                .padding(6)
                .background(RoundedRectangle(cornerRadius: 10).fill(Color.black.opacity(0.35)))
                .overlay(RoundedRectangle(cornerRadius: 10).strokeBorder(Color.white.opacity(0.15), lineWidth: 0.8))

            HStack {
                Button {
                    if let clip = NSPasteboard.general.string(forType: .string) {
                        cloudTagInputJSON = clip
                    }
                } label: {
                    Label("Dán từ Clipboard", systemImage: "doc.on.clipboard")
                        .font(.system(size: 11.5, weight: .medium))
                }
                .buttonStyle(.bordered)

                Spacer()

                Button {
                    if store.applyCloudTaggingJSON(cloudTagInputJSON) {
                        cloudTagInputJSON = ""
                        showCloudTagSheet = false
                    }
                } label: {
                    Label("Áp dụng Tag AI Cloud", systemImage: "checkmark.seal.fill")
                        .font(.system(size: 12, weight: .bold, design: .rounded))
                }
                .buttonStyle(.borderedProminent)
                .tint(styleAccent)
                .disabled(cloudTagInputJSON.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
            }
        }
        .padding(16)
        .frame(width: 560, height: 420)
        .preferredColorScheme(.dark)
    }

    // MARK: - Top CapCut Project Importer Card

    private var importHeaderCard: some View {
        VStack(alignment: .leading, spacing: 8) {
            HStack(spacing: 10) {
                HStack(spacing: 7) {
                    Image(systemName: "wand.and.stars")
                        .font(.system(size: 13, weight: .bold))
                        .foregroundColor(styleAccent)
                    Text("Trích xuất từ dự án CapCut mẫu")
                        .font(.system(size: 13, weight: .bold, design: .rounded))
                        .foregroundColor(.white)
                }

                Spacer()

                if !store.items.isEmpty {
                    Button {
                        store.copyCloudTaggingPrompt()
                    } label: {
                        Label("Copy Prompt Gắn Tag (AI Cloud)", systemImage: "brain")
                            .font(.system(size: 11, weight: .bold, design: .rounded))
                    }
                    .buttonStyle(.borderedProminent)
                    .tint(Color(red: 0.56, green: 0.38, blue: 0.96))
                    .controlSize(.small)
                    .help("Copy toàn bộ danh sách Text/Effect/Sound gửi AI Cloud phân tích & gắn tag chuyên sâu")

                    Button {
                        showCloudTagSheet = true
                    } label: {
                        Label("Dán Tag AI", systemImage: "arrow.down.doc.fill")
                            .font(.system(size: 11, weight: .semibold, design: .rounded))
                    }
                    .buttonStyle(.bordered)
                    .controlSize(.small)
                    .help("Dán JSON kết quả gắn tag từ AI Cloud")
                }

                if !store.textSheets.isEmpty {
                    Button {
                        store.openTextStylesSheet(forMode: vm.selectedMode.rawValue)
                    } label: {
                        Label("Ảnh Text Styles", systemImage: "photo.on.rectangle.angled")
                            .font(.system(size: 11, weight: .semibold, design: .rounded))
                    }
                    .buttonStyle(.bordered)
                    .controlSize(.small)
                    .tint(styleAccent)
                    .help("Mở ảnh tổng hợp các mẫu chữ đã bật để gửi kèm cho AI Cloud chọn vai trò")
                }
            }

            HStack(spacing: 8) {
                Picker("", selection: $store.selectedProjectPath) {
                    if store.localProjects.isEmpty {
                        Text("Chưa tìm thấy dự án CapCut...").tag("")
                    }
                    ForEach(store.localProjects) { proj in
                        Text(proj.name).tag(proj.path)
                    }
                }
                .labelsHidden()
                .frame(minWidth: 240, maxWidth: 380)

                Button {
                    Task { await store.refreshLocalProjects() }
                } label: {
                    Image(systemName: "arrow.clockwise")
                        .font(.system(size: 11, weight: .semibold))
                }
                .buttonStyle(.bordered)
                .controlSize(.small)
                .help("Làm mới danh sách dự án CapCut")

                Button {
                    store.browseAndExtractProject()
                } label: {
                    Label("Chọn thư mục...", systemImage: "folder")
                        .font(.system(size: 11, weight: .medium))
                }
                .buttonStyle(.bordered)
                .controlSize(.small)

                Button {
                    store.extractSelectedProject()
                } label: {
                    HStack(spacing: 6) {
                        if store.isExtracting {
                            ProgressView().controlSize(.small)
                        } else {
                            Image(systemName: "tray.and.arrow.down.fill")
                                .font(.system(size: 11))
                        }
                        Text(store.isExtracting ? "Đang quét..." : "Trích xuất dự án này")
                            .font(.system(size: 11.5, weight: .bold, design: .rounded))
                    }
                }
                .buttonStyle(.borderedProminent)
                .tint(styleAccent)
                .controlSize(.small)
                .disabled(store.selectedProjectPath.isEmpty || store.isExtracting)

                Button {
                    store.extractAllProjects()
                } label: {
                    Label("Quét toàn bộ dự án", systemImage: "square.stack.3d.down.right")
                        .font(.system(size: 11, weight: .semibold, design: .rounded))
                }
                .buttonStyle(.bordered)
                .controlSize(.small)
                .disabled(store.localProjects.isEmpty || store.isExtracting)
                .help("Quét 1 lần toàn bộ dự án CapCut trên máy & tự lọc trùng lặp (khuyên dùng lần đầu)")

                if !store.items.isEmpty {
                    Button {
                        store.clearLibraryAndRescanAll()
                    } label: {
                        Label("Quét lại sạch", systemImage: "arrow.triangle.2.circlepath")
                            .font(.system(size: 11, weight: .medium))
                    }
                    .buttonStyle(.bordered)
                    .controlSize(.small)
                    .disabled(store.isExtracting)
                    .help("Xóa danh sách cũ và quét lại toàn bộ với bản xem động CapCut + lọc trùng mới nhất")
                }

                Spacer()
            }

            if let msg = store.statusMessage {
                HStack(spacing: 6) {
                    Image(systemName: store.statusIsError ? "exclamationmark.triangle.fill" : "checkmark.circle.fill")
                        .font(.system(size: 11))
                        .foregroundColor(store.statusIsError ? .orange : .green)
                    Text(msg)
                        .font(.system(size: 11, weight: .medium))
                        .foregroundColor(.white.opacity(0.85))
                        .lineLimit(2)
                }
            }
        }
        .padding(12)
        .liquidGlass(cornerRadius: 16, highlight: 0.22)
    }

    // MARK: - Category & Mode Filter Bar

    private var filterBarCard: some View {
        HStack(spacing: 8) {
            // Kind Pills
            HStack(spacing: 4) {
                ForEach(AssetFilterKind.allCases) { kind in
                    let count = kind == .all ? store.items.count : store.items.filter { $0.kind == kind.rawValue }.count
                    let isSel = (selectedKind == kind)
                    Button {
                        selectedKind = kind
                    } label: {
                        HStack(spacing: 4) {
                            Image(systemName: kind.icon)
                                .font(.system(size: 10, weight: .semibold))
                            Text("\(kind.label) (\(count))")
                                .font(.system(size: 11, weight: isSel ? .bold : .medium, design: .rounded))
                        }
                        .foregroundColor(isSel ? .white : .white.opacity(0.65))
                        .padding(.horizontal, 9)
                        .padding(.vertical, 5)
                        .background(Capsule().fill(isSel ? styleAccent.opacity(0.32) : Color.white.opacity(0.06)))
                        .overlay(Capsule().strokeBorder(isSel ? styleAccent.opacity(0.75) : Color.clear, lineWidth: 0.8))
                    }
                    .buttonStyle(.plain)
                }
            }

            Spacer()

            // Mode Filter
            Picker("Chuyên mục", selection: $filterMode) {
                Text("Mọi chuyên mục").tag("all")
                ForEach(modeOptions, id: \.id) { m in
                    Text(m.label).tag(m.id)
                }
            }
            .labelsHidden()
            .frame(width: 130)

            // Search
            TextField("Tìm tên hiệu ứng...", text: $searchText)
                .textFieldStyle(.roundedBorder)
                .font(.system(size: 11.5))
                .frame(width: 170)
        }
        .padding(.horizontal, 12)
        .padding(.vertical, 8)
        .liquidGlass(cornerRadius: 14, highlight: 0.18)
    }

    // MARK: - Assets Grid

    private var assetsGridSection: some View {
        Group {
            if filteredItems.isEmpty {
                VStack(spacing: 10) {
                    Spacer()
                    Image(systemName: "sparkles.rectangle.stack")
                        .font(.system(size: 36, weight: .light))
                        .foregroundColor(.white.opacity(0.35))
                    Text(store.items.isEmpty ? "Chưa có Text, Effect hoặc Sound nào được học" : "Không có mục nào khớp bộ lọc")
                        .font(.system(size: 13.5, weight: .semibold, design: .rounded))
                        .foregroundColor(.white.opacity(0.78))
                    Text("Lần đầu dùng app, bạn có thể bấm Quét toàn bộ dự án CapCut (tự lọc trùng lặp), hoặc tạo 1 dự án chứa các Text/Effect/Sound mới rồi chọn trích xuất riêng dự án đó.")
                        .font(.system(size: 11.5))
                        .foregroundColor(.white.opacity(0.55))
                        .multilineTextAlignment(.center)
                        .frame(maxWidth: 480)
                    if store.items.isEmpty && !store.localProjects.isEmpty {
                        Button {
                            store.extractAllProjects()
                        } label: {
                            Label("Quét toàn bộ \(store.localProjects.count) dự án CapCut (Khuyên dùng lần đầu)", systemImage: "wand.and.stars")
                                .font(.system(size: 12, weight: .bold, design: .rounded))
                                .padding(.horizontal, 6)
                                .padding(.vertical, 3)
                        }
                        .buttonStyle(.borderedProminent)
                        .tint(styleAccent)
                        .controlSize(.regular)
                        .disabled(store.isExtracting)
                        .padding(.top, 4)
                    }
                    Spacer()
                }
                .frame(maxWidth: .infinity, maxHeight: .infinity)
                .liquidGlass(cornerRadius: 16, highlight: 0.18)
            } else {
                ScrollView {
                    LazyVGrid(columns: [GridItem(.adaptive(minimum: 270, maximum: 340), spacing: 10)], spacing: 10) {
                        ForEach(filteredItems) { item in
                            AssetLibraryCardView(
                                item: item,
                                store: store,
                                modeOptions: modeOptions
                            )
                        }
                    }
                    .padding(10)
                }
                .liquidGlass(cornerRadius: 16, highlight: 0.18)
            }
        }
    }
}

// MARK: - Hover-to-Play Individual Asset Card

private struct AssetLibraryCardView: View {
    let item: LibraryAssetItem
    @ObservedObject var store: AssetLibraryStore
    let modeOptions: [(id: String, label: String, color: Color)]
    @State private var isHovered: Bool = false

    private var isAnimatedAsset: Bool {
        item.thumbnailPath.hasSuffix(".gif") || item.thumbnailPath.hasSuffix(".webp")
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            // Top Visual Preview (Real CapCut Animated GIF plays smoothly when hovered!)
            if !item.thumbnailPath.isEmpty,
               FileManager.default.fileExists(atPath: item.thumbnailPath) {
                ZStack(alignment: .topTrailing) {
                    AnimatedAssetImageView(filePath: item.thumbnailPath, isAnimating: isHovered)
                        .frame(maxWidth: .infinity)
                        .frame(height: 102)
                        .background(Color.black.opacity(0.55))
                        .clipShape(RoundedRectangle(cornerRadius: 10, style: .continuous))
                        .overlay(
                            RoundedRectangle(cornerRadius: 10, style: .continuous)
                                .strokeBorder(isHovered && isAnimatedAsset ? Color.cyan.opacity(0.85) : Color.white.opacity(0.14), lineWidth: isHovered && isAnimatedAsset ? 1.4 : 0.8)
                        )
                    if isAnimatedAsset {
                        Text(isHovered ? "▶ ĐANG CHẠY" : "HOVER XEM")
                            .font(.system(size: 8.5, weight: .heavy, design: .monospaced))
                            .foregroundColor(.black)
                            .padding(.horizontal, 6)
                            .padding(.vertical, 2)
                            .background(Capsule().fill(isHovered ? Color.green.opacity(0.95) : Color.cyan.opacity(0.88)))
                            .padding(6)
                    }
                }
            } else if item.kind == "sfx" {
                HStack(spacing: 10) {
                    let isPlaying = (store.playingSFXId == item.id)
                    Button {
                        store.togglePlaySFX(item)
                    } label: {
                        HStack(spacing: 6) {
                            Image(systemName: isPlaying ? "stop.fill" : "play.fill")
                                .font(.system(size: 11, weight: .bold))
                            Text(isPlaying ? "Đang phát..." : "Nghe thử")
                                .font(.system(size: 11, weight: .semibold, design: .rounded))
                        }
                        .foregroundColor(.white)
                        .padding(.horizontal, 12)
                        .padding(.vertical, 6)
                        .background(Capsule().fill(isPlaying ? Color.orange.opacity(0.85) : Color.green.opacity(0.75)))
                    }
                    .buttonStyle(.plain)

                    Spacer()
                    Image(systemName: "waveform")
                        .font(.system(size: 18))
                        .foregroundColor(.green.opacity(0.75))
                }
                .padding(10)
                .background(RoundedRectangle(cornerRadius: 10).fill(Color.green.opacity(0.10)))
            } else {
                HStack(spacing: 8) {
                    let isVfx = (item.kind == "video_effect")
                    ZStack {
                        RoundedRectangle(cornerRadius: 8)
                            .fill((isVfx ? Color.purple : Color.cyan).opacity(0.22))
                            .frame(width: 34, height: 34)
                        Image(systemName: isVfx ? "sparkles" : "arrow.left.arrow.right.square")
                            .font(.system(size: 15, weight: .semibold))
                            .foregroundColor(isVfx ? .purple : .cyan)
                    }
                    VStack(alignment: .leading, spacing: 2) {
                        Text(isVfx ? "VIDEO EFFECT" : "TRANSITION")
                            .font(.system(size: 9, weight: .heavy, design: .monospaced))
                            .foregroundColor(isVfx ? .purple : .cyan)
                        Text(item.summary)
                            .font(.system(size: 10.5))
                            .foregroundColor(.white.opacity(0.72))
                            .lineLimit(1)
                    }
                    Spacer()
                }
                .padding(8)
                .background(RoundedRectangle(cornerRadius: 10).fill(Color.white.opacity(0.05)))
            }

            // Title + Enable Switch + Delete
            HStack(spacing: 6) {
                VStack(alignment: .leading, spacing: 2) {
                    Text(item.name)
                        .font(.system(size: 12.5, weight: .bold, design: .rounded))
                        .foregroundColor(item.enabled ? .white : .white.opacity(0.42))
                        .lineLimit(1)
                    Text(item.summary)
                        .font(.system(size: 10, design: .monospaced))
                        .foregroundColor(.white.opacity(0.55))
                        .lineLimit(1)
                }

                Spacer()

                Toggle("", isOn: Binding(
                    get: { item.enabled },
                    set: { _ in store.toggleEnabled(id: item.id) }
                ))
                .labelsHidden()
                .toggleStyle(.switch)
                .controlSize(.mini)
                .help("Bật để đưa vào bộ sưu tập khi AI dựng video")

                Button {
                    store.delete(id: item.id)
                } label: {
                    Image(systemName: "trash")
                        .font(.system(size: 10.5))
                        .foregroundColor(.white.opacity(0.45))
                }
                .buttonStyle(.plain)
                .help("Xóa khỏi thư viện")
            }

            // AI Cloud Deep Role & Semantic Tags (if tagged by AI Cloud)
            if !item.aiRole.isEmpty || !item.aiTags.isEmpty {
                VStack(alignment: .leading, spacing: 4) {
                    HStack(spacing: 4) {
                        if !item.aiRole.isEmpty {
                            Text(item.aiRole)
                                .font(.system(size: 9, weight: .heavy, design: .monospaced))
                                .foregroundColor(.white)
                                .padding(.horizontal, 6)
                                .padding(.vertical, 2)
                                .background(Capsule().fill(Color.purple.opacity(0.55)))
                        }
                        ForEach(item.aiTags.prefix(3), id: \.self) { tag in
                            Text("#\(tag)")
                                .font(.system(size: 9, weight: .medium, design: .rounded))
                                .foregroundColor(.cyan.opacity(0.9))
                                .padding(.horizontal, 5)
                                .padding(.vertical, 2)
                                .background(Capsule().fill(Color.cyan.opacity(0.14)))
                        }
                    }
                    if !item.aiNote.isEmpty {
                        Text(item.aiNote)
                            .font(.system(size: 9.5))
                            .foregroundColor(.white.opacity(0.68))
                            .lineLimit(2)
                    }
                }
            }

            // Multi-Select Mode Pills (1 asset can belong to multiple modes simultaneously!)
            HStack(spacing: 5) {
                ForEach(modeOptions, id: \.id) { m in
                    let active = item.modes.contains(m.id)
                    Button {
                        store.toggleMode(id: item.id, mode: m.id)
                    } label: {
                        Text(m.label)
                            .font(.system(size: 9.5, weight: active ? .bold : .medium, design: .rounded))
                            .foregroundColor(active ? .white : .white.opacity(0.42))
                            .padding(.horizontal, 7)
                            .padding(.vertical, 3)
                            .background(
                                Capsule().fill(active ? m.color.opacity(0.32) : Color.white.opacity(0.05))
                            )
                            .overlay(
                                Capsule().strokeBorder(active ? m.color.opacity(0.75) : Color.white.opacity(0.08), lineWidth: 0.7)
                            )
                    }
                    .buttonStyle(.plain)
                }
                Spacer(minLength: 0)
            }
        }
        .padding(10)
        .background(
            RoundedRectangle(cornerRadius: 14, style: .continuous)
                .fill(Color.white.opacity(item.enabled ? 0.065 : 0.025))
                .overlay(
                    RoundedRectangle(cornerRadius: 14, style: .continuous)
                        .strokeBorder(Color.white.opacity(item.enabled ? 0.16 : 0.06), lineWidth: 0.8)
                )
        )
        .opacity(item.enabled ? 1.0 : 0.65)
        .onHover { hovering in
            isHovered = hovering
        }
    }
}
