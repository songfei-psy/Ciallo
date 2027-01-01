import Foundation
import AppKit

typealias Dict = [String:Any]
let supportDirectory = "CCNN"
let defaults: UserDefaults = .standard
let fm: FileManager = .default
let home: URL = fm.homeDirectoryForCurrentUser
let assets: URL = Bundle.main.resourceURL ?? URL(fileURLWithPath:fm.currentDirectoryPath)
let calendar = { () -> Calendar in
    var c = Calendar(identifier:.gregorian)
    c.timeZone = TimeZone(identifier:"Asia/Shanghai")!
    return c
}()
let fmt: DateFormatter = {
    let f = DateFormatter()
    f.locale = Locale(identifier:"en_US_POSIX")
    f.calendar = calendar
    f.timeZone = calendar.timeZone
    f.dateFormat = "yyyy.MM.dd"
    return f
}()

// The release is deliberately independent of PATH, Homebrew, Conda and Xcode.
func execute(_ data:Dict) -> Dict {
    let python=assets.appendingPathComponent("runtime/bin/python3")
    guard fm.isExecutableFile(atPath:python.path) else {
        return ["error":"安装包缺少运行组件，请重新安装完整的 Ciallo。"]
    }
    let job = Process(), input = Pipe(), output = Pipe()
    job.executableURL = python
    job.currentDirectoryURL=assets
    job.arguments = ["-I","-B","-X","utf8",assets.appendingPathComponent("worker.py").path]
    var env=ProcessInfo.processInfo.environment
    for key in env.keys where key.hasPrefix("PYTHON") || key.hasPrefix("PLAYWRIGHT_") || key.hasPrefix("DYLD_") || key.hasPrefix("NODE_") {
        env.removeValue(forKey:key)
    }
    env["PATH"]="/usr/bin:/bin:/usr/sbin:/sbin"
    env["CIALLO_EMBEDDED"]="1"
    env["CIALLO_WEBKIT"]="1"
    job.environment=env
    job.standardInput = input
    job.standardOutput = output
    let debug = data.s("operation") == "auto_selftest" && env["CIALLO_CHECK_DEBUG"] == "1"
    job.standardError = debug ? FileHandle.standardError : FileHandle.nullDevice
    let bridge=WebBridge(data)
    defer {
        try? input.fileHandleForWriting.close()
        bridge.cleanup()
        if job.isRunning {job.terminate()}
    }
    func send(_ dict:Dict)throws{
        var bytes=try JSONSerialization.data(withJSONObject:dict)
        bytes.append(10)
        try input.fileHandleForWriting.write(contentsOf:bytes)
    }
    do {
        try job.run()
        try send(data)
        var pending=Data()
        while true {
            let chunk=output.fileHandleForReading.availableData
            if chunk.isEmpty {break}
            pending.append(chunk)
            guard pending.count < 16*1024*1024 else {break}
            while let lf=pending.firstIndex(of:10) {
                let line=pending[..<lf]
                pending.removeSubrange(...lf)
                guard let packet=try JSONSerialization.jsonObject(with:line) as? Dict else{
                    return ["error":"组件响应格式异常。"]
                }
                if packet["wk"]==nil {
                    job.waitUntilExit()
                    return packet
                }
                try send(bridge.request(packet))
            }
        }
    } catch {return ["error":"内置组件未启动，请检查安装包是否完整。"]}
    return ["error":"本地组件返回异常。"]
}

func background(_ run:@escaping ()->Int32) -> Never {
    let application=NSApplication.shared
    application.setActivationPolicy(.accessory)
    DispatchQueue.global(qos:.userInitiated).async {exit(run())}
    application.run()
    exit(11)
}
signal(SIGPIPE,SIG_IGN)
if CommandLine.arguments.dropFirst().first=="--scheduled" {
    let revision=CommandLine.arguments.count==3 ? CommandLine.arguments[2]:""
    background{Scheduler.tick(revision, delegateToApp:true)}
}
if CommandLine.arguments.dropFirst().first=="--check-worker" {
    guard WebService.policyOK else{exit(12)}
    if !CommandLine.arguments.contains("--browsers") {
        let result=execute(["operation":"auto_selftest","browsers":false])
        exit(Int32(result["code"] as? Int ?? 11))
    }
    background{
        let result=execute(["operation":"auto_selftest","browsers":true])
        return Int32(result["code"] as? Int ?? 11)
    }
}
if CommandLine.arguments.dropFirst().first=="--check-scheduler" {
    exit(Scheduler.selfTest())
}
let app=NSApplication.shared
let controller=Controller()
app.setActivationPolicy(.regular)
app.delegate=controller
app.run()
