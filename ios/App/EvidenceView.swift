import SwiftUI
struct EvidenceView:View {
    struct Hit:Decodable,Identifiable {let id:String;let title:String;let author:String;let excerpt:String;let byte_offset:Int;let matched_terms:Int}
    @State private var query=""
    @State private var hits:[Hit]=[]
    @State private var busy=false
    @State private var message=""
    var body:some View {
        Form {
            Section("Recherche locale") {
                Text("Passages exacts de documents signés. Ce moteur ne génère pas de réponses et ne certifie pas la vérité.").font(.footnote)
                TextField("Termes de recherche",text:$query)
                Button("Chercher les preuves"){search()}.disabled(busy)
                Text(message)
            }
            ForEach(hits){h in
                Section(h.title){
                    Text(h.excerpt).textSelection(.enabled)
                    Text(h.id).font(.caption).textSelection(.enabled)
                    Text("UTF-8 +\(h.byte_offset) · \(h.matched_terms) termes").font(.caption)
                }
            }
        }.navigationTitle("Assistant de preuves")
    }
    private func search(){
        let q=query.trimmingCharacters(in:.whitespacesAndNewlines);busy=true;hits=[];message="Recherche…"
        Task {
            defer{busy=false}
            do{
                let data=try await Task.detached{try SignedTextView.request("evidence",capsule:q)}.value
                hits=try JSONDecoder().decode([Hit].self,from:data);message=hits.isEmpty ? "Aucun passage correspondant." : "\(hits.count) passages vérifiés"
            }catch{message="Recherche refusée."}
        }
    }
}
