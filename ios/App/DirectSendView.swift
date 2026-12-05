import SwiftUI
import UniformTypeIdentifiers
struct DirectSendView: View {
    let id: String
    let title: String
    var branch = false
    @State private var selecting = false
    @State private var profile = ""
    @State private var address = ""
    @State private var pin = ""
    @State private var busy = false
    @State private var message = ""
    var body: some View {
        Form {
            Section("Document sélectionné") {
                Text(title)
                Text(id).font(.caption).textSelection(.enabled)
                Text(branch ? "Ce document et tous ses ancêtres vérifiés seront partagés. Examinez leur contenu avant autorisation. Ancêtres absents ou lot supérieur à 1 Mio : refus." : "Seul ce document est partagé. Les ancêtres peuvent être absents.").font(.footnote)
            }
            Section("Serveur local") {
                Text("Choisissez un profil serveur privé. Comparez indépendamment le certificat du destinataire. Une connexion, attente maximale de 120 secondes. Gardez cet écran ouvert.").font(.footnote)
                Button("Choisir un profil privé JSON") { selecting = true }.disabled(busy)
                Text(address)
                TextField("Empreinte du certificat destinataire",text:$pin).autocorrectionDisabled().textInputAutocapitalization(.never).disabled(busy)
                Button("Autoriser le partage") { send() }.disabled(busy || profile.isEmpty || pin.count != 64)
                Text(message)
            }
        }.navigationTitle("Partage direct")
        .navigationBarBackButtonHidden(busy)
        .fileImporter(isPresented:$selecting,allowedContentTypes:[.json]) { result in
            profile="";address=""
            do {
                let url=try result.get();let access=url.startAccessingSecurityScopedResource()
                defer { if access { url.stopAccessingSecurityScopedResource() } }
                let data=try DraftLibrary.read(url,limit:65536)
                guard let value=String(data:data,encoding:.utf8),let p=try JSONSerialization.jsonObject(with:data) as? [String:Any],let bind=p["bind"] as? String else { throw DraftError.invalid }
                profile=value;address=bind;message="Profil chargé en mémoire."
            } catch { message="Profil invalide." }
        }
    }
    private func send() {
        let approved=pin.trimmingCharacters(in:.whitespacesAndNewlines)
        guard approved.range(of:"^[0-9a-f]{64}$",options:.regularExpression) != nil else { message="Empreinte invalide.";return }
        let secret=profile;let selected=id;let complete=branch;profile="";busy=true;message="Préparation du partage ; connectez le destinataire…"
        Task {
            defer { busy=false }
            do {
                let data=try await Task.detached { try SignedTextView.request(complete ? "serve-branch" : "serve-bundle",id:selected,capsule:secret,clientPin:approved) }.value
                let receipt=try JSONSerialization.jsonObject(with:data) as? [String:Any]
                message=receipt?["receiver_save_reported"] as? Bool == true ? "Le destinataire confirme une sauvegarde vérifiée." : "Document transmis ; sauvegarde non confirmée."
            } catch { message="Partage terminé : délai dépassé, connexion refusée ou profil indisponible." }
        }
    }
}
