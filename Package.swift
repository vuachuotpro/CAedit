// swift-tools-version: 5.9
import PackageDescription

let package = Package(
    name: "CapcutAutoEdit",
    platforms: [
        .macOS(.v13)
    ],
    products: [
        .executable(name: "CapcutAutoEdit", targets: ["CapcutAutoEdit"])
    ],
    targets: [
        .executableTarget(
            name: "CapcutAutoEdit",
            path: "Sources/CapcutAutoEdit"
        )
    ]
)
