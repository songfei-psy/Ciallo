import AppKit
import WebKit

let outcomes=Set(quietResults+["NEW","STORED","LOGIN","SIGNED","CLEARED","NO_ROOM","TIMEOUT","CLOSED","BLOCKED","REDIRECT","HTTP","NETWORK","LAYOUT","AXIS","WEEK","BAD_PAGE","HEADING","FORM","BAD_SEARCH","BAD_EVENT","SCRIPT","RULE","UNSTABLE","PROCESS","TERMINATED","VISIBLE","SILENT","LIVE"])
@MainActor final class Watch: NSObject {
    var seen=false
    func start(){
        NSWorkspace.shared.notificationCenter.addObserver(self,selector:#selector(active(_:)),name:NSWorkspace.didActivateApplicationNotification,object:nil)
        NotificationCenter.default.addObserver(self,selector:#selector(shown(_:)),name:NSWindow.didBecomeKeyNotification,object:nil)
        NotificationCenter.default.addObserver(self,selector:#selector(shown(_:)),name:NSApplication.didBecomeActiveNotification,object:nil)
    }
    @objc func active(_ note:Notification) {
        if let app=note.userInfo?[NSWorkspace.applicationUserInfoKey] as? NSRunningApplication,
            app.processIdentifier==ProcessInfo.processInfo.processIdentifier {seen=true}
    }
    @objc func shown(_ note:Notification){seen=true}
    func visible()->Bool {seen || NSApp.windows.contains(where:{$0.isVisible})}
}
@main
@MainActor struct Program {
    static var dashboard: Dashboard?
    static func main() {
        let app=NSApplication.shared
        let mode=CommandLine.arguments.dropFirst().first ?? ""
        var modes=["--sign-in","--silent","--clean","--anonymous"]
        #if FIXTURE
        modes.append(contentsOf:["--test-keep","--test-session"])
        #endif
        if modes.contains(mode) {
            app.setActivationPolicy(mode=="--sign-in" ? .accessory : .prohibited)
            Task { @MainActor in
                let result=await run(mode)
                let safe=result.map{outcomes.contains($0) ? $0:"PROCESS"}.joined(separator:"|")
                FileHandle.standardOutput.write(Data((safe+"\n").utf8))
                exit(0)
            }
        } else {
            app.setActivationPolicy(.regular)
            dashboard=Dashboard()
            app.delegate=dashboard
        }
        app.run()
    }
    static func run(_ mode:String) async -> [String] {
        let target: Target
        if mode=="--anonymous" || mode=="--clean" {target=anonymous}
        else {
            guard let t=try? JSONDecoder().decode(Target.self,from:FileHandle.standardInput.readDataToEndOfFile()), t.valid else {return ["PROCESS"]}
            target=t
        }
        let probe=RoomReader(target,isolated:mode=="--anonymous")
        if mode=="--clean" {
            await withCheckedContinuation { (c:CheckedContinuation<Void,Never>) in
                probe.store.removeData(ofTypes:WKWebsiteDataStore.allWebsiteDataTypes(),modifiedSince:Date.distantPast){c.resume()}
            }
            return ["CLEARED"]
        }
        guard await probe.prepare() else{return ["RULE"]}
        let watcher=Watch()
        var result=[String]()
        if mode=="--anonymous" {
            probe.fresh()
            probe.go(roomStatus)
            let s=await probe.waitFor("inspect",23)
            probe.discard()
            return [s]
        }
        if mode=="--sign-in" {
            let login=await probe.authorize()
            probe.discard()
            guard ["NEW","STORED"].contains(login) else{return [login]}
            result.append(login)
            NSApp.setActivationPolicy(.prohibited)
            await pause(1100)
        }
        #if FIXTURE
        if mode.hasPrefix("--test-") {
            probe.fresh()
            probe.go(origin+(mode=="--test-keep" ? "?fixture=keep":"?fixture=session"))
            let s=await probe.waitFor("inspect",10)
            guard s=="SIGNED" else{return [s]}
            probe.discard()
            result.append("NEW")
            await pause(1100)
        }
        #endif
        watcher.start()
        for i in 0..<(mode=="--silent" ? 1:3) {
            if i>0 {await pause(850)}
            let status=await probe.verify()
            result.append(status)
            if !quietResults.contains(status) {break}
        }
        result.append(watcher.visible() ? "VISIBLE":"SILENT")
        return result
    }
}
