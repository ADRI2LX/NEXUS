import Foundation
import CryptoKit
import Security

public enum DeviceRecoveryError: Error, LocalizedError {
    case invalid, unavailable, publication
    public var errorDescription: String? {
        switch self {
        case .invalid: return "Invalid encrypted device recovery copy."
        case .unavailable: return "Device recovery key unavailable."
        case .publication: return "Device recovery copy could not be verified."
        }
    }
}

// Portable envelope codec only. The device key is never included in an export.
public enum DeviceDraftCipher {
    private static let magic = Data("NXDRFT01".utf8)
    public static let maxEnvelope = DraftLibrary.maxBytes + 8 + 12 + 16

    public static func seal(_ data: Data, key: SymmetricKey) throws -> Data {
        guard !data.isEmpty, data.count <= DraftLibrary.maxBytes, key.bitCount == 256 else {
            throw DeviceRecoveryError.invalid
        }
        let sealed = try AES.GCM.seal(data, using: key, authenticating: magic)
        guard let combined = sealed.combined else { throw DeviceRecoveryError.invalid }
        return magic + combined
    }

    public static func open(_ envelope: Data, key: SymmetricKey) throws -> Data {
        guard envelope.count > 36, envelope.count <= maxEnvelope,
              envelope.prefix(magic.count) == magic, key.bitCount == 256 else {
            throw DeviceRecoveryError.invalid
        }
        let box = try AES.GCM.SealedBox(combined: Data(envelope.dropFirst(magic.count)))
        return try AES.GCM.open(box, using: key, authenticating: magic)
    }
}

#if os(iOS)
// App-scoped Keychain secret, accessible only while the device is unlocked.
// Not a Secure Enclave key, and not a backup that can migrate to another device.
public final class DeviceDraftVault {
    private static let mutex = NSLock()
    private static let service = "org.nexus.local.ios.draft-recovery.v1"
    private let directory: URL
    private var file: URL { directory.appendingPathComponent("draft-recovery.nxd") }

    public init() throws {
        let root = try FileManager.default.url(for: .applicationSupportDirectory, in: .userDomainMask, appropriateFor: nil, create: true)
        directory = root.appendingPathComponent("Nexus/DeviceRecovery", isDirectory: true)
    }

    private func query() -> [String: Any] {
        [kSecClass as String: kSecClassGenericPassword,
         kSecAttrService as String: Self.service,
         kSecAttrAccount as String: "draft-recovery",
         kSecAttrSynchronizable as String: false]
    }

    private func key(create: Bool) throws -> SymmetricKey {
        var lookup = query()
        lookup[kSecReturnData as String] = true
        lookup[kSecMatchLimit as String] = kSecMatchLimitOne
        var result: CFTypeRef?
        let status = SecItemCopyMatching(lookup as CFDictionary, &result)
        if status == errSecSuccess {
            guard let bytes = result as? Data, bytes.count == 32 else { throw DeviceRecoveryError.unavailable }
            return SymmetricKey(data: bytes)
        }
        // Never silently regenerate a missing key for an existing recovery copy.
        guard status == errSecItemNotFound, create,
              !FileManager.default.fileExists(atPath: file.path) else { throw DeviceRecoveryError.unavailable }
        let generated = SymmetricKey(size: .bits256)
        var item = query()
        item[kSecAttrAccessible as String] = kSecAttrAccessibleWhenUnlockedThisDeviceOnly
        item[kSecValueData as String] = generated.withUnsafeBytes { Data($0) }
        let added = SecItemAdd(item as CFDictionary, nil)
        if added == errSecDuplicateItem { return try key(create: false) }
        guard added == errSecSuccess else { throw DeviceRecoveryError.unavailable }
        return generated
    }

    public func save(_ data: Data) throws -> Int {
        Self.mutex.lock()
        defer { Self.mutex.unlock() }
        let entries = try DraftLibrary.decodeBackup(data)
        try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true,
                                                attributes: [.protectionKey: FileProtectionType.complete])
        // Exclude the device-specific copy from ordinary system backups.
        var localDirectory = directory
        var values = URLResourceValues()
        values.isExcludedFromBackup = true
        try localDirectory.setResourceValues(values)
        let secret = try key(create: true)
        let envelope = try DeviceDraftCipher.seal(data, key: secret)
        guard try DeviceDraftCipher.open(envelope, key: secret) == data else {
            throw DeviceRecoveryError.publication
        }
        try envelope.write(to: file, options: [.atomic, .completeFileProtection])
        guard try DraftLibrary.read(file, limit: DeviceDraftCipher.maxEnvelope) == envelope else {
            throw DeviceRecoveryError.publication
        }
        return entries.count
    }

    public func restore() throws -> [DraftEntry] {
        Self.mutex.lock()
        defer { Self.mutex.unlock() }
        let envelope = try DraftLibrary.read(file, limit: DeviceDraftCipher.maxEnvelope)
        return try DraftLibrary.decodeBackup(DeviceDraftCipher.open(envelope, key: key(create: false)))
    }
}
#endif
