import AppKit
import SwiftUI

final class AppDelegate: NSObject, NSApplicationDelegate {
    func applicationDidFinishLaunching(_ notification: Notification) {
        NSApp.setActivationPolicy(.regular)
        NSApp.appearance = NSAppearance(named: .darkAqua)
        NSApp.activate(ignoringOtherApps: true)
        DispatchQueue.main.async {
            for win in NSApp.windows {
                win.styleMask.insert(.fullSizeContentView)
                win.titlebarAppearsTransparent = true
                win.titleVisibility = .hidden
                win.isMovableByWindowBackground = true
                win.backgroundColor = .clear
            }
        }
    }

    /// Cleanly terminate CAedit when the user closes the main window (fixes macOS Dock stuck-closed bug!).
    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool {
        return true
    }

    /// If minimized or hidden and the user clicks the Dock icon, immediately bring the window back to front.
    func applicationShouldHandleReopen(_ sender: NSApplication, hasVisibleWindows flag: Bool) -> Bool {
        if !flag {
            for win in sender.windows {
                win.makeKeyAndOrderFront(self)
            }
        }
        sender.activate(ignoringOtherApps: true)
        return true
    }
}

@main
struct CapcutAutoEditApp: App {
    @NSApplicationDelegateAdaptor(AppDelegate.self) var appDelegate
    @StateObject private var vm = AppViewModel()

    var body: some Scene {
        WindowGroup {
            ContentView(vm: vm)
                .frame(minWidth: 960, idealWidth: 1060, minHeight: 540, idealHeight: 620)
        }
        .defaultSize(width: 1060, height: 620)
        .windowStyle(.hiddenTitleBar)
        .commands {
            CommandMenu("CapCut") {
                Button(vm.t("Lùi về Database trước đó (Rollback)", "Rollback Previous CapCut Database")) {
                    vm.restoreLatestCapCutBackup()
                }
                .keyboardShortcut("z", modifiers: [.command, .shift])
                .disabled(vm.availableDBBackups.isEmpty || vm.isRunning)

                Menu(vm.t("Khôi phục từ bản sao lưu...", "Restore from Backup...")) {
                    if vm.availableDBBackups.isEmpty {
                        Text(vm.t("Chưa có bản sao lưu nào", "No backups available"))
                    } else {
                        ForEach(vm.availableDBBackups) { item in
                            Button(item.displayName) {
                                vm.restoreCapCutDatabase(from: item)
                            }
                        }
                    }
                }
                .disabled(vm.isRunning)

                Divider()

                Button(vm.t("Mở ứng dụng CapCut", "Open CapCut Desktop")) {
                    vm.openCapCutApp()
                }

                Button(vm.t("Mở thư mục dự án CapCut", "Open CapCut Drafts Folder")) {
                    vm.openCapCutProjectsFolder()
                }

                Divider()

                Button(vm.t("Mở thư mục dữ liệu chung (Documents/CAedit_Data)", "Open Shared Data Folder (Documents/CAedit_Data)")) {
                    NSWorkspace.shared.open(vm.caeditDataRootURL)
                }
            }
        }
    }
}
