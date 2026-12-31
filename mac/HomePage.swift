import SwiftUI

struct HomePage:View {
    @ObservedObject var m:Model
    var item:Dict {m.draft}
    var hasText:Bool {!item.s("text").isEmpty}
    var scheduled:Bool {!m.current.isEmpty && !m.sample}
    var papers:[Dict] {item.items("papers")}
    var paper:Bool {item.flag("paper") || !item.s("pdf").isEmpty || papers.contains{!$0.s("file").isEmpty}}
    var waiting:Bool {scheduled && item.isEmpty && !m.current.flag("due")}
    var failed:Bool {item.s("status")=="排期待核对"}
    var stopped:Bool {item.s("status")=="停会"}
    var body:some View {
        VStack(alignment:.leading,spacing:20){
            heading.disabled(m.busy)
            HStack(alignment:.top,spacing:18){
                noticePanel
                VStack(alignment:.leading,spacing:16){
                    arrangements
                    if !m.sample && !m.serviceNeedsLogin.isEmpty {loginBox}
                    if paper {paperBox}
                }.frame(width:315).disabled(m.busy)
            }
        }
    }
    var heading:some View {
        HStack(spacing:14){
            if m.showingDate {
                DayPicker("选择组会日期",$m.choosingDate)
                Act("查看","",.small){m.choose(m.choosingDate)}
                Act("取消","",.link){m.showingDate=false}
            }else{
                Button{m.choosingDate=m.selected;m.showingDate=true}label:{
                    HStack(alignment:.center,spacing:8){
                        Text(year(m.selected)+" 年 "+short(m.selected)).type(25,ink,.semibold)
                        Text(weekNames[wd(m.selected)]).type(19,ink,.medium)
                        Image(systemName:"chevron.down").type(12,sub,.medium)
                    }
                }.buttonStyle(.plain).help("选择其他日期")
            }
            Text(m.effective.range("video")).type(16,sub,.medium).monospacedDigit()
            Spacer()
            if (m.pinned || m.sample || !m.manual.isEmpty) && !m.showingDate{
                Act("回到最近一场","arrow.uturn.backward",.link){m.pinned=false;m.reload(false)}
            }
            Act("通知箱","tray",.small){m.show(.inbox)}
        }.frame(height:34)
    }
    var noticePanel:some View {
        VStack(alignment:.leading,spacing:16){
            HStack(spacing:10){
                Head("组会通知")
                if hasText || stopped || failed {
                    Tag(item.s("status"),item.s("status")=="通知已生成" ? forest:(stopped ? sub:amber))
                }
                Spacer()
                if !m.sample && !m.editing && !item.isEmpty {
                    Act("重读文档","arrow.clockwise",.link){m.refreshNotice()}.disabled(m.busy)
                }
            }
            Rule()
            if m.editing {editForm.disabled(m.busy)}
            else if hasText {
                NoticeText(text:item.s("text"),sheetURL:m.sheetURL)
                if !item.s("note").isEmpty {
                    Text(item.s("note")).type(12,item.s("status")=="通知已生成" ? sub:amber).lineSpacing(3)
                }
                Rule()
                HStack(spacing:14){
                    if m.sample{Caption("历史样例 · 请勿转发")}
                    else {Act("调整本次信息","slider.horizontal.3",.link){m.beginEdit()}.disabled(m.busy)}
                    Spacer()
                    Act(m.sample ? "复制样例":(item.s("status")=="通知已生成" ? "复制通知":"复制草稿"),"doc.on.doc",.primary){
                        m.copy((m.sample ? "【历史样例，请勿转发】\n\n":"")+item.s("text"),"已复制到剪贴板，请核对后自行发送。")
                    }
                }
            }else{
                emptyState.frame(maxWidth:.infinity,minHeight:319).disabled(m.busy)
                Rule()
                HStack {
                    Image(systemName:"lock").type(12,sub)
                    Text("仅生成通知，由你复制发送").type(12,sub)
                    Spacer()
                    if waiting {Act("提前预览","eye",.link){m.readManual()}.disabled(m.busy)}
                    if !scheduled && !stopped {Act("填写本场信息","pencil",.link){m.beginEdit()}.disabled(m.busy)}
                }
            }
        }.panel(23)
    }
    @ViewBuilder var emptyState:some View {
        VStack(spacing:15){
            if stopped || failed {
                Image(systemName:stopped ? "calendar.badge.minus":"exclamationmark.circle").type(34,stopped ? sub:amber)
                Head(stopped ? "本次停会":"暂时无法生成通知")
                Caption(stopped ? "已跳过通知与文献下载，已有预约保留。":item.s("note","请检查腾讯文档后重读。"))
            }else if m.busy && item.s("status")=="读取中" {
                ProgressView();Caption("正在核对汇报安排…")
            }else if waiting {
                Illustration(day:m.dueDate).padding(.bottom,5)
                Text(short(m.dueDate)+"  "+hourText(m.activeHour)+" 生成通知").type(21,ink,.semibold)
                Caption("会前两天读取腾讯文档，以当时的汇报安排为准。")
            }else{
                Illustration(day:m.selected)
                Head(scheduled ? "已到通知生成时间":(m.enabled ? "此日期不在待办计划内":"选择一场组会"))
                if scheduled {Caption("后台将按计划处理，也可立即只读核对本场。")}
                Act("读取腾讯文档","doc.text",.primary){m.refreshNotice()}
                if !m.enabled {Act("设置学期计划","",.link){m.nav(.settings,.plan)}}
            }
        }.multilineTextAlignment(.center)
    }
    var editForm:some View {
        VStack(alignment:.leading,spacing:16){
            Field("组会时间"){TextField("时间",text:$m.timeText).entry()}
            Field("线下地点"){TextField("地点",text:$m.place).entry()}
            Field("腾讯会议号"){TextField("暂缺可留空",text:$m.number).entry()}
            Caption("只调整这份预览，不修改学期计划、网页预约或后台草稿。")
            HStack{Spacer();Act("取消"){m.editing=false};Act("更新预览","",.primary){m.readManual(true)}}
        }
    }
    func info(_ icon:String,_ name:String,_ desc:String,_ detail:String="",_ tone:Color=sub)->some View{
        HStack(alignment:.top,spacing:12){
            Dot(icon)
            VStack(alignment:.leading,spacing:5){
                Text(name).type(15,ink,.medium)
                Text(desc).type(13,sub).lineSpacing(3)
                if !detail.isEmpty{Text(detail).type(12,tone,.medium).textSelection(.enabled)}
            }
            Spacer(minLength:0)
        }
    }
    func record(_ k:String)->String {
        if m.sample {return ""}
        if scheduled && m.effective.mode(k)==0{return "本场未启用核对"}
        let row=m.local[k] ?? [:]
        if !row.s("number").isEmpty {
            return (row.s("code")=="ours" ? "本机记录":row.s("state"))+"  "+row.s("number")
        }
        switch row.s("code"){
        case "ours":return "本机记录 · 已预约"
        case "new","":return "待核对"
        default:return row.s("state")
        }
    }
    var arrangements:some View{
        VStack(alignment:.leading,spacing:17){
            HStack{Head("本场安排");Spacer()
                if !m.sample {Act("查看月度","chevron.right",.link){m.gotoMonth()}}
            }
            info("video",m.effective.service("video"),m.effective.range("video")+(m.effective.pku ? "  ·  教育版":"  ·  50 人"),record("video"))
            Rule()
            info("building.2",m.effective.service("room"),m.effective.range("room"),record("room"))
            Rule()
            Button{m.openSheet()}label:{
                HStack(alignment:.top){
                    info("doc.text","腾讯文档",m.sample ? "离线样例":(waiting ? short(m.dueDate)+" 读取":(hasText ? "已读取汇报安排":"查看汇报名单")))
                    Image(systemName:"arrow.up.right").type(13,forest)
                }.contentShape(Rectangle())
            }.buttonStyle(.plain)
        }.panel(20)
    }
    var loginBox:some View {
        let keys=m.serviceNeedsLogin
        return VStack(alignment:.leading,spacing:11){
            Label("登录状态需更新",systemImage:"person.crop.circle.badge.exclamationmark").type(14,amber,.semibold)
            Text("上次未能验证"+keys.map(m.effective.school).joined(separator:"和")+"登录。"+(keys.contains("room") ? "北大需要校园网。":""))
                .type(13,sub).lineSpacing(3).fixedSize(horizontal:false,vertical:true)
            HStack {
                ForEach(keys,id:\.self){k in
                    Act("登录"+m.effective.school(k),"arrow.up.right",.small){m.login(k,for:m.effective)}
                }
            }
        }.frame(maxWidth:.infinity,alignment:.leading).padding(18).surround(cream,13,cream)
    }
    var paperBox:some View{
        VStack(alignment:.leading,spacing:12){
            HStack{
                Head("汇报文献");Spacer()
                if papers.count>1 {
                    Act("打开目录","folder",.link){m.showFolder()}
                }else if !item.s("doi").isEmpty {
                    Act("原文","arrow.up.right",.link){m.openDOI(item.s("doi"))}
                }
            }
            if papers.count>1{
                ForEach(Array(papers.enumerated()),id:\.offset){i,row in
                    if i>0 {Rule()}
                    paperRow(i,row)
                }
                if item.flag("paper") && papers.allSatisfy({$0.s("file").isEmpty}) {
                    Act("全部下载","arrow.down.to.line",.small){m.getPDF()}
                }
            }else{
                HStack{
                    Act(item.s("pdf").isEmpty ? "下载 PDF":"打开 PDF","doc",.small){m.getPDF()}
                    Act("打开目录","folder",.small){m.showFolder()}
                }
            }
        }.panel(18)
    }
    func paperRow(_ index:Int,_ row:Dict)->some View{
        let failed = !row.s("error").isEmpty
        let stored = !row.s("file").isEmpty
        return VStack(alignment:.leading,spacing:7){
            Text(verbatim:String(index+1)+". "+row.s("title")).type(13,ink,.medium)
                .fixedSize(horizontal:false,vertical:true).lineSpacing(2)
            HStack{
                Act(stored ? "打开 PDF":(failed ? "重试":"下载 PDF"),"doc",.small){m.getPDF(index)}
                    .disabled(!stored && !item.flag("paper"))
                if stored {Text(row.s("kind")).type(12,sub)}
                Spacer()
                if !row.s("doi").isEmpty {Act("原文","arrow.up.right",.link){m.openDOI(row.s("doi"))}}
            }
            if failed {Text(row.s("error")).type(12,amber).fixedSize(horizontal:false,vertical:true)}
        }
    }
}

struct NoticeText:View {
    let text:String, sheetURL:String
    var body:some View {
        VStack(alignment:.leading,spacing:8){
            ForEach(Array(text.components(separatedBy:"\n\n").enumerated()),id:\.offset){i,s in
                if s=="---"{Rule().padding(.vertical,4)}
                else{
                    Text(verbatim:s).type(i==0 ? 18:(i==2 ? 16:(s==sheetURL ? 12:14)),i==2 || s==sheetURL ? forest:ink,
                         i==0 || i==2 || s=="下次组会安排：" ? .semibold:.regular)
                        .lineSpacing(4).fixedSize(horizontal:false,vertical:true)
                }
            }
        }.textSelection(.enabled)
    }
}
