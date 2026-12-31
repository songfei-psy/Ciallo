import SwiftUI

let forest=Color(red:0.055,green:0.405,blue:0.333)
let mint=Color(red:0.902,green:0.960,blue:0.936)
let ink=Color(red:0.088,green:0.178,blue:0.168)
let sub=Color(red:0.347,green:0.421,blue:0.408)
let line=Color(red:0.876,green:0.904,blue:0.891)
let canvas=Color(red:0.963,green:0.973,blue:0.967)
let amber=Color(red:0.606,green:0.331,blue:0.078)
let cream=Color(red:1,green:0.966,blue:0.904)
extension View {
    func type(_ size:CGFloat=13,_ color:Color=ink,_ weight:Font.Weight = .regular)->some View{
        self.font(.system(size:size,weight:weight)).foregroundColor(color)
    }
    func surround(_ bg:Color = .white,_ radius:CGFloat=14,_ border:Color=line)->some View{
        background(RoundedRectangle(cornerRadius:radius,style:.continuous).fill(bg))
            .overlay(RoundedRectangle(cornerRadius:radius,style:.continuous).strokeBorder(border,lineWidth:1))
    }
    func panel(_ padding:CGFloat=22)->some View{
        self.frame(maxWidth:.infinity,alignment:.leading).padding(padding).surround()
    }
    func entry()->some View{
        self.textFieldStyle(.plain).type(14).padding(.horizontal,11).frame(height:34).surround(.white,7)
    }
}
struct Rule:View {var body:some View{Rectangle().fill(line).frame(height:1)}}
struct Dot:View {
    let name:String
    var tone:Color=forest
    init(_ name:String,_ tone:Color=forest){self.name=name;self.tone=tone}
    var body:some View{
        Image(systemName:name).font(.system(size:16,weight:.medium)).foregroundColor(tone)
            .frame(width:36,height:36).background(RoundedRectangle(cornerRadius:10).fill(tone==forest ? mint:cream))
    }
}
struct Tag:View {
    var title:String
    var color:Color
    init(_ t:String,_ c:Color=forest){title=t;color=c}
    var body:some View {
        Text(title).type(12,color,.medium).padding(.horizontal,10).frame(height:24)
            .background(Capsule().fill(color==forest ? mint:(color==amber ? cream:canvas)))
    }
}
enum Kind {case primary,normal,link,small,danger}
struct ActStyle:ButtonStyle {
    @Environment(\.isEnabled) var enabled
    let kind:Kind
    func makeBody(configuration c:Configuration)->some View{
        let primary=kind == .primary || kind == .danger
        let link=kind == .link
        let bg:Color=primary ? (kind == .danger ? amber:forest):(link ? .clear:.white)
        return c.label.type(kind == .small ? 12:13,primary ? .white:(link ? forest:ink),.medium)
            .lineLimit(1).padding(.horizontal,link ? 0:(kind == .small ? 10:15))
            .frame(height:link ? 24:(kind == .small ? 29:35))
            .surround(bg,8,primary || link ? .clear:line)
            .opacity(enabled ? (c.isPressed ? 0.55:1):0.40)
            .contentShape(Rectangle())
    }
}
struct Act:View {
    let title:String, icon:String
    let kind:Kind
    let action:()->Void
    init(_ title:String,_ icon:String="",_ kind:Kind = .normal,action:@escaping ()->Void){
        self.title=title;self.icon=icon;self.kind=kind;self.action=action
    }
    var body:some View {
        Button(action:action){
            HStack(spacing:6){
                if !icon.isEmpty{Image(systemName:icon)}
                if !title.isEmpty{Text(title)}
            }
        }.buttonStyle(ActStyle(kind:kind))
    }
}
struct Caption:View {
    let text:String
    init(_ value:String){text=value}
    var body:some View{Text(text).type(13,sub).lineSpacing(3).fixedSize(horizontal:false,vertical:true)}
}
struct Head:View {
    let text:String
    init(_ value:String){text=value}
    var body:some View{Text(text).type(18,ink,.semibold)}
}
struct KeyValue:View {
    let name:String,value:String
    init(_ name:String,_ value:String){self.name=name;self.value=value}
    var body:some View{
        HStack(alignment:.top,spacing:12){
            Text(name).type(13,sub).frame(width:90,alignment:.leading)
            Text(value).type(14).lineSpacing(3).fixedSize(horizontal:false,vertical:true).textSelection(.enabled)
            Spacer(minLength:0)
        }
    }
}
struct Field<Content:View>:View {
    let title:String,content:Content
    init(_ title:String,@ViewBuilder _ content:()->Content){self.title=title;self.content=content()}
    var body:some View {
        VStack(alignment:.leading,spacing:6){Text(title).type(12,sub);content}
            .frame(maxWidth:.infinity,alignment:.leading)
    }
}
struct Option:View {
    var label:String,values:[String]
    @Binding var selected:String
    init(_ label:String,_ values:[String],_ selected:Binding<String>){
        self.label=label;self.values=values;_selected=selected
    }
    var body:some View{
        Picker(label,selection:$selected){ForEach(values,id:\.self){ Text($0).tag($0) }}.labelsHidden().controlSize(.large)
    }
}
struct IndexPicker:View {
    var label:String,values:[String]
    @Binding var selected:Int
    init(_ label:String,_ values:[String],_ selected:Binding<Int>){
        self.label=label;self.values=values;_selected=selected
    }
    var body:some View{
        Picker(label,selection:$selected){ForEach(values.indices,id:\.self){i in Text(values[i]).tag(i)}}.labelsHidden().controlSize(.large)
    }
}
struct DayPicker:View {
    let label:String
    @Binding var day:Date
    init(_ label:String,_ day:Binding<Date>){self.label=label;_day=day}
    var body:some View {
        DatePicker(label,selection:$day,displayedComponents:.date).labelsHidden().datePickerStyle(.field)
            .environment(\.calendar,calendar).environment(\.timeZone,calendar.timeZone)
            .controlSize(.large)
    }
}
struct Illustration:View {
    let day:Date
    var body:some View{
        ZStack {
            Circle().fill(mint).frame(width:112,height:112)
            VStack(spacing:0){
                Text("\(calendar.component(.month,from:day)) 月").type(12,.white,.semibold)
                    .frame(width:72,height:23).background(forest)
                Text(String(calendar.component(.day,from:day))).type(30,ink,.semibold)
                    .frame(width:72,height:48).background(Color.white)
            }.clipShape(RoundedRectangle(cornerRadius:11))
                .shadow(color:forest.opacity(0.16),radius:6,x:0,y:4)
            Image(systemName:"clock.fill").font(.system(size:25)).foregroundColor(forest)
                .background(Circle().fill(Color.white).frame(width:30,height:30)).offset(x:31,y:27)
        }
    }
}
