import XCTest
import CryptoKit
@testable import NexusDrafts

final class DeviceDraftCipherTests: XCTestCase {
    func testRoundTripAndRandomNonce() throws {
        let key = SymmetricKey(size: .bits256)
        let data = try JSONEncoder().encode(DraftBackup(drafts: [DraftEntry(title: "Éducation", body: "Maji 水")]))
        let first = try DeviceDraftCipher.seal(data, key: key)
        let second = try DeviceDraftCipher.seal(data, key: key)
        XCTAssertNotEqual(first, second)
        XCTAssertNotEqual(first[8..<20], second[8..<20])
        XCTAssertEqual(try DeviceDraftCipher.open(first, key: key), data)
        XCTAssertEqual(try DraftLibrary.decodeBackup(DeviceDraftCipher.open(first, key: key)).first?.body, "Maji 水")
    }

    func testRejectsWrongKeyTamperingAndTruncation() throws {
        let key = SymmetricKey(size: .bits256)
        let data = try DeviceDraftCipher.seal(Data("private research".utf8), key: key)
        XCTAssertThrowsError(try DeviceDraftCipher.open(data, key: SymmetricKey(size: .bits256)))
        for index in [0, 8, data.count - 1] {
            var changed = data
            changed[index] ^= 1
            XCTAssertThrowsError(try DeviceDraftCipher.open(changed, key: key))
        }
        XCTAssertThrowsError(try DeviceDraftCipher.open(Data(data.dropLast()), key: key))
    }

    func testRejectsInvalidSizeAndKeyLength() throws {
        let key = SymmetricKey(size: .bits256)
        XCTAssertThrowsError(try DeviceDraftCipher.seal(Data(), key: key))
        XCTAssertThrowsError(try DeviceDraftCipher.seal(Data(count: DraftLibrary.maxBytes + 1), key: key))
        XCTAssertThrowsError(try DeviceDraftCipher.seal(Data([1]), key: SymmetricKey(size: .bits128)))
    }
}
