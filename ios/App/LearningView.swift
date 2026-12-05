import SwiftUI
import UniformTypeIdentifiers
struct LearningView: View {
    struct Report:Decodable {
        let train_rows:Int;let test_rows:Int;let accuracy:Double;let balanced_accuracy:Double
        let majority_baseline:Double;let candidate_meets_minimum:Bool;let suggestion:String?
    }
    @State private var selecting=false
    @State private var plan=""
    @State private var busy=false
    @State private var message=""
    @State private var report:Report?
    var body:some View {
        Form {
            Section("Apprentissage expérimental") {
                Text("Plan JSON : train et test contiennent des identifiants de révision signée et des étiquettes. query contient le texte à classifier. Les étiquettes ne sont pas certifiées. Aucun modèle n’est automatiquement activé.").font(.footnote)
                Button("Choisir le plan JSON"){selecting=true}.disabled(busy)
                Text(plan.isEmpty ? "Aucun plan choisi" : "Plan chargé")
                Button("Entraîner et évaluer"){evaluate()}.disabled(busy || plan.isEmpty)
                Text(message)
            }
            if let r=report {
                Section("Résultats du test") {
                    Text("Entraînement : \(r.train_rows) · Test : \(r.test_rows)")
                    Text("Exactitude : \(r.accuracy,format:.percent.precision(.fractionLength(1)))")
                    Text("Exactitude équilibrée : \(r.balanced_accuracy,format:.percent.precision(.fractionLength(1)))")
                    Text("Référence majoritaire : \(r.majority_baseline,format:.percent.precision(.fractionLength(1)))")
                    Text(r.candidate_meets_minimum ? "Seuils expérimentaux atteints" : "Évaluation insuffisante pour une suggestion")
                    if let suggestion=r.suggestion {Text("Suggestion : "+suggestion)}
                    Text("Aucun modèle activé. Ces résultats ne certifient pas une intelligence générale.")
                }
            }
        }.navigationTitle("NEXUS Learning")
        .fileImporter(isPresented:$selecting,allowedContentTypes:[.json]){result in
            plan="";report=nil
            do {
                let url=try result.get();let access=url.startAccessingSecurityScopedResource()
                defer{if access{url.stopAccessingSecurityScopedResource()}}
                let data=try DraftLibrary.read(url,limit:65536)
                guard let value=String(data:data,encoding:.utf8) else{throw DraftError.invalid}
                plan=value;message="Plan prêt à évaluer."
            }catch{message="Plan illisible."}
        }
    }
    private func evaluate(){
        let input=plan;busy=true;report=nil;message="Évaluation…"
        Task{
            defer{busy=false}
            do{let data=try await Task.detached{try SignedTextView.request("learn-evaluate",capsule:input)}.value;report=try JSONDecoder().decode(Report.self,from:data);message="Évaluation terminée."}
            catch{message="Plan invalide, documents absents, données répétées ou bibliothèque occupée."}
        }
    }
}
