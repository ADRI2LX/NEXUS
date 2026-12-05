import XCTest
import CryptoKit
@testable import NexusDrafts

final class ActiveDraftVaultTests: XCTestCase {
    func testMigrationPreservesIdentityAndOriginalAndPersistsEncryptedEdits() throws {
        let root = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: root) }
        let legacy = root.appendingPathComponent("drafts.json")
        var old = try DraftLibrary(file: legacy)
        let id = try old.save(title: "Science", body: "private marker 932718")
        let original = try Data(contentsOf: legacy)
        let key = SymmetricKey(size: .bits256)
        let path = ActiveDraftVault.fileForLegacy(legacy)
        let vault = ActiveDraftVault(file: path) { _ in key }
        var next = try old.migrate(to: vault)
        XCTAssertTrue(next.isEncrypted)
        XCTAssertEqual(next.drafts, old.drafts)
        XCTAssertEqual(try Data(contentsOf: legacy), original)
        XCTAssertThrowsError(try old.save(title: "Stale", body: "plaintext write"))
        XCTAssertThrowsError(try old.migrate(to: vault))
        var stale = next
        _ = try next.save(id: id, title: "Revised", body: "encrypted update")
        XCTAssertThrowsError(try stale.save(id: id, title: "Stale", body: "lost update"))
        XCTAssertEqual(try DraftLibrary(encrypted: vault).drafts, next.drafts)
        let ciphertext = try Data(contentsOf: path)
        XCTAssertNil(ciphertext.range(of: Data("encrypted update".utf8)))
        XCTAssertEqual(try Data(contentsOf: legacy), original)
        XCTAssertEqual(try DraftLibrary.decodeBackup(next.backup()).first?.body, "encrypted update")
    }

    func testWrongKeyAndTamperFailClosed() throws {
        let root = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: root) }
        let legacy = root.appendingPathComponent("drafts.json")
        var old = try DraftLibrary(file: legacy)
        _ = try old.save(title: "Title", body: "Evidence")
        let path = ActiveDraftVault.fileForLegacy(legacy)
        let key = SymmetricKey(size: .bits256)
        let vault = ActiveDraftVault(file: path) { _ in key }
        _ = try old.migrate(to: vault)
        XCTAssertThrowsError(try DraftLibrary(encrypted: ActiveDraftVault(file: path) { _ in SymmetricKey(size: .bits256) }))
        var data = try Data(contentsOf: path)
        data[data.count - 1] ^= 1
        try data.write(to: path)
        XCTAssertThrowsError(try DraftLibrary(encrypted: vault))
        XCTAssertThrowsError(try old.migrate(to: vault))
    }

    func testFailedKeyMigrationPreservesPlaintextAndDoesNotPublish() throws {
        let root = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: root) }
        let legacy = root.appendingPathComponent("drafts.json")
        var old = try DraftLibrary(file: legacy)
        _ = try old.save(title: "Title", body: "Evidence")
        let original = try Data(contentsOf: legacy)
        let path = ActiveDraftVault.fileForLegacy(legacy)
        let vault = ActiveDraftVault(file: path) { _ in throw DeviceRecoveryError.unavailable }
        XCTAssertThrowsError(try old.migrate(to: vault))
        XCTAssertFalse(FileManager.default.fileExists(atPath: path.path))
        XCTAssertEqual(try Data(contentsOf: legacy), original)
    }
}
