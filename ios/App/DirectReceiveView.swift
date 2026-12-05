import SwiftUI
import UniformTypeIdentifiers
struct DirectReceiveView: View {
    @State private var selecting = false
    @State private var profile = ""
    @State private var endpoint = ""
    @State private var hostname = ""
    @State private var pin = ""
    @State private var busy = false
    @State private var message = ""
    var body: some View {
        Form {
            Section("Connexion locale authentifiée") {
                Text("Le profil contient une clé privée client. Conservez-le dans un emplacement privé. Vérifiez l’empreinte du certificat serveur par un canal indépendant.").font(.footnote)
                Button("Choisir un profil privé JSON") { selecting = true }.disabled(busy)
                Text(endpoint + " " + hostname)
                TextField("Empreinte du certificat serveur",text:$pin).autocorrectionDisabled().textInputAutocapitalization(.never).disabled(busy)
                Button("Recevoir et vérifier") { receive() }.disabled(busy || profile.isEmpty || pin.count != 64)
                Text(message)
            }
        }.navigationTitle("Transfert direct")
        .fileImporter(isPresented:$selecting,allowedContentTypes:[.json]) { result in
            profile = ""; endpoint = ""; hostname = ""
            do {
                let url = try result.get(); let access = url.startAccessingSecurityScopedResource()
                defer { if access { url.stopAccessingSecurityScopedResource() } }
                let data = try DraftLibrary.read(url,limit:65536)
                guard let value = String(data:data,encoding:.utf8),
                    let p = try JSONSerialization.jsonObject(with:data) as? [String:Any],
                    let ep = p["endpoint"] as? String,let host = p["hostname"] as? String else { throw DraftError.invalid }
                profile=value;endpoint=ep;hostname=host;message="Profil chargé en mémoire."
            } catch { message="Profil invalide." }
        }
    }
    private func receive() {
        let expected=pin.trimmingCharacters(in:.whitespacesAndNewlines)
        guard expected.range(of:"^[0-9a-f]{64}$",options:.regularExpression) != nil else { message="Empreinte invalide.";return }
        let secret=profile;profile="";busy=true;message="Connexion et vérification…"
        Task {
            defer { busy=false }
            do {
                let data = try await Task.detached { try SignedTextView.request("receive-bundle",id:expected,capsule:secret) }.value
                let report = try JSONSerialization.jsonObject(with:data) as? [String:Any]
                let count=report?["documents"] as? Int ?? 0
                let missing=(report?["missing_parents"] as? [String])?.count ?? 0
                message="\(count) documents vérifiés reçus. Parents absents du lot : \(missing). Revenez dans la bibliothèque et rouvrez-la pour actualiser."
            } catch { message="Transfert refusé ou stockage indisponible." }
        }
    }
}
