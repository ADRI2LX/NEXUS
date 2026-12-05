import UIKit

/// Covers this app's existing scene windows, including presented sheets.
/// Best-effort protection for task-switcher snapshots, not screenshot prevention.
final class ScenePrivacy: NSObject, UIApplicationDelegate {
    private final class Shield: UIView {}
    func application(_ application: UIApplication,
                     didFinishLaunchingWithOptions launchOptions: [UIApplication.LaunchOptionsKey: Any]? = nil) -> Bool {
        let center = NotificationCenter.default
        center.addObserver(self, selector: #selector(conceal(_:)), name: UIScene.willDeactivateNotification, object: nil)
        center.addObserver(self, selector: #selector(conceal(_:)), name: UIScene.didEnterBackgroundNotification, object: nil)
        center.addObserver(self, selector: #selector(reveal(_:)), name: UIScene.didActivateNotification, object: nil)
        return true
    }
    @objc private func conceal(_ notification: Notification) {
        guard let scene = notification.object as? UIWindowScene else { return }
        for window in scene.windows where !window.isHidden {
            if let shield = window.subviews.first(where: { $0 is Shield }) {
                window.bringSubviewToFront(shield)
                continue
            }
            let shield = Shield(frame: window.bounds)
            shield.autoresizingMask = [.flexibleWidth, .flexibleHeight]
            shield.backgroundColor = .systemBackground
            shield.accessibilityViewIsModal = true
            let title = UILabel()
            title.text = "NEXUS"
            title.font = .preferredFont(forTextStyle: .title1)
            title.textColor = .label
            title.translatesAutoresizingMaskIntoConstraints = false
            shield.addSubview(title)
            NSLayoutConstraint.activate([
                title.centerXAnchor.constraint(equalTo: shield.centerXAnchor),
                title.centerYAnchor.constraint(equalTo: shield.centerYAnchor)
            ])
            window.addSubview(shield)
        }
    }
    @objc private func reveal(_ notification: Notification) {
        guard let scene = notification.object as? UIWindowScene else { return }
        for window in scene.windows {
            for view in window.subviews where view is Shield { view.removeFromSuperview() }
        }
    }
    deinit { NotificationCenter.default.removeObserver(self) }
}
