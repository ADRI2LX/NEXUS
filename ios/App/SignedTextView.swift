import SwiftUI
import UniformTypeIdentifiers
struct SignedTextView: View {
    struct Document: Decodable { let id: String; let title: String; let text: String; let author: String }
    struct Entry: Decodable, Identifiable { let id: String; let title: String; let author: String }
    @State private var entries: [Entry] = []
    @State private var document: Document?
    @State private var pending: Data?
    @State private var importing = false
    @State private var confirm = false
    @State private var message = ""
    @State private var query = ""
    @State private var busy = false
    @State private var exporting = false
    @State private var backup = BackupDocument()
    @State private var exportWarning = false
    @State private var exportId = ""
    @State private var exportBranch = false
    @State private var vector = false
    static func request(_ action: String, id: String = "", capsule: String = "", clientPin: String = "") throws -> Data {
        let root = try FileManager.default.url(for: .applicationSupportDirectory, in: .userDomainMask, appropriateFor: nil, create: true).appendingPathComponent("Nexus", isDirectory: true)
        try FileManager.default.createDirectory(at: root, withIntermediateDirectories: true)
        let data = try JSONSerialization.data(withJSONObject: ["root":root.path,"action":action,"id":id,"capsule":capsule,"client_pin":clientPin])
        guard data.count <= 4194304 else { throw DraftError.invalid }
        let input = Array(data)
        var output = [UInt8](repeating: 0, count: 4194304)
        let count = input.withUnsafeBufferPointer { source in
            output.withUnsafeMutableBufferPointer { dest in nexus_signed_library(source.baseAddress,source.count,dest.baseAddress,dest.count) }
        }
        guard count > 0, count <= 4194304 else { throw DraftError.invalid }
        return Data(output.prefix(Int(count)))
    }
    private func load() async {
        busy = true
        defer { busy = false }
        do {
            let q=query.trimmingCharacters(in:.whitespacesAndNewlines)
            let ranked=vector
            let data = try await Task.detached { try Self.request(q.isEmpty ? "list" : (ranked ? "search-vector" : "search"),capsule:q) }.value
            entries = try JSONDecoder().decode([Entry].self,from:data)
            message = "\(entries.count) / 128 documents"
        } catch { message = "Bibliothèque indisponible ou contrôle d’intégrité échoué." }
    }
    var body: some View {
        Form {
            Section {
                NavigationLink("Créer une connaissance signée") { AuthorView() }.disabled(busy)
                NavigationLink("Apprentissage local") { LearningView() }.disabled(busy)
                NavigationLink("Assistant de preuves") { EvidenceView() }.disabled(busy)
                NavigationLink("Sauvegarde protégée") { EncryptedBackupView() }.disabled(busy)
                NavigationLink("Recevoir un lot directement") { DirectReceiveView() }.disabled(busy)
                Button("Importer un texte ou un lot signé") { importing = true }.disabled(busy)
                Button("Exporter la bibliothèque (1 Mio max.)") { exportId = ""; exportBranch = false; exportWarning = true }.disabled(busy || entries.isEmpty)
                Text("Bibliothèque locale immuable. Chaque lecture vérifie la signature et le contenu, pas la vérité ni les ancêtres absents.").font(.footnote)
                Text(message).font(.caption)
                TextField("Rechercher textes et titres",text:$query)
                Toggle("Pertinence TF-IDF (correspondances partielles)",isOn:$vector).disabled(busy)
                Button("Rechercher") { Task { await load() } }.disabled(busy)
            }
            Section("Documents signés") {
                ForEach(entries) { entry in
                    Button(entry.title.isEmpty ? entry.id : entry.title) {
                        do { document = try JSONDecoder().decode(Document.self,from:Self.request("read",id:entry.id)) }
                        catch { message = "Signature ou contenu invalide." }
                    }.disabled(busy)
                }
            }
            if let document {
                Section(document.title) {
                    Text(document.text).textSelection(.enabled)
                    Text("Auteur : " + document.author).font(.footnote).textSelection(.enabled)
                    Text(document.id).font(.caption).textSelection(.enabled)
                    NavigationLink("Créer une révision enfant") { AuthorView(parent:document.id) }.disabled(busy)
                    Button("Vérifier l’historique local") {
                        do { let report=try JSONSerialization.jsonObject(with:Self.request("ancestry",id:document.id)) as? [String:Any];message="\(report?["verified_revisions"] as? Int ?? 0) révisions vérifiées · \((report?["missing_parents"] as? [String])?.count ?? 0) ancêtres absents" }
                        catch { message="Vérification de l’historique échouée." }
                    }.disabled(busy)
                    NavigationLink("Partager directement ce document") { DirectSendView(id:document.id,title:document.title) }.disabled(busy)
                    NavigationLink("Partager directement la branche complète") { DirectSendView(id:document.id,title:document.title,branch:true) }.disabled(busy)
                    Button("Exporter ce document signé") { exportId = document.id; exportBranch = false; exportWarning = true }.disabled(busy)
                    Button("Exporter la branche complète") { exportId = document.id; exportBranch = true; exportWarning = true }.disabled(busy)
                }
            }
        }.navigationTitle("Connaissances signées")
        .task { await load() }
        .fileImporter(isPresented:$importing,allowedContentTypes:[.json]) { result in
            do {
                let url = try result.get();let access=url.startAccessingSecurityScopedResource()
                defer { if access { url.stopAccessingSecurityScopedResource() } }
                pending=try DraftLibrary.read(url,limit:1048576);confirm=true
            } catch { message="Capsule illisible." }
        }
        .confirmationDialog(exportBranch ? "Exporter le document et tous ses ancêtres non chiffrés ?" : "Exporter des connaissances non chiffrées ?",isPresented:$exportWarning) {
            Button("Exporter") {
                do { backup = BackupDocument(data:try Self.request(exportBranch ? "export-branch" : "export-bundle",id:exportId)); exporting=true }
                catch { message="Export refusé : données absentes, altérées ou lot supérieur à 1 Mio." }
            }
            Button("Annuler",role:.cancel) {}
        }
        .fileExporter(isPresented:$exporting,document:backup,contentType:.json,defaultFilename:"nexus-signed-bundle") { result in
            if case .failure = result { message="Export impossible." }
        }
        .confirmationDialog("Ajouter et vérifier les connaissances signées ?",isPresented:$confirm) {
            Button("Importer sans écraser") {
                do {
                    if let data=pending,let capsule=String(data:data,encoding:.utf8) {
                        let parsed = try JSONSerialization.jsonObject(with:data) as? [String:Any]
                        if parsed?["format"] as? String == "nexus-text-bundle-v1" {
                            let report = try JSONSerialization.jsonObject(with:Self.request("import-bundle",capsule:capsule)) as? [String:Any]
                            let missing = (report?["missing_parents"] as? [String])?.count ?? 0
                            Task { await load(); message += " · Parents absents du lot : \(missing)" }
                        } else {
                            _=try Self.request("import",capsule:capsule)
                            Task { await load() }
                        }
                    } else { message="Capsule invalide." }
                } catch { message="Capsule invalide, bibliothèque pleine ou enregistrement impossible." }
                pending=nil
            }
            Button("Annuler",role:.cancel) { pending=nil }
        }
    }
}
