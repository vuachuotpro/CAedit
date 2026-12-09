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
                .frame(minWidth: 820, idealWidth: 900, minHeight: 500, idealHeight: 550)
        }
        .defaultSize(width: 900, height: 550)
        .windowStyle(.hiddenTitleBar)
        .commands {
            CommandMenu("CapCut") {
                Button("Lùi về Database trước đó (Rollback)") {
                    vm.restoreLatestCapCutBackup()
                }
                .keyboardShortcut("z", modifiers: [.command, .shift])
                .disabled(vm.availableDBBackups.isEmpty || vm.isRunning)

                Menu("Khôi phục từ bản sao lưu...") {
                    if vm.availableDBBackups.isEmpty {
                        Text("Chưa có bản sao lưu nào")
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

                Button("Mở ứng dụng CapCut") {
                    vm.openCapCutApp()
                }

                Button("Mở thư mục dự án CapCut") {
                    vm.openCapCutProjectsFolder()
                }

                Divider()

                Button("Mở thư mục dữ liệu chung (Documents/CAedit_Data)") {
                    NSWorkspace.shared.open(vm.caeditDataRootURL)
                }
            }
        }
    }
}
