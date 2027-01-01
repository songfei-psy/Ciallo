import AppKit
import UniformTypeIdentifiers
import Darwin

enum SheetSettings {
    static let templateName = "Ciallo-组会排期模板.xlsx"
    static var template:URL {assets.appendingPathComponent("templates/ccnn-schedule.xlsx")}
    static func exportTemplate(to dest:URL) throws {
        guard dest.isFileURL, dest.pathExtension.lowercased()=="xlsx",
              dest.resolvingSymlinksInPath() != template.resolvingSymlinksInPath()
        else {throw Scheduler.Fault.conflict}
        try Data(contentsOf:template).write(to:dest,options:.atomic)
    }
    // Only open canonical URLs returned by the worker, never raw input.
    static func url(_ value:String)->URL? {
        guard value.range(of:#"\Ahttps://docs\.qq\.com/sheet/[a-zA-Z0-9_-]{1,160}\z"#,
                          options:.regularExpression) != nil else{return nil}
        return URL(string:value)
    }
}

extension Scheduler {
    static let rosterBuild = 26
    var sheetFile:URL {base.appendingPathComponent("sheet.json")}
    func runnerBuild(_ bundle:URL) throws -> Int {
        let info=try Data(contentsOf:bundle.appendingPathComponent("Contents/Info.plist"))
        guard let p=try PropertyListSerialization.propertyList(from:info,format:nil) as? Dict,
              p.s("CFBundleIdentifier")==Bundle.main.bundleIdentifier,
              let build=Int(p.s("CFBundleVersion")),
              fm.isExecutableFile(atPath:bundle.appendingPathComponent("Contents/MacOS/CCNN").path)
        else {throw Fault.conflict}
        return build
    }
    var legacySheetRunner:Bool {
        let cfg=config
        guard cfg.flag("enabled"),owns(cfg) else{return false}
        return ((try? runnerBuild(runner(cfg.s("revision")))) ?? 0) < Self.rosterBuild
    }
    enum SheetError:Error {case busy,changed,upgrade}
    // This is called only when the user explicitly saves a verified change. Keep
    // the launchd path, revision, daily gate, confirmed dates and permissions intact.
    func saveSheet(_ url:String, expected:String, bundle:URL=Bundle.main.bundleURL) throws {
        guard SheetSettings.url(url) != nil else{throw Fault.conflict}
        try fm.createDirectory(at:base,withIntermediateDirectories:true,attributes:[.posixPermissions:0o700])
        let fd=Darwin.open(base.appendingPathComponent("run.lock").path,O_CREAT | O_RDWR | O_NOFOLLOW,0o600)
        guard fd >= 0 else{throw Fault.missing}
        defer{Darwin.close(fd)}
        guard flock(fd,LOCK_EX | LOCK_NB)==0 else{throw SheetError.busy}
        if fm.fileExists(atPath:sheetFile.path) {
            let bytes=try Data(contentsOf:sheetFile)
            let saved=(try? JSONSerialization.jsonObject(with:bytes)) as? Dict
            let valid=SheetSettings.url(saved?.s("url") ?? "") != nil
            let oldID=UUID(uuidString:saved?.s("revision") ?? "")?.uuidString.lowercased() ?? ""
            guard (valid ? oldID:"")==expected else{throw SheetError.changed}
        } else if !expected.isEmpty {throw SheetError.changed}
        let bytes=try JSONSerialization.data(withJSONObject:["url":url,"revision":UUID().uuidString.lowercased()])
        let cfg=config
        if cfg.isEmpty && fm.fileExists(atPath:plist.path) {throw SheetError.upgrade}
        if cfg.flag("enabled") {
            guard owns(cfg) else{throw SheetError.upgrade}
            let installed=runner(cfg.s("revision"))
            // Bring older copies up to the multi-paper reader. Replace only our own registered
            // private copy, atomically, without bootstrapping or running a job.
            if try runnerBuild(installed)<Self.rosterBuild {
                let staging=base.appendingPathComponent(".sheet-update-"+UUID().uuidString+".app")
                defer{try? fm.removeItem(at:staging)}
                try fm.copyItem(at:bundle,to:staging)
                guard try runnerBuild(staging)>=Self.rosterBuild,owns(cfg),config.s("revision")==cfg.s("revision"),
                      config.flag("enabled"), (try installed.resourceValues(forKeys:[.isSymbolicLinkKey])).isSymbolicLink != true,
                      renamex_np(staging.path,installed.path,UInt32(RENAME_SWAP))==0
                else{throw SheetError.upgrade}
            }
        }
        // The new agent also supports the previous setting if this write fails.
        try bytes.write(to:sheetFile,options:.atomic)
    }
}

extension Model {
    var sheetURL:String {board.s("sheetURL")}
    var sheetChanged:Bool { (sheetInput ?? sheetURL).trimmingCharacters(in:.whitespacesAndNewlines) != sheetURL }
    func openSheet(){
        guard let url=SheetSettings.url(sheetURL),NSWorkspace.shared.open(url)
        else{message("请在「通知与文献」检查已保存的表格链接。",true);return}
    }
    func saveTemplate(_ window:NSWindow?) {
        guard let window=window else{return}
        let panel=NSSavePanel()
        panel.nameFieldStringValue=SheetSettings.templateName
        panel.directoryURL=fm.urls(for:.downloadsDirectory,in:.userDomainMask).first
        if let type=UTType(filenameExtension:"xlsx"){panel.allowedContentTypes=[type]}
        panel.canCreateDirectories=true
        panel.prompt="保存模板"
        panel.beginSheetModal(for:window){answer in
            guard answer == .OK, let url=panel.url else{return}
            do{
                try SheetSettings.exportTemplate(to:url)
                self.message("模板已保存到 "+(url.path as NSString).abbreviatingWithTildeInPath)
            }catch{self.message("模板未保存，请检查文件名和目录权限。",true)}
        }
    }
    // Refresh only the registered helper. The URL, revision and cached notices
    // must survive an upgrade, even when the spreadsheet is offline.
    func syncReader(){
        guard !busy, !sheetChanged, validConfig(), agent.legacySheetRunner else{return}
        let scheduler=agent, existing=config
        task("正在同步后台读取规则…",work:{
            do{
                try scheduler.upgradeReader(existing)
                return ["saved":true]
            }catch Scheduler.SheetError.busy{
                return ["error":"后台正在运行，请稍后再同步。"]
            }catch{
                return ["error":"无法更新后台，原计划已保留。请刷新后重试。"]
            }
        }){result in
            if result.flag("saved"){self.message("后台读取规则已更新，计划和文档链接保持不变。")}
            else{self.message(result.s("error"),true)}
        }
    }
    func checkSheet(save:Bool=false){
        guard !busy else{return}
        let previous=sheetURL, candidate=sheetInput ?? previous, expected=board.s("source")
        let agent=self.agent
        let check:Dict=["operation":"sheet_verify","url":candidate]
        task("正在检查「汇报名单」的表头…",work:{
            let result=execute(check)
            guard let url=result["url"] as? String else{return result}
            if !save {return ["checked":true,"summary":result.s("summary")]}
            guard url != previous else{return ["checked":true,"summary":result.s("summary")]}
            do{
                try agent.saveSheet(url,expected:expected)
                return ["saved":true]
            }catch Scheduler.SheetError.busy {
                return ["error":"后台正在运行，请稍后再保存。"]
            }catch Scheduler.SheetError.changed {
                return ["error":"另一窗口已更换链接，请刷新后再试。"]
            }catch Scheduler.SheetError.upgrade {
                return ["error":"无法同步旧版后台，请检查本机后台计划。"]
            }catch{
                return ["error":"保存失败，请检查本机文件权限和后台状态。"]
            }
        }) {result in
            if result.flag("checked"){
                self.message("格式检查通过 · "+result.s("summary"));return
            }
            guard result.flag("saved") else{
                self.message(result.s("error","未能验证表格。")+" 链接未变更。",true);return
            }
            self.sheetInput=nil
            self.manual=[:];self.editing=false;self.sample=false;self.number=""
            self.board["drafts"]=[Dict]()
            self.reload{
                if self.board["issue"] == nil {
                    self.message("腾讯文档已更换。已有的近期通知请在「本次组会」重读。")
                }
            }
        }
    }
}
