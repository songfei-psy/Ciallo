import SwiftUI

extension Dictionary where Key == String, Value == Any {
    func s(_ key:String,_ fallback:String="")->String { self[key] as? String ?? fallback }
    func flag(_ key:String)->Bool { self[key] as? Bool == true }
    func mapAt(_ k:String)->Dict { self[k] as? Dict ?? [:] }
    func items(_ key:String)->[Dict] { self[key] as? [Dict] ?? [] }
    func list(_ key:String)->[String] { self[key] as? [String] ?? [] }
}
let weekNames = ["周一","周二","周三","周四","周五","周六","周日"]
func iso(_ d:Date)->String { fmt.string(from:d).replacingOccurrences(of:".",with:"-") }
func dateOf(_ s:String)->Date? { fmt.date(from:s.replacingOccurrences(of:"-",with:".")) }
func add(_ n:Int,_ d:Date,_ unit: Calendar.Component = .day)->Date { calendar.date(byAdding:unit,value:n,to:d) ?? d }
func wd(_ d:Date)->Int { (calendar.component(.weekday,from:d)+5)%7 }
func short(_ d:Date)->String { "\(calendar.component(.month,from:d)) 月 \(calendar.component(.day,from:d)) 日" }
func year(_ d:Date)->String { String(calendar.component(.year,from:d)) }
func beginMonth(_ d:Date)->Date { calendar.date(from:calendar.dateComponents([.year,.month],from:d))! }
func monthTitle(_ d:Date)->String { year(d)+" 年 \(calendar.component(.month,from:d)) 月" }
func monthKey(_ d:Date)->String {String(iso(d).prefix(7))}
func hourText(_ hour:Int)->String {String(format:"%02d:00",hour)}
func timestamp()->String {
    let c=calendar.dateComponents([.hour,.minute],from:Date())
    return iso(Date())+String(format:" %02d:%02d",c.hour ?? 0,c.minute ?? 0)
}
let clocks=(0..<48).map {String(format:"%02d:%02d",$0/2,($0%2)*30)}
let modes=["不使用","只核对","自动补订"]
let services=["video","room"]

let legacyRoom="1701"

struct Term: Equatable {
    var begin:Date, end:Date, weekday:Int, hour:Int
    var start:String, roomStart:String, roomEnd:String, purpose:String
    var video:Int, room:Int
    var videoProvider:String
    var pku:Bool {videoProvider=="pku"}
    var account:String {pku ? "北京大学":"交我办"}
    var peerName:String {pku ? "交我办":"北京大学"}
    func school(_ k:String)->String {k=="video" ? (pku ? "北大视频":"交我办"):"北大会议室"}
    func channel(_ k:String)->String {k=="video" && pku ? "pkuVideo":k}
    var roomNumber:String
    var place:String {"王克桢楼"+roomNumber}
    func service(_ k:String)->String { k=="video" ? "腾讯会议 · "+account:"王克桢楼 "+roomNumber }
    init(_ t:Dict=[:], hour:Int=9, enabled:Bool=true) {
        let next=add(1,beginMonth(Date()),.month)
        begin=dateOf(t.s("begin")) ?? next
        end=dateOf(t.s("end")) ?? add(-1,add(1,next,.month))
        weekday=min(6,max(0,t["weekday"] as? Int ?? defaults.object(forKey:"videoWeek") as? Int ?? 2))
        self.hour=hour
        start=t.s("start",defaults.string(forKey:"videoStart") ?? "19:00")
        videoProvider=t.s("videoProvider","sjtu")
        roomNumber=t.s("roomNumber",legacyRoom)
        roomStart=t.s("roomStart",defaults.string(forKey:"roomStart") ?? "19:00")
        roomEnd=t.s("roomEnd",defaults.string(forKey:"roomEnd") ?? "21:00")
        purpose=t.s("purpose",defaults.string(forKey:"videoTitle") ?? "ccnn 组会")
        func mode(_ k:String)->Int {
            if t.isEmpty || t.list("monitor").contains(k) {return 1}
            return t.flag(k) ? (t.flag("watch") || !enabled ? 1:2) : 0
        }
        video=mode("video");room=mode("room")
    }
    var stop:String {clocks[min(47,(clocks.firstIndex(of:start) ?? 38)+6)]}
    var times:String { (start>="18:00" ? "晚上 ":"")+start+"-"+stop }
    var writing:Bool {video==2 || room==2}
    func mode(_ k:String)->Int {k=="video" ? video:room}
    func range(_ k:String)->String { k=="video" ? start+"–"+stop : roomStart+"–"+roomEnd }
    var data:Dict {
        // Preserve the legacy watch flag. In mixed mode, extra observations
        // are separate from the two original booking authorizations.
        let monitored=services.filter{writing && mode($0)==1}
        return ["begin":iso(begin),"end":iso(end),"weekday":weekday,"start":start,"roomStart":roomStart,
                "roomEnd":roomEnd,"roomNumber":roomNumber,"videoProvider":videoProvider,"purpose":purpose,"watch":!writing,"monitor":monitored,
                "video":video==(writing ? 2:1),"room":room==(writing ? 2:1)]
    }
    func request(_ k:String,_ op:String,_ month:Date)->Dict {
        var out:Dict=["operation":k+"_"+op,"month":monthKey(month),"weekday":weekday,
                      "purpose":purpose,"start":k=="video" ? start:roomStart]
        if k=="video" {out["videoProvider"]=videoProvider}
        if k=="room" {out["room"]=roomNumber;out["end"]=roomEnd}
        return out
    }
    func dates(in month:Date)->[String] {
        let a=beginMonth(month)
        let b=add(1,a,.month)
        var day=add((weekday-wd(a)+7)%7,a)
        var dates=[String]()
        while day<b {dates.append(iso(day));day=add(7,day)}
        return dates
    }
}
struct Review {
    var rows:[Dict]=[]
    var token=""
    var checked:Date?
    var problem=""
    var picked=Set<String>()
    func row(_ day:String)->Dict {rows.first{$0.s("day")==day} ?? [:]}
    var overlaps:[String] {picked.filter{row($0).flag("peer")}.sorted()}
    var free:[String] {
        guard let c=checked,Date().timeIntervalSince(c)<600,!token.isEmpty else{return []}
        return rows.filter{["free","resource"].contains($0.s("code"))}.map{$0.s("day")}
    }
}
enum Page:String,CaseIterable {case home="本次组会", month="月度预约", settings="设置"}
enum Panel:String,CaseIterable {case plan="学期计划", login="登录与资料", fields="网页填写", papers="通知与文献"}
enum Extra {case logs, inbox, diagnostic, authorize, submit, pause, run}
struct Contact {
    var contact="",card="",phone="",email="",detail=""
    init(_ data:Dict=[:]) {
        contact=data.s("contact");card=data.s("card");phone=data.s("phone")
        email=data.s("email");detail=data.s("detail")
    }
    var values:Dict {["contact":contact,"card":card,"phone":phone,"email":email,"detail":detail]}
}
final class Model:ObservableObject {
    @Published var page=Page.home
    @Published var showingAbout=false
    @Published var keyboardNavigation=false
    @Published var panel=Panel.plan
    @Published var extra:Extra?
    @Published var config=Scheduler.live.config
    @Published var board=Dict()
    @Published var busy=false
    @Published var warning=false
    @Published var status=""
    @Published var diagnostic=""
    @Published var selected=Date()
    @Published var month=Date()
    @Published var plan=Term()
    @Published var monthly=Term()
    @Published var reviews=[String:Review]()
    @Published var expanded=""
    @Published var filter=false
    @Published var manualPlatform=""
    @Published var auth=Dict()
    @Published var agree=false
    @Published var form=Contact()
    @Published var editingContact=false
    @Published var sessions=[String:String]()
    @Published var sheetInput:String?
    @Published var autoPDF=defaults.object(forKey:"auto") as? Bool ?? true
    @Published var folder=defaults.string(forKey:"pdfDir") ?? home.appendingPathComponent("Downloads/CCNN组会文献").path
    @Published var manual=Dict()
    @Published var sample=false
    @Published var editing=false
    @Published var number=""
    @Published var place=""
    @Published var roomChoices=defaults.stringArray(forKey:"campusRoomChoices") ?? []
    @Published var classrooms=defaults.stringArray(forKey:"campusClassrooms") ?? []
    @Published var extraRooms=defaults.stringArray(forKey:"extraRoomChoices") ?? []
    @Published var preferredVideo=defaults.string(forKey:"preferredVideo") ?? ""
    var defaultVideo:String {
        let stored=Term(config.items("terms").last ?? [:]).videoProvider
        if enabled {return config.s("selectedVideo",stored)}
        return ["pku","sjtu"].contains(preferredVideo) ? preferredVideo:stored
    }
    @Published var pkuEmail=""
    @Published var pkuReason=""
    @Published var editingPKU=false
    @Published var preferredRoom=defaults.string(forKey:"preferredRoom") ?? ""
    var defaultRoom:String {preferredRoom.isEmpty ? Term(config.items("terms").last ?? [:]).roomNumber:preferredRoom}
    @Published var timeText=""
    @Published var local=[String:Dict]()
    @Published var manualTerm:Term?
    @Published var logIndex=0
    @Published var showingDate=false
    @Published var formSource=false
    var loaded=false, pinned=false, monthNeedsLoad=false
    var reviewedPlan:Term?
    var reviewedRevision=""
    @Published var choosingDate=Date()
    var agent:Scheduler {Scheduler.live}
    var enabled:Bool {config.flag("enabled")}
    var activeHour:Int {config["hour"] as? Int ?? 9}
    var liveLabel:String {
        if !enabled {return "后台未启用"}
        if Scheduler.canBook(config) {return "自动补订"}
        return board.list("activeDays").count==1 ? "只读试运行":"只读模式"
    }
    var day:String {iso(selected)}
    var upcoming:[Dict] {board.items("upcoming")}
    var current:Dict {if manualTerm != nil {return [:]};return upcoming.first{$0.s("day")==day} ?? [:]}
    var effective:Term {
        var t:Term
        if let manualTerm {t=manualTerm}
        else if !current.isEmpty {t=Term(current.mapAt("term"),hour:activeHour)}
        else {
            t=Term(config.items("terms").last ?? [:],hour:activeHour,enabled:enabled)
            t.roomNumber=defaultRoom
        }
        if !sample {t.videoProvider=defaultVideo}
        return t
    }
    var draft:Dict {
        if !manual.isEmpty {return manual}
        if manualTerm != nil {return [:]}
        guard let item=board.items("drafts").first(where:{$0.s("day")==day}) else{return [:]}
        if day>=iso(Date()),!item.s("text").isEmpty,item.s("videoProvider") != defaultVideo {
            return ["status":"排期待核对","note":"腾讯会议账号已更换，请重读文档以更新会议号。"]
        }
        return item
    }
    var dueDate:Date {add(-2,selected)}
    var serviceNeedsLogin:[String] {
        services.filter{session(effective.channel($0))=="login" && (current.isEmpty || effective.mode($0)>0)}
    }
    func session(_ k:String)->String {
        let last=board.mapAt("sessions").mapAt(k)
        if sessions[k]==nil {return last.s("state")=="login" ? "login":"unknown"}
        let remembered=defaults.string(forKey:"loginDate."+k) ?? ""
        if !remembered.isEmpty && remembered>=last.s("stamp"){return "checked"}
        if let state=sessions[k], state=="login" {return state}
        return last.s("state","unknown")
    }
    func setSession(_ k:String,_ value:String){
        sessions[k]=value
        if value=="checked"{defaults.set(timestamp(),forKey:"loginDate."+k)}
        else {defaults.removeObject(forKey:"loginDate."+k)}
    }
    func message(_ msg:String="",_ warn:Bool=false){status=msg;warning=warn}
    func nav(_ dest:Page,_ part:Panel?=nil){
        extra=nil;agree=false;page=dest
        if let p=part {panel=p}
        if !busy {message()}
    }
    func refreshView(){
        if !Scheduler.samePlan(config,agent.config) {reload(false);return}
        if page == .month && extra==nil {loadMonth();return}
        reload()
    }
    func show(_ section:Extra){
        agree=false;extra=section;logIndex=0;message()
    }
    func task(_ note:String, work:@escaping ()->Dict, done:@escaping (Dict)->Void){
        guard !busy else{return}
        message(note);busy=true
        DispatchQueue.global(qos:.userInitiated).async{
            let result=work()
            DispatchQueue.main.async{
                self.busy=false;self.message()
                done(result)
            }
        }
    }
    func request(_ data:Dict,_ note:String,_ done:@escaping (Dict)->Void){
        task(note,work:{execute(data)}) {r in
            if let err=r["error"] as? String {self.message(err,true);return}
            done(r)
        }
    }
    func reload(_ keep:Bool=true, completion:@escaping ()->Void={}){
        guard !busy else{return}
        let saved=agent.config
        request(["operation":"auto_dashboard"],"读取本机计划…"){r in
            let changed = !Scheduler.samePlan(self.config,saved)
            if changed && self.loaded {
                self.manual=[:];self.local=[:];self.number="";self.editing=false
                self.reviews=[:];self.reviewedPlan=nil;self.reviewedRevision="";self.auth=[:]
            }
            let old=self.board.items("drafts").first{$0.s("day")==self.day} ?? [:]
            let latest=r.items("drafts").first{$0.s("day")==self.day} ?? [:]
            if !self.sample && !self.editing && !latest.isEmpty &&
                (old.s("stamp") != latest.s("stamp") || old.s("text") != latest.s("text") || old.s("status") != latest.s("status")) {
                self.manual=[:]
            }
            if changed{self.extra=nil;self.agree=false;self.reviewedPlan=nil}
            if self.loaded && self.board.s("source") != r.s("source"){
                self.manual=[:];self.editing=false;self.sample=false;self.number=""
            }
            self.config=saved;self.board=r
            if !self.loaded || changed {
                self.plan=Term(saved.items("terms").last ?? [:],hour:self.activeHour,enabled:self.enabled)
                self.plan.roomNumber=self.defaultRoom
                self.plan.videoProvider=self.defaultVideo
            }
            if !self.loaded || !keep || changed {
                self.pinned=false
                let t=Term(saved.items("terms").last ?? [:],hour:self.activeHour,enabled:self.enabled)
                let first=dateOf(self.upcoming.first?.s("day") ?? "")
                self.resetDay(first ?? add((t.weekday-wd(Date())+7)%7,Date()))
                self.month=beginMonth(first ?? add(1,beginMonth(Date()),.month))
                self.monthly=self.effective
                self.monthly.roomNumber=self.defaultRoom
                self.monthly.videoProvider=self.defaultVideo
                self.reviews=[:];self.expanded="";self.loaded=true
            }
            self.readLocal {
                if let issue=r["issue"] as? String {self.message(issue,true)}
                completion()
            }
        }
    }
    func resetDay(_ date:Date, term:Term?=nil) {
        selected=date;manualTerm=term;manual=[:];sample=false;editing=false;showingDate=false
        local=[:];number="";timeText=effective.times;place=effective.place
    }
    func choose(_ date:Date, term:Term?=nil) {
        guard !busy else{return}
        nav(.home);pinned=true
        resetDay(date,term:term)
        readLocal()
    }
    func readLocal(_ completion:@escaping ()->Void={}){
        if sample {completion();return}
        let d=selected, id=day
        var t=effective
        t.weekday=wd(d)
        let jobs=services.map{t.request($0,"plan",d)}
        task("",work:{
            var out=Dict()
            for (key,job) in zip(services,jobs){
                let result=execute(job)
                out[key]=result.items("rows").first{$0.s("day")==id} ?? [:]
            }
            return out
        }){res in
            for k in services {self.local[k]=res.mapAt(k)}
            completion()
        }
    }
    func login(_ k:String,for t:Term){
        let account=t.channel(k)
        let note=account=="pkuVideo" ? "先登录北大门户，再用 SSO 域名 pku 登录腾讯会议，核对后自动关窗。":k=="video" ? "请在交大窗口完成 jAccount 登录。":"请在北大校内窗口输入账号和图片验证码。"
        task(note,work:{execute(["operation":k+"_login","videoProvider":t.videoProvider])}) {r in
            let success=r.s("message").hasPrefix("已登录")
            self.setSession(account,success ? "checked":"login")
            self.reviews[k]=nil
            if k=="room" && success {self.refreshRooms();return}
            self.message(success ? t.school(k)+"登录成功，可在月度预约中重新核对。":r.s("error",r.s("message")),!success)
        }
    }
    func copy(_ text:String,_ description:String="已复制"){
        guard !text.isEmpty else{return}
        let pb=NSPasteboard.general;pb.clearContents()
        message(pb.setString(text,forType:.string) ? description:"请选中正文手动复制。")
    }
    func diagnose(){
        task("正在临时目录验证组会流程…",work:{["code":Int(Scheduler.selfTest(browsers:true))]}) {r in
            let status=Int32(r["code"] as? Int ?? 1)
            self.diagnostic=Scheduler.checkMessage(status)
            if status==0 {self.diagnostic=self.diagnostic.replacingOccurrences(of:"内置运行环境完整",with:"四个平台的 WebKit 离线检查通过")}
            self.show(.diagnostic)
        }
    }
}

