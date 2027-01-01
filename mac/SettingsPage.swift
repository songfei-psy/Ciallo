import SwiftUI

struct SettingsPage:View {
    @ObservedObject var m:Model
    var t:Term {m.plan}
    var fromMonth:Bool {m.formSource}
    var body:some View {
        HStack(alignment:.top,spacing:20){
            sidebar.frame(width:202)
            VStack(alignment:.leading,spacing:15){
                HStack{
                    Text(m.panel.rawValue).type(23,ink,.semibold)
                    Spacer()
                    if m.panel == .plan {Tag("北京时间",sub)}
                    if m.panel == .fields {
                        Picker("填写来源",selection:$m.formSource){
                            Text("学期设置").tag(false)
                            Text("月度条件").tag(true)
                        }.labelsHidden().pickerStyle(.segmented).frame(width:175)
                    }
                }.frame(height:32)
                switch m.panel{
                case .plan: planEditor
                case .login: login
                case .fields: fields
                case .papers: papers
                }
            }
        }.disabled(m.busy)
    }
    func icon(_ p:Panel)->String{
        switch p {
        case .plan:return "calendar"
        case .login:return "person.crop.circle"
        case .fields:return "list.bullet.rectangle"
        case .papers:return "doc.text"
        }
    }
    var sidebar:some View {
        VStack(alignment:.leading,spacing:17){
            VStack(spacing:4){
                ForEach(Panel.allCases,id:\.self){part in
                    let active=part==m.panel
                    Button{m.nav(.settings,part);m.formSource=false}label:{
                        HStack(spacing:11){
                            Image(systemName:icon(part)).frame(width:19)
                            Text(part.rawValue)
                            Spacer()
                        }.type(14,active ? forest:ink,active ? .semibold:.regular)
                            .padding(.horizontal,14).frame(height:42)
                            .background(RoundedRectangle(cornerRadius:9).fill(active ? mint:Color.clear)).contentShape(Rectangle())
                    }.buttonStyle(.plain)
                }
            }.panel(8)
            VStack(alignment:.leading,spacing:12){
                Head("后台运行")
                Text(m.enabled ? m.liveLabel+" · "+hourText(m.activeHour):"未启用").type(13,sub)
                if m.enabled {Caption("腾讯会议账号 · "+m.plan.account)}
                if m.enabled{
                    Act("立即执行","play",.link){m.show(.run)}
                    Act("停用后台","pause",.link){m.show(.pause)}
                }
                Rule()
                Act("本机自检","checkmark.shield",.link){m.diagnose()}
            }.panel(18)
        }
    }
    var planEditor:some View{
        VStack(alignment:.leading,spacing:16){
            VStack(alignment:.leading,spacing:15){
                HStack(spacing:18){
                    Field("开始日期"){DayPicker("学期开始",$m.plan.begin)}
                    Field("结束日期"){DayPicker("学期结束",$m.plan.end)}
                    Field("组会日"){IndexPicker("组会日",weekNames,$m.plan.weekday)}
                    Field("每天检查"){IndexPicker("每天检查",(0...23).map(hourText),$m.plan.hour)}
                }
                Field("预约主题 · 线上线下共用"){TextField("主题",text:$m.plan.purpose).entry()}
                Rule()
                HStack {
                    Dot("video")
                    VStack(alignment:.leading,spacing:4){Text(t.service("video")).type(15,ink,.semibold);Act("切换腾讯会议账号","chevron.right",.link){m.nav(.settings,.login)}}
                    Spacer()
                    Option("线上开始",Array(clocks.prefix(42)),$m.plan.start).frame(width:95)
                    Text("至  "+t.stop).type(14,ink).frame(width:110,alignment:.leading)
                    IndexPicker("线上后台模式",modes,$m.plan.video).frame(width:127)
                }
                Rule()
                HStack{
                    Dot("building.2")
                    VStack(alignment:.leading,spacing:4){
                        Text(t.service("room")).type(15,ink,.semibold)
                        Act("更换会议室","chevron.right",.link){m.formSource=false;m.nav(.settings,.login)}
                    }
                    Spacer()
                    Option("线下开始",Array(clocks[16...42]),$m.plan.roomStart).frame(width:95)
                    Text("至").type(13,sub)
                    Option("线下结束",Array(clocks[18...44]),$m.plan.roomEnd).frame(width:90)
                    IndexPicker("线下后台模式",modes,$m.plan.room).frame(width:127)
                }
            }.panel()
            summary
        }
    }
    var planned:[Date] {
        let start=calendar.startOfDay(for:t.begin),end=calendar.startOfDay(for:t.end)
        guard start<=end, end<=add(366,start) else{return []}
        let first=add((t.weekday-wd(start)+7)%7,start)
        return (0..<53).map{add(7*$0,first)}.filter{$0<=end && (iso($0)>iso(Date()) || (iso($0)==iso(Date()) && t.start>String(timestamp().suffix(5))))}
    }
    var summary:some View{
        let days=planned
        let same=t == Term(m.config.items("terms").last ?? [:],hour:m.activeHour,enabled:m.enabled)
        return VStack(alignment:.leading,spacing:13){
            HStack {
                if let first=days.first {
                    Text("共 \(days.count) 场待开  ·  首份通知 "+short(add(-2,first))).type(15,ink,.semibold)
                }else{Text("请检查学期范围和星期").type(14,amber,.medium)}
                Spacer()
                Tag(same && m.enabled ? "当前设置":"预览中",same && m.enabled ? forest:sub)
            }
            if m.enabled && t.roomNumber != Term(m.config.items("terms").last ?? [:]).roomNumber {
                Caption("已启用的计划仍使用 "+Term(m.config.items("terms").last ?? [:]).roomNumber+"。确认新计划后才会切换会议室。")
            } else {Caption("会前两天读取腾讯文档。换学期后保留已有预约，按新设置处理生效日以后的场次。")}
            HStack(spacing:16){
                if !same {Act("还原","arrow.uturn.backward",.link){m.restoreTerm()}}
                Act("只读核对计划","",.link){m.auditPlan()}
                Spacer()
                Act("预览日期与权限","chevron.right",.primary){m.reviewPlan()}
            }
        }.panel(19)
    }
    func sessionLine(_ k:String)->some View{
        let s=m.session(t.channel(k))
        return HStack(spacing:12){
            Dot(k=="video" ? "video":"building.2")
            VStack(alignment:.leading,spacing:4){
                HStack{
                    if k=="video" { VideoPicker(m:m) }
                    else {Text("北大会议室").type(15,ink,.semibold)}
                    if s=="login" {Tag("请登录",amber).fixedSize()}
                    else if s=="checked" {Tag("本次已验证").fixedSize()}
                    else {Tag("待登录").fixedSize()}
                }
                Caption(k=="video" ? (m.enabled && Scheduler.canBook(m.config) ? "本次组会、月度预约和后台共用此账号。已启用的自动补订将继续执行。":"本次组会、月度预约和后台共用此账号。切换时保留已有预约。"):"需要可信校园网，HTTP 平台需本人输入图片验证码。")
            }.frame(maxWidth:.infinity,alignment:.leading)
            Act("登录"+t.school(k),"arrow.up.right"){m.login(k,for:t)}.fixedSize()
        }
    }
    @ViewBuilder var login:some View{
        VStack(alignment:.leading,spacing:16){
            Caption("使用 macOS 自带的 WebKit。退出后请按需重新登录，后台核对不会弹出登录窗口。")
            sessionLine("video")
            if t.pku { PKUFields(m:m) }
            Rule()
            sessionLine("room")
            Rule()
            HStack(spacing:12){
                Dot("doc.text")
                VStack(alignment:.leading,spacing:4){
                    Text("腾讯文档").type(15,ink,.semibold)
                    Caption("使用可免登录查看的「汇报名单」。")
                }
                Spacer()
                Act("打开文档","arrow.up.right",.link){m.openSheet()}
            }
        }.panel(19)
        VStack(alignment:.leading,spacing:13){
            HStack {
                Head("校内预约资料")
                Spacer()
                Act("从钥匙串读取","key",.link){m.loadContact()}
            }
            RoomField(m:m,monthly:false)
            Rule()
            if m.editingContact {
                HStack{
                    Field("联系人"){TextField("联系人",text:$m.form.contact).entry()}
                    Field("校园卡号"){SecureField("校园卡号",text:$m.form.card).entry()}
                }
                HStack{
                    Field("联系电话"){SecureField("联系电话",text:$m.form.phone).entry()}
                    Field("电子邮件"){TextField("电子邮件",text:$m.form.email).entry()}
                }
                Field("预约说明 · 选填"){TextField("可留空",text:$m.form.detail).entry()}
                HStack {
                    Act("清空并收起","",.link){m.form=Contact();m.editingContact=false}
                    Spacer()
                    Act("存入钥匙串","lock",.primary){m.saveContact()}
                }
                Caption("手动预填和手动提交使用本页当前输入。自动补订仅读取已存入本机钥匙串的资料。")
            }else{
                Caption("只读核对无需联系人。预填或预约时使用，登录密码由你在学校网页输入。")
                Act("填写预约资料","pencil"){m.editingContact=true}
            }
        }.panel(19)
    }
    var fields:some View{
        let current=fromMonth ? m.monthly:t
        let day=fromMonth ? (!m.expanded.isEmpty ? m.expanded:(m.reviews["video"]?.picked.sorted().first ?? current.dates(in:m.month).first ?? "")):(planned.first.map(iso) ?? "")
        let password=String(day.replacingOccurrences(of:"-",with:"").suffix(6))
        return VStack(alignment:.leading,spacing:15){
            Caption("选择会议室后可核对网页字段。此页不会提交预约。")
            VStack(alignment:.leading,spacing:12){
                HStack{
                    Head(current.service("video"))
                    Spacer()
                    if current.pku {
                        Act("检查表单","checkmark.circle",.link){
                            m.request(["operation":"video_probe","videoProvider":"pku"],"核对北大可选人数，不提交申请…"){r in m.message(r.s("message"))}
                        }
                    }
                }
                KeyValue("主题",current.purpose)
                KeyValue("日期与时间","所选日期  ·  "+current.range("video")+"  ·  180 分钟")
                KeyValue("类型与容量",current.pku ? "北京大学教育版 · 单次会议 · 优先 50 人，不可选时自动换档":"腾讯会议  ·  50 人")
                KeyValue("会议密码","开会日期 YYMMDD"+(day.isEmpty ? "":"  ·  "+day+" 对应 "+password))
                KeyValue("其他信息",current.pku ? "优先选够用的最小档，只有小档时选最大档。门户可能记住预填内容。":"不添加参会人或联席主持人，保留默认值。审批后读取会议号。")
            }.panel(18)
            VStack(alignment:.leading,spacing:12){
                HStack{Head("北大会议室");Spacer();Act("预约资料","chevron.right",.link){m.nav(.settings,.login)}}
                RoomField(m:m,monthly:fromMonth)
                KeyValue("地点与时段",current.service("room")+"  ·  所选日期  ·  "+current.range("room"))
                KeyValue("主题",current.purpose)
                KeyValue("资料","联系人、校园卡号、电话、邮箱及选填说明")
                KeyValue("校内须知","预填不勾选同意。正式预约须先确认日期和须知。")
            }.panel(18)
        }
    }
    @ViewBuilder var papers:some View{
        VStack(alignment:.leading,spacing:14){
            HStack(spacing:16){
                Head("腾讯文档")
                Spacer()
                Act("打开当前文档","arrow.up.right",.link){m.openSheet()}.disabled(m.sheetURL.isEmpty)
                Act("下载模板","arrow.down.to.line",.small){m.saveTemplate(NSApp.keyWindow)}
            }
            Field("组会排期链接"){
                TextField("https://docs.qq.com/sheet/…",text:Binding(
                    get:{m.sheetInput ?? m.sheetURL},
                    set:{m.sheetInput=$0;m.message()}
                )).entry().accessibilityLabel("腾讯在线表格链接")
            }
            HStack(spacing:12){
                Caption("免登录可查看。首次使用请验证并保存链接。")
                Spacer(minLength:4)
                if m.sheetChanged{
                    Act("还原","arrow.uturn.backward",.link){m.sheetInput=nil;m.message()}
                }
                Act("检查格式","checkmark.circle",.link){m.checkSheet()}
                    .disabled((m.sheetInput ?? m.sheetURL).trimmingCharacters(in:.whitespacesAndNewlines).isEmpty)
                if m.sheetChanged{
                    Act("验证并保存","",.primary){m.checkSheet(save:true)}
                        .disabled((m.sheetInput ?? "").trimmingCharacters(in:.whitespacesAndNewlines).isEmpty)
                }
            }
            if m.agent.legacySheetRunner {
                HStack {
                    Text(m.sheetChanged ? "保存时同步更新旧版后台，保留原计划及权限。" : "后台有可用的读取更新。同步后保留原计划及权限。")
                        .type(12,amber).fixedSize(horizontal:false,vertical:true)
                    Spacer()
                    if !m.sheetChanged {
                        Act("同步读取规则","arrow.triangle.2.circlepath",.small){m.syncReader()}
                    }
                }
            }
            Rule()
            KeyValue("汇报名单","只填实际开会的日期。没有排期的周自动跳过，保留已有预约。")
            KeyValue("备注","文献汇报从备注栏开始，每格填一篇完整题目，向右连续填写，遇空格停止。个人进展无需题目，不下载 PDF。")
            Act("回放 12 月 23 日样例","play.circle",.link){m.example()}
        }.panel(19)
        VStack(alignment:.leading,spacing:16){
            HStack{
                Head("文献下载")
                Spacer()
                Toggle("文献汇报自动下载 PDF",isOn:$m.autoPDF).toggleStyle(.switch)
                    .onChange(of:m.autoPDF){_,on in defaults.set(on,forKey:"auto")}
            }
            HStack(spacing:12){
                Image(systemName:"folder").foregroundColor(forest)
                Text((m.folder as NSString).abbreviatingWithTildeInPath).lineLimit(1).truncationMode(.middle).help(m.folder)
                Spacer()
                Act("更改目录","",.small){m.selectFolder(NSApp.keyWindow)}
                Act("打开目录","",.small){m.showFolder()}
            }
            Caption("仅查找公开 PDF。没有可用全文时仍可复制通知。下载设置会立即在本机生效。")
        }.panel()
    }
}
