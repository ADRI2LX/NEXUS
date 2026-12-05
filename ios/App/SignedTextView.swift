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
    private static func request(_ action: String, id: String = "", capsule: String = "") throws -> Data {
        let root = try FileManager.default.url(for: .applicationSupportDirectory, in: .userDomainMask, appropriateFor: nil, create: true).appendingPathComponent("Nexus", isDirectory: true)
        try FileManager.default.createDirectory(at: root, withIntermediateDirectories: true)
        let data = try JSONSerialization.data(withJSONObject: ["root":root.path,"action":action,"id":id,"capsule":capsule])
        guard data.count <= 2097152 else { throw DraftError.invalid }
        let input = Array(data)
        var output = [UInt8](repeating: 0, count: 2097152)
        let count = input.withUnsafeBufferPointer { source in
            output.withUnsafeMutableBufferPointer { dest in nexus_signed_library(source.baseAddress,source.count,dest.baseAddress,dest.count) }
        }
        guard count > 0, count <= 2097152 else { throw DraftError.invalid }
        return Data(output.prefix(Int(count)))
    }
    private func load() async {
        busy = true
        defer { busy = false }
        do {
            let data = try await Task.detached { try Self.request("list") }.value
            entries = try JSONDecoder().decode([Entry].self,from:data)
            message = "\(entries.count) / 128 documents"
        } catch { message = "Bibliothèque indisponible ou contrôle d’intégrité échoué." }
    }
    var body: some View {
        Form {
            Section {
                Button("Importer un texte signé") { importing = true }.disabled(busy)
                Text("Bibliothèque locale immuable. Chaque lecture vérifie la signature et le contenu, pas la vérité ni les ancêtres absents.").font(.footnote)
                Text(message).font(.caption)
                TextField("Rechercher les titres",text:$query)
            }
            Section("Documents signés") {
                ForEach(entries.filter { query.isEmpty || $0.title.localizedCaseInsensitiveContains(query) }) { entry in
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
                }
            }
        }.navigationTitle("Connaissances signées")
        .task { await load() }
        .fileImporter(isPresented:$importing,allowedContentTypes:[.json]) { result in
            do {
                let url = try result.get();let access=url.startAccessingSecurityScopedResource()
                defer { if access { url.stopAccessingSecurityScopedResource() } }
                pending=try DraftLibrary.read(url,limit:524288);confirm=true
            } catch { message="Capsule illisible." }
        }
        .confirmationDialog("Ajouter et vérifier ce document signé ?",isPresented:$confirm) {
            Button("Importer sans écraser") {
                do {
                    if let data=pending,let capsule=String(data:data,encoding:.utf8) {
                        _=try Self.request("import",capsule:capsule)
                        Task { await load() }
                    } else { message="Capsule invalide." }
                } catch { message="Capsule invalide, bibliothèque pleine ou enregistrement impossible." }
                pending=nil
            }
            Button("Annuler",role:.cancel) { pending=nil }
        }
    }
}
