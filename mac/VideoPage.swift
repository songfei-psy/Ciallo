import SwiftUI
import Darwin

extension Scheduler {
    // The calendar, enabled modes, agreement, launchd registration and once-per-day
    // gate stay unchanged. Keep old entries for completed semesters untouched.
    static func routing(_ existing:Dict, to provider:String, today:String) throws -> Dict {
        guard ["sjtu","pku"].contains(provider) else {throw Fault.conflict}
        guard existing.flag("enabled") else{return existing}
        guard !existing.items("terms").isEmpty else{throw Fault.missing}
        var output=existing
        output["terms"]=try existing.items("terms").map { old -> Dict in
            guard !old.s("end").isEmpty,["sjtu","pku"].contains(old.s("videoProvider","sjtu"))
            else {throw Fault.conflict}
            if old.s("end")<today {return old}
            var term=old
            term["videoProvider"]=provider
            // The Python scheduler uses this sentinel for clients predating PKU video.
            var monitors=old.list("monitor").filter{$0 != "pkuVideo"}
            if provider=="pku" {monitors.append("pkuVideo")}
            if monitors.isEmpty {term.removeValue(forKey:"monitor")} else {term["monitor"]=monitors}
            return term
        }
        output["selectedVideo"]=provider
        return output
    }

    static func samePlan(_ a:Dict,_ b:Dict)->Bool {
        NSDictionary(dictionary:a).isEqual(to:b)
    }
    func routeVideo(to provider:String, expected:Dict, bundle:URL=Bundle.main.bundleURL,
                    today:String=iso(Date())) throws -> Dict {
        let next=try Scheduler.routing(expected,to:provider,today:today)
        return try updateRunner(expected:expected,next:next,bundle:bundle)
    }

    // Upgrade an existing helper without enrolling an agent or running a task.
    func refreshInstalledReader(_ existing:Dict,bundle:URL=Bundle.main.bundleURL) throws {
        // Opening a preview or a copy from a download must not replace the user's scheduled app.
        let installedDirectories=fm.urls(for:.applicationDirectory,in:[.localDomainMask,.userDomainMask])
        guard installedDirectories.contains(where:{$0.standardizedFileURL.path==bundle.deletingLastPathComponent().standardizedFileURL.path}),
              existing.flag("enabled"),owns(existing),
              (17..<Self.rosterBuild).contains(try runnerBuild(runner(existing.s("revision")))) else{return}
        try upgradeReader(existing,bundle:bundle)
    }

    func upgradeReader(_ existing:Dict,bundle:URL=Bundle.main.bundleURL) throws {
        _ = try updateRunner(expected:existing,next:existing,bundle:bundle)
    }

    private func updateRunner(expected:Dict,next:Dict,bundle:URL) throws -> Dict {
        guard Scheduler.samePlan(config,expected) else{throw SheetError.changed}
        guard expected.flag("enabled") else{return expected}
        let fd=Darwin.open(base.appendingPathComponent("run.lock").path,O_CREAT | O_RDWR | O_NOFOLLOW,0o600)
        guard fd>=0 else{throw Fault.missing}
        defer{Darwin.close(fd)}
        guard flock(fd,LOCK_EX | LOCK_NB)==0 else{throw SheetError.busy}
        guard owns(expected),Scheduler.samePlan(config,expected) else{throw SheetError.changed}
        let installed=runner(expected.s("revision"))
        guard try installed.resourceValues(forKeys:[.isSymbolicLinkKey]).isSymbolicLink != true else{throw SheetError.upgrade}
        // Upgrade the registered private copy atomically. Never bootstrap or kick off a cycle here.
        if try runnerBuild(installed)<Self.rosterBuild {
            let staging=base.appendingPathComponent(".platform-"+UUID().uuidString+".app")
            defer{try? fm.removeItem(at:staging)}
            try fm.copyItem(at:bundle,to:staging)
            guard try runnerBuild(staging)>=Self.rosterBuild,owns(expected),Scheduler.samePlan(config,expected),
                  renamex_np(staging.path,installed.path,UInt32(RENAME_SWAP))==0
            else{throw SheetError.upgrade}
        }
        guard owns(expected),Scheduler.samePlan(config,expected) else{throw SheetError.changed}
        if !Scheduler.samePlan(next,expected){try save(next)}
        let after=config
        guard Scheduler.samePlan(next,after) else{throw SheetError.changed}
        return after
    }
}

extension Model {
    func saveVideo(_ account:String) {
        preferredVideo=account
        defaults.set(account,forKey:"preferredVideo")
    }
    func start(){
        let saved=agent.config
        // First use is an ordinary page, never a login popup or a live run.
        if saved.isEmpty && !defaults.bool(forKey:"welcomeV1") && preferredVideo.isEmpty {
            page = .settings;panel = .login
            defaults.set(true,forKey:"welcomeV1")
        }
        // Migrate the user's existing read-only selection once. With legacy automatic
        // bookings, start on the authorized account until the user explicitly switches.
        let chosen=preferredVideo
        guard saved.flag("enabled"), saved.s("selectedVideo").isEmpty,
              ["pku","sjtu"].contains(chosen), !Scheduler.canBook(saved),
              saved.items("terms").contains(where:{$0.s("end")>=iso(Date()) && $0.s("videoProvider","sjtu") != chosen})
        else {
            do {
                try agent.refreshInstalledReader(saved)
                reload(false)
            } catch {
                reload(false){self.message("后台组件暂未更新，下次启动时重试。计划保持不变。",true)}
            }
            return
        }
        syncVideo(chosen,expected:saved,initial:true)
    }
    func selectVideo(_ account:String) {
        guard !busy,["sjtu","pku"].contains(account),
              account != defaultVideo || account != monthly.videoProvider || plan.videoProvider != account else{return}
        syncVideo(account,expected:config,initial:false)
    }
    func syncVideo(_ account:String,expected:Dict,initial:Bool) {
        let scheduler=agent
        task("正在同步腾讯会议账号，请勿退出…",work:{
            do{return ["saved":try scheduler.routeVideo(to:account,expected:expected)]}
            catch Scheduler.SheetError.busy {return ["error":"后台正在核对，账号未切换。完成后请重新选择。"]}
            catch Scheduler.SheetError.changed {return ["error":"后台计划已有变动，已重新读取。请核对腾讯会议账号。"]}
            catch{return ["error":"腾讯会议账号同步失败，请检查后台计划和本机文件权限。"]}
        }){r in
            if let error=r["error"] as? String {
                self.reload(false){self.message(error,true)}
                return
            }
            self.applyVideo(account,saved:r.mapAt("saved"))
            self.reload(!initial && !self.sample){
                let label=self.plan.account
                self.message("腾讯会议账号已切换到"+label+"，本次组会、月度预约"+(self.enabled ? "和后台计划":"")+"已同步。")
            }
        }
    }
    func applyVideo(_ account:String,saved:Dict) {
        config=saved
        saveVideo(account)
        // Do not expose an earlier platform's text while the worker reloads the inbox.
        board["drafts"]=board.items("drafts").filter{$0.s("day")<iso(Date())}
        plan.videoProvider=account;monthly.videoProvider=account
        reviewedPlan=nil;reviewedRevision="";auth=[:];reviews["video"]=nil
        expanded="";manualPlatform="";agree=false;extra=nil
        editingPKU=false;pkuEmail="";pkuReason=""
        if !sample {
            manualTerm?.videoProvider=account
            manual=[:];number="";editing=false;local["video"]=nil
        }
    }
    func loadLocalVideo(){
        let query=monthly.request("video","plan",month)
        task("读取该账号的本机记录…",work:{execute(query)}){result in
            self.reviews["video"]=Review(rows:result.items("rows"),problem:result.s("error"))
        }
    }
    func readPKU(savedOnly:Bool=false)->Dict? {
        if editingPKU && !savedOnly {return ["email":pkuEmail,"reason":pkuReason]}
        return PersonalProfile.read(video:true)
    }
    func savePKU(){
        let fields:Dict=["email":pkuEmail.trimmingCharacters(in:.whitespacesAndNewlines),"reason":pkuReason.trimmingCharacters(in:.whitespacesAndNewlines)]
        request(["operation":"video_profile","videoProvider":"pku","pkuContact":fields],"核对北大申请资料…"){_ in
            if PersonalProfile.write(fields,video:true){
                self.editingPKU=false;self.pkuEmail="";self.pkuReason=""
                self.message("北大视频申请资料已单独保存至钥匙串。")
            } else {self.message("未能保存，请检查钥匙串权限。",true)}
        }
    }
}
struct VideoPicker:View {
    @ObservedObject var m:Model
    var body:some View {
        HStack(spacing:12){
            Text("腾讯会议账号").type(15,ink,.semibold).fixedSize()
            Picker("腾讯会议账号",selection:Binding(get:{m.plan.videoProvider},set:{m.selectVideo($0)})){
                Text("交我办").tag("sjtu")
                Text("北京大学").tag("pku")
            }.pickerStyle(.segmented).labelsHidden().frame(width:178)
        }
    }
}
struct PKUFields:View {
    @ObservedObject var m:Model
    var body:some View {
        VStack(alignment:.leading,spacing:9){
            HStack {
                Caption("仅用于北大视频资源申请。")
                Spacer()
                Act("从钥匙串读取","key",.link){
                    if let p=m.readPKU(savedOnly:true){
                        m.pkuEmail=p.s("email");m.pkuReason=p.s("reason");m.editingPKU=true
                    }else{m.message("未读取到北大视频申请资料。",true)}
                }
                if !m.editingPKU {
                    Act("填写申请资料","pencil",.small){m.editingPKU=true}
                }
            }
            if m.editingPKU {
                HStack{
                    Field("回执邮箱"){TextField("北大申请邮箱",text:$m.pkuEmail).entry()}
                    Field("申请理由"){TextField("请说明用途和预计人数",text:$m.pkuReason).entry()}
                }
                HStack{
                    Act("清空并收起","",.link){m.pkuEmail="";m.pkuReason="";m.editingPKU=false}
                    Spacer()
                    Act("保存视频资料","lock",.primary){m.savePKU()}
                }
            }
        }
    }
}
