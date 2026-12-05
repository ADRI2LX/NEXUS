import SwiftUI
import UniformTypeIdentifiers
struct EncryptedBackupView: View {
    @State private var pass = ""
    @State private var confirmation = ""
    @State private var restoring = false
    @State private var encrypted = ""
    @State private var busy = false
    @State private var selecting = false
    @State private var exporting = false
    @State private var backup = BackupDocument()
    @State private var message = ""
    var body: some View {
        Form {
            Section("Sauvegarde des connaissances signées") {
                Text("Chiffrement authentifié Argon2id et XChaCha20-Poly1305. Lot de 1 Mio maximum. La bibliothèque active n’est pas chiffrée. Une phrase secrète perdue ne peut être récupérée.").font(.footnote)
                Toggle("Restaurer une sauvegarde",isOn:$restoring).disabled(busy)
                if restoring {
                    Button("Choisir une sauvegarde chiffrée") { selecting=true }.disabled(busy)
                    Text(encrypted.isEmpty ? "Aucun fichier choisi" : "Fichier chargé")
                }
                SecureField("Phrase secrète",text:$pass).disabled(busy)
                if !restoring { SecureField("Confirmer la phrase secrète",text:$confirmation).disabled(busy) }
                Button(restoring ? "Vérifier et restaurer" : "Chiffrer et exporter") { execute() }.disabled(busy || (restoring && encrypted.isEmpty))
                Text(message)
            }
        }.navigationTitle("Sauvegarde protégée")
        .navigationBarBackButtonHidden(busy)
        .fileImporter(isPresented:$selecting,allowedContentTypes:[.json]) { result in
            encrypted=""
            do {
                let url=try result.get();let access=url.startAccessingSecurityScopedResource()
                defer { if access { url.stopAccessingSecurityScopedResource() } }
                let data=try DraftLibrary.read(url,limit:2100000)
                guard let value=String(data:data,encoding:.utf8) else { throw DraftError.invalid }
                encrypted=value
            } catch { message="Fichier illisible." }
        }
        .fileExporter(isPresented:$exporting,document:backup,contentType:.json,defaultFilename:"nexus-encrypted-backup") { result in
            if case .failure = result { message="Export impossible." }
        }
    }
    private func execute() {
        let secret=pass;let restore=restoring;let data=encrypted
        guard (12...1024).contains(secret.utf8.count),restore || secret==confirmation else { message="Phrase secrète trop courte ou confirmation différente.";return }
        pass="";confirmation="";busy=true;message="Traitement…"
        Task {
            defer { busy=false }
            do {
                let result=try await Task.detached { try SignedTextView.request(restore ? "restore-encrypted" : "encrypt-bundle",capsule:restore ? data : "",clientPin:secret) }.value
                if restore { message="Sauvegarde vérifiée restaurée sans écraser les documents existants." }
                else { backup=BackupDocument(data:result);exporting=true;message="Sauvegarde chiffrée prête à exporter." }
            } catch { message="Sauvegarde refusée : phrase incorrecte, fichier altéré, bibliothèque occupée ou limite dépassée." }
        }
    }
}
