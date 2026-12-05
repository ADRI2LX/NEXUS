import SwiftUI
struct PeerView: View {
    struct Peer: Decodable, Identifiable {
        let endpoint: String
        let identity_fingerprint: String
        let certificate_fingerprint: String
        var id: String { endpoint + identity_fingerprint + certificate_fingerprint }
    }
    @State private var target = ""
    @State private var peers: [Peer] = []
    @State private var busy = false
    @State private var message = ""
    var body: some View {
        Form {
            Section("Réseau local") {
                Text("Adresse IPv4 privée connue et port UDP, par exemple 192.168.1.20:45879. La réponse signée ne constitue pas une approbation.").font(.footnote)
                TextField("IPv4:port", text: $target).autocorrectionDisabled().textInputAutocapitalization(.never)
                Button("Découvrir l’appareil") {
                    let address = target.trimmingCharacters(in: .whitespacesAndNewlines)
                    busy = true; peers = []; message = "Recherche…"
                    Task {
                        let result = await Task.detached(priority: .userInitiated) { Self.scan(address) }.value
                        peers = result ?? []; message = result == nil ? "Adresse invalide, autorisation ou réseau indisponible." : (peers.isEmpty ? "Aucune réponse." : "Réponse signée — non approuvée.")
                        busy = false
                    }
                }.disabled(busy)
                Text(message)
            }
            ForEach(peers) { peer in
                Section(peer.endpoint) {
                    Text("Identité").font(.caption)
                    Text(peer.identity_fingerprint).font(.system(.footnote, design: .monospaced)).textSelection(.enabled)
                    Text("Certificat").font(.caption)
                    Text(peer.certificate_fingerprint).font(.system(.footnote, design: .monospaced)).textSelection(.enabled)
                }
            }
        }.navigationTitle("Appareils NEXUS")
    }
    private static func scan(_ target: String) -> [Peer]? {
        let input = Array(target.utf8)
        guard !input.isEmpty, input.count <= 64 else { return nil }
        var output = [UInt8](repeating: 0, count: 32768)
        let count = input.withUnsafeBufferPointer { source in
            output.withUnsafeMutableBufferPointer { dest in
                nexus_discover_peers(source.baseAddress, source.count, dest.baseAddress, dest.count)
            }
        }
        guard count > 0, count <= 32768 else { return nil }
        return try? JSONDecoder().decode([Peer].self, from: Data(output.prefix(Int(count))))
    }
}
