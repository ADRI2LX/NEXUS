import Foundation

/// Main-thread session state. An authentication result can only authorize the
/// scene and request generation that initiated it.
struct LocalLockState {
    private(set) var enabled: Bool
    private var authorized = Set<String>()
    private var pending: [String: UUID] = [:]

    init(enabled: Bool) { self.enabled = enabled }

    mutating func setEnabled(_ value: Bool) {
        guard value != enabled else { return }
        enabled = value
        authorized.removeAll()
        pending.removeAll()
    }

    func locked(_ scene: String) -> Bool { enabled && !authorized.contains(scene) }

    mutating func begin(_ scene: String) -> UUID? {
        guard locked(scene), pending[scene] == nil else { return nil }
        let token = UUID()
        pending[scene] = token
        return token
    }

    mutating func finish(_ scene: String, token: UUID, success: Bool) -> Bool {
        guard enabled, pending[scene] == token else { return false }
        pending.removeValue(forKey: scene)
        if success { authorized.insert(scene) }
        return success
    }

    mutating func lockAll() {
        authorized.removeAll()
        pending.removeAll()
    }

    mutating func lock(_ scene: String) {
        authorized.remove(scene)
        pending.removeValue(forKey: scene)
    }
}
