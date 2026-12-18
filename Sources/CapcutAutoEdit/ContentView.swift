import AppKit
import SwiftUI
import UniformTypeIdentifiers

// MARK: - Native macOS Liquid Glass Vibrancy Backdrop
struct VisualEffectBackdrop: NSViewRepresentable {
    var material: NSVisualEffectView.Material = .hudWindow
    var blendingMode: NSVisualEffectView.BlendingMode = .behindWindow

    func makeNSView(context: Context) -> NSVisualEffectView {
        let view = NSVisualEffectView()
        view.material = material
        view.blendingMode = blendingMode
        view.state = .active
        view.isEmphasized = true
        return view
    }

    func updateNSView(_ nsView: NSVisualEffectView, context: Context) {
        nsView.material = material
        nsView.blendingMode = blendingMode
    }
}

// MARK: - Crisp Zero-GPU Monochrome Glass Card (High Contrast Black & White, 0% Blur/Shadow GPU)
struct LiquidGlassCard: ViewModifier {
    var cornerRadius: CGFloat = 16
    var highlightOpacity: Double = 0.20

    func body(content: Content) -> some View {
        content
            .background(
                RoundedRectangle(cornerRadius: cornerRadius, style: .continuous)
                    .fill(Color(red: 0.11, green: 0.115, blue: 0.13))
                    .overlay(
                        RoundedRectangle(cornerRadius: cornerRadius, style: .continuous)
                            .fill(
                                LinearGradient(
                                    colors: [Color.white.opacity(0.055), Color.clear],
                                    startPoint: .top,
                                    endPoint: .center
                                )
                            )
                    )
            )
            .overlay(
                RoundedRectangle(cornerRadius: cornerRadius, style: .continuous)
                    .strokeBorder(Color.white.opacity(highlightOpacity), lineWidth: 0.9)
            )
    }
}

// MARK: - Isolated High-Contrast Monochrome Hardware Telemetry Pill
private struct HardwareTelemetryPillView: View {
    @StateObject private var sysMetrics = SystemMetricsMonitor()
    let styleAccent: Color

    var body: some View {
        HStack(spacing: 8) {
            HStack(spacing: 3) {
                Text("CPU")
                    .foregroundColor(.white.opacity(0.55))
                Text("\(sysMetrics.cpuPercent)%")
                    .foregroundColor(sysMetrics.cpuPercent >= 85 ? .orange : .white)
            }
            HStack(spacing: 3) {
                Text("GPU")
                    .foregroundColor(.white.opacity(0.55))
                Text("\(sysMetrics.gpuPercent)%")
                    .foregroundColor(sysMetrics.gpuPercent >= 85 ? .orange : .white)
            }
            HStack(spacing: 3) {
                Text("RAM")
                    .foregroundColor(.white.opacity(0.55))
                Text("\(sysMetrics.ramPercent)%")
                    .foregroundColor(sysMetrics.ramPercent >= 85 ? .orange : .white)
            }
            if let watts = sysMetrics.powerWatts {
                Text("\(watts)W")
                    .foregroundColor(watts >= 60 ? .orange : .white)
            }
        }
        .font(.system(size: 10.5, weight: .bold, design: .monospaced))
        .padding(.horizontal, 10)
        .padding(.vertical, 4.5)
        .background(Capsule().fill(Color(red: 0.13, green: 0.135, blue: 0.155)))
        .overlay(Capsule().strokeBorder(Color.white.opacity(0.20), lineWidth: 0.9))
        .onAppear { sysMetrics.start() }
        .onDisappear { sysMetrics.stop() }
    }
}

extension View {
    func liquidGlass(cornerRadius: CGFloat = 18, highlight: Double = 0.24) -> some View {
        modifier(LiquidGlassCard(cornerRadius: cornerRadius, highlightOpacity: highlight))
    }
}

// MARK: - Main Workspace Tabs
enum WorkspaceTab {
    case setup
    case assetLibrary
    case timelineDraft
}

// MARK: - Main ContentView
struct ContentView: View {
    @ObservedObject var vm: AppViewModel
    @StateObject private var draftStore = DraftTimelineStore()
    @StateObject private var themePackStore = ThemePackStore()
    @State private var activeTab: WorkspaceTab = .setup
    @State private var showConsoleLog: Bool = false
    @State private var showRawJSON: Bool = false
    @State private var showTextInspector: Bool = false
    @State private var isDropTargeted: Bool = false
    @State private var isLearnDropTargeted: Bool = false

    private var styleAccent: Color {
        switch vm.selectedMode {
        case .review:     return Color(red: 0.25, green: 0.78, blue: 0.98)
        case .recap:      return Color(red: 0.68, green: 0.50, blue: 1.00)
        case .vlog:       return Color(red: 0.22, green: 0.85, blue: 0.60)
        case .foodSilent: return Color(red: 1.00, green: 0.68, blue: 0.26)
        }
    }

    var body: some View {
        ZStack {
            // Solid obsidian-black canvas: 0% WindowServer live blur GPU & razor-sharp contrast!
            Color(red: 0.06, green: 0.065, blue: 0.075)
                .ignoresSafeArea()

            VStack(spacing: 10) {
                headerBar
                    .frame(height: 38)
                    .padding(.top, 2)
                    .zIndex(10)

                VStack(spacing: 10) {
                    if vm.isAgentLiveVisible, let live = vm.agentLive {
                        agentLiveControlBar(live)
                            .transition(.opacity.combined(with: .scale(scale: 0.99, anchor: .top)))
                    }

                    if let banner = vm.statusBanner {
                        toastBanner(banner, isError: vm.statusBannerIsError)
                            .transition(.opacity.combined(with: .scale(scale: 0.99, anchor: .top)))
                    }

                    if activeTab == .timelineDraft, vm.sanitizedJSON != nil {
                        DraftTimelineView(vm: vm, store: draftStore, styleAccent: styleAccent)
                            .frame(maxWidth: .infinity, maxHeight: .infinity)
                            .transition(.opacity.combined(with: .scale(scale: 0.99)))
                    } else if activeTab == .assetLibrary {
                        ThemePacksView(vm: vm, store: themePackStore, styleAccent: styleAccent)
                            .frame(maxWidth: .infinity, maxHeight: .infinity)
                            .transition(.opacity.combined(with: .scale(scale: 0.99)))
                    } else {
                        HStack(spacing: 12) {
                            leftSetupColumn
                                .frame(minWidth: 380, maxWidth: .infinity, maxHeight: .infinity)
                            rightDirectorColumn
                                .frame(minWidth: 380, maxWidth: .infinity, maxHeight: .infinity)
                        }
                        .transition(.opacity)
                    }
                }
                .clipped()
            }
            .padding(.horizontal, 14)
            .padding(.bottom, 12)
            .ignoresSafeArea(.container, edges: .top)
        }
        .overlay(
            RoundedRectangle(cornerRadius: 10, style: .continuous)
                .inset(by: 1)
                .strokeBorder(
                    (vm.isAgentLiveVisible && vm.agentLive?.active == true)
                        ? Color(red: 0.06, green: 0.65, blue: 0.91).opacity(0.65)
                        : Color.clear,
                    lineWidth: 2
                )
                .ignoresSafeArea()
                .allowsHitTesting(false)
        )
        .animation(.spring(response: 0.36, dampingFraction: 0.84), value: vm.selectedMode)
        .animation(.spring(response: 0.34, dampingFraction: 0.86), value: vm.isAgentLiveVisible)
        .animation(.spring(response: 0.34, dampingFraction: 0.86), value: showConsoleLog)
        .animation(.spring(response: 0.34, dampingFraction: 0.86), value: vm.statusBanner)
        .animation(.spring(response: 0.34, dampingFraction: 0.86), value: vm.sanitizedJSON != nil)
        .animation(.spring(response: 0.30, dampingFraction: 0.88), value: activeTab)
        .preferredColorScheme(.dark)
        .onAppear {
            vm.refreshStorage()
            vm.refreshDBBackups()
            themePackStore.loadPacks()
            draftStore.onJSONExported = { updatedJSON in
                vm.aiResponseJSON = updatedJSON
            }
        }
        .onChange(of: vm.sanitizedJSON) { newValid in
            if let valid = newValid {
                draftStore.loadIfNeeded(fromJSON: valid, mode: vm.selectedMode.rawValue)
            } else if activeTab == .timelineDraft {
                draftStore.pause()
                activeTab = .setup
            }
        }
    }

    // MARK: - Zero-Token AI Agent Live Control HUD
    @ViewBuilder
    private func agentLiveControlBar(_ live: AgentLiveStatus) -> some View {
        let isDone = (live.stage == "done" || (!live.active && live.qc_passed == true))
        let accent: Color = isDone
            ? Color(red: 0.20, green: 0.83, blue: 0.60)
            : Color(red: 0.22, green: 0.74, blue: 0.97)
        let stages: [(Int, String)] = [
            (1, vm.t("Dữ liệu", "Data")),
            (2, vm.t("Khung hình", "Frames")),
            (3, vm.t("Kịch bản", "Script")),
            (4, vm.t("Xuất CapCut", "Export")),
            (5, "QC"),
        ]

        HStack(spacing: 12) {
            // Left: Live status badge + active operation title + progress rail
            VStack(alignment: .leading, spacing: 5) {
                HStack(spacing: 7) {
                    Circle()
                        .fill(accent)
                        .frame(width: 8, height: 8)
                        .shadow(color: accent.opacity(0.9), radius: 5)
                    Text(isDone ? vm.t("AI AGENT HOÀN TẤT", "AI AGENT COMPLETE") : vm.t("AI AGENT ĐANG ĐIỀU KHIỂN", "AI AGENT ACTIVE"))
                        .font(.system(size: 10.5, weight: .black, design: .rounded))
                        .foregroundColor(accent)
                        .tracking(0.8)
                    if let proj = live.project_name, !proj.isEmpty {
                        Text("· \(proj)")
                            .font(.system(size: 10.5, weight: .semibold))
                            .foregroundColor(.white.opacity(0.70))
                            .lineLimit(1)
                    }
                    Spacer()
                }

                Text(live.title)
                    .font(.system(size: 12.5, weight: .bold))
                    .foregroundColor(.white)
                    .lineLimit(1)

                if !live.detail.isEmpty {
                    Text(live.detail)
                        .font(.system(size: 10.5))
                        .foregroundColor(.white.opacity(0.62))
                        .lineLimit(1)
                }

                // 5-Step Interactive-Look Pipeline Indicator
                HStack(spacing: 5) {
                    ForEach(stages, id: \.0) { idx, label in
                        let passed = live.step_index > idx || (isDone && idx <= 5)
                        let current = !isDone && live.step_index == idx
                        HStack(spacing: 3) {
                            Image(systemName: passed ? "checkmark.circle.fill" : (current ? "bolt.circle.fill" : "circle"))
                                .font(.system(size: 9.5, weight: .bold))
                            Text(label)
                                .font(.system(size: 10, weight: (current || passed) ? .bold : .medium))
                        }
                        .foregroundColor(current ? .black : (passed ? accent : .white.opacity(0.42)))
                        .padding(.horizontal, 7)
                        .padding(.vertical, 3)
                        .background(
                            Capsule().fill(
                                current ? accent : (passed ? accent.opacity(0.16) : Color.white.opacity(0.05))
                            )
                        )
                    }
                }
            }

            // Optional Live Preview Thumbnail (Extracted Frame or HyperFrames Visual QC Composite)
            if let imgPath = live.preview_image, !imgPath.isEmpty,
               let nsImg = NSImage(contentsOfFile: imgPath) {
                Button {
                    NSWorkspace.shared.open(URL(fileURLWithPath: imgPath))
                } label: {
                    Image(nsImage: nsImg)
                        .resizable()
                        .aspectRatio(contentMode: .fill)
                        .frame(width: 96, height: 58)
                        .clipShape(RoundedRectangle(cornerRadius: 8, style: .continuous))
                        .overlay(
                            RoundedRectangle(cornerRadius: 8, style: .continuous)
                                .strokeBorder(accent.opacity(0.65), lineWidth: 1)
                        )
                }
                .buttonStyle(.plain)
                .help(vm.t("Bấm để mở lớn ảnh khung hình AI Agent vừa trích xuất", "Click to open extracted preview frame"))
            }

            Button {
                vm.dismissAgentLiveBanner()
            } label: {
                Image(systemName: "xmark")
                    .font(.system(size: 10, weight: .bold))
                    .foregroundColor(.white.opacity(0.55))
                    .padding(6)
                    .background(Circle().fill(Color.white.opacity(0.08)))
            }
            .buttonStyle(.plain)
            .help(vm.t("Ẩn thanh trạng thái AI Agent", "Dismiss AI Agent status bar"))
        }
        .padding(.horizontal, 13)
        .padding(.vertical, 9)
        .background(
            RoundedRectangle(cornerRadius: 13, style: .continuous)
                .fill(
                    LinearGradient(
                        colors: [accent.opacity(0.18), Color(red: 0.08, green: 0.11, blue: 0.17).opacity(0.95)],
                        startPoint: .leading,
                        endPoint: .trailing
                    )
                )
        )
        .overlay(
            RoundedRectangle(cornerRadius: 13, style: .continuous)
                .strokeBorder(accent.opacity(0.45), lineWidth: 1)
        )
    }

    // MARK: - Ambient Liquid Mesh Glow
    private var ambientLiquidGlow: some View {
        ZStack {
            RadialGradient(
                colors: [styleAccent.opacity(0.16), Color.clear],
                center: .topLeading,
                startRadius: 20,
                endRadius: 520
            )
            RadialGradient(
                colors: [Color.blue.opacity(0.10), Color.clear],
                center: .bottomTrailing,
                startRadius: 30,
                endRadius: 560
            )
        }
    }

    // MARK: - Unified Minimal Header Bar (Aligned flush with macOS traffic lights)
    private var headerBar: some View {
        HStack(spacing: 10) {
            // Exact clearance for macOS window traffic lights on the same horizontal row
            Spacer().frame(width: 66)

            HStack(spacing: 7) {
                Circle()
                    .fill(vm.isRunning ? styleAccent : Color(red: 0.25, green: 0.88, blue: 0.52))
                    .frame(width: 7.5, height: 7.5)
                    .shadow(color: (vm.isRunning ? styleAccent : .green).opacity(0.8), radius: 4)
                Text("CAedit")
                    .font(.system(size: 13.5, weight: .bold, design: .rounded))
                    .foregroundColor(.white)
                    .fixedSize(horizontal: true, vertical: false)
                Text("v2.1.1")
                    .font(.system(size: 10, weight: .bold, design: .monospaced))
                    .foregroundColor(.white.opacity(0.65))
                    .padding(.horizontal, 6)
                    .padding(.vertical, 2)
                    .background(Capsule().fill(Color.white.opacity(0.10)))
                    .fixedSize(horizontal: true, vertical: false)
            }

            Spacer()

            // Center Full-Window Tab Switcher: Crisp Black & White Monochrome
            let hasDraftJSON = (vm.sanitizedJSON != nil)
            HStack(spacing: 4) {
                Button {
                    draftStore.pause()
                    activeTab = .assetLibrary
                } label: {
                    HStack(spacing: 5) {
                        Image(systemName: "square.stack.3d.up.fill")
                            .font(.system(size: 10.5, weight: .bold))
                        Text(vm.t("Bộ Chủ Đề", "Themes"))
                            .font(.system(size: 11.5, weight: .bold, design: .rounded))
                    }
                    .foregroundColor(activeTab == .assetLibrary ? .black : .white.opacity(0.82))
                    .padding(.horizontal, 12)
                    .padding(.vertical, 5)
                    .background(
                        Capsule().fill(activeTab == .assetLibrary ? Color.white : Color.clear)
                    )
                }
                .buttonStyle(.plain)

                Button {
                    draftStore.pause()
                    activeTab = .setup
                } label: {
                    HStack(spacing: 5) {
                        Image(systemName: "slider.horizontal.below.rectangle")
                            .font(.system(size: 10.5, weight: .bold))
                        Text(vm.t("Thiết lập & AI", "Setup & AI"))
                            .font(.system(size: 11.5, weight: .bold, design: .rounded))
                    }
                    .foregroundColor(activeTab == .setup ? .black : .white.opacity(0.82))
                    .padding(.horizontal, 12)
                    .padding(.vertical, 5)
                    .background(
                        Capsule().fill(activeTab == .setup ? Color.white : Color.clear)
                    )
                }
                .buttonStyle(.plain)

                Button {
                    guard let valid = vm.sanitizedJSON else { return }
                    draftStore.loadIfNeeded(fromJSON: valid, mode: vm.selectedMode.rawValue)
                    activeTab = .timelineDraft
                } label: {
                    HStack(spacing: 6) {
                        Circle()
                            .fill(hasDraftJSON ? (activeTab == .timelineDraft ? Color.black : Color.white) : Color.white.opacity(0.28))
                            .frame(width: 6, height: 6)
                        Image(systemName: "timeline.selection")
                            .font(.system(size: 10.5, weight: .bold))
                        Text("Timeline Draft")
                            .font(.system(size: 11.5, weight: .bold, design: .rounded))
                    }
                    .foregroundColor(
                        activeTab == .timelineDraft
                            ? .black
                            : (hasDraftJSON ? .white : .white.opacity(0.36))
                    )
                    .padding(.horizontal, 12)
                    .padding(.vertical, 5)
                    .background(
                        Capsule().fill(
                            activeTab == .timelineDraft
                                ? Color.white
                                : (hasDraftJSON ? Color.white.opacity(0.14) : Color.clear)
                        )
                    )
                    .overlay(
                        Capsule().strokeBorder(
                            hasDraftJSON && activeTab != .timelineDraft ? Color.white.opacity(0.45) : Color.clear,
                            lineWidth: 0.9
                        )
                    )
                }
                .buttonStyle(.plain)
                .disabled(!hasDraftJSON)
                .help(hasDraftJSON ? vm.t("Mở trình xem trước & chỉnh sửa Timeline Draft", "Open Timeline Draft preview & editor") : vm.t("Dán kịch bản JSON từ AI Cloud để mở khóa Timeline Draft", "Paste JSON script from AI to unlock Timeline Draft"))
            }
            .padding(3)
            .background(Capsule().fill(Color(red: 0.13, green: 0.135, blue: 0.155)))
            .overlay(Capsule().strokeBorder(Color.white.opacity(0.20), lineWidth: 0.9))
            .fixedSize(horizontal: true, vertical: false)

            Spacer(minLength: 8)

            // Simple 2-state Language Toggle (EN | VI) - saves last manual selection
            HStack(spacing: 2) {
                ForEach(AppLanguage.allCases) { lang in
                    let active = (vm.appLanguage == lang)
                    Button {
                        vm.appLanguage = lang
                    } label: {
                        Text(lang.shortLabel)
                            .font(.system(size: 10, weight: .bold, design: .rounded))
                            .foregroundColor(active ? .black : .white.opacity(0.65))
                            .padding(.horizontal, 7)
                            .padding(.vertical, 3.5)
                            .background(Capsule().fill(active ? Color.white : Color.clear))
                    }
                    .buttonStyle(.plain)
                }
            }
            .padding(2)
            .background(Capsule().fill(Color(red: 0.13, green: 0.135, blue: 0.155)))
            .overlay(Capsule().strokeBorder(Color.white.opacity(0.20), lineWidth: 0.9))
            .fixedSize(horizontal: true, vertical: false)
            .help(vm.t("Chuyển ngôn ngữ giao diện (Anh / Việt)", "Switch interface language (EN / VI)"))

            // Isolated Hardware Telemetry Pill (zero full-window redraws!)
            HardwareTelemetryPillView(styleAccent: styleAccent)
                .fixedSize(horizontal: true, vertical: false)

            // Storage Pill (High-Contrast Monochrome Capsule)
            HStack(spacing: 5) {
                Image(systemName: "internaldrive")
                    .font(.system(size: 10, weight: .semibold))
                    .foregroundColor(vm.isStorageLow ? .red : .white.opacity(0.75))
                Text(String(format: "%.1f GB", vm.freeSpaceGB))
                    .font(.system(size: 10.5, weight: .bold, design: .monospaced))
                    .foregroundColor(vm.isStorageLow ? .red : .white)
            }
            .padding(.horizontal, 10)
            .padding(.vertical, 4.5)
            .background(Capsule().fill(Color(red: 0.13, green: 0.135, blue: 0.155)))
            .overlay(
                Capsule().strokeBorder(
                    vm.isStorageLow ? Color.red.opacity(0.7) : Color.white.opacity(0.20),
                    lineWidth: 0.9
                )
            )
            .fixedSize(horizontal: true, vertical: false)
        }
    }

    // MARK: - Toast Notification Pill
    private func toastBanner(_ text: String, isError: Bool) -> some View {
        HStack(spacing: 10) {
            Image(systemName: isError ? "exclamationmark.triangle.fill" : "checkmark.circle.fill")
                .font(.system(size: 13))
                .foregroundColor(isError ? .orange : Color(red: 0.30, green: 0.90, blue: 0.56))
            Text(text)
                .font(.system(size: 12.5, weight: .medium))
                .foregroundColor(.white)
            Spacer()
            if !isError && text.contains("CapCut") {
                Button(vm.t("Mở CapCut", "Open CapCut")) {
                    vm.openCapCutApp()
                }
                .buttonStyle(.plain)
                .font(.system(size: 11.5, weight: .semibold))
                .padding(.horizontal, 10)
                .padding(.vertical, 4)
                .background(Capsule().fill(Color.white.opacity(0.16)))
                .foregroundColor(.white)
            }
        }
        .padding(.horizontal, 14)
        .padding(.vertical, 9)
        .liquidGlass(cornerRadius: 12, highlight: isError ? 0.3 : 0.25)
    }

    // MARK: - Left Column: Workspace & Analysis
    private var leftSetupColumn: some View {
        VStack(alignment: .leading, spacing: 10) {
            sectionTitle(vm.t("Nguồn & Phong cách", "Footage & Style"), icon: "folder.badge.gearshape")

            // Drag & Drop Source Folder Glass Card
            Button(action: { vm.browseSourceDirectory() }) {
                HStack(spacing: 12) {
                    ZStack {
                        RoundedRectangle(cornerRadius: 11, style: .continuous)
                            .fill(styleAccent.opacity(0.18))
                            .frame(width: 40, height: 40)
                        Image(systemName: vm.sourceDirectory.isEmpty ? "folder.badge.plus" : "folder.fill")
                            .font(.system(size: 17, weight: .medium))
                            .foregroundColor(styleAccent)
                    }

                    VStack(alignment: .leading, spacing: 2) {
                        HStack(spacing: 6) {
                            Text(vm.sourceDirectory.isEmpty ? vm.t("Chọn hoặc kéo thả thư mục video", "Select or drop footage folder") : vm.sourceFolderName)
                                .font(.system(size: 13.5, weight: .semibold))
                                .foregroundColor(.white)
                                .lineLimit(1)
                                .truncationMode(.middle)
                            if vm.isLoadedFromCache && !vm.isRunning {
                                HStack(spacing: 3) {
                                    Image(systemName: vm.cacheClipCountMismatch ? "exclamationmark.triangle.fill" : "checkmark.circle.fill")
                                        .font(.system(size: 9))
                                    Text(vm.cacheClipCountMismatch ? vm.t("Cần cập nhật", "Outdated") : vm.t("Đã phân tích", "Analyzed"))
                                        .font(.system(size: 9.5, weight: .semibold))
                                }
                                .padding(.horizontal, 6)
                                .padding(.vertical, 2)
                                .background(
                                    Capsule().fill(
                                        vm.cacheClipCountMismatch
                                            ? Color.orange.opacity(0.22)
                                            : Color(red: 0.25, green: 0.88, blue: 0.52).opacity(0.20)
                                    )
                                )
                                .foregroundColor(
                                    vm.cacheClipCountMismatch
                                        ? Color.orange
                                        : Color(red: 0.36, green: 0.94, blue: 0.62)
                                )
                            }
                        }
                        Text(
                            vm.sourceDirectory.isEmpty
                                ? vm.t("Hỗ trợ MP4, MOV, MXF, WAV", "Supports MP4, MOV, MXF, WAV")
                                : (vm.isLoadedFromCache && !vm.cacheBadgeText.isEmpty ? vm.cacheBadgeText : "\(vm.sourceClipCount) \(vm.t("tệp", "files")) · \(vm.sourceDirectory)")
                        )
                        .font(.system(size: 11))
                        .foregroundColor(vm.cacheClipCountMismatch ? .orange.opacity(0.88) : .white.opacity(0.55))
                        .lineLimit(1)
                        .truncationMode(.middle)
                    }

                    Spacer()

                    Text(vm.sourceDirectory.isEmpty ? vm.t("Chọn", "Browse") : vm.t("Đổi", "Change"))
                        .font(.system(size: 11.5, weight: .semibold))
                        .foregroundColor(.white.opacity(0.85))
                        .padding(.horizontal, 11)
                        .padding(.vertical, 5)
                        .background(Capsule().fill(Color.white.opacity(0.12)))
                }
                .padding(12)
                .background(
                    RoundedRectangle(cornerRadius: 14, style: .continuous)
                        .fill(isDropTargeted ? styleAccent.opacity(0.16) : Color.white.opacity(0.05))
                )
                .overlay(
                    RoundedRectangle(cornerRadius: 14, style: .continuous)
                        .strokeBorder(
                            isDropTargeted ? styleAccent.opacity(0.8) : Color.white.opacity(0.12),
                            style: StrokeStyle(lineWidth: isDropTargeted ? 1.5 : 0.8, dash: vm.sourceDirectory.isEmpty ? [5, 4] : [])
                        )
                )
            }
            .buttonStyle(.plain)
            .onDrop(of: [.fileURL], isTargeted: $isDropTargeted) { providers in
                handleDrop(providers: providers) { urls in
                    if let first = urls.first { vm.setSourceDirectory(first) }
                }
            }

            // Style Pill Bar + Unified Smart Learn Button
            HStack(spacing: 8) {
                HStack(spacing: 3) {
                    ForEach(DirectorMode.allCases) { mode in
                        let selected = vm.selectedMode == mode
                        Button(action: { vm.selectedMode = mode }) {
                            Text(shortLabel(for: mode))
                                .font(.system(size: 11.5, weight: selected ? .semibold : .medium))
                                .foregroundColor(selected ? .white : .white.opacity(0.62))
                                .frame(maxWidth: .infinity)
                                .padding(.vertical, 7)
                                .background(
                                    Group {
                                        if selected {
                                            Capsule()
                                                .fill(styleAccent.opacity(0.28))
                                                .overlay(Capsule().strokeBorder(styleAccent.opacity(0.55), lineWidth: 0.8))
                                        }
                                    }
                                )
                        }
                        .buttonStyle(.plain)
                    }
                }
                .padding(3)
                .background(Capsule().fill(Color.black.opacity(0.26)))
                .overlay(Capsule().strokeBorder(Color.white.opacity(0.10), lineWidth: 0.8))

                // Single Intelligent Learn Button (Supports CapCut Drafts, Edited EROS Drafts, and .mp4/.mov Videos)
                Button(action: { vm.learnStyleFromCapCutProjects() }) {
                    HStack(spacing: 4) {
                        Image(systemName: vm.hasLearnedTextDNAForSelectedMode ? "sparkles" : "wand.and.stars")
                            .font(.system(size: 11, weight: .semibold))
                        Text("Learn")
                            .font(.system(size: 11.5, weight: .semibold))
                    }
                    .padding(.horizontal, 12)
                    .padding(.vertical, 8)
                    .background(
                        Capsule().fill(
                            isLearnDropTargeted
                                ? styleAccent.opacity(0.35)
                                : (vm.hasLearnedTextDNAForSelectedMode ? styleAccent.opacity(0.18) : Color.white.opacity(0.08))
                        )
                    )
                    .foregroundColor(vm.hasLearnedTextDNAForSelectedMode ? styleAccent : .white.opacity(0.9))
                    .overlay(
                        Capsule().strokeBorder(
                            (vm.hasLearnedTextDNAForSelectedMode || isLearnDropTargeted) ? styleAccent.opacity(0.55) : Color.white.opacity(0.15),
                            lineWidth: 0.8
                        )
                    )
                }
                .buttonStyle(.plain)
                .disabled(vm.isRunning)
                .help(vm.t("Chọn hoặc kéo thả dự án CapCut mẫu, dự án EROS đã sửa tay, hoặc video .mp4 mẫu để tự học", "Select or drop a reference CapCut draft or .mp4 video to learn style"))
                .onDrop(of: [.fileURL], isTargeted: $isLearnDropTargeted) { providers in
                    handleDrop(providers: providers) { urls in
                        vm.learnFromURLs(urls)
                    }
                }
            }

            // Theme Pack Selector Bar (AI Chat: Auto-matches SRT/Mood or manual pick; AI Agent: Full Agent autonomy unless user explicitly locks a pack!)
            if vm.selectedMode != .foodSilent {
                let isAgentMode = (vm.directorTarget == .aiAgent)
                let resolved = themePackStore.resolvePack(
                    selectedId: vm.selectedThemePackId,
                    mode: vm.selectedMode,
                    contextJSON: vm.lastContextJSON
                )
                HStack(spacing: 8) {
                    Image(systemName: "square.stack.3d.up.fill")
                        .font(.system(size: 11, weight: .semibold))
                        .foregroundColor(.white.opacity(0.75))

                    Menu {
                        Button {
                            vm.selectedThemePackId = "auto"
                        } label: {
                            Label(
                                isAgentMode ? vm.t("Để AI Agent tự đề xuất", "Let AI Agent auto-select") : vm.t("Tự động theo Sub & Mood", "Auto by Sub & Mood"),
                                systemImage: vm.selectedThemePackId == "auto" ? "checkmark" : "sparkles"
                            )
                        }
                        Divider()
                        ForEach(themePackStore.packs) { pack in
                            Button {
                                vm.selectedThemePackId = pack.id
                            } label: {
                                if vm.selectedThemePackId == pack.id {
                                    Label(pack.name, systemImage: "checkmark")
                                } else {
                                    Text(pack.name)
                                }
                            }
                        }
                    } label: {
                        HStack(spacing: 6) {
                            let autoTitle = isAgentMode
                                ? vm.t("Bộ Chủ Đề: Để AI Agent tự đề xuất", "Theme Pack: AI Agent Auto")
                                : vm.t("Bộ Chủ Đề: Tự động (theo Sub)", "Theme Pack: Auto (by Sub)")
                            Text(vm.selectedThemePackId == "auto" ? autoTitle : "\(vm.t("Bộ Chủ Đề", "Theme Pack")): \(resolved.pack?.name ?? vm.selectedThemePackId)")
                                .font(.system(size: 11.5, weight: .semibold))
                                .foregroundColor(.white)
                                .lineLimit(1)
                            Image(systemName: "chevron.up.chevron.down")
                                .font(.system(size: 9.5, weight: .bold))
                                .foregroundColor(.white.opacity(0.55))
                        }
                    }
                    .menuStyle(.borderlessButton)
                    .fixedSize(horizontal: false, vertical: true)

                    Spacer()

                    if !isAgentMode, vm.selectedThemePackId == "auto", let p = resolved.pack {
                        Text("→ \(p.name)")
                            .font(.system(size: 10.5, weight: .medium))
                            .foregroundColor(.white.opacity(0.58))
                            .lineLimit(1)
                    }

                    Button {
                        draftStore.pause()
                        activeTab = .assetLibrary
                    } label: {
                        Text(vm.t("Quản lý", "Manage"))
                            .font(.system(size: 10.5, weight: .bold))
                            .foregroundColor(.black)
                            .padding(.horizontal, 9)
                            .padding(.vertical, 4)
                            .background(Capsule().fill(Color.white))
                    }
                    .buttonStyle(.plain)
                }
                .padding(.horizontal, 11)
                .padding(.vertical, 7.5)
                .background(RoundedRectangle(cornerRadius: 11, style: .continuous).fill(Color.white.opacity(0.06)))
                .overlay(RoundedRectangle(cornerRadius: 11, style: .continuous).strokeBorder(Color.white.opacity(0.14), lineWidth: 0.8))
            }

            // Auto-Gain (-16 LUFS) Simple ON / OFF Bar right below Theme Pack
            HStack(spacing: 8) {
                Image(systemName: "waveform.circle.fill")
                    .font(.system(size: 12, weight: .semibold))
                    .foregroundColor(vm.autoGainEnabled ? styleAccent : .white.opacity(0.45))
                Text(vm.t("Tự động cân âm (-16 LUFS)", "Auto-Gain (-16 LUFS)"))
                    .font(.system(size: 11.5, weight: .semibold))
                    .foregroundColor(.white.opacity(0.88))
                    .lineLimit(1)
                Spacer()
                HStack(spacing: 2) {
                    Button {
                        vm.autoGainEnabled = true
                    } label: {
                        Text(vm.t("Bật", "On"))
                            .font(.system(size: 10.5, weight: .bold))
                            .foregroundColor(vm.autoGainEnabled ? .black : .white.opacity(0.62))
                            .padding(.horizontal, 10)
                            .padding(.vertical, 3.5)
                            .background(Capsule().fill(vm.autoGainEnabled ? Color.white : Color.clear))
                    }
                    .buttonStyle(.plain)
                    Button {
                        vm.autoGainEnabled = false
                    } label: {
                        Text(vm.t("Tắt", "Off"))
                            .font(.system(size: 10.5, weight: .bold))
                            .foregroundColor(!vm.autoGainEnabled ? .black : .white.opacity(0.62))
                            .padding(.horizontal, 10)
                            .padding(.vertical, 3.5)
                            .background(Capsule().fill(!vm.autoGainEnabled ? Color.white : Color.clear))
                    }
                    .buttonStyle(.plain)
                }
                .padding(2)
                .background(Capsule().fill(Color.white.opacity(0.08)))
            }
            .padding(.horizontal, 11)
            .padding(.vertical, 6.5)
            .background(RoundedRectangle(cornerRadius: 11, style: .continuous).fill(Color.white.opacity(0.05)))
            .overlay(RoundedRectangle(cornerRadius: 11, style: .continuous).strokeBorder(Color.white.opacity(0.12), lineWidth: 0.8))

            // Smart Auto-Analyzed Footage Summary Strip (replaces manual B-Roll density slider)
            if let info = vm.analyzedFootageSummary {
                VStack(alignment: .leading, spacing: 6) {
                    HStack(spacing: 8) {
                        if vm.selectedMode.hasSpeechTrack || info.aRollCount > 0 {
                            HStack(spacing: 4) {
                                Image(systemName: "mic.fill")
                                    .font(.system(size: 10, weight: .semibold))
                                Text("\(info.aRollCount) A-Roll")
                                    .font(.system(size: 11, weight: .semibold))
                            }
                            .padding(.horizontal, 8)
                            .padding(.vertical, 4)
                            .background(Capsule().fill(Color.blue.opacity(0.18)))
                            .foregroundColor(Color(red: 0.45, green: 0.78, blue: 1.0))
                        }

                        HStack(spacing: 4) {
                            Image(systemName: "film.stack")
                                .font(.system(size: 10, weight: .semibold))
                            Text((vm.selectedMode.hasSpeechTrack || info.aRollCount > 0) ? "\(info.bRollCount) B-Roll" : "\(info.aRollCount + info.bRollCount) \(vm.t("cảnh quay", "clips"))")
                                .font(.system(size: 11, weight: .semibold))
                        }
                        .padding(.horizontal, 8)
                        .padding(.vertical, 4)
                        .background(Capsule().fill(styleAccent.opacity(0.18)))
                        .foregroundColor(styleAccent)

                        if info.asmrCount > 0 {
                            HStack(spacing: 3) {
                                Image(systemName: "waveform")
                                    .font(.system(size: 10, weight: .semibold))
                                Text("\(info.asmrCount) ASMR")
                                    .font(.system(size: 11, weight: .semibold))
                            }
                            .padding(.horizontal, 8)
                            .padding(.vertical, 4)
                            .background(Capsule().fill(Color.green.opacity(0.16)))
                            .foregroundColor(Color(red: 0.38, green: 0.92, blue: 0.62))
                        }

                        Spacer()

                        if vm.selectedMode.hasSpeechTrack {
                            Text("\(vm.t("B-Roll tự động", "Auto B-Roll")) ~\(info.autoDensityPct)%")
                                .font(.system(size: 10.5, weight: .medium))
                                .foregroundColor(.white.opacity(0.62))
                        }
                    }

                    if !info.autoVibeLabel.isEmpty {
                        HStack(spacing: 5) {
                            Image(systemName: "sparkles")
                                .font(.system(size: 9.5))
                                .foregroundColor(styleAccent.opacity(0.9))
                            Text("\(vm.t("Tông tự động", "Auto Vibe")): \(info.autoVibeLabel)")
                                .font(.system(size: 10.5, weight: .medium))
                                .foregroundColor(.white.opacity(0.68))
                                .lineLimit(1)
                        }
                    }
                }
                .padding(.horizontal, 12)
                .padding(.vertical, 9)
                .background(RoundedRectangle(cornerRadius: 12, style: .continuous).fill(Color.white.opacity(0.045)))
                .overlay(
                    RoundedRectangle(cornerRadius: 12, style: .continuous)
                        .strokeBorder(Color.white.opacity(0.08), lineWidth: 0.7)
                )
                .transition(.opacity.combined(with: .move(edge: .top)))
            }

            // Universal Brief / Notes Box
            VStack(alignment: .leading, spacing: 6) {
                HStack {
                    Text(vm.t("Ghi chú / Brief (Tùy chọn)", "Director Notes / Brief (Optional)"))
                        .font(.system(size: 11.5, weight: .medium))
                        .foregroundColor(.white.opacity(0.70))
                    Spacer()
                    if !vm.customBriefPrompt.isEmpty {
                        Button(vm.t("Xóa", "Clear")) { vm.customBriefPrompt = "" }
                            .buttonStyle(.plain)
                            .font(.system(size: 11))
                            .foregroundColor(.white.opacity(0.5))
                    }
                }
                ZStack(alignment: .topLeading) {
                    TextEditor(text: $vm.customBriefPrompt)
                        .font(.system(size: 12.5))
                        .foregroundColor(.white)
                        .scrollContentBackground(.hidden)
                        .padding(8)
                    if vm.customBriefPrompt.isEmpty {
                        Text(vm.selectedMode.briefPlaceholder(lang: vm.appLanguage))
                            .font(.system(size: 12))
                            .foregroundColor(.white.opacity(0.35))
                            .padding(.horizontal, 13)
                            .padding(.vertical, 10)
                            .allowsHitTesting(false)
                    }
                }
                .frame(minHeight: 84, maxHeight: showConsoleLog ? 94 : .infinity)
                .background(RoundedRectangle(cornerRadius: 13, style: .continuous).fill(Color.black.opacity(0.24)))
                .overlay(
                    RoundedRectangle(cornerRadius: 13, style: .continuous)
                        .strokeBorder(Color.white.opacity(vm.customBriefPrompt.isEmpty ? 0.10 : 0.22), lineWidth: 0.8)
                )
            }

            // Missing LUTs Banner or DeLog swap button (ONLY if LOG footage)
            Group {
                if !vm.missingLUTs.isEmpty {
                    HStack(spacing: 10) {
                        Image(systemName: "exclamationmark.triangle.fill")
                            .foregroundColor(.yellow)
                        Text("\(vm.t("Thiếu file DeLog (.cube)", "Missing DeLog LUT (.cube)")): \(vm.missingLUTs.joined(separator: ", "))")
                            .font(.system(size: 11.5, weight: .medium))
                            .foregroundColor(.white)
                        Spacer()
                        if let first = vm.missingLUTs.first {
                            Button(vm.t("Cài file DeLog", "Install DeLog")) { vm.importLUTFile(for: first) }
                                .buttonStyle(.plain)
                                .font(.system(size: 11, weight: .semibold))
                                .padding(.horizontal, 10)
                                .padding(.vertical, 4)
                                .background(Capsule().fill(Color.yellow.opacity(0.22)))
                                .foregroundColor(.yellow)
                        }
                    }
                    .padding(.horizontal, 12)
                    .padding(.vertical, 8)
                    .background(RoundedRectangle(cornerRadius: 12, style: .continuous).fill(Color.yellow.opacity(0.10)))
                    .overlay(RoundedRectangle(cornerRadius: 12, style: .continuous).strokeBorder(Color.yellow.opacity(0.35), lineWidth: 0.8))
                } else if vm.isPreprocessDone && !vm.detectedLogProfiles.isEmpty {
                    // Shown ONLY after analysis finishes AND footage is LOG — allows swapping DeLog LUT anytime
                    HStack(spacing: 10) {
                        Image(systemName: "camera.filters")
                            .foregroundColor(.cyan)
                        Text("\(vm.t("Phát hiện video LOG", "LOG footage detected")) (\(vm.detectedLogProfiles.joined(separator: ", "))) · \(vm.t("DeLog đã sẵn sàng", "DeLog ready"))")
                            .font(.system(size: 11.5, weight: .medium))
                            .foregroundColor(.white.opacity(0.88))
                        Spacer()
                        if let firstLog = vm.detectedLogProfiles.first {
                            Button(vm.t("Đổi file DeLog", "Switch DeLog")) { vm.importLUTFile(for: firstLog) }
                                .buttonStyle(.plain)
                                .font(.system(size: 11, weight: .semibold))
                                .padding(.horizontal, 11)
                                .padding(.vertical, 4.5)
                                .background(Capsule().fill(Color.cyan.opacity(0.20)))
                                .overlay(Capsule().strokeBorder(Color.cyan.opacity(0.45), lineWidth: 0.8))
                                .foregroundColor(.cyan)
                        }
                    }
                    .padding(.horizontal, 12)
                    .padding(.vertical, 7.5)
                    .background(RoundedRectangle(cornerRadius: 12, style: .continuous).fill(Color.cyan.opacity(0.08)))
                    .overlay(RoundedRectangle(cornerRadius: 12, style: .continuous).strokeBorder(Color.cyan.opacity(0.28), lineWidth: 0.8))
                }
            }
            .alert(vm.t("Thiếu file màu DeLog (.cube)", "Missing DeLog LUT (.cube)"), isPresented: $vm.showMissingDeLogAlert) {
                if let first = vm.missingLUTs.first {
                    Button(vm.t("Chọn file DeLog (.cube)", "Choose DeLog LUT (.cube)")) {
                        vm.importLUTFile(for: first)
                    }
                }
                Button(vm.t("Để sau", "Later"), role: .cancel) { }
            } message: {
                Text(vm.t(
                    "Video quay ở chuẩn LOG (\(vm.missingLUTs.joined(separator: ", "))) nhưng chưa có file LUT DeLog (.cube). Bạn hãy chọn file .cube để CAedit tự động khôi phục màu chuẩn khi dựng CapCut.",
                    "LOG footage detected (\(vm.missingLUTs.joined(separator: ", "))) without a matching .cube DeLog LUT. Select a .cube file so CAedit can restore color automatically on CapCut export."
                ))
            }

            // Multi-Phase Live Progress Card (Resets cleanly per stage + ETA)
            if vm.isRunning || (vm.progressTotal > 0 && !vm.currentPhaseLabel.isEmpty) {
                VStack(alignment: .leading, spacing: 6) {
                    HStack {
                        Text(vm.currentPhaseLabel.isEmpty ? vm.t("Đang xử lý...", "Processing...") : vm.currentPhaseLabel)
                            .font(.system(size: 11.5, weight: .semibold))
                            .foregroundColor(.white)
                            .lineLimit(1)
                        Spacer()
                        HStack(spacing: 6) {
                            if vm.progressTotal > 0 {
                                Text("\(vm.progressCurrent)/\(vm.progressTotal)")
                                    .font(.system(size: 11, weight: .semibold, design: .monospaced))
                                    .foregroundColor(styleAccent)
                            }
                            if !vm.estimatedRemainingText.isEmpty {
                                Text("· \(vm.estimatedRemainingText)")
                                    .font(.system(size: 11, design: .monospaced))
                                    .foregroundColor(.white.opacity(0.60))
                            }
                        }
                    }

                    if vm.progressTotal > 0 && vm.progressCurrent > 0 {
                        ProgressView(value: vm.progressFraction)
                            .progressViewStyle(.linear)
                            .tint(styleAccent)
                    } else {
                        ProgressView()
                            .progressViewStyle(.linear)
                            .tint(styleAccent)
                    }

                    if !vm.currentStageText.isEmpty {
                        Text(vm.currentStageText)
                            .font(.system(size: 10.5))
                            .foregroundColor(.white.opacity(0.55))
                            .lineLimit(1)
                            .truncationMode(.middle)
                    }
                }
                .padding(12)
                .background(RoundedRectangle(cornerRadius: 13, style: .continuous).fill(Color.black.opacity(0.24)))
                .overlay(RoundedRectangle(cornerRadius: 13, style: .continuous).strokeBorder(styleAccent.opacity(0.35), lineWidth: 0.8))
            }

            // Collapsible Console Log (1-line clean live activity bar by default)
            VStack(spacing: 6) {
                Button(action: { showConsoleLog.toggle() }) {
                    HStack(spacing: 7) {
                        Image(systemName: "waveform.path.ecg")
                            .font(.system(size: 10.5))
                            .foregroundColor(styleAccent.opacity(0.85))
                        Text(vm.latestActivityLine)
                            .font(.system(size: 11, design: .monospaced))
                            .foregroundColor(.white.opacity(0.68))
                            .lineLimit(1)
                            .truncationMode(.tail)
                        Spacer()
                        HStack(spacing: 3) {
                            Text(showConsoleLog ? vm.t("Ẩn", "Hide") : "Log")
                                .font(.system(size: 10.5, weight: .medium))
                            Image(systemName: showConsoleLog ? "chevron.down" : "chevron.up")
                                .font(.system(size: 9, weight: .semibold))
                        }
                        .foregroundColor(.white.opacity(0.48))
                    }
                    .padding(.horizontal, 10)
                    .padding(.vertical, 7)
                    .background(RoundedRectangle(cornerRadius: 10, style: .continuous).fill(Color.black.opacity(0.20)))
                }
                .buttonStyle(.plain)

                if showConsoleLog {
                    ScrollViewReader { proxy in
                        ScrollView {
                            LazyVStack(alignment: .leading, spacing: 3) {
                                ForEach(Array(vm.consoleLogs.enumerated()), id: \.offset) { idx, line in
                                    Text(line)
                                        .font(.system(size: 10.5, design: .monospaced))
                                        .foregroundColor(logColor(for: line))
                                        .textSelection(.enabled)
                                        .frame(maxWidth: .infinity, alignment: .leading)
                                        .id(idx)
                                }
                            }
                            .padding(10)
                        }
                        .frame(height: 145)
                        .background(RoundedRectangle(cornerRadius: 12, style: .continuous).fill(Color.black.opacity(0.36)))
                        .overlay(RoundedRectangle(cornerRadius: 12, style: .continuous).strokeBorder(Color.white.opacity(0.08), lineWidth: 0.8))
                        .onChange(of: vm.consoleLogs.count) { _ in
                            if let last = vm.consoleLogs.indices.last {
                                proxy.scrollTo(last, anchor: .bottom)
                            }
                        }
                    }
                    .transition(.opacity.combined(with: .move(edge: .bottom)))
                }
            }

            // Clear Apple-style Cache Ready Notice right above the bottom button
            if vm.isLoadedFromCache && !vm.isRunning {
                HStack(spacing: 7) {
                    Image(systemName: vm.cacheClipCountMismatch ? "exclamationmark.triangle.fill" : "checkmark.seal.fill")
                        .font(.system(size: 11.5))
                        .foregroundColor(vm.cacheClipCountMismatch ? .orange : Color(red: 0.30, green: 0.92, blue: 0.58))
                    Text(
                        vm.cacheClipCountMismatch
                            ? vm.t("Số lượng clip vừa thay đổi, bạn nên phân tích lại.", "Clip count changed. Re-analyze to update cache.")
                            : vm.t("Đã có sẵn dữ liệu phân tích, bấm Copy Prompt bên phải để dùng ngay.", "Analysis cache ready. Copy the Director Prompt on the right.")
                    )
                    .font(.system(size: 11, weight: .medium))
                    .foregroundColor(vm.cacheClipCountMismatch ? .orange.opacity(0.95) : .white.opacity(0.88))
                    .lineLimit(1)
                    .truncationMode(.tail)
                    Spacer()
                }
                .padding(.horizontal, 10)
                .padding(.vertical, 7)
                .background(
                    RoundedRectangle(cornerRadius: 10, style: .continuous)
                        .fill(
                            vm.cacheClipCountMismatch
                                ? Color.orange.opacity(0.14)
                                : Color(red: 0.22, green: 0.85, blue: 0.50).opacity(0.14)
                        )
                )
                .overlay(
                    RoundedRectangle(cornerRadius: 10, style: .continuous)
                        .strokeBorder(
                            vm.cacheClipCountMismatch
                                ? Color.orange.opacity(0.35)
                                : Color(red: 0.30, green: 0.92, blue: 0.58).opacity(0.32),
                            lineWidth: 0.8
                        )
                )
            }

            // Primary Action Button: Analyze Footage (or subtle Re-analyze when loaded from cache) + Stop
            analyzeActionRow
        }
        .padding(14)
        .liquidGlass(cornerRadius: 16)
    }

    private var analyzeActionRow: some View {
        let isSecondaryReanalyze = vm.isLoadedFromCache && !vm.cacheClipCountMismatch && !vm.isRunning
        let buttonBg: LinearGradient = {
            if !vm.canRunPreprocess {
                return LinearGradient(colors: [Color.white.opacity(0.10), Color.white.opacity(0.07)], startPoint: .top, endPoint: .bottom)
            }
            if isSecondaryReanalyze {
                return LinearGradient(colors: [Color.white.opacity(0.14), Color.white.opacity(0.08)], startPoint: .top, endPoint: .bottom)
            }
            return LinearGradient(colors: [styleAccent, styleAccent.opacity(0.75)], startPoint: .topLeading, endPoint: .bottomTrailing)
        }()
        let buttonFg: Color = !vm.canRunPreprocess ? .white.opacity(0.4) : (isSecondaryReanalyze ? .white.opacity(0.92) : .black)
        let buttonTitle: String = {
            if vm.isStorageLow { return vm.t("SSD dưới 50 GB", "SSD below 50 GB") }
            if vm.isRunning { return vm.t("Đang phân tích...", "Analyzing...") }
            return vm.isPreprocessDone ? vm.t("Phân tích lại Footage", "Re-analyze Footage") : vm.t("Phân tích Footage", "Analyze Footage")
        }()

        return HStack(spacing: 10) {
            Button(action: { vm.runPreprocessingAndVAD() }) {
                HStack(spacing: 8) {
                    if vm.isRunning {
                        ProgressView().controlSize(.small)
                    } else {
                        Image(systemName: isSecondaryReanalyze ? "arrow.clockwise" : "sparkles")
                            .font(.system(size: 13.5, weight: .semibold))
                    }
                    Text(buttonTitle)
                        .font(.system(size: 13.5, weight: .semibold))
                }
                .frame(maxWidth: .infinity)
                .padding(.vertical, 12)
                .background(Capsule().fill(buttonBg))
                .overlay(
                    Capsule().strokeBorder(
                        isSecondaryReanalyze ? Color.white.opacity(0.18) : Color.clear,
                        lineWidth: 0.8
                    )
                )
                .foregroundColor(buttonFg)
                .shadow(color: (vm.canRunPreprocess && !isSecondaryReanalyze) ? styleAccent.opacity(0.32) : .clear, radius: 10, x: 0, y: 4)
            }
            .buttonStyle(.plain)
            .disabled(!vm.canRunPreprocess)

            if vm.isRunning {
                Button(action: { vm.stopActiveProcess() }) {
                    Image(systemName: "stop.fill")
                        .font(.system(size: 13, weight: .bold))
                        .frame(width: 42, height: 42)
                        .background(Circle().fill(Color.red.opacity(0.85)))
                        .foregroundColor(.white)
                }
                .buttonStyle(.plain)
                .help(vm.t("Dừng tiến trình", "Stop process"))
            }
        }
    }

    // MARK: - Right Column: AI Director & Timeline Preview
    private var rightDirectorColumn: some View {
        VStack(alignment: .leading, spacing: 10) {
            HStack {
                sectionTitle(vm.t("Đạo diễn AI", "AI Director"), icon: "wand.and.stars.inverse")
                Spacer()
            }

            // v2.2 Private Archive: AI-Agent-Only Header + VLM 4B/9B Selector
            VStack(alignment: .leading, spacing: 6) {
                HStack(spacing: 8) {
                    Image(systemName: "cpu.fill")
                        .font(.system(size: 13.5, weight: .semibold))
                        .foregroundColor(.black)
                        .frame(width: 28, height: 28)
                        .background(Circle().fill(Color.white))
                    VStack(alignment: .leading, spacing: 1) {
                        Text("AI Agent · Large Archive v2.2")
                            .font(.system(size: 12.5, weight: .bold))
                            .foregroundColor(.white)
                        Text(vm.t("Đào sâu Vector phân tầng · Tối ưu Token & 16GB RAM", "Hierarchical Vector Drill-Down · Token & 16GB RAM Safe"))
                            .font(.system(size: 10, weight: .medium))
                            .foregroundColor(.white.opacity(0.62))
                    }
                    Spacer()
                }
                HStack(spacing: 6) {
                    Text("VLM:")
                        .font(.system(size: 10.5, weight: .semibold))
                        .foregroundColor(.white.opacity(0.65))
                    Picker("", selection: $vm.selectedVLMTier) {
                        Text("Qwen3-VL-4B (Mặc định · 16GB/CPU)").tag("4b")
                        Text(vm.canUpgradeVLM9B
                             ? "Qwen3.5-9B (Đề xuất máy \(Int(vm.hostRAMGB.rounded()))GB)"
                             : "Qwen3.5-9B (Nặng · Cần 32GB+)")
                            .tag("9b")
                    }
                    .labelsHidden()
                    .pickerStyle(.menu)
                    .controlSize(.small)
                    Spacer()
                }
            }
            .padding(10)
            .background(
                RoundedRectangle(cornerRadius: 14, style: .continuous)
                    .fill(Color.black.opacity(0.45))
            )
            .overlay(
                RoundedRectangle(cornerRadius: 14, style: .continuous)
                    .strokeBorder(Color.white.opacity(0.18), lineWidth: 1)
            )

            // Unified Studio Director Action Button (adapts automatically to AI Chat vs AI Agent)
            Button(action: { vm.copyDirectorPromptToClipboard() }) {
                HStack(spacing: 8) {
                    Image(systemName: vm.directorTarget == .aiAgent ? "terminal.fill" : "sparkles.rectangle.stack.fill")
                        .font(.system(size: 13.5, weight: .semibold))
                    Text(vm.directorTarget == .aiAgent
                         ? vm.t("Copy Lệnh AI Agent (Antigravity)", "Copy AI Agent Prompt (Antigravity)")
                         : vm.t("Copy Yêu Cầu Đạo Diễn", "Copy Director Prompt"))
                        .font(.system(size: 13, weight: .semibold))
                }
                .frame(maxWidth: .infinity)
                .padding(.vertical, 12)
                .background(
                    Capsule().fill(
                        vm.directorTarget == .aiAgent
                            ? (vm.isPreprocessDone ? Color.white : Color.white.opacity(0.12))
                            : (vm.isPreprocessDone ? styleAccent.opacity(0.26) : Color.white.opacity(0.08))
                    )
                )
                .foregroundColor(vm.directorTarget == .aiAgent && vm.isPreprocessDone ? .black : .white)
                .overlay(
                    Capsule().strokeBorder(
                        vm.isPreprocessDone
                            ? (vm.directorTarget == .aiAgent ? Color.white : styleAccent.opacity(0.75))
                            : Color.white.opacity(0.14),
                        lineWidth: 1.0
                    )
                )
            }
            .buttonStyle(.plain)

            if vm.directorTarget == .aiAgent {
                HStack(spacing: 6) {
                    Image(systemName: "bolt.horizontal.circle.fill")
                        .font(.system(size: 11))
                        .foregroundColor(.white.opacity(0.72))
                    Text(vm.t(
                        "Dán thẳng vào Antigravity: Agent tự đọc sub, soi contact sheet, dựng theo chương & xuất CapCut.",
                        "Paste into Antigravity: Agent reads transcripts, inspects contact sheets, plans chapters & exports CapCut."
                    ))
                        .font(.system(size: 10.5, weight: .medium))
                        .foregroundColor(.white.opacity(0.68))
                        .lineLimit(2)
                }
                .padding(.horizontal, 10)
                .padding(.vertical, 7)
                .frame(maxWidth: .infinity, alignment: .leading)
                .background(RoundedRectangle(cornerRadius: 10, style: .continuous).fill(Color.white.opacity(0.06)))
                .overlay(RoundedRectangle(cornerRadius: 10, style: .continuous).strokeBorder(Color.white.opacity(0.12), lineWidth: 0.8))
            } else if !vm.contactSheetURLs.isEmpty {
                Button(action: { vm.revealContactSheetInFinder() }) {
                    HStack(spacing: 6) {
                        Image(systemName: "photo.on.rectangle.angled")
                            .font(.system(size: 11.5))
                        Text(vm.contactSheetURLs.count > 1
                             ? vm.t("Mở \(vm.contactSheetURLs.count) ảnh Contact Sheet (kéo vào AI Chat)", "Open \(vm.contactSheetURLs.count) Contact Sheets (drop into AI Chat)")
                             : vm.t("Mở ảnh Contact Sheet (kéo vào AI Chat)", "Open Contact Sheet (drop into AI Chat)"))
                            .font(.system(size: 11.5, weight: .medium))
                            .lineLimit(1)
                    }
                    .frame(maxWidth: .infinity)
                    .padding(.vertical, 7)
                    .background(Capsule().fill(Color.cyan.opacity(0.14)))
                    .foregroundColor(Color(red: 0.48, green: 0.88, blue: 1.0))
                    .overlay(Capsule().strokeBorder(Color.cyan.opacity(0.38), lineWidth: 0.8))
                }
                .buttonStyle(.plain)
            }

            if vm.copyFeedback {
                HStack(spacing: 6) {
                    Image(systemName: "checkmark.circle.fill")
                    Text(vm.copyFeedbackLabel)
                }
                .font(.system(size: 11.5, weight: .medium))
                .foregroundColor(Color(red: 0.32, green: 0.90, blue: 0.58))
                .transition(.opacity)
            }

            // Main Center Area: Visual Timeline Preview Card (Hides ugly raw JSON unless expanded!)
            if let summary = vm.currentPlanSummary, !showRawJSON {
                timelinePreviewCard(summary)
                    .frame(maxWidth: .infinity, maxHeight: .infinity)
                    .transition(.opacity.combined(with: .scale(scale: 0.98)))
            } else if vm.aiResponseJSON.isEmpty && !showRawJSON {
                emptyPasteGlassZone
                    .frame(maxWidth: .infinity, maxHeight: .infinity)
            } else {
                rawJSONEditorView
                    .frame(maxWidth: .infinity, maxHeight: .infinity)
            }

            // Live Build & Local Motion Graphics Render Status (visible right above Generate button)
            if vm.isRunning && (vm.currentPhaseLabel.contains("đồ họa") || vm.currentPhaseLabel.contains("CapCut")) {
                VStack(alignment: .leading, spacing: 6) {
                    HStack(spacing: 8) {
                        ProgressView()
                            .controlSize(.small)
                            .tint(.cyan)
                        Text(vm.currentPhaseLabel)
                            .font(.system(size: 11.5, weight: .semibold))
                            .foregroundColor(.white)
                            .lineLimit(1)
                        Spacer()
                        if vm.progressTotal > 0 {
                            Text("\(vm.progressCurrent)/\(vm.progressTotal)")
                                .font(.system(size: 11, weight: .semibold, design: .monospaced))
                                .foregroundColor(.cyan)
                        }
                    }
                    if !vm.currentStageText.isEmpty {
                        Text(vm.currentStageText)
                            .font(.system(size: 10.5))
                            .foregroundColor(.white.opacity(0.65))
                            .lineLimit(1)
                    }
                }
                .padding(.horizontal, 12)
                .padding(.vertical, 9)
                .background(RoundedRectangle(cornerRadius: 12, style: .continuous).fill(Color.cyan.opacity(0.12)))
                .overlay(RoundedRectangle(cornerRadius: 12, style: .continuous).strokeBorder(Color.cyan.opacity(0.35), lineWidth: 0.8))
            }

            // Final Primary Action: Generate directly into Live CapCut (with automatic DB backup)
            Button(action: { vm.generateCapCutProject() }) {
                HStack(spacing: 8) {
                    Image(systemName: vm.isRunning ? "sparkles" : "film.stack.fill")
                        .font(.system(size: 13.5))
                    Text(
                        vm.isRunning && (vm.currentPhaseLabel.contains("đồ họa") || vm.currentPhaseLabel.contains("CapCut"))
                            ? vm.t("Đang xuất dự án CapCut...", "Exporting CapCut Project...")
                            : vm.t("Tạo Dự Án CapCut", "Export to CapCut")
                    )
                        .font(.system(size: 13.5, weight: .semibold))
                }
                .frame(maxWidth: .infinity)
                .padding(.vertical, 12)
                .background(
                    Capsule().fill(
                        vm.canGenerateProject
                            ? LinearGradient(
                                colors: [Color(red: 0.24, green: 0.86, blue: 0.54), Color(red: 0.14, green: 0.72, blue: 0.48)],
                                startPoint: .topLeading,
                                endPoint: .bottomTrailing
                              )
                            : LinearGradient(colors: [Color.white.opacity(0.10), Color.white.opacity(0.07)], startPoint: .top, endPoint: .bottom)
                    )
                )
                .foregroundColor(vm.canGenerateProject ? .black : .white.opacity(0.4))
                .shadow(color: vm.canGenerateProject ? Color.green.opacity(0.30) : .clear, radius: 10, x: 0, y: 4)
            }
            .buttonStyle(.plain)
            .disabled(!vm.canGenerateProject)
        }
        .padding(14)
        .liquidGlass(cornerRadius: 16)
    }

    // MARK: - Empty Paste Drop Zone (Clean Glass)
    private var emptyPasteGlassZone: some View {
        VStack(spacing: 12) {
            ZStack {
                Circle()
                    .fill(Color.white.opacity(0.06))
                    .frame(width: 50, height: 50)
                Image(systemName: "doc.on.clipboard")
                    .font(.system(size: 21, weight: .light))
                    .foregroundColor(.white.opacity(0.65))
            }

            Text(vm.jsonEditorPlaceholder)
                .font(.system(size: 12))
                .foregroundColor(.white.opacity(0.55))
                .multilineTextAlignment(.center)
                .padding(.horizontal, 18)

            HStack(spacing: 10) {
                Button(action: { vm.pasteFromClipboard() }) {
                    HStack(spacing: 6) {
                        Image(systemName: "clipboard.fill")
                            .font(.system(size: 11.5))
                        Text(vm.t("Dán từ Clipboard", "Paste from Clipboard"))
                            .font(.system(size: 12, weight: .semibold))
                    }
                    .padding(.horizontal, 16)
                    .padding(.vertical, 8)
                    .background(Capsule().fill(Color.white.opacity(0.14)))
                    .foregroundColor(.white)
                    .overlay(Capsule().strokeBorder(Color.white.opacity(0.22), lineWidth: 0.8))
                }
                .buttonStyle(.plain)
                .keyboardShortcut("v", modifiers: [.command, .shift])

                Button(vm.t("Nhập tay", "Edit JSON")) { showRawJSON = true }
                    .buttonStyle(.plain)
                    .font(.system(size: 12))
                    .foregroundColor(.white.opacity(0.48))
            }
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity)
        .background(RoundedRectangle(cornerRadius: 16, style: .continuous).fill(Color.black.opacity(0.20)))
        .overlay(
            RoundedRectangle(cornerRadius: 16, style: .continuous)
                .strokeBorder(
                    Color.white.opacity(0.12),
                    style: StrokeStyle(lineWidth: 1, dash: [6, 5])
                )
        )
    }

    // MARK: - Visual Timeline Preview Card (Replaces Raw JSON Wall of Text)
    private func timelinePreviewCard(_ s: JSONSanitizer.PlanSummary) -> some View {
        VStack(alignment: .leading, spacing: 14) {
            HStack(alignment: .top) {
                VStack(alignment: .leading, spacing: 4) {
                    Text(s.projectName)
                        .font(.system(size: 15, weight: .semibold, design: .rounded))
                        .foregroundColor(.white)
                        .lineLimit(1)
                    HStack(spacing: 8) {
                        badgePill(s.aspectRatio, tint: styleAccent)
                        badgePill(formatDuration(s.totalDurationSec), tint: .white)
                        if s.motionCount > 0 {
                            badgePill("✦ \(s.motionCount) \(vm.t("đồ họa động", "motion"))", tint: Color.cyan)
                        }
                        badgePill(vm.t("Đã sao lưu an toàn", "Backup safe"), tint: Color(red: 0.30, green: 0.90, blue: 0.56))
                    }
                }
                Spacer()
                Image(systemName: "checkmark.seal.fill")
                    .font(.system(size: 20))
                    .foregroundColor(Color(red: 0.30, green: 0.90, blue: 0.56))
            }

            // 2x2 Glass Stat Grid
            LazyVGrid(columns: [GridItem(.flexible(), spacing: 10), GridItem(.flexible(), spacing: 10)], spacing: 10) {
                statTile(title: vm.t("Cảnh chính", "Main Clips"), value: "\(s.aRollCount)", icon: "film", color: styleAccent)
                statTile(title: vm.t("B-Roll phủ", "B-Roll"), value: "\(s.bRollCount)", icon: "rectangle.stack", color: .cyan)
                statTile(title: vm.t("Chữ & Hiệu ứng", "Text & FX"), value: "\(s.textCount)", icon: "textformat", color: .orange)
                statTile(title: s.transitionCount > 0 ? vm.t("Chuyển cảnh", "Transitions") : vm.t("Âm thanh SFX", "SFX Audio"), value: "\(s.transitionCount > 0 ? s.transitionCount : s.sfxCount)", icon: s.transitionCount > 0 ? "wand.and.rays" : "speaker.wave.2", color: .purple)
            }

            // Minimal Visual Track Bar
            VStack(alignment: .leading, spacing: 5) {
                trackMiniBar(label: "VIDEO", segments: max(1, s.aRollCount), color: styleAccent)
                if s.bRollCount > 0 {
                    trackMiniBar(label: "B-ROLL", segments: s.bRollCount, color: .cyan)
                }
                if s.textCount > 0 {
                    trackMiniBar(label: "TEXT", segments: s.textCount, color: .orange)
                }
            }
            .padding(10)
            .background(RoundedRectangle(cornerRadius: 12, style: .continuous).fill(Color.black.opacity(0.22)))

            if showTextInspector {
                let items = vm.currentPlanTexts
                ScrollView {
                    VStack(alignment: .leading, spacing: 6) {
                        ForEach(items) { item in
                            HStack(spacing: 8) {
                                Text(formatDuration(item.startSec))
                                    .font(.system(size: 10, weight: .semibold, design: .monospaced))
                                    .foregroundColor(.orange.opacity(0.9))
                                    .frame(width: 38, alignment: .leading)
                                TextField(
                                    "",
                                    text: Binding(
                                        get: { item.text.replacingOccurrences(of: "\n", with: " / ") },
                                        set: { newVal in
                                            vm.updatePlanText(at: item.id, newText: newVal.replacingOccurrences(of: " / ", with: "\n"))
                                        }
                                    )
                                )
                                .textFieldStyle(.plain)
                                .font(.system(size: 11))
                                .foregroundColor(.white.opacity(0.92))
                                .padding(.horizontal, 8)
                                .padding(.vertical, 4)
                                .background(RoundedRectangle(cornerRadius: 7, style: .continuous).fill(Color.white.opacity(0.06)))
                            }
                        }
                    }
                    .padding(8)
                }
                .frame(maxHeight: 140)
                .background(RoundedRectangle(cornerRadius: 12, style: .continuous).fill(Color.black.opacity(0.28)))
                .overlay(RoundedRectangle(cornerRadius: 12, style: .continuous).strokeBorder(Color.orange.opacity(0.28), lineWidth: 0.8))
            }

            if !vm.lastQCReport.isEmpty {
                HStack(spacing: 8) {
                    Image(systemName: "checkmark.shield.fill")
                        .font(.system(size: 11))
                        .foregroundColor(Color(red: 0.30, green: 0.92, blue: 0.58))
                    Text(vm.lastQCReport)
                        .font(.system(size: 10.5, weight: .medium))
                        .foregroundColor(.white.opacity(0.88))
                        .lineLimit(2)
                    Spacer()
                    Button(action: { vm.openCapCutApp() }) {
                        Label(vm.t("Mở CapCut", "Open CapCut"), systemImage: "arrow.up.forward.app.fill")
                            .font(.system(size: 10.5, weight: .semibold))
                            .foregroundColor(.black)
                            .padding(.horizontal, 9)
                            .padding(.vertical, 4)
                            .background(Capsule().fill(Color(red: 0.34, green: 0.92, blue: 0.62)))
                    }
                    .buttonStyle(.plain)
                }
                .padding(.horizontal, 10)
                .padding(.vertical, 7)
                .frame(maxWidth: .infinity, alignment: .leading)
                .background(RoundedRectangle(cornerRadius: 10, style: .continuous).fill(Color(red: 0.22, green: 0.85, blue: 0.50).opacity(0.14)))
                .overlay(RoundedRectangle(cornerRadius: 10, style: .continuous).strokeBorder(Color(red: 0.30, green: 0.92, blue: 0.58).opacity(0.30), lineWidth: 0.8))
            }

            Spacer(minLength: 0)

            // Compact Utility Row
            HStack(spacing: 10) {
                Button(action: { vm.pasteFromClipboard() }) {
                    Label(vm.t("Dán bản mới", "Paste New"), systemImage: "doc.on.clipboard")
                        .font(.system(size: 11.5, weight: .medium))
                        .foregroundColor(.white.opacity(0.8))
                        .padding(.horizontal, 10)
                        .padding(.vertical, 5)
                        .background(Capsule().fill(Color.white.opacity(0.09)))
                }
                .buttonStyle(.plain)

                if s.textCount > 0 {
                    Button(action: { showTextInspector.toggle() }) {
                        Label(showTextInspector ? vm.t("Ẩn chữ", "Hide Text") : vm.t("Sửa chữ (\(s.textCount))", "Edit Text (\(s.textCount))"), systemImage: "pencil.line")
                            .font(.system(size: 11.5, weight: .medium))
                            .foregroundColor(showTextInspector ? .orange : .white.opacity(0.82))
                            .padding(.horizontal, 10)
                            .padding(.vertical, 5)
                            .background(Capsule().fill(showTextInspector ? Color.orange.opacity(0.18) : Color.white.opacity(0.09)))
                    }
                    .buttonStyle(.plain)
                }

                Button(action: { showRawJSON = true }) {
                    Label(vm.t("Xem JSON", "View JSON"), systemImage: "chevron.left.forwardslash.chevron.right")
                        .font(.system(size: 11.5, weight: .medium))
                        .foregroundColor(.white.opacity(0.65))
                        .padding(.horizontal, 10)
                        .padding(.vertical, 5)
                        .background(Capsule().fill(Color.white.opacity(0.06)))
                }
                .buttonStyle(.plain)

                Spacer()

                Button(action: { vm.aiResponseJSON = "" }) {
                    Image(systemName: "trash")
                        .font(.system(size: 11.5))
                        .foregroundColor(.red.opacity(0.85))
                        .padding(6)
                        .background(Circle().fill(Color.red.opacity(0.12)))
                }
                .buttonStyle(.plain)
                .help(vm.t("Xóa kế hoạch hiện tại", "Clear current script"))
            }
        }
        .padding(16)
        .background(RoundedRectangle(cornerRadius: 16, style: .continuous).fill(Color.black.opacity(0.22)))
        .overlay(RoundedRectangle(cornerRadius: 16, style: .continuous).strokeBorder(Color.white.opacity(0.14), lineWidth: 0.9))
    }

    // MARK: - Optional Raw JSON Editor (Only shown on demand or when pasted text is invalid)
    private var rawJSONEditorView: some View {
        VStack(spacing: 8) {
            HStack(spacing: 8) {
                Button(action: { vm.pasteFromClipboard() }) {
                    Label(vm.t("Dán JSON", "Paste JSON"), systemImage: "doc.on.clipboard")
                        .font(.system(size: 11.5, weight: .medium))
                        .padding(.horizontal, 10)
                        .padding(.vertical, 5)
                        .background(Capsule().fill(Color.white.opacity(0.10)))
                        .foregroundColor(.white)
                }
                .buttonStyle(.plain)

                if vm.sanitizedJSON != nil {
                    Button(action: { showRawJSON = false }) {
                        Label(vm.t("Xem thẻ tóm tắt", "Summary"), systemImage: "rectangle.grid.2x2")
                            .font(.system(size: 11.5, weight: .semibold))
                            .padding(.horizontal, 10)
                            .padding(.vertical, 5)
                            .background(Capsule().fill(styleAccent.opacity(0.22)))
                            .foregroundColor(styleAccent)
                    }
                    .buttonStyle(.plain)
                } else if !vm.aiResponseJSON.isEmpty {
                    Text(vm.t("Dữ liệu kịch bản chưa hợp lệ", "Invalid script JSON"))
                        .font(.system(size: 11, weight: .medium))
                        .foregroundColor(.orange)
                }

                Spacer()

                Button(vm.t("Xóa", "Clear")) {
                    vm.aiResponseJSON = ""
                    showRawJSON = false
                }
                .buttonStyle(.plain)
                .font(.system(size: 11.5))
                .foregroundColor(.red.opacity(0.85))
            }

            TextEditor(text: $vm.aiResponseJSON)
                .font(.system(size: 11, design: .monospaced))
                .foregroundColor(.white.opacity(0.9))
                .scrollContentBackground(.hidden)
                .padding(8)
                .background(RoundedRectangle(cornerRadius: 13, style: .continuous).fill(Color.black.opacity(0.32)))
                .overlay(
                    RoundedRectangle(cornerRadius: 13, style: .continuous)
                        .strokeBorder(vm.sanitizedJSON != nil ? Color.green.opacity(0.45) : Color.white.opacity(0.12), lineWidth: 0.9)
                )
        }
    }

    // MARK: - Small UI Building Blocks
    private func sectionTitle(_ title: String, icon: String) -> some View {
        HStack(spacing: 7) {
            Image(systemName: icon)
                .font(.system(size: 12, weight: .semibold))
                .foregroundColor(styleAccent)
            Text(title)
                .font(.system(size: 13, weight: .semibold, design: .rounded))
                .foregroundColor(.white.opacity(0.92))
        }
    }

    private func miniStepDot(label: String, active: Bool, done: Bool) -> some View {
        HStack(spacing: 4) {
            Image(systemName: done ? "checkmark.circle.fill" : "circle.fill")
                .font(.system(size: 8))
            Text(label)
                .font(.system(size: 10.5, weight: .semibold))
        }
        .foregroundColor(done ? Color(red: 0.30, green: 0.90, blue: 0.56) : (active ? styleAccent : .white.opacity(0.4)))
        .padding(.horizontal, 8)
        .padding(.vertical, 3)
        .background(Capsule().fill(active ? styleAccent.opacity(0.16) : Color.white.opacity(0.05)))
    }

    private func badgePill(_ text: String, tint: Color) -> some View {
        Text(text)
            .font(.system(size: 10.5, weight: .semibold, design: .monospaced))
            .foregroundColor(tint == .white ? .white.opacity(0.85) : tint)
            .padding(.horizontal, 8)
            .padding(.vertical, 3)
            .background(Capsule().fill(tint.opacity(0.14)))
    }

    private func statTile(title: String, value: String, icon: String, color: Color) -> some View {
        HStack(spacing: 10) {
            Image(systemName: icon)
                .font(.system(size: 14, weight: .medium))
                .foregroundColor(color)
                .frame(width: 28, height: 28)
                .background(RoundedRectangle(cornerRadius: 8, style: .continuous).fill(color.opacity(0.15)))
            VStack(alignment: .leading, spacing: 1) {
                Text(value)
                    .font(.system(size: 16, weight: .bold, design: .rounded))
                    .foregroundColor(.white)
                Text(title)
                    .font(.system(size: 10.5))
                    .foregroundColor(.white.opacity(0.55))
            }
            Spacer()
        }
        .padding(10)
        .background(RoundedRectangle(cornerRadius: 12, style: .continuous).fill(Color.white.opacity(0.05)))
        .overlay(RoundedRectangle(cornerRadius: 12, style: .continuous).strokeBorder(Color.white.opacity(0.08), lineWidth: 0.7))
    }

    private func trackMiniBar(label: String, segments: Int, color: Color) -> some View {
        HStack(spacing: 8) {
            Text(label)
                .font(.system(size: 9, weight: .bold, design: .monospaced))
                .foregroundColor(.white.opacity(0.45))
                .frame(width: 44, alignment: .leading)
            HStack(spacing: 2) {
                ForEach(0..<min(segments, 18), id: \.self) { _ in
                    RoundedRectangle(cornerRadius: 2.5)
                        .fill(color.opacity(0.65))
                        .frame(height: 6)
                }
            }
        }
    }

    private func shortLabel(for mode: DirectorMode) -> String {
        mode.shortLabel(lang: vm.appLanguage)
    }

    private func formatDuration(_ sec: Double) -> String {
        let total = Int(sec.rounded())
        if total >= 60 {
            return String(format: "%dm %02ds", total / 60, total % 60)
        }
        return "\(total)s"
    }

    private func handleDrop(providers: [NSItemProvider], onURLs: @escaping ([URL]) -> Void) -> Bool {
        let group = DispatchGroup()
        var urls: [URL] = []
        for provider in providers where provider.hasItemConformingToTypeIdentifier(UTType.fileURL.identifier) {
            group.enter()
            provider.loadItem(forTypeIdentifier: UTType.fileURL.identifier, options: nil) { item, _ in
                defer { group.leave() }
                if let data = item as? Data, let url = URL(dataRepresentation: data, relativeTo: nil) {
                    urls.append(url)
                } else if let url = item as? URL {
                    urls.append(url)
                }
            }
        }
        group.notify(queue: .main) {
            if !urls.isEmpty { onURLs(urls) }
        }
        return true
    }

    private func logColor(for line: String) -> Color {
        if line.contains("[ERROR]") || line.contains("BLOCKED") { return .red }
        if line.contains("[WARN]") { return .yellow }
        if line.contains("[OK]") || line.contains("[DONE]") || line.contains("[Backup]") || line.contains("[Learn]") { return Color(red: 0.32, green: 0.90, blue: 0.58) }
        return .white.opacity(0.72)
    }
}
