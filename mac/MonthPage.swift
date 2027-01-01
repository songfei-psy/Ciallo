import SwiftUI

struct MonthPage:View {
    @ObservedObject var m:Model
    var t:Term {m.monthly}
    var dates:[String]{t.dates(in:m.month)}
    var body:some View {
        VStack(alignment:.leading,spacing:16){
            heading
            if m.filter {filters.onChange(of:otherConditions){m.monthEdited()}}
            VStack(alignment:.leading,spacing:0){
                HStack(spacing:16){
                    Text("组会日期").frame(width:155,alignment:.leading)
                    ForEach(services,id:\.self){k in
                        Text(t.service(k)+"   "+t.range(k)).frame(maxWidth:.infinity,alignment:.leading)
                    }
                    Text("通知日期").frame(width:86,alignment:.leading)
                    Color.clear.frame(width:22,height:12)
                }.type(12,sub,.medium).padding(.horizontal,19).frame(height:44).background(canvas)
                ForEach(dates,id:\.self){day in
                    Rule()
                    row(day)
                    if m.expanded==day {detail(day)}
                }
            }.clipShape(RoundedRectangle(cornerRadius:13)).surround()
            ForEach(services,id:\.self){k in
                if let r=m.reviews[k],!r.problem.isEmpty || !r.free.isEmpty || !r.picked.isEmpty{
                    controls(k,r)
                }
            }
            HStack(spacing:18){
                Caption(t.roomNumber==m.defaultRoom ? "仅标记「计划内」的日期由后台处理。":"本月临时查看 "+t.roomNumber+"，后台计划不变。")
                Spacer()
                Act("切换腾讯会议账号","person.crop.circle",.link){m.nav(.settings,.login)}
                Act("网页填写","list.bullet.rectangle",.link){m.formSource=true;m.nav(.settings,.fields)}
                Act("学期计划","calendar",.link){m.nav(.settings,.plan)}
            }
        }.disabled(m.busy)
        .onAppear {if (m.reviews.isEmpty || m.monthNeedsLoad) && !m.busy{m.loadMonth()} else if m.reviews["video"]==nil && !m.busy {m.loadLocalVideo()}}
    }
    var heading:some View{
        VStack(alignment:.leading,spacing:12){
            HStack(spacing:12){
                Text(monthTitle(m.month)).type(25,ink,.semibold)
                Act("","chevron.left",.small){m.changeMonth(-1)}.accessibilityLabel("上个月")
                Act("","chevron.right",.small){m.changeMonth(1)}.accessibilityLabel("下个月")
                Spacer()
                Act(m.filter ? "收起条件":"调整条件","slider.horizontal.3"){m.filter.toggle()}
                Act("只读核对整月","arrow.triangle.2.circlepath",.primary){m.audit(services)}
            }
            HStack(spacing:7){
                Text("会议室").type(13,sub)
                RoomPicker(m:m,monthly:true)
                if t.roomNumber != m.defaultRoom {
                    Act("恢复默认","",.link){m.selectRoom(m.defaultRoom,monthly:true)}
                }
                Caption("每"+weekNames[t.weekday]+"  ·  "+t.purpose+"  ·  共 \(dates.count) 场")
                Spacer()
                ForEach(services,id:\.self){k in
                    Act("仅查"+t.school(k),"",.link){m.audit([k])}.padding(.leading,8)
                }
            }
        }
    }
    var otherConditions:[String]{[String(t.weekday),t.start,t.roomStart,t.roomEnd,t.purpose]}
    var filters:some View {
        VStack(alignment:.leading,spacing:13){
            HStack(spacing:14){
                Field("组会日"){IndexPicker("组会日",weekNames,$m.monthly.weekday)}
                Field("线上开始"){Option("线上开始",Array(clocks.prefix(42)),$m.monthly.start)}
                Field("线下开始"){Option("线下开始",Array(clocks[16...42]),$m.monthly.roomStart)}
                Field("线下结束"){Option("线下结束",Array(clocks[18...44]),$m.monthly.roomEnd)}
                Field("预约主题"){TextField("主题",text:$m.monthly.purpose).entry()}.frame(width:195)
            }
            HStack{
                Caption("仅调整月度查询和手动预约，后台计划不变。")
                Spacer()
                Act("查看本机记录","",.small){m.loadMonth()}
            }
        }.panel(17)
    }
    func inPlan(_ day:String)->Bool {
        guard m.board.list("activeDays").contains(day),
              let cfg=m.config.items("terms").last(where:{$0.s("begin")<=day}) else{return false}
        let saved=Term(cfg)
        return t.videoProvider==saved.videoProvider && t.roomNumber==saved.roomNumber && t.weekday==saved.weekday && t.range("video")==saved.range("video") && t.range("room")==saved.range("room") &&
            t.purpose.trimmingCharacters(in:.whitespacesAndNewlines)==saved.purpose
    }
    func toggle(_ day:String){m.expanded=m.expanded==day ? "":day}
    func row(_ day:String)->some View {
        let date=dateOf(day) ?? m.month
        return HStack(spacing:16){
            Button{toggle(day)}label:{
                HStack(spacing:8){
                    Text(String(day.suffix(5)).replacingOccurrences(of:"-",with:"." )+"  "+weekNames[wd(date)]).type(14,ink,.medium)
                    if inPlan(day) {Tag("计划内")}
                }.frame(width:155,alignment:.leading).contentShape(Rectangle())
            }.buttonStyle(.plain)
            ForEach(services,id:\.self){k in cell(day,k)}
            Text(inPlan(day) ? short(add(-2,date)):"未安排").type(13,sub).frame(width:86,alignment:.leading)
            Button{toggle(day)}label:{
                Image(systemName:m.expanded==day ? "chevron.up":"chevron.down").type(13,sub)
                    .frame(width:22,height:32).contentShape(Rectangle())
            }.buttonStyle(.plain).accessibilityLabel("查看"+day+"详情")
        }.padding(.horizontal,19).frame(height:63).background(m.expanded==day ? mint.opacity(0.37):Color.white)
    }
    func cell(_ day:String,_ k:String)->some View {
        let review=m.reviews[k] ?? Review()
        let r=review.row(day),code=r.s("code")
        let pick=Binding<Bool>(get:{review.picked.contains(day)},set:{on in
            var next=review
            if on{next.picked.insert(day)}else{next.picked.remove(day)}
            m.reviews[k]=next
        })
        let color:Color=code=="ours" || code=="free" ? forest:(["","new","past"].contains(code) ? sub:amber)
        return HStack(spacing:7){
            if review.free.contains(day){
                Toggle("选择"+t.school(k)+day,isOn:pick).labelsHidden().toggleStyle(.checkbox)
            }
            Button{toggle(day)}label:{
                HStack(spacing:7){
                    Image(systemName:code=="ours" ? "checkmark.circle.fill":(code=="free" ? "circle.dashed":"circle"))
                        .type(12,color)
                    if !r.s("number").isEmpty{
                        Text(r.s("number")).type(14,ink,.medium).monospacedDigit()
                    }else{
                        Text(code=="free" ? (k=="video" ? "未预约 · 可预约":"可预约"):r.s("state",review.problem.isEmpty ? "待核对":"未核实")).type(13,color)
                    }
                    if k=="video" && t.pku && ["ours","submitted","resource","rejected","unverified"].contains(code) && !r.s("number").isEmpty {
                        Text(code=="ours" ? "已锁定":r.s("state")).type(11,color)
                    }
                    if ["ours","resource","submitted","rejected","unverified"].contains(code) && review.checked==nil {Text("本机").type(11,sub)}
                    Spacer(minLength:0)
                }.contentShape(Rectangle())
            }.buttonStyle(.plain).help(r.s("detail","展开详情"))
        }.frame(maxWidth:.infinity,alignment:.leading)
    }
    func detail(_ day:String)->some View{
        let number=m.reviews["video"]?.row(day).s("number") ?? ""
        return VStack(alignment:.leading,spacing:11){
            ForEach(services,id:\.self){k in
                let r=m.reviews[k] ?? Review()
                let info=r.row(day)
                KeyValue(t.school(k)+" · "+String(t.range(k).prefix(5)),info.s("detail",r.problem.isEmpty ? "请先核对本月预约":r.problem))
                if k=="video" && info.flag("peer") {
                    Caption(t.peerName+"有同一时段的本机记录。手动另订需确认保留，后台跳过。")
                }
                if k=="video" && info.flag("peerUnclear"){
                    Caption("另一账号本机记录暂不可读，本次仅供查看。")
                }
            }
            HStack(spacing:15){
                if inPlan(day){Tag("后台计划内")}else{Caption("当前条件下仅作月度查看")}
                Spacer()
                if !number.isEmpty {Act("复制会议号","doc.on.doc",.link){m.copy(number,"会议号已复制。")}}
                Act("查看本场","arrow.right",.small){
                    if let d=dateOf(day){m.choose(d,term:inPlan(day) ? nil:t)}
                }
            }
        }.padding(.horizontal,21).padding(.bottom,16).background(mint.opacity(0.37))
    }
    func controls(_ k:String,_ review:Review)->some View{
        VStack(alignment:.leading,spacing:10){
            if !review.problem.isEmpty {
                HStack(spacing:14){
                    Text(t.school(k)).type(13,amber,.semibold)
                    Text(review.problem).type(13,amber).fixedSize(horizontal:false,vertical:true)
                    Spacer()
                    if m.session(t.channel(k))=="login"{Act("登录"+t.school(k),"arrow.up.right",.small){m.login(k,for:t)}}
                    Act("重新核对","",.small){m.audit([k])}.padding(.leading,8)
                }
            }
            if review.free.isEmpty && !review.picked.isEmpty && review.problem.isEmpty {
                HStack(spacing:12){
                    Text(t.school(k)+"核对已过期，请重新核对后选择日期。").type(13,amber)
                    Spacer()
                    Act("重新核对","",.small){m.audit([k])}
                }
            } else if !review.free.isEmpty {
                HStack(spacing:12){
                    Text(t.service(k)).type(14,ink,.medium)
                    Caption("已选 \(review.picked.count) / \(review.free.count)")
                    Act(review.picked.count==review.free.count ? "取消全选":"全选可约","",.link){
                        m.reviews[k]?.picked=review.picked.count==review.free.count ? []:Set(review.free)
                    }
                    Spacer()
                    if k=="room" || t.pku {Act("预约资料","",.link){m.nav(.settings,.login)}}
                    Act("仅测试预填","",.small){m.manualBooking(k,preview:true)}.disabled(review.picked.count != 1)
                    Act("复核所选预约","chevron.right",.small){m.prepareSubmit(k)}.disabled(review.picked.isEmpty)
                }
                Caption("手动预约独立于后台。核对结果保留 10 分钟，提交前会再次检查。平台可能记住预填内容。")
            }
        }.panel(16)
    }
}
