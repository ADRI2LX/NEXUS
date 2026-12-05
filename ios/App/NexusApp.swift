import SwiftUI
import UniformTypeIdentifiers
import LocalAuthentication

@main struct NexusApp: App {
    @UIApplicationDelegateAdaptor(ScenePrivacy.self) private var privacy
    var body: some Scene { WindowGroup { LibraryScreen() } }
}
struct BackupDocument: FileDocument {
    static var readableContentTypes: [UTType] { [.json] }
    var data: Data
    init(data: Data = Data()) { self.data = data }
    init(configuration: ReadConfiguration) throws {
        guard let bytes = configuration.file.regularFileContents, bytes.count <= DraftLibrary.maxBytes else { throw DraftError.invalid }
        data = bytes
    }
    func fileWrapper(configuration: WriteConfiguration) throws -> FileWrapper { FileWrapper(regularFileWithContents: data) }
}
struct EditorInput: Identifiable {
    let id = UUID()
    let draft: Draft?
}
struct LibraryScreen: View {
    @State private var library: DraftLibrary?
    @State private var query = ""
    @State private var alphabetical = false
    @State private var editor: EditorInput?
    @State private var error: String?
    @State private var importing = false
    @State private var exporting = false
    @State private var exportWarning = false
    @State private var backup = BackupDocument()
    @State private var pending: [DraftEntry] = []
    @State private var confirmRestore = false
    @State private var confirmDeviceSave = false
    @State private var deviceBusy = false
    @State private var confirmEncryption = false
    @AppStorage(ScenePrivacy.preference) private var localAuth = false
    @State private var confirmLocalAuth = false
    @AppStorage("nexus.active-drafts.encrypted.v1") private var encryptedPreferred = false
    private let accent = Color(red: 0.19, green: 0.36, blue: 0.29)

    var body: some View {
        NavigationStack {
            List {
                Section {
                    VStack(alignment: .leading, spacing: 10) {
                        Text("Gardez ce qui compte.").font(.system(.largeTitle, design: .serif))
                        Text("Un espace pour vos notes et vos découvertes.").foregroundStyle(.secondary)
                        Label("Hors ligne · brouillons non signés", systemImage: "lock").font(.footnote).foregroundStyle(.secondary)
                        Button { editor = EditorInput(draft: nil) } label: { Label("Nouveau document", systemImage: "plus") }
                            .buttonStyle(.borderedProminent).disabled(library == nil)
                    }.padding(.vertical, 8)
                }
                Section("Documents") {
                    if let library {
                        let matches = library.search(query, alphabetical: alphabetical)
                        Text("\(matches.count) documents").font(.caption).foregroundStyle(.secondary)
                        if matches.isEmpty { Text(query.isEmpty ? "Votre première page commence ici." : "Aucun résultat.").foregroundStyle(.secondary) }
                        ForEach(matches) { draft in
                            Button { editor = EditorInput(draft: draft) } label: {
                                VStack(alignment: .leading, spacing: 6) {
                                    Text(draft.title).font(.headline).foregroundStyle(.primary)
                                    Text(draft.body).lineLimit(2).foregroundStyle(.secondary)
                                    Text(draft.updated, style: .date).font(.caption2).foregroundStyle(.secondary)
                                }.padding(.vertical, 5)
                            }
                        }
                    } else { Button("Réessayer", action: load) }
                }
                Section("Outils hors ligne") { NavigationLink("Laboratoire arithmétique") { ComputeView() }; NavigationLink("Appareils NEXUS") { PeerView() }; NavigationLink("Connaissance signée") { SignedTextView() }; NavigationLink("Mises à jour") { UpdateView() } }
                Section("Bibliothèque") {
                    NavigationLink("Centre de sécurité") {
                        SecurityCenterView(legacy: try? legacyPath(), encryptedPreferred: encryptedPreferred, localAuth: localAuth)
                    }
                    Toggle("Tri alphabétique", isOn: $alphabetical)
                    Button(localAuth ? "Désactiver le verrouillage local" : "Activer Face ID / Touch ID / code") { confirmLocalAuth = true }
                    if localAuth {
                        Button {
                            NotificationCenter.default.post(name: ScenePrivacy.lockRequested, object: nil)
                        } label: { Label("Verrouiller maintenant", systemImage: "lock.fill") }
                    }
                    Text(localAuth ? "Authentification requise après passage en arrière-plan." : "Protection optionnelle de l’accès à l’interface. Ne remplace pas le chiffrement.").font(.footnote).foregroundStyle(.secondary)
                    if let library {
                        Label(library.isEncrypted ? "Brouillons actifs chiffrés" : "Stockage standard", systemImage: library.isEncrypted ? "lock.shield" : "externaldrive")
                        if !library.isEncrypted {
                            Button("Chiffrer les brouillons actifs") { confirmEncryption = true }.disabled(deviceBusy)
                        }
                    }
                    Button("Sauvegarder en JSON") { exportWarning = true }.disabled(library == nil)
                    Button("Restaurer une sauvegarde") { importing = true }.disabled(library == nil)
                    Button("Copie locale chiffrée") { confirmDeviceSave = true }.disabled(library == nil || deviceBusy)
                    Button("Restaurer la copie locale") { deviceRecovery(restore: true) }.disabled(library == nil || deviceBusy)
                    if deviceBusy { ProgressView("Protection locale en cours…") }
                    Text("La copie locale utilise une clé Keychain distincte. Elle ne remplace pas une sauvegarde portable.").font(.footnote).foregroundStyle(.secondary)
                    Text("Format de brouillons compatible avec NEXUS Android. La bibliothèque signée est disponible séparément ; la synchronisation complète et l’IA restent à intégrer.").font(.footnote).foregroundStyle(.secondary)
                }
            }
            .navigationTitle("Nexus")
            .searchable(text: $query, prompt: "Rechercher un document")
            .tint(accent)
            .task { if library == nil { load() } }
            .sheet(item: $editor) { input in
                DraftEditor(draft: input.draft, save: { title, body in
                    guard var next = library else { throw DraftError.missing }
                    try next.save(id: input.draft?.id, title: title, body: body)
                    library = next
                }, remove: {
                    guard var next = library, let id = input.draft?.id else { throw DraftError.missing }
                    try next.remove(id); library = next
                })
            }
            .alert("NEXUS", isPresented: Binding(get: { error != nil }, set: { if !$0 { error = nil } })) {
                Button("OK") { error = nil }
            } message: { Text(error ?? "") }
            .confirmationDialog(localAuth ? "Désactiver le verrouillage ?" : "Activer le verrouillage local ?", isPresented: $confirmLocalAuth) {
                Button(localAuth ? "Désactiver" : "Activer") {
                    if !localAuth {
                        let context = LAContext()
                        var reason: NSError?
                        guard context.canEvaluatePolicy(.deviceOwnerAuthentication, error: &reason) else {
                            error = "Configurez d’abord le code de l’appareil."
                            return
                        }
                    }
                    localAuth.toggle()
                    NotificationCenter.default.post(name: ScenePrivacy.changed, object: nil)
                }
                Button("Annuler", role: .cancel) {}
            } message: { Text("Le système utilise Face ID, Touch ID ou le code de votre appareil. NEXUS ne conserve aucune donnée biométrique.") }
            .confirmationDialog("Activer le stockage chiffré ?", isPresented: $confirmEncryption) {
                Button("Migrer les documents") { migrateActive() }
                Button("Annuler", role: .cancel) {}
            } message: { Text("La migration conserve les identifiants et dates. L’ancienne copie reste sur cet appareil et n’est pas chiffrée par ce mode. Gardez une sauvegarde indépendante. La clé de la nouvelle bibliothèque est liée à cet appareil.") }
            .confirmationDialog("Remplacer la copie locale chiffrée ?", isPresented: $confirmDeviceSave) {
                Button("Créer la copie") { deviceRecovery(restore: false) }
                Button("Annuler", role: .cancel) {}
            } message: { Text("Tous les brouillons enregistrés, jusqu’à 4 Mio. La clé reste dans le Keychain de cet appareil. La perte de l’appareil ou de la clé peut rendre cette copie inutilisable. Gardez une sauvegarde indépendante.") }
            .confirmationDialog("Sauvegarde non chiffrée", isPresented: $exportWarning) {
                Button("Exporter") { do { guard let library else { return }; backup = BackupDocument(data: try library.backup()); exporting = true } catch { self.error = error.localizedDescription } }
            } message: { Text("Le fichier contient vos textes privés. Choisissez un emplacement de confiance.") }
            .fileExporter(isPresented: $exporting, document: backup, contentType: .json, defaultFilename: "nexus-drafts") { result in
                if case .failure(let failure) = result { error = failure.localizedDescription }
            }
            .fileImporter(isPresented: $importing, allowedContentTypes: [.json]) { result in
                do {
                    let url = try result.get(); let access = url.startAccessingSecurityScopedResource()
                    defer { if access { url.stopAccessingSecurityScopedResource() } }
                    pending = try DraftLibrary.decodeBackup(DraftLibrary.read(url, limit: DraftLibrary.maxBytes))
                    confirmRestore = true
                } catch { self.error = error.localizedDescription }
            }
            .confirmationDialog("Restaurer \(pending.count) documents ?", isPresented: $confirmRestore) {
                Button("Restaurer sans écraser") {
                    do { guard var next = library else { return }; try next.restore(pending); library = next; pending = [] }
                    catch { self.error = error.localizedDescription }
                }
                Button("Annuler", role: .cancel) { pending = [] }
            } message: { Text("Les documents identiques sont ignorés.") }
        }
    }
    private func deviceRecovery(restore: Bool) {
        guard !deviceBusy, let library else { return }
        do {
            let data = restore ? Data() : try library.backup()
            deviceBusy = true
            Task { @MainActor in
                defer { deviceBusy = false }
                do {
                    if restore {
                        pending = try await Task.detached(priority: .userInitiated) {
                            try DeviceDraftVault().restore()
                        }.value
                        confirmRestore = true
                    } else {
                        let count = try await Task.detached(priority: .userInitiated) {
                            try DeviceDraftVault().save(data)
                        }.value
                        error = "\(count) brouillons protégés dans la copie locale."
                    }
                } catch {
                    self.error = "Copie locale indisponible : clé, fichier ou données invalides."
                }
            }
        } catch { self.error = error.localizedDescription }
    }
    private func legacyPath() throws -> URL {
        let root = try FileManager.default.url(for: .applicationSupportDirectory, in: .userDomainMask, appropriateFor: nil, create: true)
        return root.appendingPathComponent("Nexus/drafts.json")
    }
    private func migrateActive() {
        guard let library, !library.isEncrypted else { return }
        do {
            let target = ActiveDraftVault.onDevice(legacy: try legacyPath())
            self.library = try library.migrate(to: target)
            encryptedPreferred = true
            error = "Stockage chiffré activé. La copie d’origine a été conservée."
        } catch {
            // If publication succeeded but reopening failed, never continue in
            // the old plaintext mode.
            load()
            self.error = "Migration non confirmée : \(error.localizedDescription)"
        }
    }
    private func load() {
        do {
            let legacy = try legacyPath()
            if encryptedPreferred || FileManager.default.fileExists(atPath: ActiveDraftVault.fileForLegacy(legacy).path) {
                encryptedPreferred = true
                library = try DraftLibrary(encrypted: ActiveDraftVault.onDevice(legacy: legacy))
            } else {
                library = try DraftLibrary(file: legacy)
            }
        } catch {
            library = nil
            self.error = error.localizedDescription
        }
    }
}
struct DraftEditor: View {
    let draft: Draft?
    let save: (String,String) throws -> Void
    let remove: () throws -> Void
    @Environment(\.dismiss) private var dismiss
    @State private var title: String
    @State private var bodyText: String
    @State private var discard = false
    @State private var deleting = false
    @State private var error: String?
    init(draft: Draft?, save: @escaping (String,String) throws -> Void, remove: @escaping () throws -> Void) {
        self.draft = draft; self.save = save; self.remove = remove
        _title = State(initialValue: draft?.title ?? ""); _bodyText = State(initialValue: draft?.body ?? "")
    }
    private var dirty: Bool { title != (draft?.title ?? "") || bodyText != (draft?.body ?? "") }
    var body: some View {
        NavigationStack {
            Form {
                Section("Titre") { TextField("Titre du document", text: $title) }
                Section("Contenu") { TextEditor(text: $bodyText).frame(minHeight: 240) }
                Section { Text("\(bodyText.utf16.count) / 32768").font(.caption).foregroundStyle(.secondary) }
                if draft != nil { Section { Button("Supprimer", role: .destructive) { deleting = true } } }
            }
            .navigationTitle(draft == nil ? "Nouveau document" : "Modifier")
            .toolbar {
                ToolbarItem(placement: .cancellationAction) { Button("Retour") { if dirty { discard = true } else { dismiss() } } }
                ToolbarItem(placement: .confirmationAction) { Button("Enregistrer") { do { try save(title,bodyText); dismiss() } catch { self.error = error.localizedDescription } } }
            }
            .interactiveDismissDisabled(dirty)
            .confirmationDialog("Abandonner les modifications ?", isPresented: $discard) { Button("Abandonner", role: .destructive) { dismiss() } }
            .confirmationDialog("Supprimer ce document ?", isPresented: $deleting) { Button("Supprimer", role: .destructive) { do { try remove(); dismiss() } catch { self.error = error.localizedDescription } } }
            .alert("NEXUS", isPresented: Binding(get: { error != nil }, set: { if !$0 { error = nil } })) { Button("OK") { error = nil } } message: { Text(error ?? "") }
        }
    }
}
