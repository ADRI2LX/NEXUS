import SwiftUI
struct AuthorView: View {
    var parent = ""
    @State private var pass = ""
    @State private var confirmation = ""
    @State private var title = ""
    @State private var content = ""
    @State private var busy = false
    @State private var message = ""
    var body: some View {
        Form {
            Section("Identité d’auteur") {
                Text("Identité locale chiffrée. Conservez la phrase secrète : aucune récupération automatique. La signature ne certifie pas la vérité.").font(.footnote)
                SecureField("Phrase secrète",text:$pass)
                SecureField("Confirmer pour créer une identité",text:$confirmation)
                Button("Créer mon identité") { perform(true) }.disabled(busy)
                NavigationLink("Sauvegarder ou restaurer mon identité") { AuthorRecoveryView() }.disabled(busy)
            }
            Section("Connaissance signée") {
                if !parent.isEmpty { Text("Parent : "+parent).font(.caption) }
                TextField("Titre",text:$title)
                TextEditor(text:$content).frame(minHeight:160)
                Button("Signer et enregistrer") { perform(false) }.disabled(busy)
                Text(message).textSelection(.enabled)
            }
        }.navigationTitle("Auteur NEXUS").navigationBarBackButtonHidden(busy)
    }
    private func perform(_ create:Bool) {
        let secret=pass
        guard (12...1024).contains(secret.utf8.count),!create || secret==confirmation else {message="Phrase trop courte ou confirmation différente.";return}
        let t=title;let body=content;let p=parent
        pass="";confirmation="";busy=true;message="Traitement…"
        Task {
            defer {busy=false}
            do {
                let data=try await Task.detached {
                    let payload=try JSONSerialization.data(withJSONObject:["title":t,"text":body,"parent":p])
                    guard let json=String(data:payload,encoding:.utf8) else {throw DraftError.invalid}
                    return try SignedTextView.request(create ? "author-create" : "author-publish",capsule:create ? "" : json,clientPin:secret)
                }.value
                let result=try JSONSerialization.jsonObject(with:data) as? [String:Any]
                message=(create ? "Empreinte : " : "Révision signée : ")+(result?[create ? "fingerprint" : "id"] as? String ?? "")
            } catch {message="Opération refusée : identité, phrase secrète, document ou ancêtres invalides."}
        }
    }
}
