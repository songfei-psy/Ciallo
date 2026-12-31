import AppKit

extension Model {
    func selectFolder(_ window:NSWindow?) {
        guard let window=window else{return}
        let p=NSOpenPanel()
        p.canChooseDirectories=true;p.canChooseFiles=false;p.canCreateDirectories=true
        p.allowsMultipleSelection=false;p.prompt="选取文件夹"
        p.directoryURL=URL(fileURLWithPath:folder)
        p.beginSheetModal(for:window){answer in
            if answer == .OK,let url=p.url{
                self.folder=url.path;defaults.set(self.folder,forKey:"pdfDir")
                self.message("已记住下载位置。")
            }
        }
    }
    func showFolder(){
        let url=URL(fileURLWithPath:folder)
        do {try fm.createDirectory(at:url,withIntermediateDirectories:true);NSWorkspace.shared.open(url)}
        catch {message("无法打开目录，请重新选择。",true)}
    }
    func loadContact(){
        guard let profile=PersonalProfile.read() else {
            message("未读取到资料，请手动填写或检查钥匙串权限。",true);return
        }
        form=Contact(profile);editingContact=true;message("已读取本机钥匙串中的预约资料。")
    }
    func saveContact(){
        let data=form.values
        request(["operation":"auto_check_profile","profile":data],"核对资料格式…"){ _ in
            if PersonalProfile.write(data){
                self.editingContact=false;self.form=Contact()
                self.message("资料已保存在本机钥匙串。")
            }else{self.message("保存失败，请检查钥匙串权限。",true)}
        }
    }
    func resetSessionData(){
        reviews=[:];sessions=[:];expanded="";manual=[:];sample=false;editing=false;manualTerm=nil
    }
    func reviewPlan(){
        guard !busy else{return}
        let t=plan
        request(["operation":"auto_preview","term":t.data],"正在计算日期…"){r in
            guard (r["count"] as? Int ?? 0)>0 else{self.message("请先选择未结束的学期。",true);return}
            self.reviewedPlan=t;self.reviewedRevision=self.config.s("revision");self.auth=r;self.show(.authorize)
        }
    }
    func validConfig()->Bool {
        let saved=agent.config
        if !Scheduler.samePlan(saved,config) {
            extra=nil;reload(false){self.message("后台计划已在别处更新，请核对后重试。",true)}
            return false
        }
        return true
    }
    func authorize(){
        guard !busy,extra == .authorize,validConfig(),plan==reviewedPlan,config.s("revision")==reviewedRevision,!auth.mapAt("term").isEmpty else{return}
        if plan.pku && plan.video==2 && readPKU(savedOnly:true)==nil {
            message("请先在登录与资料中保存北大视频的申请邮箱和理由。",true);return
        }
        let room=plan.room==2
        guard !room || agree else{message("请先确认校内须知。",true);return}
        if room {
            guard let profile=PersonalProfile.read() else{
                message("预约 "+plan.roomNumber+" 需要先在「登录与资料」保存联系人。",true);return
            }
            request(["operation":"auto_check_profile","profile":profile],"正在核对校内预约资料…"){ _ in self.installPlan() }
        }else{installPlan()}
    }
    private func installPlan(){
        guard validConfig(),extra == .authorize,plan==reviewedPlan,config.s("revision")==reviewedRevision else{return}
        var t=auth.mapAt("term")
        if plan.room==2 {
            guard agree else{return}
            t["agreement"]=plan.roomNumber==legacyRoom ? noticeRule:noticeRule+" · "+plan.roomNumber
        }
        // Restrict retained dates to the intersection of old and new write scopes.
        let old=previous()
        let terms=old+[t], h=plan.hour
        let agent=self.agent
        extra=nil;agree=false
        task("正在更新后台计划，请勿关闭应用…",work:{
            do{try agent.install(terms:terms,hour:h);return ["ok":true]}
            catch{return ["error":"未能更新计划，请检查应用和后台权限，并核对当前状态。"]}
        }) {r in
            self.resetSessionData()
            if r.flag("ok"){self.savePreferredRoom(self.plan.roomNumber);self.saveVideo(self.plan.videoProvider);Scheduler.askForNotices()}
            self.reload(false){self.message(r.s("error","计划已启用。可在运行记录中查看结果。"),!r.flag("ok"))}
        }
    }
    func previous()->[Dict] {
        guard enabled else{return []}
        return Scheduler.preceding(config.items("terms"),before:iso(plan.begin),watch:!plan.writing).map {old in
            var t=old
            if !t.flag("watch"){
                var monitor=t.list("monitor")
                for k in services where t.flag(k) && (plan.mode(k) != 2 || (k=="video" && Term(old).videoProvider != plan.videoProvider)) {
                    t[k]=false;monitor.append(k)
                    if k=="room"{t.removeValue(forKey:"agreement")}
                }
                t["monitor"]=monitor
                if !t.flag("room") && !t.flag("video") {t["watch"]=true}
            }
            return t
        }
    }
    func stop(){
        guard extra == .pause,!busy,validConfig() else{return}
        extra=nil
        do {try agent.stop();reload(false){self.message("后台已停用，已有预约和通知仍保留。")}}
        catch {reload(false){self.message("未能完全停用，请检查后台项目。",true)}}
    }
    func run(){
        guard extra == .run,!busy,enabled,validConfig() else{return}
        let payload=Scheduler.request(config,manual:true)
        extra=nil
        request(payload,"正在执行已确认的计划…"){r in
            self.resetSessionData()
            self.reload(false) { self.show(.logs) }
        }
    }
    func refreshNotice(){
        guard !busy else{return}
        if !current.isEmpty && current.flag("due") && !sample && manualTerm==nil {
            guard validConfig() else{return}
            var payload=Scheduler.request(config,manual:false,refreshDay:day)
            if !board.items("drafts").contains(where:{$0.s("day")==day}) {payload["operation"]="auto_generate"}
            manual=[:];editing=false
            request(payload,"正在重读本场排期与两校记录，不会补订…"){r in
                self.resetSessionData()
                self.reload { self.message(r.flag("skipped") ? "计划已变化，请重试。":"已重新核对本场，请检查通知状态。",r.flag("skipped")) }
            }
        } else {readManual()}
    }
    func example(){
        guard !busy else{return}
        nav(.home);pinned=true
        var t=Term();t.start="19:00";t.roomStart="19:00";t.roomEnd="21:00"
        resetDay(dateOf("2026-12-23")!,term:t)
        sample=true;readManual()
    }
    func beginEdit(){
        let text=draft.s("text")
        func field(_ prefix:String)->String? {
            guard let line=text.components(separatedBy:"\n").first(where:{$0.hasPrefix(prefix)}) else{return nil}
            return String(line.dropFirst(prefix.count))
        }
        let stored=local["video"] ?? [:]
        let n=field("#腾讯会议：") ?? (stored.s("code")=="ours" ? stored.s("number"):"")
        number=n=="待补充" ? "":n
        place=field("线下参会地点：") ?? effective.place
        timeText=text.components(separatedBy:"\n\n").dropFirst().first ?? effective.times
        editing=true
    }
    func readManual(_ render:Bool=false){
        guard !busy else{return}
        let data=draft.mapAt("plan")
        let redraw=render && !data.isEmpty
        let op=redraw ? "render":(sample ? "example":"read")
        let values:Dict=["operation":op,"day":day,"time":render ? timeText:effective.times,
                         "room":render ? place:effective.place,"number":render ? number:"",
                         "source":board.s("source"),"sample":sample,"purpose":effective.purpose,"plan":data,
                         "videoProvider":effective.videoProvider,"uncertain":session(effective.channel("video"))=="login"]
        let cachedFile=draft.s("pdf"), cachedPapers=draft.items("papers")
        manual=["status":"读取中"]
        task(redraw ? "更新本次预览…":(sample ? "载入历史样例…":"正在读取腾讯文档…"),work:{execute(values)}){r in
            var o=r
            if let err=(r["error"] ?? r["format_error"]) as? String {
                o["status"]="排期待核对";o["note"]=err;o["text"]=""
                self.manual=o;self.editing=false;self.message(err,true);return
            }
            let cancelled=r.flag("cancelled")
            o["status"]=cancelled ? "停会":(self.sample ? "历史样例":"手动草稿")
            if !cancelled && !self.sample {
                o["note"]=r.flag("auto_number") ? "使用本机记录的会议号，请复核号码与地点。":"手动预览，请核对会议号与地点。"
            }
            if redraw {
                o["pdf"]=cachedFile
                if !cachedPapers.isEmpty {o["papers"]=cachedPapers}
            }
            self.manual=o;self.editing=false
            if !self.sample && !redraw && self.autoPDF && r.flag("paper") {self.getPDF()}
        }
    }
    func getPDF(_ index:Int?=nil){
        let item=draft, rows=item.items("papers")
        if let i=index {
            guard rows.indices.contains(i) else{return}
            if openPDF(rows[i].s("file")) {return}
        }else if rows.count<=1 && openPDF(item.s("pdf")) {return}
        guard item.flag("paper"),!item.mapAt("plan").isEmpty else{message("未找到文件，请重读排期。",true);return}
        var values:Dict=["operation":"pdf","source":board.s("source"),"plan":item.mapAt("plan"),"folder":folder]
        if let i=index {values["paperIndex"]=i}
        request(values,"正在查找公开 PDF，通知仍可复制…"){r in
            var copy=item, updated=r.items("papers")
            guard !updated.isEmpty, rows.isEmpty || updated.count==rows.count else{
                self.message("文献列表已变化，请重读排期。",true);return
            }
            if let i=index {
                for j in rows.indices where j != i {updated[j]=rows[j]}
            }
            copy["papers"]=updated;copy["pdf"]=updated[0].s("file");self.manual=copy
            let saved=updated.filter{!$0.s("file").isEmpty}.count
            if updated.count==1 {
                self.message(saved==1 ? "文献已保存至下载目录。":updated[0].s("error"),saved==0)
            }else{
                self.message("已保存 "+String(saved)+"/"+String(updated.count)+" 篇文献，可在右侧逐篇打开或重试。")
            }
        }
    }
    private func openPDF(_ file:String)->Bool {
        guard !file.isEmpty, fm.fileExists(atPath:file) else{return false}
        return NSWorkspace.shared.open(URL(fileURLWithPath:file))
    }
    func openDOI(_ code:String){
        if !code.isEmpty, let u=URL(string:"https://doi.org/"+code), u.host=="doi.org" { NSWorkspace.shared.open(u) }
    }
    func gotoMonth(){
        nav(.month)
        month=beginMonth(selected);monthly=effective;monthly.weekday=wd(selected)
        monthly.videoProvider=defaultVideo
        if manualTerm==nil {monthly.roomNumber=defaultRoom}
        reviews=[:];expanded=day;filter=false
        loadMonth()
    }
    func changeMonth(_ amount:Int){
        month=add(amount,month,.month);monthly.roomNumber=defaultRoom;monthly.videoProvider=defaultVideo;monthEdited();loadMonth()
    }
    func monthEdited(){reviews=[:];expanded="";manualPlatform="";message()}
    func loadMonth(){
        guard !busy else{return}
        monthNeedsLoad=false
        let requests=services.map{monthly.request($0,"plan",month)}
        task("读取本机记录…",work:{
            var out=Dict()
            for (key,job) in zip(services,requests){out[key]=execute(job)}
            return out
        }){result in
            for k in services {
                let part=result.mapAt(k)
                self.reviews[k]=Review(rows:part.items("rows"),problem:part.s("error"))
            }
        }
    }
    func audit(_ keys:[String]){
        guard !busy,!keys.isEmpty,validConfig() else{return}
        let selected=keys[0], data=monthly.request(selected,"check",month)
        monthNeedsLoad=false
        reviews[selected]=nil
        task("正在只读核对"+monthly.school(selected)+"本月预约…",work:{execute(data)}){part in
            self.acceptRows(selected,part,live:true)
            if keys.count>1{self.audit(Array(keys.dropFirst()))}
            else {self.message("本月核对结束，请查看各平台状态。未提交预约。")}
        }
    }
    func acceptRows(_ k:String,_ r:Dict,live:Bool){
        let rows=r.items("rows")
        if k=="video" && rows.contains(where:{$0.s("videoProvider","sjtu") != monthly.videoProvider}) {
            reviews[k]=nil;message("腾讯会议账号已变化，请重新核对。",true);return
        }
        var issue=r.s("error")
        if issue.isEmpty,let row=rows.first(where:{["login","offline","review","unknown","unverified"].contains($0.s("code"))}){
            issue=row.s("detail")
        }
        if issue.contains("登录") {setSession(monthly.channel(k),"login")}
        else if rows.contains(where:{["ours","free","pending","busy","submitted","rejected","resource"].contains($0.s("code"))}) {setSession(monthly.channel(k),"checked")}
        reviews[k]=Review(rows:rows,token:live ? r.s("token"):"",checked:live ? Date():nil,problem:issue)
        if let row=rows.first(where:{$0.s("day")==day}), monthly.range(k)==effective.range(k),monthly.purpose==effective.purpose,
           k != "video" || monthly.videoProvider==effective.videoProvider,
           k != "room" || (monthly.roomNumber==effective.roomNumber && row.s("room")==effective.roomNumber){
            local[k]=row
        }
    }
    func prepareSubmit(_ key:String){
        guard let r=reviews[key],!r.picked.isEmpty,r.picked.isSubset(of:r.free) else{message("核对已过期，请重新核对。",true);return}
        manualPlatform=key;show(.submit)
    }
    func manualBooking(_ k:String, preview:Bool){
        guard !busy,validConfig(),let review=reviews[k],!review.picked.isEmpty,review.picked.isSubset(of:review.free),
              preview ? review.picked.count==1 : (extra == .submit && k==manualPlatform && (k=="video" || agree))
        else{message("请重新核对日期及授权。",true);return}
        if k=="room" && !review.picked.allSatisfy({review.row($0).s("room")==monthly.roomNumber}) {
            message("会议室已变化，请重新核对。",true);return
        }
        if k=="video" && !review.picked.allSatisfy({review.row($0).s("videoProvider","sjtu")==monthly.videoProvider}){
            message("腾讯会议账号已变动，请重新核对。",true);return
        }
        var cmd=monthly.request(k,preview ? "prefill":"book",month)
        if k=="video" && !preview && !review.overlaps.isEmpty {
            guard agree else{message("请确认是否同时保留两个账号的预约。",true);return}
            cmd["keepOtherDates"]=review.overlaps
        }
        if k=="video" && monthly.pku {
            guard let p=readPKU() else{message("请先在登录与资料填写北大视频的申请邮箱和理由。",true);return}
            cmd["pkuContact"]=p
        }
        cmd["selected"]=review.picked.sorted();cmd["token"]=review.token
        if k=="room" {
            let profile = editingContact ? form.values : PersonalProfile.read()
            guard let contact=profile else{message("请先在「登录与资料」填写校内预约资料。",true);return}
            cmd.merge(contact){_,new in new}
            if !preview {cmd["agreement"]=noticeRule}
        }
        if !preview {cmd["confirmed"]=true;reviews[k]=nil}
        extra=nil;agree=false
        let payload=cmd
        task(preview ? "正在后台测试预填，不提交申请。网页可能记住填写内容…":"正在后台复核、提交并读取结果，请勿退出。",work:{execute(payload)}){r in
            if let msg=r["error"] as? String {
                if msg.contains("登录"){self.setSession(self.monthly.channel(k),"login")}
                self.message(msg,true);return
            }
            if preview {self.message(r.s("message"));return}
            self.acceptRows(k,r,live:false)
            self.message("已处理所选日期，请核对回执。")
        }
    }
}

extension Model {
    func auditPlan(){
        let data=plan.data
        request(["operation":"auto_audit","term":data],"正在只读核对可见日期，不提交申请…"){r in
            self.diagnostic="计划核对结果\n\n"+r.list("lines").joined(separator:"\n")+"\n\n已匹配的会议号保存在本机。"
            self.monthNeedsLoad=true
            for k in services {
                let lines=r.list("lines").filter{ $0.contains(k=="video" ? "云视频":"线下会议室") }
                if lines.contains(where:{$0.contains("登录")}) {self.setSession(self.plan.channel(k),"login")}
                else if lines.contains(where:{$0.contains("已核实") || $0.contains("未见冲突")}) {self.setSession(self.plan.channel(k),"checked")}
            }
            self.show(.diagnostic)
        }
    }
}
