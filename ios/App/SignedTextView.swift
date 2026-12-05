import SwiftUI
import UniformTypeIdentifiers
struct SignedTextView: View {
    struct Document: Decodable {
        let id: String; let title: String; let text: String; let author: String
    }
    @State private var document: Document?
    @State private var pending: Data?
    @State private var importing = false
    @State private var confirm = false
    @State private var message = ""
    private func path() throws -> URL {
        let root = try FileManager.default.url(for: .applicationSupportDirectory, in: .userDomainMask, appropriateFor: nil, create: true).appendingPathComponent("Nexus", isDirectory: true)
        try FileManager.default.createDirectory(at: root, withIntermediateDirectories: true)
        return root.appendingPathComponent("signed-text.json")
    }
    private func inspect(_ data: Data) throws -> Document {
        let input = Array(data)
        guard !input.isEmpty, input.count <= 524288 else { throw DraftError.invalid }
        var output = [UInt8](repeating: 0, count: 524288)
        let count = input.withUnsafeBufferPointer { source in
            output.withUnsafeMutableBufferPointer { dest in
                nexus_inspect_capsule(source.baseAddress, source.count, dest.baseAddress, dest.count)
            }
        }
        guard count > 0, count <= 524288 else { throw DraftError.invalid }
        return try JSONDecoder().decode(Document.self, from: Data(output.prefix(Int(count))))
    }
    var body: some View {
        Form {
            Section {
                Button("Importer un texte signé") { importing = true }
                Text("Une capsule signée conservée localement. La signature et le contenu sont vérifiés, pas la vérité des affirmations ni les ancêtres absents.").font(.footnote)
                Text(message).font(.caption)
            }
            if let document {
                Section(document.title) {
                    Text(document.text).textSelection(.enabled)
                    Text("Auteur : " + document.author).font(.footnote).textSelection(.enabled)
                    Text(document.id).font(.caption).textSelection(.enabled)
                }
            }
        }.navigationTitle("Connaissance signée")
        .task {
            do { let url = try path(); if FileManager.default.fileExists(atPath: url.path) { document = try inspect(DraftLibrary.read(url, limit: 524288)) } }
            catch { message = "Capsule enregistrée invalide." }
        }
        .fileImporter(isPresented: $importing, allowedContentTypes: [.json]) { result in
            do {
                let url = try result.get(); let access = url.startAccessingSecurityScopedResource()
                defer { if access { url.stopAccessingSecurityScopedResource() } }
                let data = try DraftLibrary.read(url, limit: 524288)
                _ = try inspect(data); pending = data; confirm = true
            } catch { message = "Capsule invalide ou illisible." }
        }
        .confirmationDialog("Remplacer la capsule signée enregistrée ?", isPresented: $confirm) {
            Button("Enregistrer") {
                do {
                    if let data = pending {
                        let next = try inspect(data)
                        try data.write(to: path(), options: [.atomic, .completeFileProtectionUntilFirstUserAuthentication])
                        document = next; message = "Signature vérifiée."
                    }
                } catch { message = "Enregistrement impossible." }
                pending = nil
            }
            Button("Annuler", role: .cancel) { pending = nil }
        }
    }
}
