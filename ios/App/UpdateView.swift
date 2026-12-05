import SwiftUI
struct UpdateView: View {
    struct Result: Decodable {
        let version: String; let artifact: String; let blake3: String; let status: String
    }
    @State private var signer = ""
    @State private var manifest = ""
    @State private var message = ""
    private var current: String { Bundle.main.infoDictionary?["CFBundleShortVersionString"] as? String ?? "0.78.0" }
    var body: some View {
        Form {
            Section("Version installée") { Text(current); Link("Versions officielles (Internet)", destination: URL(string: "https://github.com/ADRI2LX/NEXUS/releases")!) }
            Section("Vérification hors ligne") {
                Text("Comparez l’empreinte de confiance par un canal indépendant. Le manifeste ne vérifie pas le fichier téléchargé. Installation manuelle via les mécanismes Apple.").font(.footnote)
                TextField("Empreinte du signataire", text: $signer).autocorrectionDisabled().textInputAutocapitalization(.never)
                TextEditor(text: $manifest).frame(minHeight: 120)
                Button("Vérifier la mise à jour") { verify() }
                Text(message).textSelection(.enabled)
            }
        }.navigationTitle("Mises à jour")
    }
    private func verify() {
        message = "Manifeste invalide ou non approuvé."
        guard let data = try? JSONSerialization.data(withJSONObject: ["manifest":manifest,"signer":signer.trimmingCharacters(in:.whitespacesAndNewlines),"current":current,"platform":"ios"]),data.count <= 32768 else { return }
        let input = Array(data)
        var output = [UInt8](repeating: 0, count: 32768)
        let count = input.withUnsafeBufferPointer { src in
            output.withUnsafeMutableBufferPointer { dst in nexus_check_update(src.baseAddress,src.count,dst.baseAddress,dst.count) }
        }
        guard count > 0,count <= 32768,let result = try? JSONDecoder().decode(Result.self,from:Data(output.prefix(Int(count)))) else { return }
        let status = result.status == "update_available" ? "Nouvelle version signée" : (result.status == "current" ? "Version actuelle" : "Ancienne version refusée")
        message = status + "\n" + result.version + " · " + result.artifact + "\nBLAKE3 : " + result.blake3 + "\nFichier non vérifié."
    }
}
