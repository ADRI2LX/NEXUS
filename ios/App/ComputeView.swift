import SwiftUI
struct ComputeView: View {
    @State private var expression = "2 3 +"
    @State private var expected = "5"
    @State private var result = ""
    var body: some View {
        Form {
            Section("Expression") {
                Text("Notation polonaise inversée : 2 3 +").font(.footnote)
                TextField("Expression",text:$expression).autocorrectionDisabled()
                TextField("Entier attendu",text:$expected)
                Button("Vérifier hors ligne",action:verify)
            }
            Section { NavigationLink("Calculs scientifiques exacts") { ScienceView() } }
            Section("Résultat"){Text(result.isEmpty ? "Aucun calcul effectué." : result)}
            Section { Text("Moteur Rust partagé · calcul entier borné, pas une preuve des prémisses.").font(.footnote) }
        }.navigationTitle("Laboratoire")
    }
    private func verify(){
        guard let wanted=Int64(expected.trimmingCharacters(in:.whitespacesAndNewlines)),expression.utf8.count<=16384 else {result="Entrée invalide.";return}
        let bytes=Array(expression.utf8)
        var value:Int64=0
        let status=bytes.withUnsafeBufferPointer{nexus_compute_evaluate($0.baseAddress,$0.count,&value)}
        guard status==0 else {result="Expression invalide ou moteur indisponible.";return}
        result="\(value) · "+(wanted==value ? "résultat conforme" : "résultat différent")
    }
}
