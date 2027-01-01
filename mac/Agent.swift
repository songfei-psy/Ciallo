import Foundation
import AppKit
import UserNotifications

// Per-user launch agent. Nothing is installed until the user confirms the date list.
struct Scheduler {
    static let label="org.ccnn.meeting.autotasks"
    static let live=Scheduler(user:home)
    let user:URL
    var base:URL { user.appendingPathComponent("Library/Application Support/\(supportDirectory)/automation") }
    var plan:URL { base.appendingPathComponent("plan.json") }
    var plist:URL { user.appendingPathComponent("Library/LaunchAgents/\(Self.label).plist") }
    var domain:String {"gui/\(getuid())"}
    var config:Dict {
        guard let data=try? Data(contentsOf:plan),let x=try? JSONSerialization.jsonObject(with:data) as? Dict else{return [:]}
        return x
    }
    var enabled:Bool {config["enabled"] as? Bool == true}
    enum Fault:Error {case missing,conflict,registration}
    func runner(_ revision:String)->URL {
        base.appendingPathComponent("Agent-\(revision).app")
    }
    func list(_ revision:String)->Dict {
        let executable=runner(revision).appendingPathComponent("Contents/MacOS/CCNN").path
        return ["Label":Self.label,"ProgramArguments":[executable,"--scheduled",revision],
                "RunAtLoad":true,"StartCalendarInterval":["Minute":0],"ProcessType":"Background",
                "WorkingDirectory":base.path,"Umask":63]
    }
    func save(_ object:Dict)throws {
        try fm.createDirectory(at:base,withIntermediateDirectories:true,attributes:[.posixPermissions:0o700])
        try JSONSerialization.data(withJSONObject:object,options:[.sortedKeys]).write(to:plan,options:.atomic)
        try fm.setAttributes([.posixPermissions:0o600],ofItemAtPath:plan.path)
    }
    static func launch(_ args:[String])->Bool{
        let job=Process()
        job.executableURL=URL(fileURLWithPath:"/bin/launchctl")
        job.arguments=args;job.standardOutput=FileHandle.nullDevice;job.standardError=FileHandle.nullDevice
        do{try job.run();job.waitUntilExit();return job.terminationStatus==0}catch{return false}
    }
    func owns(_ existing:Dict)->Bool {
        guard let stamp=existing["revision"] as? String, UUID(uuidString:stamp) != nil,
              let bytes=try? Data(contentsOf:plist),
              let saved=try? PropertyListSerialization.propertyList(from:bytes,format:nil) as? Dict,
              let args=saved["ProgramArguments"] as? [String] else{return false}
        return saved["Label"] as? String==Self.label && args==list(stamp)["ProgramArguments"] as? [String]
    }
    func stop(_ ctl:([String])->Bool=Scheduler.launch)throws {
        var old=config
        if !old.isEmpty{
            old["enabled"]=false
            try save(old)
        }
        guard fm.fileExists(atPath:plist.path) else{return}
        guard owns(old) else{throw Fault.conflict}
        let key=domain+"/"+Self.label
        if !ctl(["bootout",key]) && ctl(["print",key]) {throw Fault.registration}
        try fm.removeItem(at:plist)
        // Only retire the private copy created for this exact registration.
        if let stamp=old["revision"] as? String,UUID(uuidString:stamp) != nil {
            try? fm.removeItem(at:runner(stamp))
        }
    }
    func install(terms:[Dict],hour:Int,bundle:URL=Bundle.main.bundleURL,
                 ctl:([String])->Bool=Scheduler.launch)throws {
        guard !terms.isEmpty,(0...23).contains(hour) else{throw Fault.missing}
        let stamp=UUID().uuidString
        let folder=runner(stamp)
        let cfg:Dict=["enabled":true,"revision":stamp,"hour":hour,"terms":terms,
                      "selectedVideo":terms.last?.s("videoProvider","sjtu") ?? "sjtu"]
        try fm.createDirectory(at:base,withIntermediateDirectories:true,attributes:[.posixPermissions:0o700])
        try fm.createDirectory(at:plist.deletingLastPathComponent(),withIntermediateDirectories:true)
        if fm.fileExists(atPath:plist.path) && !owns(config){throw Fault.conflict}
        if !fm.fileExists(atPath:plist.path) && ctl(["print",domain+"/"+Self.label]) { throw Fault.conflict }
        try fm.copyItem(at:bundle,to:folder)
        do{
            guard fm.isExecutableFile(atPath:folder.appendingPathComponent("Contents/MacOS/CCNN").path)
            else{throw Fault.missing}
            let bytes=try PropertyListSerialization.data(fromPropertyList:list(stamp),format:.xml,options:0)
            try stop(ctl)
            try save(cfg)
            try bytes.write(to:plist,options:.atomic)
            try fm.setAttributes([.posixPermissions:0o600],ofItemAtPath:plist.path)
            guard ctl(["bootstrap",domain,plist.path]) else{throw Fault.registration}
        }catch{
            if config["revision"] as? String==stamp {
                var disabled=cfg
                disabled["enabled"]=false
                try? save(disabled)
                if owns(disabled){try? fm.removeItem(at:plist)}
            }
            try? fm.removeItem(at:folder)
            throw error
        }
    }
    static func canBook(_ cfg:Dict)->Bool {
        let terms=cfg["terms"] as? [Dict] ?? []
        return terms.contains { term in
            term["watch"] as? Bool != true && (term["video"] as? Bool == true || term["room"] as? Bool == true)
        }
    }
    static func preceding(_ old:[Dict],before day:String,watch:Bool)->[Dict] {
        old.filter{ ($0["begin"] as? String ?? "") < day }.map { previous in
            var term=previous
            if watch {
                term["watch"]=true
                term.removeValue(forKey:"agreement")
            }
            return term
        }
    }
    static func request(_ cfg:Dict,manual:Bool,refreshDay:String?=nil)->Dict {
        let terms=cfg["terms"] as? [Dict] ?? []
        var payload:Dict=["operation":manual ? "auto_run":"auto_tick","confirmed":manual,
                          "revision":cfg["revision"] as? String ?? "",
                          "folder":defaults.string(forKey:"pdfDir") ?? home.appendingPathComponent("Downloads/CCNN组会文献").path,
                          "paper":defaults.object(forKey:"auto") as? Bool ?? true]
        if let day=refreshDay {
            payload["operation"]="auto_refresh"
            payload["day"]=day
            payload["confirmed"]=false
            return payload
        }
        if terms.contains(where:{$0["room"] as? Bool==true && $0["watch"] as? Bool != true}),
           let profile=PersonalProfile.read(interactive:manual){
            payload["profile"]=profile
        }
        if terms.contains(where:{$0.s("videoProvider")=="pku" && $0.flag("video") && !$0.flag("watch")}),
           let p=PersonalProfile.read(interactive:manual,video:true){payload["pkuContact"]=p}
        return payload
    }
    static func askForNotices(){
        UNUserNotificationCenter.current().requestAuthorization(options:[.alert,.sound]) { _,_ in }
    }
    static func signal(_ title:String,_ text:String){
        let center=UNUserNotificationCenter.current()
        let completed=DispatchSemaphore(value:0)
        center.getNotificationSettings{ settings in
            guard settings.authorizationStatus == .authorized || settings.authorizationStatus == .provisional
            else{completed.signal();return}
            let content=UNMutableNotificationContent()
            content.title=title;content.body=text
            let request=UNNotificationRequest(identifier:"ccnn.automation.status",content:content,trigger:nil)
            center.add(request){ _ in completed.signal() }
        }
        _=completed.wait(timeout:.now()+4)
    }
    // The scheduled process leaves a short-lived marker. It contains
    // no commands or account state. The app must own the very same plan,
    // then re-read it and pass the existing daily gate and exclusive lock.
    var wakeFile:URL {base.appendingPathComponent("scheduled.wake")}
    func offerWake(_ revision:String,now:Date=Date())throws {
        let payload:Dict=["revision":revision,"expires":now.timeIntervalSince1970+90]
        try JSONSerialization.data(withJSONObject:payload).write(to:wakeFile,options:.atomic)
    }
    func takeWake(now:Date=Date())->String? {
        guard let data=try? Data(contentsOf:wakeFile),
              let marker=try? JSONSerialization.jsonObject(with:data) as? Dict,
              let expiry=marker["expires"] as? Double,
              (0...90).contains(expiry-now.timeIntervalSince1970) else{return nil}
        let cfg=config, revision=marker.s("revision")
        guard cfg.flag("enabled"),cfg.s("revision")==revision,owns(cfg),
              let build=Int(Bundle.main.infoDictionary?.s("CFBundleVersion") ?? ""),
              (try? runnerBuild(runner(revision))) == build,
              unlink(wakeFile.path)==0 else{return nil}
        return revision
    }
    func delegateWake(_ revision:String)->Bool {
        guard let id=Bundle.main.bundleIdentifier,owns(config) else{return false}
        let open=NSRunningApplication.runningApplications(withBundleIdentifier:id).contains {
            $0.processIdentifier != getpid() && $0.activationPolicy == .regular && !$0.isTerminated
        }
        guard open else{return false}
        do {try offerWake(revision)} catch {return false}
        for _ in 0..<160 {
            if !fm.fileExists(atPath:wakeFile.path) {return true}
            Thread.sleep(forTimeInterval:0.5)
        }
        // Whoever unlinks the marker owns the run. Fall back if the GUI quit.
        return unlink(wakeFile.path) != 0 && errno == ENOENT
    }
    static func tick(_ stamp:String,delegateToApp:Bool=false)->Int32 {
        let cfg=live.config
        guard !stamp.isEmpty,cfg["revision"] as? String==stamp,cfg["enabled"] as? Bool==true,
              let hour=cfg["hour"] as? Int,calendar.component(.hour,from:Date())>=hour else{return 0}
        if delegateToApp && live.delegateWake(stamp){return 0}
        let result=execute(request(cfg,manual:false))
        if let error=result["error"] as? String {
            let note="\(fmt.string(from:Date()))  \(error)"
            try? Data(note.utf8).write(to:live.base.appendingPathComponent("last-error.txt"),options:.atomic)
            signal("请检查组会计划","请打开运行记录，检查软件环境或登录状态。")
            return 1
        }
        let logins=result["needs_login"] as? [String] ?? []
        if !logins.isEmpty {
            let names=logins.map{$0=="room" ? "北大会议室":($0=="pkuVideo" ? "北大视频":"交大云视频")}.joined(separator:"、")
            signal("组会预约需要重新登录","请在 Ciallo 中登录"+names+"，然后核对本次组会。")
        }else if (result["warnings"] as? Int ?? 0)>0{
            signal("组会安排待核对","请在运行记录中检查登录、时段或文献。")
        }else if result["changed"] as? Bool == true{
            signal("组会通知已更新","请在「本次组会」中查看。")
        }
        if result["skipped"] as? Bool != true {try? fm.removeItem(at:live.base.appendingPathComponent("last-error.txt"))}
        return 0
    }
    static func checkMessage(_ code:Int32)->String {
        switch code {
        case 0: return """
        ✓  临时后台副本启动成功
        ✓  内置运行环境完整
        ✓  模拟两校核对，未提交任何预约
        ✓  会前两天生成一份 12 月 23 日样例通知
        ✓  同日重复唤醒时跳过，通知未重复生成
        ✓  临时计划更新、停用和清理检查通过

        未安装后台任务。真实登录状态请用「月度预约」的只读核对检查。
        """
        case 11: return "内置运行组件无法启动，请重新安装 Ciallo。"
        case 12: return "无法连接系统 WebKit，请重新打开 Ciallo。"
        case 13: return "系统 WebKit 离线测试未通过，请检查应用完整性。"
        case 14: return "腾讯文档离线测试未通过，请检查应用完整性。"
        case 16: return "内置安全证书未通过自检，请重新安装完整的 Ciallo。"
        case 15: return "样例排期或通知生成未能通过检查。请检查应用完整性和临时目录权限。"
        default: return "临时后台程序自检没有完成，请检查应用副本和临时目录权限。编号 \(code)"
        }
    }
    // Use temporary paths and an in-memory launchctl double, never a user's jobs.
    static func selfTest(browsers:Bool=false)->Int32 {
        let tmp=fm.temporaryDirectory.appendingPathComponent("ccnn-check-"+UUID().uuidString)
        defer{try? fm.removeItem(at:tmp)}
        let test=Scheduler(user:tmp)
        var actions:[String]=[]
        let ctl:([String])->Bool={args in actions.append(args[0]);return args[0] != "print"}
        do{
            let legacy:Dict=["begin":"2026-09-01","room":true,"video":true,"agreement":"demo"]
            let terms=preceding([legacy],before:"2027-01-01",watch:true)
            let sample:Dict=["terms":terms]
            guard !canBook(sample),terms.first?["agreement"]==nil,
                  request(sample,manual:false)["profile"]==nil,
                  request(["terms":[legacy]],manual:false,refreshDay:"2026-12-23")["profile"]==nil
            else{return 7}
            try test.install(terms:terms,hour:9,ctl:ctl)
            guard test.enabled,test.owns(test.config),actions.last=="bootstrap" else{return 2}
            let old=test.runner(test.config["revision"] as! String)
            let rev=test.config.s("revision"),now=Date()
            try test.offerWake("not-this-plan",now:now)
            guard test.takeWake(now:now)==nil else{return 9}
            try test.offerWake(rev,now:now)
            guard test.takeWake(now:now.addingTimeInterval(91))==nil else{return 9}
            try test.offerWake(rev,now:now)
            guard test.takeWake(now:now)==rev,test.takeWake(now:now)==nil else{return 9}
            // Launch the exact copied executable, with an isolated diagnostic entry point.
            let child=Process()
            child.executableURL=old.appendingPathComponent("Contents/MacOS/CCNN")
            child.currentDirectoryURL=test.base
            child.arguments=browsers ? ["--check-worker","--browsers"]:["--check-worker"]
            child.standardInput=FileHandle.nullDevice
            child.standardOutput=FileHandle.nullDevice
            child.standardError=FileHandle.nullDevice
            try child.run()
            child.waitUntilExit()
            guard child.terminationReason == .exit else{return 8}
            guard child.terminationStatus==0 else{return child.terminationStatus}
            try test.install(terms:terms,hour:8,ctl:ctl)
            guard !fm.fileExists(atPath:old.path),test.owns(test.config) else{return 3}
            try test.stop(ctl)
            guard !test.enabled,!fm.fileExists(atPath:test.plist.path),actions.last=="bootout" else{return 4}
            do{try test.install(terms:terms,hour:9,ctl:{_ in false});return 5}catch{}
            guard !test.enabled,!fm.fileExists(atPath:test.plist.path) else{return 6}
            print(checkMessage(0))
            return 0
        }catch{print("Local scheduler test failed");return 1}
    }
}
