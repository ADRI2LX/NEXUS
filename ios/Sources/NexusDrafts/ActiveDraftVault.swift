import Foundation
import CryptoKit
import Security

/// Whole-library encrypted persistence, separate from the portable draft backup.
/// The caller supplies a key provider. On iOS production it uses Keychain.
public final class ActiveDraftVault {
    private static let mutex = NSLock()
    private static let magic = Data("NXACT001".utf8)
    static let maxPlain = 40 * 1024 * 1024
    private static let maxEnvelope = maxPlain + 36
    let file: URL
    private let key: (Bool) throws -> SymmetricKey

    public init(file: URL, key: @escaping (Bool) throws -> SymmetricKey) {
        self.file = file
        self.key = key
    }

    public static func fileForLegacy(_ file: URL) -> URL {
        file.deletingLastPathComponent().appendingPathComponent("drafts-active.nxd")
    }

    private func decrypt(_ envelope: Data, key: SymmetricKey) throws -> Data {
        guard key.bitCount == 256, envelope.count > 36,
              envelope.count <= Self.maxEnvelope,
              envelope.prefix(8) == Self.magic else { throw DeviceRecoveryError.invalid }
        let box = try AES.GCM.SealedBox(combined: Data(envelope.dropFirst(8)))
        return try AES.GCM.open(box, using: key, authenticating: Self.magic)
    }

    // An opaque ciphertext digest detects competing writers without retaining
    // an additional full-sized ciphertext buffer in the library model.
    func read() throws -> (Data, Data) {
        Self.mutex.lock()
        defer { Self.mutex.unlock() }
        let envelope = try DraftLibrary.read(file, limit: Self.maxEnvelope)
        let plain = try decrypt(envelope, key: key(false))
        return (plain, Data(SHA256.hash(data: envelope)))
    }

    func write(_ data: Data, expected: Data?) throws -> Data {
        Self.mutex.lock()
        defer { Self.mutex.unlock() }
        guard !data.isEmpty, data.count <= Self.maxPlain else { throw DraftError.tooLarge }
        let fm = FileManager.default
        if let expected {
            let current = try DraftLibrary.read(file, limit: Self.maxEnvelope)
            guard Data(SHA256.hash(data: current)) == expected else { throw DraftError.conflict }
        } else {
            guard !fm.fileExists(atPath: file.path) else { throw DraftError.conflict }
        }
        let secret = try key(expected == nil)
        guard secret.bitCount == 256 else { throw DeviceRecoveryError.invalid }
        let sealed = try AES.GCM.seal(data, using: secret, authenticating: Self.magic)
        guard let combined = sealed.combined else { throw DeviceRecoveryError.invalid }
        let envelope = Self.magic + combined
        guard try decrypt(envelope, key: secret) == data else { throw DeviceRecoveryError.publication }
        let parent = file.deletingLastPathComponent()
        try fm.createDirectory(at: parent, withIntermediateDirectories: true)
        // The temporary file contains ciphertext only. Use a no-overwrite link
        // for creation, and atomic replacement for an existing revision.
        let staged = parent.appendingPathComponent(".active-" + UUID().uuidString)
        defer { try? fm.removeItem(at: staged) }
        #if os(iOS)
        try envelope.write(to: staged, options: [.atomic, .completeFileProtection])
        var local = staged
        var values = URLResourceValues()
        values.isExcludedFromBackup = true
        try local.setResourceValues(values)
        #else
        try envelope.write(to: staged, options: .atomic)
        #endif
        guard try DraftLibrary.read(staged, limit: Self.maxEnvelope) == envelope else {
            throw DeviceRecoveryError.publication
        }
        if expected == nil {
            try fm.linkItem(at: staged, to: file)
        } else {
            _ = try fm.replaceItemAt(file, withItemAt: staged, backupItemName: nil,
                                     options: [.usingNewMetadataOnly])
        }
        return Data(SHA256.hash(data: envelope))
    }
}

#if os(iOS)
extension ActiveDraftVault {
    public static func onDevice(legacy: URL) -> ActiveDraftVault {
        let file = fileForLegacy(legacy)
        return ActiveDraftVault(file: file) { create in
            let query: [String: Any] = [
                kSecClass as String: kSecClassGenericPassword,
                kSecAttrService as String: "org.nexus.local.ios.active-drafts.v1",
                kSecAttrAccount as String: "active-drafts",
                kSecAttrSynchronizable as String: false
            ]
            var lookup = query
            lookup[kSecReturnData as String] = true
            lookup[kSecMatchLimit as String] = kSecMatchLimitOne
            var result: CFTypeRef?
            let status = SecItemCopyMatching(lookup as CFDictionary, &result)
            if status == errSecSuccess {
                guard let bytes = result as? Data, bytes.count == 32 else { throw DeviceRecoveryError.unavailable }
                return SymmetricKey(data: bytes)
            }
            guard status == errSecItemNotFound, create,
                  !FileManager.default.fileExists(atPath: file.path) else { throw DeviceRecoveryError.unavailable }
            let secret = SymmetricKey(size: .bits256)
            var item = query
            item[kSecAttrAccessible as String] = kSecAttrAccessibleWhenUnlockedThisDeviceOnly
            item[kSecValueData as String] = secret.withUnsafeBytes { Data($0) }
            guard SecItemAdd(item as CFDictionary, nil) == errSecSuccess else {
                throw DeviceRecoveryError.unavailable
            }
            return secret
        }
    }
}
#endif
