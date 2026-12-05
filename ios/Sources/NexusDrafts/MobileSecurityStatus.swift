import Foundation

/// Metadata only: no reading or decrypting documents, or querying Keychain secrets.
struct MobileSecurityStatus {
    static func fileState(_ url: URL) -> String {
        do {
            let info = try FileManager.default.attributesOfItem(atPath: url.path)
            guard info[.type] as? FileAttributeType == .typeRegular else { return "not_regular" }
            guard let size = info[.size] as? NSNumber else { return "unavailable" }
            return size.int64Value == 0 ? "empty" : "present_unverified"
        } catch {
            let issue = error as NSError
            if issue.domain == NSCocoaErrorDomain,
               [NSFileNoSuchFileError, NSFileReadNoSuchFileError].contains(issue.code) {
                return "missing"
            }
            return "unavailable"
        }
    }

    static func report(selected: Bool, localAuth: Bool, deviceAuth: Bool, active: URL,
                       legacy: URL, recovery: URL) -> [String: String] {
        [
            "schema": "1",
            "scope": "local_configuration_and_file_metadata",
            "active_mode": selected ? "encrypted_selected" : "standard",
            "active_file": fileState(active),
            "legacy_file": fileState(legacy),
            "recovery_file": fileState(recovery),
            "interface_lock": localAuth ? "enabled" : "disabled",
            "device_credential": deviceAuth ? "available" : "not_configured_or_unavailable",
            "key_validation": "not_performed",
            "signed_library_encryption": "not_implemented",
            "backup_verification": "not_performed",
            "production_certified": "false"
        ]
    }
}
