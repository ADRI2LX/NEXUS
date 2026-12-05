import UIKit
import LocalAuthentication

/// Best-effort window privacy and optional local reauthentication.
/// All state and UIKit changes are on the main thread.
final class ScenePrivacy: NSObject, UIApplicationDelegate {
    static let preference = "nexus.local-auth.enabled.v1"
    static let changed = Notification.Name("NexusLocalAuthPreferenceChanged")
    static let lockRequested = Notification.Name("NexusLocalAuthLockRequested")
    private final class Shield: UIView {
        let title = UILabel()
        let message = UILabel()
        let button = UIButton(type: .system)
        // Retain the original accessibility flags, not the underlying views.
        private final class Entry {
            weak var view: UIView?
            let wasHidden: Bool
            init(_ view: UIView) {
                self.view = view
                self.wasHidden = view.accessibilityElementsHidden
            }
        }
        private var entries: [ObjectIdentifier: Entry] = [:]
        func hideUnderlyingAccessibility(in window: UIWindow) {
            entries = entries.filter { $0.value.view != nil }
            for view in window.subviews where view !== self {
                let key = ObjectIdentifier(view)
                if entries[key] == nil { entries[key] = Entry(view) }
                view.accessibilityElementsHidden = true
            }
        }
        func restoreUnderlyingAccessibility() {
            for entry in entries.values { entry.view?.accessibilityElementsHidden = entry.wasHidden }
            entries.removeAll()
        }
    }
    private var gate = LocalLockState(enabled: UserDefaults.standard.bool(forKey: ScenePrivacy.preference))
    private var contexts: [String: LAContext] = [:]
    private var protectedDataUnavailable = false

    func application(_ application: UIApplication,
                     didFinishLaunchingWithOptions launchOptions: [UIApplication.LaunchOptionsKey: Any]? = nil) -> Bool {
        let center = NotificationCenter.default
        center.addObserver(self, selector: #selector(conceal(_:)), name: UIScene.willDeactivateNotification, object: nil)
        center.addObserver(self, selector: #selector(background(_:)), name: UIScene.didEnterBackgroundNotification, object: nil)
        center.addObserver(self, selector: #selector(activate(_:)), name: UIScene.didActivateNotification, object: nil)
        center.addObserver(self, selector: #selector(disconnect(_:)), name: UIScene.didDisconnectNotification, object: nil)
        center.addObserver(self, selector: #selector(windowVisible(_:)), name: UIWindow.didBecomeVisibleNotification, object: nil)
        center.addObserver(self, selector: #selector(preferenceChanged(_:)), name: Self.changed, object: nil)
        center.addObserver(self, selector: #selector(lockRequested(_:)), name: Self.lockRequested, object: nil)
        center.addObserver(self, selector: #selector(dataUnavailable(_:)), name: UIApplication.protectedDataWillBecomeUnavailableNotification, object: nil)
        center.addObserver(self, selector: #selector(dataAvailable(_:)), name: UIApplication.protectedDataDidBecomeAvailableNotification, object: nil)
        return true
    }

    private func id(_ scene: UIWindowScene) -> String { scene.session.persistentIdentifier }

    private func cover(_ scene: UIWindowScene, interactive: Bool, message: String = "") {
        for window in scene.windows where !window.isHidden {
            // Resign the app editor's first responder before masking it, so the
            // hardware/software keyboard does not continue editing behind the cover.
            window.endEditing(true)
            let shield: Shield
            if let existing = window.subviews.first(where: { $0 is Shield }) as? Shield {
                shield = existing
                window.bringSubviewToFront(shield)
            } else {
                shield = Shield(frame: window.bounds)
                shield.autoresizingMask = [.flexibleWidth, .flexibleHeight]
                shield.backgroundColor = .systemBackground
                shield.accessibilityViewIsModal = true
                shield.title.text = "NEXUS"
                shield.title.font = .preferredFont(forTextStyle: .largeTitle)
                shield.title.textAlignment = .center
                shield.message.font = .preferredFont(forTextStyle: .body)
                shield.message.textAlignment = .center
                shield.message.numberOfLines = 0
                shield.button.setTitle("Déverrouiller", for: .normal)
                shield.button.addAction(UIAction { [weak self, weak scene] _ in
                    guard let self, let scene else { return }
                    self.authenticate(scene)
                }, for: .touchUpInside)
                let stack = UIStackView(arrangedSubviews: [shield.title, shield.message, shield.button])
                stack.axis = .vertical
                stack.spacing = 20
                stack.alignment = .fill
                stack.translatesAutoresizingMaskIntoConstraints = false
                shield.addSubview(stack)
                NSLayoutConstraint.activate([
                    stack.centerXAnchor.constraint(equalTo: shield.centerXAnchor),
                    stack.centerYAnchor.constraint(equalTo: shield.centerYAnchor),
                    stack.leadingAnchor.constraint(greaterThanOrEqualTo: shield.leadingAnchor, constant: 24),
                    stack.trailingAnchor.constraint(lessThanOrEqualTo: shield.trailingAnchor, constant: -24),
                    shield.button.heightAnchor.constraint(greaterThanOrEqualToConstant: 48)
                ])
                window.addSubview(shield)
            }
            shield.hideUnderlyingAccessibility(in: window)
            shield.message.text = interactive ? (message.isEmpty ? "Espace privé verrouillé" : message) : "Espace privé"
            shield.button.isHidden = !interactive
            shield.button.isEnabled = interactive && contexts[id(scene)] == nil
        }
    }

    private func reveal(_ scene: UIWindowScene) {
        for window in scene.windows {
            for case let shield as Shield in window.subviews {
                shield.restoreUnderlyingAccessibility()
                shield.removeFromSuperview()
            }
        }
    }

    private func refresh(_ scene: UIWindowScene) {
        if protectedDataUnavailable || scene.activationState != .foregroundActive {
            cover(scene, interactive: false)
        } else if gate.locked(id(scene)) {
            cover(scene, interactive: true)
        } else {
            reveal(scene)
        }
    }

    private func authenticate(_ scene: UIWindowScene) {
        let name = id(scene)
        guard !protectedDataUnavailable, scene.activationState == .foregroundActive, gate.locked(name),
              contexts[name] == nil else { return }
        let context = LAContext()
        var error: NSError?
        guard context.canEvaluatePolicy(.deviceOwnerAuthentication, error: &error) else {
            cover(scene, interactive: true, message: "Authentification indisponible. Configurez le code de l’appareil.")
            return
        }
        guard let token = gate.begin(name) else { return }
        contexts[name] = context
        cover(scene, interactive: true)
        context.evaluatePolicy(.deviceOwnerAuthentication, localizedReason: "Accéder à votre espace privé NEXUS") { [weak self, weak scene] success, _ in
            DispatchQueue.main.async {
                guard let self, let scene, self.contexts[name] === context else { return }
                self.contexts.removeValue(forKey: name)
                let accepted = self.gate.finish(name, token: token, success: success && !self.protectedDataUnavailable)
                if accepted { self.refresh(scene) }
                else { self.cover(scene, interactive: !self.protectedDataUnavailable && scene.activationState == .foregroundActive,
                                  message: "Authentification non confirmée. Réessayez.") }
            }
        }
    }

    @objc private func conceal(_ notification: Notification) {
        guard let scene = notification.object as? UIWindowScene else { return }
        cover(scene, interactive: false)
    }
    @objc private func background(_ notification: Notification) {
        guard let scene = notification.object as? UIWindowScene else { return }
        let name = id(scene)
        gate.lock(name)
        contexts.removeValue(forKey: name)?.invalidate()
        cover(scene, interactive: false)
    }
    @objc private func activate(_ notification: Notification) {
        guard let scene = notification.object as? UIWindowScene else { return }
        refresh(scene)
    }
    @objc private func disconnect(_ notification: Notification) {
        guard let scene = notification.object as? UIWindowScene else { return }
        gate.lock(id(scene))
        contexts.removeValue(forKey: id(scene))?.invalidate()
    }
    @objc private func windowVisible(_ notification: Notification) {
        guard let window = notification.object as? UIWindow, let scene = window.windowScene else { return }
        refresh(scene)
    }
    private func cancelAllSessions() {
        gate.lockAll()
        let previous = Array(contexts.values)
        contexts.removeAll()
        for context in previous { context.invalidate() }
    }
    private func refreshAllScenes() {
        for case let scene as UIWindowScene in UIApplication.shared.connectedScenes { refresh(scene) }
    }
    @objc private func lockRequested(_ notification: Notification) {
        guard gate.enabled else { return }
        cancelAllSessions()
        refreshAllScenes()
    }
    @objc private func dataUnavailable(_ notification: Notification) {
        protectedDataUnavailable = true
        cancelAllSessions()
        refreshAllScenes()
    }
    @objc private func dataAvailable(_ notification: Notification) {
        protectedDataUnavailable = false
        refreshAllScenes()
    }
    @objc private func preferenceChanged(_ notification: Notification) {
        let enabled = UserDefaults.standard.bool(forKey: Self.preference)
        guard enabled != gate.enabled else { return }
        cancelAllSessions()
        gate.setEnabled(enabled)
        refreshAllScenes()
    }
    deinit { NotificationCenter.default.removeObserver(self) }
}
