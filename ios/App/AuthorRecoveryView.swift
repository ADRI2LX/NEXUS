import SwiftUI
import UniformTypeIdentifiers
struct AuthorRecoveryView:View {
    @State private var restore=false
    @State private var pass=""
    @State private var pin=""
    @State private var recovery=""
    @State private var busy=false
    @State private var selecting=false
    @State private var exporting=false
    @State private var backup=BackupDocument()
    @State private var message=""
    var body:some View {
        Form {
            Section("Identité protégée") {
                Text("Conservez le fichier chiffré en privé et votre empreinte originale séparément. Aucune restauration ne remplace une identité existante. La phrase secrète originale reste nécessaire.").font(.footnote)
                Toggle("Restaurer une identité",isOn:$restore).disabled(busy)
                if restore {
                    Button("Choisir une sauvegarde"){selecting=true}.disabled(busy)
                    TextField("Empreinte originale de confiance",text:$pin).autocorrectionDisabled().textInputAutocapitalization(.never)
                }
                SecureField("Phrase secrète originale",text:$pass)
                Button(restore ? "Restaurer sans remplacer" : "Exporter l’identité chiffrée"){execute()}.disabled(busy || (restore && recovery.isEmpty))
                Text(message).textSelection(.enabled)
            }
        }.navigationTitle("Récupération d’identité")
        .navigationBarBackButtonHidden(busy)
        .fileImporter(isPresented:$selecting,allowedContentTypes:[.json]){result in
            recovery=""
            do {
                let url=try result.get();let access=url.startAccessingSecurityScopedResource()
                defer{if access{url.stopAccessingSecurityScopedResource()}}
                let data=try DraftLibrary.read(url,limit:4096)
                guard let text=String(data:data,encoding:.utf8) else{throw DraftError.invalid}
                recovery=text;message="Fichier chargé."
            }catch{message="Fichier invalide."}
        }
        .fileExporter(isPresented:$exporting,document:backup,contentType:.json,defaultFilename:"nexus-author-recovery"){result in
            if case .failure=result{message="Export impossible."}
        }
    }
    private func execute(){
        let secret=pass;let restoring=restore;let input=recovery;let expected=pin.trimmingCharacters(in:.whitespacesAndNewlines)
        guard (12...1024).contains(secret.utf8.count),!restoring || expected.range(of:"^[0-9a-f]{64}$",options:.regularExpression) != nil else{message="Phrase ou empreinte invalide.";return}
        pass="";busy=true
        Task{
            defer{busy=false}
            do{
                let data=try await Task.detached{try SignedTextView.request(restoring ? "author-restore" : "author-export",id:expected,capsule:restoring ? input : "",clientPin:secret)}.value
                let result=try JSONSerialization.jsonObject(with:data) as? [String:Any]
                message="Empreinte : "+(result?["fingerprint"] as? String ?? "")
                if !restoring{backup=BackupDocument(data:data);exporting=true}
            }catch{message="Opération refusée : clé existante, sauvegarde, empreinte ou phrase secrète invalide."}
        }
    }
}
