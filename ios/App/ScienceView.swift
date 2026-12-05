import SwiftUI
struct ScienceView: View {
    @State private var expression="fraction 1 3 1 6 +"
    @State private var result=""
    var body:some View {
        Form {
            Section("Calculs exacts") {
                Text("fraction 1 3 1 6 +\nlinear 3 2\ngcd 12 18\nlcm 12 18\nmean 1 2 4\nstats 1 4 2 3\npoly 2 3 4 5").font(.system(.footnote,design:.monospaced))
                TextField("Expression",text:$expression).autocorrectionDisabled().textInputAutocapitalization(.never)
                Button("Calculer hors ligne") {
                    do{let data=try SignedTextView.request("scientific",capsule:expression);let r=try JSONSerialization.jsonObject(with:data) as? [String:Any];result=r?["result"] as? String ?? "Erreur."}
                    catch{result="Expression invalide ou dépassement."}
                }
                Text(result).textSelection(.enabled)
            }
            Section { Text("Entiers 64 bits en entrée, calcul intermédiaire vérifié sur 128 bits. Les fractions sont exactes. Ce laboratoire ne constitue pas un moteur général de calcul symbolique.").font(.footnote) }
        }.navigationTitle("Calcul scientifique")
    }
}
