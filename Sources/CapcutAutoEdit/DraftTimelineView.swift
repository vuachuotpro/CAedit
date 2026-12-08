import AVFoundation
import AppKit
import SwiftUI

// MARK: - Lightweight Native AVPlayerLayer Surface

struct AVPlayerSurface: NSViewRepresentable {
    let player: AVPlayer

    func makeNSView(context: Context) -> PlayerLayerNSView {
        let view = PlayerLayerNSView()
        view.playerLayer.player = player
        view.playerLayer.videoGravity = .resizeAspect
        view.playerLayer.backgroundColor = NSColor.black.cgColor
        return view
    }

    func updateNSView(_ nsView: PlayerLayerNSView, context: Context) {
        if nsView.playerLayer.player !== player {
            nsView.playerLayer.player = player
        }
    }

    final class PlayerLayerNSView: NSView {
        let playerLayer = AVPlayerLayer()

        override init(frame frameRect: NSRect) {
            super.init(frame: frameRect)
            wantsLayer = true
            layer?.addSublayer(playerLayer)
        }

        required init?(coder: NSCoder) {
            fatalError("init(coder:) has not been implemented")
        }

        override func layout() {
            super.layout()
            CATransaction.begin()
            CATransaction.setDisableActions(true)
            playerLayer.frame = bounds
            CATransaction.commit()
        }
    }
}

// MARK: - Full-Window Draft Timeline Editor View

struct DraftTimelineView: View {
    @ObservedObject var vm: AppViewModel
    @ObservedObject var store: DraftTimelineStore
    var styleAccent: Color

    private let trackHeaderWidth: CGFloat = 78
    private let rulerHeight: CGFloat = 26
    private let motionTrackHeight: CGFloat = 32
    private let textTrackHeight: CGFloat = 36
    private let bRollTrackHeight: CGFloat = 46
    private let aRollTrackHeight: CGFloat = 46
    private let sfxTrackHeight: CGFloat = 24

    private func formatTime(_ ms: Int) -> String {
        let clamped = max(0, ms)
        let totalSec = clamped / 1000
        let mins = totalSec / 60
        let secs = totalSec % 60
        let tenths = (clamped % 1000) / 100
        return String(format: "%02d:%02d.%d", mins, secs, tenths)
    }

    private func xPos(forMs ms: Int) -> CGFloat {
        CGFloat(ms) / 1000.0 * store.pixelsPerSecond
    }

    private func ms(forX x: CGFloat) -> Int {
        max(0, Int((Double(x) / Double(store.pixelsPerSecond) * 1000.0).rounded()))
    }

    var body: some View {
        VStack(spacing: 10) {
            // TOP HALF: Draft Preview Monitor + Selected Clip Inspector
            HStack(spacing: 12) {
                previewMonitorCard
                    .frame(minWidth: 380, maxWidth: .infinity, maxHeight: .infinity)
                inspectorCard
                    .frame(width: 300)
                    .frame(maxHeight: .infinity)
            }
            .frame(minHeight: 270, maxHeight: 360)

            // MIDDLE: Playback & Basic Edit Toolbar
            editorToolbar
                .liquidGlass(cornerRadius: 14, highlight: 0.22)

            // BOTTOM HALF: Multi-Track Interactive Timeline
            multiTrackTimelineCard
                .frame(minHeight: 235, maxHeight: .infinity)
        }
        .onDisappear {
            store.pause()
        }
    }

    // MARK: - Preview Monitor Card

    private var previewMonitorCard: some View {
        VStack(spacing: 8) {
            HStack {
                HStack(spacing: 6) {
                    Circle()
                        .fill(store.isShowingBRoll ? Color.cyan : Color.blue)
                        .frame(width: 7, height: 7)
                    Text(store.activeVideoLabel.isEmpty ? "Draft Preview" : store.activeVideoLabel)
                        .font(.system(size: 11.5, weight: .semibold, design: .rounded))
                        .foregroundColor(.white.opacity(0.9))
                        .lineLimit(1)
                }

                Spacer()

                Text(store.isPortrait ? "9:16 Dọc" : "16:9 Ngang")
                    .font(.system(size: 10, weight: .semibold, design: .monospaced))
                    .foregroundColor(.white.opacity(0.6))
                    .padding(.horizontal, 7)
                    .padding(.vertical, 2.5)
                    .background(Capsule().fill(Color.white.opacity(0.08)))

                Text("\(formatTime(store.playheadMs)) / \(formatTime(store.totalDurationMs))")
                    .font(.system(size: 11, weight: .bold, design: .monospaced))
                    .foregroundColor(styleAccent)
            }

            GeometryReader { geo in
                let ratio: CGFloat = store.isPortrait ? (9.0 / 16.0) : (16.0 / 9.0)
                let availW = max(120, geo.size.width)
                let availH = max(120, geo.size.height)
                let fitW = min(availW, availH * ratio)
                let fitH = fitW / ratio

                ZStack {
                    Color.black.opacity(0.35)
                        .clipShape(RoundedRectangle(cornerRadius: 12, style: .continuous))

                    ZStack {
                        // Base A-Roll Layer
                        AVPlayerSurface(player: store.aRollPlayer)

                        // Overlay B-Roll Layer (instant opacity switch, A-Roll audio continues underneath)
                        AVPlayerSurface(player: store.bRollPlayer)
                            .opacity(store.isShowingBRoll ? 1.0 : 0.0)

                        // Subtle CapCut Y-Ruler guide lines (+0.6 / 0.0 / -0.6)
                        yGuideOverlay(width: fitW, height: fitH)
                            .allowsHitTesting(false)

                        // Active Motion Overlays (wireframe draft badge)
                        ForEach(store.activeMotionsAtPlayhead) { m in
                            let yPx = fitH * CGFloat((1.0 - m.yPos) / 2.0)
                            VStack(spacing: 2) {
                                Text("MOTION · \(m.template.uppercased())")
                                    .font(.system(size: 9, weight: .bold, design: .monospaced))
                                    .foregroundColor(Color.purple.opacity(0.95))
                                Text(m.title)
                                    .font(.system(size: 11, weight: .semibold, design: .rounded))
                                    .foregroundColor(.white)
                                    .lineLimit(2)
                                    .multilineTextAlignment(.center)
                            }
                            .padding(.horizontal, 10)
                            .padding(.vertical, 6)
                            .background(
                                RoundedRectangle(cornerRadius: 8, style: .continuous)
                                    .fill(Color.purple.opacity(0.28))
                                    .overlay(
                                        RoundedRectangle(cornerRadius: 8, style: .continuous)
                                            .strokeBorder(Color.purple.opacity(0.85), style: StrokeStyle(lineWidth: 1, dash: [4, 3]))
                                    )
                            )
                            .frame(maxWidth: fitW * 0.86)
                            .position(x: fitW / 2.0, y: max(22, min(fitH - 22, yPx)))
                            .onTapGesture { store.selection = .motion(m.id) }
                        }

                        // Active Text Segments at exact CapCut Y coordinate
                        ForEach(store.activeTextsAtPlayhead) { t in
                            let yPx = fitH * CGFloat((1.0 - t.yPos) / 2.0)
                            let cleanTxt = t.text.replacingOccurrences(of: "**", with: "")
                            let isSel = (store.selection == .text(t.id))
                            Text(cleanTxt)
                                .font(.system(size: store.isPortrait ? 13 : 15, weight: .heavy, design: .rounded))
                                .foregroundColor(.white)
                                .multilineTextAlignment(.center)
                                .shadow(color: .black.opacity(0.95), radius: 3, x: 0, y: 1)
                                .padding(.horizontal, 8)
                                .padding(.vertical, 4)
                                .background(
                                    RoundedRectangle(cornerRadius: 6, style: .continuous)
                                        .fill(Color.black.opacity(0.55))
                                        .overlay(
                                            RoundedRectangle(cornerRadius: 6, style: .continuous)
                                                .strokeBorder(isSel ? Color.yellow : Color.amberOutline, lineWidth: isSel ? 1.5 : 0.7)
                                        )
                                )
                                .frame(maxWidth: fitW * 0.88)
                                .position(x: fitW / 2.0, y: max(18, min(fitH - 18, yPx)))
                                .onTapGesture { store.selection = .text(t.id) }
                        }
                    }
                    .frame(width: fitW, height: fitH)
                    .background(Color.black)
                    .clipShape(RoundedRectangle(cornerRadius: 10, style: .continuous))
                    .overlay(
                        RoundedRectangle(cornerRadius: 10, style: .continuous)
                            .strokeBorder(Color.white.opacity(0.18), lineWidth: 1)
                    )
                }
                .frame(maxWidth: .infinity, maxHeight: .infinity)
            }
        }
        .padding(12)
        .liquidGlass(cornerRadius: 18, highlight: 0.22)
    }

    private func yGuideOverlay(width: CGFloat, height: CGFloat) -> some View {
        ZStack {
            ForEach([("+0.6", 0.20), ("0.0", 0.50), ("-0.6", 0.80)], id: \.0) { label, frac in
                let y = height * frac
                Path { p in
                    p.move(to: CGPoint(x: 0, y: y))
                    p.addLine(to: CGPoint(x: 16, y: y))
                }
                .stroke(Color.cyan.opacity(0.45), lineWidth: 1)
                Text(label)
                    .font(.system(size: 8, weight: .semibold, design: .monospaced))
                    .foregroundColor(Color.cyan.opacity(0.55))
                    .position(x: 28, y: y)
            }
        }
    }

    // MARK: - Selected Clip Inspector Card

    private var inspectorCard: some View {
        VStack(alignment: .leading, spacing: 10) {
            HStack {
                Image(systemName: "slider.horizontal.3")
                    .font(.system(size: 12, weight: .semibold))
                    .foregroundColor(styleAccent)
                Text("Chi tiết & Tinh chỉnh")
                    .font(.system(size: 12.5, weight: .bold, design: .rounded))
                    .foregroundColor(.white)
                Spacer()
                if store.hasUnsavedManualEdits {
                    Text("Đã chỉnh")
                        .font(.system(size: 9.5, weight: .bold, design: .rounded))
                        .foregroundColor(.green)
                        .padding(.horizontal, 6)
                        .padding(.vertical, 2)
                        .background(Capsule().fill(Color.green.opacity(0.16)))
                }
            }

            Divider().opacity(0.16)

            switch store.selection {
            case .none:
                VStack(alignment: .leading, spacing: 8) {
                    Text("Bấm chọn một khối A-Roll, B-Roll hoặc Text trên thanh timeline bên dưới để tinh chỉnh:")
                        .font(.system(size: 11.5))
                        .foregroundColor(.white.opacity(0.65))
                    VStack(alignment: .leading, spacing: 5) {
                        Label("Kéo 2 mép trái/phải để cắt ngắn/dài", systemImage: "arrow.left.and.right")
                        Label("Kéo thân B-Roll / Text để dời vị trí", systemImage: "hand.draw")
                        Label("Bấm Cắt (Cmd+B) để tách tại kim đỏ", systemImage: "scissors")
                        Label("Mọi chỉnh sửa tự đồng bộ vào JSON xuất CapCut", systemImage: "checkmark.seal")
                    }
                    .font(.system(size: 11))
                    .foregroundColor(.white.opacity(0.78))
                    Spacer()
                }

            case .video(let vid):
                if let clip = store.videos.first(where: { $0.id == vid }) {
                    videoInspector(clip: clip)
                }

            case .text(let tid):
                if let clip = store.texts.first(where: { $0.id == tid }) {
                    textInspector(clip: clip)
                }

            case .motion(let mid):
                if let clip = store.motions.first(where: { $0.id == mid }) {
                    motionInspector(clip: clip)
                }
            }
        }
        .padding(12)
        .liquidGlass(cornerRadius: 18, highlight: 0.22)
    }

    private func videoInspector(clip: DraftVideoClip) -> some View {
        VStack(alignment: .leading, spacing: 9) {
            HStack(spacing: 6) {
                Text(clip.isBRoll ? "B-ROLL" : "A-ROLL")
                    .font(.system(size: 9.5, weight: .heavy, design: .monospaced))
                    .foregroundColor(.white)
                    .padding(.horizontal, 6)
                    .padding(.vertical, 2)
                    .background(Capsule().fill(clip.isBRoll ? Color.cyan.opacity(0.75) : Color.blue.opacity(0.8)))
                if clip.manualLocked {
                    Label("Khóa tay", systemImage: "lock.fill")
                        .font(.system(size: 9.5, weight: .semibold))
                        .foregroundColor(.yellow)
                }
                Spacer()
            }

            Text(clip.fileName)
                .font(.system(size: 12, weight: .semibold, design: .rounded))
                .foregroundColor(.white)
                .lineLimit(2)

            VStack(alignment: .leading, spacing: 4) {
                infoRow("Timeline", "\(formatTime(clip.timelineStartMs)) → \(formatTime(clip.timelineEndMs))")
                infoRow("Thời lượng", String(format: "%.2fs", Double(clip.timelineDurationMs) / 1000.0))
                infoRow("Nguồn (In–Out)", "\(formatTime(clip.inMs)) → \(formatTime(clip.outMs))")
            }
            .padding(8)
            .background(RoundedRectangle(cornerRadius: 10).fill(Color.white.opacity(0.05)))

            // Precision nudge controls
            if clip.isBRoll {
                nudgeRow(title: "Dời vị trí", onMinus: {
                    store.moveVideo(id: clip.id, newStartMs: clip.timelineStartMs - 200)
                }, onPlus: {
                    store.moveVideo(id: clip.id, newStartMs: clip.timelineStartMs + 200)
                })
            }
            nudgeRow(title: "Mép trái (In)", onMinus: {
                store.trimVideoLeft(id: clip.id, deltaMs: -200)
            }, onPlus: {
                store.trimVideoLeft(id: clip.id, deltaMs: 200)
            })
            nudgeRow(title: "Mép phải (Out)", onMinus: {
                store.trimVideoRight(id: clip.id, deltaMs: -200)
            }, onPlus: {
                store.trimVideoRight(id: clip.id, deltaMs: 200)
            })

            Spacer()

            HStack(spacing: 8) {
                Button {
                    store.seek(toMs: clip.timelineStartMs)
                } label: {
                    Label("Nhảy tới đầu", systemImage: "arrow.left.to.line")
                        .font(.system(size: 11, weight: .medium))
                        .frame(maxWidth: .infinity)
                }
                .buttonStyle(.bordered)
                .controlSize(.small)

                Button(role: .destructive) {
                    store.deleteSelected()
                } label: {
                    Label("Xóa", systemImage: "trash")
                        .font(.system(size: 11, weight: .medium))
                }
                .buttonStyle(.bordered)
                .controlSize(.small)
            }
        }
    }

    private func textInspector(clip: DraftTextClip) -> some View {
        let textBinding = Binding<String>(
            get: { store.texts.first(where: { $0.id == clip.id })?.text ?? clip.text },
            set: { newVal in
                let curY = store.texts.first(where: { $0.id == clip.id })?.yPos ?? clip.yPos
                store.updateText(id: clip.id, text: newVal, yPos: curY)
            }
        )
        let yBinding = Binding<Double>(
            get: { store.texts.first(where: { $0.id == clip.id })?.yPos ?? clip.yPos },
            set: { newY in
                let curT = store.texts.first(where: { $0.id == clip.id })?.text ?? clip.text
                store.updateText(id: clip.id, text: curT, yPos: newY)
            }
        )

        return VStack(alignment: .leading, spacing: 9) {
            HStack(spacing: 6) {
                Text("TEXT")
                    .font(.system(size: 9.5, weight: .heavy, design: .monospaced))
                    .foregroundColor(.black)
                    .padding(.horizontal, 6)
                    .padding(.vertical, 2)
                    .background(Capsule().fill(Color.orange))
                Text(clip.archetype)
                    .font(.system(size: 10, design: .monospaced))
                    .foregroundColor(.white.opacity(0.65))
                    .lineLimit(1)
                Spacer()
            }

            TextField("Nội dung chữ...", text: textBinding, axis: .vertical)
                .textFieldStyle(.roundedBorder)
                .lineLimit(2...4)
                .font(.system(size: 12))

            VStack(alignment: .leading, spacing: 4) {
                HStack {
                    Text("Vị trí Y (CapCut)")
                        .font(.system(size: 10.5, weight: .semibold))
                        .foregroundColor(.white.opacity(0.75))
                    Spacer()
                    Text(String(format: "%+.2f", yBinding.wrappedValue))
                        .font(.system(size: 10.5, weight: .bold, design: .monospaced))
                        .foregroundColor(styleAccent)
                }
                Slider(value: yBinding, in: -0.72...0.72, step: 0.02)
                    .tint(styleAccent)
            }

            VStack(alignment: .leading, spacing: 4) {
                infoRow("Hiển thị", "\(formatTime(clip.startMs)) → \(formatTime(clip.endMs))")
                infoRow("Thời lượng", String(format: "%.2fs", Double(clip.durationMs) / 1000.0))
            }
            .padding(8)
            .background(RoundedRectangle(cornerRadius: 10).fill(Color.white.opacity(0.05)))

            nudgeRow(title: "Dời vị trí", onMinus: {
                store.moveText(id: clip.id, newStartMs: clip.startMs - 200)
            }, onPlus: {
                store.moveText(id: clip.id, newStartMs: clip.startMs + 200)
            })
            nudgeRow(title: "Độ dài", onMinus: {
                store.trimTextRight(id: clip.id, deltaMs: -200)
            }, onPlus: {
                store.trimTextRight(id: clip.id, deltaMs: 200)
            })

            Spacer()

            HStack(spacing: 8) {
                Button {
                    store.seek(toMs: clip.startMs + 100)
                } label: {
                    Label("Xem khung", systemImage: "eye")
                        .font(.system(size: 11, weight: .medium))
                        .frame(maxWidth: .infinity)
                }
                .buttonStyle(.bordered)
                .controlSize(.small)

                Button(role: .destructive) {
                    store.deleteSelected()
                } label: {
                    Label("Xóa", systemImage: "trash")
                        .font(.system(size: 11, weight: .medium))
                }
                .buttonStyle(.bordered)
                .controlSize(.small)
            }
        }
    }

    private func motionInspector(clip: DraftMotionClip) -> some View {
        VStack(alignment: .leading, spacing: 9) {
            Text("MOTION · \(clip.template.uppercased())")
                .font(.system(size: 9.5, weight: .heavy, design: .monospaced))
                .foregroundColor(.white)
                .padding(.horizontal, 6)
                .padding(.vertical, 2)
                .background(Capsule().fill(Color.purple.opacity(0.8)))

            Text(clip.title)
                .font(.system(size: 12, weight: .semibold))
                .foregroundColor(.white)

            VStack(alignment: .leading, spacing: 4) {
                infoRow("Hiển thị", "\(formatTime(clip.startMs)) → \(formatTime(clip.endMs))")
                infoRow("Thời lượng", String(format: "%.2fs", Double(clip.durationMs) / 1000.0))
            }
            .padding(8)
            .background(RoundedRectangle(cornerRadius: 10).fill(Color.white.opacity(0.05)))

            nudgeRow(title: "Dời vị trí", onMinus: {
                store.moveMotion(id: clip.id, newStartMs: clip.startMs - 200)
            }, onPlus: {
                store.moveMotion(id: clip.id, newStartMs: clip.startMs + 200)
            })
            nudgeRow(title: "Độ dài", onMinus: {
                store.trimMotionRight(id: clip.id, deltaMs: -200)
            }, onPlus: {
                store.trimMotionRight(id: clip.id, deltaMs: 200)
            })

            Spacer()

            Button(role: .destructive) {
                store.deleteSelected()
            } label: {
                Label("Xóa Motion", systemImage: "trash")
                    .font(.system(size: 11, weight: .medium))
                    .frame(maxWidth: .infinity)
            }
            .buttonStyle(.bordered)
            .controlSize(.small)
        }
    }

    private func infoRow(_ label: String, _ value: String) -> some View {
        HStack {
            Text(label)
                .font(.system(size: 10.5))
                .foregroundColor(.white.opacity(0.55))
            Spacer()
            Text(value)
                .font(.system(size: 10.5, weight: .semibold, design: .monospaced))
                .foregroundColor(.white.opacity(0.92))
        }
    }

    private func nudgeRow(title: String, onMinus: @escaping () -> Void, onPlus: @escaping () -> Void) -> some View {
        HStack(spacing: 6) {
            Text(title)
                .font(.system(size: 10.5))
                .foregroundColor(.white.opacity(0.75))
            Spacer()
            Button("-0.2s", action: onMinus)
                .buttonStyle(.bordered)
                .controlSize(.mini)
            Button("+0.2s", action: onPlus)
                .buttonStyle(.bordered)
                .controlSize(.mini)
        }
    }

    // MARK: - Playback & Edit Toolbar

    private var editorToolbar: some View {
        HStack(spacing: 10) {
            // Transport Controls
            HStack(spacing: 4) {
                Button {
                    store.pause()
                    store.seek(toMs: 0)
                } label: {
                    Image(systemName: "backward.end.fill")
                        .font(.system(size: 11))
                }
                .buttonStyle(.bordered)
                .controlSize(.small)
                .help("Về đầu timeline")

                Button {
                    store.step(deltaMs: -100)
                } label: {
                    Image(systemName: "gobackward")
                        .font(.system(size: 11))
                }
                .buttonStyle(.bordered)
                .controlSize(.small)
                .help("Lùi 0.1s")

                Button {
                    store.togglePlay()
                } label: {
                    Image(systemName: store.isPlaying ? "pause.fill" : "play.fill")
                        .font(.system(size: 12, weight: .bold))
                        .frame(width: 24)
                }
                .buttonStyle(.borderedProminent)
                .tint(styleAccent)
                .controlSize(.small)
                .keyboardShortcut(.space, modifiers: [])
                .help("Phát / Tạm dừng (Space)")

                Button {
                    store.step(deltaMs: 100)
                } label: {
                    Image(systemName: "goforward")
                        .font(.system(size: 11))
                }
                .buttonStyle(.bordered)
                .controlSize(.small)
                .help("Tiến 0.1s")
            }

            Divider().frame(height: 18).opacity(0.25)

            // Basic Edit Tools
            HStack(spacing: 5) {
                Button {
                    store.splitAtPlayhead()
                } label: {
                    Label("Cắt", systemImage: "scissors")
                        .font(.system(size: 11, weight: .semibold))
                }
                .buttonStyle(.bordered)
                .controlSize(.small)
                .keyboardShortcut("b", modifiers: .command)
                .help("Cắt đôi clip tại vị trí kim đỏ (Cmd+B)")

                Button {
                    store.deleteSelected()
                } label: {
                    Label("Xóa", systemImage: "trash")
                        .font(.system(size: 11, weight: .medium))
                }
                .buttonStyle(.bordered)
                .controlSize(.small)
                .disabled(store.selection == .none)

                Button {
                    store.repackARoll()
                } label: {
                    Label("Dồn A-Roll", systemImage: "arrow.left.and.right.righttriangle.left.righttriangle.right")
                        .font(.system(size: 11, weight: .medium))
                }
                .buttonStyle(.bordered)
                .controlSize(.small)
                .help("Xếp khít toàn bộ A-Roll không khe hở")

                Button {
                    store.undo()
                } label: {
                    Image(systemName: "arrow.uturn.backward")
                        .font(.system(size: 11))
                }
                .buttonStyle(.bordered)
                .controlSize(.small)
                .disabled(!store.canUndo)
                .keyboardShortcut("z", modifiers: .command)
                .help("Hoàn tác (Cmd+Z)")

                Button {
                    store.redo()
                } label: {
                    Image(systemName: "arrow.uturn.forward")
                        .font(.system(size: 11))
                }
                .buttonStyle(.bordered)
                .controlSize(.small)
                .disabled(!store.canRedo)
                .keyboardShortcut("z", modifiers: [.command, .shift])
                .help("Làm lại (Cmd+Shift+Z)")
            }

            Spacer()

            // Timeline Zoom
            HStack(spacing: 5) {
                Image(systemName: "minus.magnifyingglass")
                    .font(.system(size: 10))
                    .foregroundColor(.white.opacity(0.6))
                Slider(value: $store.pixelsPerSecond, in: 22...160)
                    .frame(width: 90)
                    .tint(styleAccent)
                Image(systemName: "plus.magnifyingglass")
                    .font(.system(size: 10))
                    .foregroundColor(.white.opacity(0.6))
            }

            Divider().frame(height: 18).opacity(0.25)

            // Direct Export to CapCut Button
            Button {
                store.pause()
                if let latest = store.exportJSONString() {
                    vm.aiResponseJSON = latest
                }
                vm.generateCapCutProject()
            } label: {
                Label("Xuất CapCut", systemImage: "film.stack")
                    .font(.system(size: 11.5, weight: .bold, design: .rounded))
            }
            .buttonStyle(.borderedProminent)
            .tint(Color(red: 0.16, green: 0.78, blue: 0.52))
            .controlSize(.small)
            .disabled(!vm.canGenerateProject)
        }
        .padding(.horizontal, 12)
        .padding(.vertical, 8)
    }

    // MARK: - Multi-Track Interactive Timeline

    private var multiTrackTimelineCard: some View {
        let totalW = max(760, xPos(forMs: store.totalDurationMs + 4000))
        let tracksTotalH = rulerHeight + motionTrackHeight + textTrackHeight + bRollTrackHeight + aRollTrackHeight + sfxTrackHeight + 24

        return HStack(spacing: 0) {
            // Fixed Left Track Headers
            VStack(spacing: 4) {
                Color.clear.frame(height: rulerHeight)
                trackLabel("MOTION", color: .purple, height: motionTrackHeight)
                trackLabel("TEXT", color: .orange, height: textTrackHeight)
                trackLabel("B-ROLL", color: .cyan, height: bRollTrackHeight)
                trackLabel("A-ROLL", color: .blue, height: aRollTrackHeight)
                trackLabel("SFX", color: .green, height: sfxTrackHeight)
                Spacer(minLength: 0)
            }
            .frame(width: trackHeaderWidth)
            .padding(.vertical, 6)
            .background(Color.black.opacity(0.25))

            Divider().opacity(0.2)

            // Horizontally Scrollable Tracks + Playhead
            ScrollView([.horizontal, .vertical], showsIndicators: true) {
                ZStack(alignment: .topLeading) {
                    VStack(alignment: .leading, spacing: 4) {
                        // 1. Interactive Time Ruler (click/drag to scrub!)
                        timeRulerView(totalWidth: totalW)
                            .frame(width: totalW, height: rulerHeight)

                        // 2. Motion Overlay Track
                        ZStack(alignment: .leading) {
                            trackLaneBackground(width: totalW, height: motionTrackHeight)
                            ForEach(store.motions) { m in
                                DraggableTimelineBlock(
                                    label: "\(m.template): \(m.title)",
                                    sublabel: String(format: "%.1fs", Double(m.durationMs) / 1000.0),
                                    startMs: m.startMs,
                                    durationMs: m.durationMs,
                                    pixelsPerSecond: store.pixelsPerSecond,
                                    height: motionTrackHeight - 4,
                                    fillColor: Color.purple.opacity(0.72),
                                    isSelected: store.selection == .motion(m.id),
                                    isLocked: m.manualLocked,
                                    allowMove: true,
                                    allowTrimLeft: false,
                                    allowTrimRight: true,
                                    onSelect: { store.selection = .motion(m.id) },
                                    onMoveCommit: { deltaMs in store.moveMotion(id: m.id, newStartMs: m.startMs + deltaMs) },
                                    onTrimLeftCommit: { _ in },
                                    onTrimRightCommit: { deltaMs in store.trimMotionRight(id: m.id, deltaMs: deltaMs) }
                                )
                            }
                        }
                        .frame(width: totalW, height: motionTrackHeight)

                        // 3. Text Track
                        ZStack(alignment: .leading) {
                            trackLaneBackground(width: totalW, height: textTrackHeight)
                            ForEach(store.texts) { t in
                                DraggableTimelineBlock(
                                    label: t.text.replacingOccurrences(of: "**", with: ""),
                                    sublabel: String(format: "Y %+.2f", t.yPos),
                                    startMs: t.startMs,
                                    durationMs: t.durationMs,
                                    pixelsPerSecond: store.pixelsPerSecond,
                                    height: textTrackHeight - 4,
                                    fillColor: Color.orange.opacity(0.78),
                                    isSelected: store.selection == .text(t.id),
                                    isLocked: t.manualLocked,
                                    allowMove: true,
                                    allowTrimLeft: true,
                                    allowTrimRight: true,
                                    onSelect: { store.selection = .text(t.id) },
                                    onMoveCommit: { deltaMs in store.moveText(id: t.id, newStartMs: t.startMs + deltaMs) },
                                    onTrimLeftCommit: { deltaMs in store.trimTextLeft(id: t.id, deltaMs: deltaMs) },
                                    onTrimRightCommit: { deltaMs in store.trimTextRight(id: t.id, deltaMs: deltaMs) }
                                )
                            }
                        }
                        .frame(width: totalW, height: textTrackHeight)

                        // 4. B-Roll Track
                        ZStack(alignment: .leading) {
                            trackLaneBackground(width: totalW, height: bRollTrackHeight)
                            ForEach(store.bRollClips) { b in
                                DraggableTimelineBlock(
                                    label: b.fileName,
                                    sublabel: "\(formatTime(b.inMs))–\(formatTime(b.outMs))",
                                    startMs: b.timelineStartMs,
                                    durationMs: b.timelineDurationMs,
                                    pixelsPerSecond: store.pixelsPerSecond,
                                    height: bRollTrackHeight - 4,
                                    fillColor: Color(red: 0.12, green: 0.68, blue: 0.82).opacity(0.84),
                                    isSelected: store.selection == .video(b.id),
                                    isLocked: b.manualLocked,
                                    allowMove: true,
                                    allowTrimLeft: true,
                                    allowTrimRight: true,
                                    onSelect: { store.selection = .video(b.id) },
                                    onMoveCommit: { deltaMs in store.moveVideo(id: b.id, newStartMs: b.timelineStartMs + deltaMs) },
                                    onTrimLeftCommit: { deltaMs in store.trimVideoLeft(id: b.id, deltaMs: deltaMs) },
                                    onTrimRightCommit: { deltaMs in store.trimVideoRight(id: b.id, deltaMs: deltaMs) }
                                )
                            }
                        }
                        .frame(width: totalW, height: bRollTrackHeight)

                        // 5. A-Roll Track
                        ZStack(alignment: .leading) {
                            trackLaneBackground(width: totalW, height: aRollTrackHeight)
                            ForEach(store.aRollClips) { a in
                                DraggableTimelineBlock(
                                    label: a.fileName,
                                    sublabel: "\(formatTime(a.inMs))–\(formatTime(a.outMs))",
                                    startMs: a.timelineStartMs,
                                    durationMs: a.timelineDurationMs,
                                    pixelsPerSecond: store.pixelsPerSecond,
                                    height: aRollTrackHeight - 4,
                                    fillColor: Color(red: 0.22, green: 0.45, blue: 0.92).opacity(0.86),
                                    isSelected: store.selection == .video(a.id),
                                    isLocked: a.manualLocked,
                                    allowMove: false,
                                    allowTrimLeft: true,
                                    allowTrimRight: true,
                                    onSelect: { store.selection = .video(a.id) },
                                    onMoveCommit: { _ in },
                                    onTrimLeftCommit: { deltaMs in store.trimVideoLeft(id: a.id, deltaMs: deltaMs) },
                                    onTrimRightCommit: { deltaMs in store.trimVideoRight(id: a.id, deltaMs: deltaMs) }
                                )
                            }
                        }
                        .frame(width: totalW, height: aRollTrackHeight)

                        // 6. SFX Markers Track
                        ZStack(alignment: .leading) {
                            trackLaneBackground(width: totalW, height: sfxTrackHeight)
                            ForEach(store.sfxEvents) { sfx in
                                HStack(spacing: 3) {
                                    Image(systemName: "waveform")
                                        .font(.system(size: 8))
                                    Text(sfx.sfxType)
                                        .font(.system(size: 8.5, weight: .semibold, design: .monospaced))
                                        .lineLimit(1)
                                }
                                .foregroundColor(.black)
                                .padding(.horizontal, 5)
                                .padding(.vertical, 2)
                                .background(Capsule().fill(Color.green.opacity(0.82)))
                                .offset(x: xPos(forMs: sfx.startMs))
                            }
                        }
                        .frame(width: totalW, height: sfxTrackHeight)
                    }
                    .padding(.vertical, 6)

                    // Playhead Needle
                    let px = xPos(forMs: store.playheadMs)
                    VStack(spacing: 0) {
                        Image(systemName: "arrowtriangle.down.fill")
                            .font(.system(size: 10))
                            .foregroundColor(.red)
                        Rectangle()
                            .fill(Color.red.opacity(0.95))
                            .frame(width: 1.6, height: tracksTotalH)
                    }
                    .offset(x: px - 5, y: 2)
                    .allowsHitTesting(false)
                }
                .frame(width: totalW, alignment: .topLeading)
            }
        }
        .clipShape(RoundedRectangle(cornerRadius: 16, style: .continuous))
        .liquidGlass(cornerRadius: 16, highlight: 0.22)
    }

    private func trackLabel(_ title: String, color: Color, height: CGFloat) -> some View {
        HStack(spacing: 5) {
            RoundedRectangle(cornerRadius: 2)
                .fill(color)
                .frame(width: 3, height: height * 0.55)
            Text(title)
                .font(.system(size: 9.5, weight: .bold, design: .monospaced))
                .foregroundColor(.white.opacity(0.78))
            Spacer()
        }
        .padding(.horizontal, 8)
        .frame(height: height)
    }

    private func trackLaneBackground(width: CGFloat, height: CGFloat) -> some View {
        RoundedRectangle(cornerRadius: 6, style: .continuous)
            .fill(Color.white.opacity(0.035))
            .overlay(
                RoundedRectangle(cornerRadius: 6, style: .continuous)
                    .strokeBorder(Color.white.opacity(0.06), lineWidth: 0.6)
            )
            .frame(width: width, height: height)
            .contentShape(Rectangle())
            .onTapGesture {
                store.selection = .none
            }
    }

    private func timeRulerView(totalWidth: CGFloat) -> some View {
        let stepSec: Int = store.pixelsPerSecond >= 90 ? 1 : (store.pixelsPerSecond >= 45 ? 2 : 5)
        let totalSec = max(10, (store.totalDurationMs + 4000) / 1000)

        return Canvas { ctx, size in
            for sec in stride(from: 0, through: totalSec, by: stepSec) {
                let x = CGFloat(sec) * store.pixelsPerSecond
                var path = Path()
                path.move(to: CGPoint(x: x, y: size.height - 9))
                path.addLine(to: CGPoint(x: x, y: size.height))
                ctx.stroke(path, with: .color(.white.opacity(0.45)), lineWidth: 1)

                let lbl = String(format: "%02d:%02d", sec / 60, sec % 60)
                ctx.draw(
                    Text(lbl).font(.system(size: 9, weight: .medium, design: .monospaced)).foregroundColor(.white.opacity(0.6)),
                    at: CGPoint(x: x + 16, y: 9)
                )
            }
        }
        .background(Color.white.opacity(0.04))
        .contentShape(Rectangle())
        .gesture(
            DragGesture(minimumDistance: 0)
                .onChanged { val in
                    store.pause()
                    store.seek(toMs: ms(forX: val.location.x))
                }
        )
    }
}

// MARK: - Interactive Draggable & Trimmable Timeline Block

private struct DraggableTimelineBlock: View {
    let label: String
    let sublabel: String
    let startMs: Int
    let durationMs: Int
    let pixelsPerSecond: CGFloat
    let height: CGFloat
    let fillColor: Color
    let isSelected: Bool
    let isLocked: Bool
    let allowMove: Bool
    let allowTrimLeft: Bool
    let allowTrimRight: Bool

    let onSelect: () -> Void
    let onMoveCommit: (Int) -> Void
    let onTrimLeftCommit: (Int) -> Void
    let onTrimRightCommit: (Int) -> Void

    @State private var moveOffsetPx: CGFloat = 0
    @State private var leftTrimPx: CGFloat = 0
    @State private var rightTrimPx: CGFloat = 0

    private var baseX: CGFloat {
        CGFloat(startMs) / 1000.0 * pixelsPerSecond
    }

    private var baseW: CGFloat {
        max(18, CGFloat(durationMs) / 1000.0 * pixelsPerSecond)
    }

    private func pxToMs(_ px: CGFloat) -> Int {
        Int((Double(px) / Double(pixelsPerSecond) * 1000.0).rounded())
    }

    var body: some View {
        let displayX = max(0, baseX + moveOffsetPx + leftTrimPx)
        let displayW = max(16, baseW - leftTrimPx + rightTrimPx)

        ZStack(alignment: .leading) {
            RoundedRectangle(cornerRadius: 6, style: .continuous)
                .fill(fillColor)
                .overlay(
                    RoundedRectangle(cornerRadius: 6, style: .continuous)
                        .strokeBorder(isSelected ? Color.white : Color.white.opacity(0.24), lineWidth: isSelected ? 1.8 : 0.7)
                )
                .shadow(color: isSelected ? fillColor.opacity(0.55) : .clear, radius: 6)

            // Clip Text Info
            VStack(alignment: .leading, spacing: 1) {
                HStack(spacing: 3) {
                    if isLocked {
                        Image(systemName: "lock.fill")
                            .font(.system(size: 8))
                            .foregroundColor(.yellow)
                    }
                    Text(label)
                        .font(.system(size: 10, weight: .bold, design: .rounded))
                        .foregroundColor(.white)
                        .lineLimit(1)
                }
                if height >= 34 && displayW >= 54 {
                    Text(sublabel)
                        .font(.system(size: 8.5, weight: .medium, design: .monospaced))
                        .foregroundColor(.white.opacity(0.8))
                        .lineLimit(1)
                }
            }
            .padding(.horizontal, 9)
            .allowsHitTesting(false)

            // Left Trim Handle
            if allowTrimLeft {
                HStack {
                    trimHandleView
                        .gesture(
                            DragGesture(minimumDistance: 1)
                                .onChanged { val in
                                    onSelect()
                                    leftTrimPx = min(baseW - 16, val.translation.width)
                                }
                                .onEnded { val in
                                    let dMs = pxToMs(min(baseW - 16, val.translation.width))
                                    leftTrimPx = 0
                                    if abs(dMs) >= 30 {
                                        onTrimLeftCommit(dMs)
                                    }
                                }
                        )
                    Spacer()
                }
            }

            // Right Trim Handle
            if allowTrimRight {
                HStack {
                    Spacer()
                    trimHandleView
                        .gesture(
                            DragGesture(minimumDistance: 1)
                                .onChanged { val in
                                    onSelect()
                                    rightTrimPx = max(-(baseW - 16), val.translation.width)
                                }
                                .onEnded { val in
                                    let dMs = pxToMs(max(-(baseW - 16), val.translation.width))
                                    rightTrimPx = 0
                                    if abs(dMs) >= 30 {
                                        onTrimRightCommit(dMs)
                                    }
                                }
                        )
                }
            }
        }
        .frame(width: displayW, height: height)
        .offset(x: displayX)
        .contentShape(Rectangle())
        .onTapGesture {
            onSelect()
        }
        .gesture(
            DragGesture(minimumDistance: 3)
                .onChanged { val in
                    guard allowMove else { return }
                    onSelect()
                    moveOffsetPx = max(-baseX, val.translation.width)
                }
                .onEnded { val in
                    guard allowMove else { return }
                    let dMs = pxToMs(max(-baseX, val.translation.width))
                    moveOffsetPx = 0
                    if abs(dMs) >= 30 {
                        onMoveCommit(dMs)
                    }
                }
        )
    }

    private var trimHandleView: some View {
        ZStack {
            Color.clear.frame(width: 10, height: height)
            RoundedRectangle(cornerRadius: 1.5)
                .fill(Color.white.opacity(isSelected ? 0.95 : 0.45))
                .frame(width: 3, height: height * 0.55)
        }
        .contentShape(Rectangle())
    }
}

private extension Color {
    static let amberOutline = Color.orange.opacity(0.55)
}
