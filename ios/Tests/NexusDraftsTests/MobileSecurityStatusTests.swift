import XCTest
@testable import NexusDrafts

final class MobileSecurityStatusTests: XCTestCase {
    func testMissingEncryptedFileDoesNotClaimVerifiedProtection() throws {
        let root = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        try FileManager.default.createDirectory(at: root, withIntermediateDirectories: true)
        defer { try? FileManager.default.removeItem(at: root) }
        let legacy = root.appendingPathComponent("private-path-marker")
        try Data([1]).write(to: legacy)
        let report = MobileSecurityStatus.report(selected: true, localAuth: false, deviceAuth: true,
            active: root.appendingPathComponent("missing"), legacy: legacy, recovery: root.appendingPathComponent("recovery"))
        XCTAssertEqual(report["active_mode"], "encrypted_selected")
        XCTAssertEqual(report["active_file"], "missing")
        XCTAssertEqual(report["legacy_file"], "present_unverified")
        XCTAssertEqual(report["key_validation"], "not_performed")
        XCTAssertEqual(report["production_certified"], "false")
        XCTAssertFalse(report.description.contains("private-path-marker"))
    }
    func testEmptyAndNonregularAreNotVerifiedFiles() throws {
        let root = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        try FileManager.default.createDirectory(at: root, withIntermediateDirectories: true)
        defer { try? FileManager.default.removeItem(at: root) }
        let empty = root.appendingPathComponent("empty")
        try Data().write(to: empty)
        XCTAssertEqual(MobileSecurityStatus.fileState(empty), "empty")
        XCTAssertEqual(MobileSecurityStatus.fileState(root), "not_regular")
    }
}
