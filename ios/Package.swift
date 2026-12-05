// swift-tools-version: 5.9
import PackageDescription
let package = Package(name: "NexusDrafts", platforms: [.iOS(.v16), .macOS(.v13)], products: [.library(name: "NexusDrafts", targets: ["NexusDrafts"])], targets: [
    .target(name: "NexusDrafts"),
    .testTarget(name: "NexusDraftsTests", dependencies: ["NexusDrafts"])
])
