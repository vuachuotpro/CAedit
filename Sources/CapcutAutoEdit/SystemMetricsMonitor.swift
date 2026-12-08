import Darwin
import Foundation
import IOKit

/// Lightweight native macOS hardware telemetry monitor (ZERO sudo, ZERO subprocesses).
/// Reads CPU% via Mach `host_processor_info`, RAM% via `host_statistics64`,
/// and total system power (W) via IOKit `AppleSmartBattery` `PowerTelemetryData.SystemLoad`.
@MainActor
final class SystemMetricsMonitor: ObservableObject {
    @Published var cpuPercent: Int = 0
    @Published var gpuPercent: Int = 0
    @Published var ramPercent: Int = 0
    @Published var powerWatts: Int? = nil

    private var timer: Timer?
    private var prevCPUInfo: processor_info_array_t?
    private var prevCPUInfoCount: mach_msg_type_number_t = 0
    private var gpuHistory: [Int] = []

    func start() {
        sample()
        timer?.invalidate()
        timer = Timer.scheduledTimer(withTimeInterval: 2.5, repeats: true) { [weak self] _ in
            Task { @MainActor [weak self] in
                self?.sample()
            }
        }
    }

    func stop() {
        timer?.invalidate()
        timer = nil
    }

    deinit {
        if let prev = prevCPUInfo {
            let size = vm_size_t(MemoryLayout<integer_t>.stride * Int(prevCPUInfoCount))
            vm_deallocate(mach_task_self_, vm_address_t(bitPattern: prev), size)
        }
    }

    private func sample() {
        if let cpu = readCPUPercent(), cpu != cpuPercent {
            cpuPercent = cpu
        }
        let rawGpu = readGPUPercent()
        gpuHistory.append(rawGpu)
        if gpuHistory.count > 3 { gpuHistory.removeFirst() }
        let gpu = Int((Double(gpuHistory.reduce(0, +)) / Double(gpuHistory.count)).rounded())
        if gpu != gpuPercent { gpuPercent = gpu }
        let ram = readRAMPercent()
        if ram != ramPercent { ramPercent = ram }
        let pw = readSystemPowerWatts()
        if pw != powerWatts { powerWatts = pw }
    }

    // MARK: - GPU % (IOKit IOAccelerator PerformanceStatistics)

    private func readGPUPercent() -> Int {
        var iterator: io_iterator_t = 0
        guard IOServiceGetMatchingServices(kIOMainPortDefault, IOServiceMatching("IOAccelerator"), &iterator) == KERN_SUCCESS else {
            return 0
        }
        defer { IOObjectRelease(iterator) }

        var maxUtil = 0
        var service = IOIteratorNext(iterator)
        while service != 0 {
            if let stats = IORegistryEntryCreateCFProperty(service, "PerformanceStatistics" as CFString, kCFAllocatorDefault, 0)?.takeRetainedValue() as? [String: Any] {
                if let util = (stats["Device Utilization %"] as? NSNumber)?.intValue {
                    maxUtil = max(maxUtil, util)
                } else if let util = (stats["Renderer Utilization %"] as? NSNumber)?.intValue {
                    maxUtil = max(maxUtil, util)
                }
            }
            IOObjectRelease(service)
            service = IOIteratorNext(iterator)
        }
        return max(0, min(100, maxUtil))
    }

    // MARK: - CPU % (Mach host_processor_info)

    private func readCPUPercent() -> Int? {
        var numCPUs: natural_t = 0
        var cpuInfo: processor_info_array_t?
        var numCPUInfo: mach_msg_type_number_t = 0

        let res = host_processor_info(
            mach_host_self(),
            PROCESSOR_CPU_LOAD_INFO,
            &numCPUs,
            &cpuInfo,
            &numCPUInfo
        )
        guard res == KERN_SUCCESS, let curInfo = cpuInfo else { return nil }

        var resultPct: Int? = nil
        if let prev = prevCPUInfo {
            var totalInUse: Double = 0
            var totalTicks: Double = 0
            for i in 0..<Int(numCPUs) {
                let base = Int(CPU_STATE_MAX) * i
                let user = Double(curInfo[base + Int(CPU_STATE_USER)] - prev[base + Int(CPU_STATE_USER)])
                let sys  = Double(curInfo[base + Int(CPU_STATE_SYSTEM)] - prev[base + Int(CPU_STATE_SYSTEM)])
                let nice = Double(curInfo[base + Int(CPU_STATE_NICE)] - prev[base + Int(CPU_STATE_NICE)])
                let idle = Double(curInfo[base + Int(CPU_STATE_IDLE)] - prev[base + Int(CPU_STATE_IDLE)])
                let inUse = max(0, user + sys + nice)
                let all = inUse + max(0, idle)
                totalInUse += inUse
                totalTicks += all
            }
            if totalTicks > 0 {
                resultPct = max(0, min(100, Int(((totalInUse / totalTicks) * 100.0).rounded())))
            }
            let prevSize = vm_size_t(MemoryLayout<integer_t>.stride * Int(prevCPUInfoCount))
            vm_deallocate(mach_task_self_, vm_address_t(bitPattern: prev), prevSize)
        }

        prevCPUInfo = curInfo
        prevCPUInfoCount = numCPUInfo
        return resultPct
    }

    // MARK: - RAM % (Mach host_statistics64)

    private func readRAMPercent() -> Int {
        var stats = vm_statistics64()
        var count = mach_msg_type_number_t(MemoryLayout<vm_statistics64_data_t>.stride / MemoryLayout<integer_t>.stride)
        let kr = withUnsafeMutablePointer(to: &stats) { ptr in
            ptr.withMemoryRebound(to: integer_t.self, capacity: Int(count)) { intPtr in
                host_statistics64(mach_host_self(), HOST_VM_INFO64, intPtr, &count)
            }
        }
        guard kr == KERN_SUCCESS else { return 0 }

        var pageSize: vm_size_t = 0
        host_page_size(mach_host_self(), &pageSize)
        let ps = UInt64(pageSize)
        // Exact macOS Activity Monitor "Memory Used" formula:
        // App Memory (internal - purgeable) + Wired + Compressed
        let internalPages = UInt64(stats.internal_page_count)
        let purgeablePages = UInt64(stats.purgeable_count)
        let appPages = internalPages > purgeablePages ? (internalPages - purgeablePages) : 0
        let usedBytes = (appPages + UInt64(stats.wire_count) + UInt64(stats.compressor_page_count)) * ps
        let totalBytes = ProcessInfo.processInfo.physicalMemory
        guard totalBytes > 0 else { return 0 }
        return max(0, min(100, Int(((Double(usedBytes) / Double(totalBytes)) * 100.0).rounded())))
    }

    // MARK: - System Power (W) via IOKit AppleSmartBattery

    private func readSystemPowerWatts() -> Int? {
        let service = IOServiceGetMatchingService(kIOMainPortDefault, IOServiceMatching("AppleSmartBattery"))
        guard service != 0 else { return nil }
        defer { IOObjectRelease(service) }

        if let prop = IORegistryEntryCreateCFProperty(service, "PowerTelemetryData" as CFString, kCFAllocatorDefault, 0)?.takeRetainedValue() as? [String: Any] {
            if let loadMw = (prop["SystemLoad"] as? NSNumber)?.doubleValue, loadMw > 0 {
                return max(1, Int((loadMw / 1000.0).rounded()))
            }
            if let inMw = (prop["SystemPowerIn"] as? NSNumber)?.doubleValue, inMw > 0 {
                return max(1, Int((inMw / 1000.0).rounded()))
            }
        }

        // Fallback: Voltage (mV) * |InstantAmperage| (mA)
        if let vNum = IORegistryEntryCreateCFProperty(service, "Voltage" as CFString, kCFAllocatorDefault, 0)?.takeRetainedValue() as? NSNumber,
           let aNum = IORegistryEntryCreateCFProperty(service, "InstantAmperage" as CFString, kCFAllocatorDefault, 0)?.takeRetainedValue() as? NSNumber {
            let mv = vNum.doubleValue
            let ma = abs(Double(Int64(bitPattern: aNum.uint64Value)))
            let watts = (mv * ma) / 1_000_000.0
            if watts > 0.5 && watts < 300.0 {
                return Int(watts.rounded())
            }
        }
        return nil
    }
}
