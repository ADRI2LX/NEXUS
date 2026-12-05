import SwiftUI
import LocalAuthentication

struct SecurityCenterView: View {
    let legacy: URL?
    let encryptedPreferred: Bool
    let localAuth: Bool
    @State private var report: [String: String] = [:]

    private func fileLabel(_ key: String) -> String {
        switch report[key] {
        case "present_unverified": return "Présent · non vérifié"
        case "missing": return "Absent"
        case "empty": return "Fichier vide"
        case "not_regular": return "Type inattendu"
        default: return "Indisponible"
        }
    }

    private func refresh() {
        guard let legacy else { report = [:]; return }
        let active = ActiveDraftVault.fileForLegacy(legacy)
        let recovery = legacy.deletingLastPathComponent().appendingPathComponent("DeviceRecovery/draft-recovery.nxd")
        let context = LAContext()
        var error: NSError?
        report = MobileSecurityStatus.report(
            selected: encryptedPreferred || FileManager.default.fileExists(atPath: active.path),
            localAuth: localAuth, deviceAuth: context.canEvaluatePolicy(.deviceOwnerAuthentication, error: &error),
            active: active, legacy: legacy, recovery: recovery)
    }

    var body: some View {
        List {
            Section {
                Label("Confidentialité et contrôle", systemImage: "shield.lefthalf.filled")
                    .font(.headline)
                Text("Configuration et métadonnées locales uniquement. Ni audit ni certification.")
                    .foregroundStyle(.secondary)
                Button("Actualiser le diagnostic", action: refresh)
            }
            Section("Brouillons actifs") {
                LabeledContent("Mode", value: report.isEmpty ? "Indisponible" :
                    (report["active_mode"] == "encrypted_selected" ? "Chiffré sélectionné" : "Standard"))
                LabeledContent("Fichier chiffré", value: fileLabel("active_file"))
                LabeledContent("Ancien fichier JSON", value: fileLabel("legacy_file"))
                Text("La copie d’origine peut encore contenir des brouillons lisibles.").foregroundStyle(.secondary)
            }
            Section("Verrouillage local") {
                LabeledContent("Authentification", value: localAuth ? "Activée" : "Désactivée")
                LabeledContent("Authentification système", value: report["device_credential"] == "available" ? "Disponible" : "Non confirmée")
                if localAuth {
                    Button {
                        NotificationCenter.default.post(name: ScenePrivacy.lockRequested, object: nil)
                    } label: { Label("Verrouiller maintenant", systemImage: "lock.fill") }
                }
                Text("Le verrouillage protège l’interface, pas chaque opération cryptographique.").foregroundStyle(.secondary)
            }
            Section("Clés et récupération") {
                LabeledContent("Clé Keychain", value: "Non vérifiée")
                LabeledContent("Copie locale", value: fileLabel("recovery_file"))
                Text("La présence d’une copie ne prouve pas sa récupération. Gardez une sauvegarde indépendante.").foregroundStyle(.secondary)
            }
            Section("Connaissances signées") {
                Text("La bibliothèque signée active n’est pas chiffrée par NEXUS. Les signatures ne garantissent pas la vérité factuelle.")
                NavigationLink("Mises à jour") { UpdateView() }
            }
        }
        .navigationTitle("Centre de sécurité")
        .task { refresh() }
    }
}
