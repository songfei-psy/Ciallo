import AppKit

let words = [
    "NEW":"已登录，登录窗口已关闭", "STORED":"已有登录有效，未打开登录窗口",
    "MATCH":"同主题、同时段", "PENDING":"同主题，待审核", "BUSY":"时段有重叠",
    "NOT_SEEN":"未见匹配记录", "AMBIGUOUS":"多条记录重叠，需核实",
    "LOGIN":"需要重新登录", "CLOSED":"已关闭登录窗口", "NETWORK":"连接失败，请检查校园网",
    "TIMEOUT":"等待超时，请检查校园网", "REDIRECT":"地址变化，已停止", "HTTP":"平台返回错误",
    "BAD_PAGE":"房间地址不符", "HEADING":"房间标题不符", "FORM":"检测到预约表单，已停止",
    "NO_ROOM":"未能唯一匹配房间", "AXIS":"时间轴变化", "WEEK":"周历日期不符",
    "BAD_SEARCH":"未能核实日期查询控件", "BAD_EVENT":"无法识别预约条目",
    "RULE":"未能启用访问限制", "BLOCKED":"已阻止非查询跳转", "LAYOUT":"未能识别页面或登录状态",
    "SCRIPT":"页面读取失败", "TERMINATED":"网页进程退出", "UNSTABLE":"周历仍在加载，无法确认",
    "PROCESS":"检查进程未返回有效结果", "CLEARED":"已清除本工具的登录数据"
]
func word(_ s:String)->String {words[s] ?? "未能确认"}
func nextWednesday()->String {
    var c=Calendar(identifier:.gregorian); c.timeZone=TimeZone(identifier:"Asia/Shanghai")!
    let today=Date(), shift=(4-c.component(.weekday,from:today)+7)%7
    let f=DateFormatter();f.locale=Locale(identifier:"en_US_POSIX");f.timeZone=c.timeZone;f.dateFormat="yyyy-MM-dd"
    return f.string(from:c.date(byAdding:.day,value:shift,to:today)!)
}

@MainActor final class Dashboard:NSObject,NSApplicationDelegate {
    var window=NSWindow(contentRect:NSRect(x:0,y:0,width:700,height:548),styleMask:[.titled,.closable,.miniaturizable],backing:.buffered,defer:false)
    var day=NSTextField(string:nextWednesday()),room=NSTextField(string:"1701"),topic=NSTextField(string:"ccnn 组会")
    var buttons=[NSButton]()
    var lines=[NSTextField]()
    let summary=NSTextField(wrappingLabelWithString:"")
    var child:Process?
    var running=false
    var report=""
    var copyButton=NSButton()
    func applicationShouldTerminateAfterLastWindowClosed(_ sender:NSApplication)->Bool {true}
    func applicationWillTerminate(_ notification:Notification){if let proc=child,proc.isRunning {proc.terminate()}}
    func add(_ item:NSView,_ x:Int,_ y:Int,_ width:Int,_ height:Int) {
        item.frame=NSRect(x:x,y:548-y-height,width:width,height:height)
        window.contentView!.addSubview(item)
    }
    @discardableResult func label(_ s:String,_ x:Int,_ y:Int,_ w:Int,_ size:CGFloat=13, bold:Bool=false, color:NSColor = .labelColor)->NSTextField {
        let v=NSTextField(labelWithString:s)
        v.font = .systemFont(ofSize:size,weight:bold ? .semibold:.regular)
        v.textColor=color;v.lineBreakMode = .byTruncatingTail
        add(v,x,y,w,Int(size)+7)
        return v
    }
    func button(_ text:String, _ action:Selector,_ x:Int,_ y:Int,_ width:Int)->NSButton {
        let b=NSButton(title:text,target:self,action:action)
        b.bezelStyle = .rounded
        add(b,x,y,width,34);buttons.append(b);return b
    }
    func applicationDidFinishLaunching(_ note: Notification) {
        window.title="Ciallo Lab  ·  北大会议室"
        window.isReleasedWhenClosed=false
        label("WKWebView    /    独立只读测试",28,22,490,12,bold:true,color:.systemTeal)
        label("核对会议室预约",28,47,550,24,bold:true)
        label("仅在可信校园网登录。校内平台使用 HTTP，本工具不会把账号、验证码或结果发到云端。",28,86,650,13,color:.secondaryLabelColor)
        for (x,width,field,title) in [(28,140,day,"日期（北京时间）"),(184,92,room,"会议室"),(292,218,topic,"预约主题")] {
            label(title,x,123,width,12,color:.secondaryLabelColor)
            field.font = .systemFont(ofSize:15)
            field.usesSingleLineMode=true;field.lineBreakMode = .byTruncatingTail
            field.setAccessibilityLabel(title)
            add(field,x,145,width,26)
        }
        label("线下时段",530,123,140,12,color:.secondaryLabelColor)
        label("19:00 – 21:00",530,148,140,15,bold:true)
        let start=button("登录并测试",#selector(startLogin),22,188,138)
        start.bezelColor = .systemTeal
        _=button("仅静默复查",#selector(startQuiet),160,188,132)
        _=button("清除测试登录",#selector(clear),518,188,158)
        let sep=NSBox();sep.boxType = .separator;add(sep,28,238,644,2)
        for (index, title) in ["登录状态","关窗后核对","退出后复查 1","退出后复查 2"].enumerated() {
            let y=258+index*34
            label(title,28,y,142,14,bold:true)
            lines.append(label("等待测试",180,y,495,14,color:.secondaryLabelColor))
        }
        summary.font = .systemFont(ofSize:14,weight:.medium)
        summary.maximumNumberOfLines=3
        add(summary,28,408,643,65)
        summary.stringValue="登录成功后请等待自动关窗。工具将重新查询三次，再退出登录进程并分两次静默复查。不会新增、修改或取消预约。"
        label("测试登录仅保存在本机，与 Ciallo 正式版相互独立。",28,498,482,12,color:.secondaryLabelColor)
        copyButton=button("复制脱敏结果",#selector(copyResults),518,488,158)
        copyButton.isEnabled=false
        window.center();window.makeKeyAndOrderFront(nil)
        window.makeFirstResponder(nil)
        NSApp.activate(ignoringOtherApps:true)
        #if FIXTURE
        if CommandLine.arguments.contains("--ui-fixture") {
            day.stringValue="2030-04-10";room.stringValue="4057";topic.stringValue="Demo"
            Task { @MainActor in
                await self.execute(true)
                let exact = self.report.contains("NEW · MATCH · MATCH · MATCH · SILENT") &&
                    self.report.components(separatedBy:"MATCH · SILENT").count==4 &&
                    !self.report.contains("VISIBLE")
                print(exact ? "OK":"FAILED")
                exit(exact ? 0:1)
            }
        }
        #endif
    }
    func setBusy(_ value:Bool){
        running=value
        for b in buttons {b.isEnabled = !value}
        copyButton.isEnabled = !value && !report.isEmpty
        for f in [day,room,topic] {f.isEnabled = !value}
    }
    func worker(_ mode:String,_ target:Target) async -> [String] {
        let job=Process(), input=Pipe(), output=Pipe()
        job.executableURL=Bundle.main.executableURL; job.arguments=[mode]
        job.standardInput=input;job.standardOutput=output;job.standardError=FileHandle.nullDevice
        job.environment=ProcessInfo.processInfo.environment.filter{["HOME","PATH","TMPDIR","LANG","LC_ALL","USER","LOGNAME","__CF_USER_TEXT_ENCODING"].contains($0.key)}
        child=job
        defer {child=nil}
        do {
            let json=try JSONEncoder().encode(target)
            try job.run()
            if mode != "--clean" {input.fileHandleForWriting.write(json)}
            input.fileHandleForWriting.closeFile()
            let end=ProcessInfo.processInfo.systemUptime+(mode=="--sign-in" ? 865:82)
            while job.isRunning {
                if ProcessInfo.processInfo.systemUptime>end {job.terminate();return ["TIMEOUT"]}
                await pause(230)
            }
            guard job.terminationStatus==0 else{return ["PROCESS"]}
            let codes=String(decoding:output.fileHandleForReading.readDataToEndOfFile(),as:UTF8.self)
                .trimmingCharacters(in:.whitespacesAndNewlines).components(separatedBy:"|")
            return !codes.isEmpty && codes.allSatisfy(outcomes.contains) ? codes : ["PROCESS"]
        } catch {return ["PROCESS"]}
    }
    func describe(_ raw:[String])->String {
        let parts=raw.filter{quietResults.contains($0)}
        let display=raw.filter{!["SILENT","VISIBLE","NEW","STORED"].contains($0)}
        let desc=parts.count==3 && Set(parts).count==1 ? word(parts[0])+" × 3" : display.map(word).joined(separator:" / ")
        return desc+(raw.last=="SILENT" ? "  ·  无弹窗" : raw.last=="VISIBLE" ? "  ·  检测到窗口":"")
    }
    func execute(_ login:Bool) async {
        if running {return}
        let t=Target(room:room.stringValue.trimmingCharacters(in:.whitespaces).uppercased(),day:day.stringValue,topic:topic.stringValue)
        guard t.valid else {summary.stringValue="请检查房间、主题及日期，日期格式为 YYYY-MM-DD。";return}
        report="";setBusy(true)
        for line in lines {line.stringValue="—"}
        var details=[String](), all=[String]()
        defer {
            report=(["Ciallo Lab · WKWebView · macOS "+ProcessInfo.processInfo.operatingSystemVersionString]+details).joined(separator:"\n")
            setBusy(false)
        }
        if login {
            lines[0].stringValue="正在连接校内平台…"
            summary.stringValue="如出现登录窗口，请自行输入账号和验证码。登录后会自动关窗并进行三轮核对，请稍候。"
            let r=await worker("--sign-in",t)
            details.append("登录和关窗后  "+r.joined(separator:" · "))
            lines[0].stringValue=word(r[0])
            guard ["NEW","STORED"].contains(r[0]) else {
                summary.stringValue="未能完成登录。请检查校园网连接，登录页面只能在本机操作。没有提交预约。";return
            }
            lines[1].stringValue=describe(r)
            all += r.filter(quietResults.contains)
            if r.last=="VISIBLE" {summary.stringValue="关窗后检测到其他窗口，未通过静默测试。";return}
        } else {
            lines[0].stringValue="仅复查已保存的状态，不会要求登录"
            lines[1].stringValue="跳过"
        }
        for i in 0..<2 {
            lines[i+2].stringValue="等待新进程…"
            summary.stringValue="正在用独立进程复查。期间不会打开登录窗口，若登录过期会在此显示。"
            await pause(i==0 ? (login ? 5500:200):15000)
            lines[i+2].stringValue="正在静默读取周历…"
            let r=await worker("--silent",t)
            details.append("独立进程 \(i+1)  "+r.joined(separator:" · "))
            lines[i+2].stringValue=describe(r)
            if r.first=="LOGIN" {
                summary.stringValue="新进程需要登录。当前没有确认登录可跨进程复用，没有重试登录或提交预约。";return
            }
            guard r.count==2,r.last=="SILENT",quietResults.contains(r[0]) else {
                summary.stringValue="本轮未确认静默复查成功。网络或周历读取异常不能用于判断登录是否失效。";return
            }
            all.append(r[0])
        }
        if all.count != (login ? 5:2) || Set(all).count != 1 {
            summary.stringValue="各次读数不同或有检查未完成，请核对上方结果。";return
        }
        summary.stringValue="短时跨进程复查成功，\(all.count) 次读数一致。"+(all[0]=="MATCH" ? "主题和时段相符，未核验预约人身份。":"只报告所见周历，未确认预约归属或可用性。")+"可稍后点击「仅静默复查」检查更长时间的登录有效性。"
    }
    @objc func startLogin(){Task{await execute(true)}}
    @objc func startQuiet(){Task{await execute(false)}}
    @objc func clear(){
        if running{return}
        Task{
            if running{return}
            report="";setBusy(true)
            let r=await worker("--clean",anonymous)
            lines.forEach{$0.stringValue="—"}
            summary.stringValue=word(r[0]);setBusy(false)
        }
    }
    @objc func copyResults(){
        guard !report.isEmpty else{return}
        NSPasteboard.general.clearContents();NSPasteboard.general.setString(report,forType:.string)
        copyButton.title="已复制";Task{await pause(1700);copyButton.title="复制脱敏结果"}
    }
}
