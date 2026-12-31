import SwiftUI

struct DetailPage:View {
    @ObservedObject var m:Model
    let section:Extra
    @State var showDates=false
    var title:String {
        switch section{
        case .logs:return "运行记录"
        case .inbox:return "通知箱"
        case .diagnostic:return m.diagnostic.hasPrefix("计划核对") ? "只读核对":"本机自检"
        case .authorize:return "确认后台计划"
        case .submit:return "确认手动预约"
        case .pause:return "停用后台"
        case .run:return "立即执行已启用计划"
        }
    }
    var body:some View{
        VStack(alignment:.leading,spacing:17){
            HStack(spacing:16){
                Act("返回"+m.page.rawValue,"chevron.left",.link){m.nav(m.page)}
                Text(title).type(22,ink,.semibold)
                Spacer()
            }
            switch section{
            case .authorize:authorize
            case .submit:submit
            case .run,.pause:manage
            case .inbox:inbox
            case .logs:logs
            case .diagnostic:
                Text(m.diagnostic).type(14,ink).lineSpacing(6).textSelection(.enabled).panel()
            }
        }.disabled(m.busy)
    }
    var inbox:some View{
        let items=m.board.items("drafts")
        return VStack(alignment:.leading,spacing:15){
            if items.isEmpty {Caption("还没有后台通知。会前两天生成后，会同时出现在本次组会和这里。")}
            ForEach(items.indices,id:\.self){i in
                let d=items[i]
                HStack(spacing:16){
                    Text(d.s("day")).type(16,ink,.medium)
                    Tag(d.s("status"),d.s("status")=="通知已生成" ? forest:amber)
                    Text(d.s("stamp")).type(13,sub)
                    Spacer()
                    Act("查看","chevron.right",.small){if let date=dateOf(d.s("day")){m.choose(date)}}
                }
                if i+1<items.count {Rule()}
            }
        }.panel()
    }
    var logs:some View{
        let records=m.board.items("runs")
        return VStack(alignment:.leading,spacing:16){
            if let err=try? String(contentsOf:m.agent.base.appendingPathComponent("last-error.txt"),encoding:.utf8){
                Text(err).type(13,amber)
            }
            if records.isEmpty {Caption("还没有运行记录。")}
            else{
                Picker("运行时间",selection:$m.logIndex){
                    ForEach(records.indices,id:\.self){i in
                        Text(records[i].s("stamp")+"    "+records[i].s("summary")).tag(i)
                    }
                }.frame(maxWidth:430).controlSize(.large)
                Rule()
                if records.indices.contains(m.logIndex){
                    Text(verbatim:records[m.logIndex].s("details")).type(14).lineSpacing(7).textSelection(.enabled)
                }
            }
            HStack{
                Act("登录与资料","person.crop.circle",.link){m.formSource=false;m.nav(.settings,.login)}
                Spacer()
                Caption("最近 30 次后台运行")
            }
        }.panel()
    }
    func agreement(_ number:String)->some View{
        VStack(alignment:.leading,spacing:10){
            Text("北大校内预约须知").type(14,ink,.semibold)
            Caption(noticeRule)
            Toggle("我已阅读并同意以上须知，适用于此清单中的每场 "+number+" 预约",isOn:$m.agree).toggleStyle(.checkbox)
        }.frame(maxWidth:.infinity,alignment:.leading).padding(16).surround(cream,10,cream)
    }
    var authorize:some View {
        let t=m.plan,days=m.auth.mapAt("term").list("dates").filter{$0>=iso(Date())}
        let old=m.previous()
        return VStack(alignment:.leading,spacing:13){
            HStack{
                Tag(t.writing ? "将实际补订":"只读计划",t.writing ? amber:forest)
                Text("每"+weekNames[t.weekday]+"  ·  "+t.purpose).type(16,ink,.semibold)
                Spacer()
                Text("每日 "+hourText(t.hour)+"  ·  北京时间").type(14,sub)
            }
            Rule()
            ForEach(services,id:\.self){k in
                HStack(spacing:12){
                    Text(t.service(k)).type(14,ink,.medium).frame(width:136,alignment:.leading)
                    Text(t.range(k)).type(14)
                    Tag(modes[t.mode(k)],t.mode(k)==2 ? amber:sub)
                    if t.mode(k)==2 {
                        Caption(k=="video" ? (t.pku ? "创建单次会议并向北大提交会议号、邮箱、容量和申请理由。":"50 人，日期密码。平台可能向主持人发回执。"):"通过校内 HTTP 提交本机钥匙串中的预约资料。")
                    }
                }
            }
            Rule()
            Text("本期日期  ·  "+String(days.count)+" 场").type(14,ink,.semibold)
            Text(days.joined(separator:"   ")).type(13,ink).lineSpacing(4).fixedSize(horizontal:false,vertical:true)
            DisclosureGroup("查看通知和可核对日期",isExpanded:$showDates){
                Text(m.auth.list("dates").joined(separator:"\n")).type(13,sub).lineSpacing(4).frame(maxWidth:.infinity,alignment:.leading)
            }
            if !old.isEmpty {
                Caption("生效日前的旧计划继续执行，补订权限仅保留新旧计划都允许的部分。生效日之后切换到新排期。")
            }
            if t.room==2 {agreement(t.roomNumber)}
            Caption("将更新本机后台任务，若已过检查时间会立即补跑。会前两天读取文档，仅生成通知。不会自动取消或发布。")
            HStack {
                Act("返回修改"){m.nav(.settings,.plan)}
                Spacer()
                Act(t.writing ? "授权并启用自动补订":"启用只读计划","checkmark",t.writing ? .danger:.primary){m.authorize()}
                    .disabled(t.room==2 && !m.agree)
            }
        }.panel()
    }
    var submit:some View{
        let k=m.manualPlatform, room=k=="room"
        let dates=(m.reviews[k]?.picked ?? []).sorted()
        let overlaps=room ? [] : (m.reviews[k]?.overlaps ?? [])
        let existing=dates.filter{m.reviews[k]?.row($0).s("code")=="resource"}
        let onlyApply = !room && m.monthly.pku && !existing.isEmpty && dates.count==existing.count
        let action=onlyApply ? "仅提交资源申请" : "提交所选 \(dates.count) 场"
        return VStack(alignment:.leading,spacing:15){
            Text(m.monthly.service(k)+"     "+m.monthly.range(k)).type(17,ink,.semibold)
            KeyValue("主题",m.monthly.purpose)
            KeyValue("提交日期",dates.joined(separator:"、"))
            if room {
                KeyValue("资料来源",m.editingContact ? "页面当前输入的联系人及说明":"本机钥匙串中的联系人及说明")
                Caption("将通过校内 HTTP 发送联系人、校园卡号、电话、电子邮件和说明。请使用可信校园网。")
                agreement(m.monthly.roomNumber)
            }else{
                if m.monthly.pku {
                    if !existing.isEmpty {
                        KeyValue("只补资源申请",existing.map{d in d+" · "+(m.reviews[k]?.row(d).s("number") ?? "")}.joined(separator:"、"))
                    }
                    Caption(onlyApply ? "使用已核实的会议号，不再创建会议。仅向北大提交会议号、邮箱、申请人数和理由。优先 50 人，不可选时自动换档。" : "北大教育版单次会议，3 小时，日期密码。已有会议只补申请。向北大提交会议号、邮箱、人数及理由。优先 50 人，不可选时自动选择其他可用档位。")
                } else {
                    Caption("腾讯会议 50 人，每场 3 小时，按开会日期生成六位密码。不添加参会人，平台可能向主持人发送回执。")
                }
            }
            if !overlaps.isEmpty {
                KeyValue(m.monthly.peerName+"有记录",overlaps.joined(separator:"、"))
                Toggle("保留"+m.monthly.peerName+"的预约，同时用"+m.monthly.account+"办理上述场次",isOn:$m.agree)
                    .toggleStyle(.checkbox).frame(maxWidth:.infinity,alignment:.leading)
            }
            Caption(onlyApply ? "将实际申请北大资源，后台计划不变。已提交的申请不会重复办理。" : "将实际提交所选预约，后台计划不变。当前账号已有预约和冲突会跳过。")
            HStack{
                Act("取消"){m.nav(.month)}
                Spacer()
                Act(action,"",.danger){m.manualBooking(k,preview:false)}
                    .disabled(dates.isEmpty || ((room || !overlaps.isEmpty) && !m.agree))
            }
        }.panel()
    }
    var manage:some View{
        let pause=section == .pause, book=Scheduler.canBook(m.config)
        let future=m.upcoming
        return VStack(alignment:.leading,spacing:15){
            if pause{
                Head("停止后续自动检查、预约和通知生成")
                Caption("保留已提交的预约、生成的通知和本机记录。")
            }else{
                Head(book ? "本次运行可能提交已授权的空缺预约":"仅检查已确认的计划，不提交预约")
                Caption("已到通知时间时生成本地草稿。未确认的设置不生效。")
                ForEach(future.indices,id:\.self){i in
                    let e=future[i],t=Term(e.mapAt("term"))
                    KeyValue(e.s("day"),t.account+" "+t.range("video")+" "+modes[t.video]+"    "+t.roomNumber+" "+t.range("room")+" "+modes[t.room])
                }
            }
            HStack{
                Act("取消"){m.nav(.settings,.plan)}
                Spacer()
                Act(pause ? "确认停用":"执行已确认计划","",pause || book ? .danger:.primary){
                    if pause{m.stop()}else{m.run()}
                }
            }
        }.panel()
    }
}
