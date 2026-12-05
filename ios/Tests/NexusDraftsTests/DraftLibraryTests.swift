import XCTest
@testable import NexusDrafts

final class DraftLibraryTests: XCTestCase {
    func testSharedFixture() throws {
        let root = URL(fileURLWithPath: #filePath).deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()
        let rows = try DraftLibrary.decodeBackup(DraftLibrary.read(root.appendingPathComponent("examples/mobile-drafts.json"), limit: DraftLibrary.maxBytes))
        XCTAssertEqual(rows.count, 2)
        XCTAssertEqual(rows.first?.title, "Éducation")
        XCTAssertTrue(rows.first?.body.contains("水") == true)
    }
    func testPersistenceAndBackupMerge() throws {
        let root = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: root) }
        let path = root.appendingPathComponent("drafts.json")
        var lib = try DraftLibrary(file: path)
        let id = try lib.save(title: "Éducation", body: "Maji")
        XCTAssertEqual(lib.search("education").first?.id, id)
        _ = try lib.save(id: id, title: "Éducation", body: "Water")
        lib = try DraftLibrary(file: path)
        XCTAssertEqual(lib.drafts.first?.body, "Water")
        let data = try lib.backup()
        XCTAssertEqual(try lib.restore(DraftLibrary.decodeBackup(data)), 0)
        let other = Data("{\"format\":\"nexus-drafts-v1\",\"drafts\":[{\"title\":\"Science\",\"body\":\"River\"}]}".utf8)
        XCTAssertEqual(try lib.restore(DraftLibrary.decodeBackup(other)), 1)
        XCTAssertThrowsError(try lib.restore([DraftEntry(title: "valid", body: "text"), DraftEntry(title: "", body: "bad")]))
        XCTAssertEqual(lib.drafts.count, 2)
        try lib.remove(id)
        XCTAssertEqual(try DraftLibrary(file: path).drafts.count, 1)
        XCTAssertThrowsError(try DraftLibrary.decodeBackup(Data("{\"format\":\"bad\",\"drafts\":[]}".utf8)))
    }
}
