import SwiftUI
import UniformTypeIdentifiers
struct UpdateView: View {
    struct Result: Decodable {
        let version: String; let artifact: String; let blake3: String; let status: String; let package_verified: Bool
    }
    @State private var signer = ""
    @State private var manifest = ""
    @State private var message = ""
    @State private var selecting = false
    @State private var busy = false
    private var current: String { Bundle.main.infoDictionary?["CFBundleShortVersionString"] as? String ?? "0.94.0" }
    var body: some View {
        Form {
            Section("Version installée") { Text(current); Link("Versions officielles (Internet)", destination: URL(string: "https://github.com/ADRI2LX/NEXUS/releases")!) }
            Section("Vérification hors ligne") {
                Text("Comparez l’empreinte de confiance par un canal indépendant. Le manifeste ne vérifie pas le fichier téléchargé. Installation manuelle via les mécanismes Apple.").font(.footnote)
                TextField("Empreinte du signataire", text: $signer).autocorrectionDisabled().textInputAutocapitalization(.never)
                TextEditor(text: $manifest).frame(minHeight: 120)
                Button("Vérifier la mise à jour") { verify() }.disabled(busy)
                Button("Vérifier un fichier téléchargé") { selecting=true }.disabled(busy)
                Text(message).textSelection(.enabled)
            }
        }.navigationTitle("Mises à jour")
        .fileImporter(isPresented:$selecting,allowedContentTypes:[.data]) { result in
            do {
                let url=try result.get();let m=manifest;let p=signer;let v=current
                busy=true;message="Vérification du fichier…"
                Task {
                    defer { busy=false }
                    let checked=await Task.detached {
                        let access=url.startAccessingSecurityScopedResource()
                        defer { if access { url.stopAccessingSecurityScopedResource() } }
                        return Self.check(m,p,v,url.path)
                    }.value
                    message=checked?.package_verified == true ? "Fichier conforme au manifeste signé. Installation Apple non effectuée." : "Fichier invalide ou non approuvé."
                }
            } catch { message="Fichier illisible." }
        }
    }
    private static func check(_ manifest:String,_ signer:String,_ current:String,_ path:String?=nil) -> Result? {
        var request=["manifest":manifest,"signer":signer.trimmingCharacters(in:.whitespacesAndNewlines),"current":current,"platform":"ios"]
        if let path { request["package_path"]=path }
        guard let data=try? JSONSerialization.data(withJSONObject:request),data.count<=32768 else { return nil }
        let input=Array(data);var output=[UInt8](repeating:0,count:32768)
        let count=input.withUnsafeBufferPointer { src in
            output.withUnsafeMutableBufferPointer { dst in nexus_check_update(src.baseAddress,src.count,dst.baseAddress,dst.count) }
        }
        guard count>0,count<=32768 else { return nil }
        return try? JSONDecoder().decode(Result.self,from:Data(output.prefix(Int(count))))
    }
    private func verify() {
        guard let result=Self.check(manifest,signer,current) else { message="Manifeste invalide ou non approuvé.";return }
        let status=result.status=="update_available" ? "Nouvelle version signée" : (result.status=="current" ? "Version actuelle" : "Ancienne version refusée")
        message=status+"\n"+result.version+" · "+result.artifact+"\nBLAKE3 : "+result.blake3+"\nFichier non vérifié."
    }
}
