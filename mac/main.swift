import Foundation
import AppKit

typealias Dict = [String:Any]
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
    job.environment=env
    job.standardInput = input
    job.standardOutput = output
    job.standardError = FileHandle.nullDevice
    do {
        let request = try JSONSerialization.data(withJSONObject:data)
        try job.run()
        try input.fileHandleForWriting.write(contentsOf:request)
        try input.fileHandleForWriting.close()
        let reply = output.fileHandleForReading.readDataToEndOfFile()
        job.waitUntilExit()
        if let result = try JSONSerialization.jsonObject(with:reply) as? Dict {return result}
    } catch {return ["error":"内置组件未启动，请检查安装包是否完整。"]}
    return ["error":"本地组件返回异常。"]
}

if CommandLine.arguments.dropFirst().first=="--scheduled" {
    let revision=CommandLine.arguments.count==3 ? CommandLine.arguments[2]:""
    exit(Scheduler.tick(revision))
}
if CommandLine.arguments.dropFirst().first=="--check-worker" {
    let result=execute(["operation":"auto_selftest","browsers":CommandLine.arguments.contains("--browsers")])
    if let code=result["code"] as? Int {exit(Int32(code))}
    exit(11)
}
if CommandLine.arguments.dropFirst().first=="--check-scheduler" {
    exit(Scheduler.selfTest())
}
let app=NSApplication.shared
let controller=Controller()
app.setActivationPolicy(.regular)
app.delegate=controller
app.run()
