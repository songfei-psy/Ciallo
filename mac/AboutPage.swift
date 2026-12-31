import SwiftUI

struct Contributor: Decodable, Identifiable {
    let name: String
    let role: String
    var id: String { name }
    static let all: [Contributor] = {
        let url = assets.appendingPathComponent("ccnn/credits.json")
        guard let data = try? Data(contentsOf: url),
              let rows = try? JSONDecoder().decode([Contributor].self, from: data) else {return []}
        return rows
    }()
}

// Keep the original view mounted so dismissing credits preserves edits and scroll position.
struct AboutPage: View {
    let dismiss: () -> Void

    var body: some View {
        ZStack {
            ink.opacity(0.22)
                .onTapGesture(perform: dismiss)
                .accessibilityHidden(true)
            VStack(spacing: 0) {
                Image(nsImage: AppBrand.icon).resizable().interpolation(.high)
                    .frame(width: 76, height: 76)
                    .clipShape(RoundedRectangle(cornerRadius: 20, style: .continuous))
                    .overlay(RoundedRectangle(cornerRadius: 20, style: .continuous)
                        .strokeBorder(ink.opacity(0.10)))
                    .accessibilityHidden(true)
                Text(verbatim: AppBrand.title)
                    .font(.system(size: 21, weight: .semibold, design: .rounded))
                    .foregroundColor(ink)
                    .padding(.top, 14)
                Text("版本 "+AppBrand.version).type(12, sub).padding(.top, 6)
                HStack(spacing: 12) {
                    Rule()
                    Text("开发者").type(13, forest, .semibold).fixedSize()
                    Rule()
                }.padding(.top, 24).padding(.bottom, 18)
                VStack(spacing: 14) {
                    ForEach(Contributor.all) { person in
                        HStack {
                            Text(person.name).type(15, ink, .semibold)
                            Spacer()
                            Text(person.role).type(14, sub)
                        }.accessibilityElement(children: .combine)
                    }
                }
            }
            .padding(.horizontal, 32).padding(.vertical, 30)
            .frame(width: 380)
            .background(RoundedRectangle(cornerRadius: 20,style:.continuous)
                .fill(Color.white).shadow(color:ink.opacity(0.16),radius:20,y:8))
            .overlay(alignment: .topTrailing) {
                Button(action:dismiss) {
                    Image(systemName:"xmark").type(12,sub,.semibold)
                        .frame(width:26,height:26).background(Circle().fill(canvas))
                        .contentShape(Circle())
                }.buttonStyle(.plain).keyboardShortcut(.cancelAction)
                    .accessibilityLabel("关闭关于 Ciallo").help("关闭（Esc）")
                    .padding(14)
            }
            .accessibilityElement(children: .contain)
            .accessibilityLabel("关于 Ciallo")
            .accessibilityAddTraits(.isModal)
        }
    }
}
