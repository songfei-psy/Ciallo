import SwiftUI
import ImageIO
import UniformTypeIdentifiers

// Documentation fixtures only. Never start the controller, Python worker,
// web sessions, Keychain, or the live scheduler.
let app = NSApplication.shared
app.setActivationPolicy(.accessory)
app.appearance = NSAppearance(named: .aqua)
app.finishLaunching()

let model = Model()
let demo:Dict = [
    "begin":"2027-03-01", "end":"2027-06-30", "weekday":2, "start":"19:00",
    "roomStart":"19:00", "roomEnd":"21:00", "roomNumber":"101",
    "purpose":"实验室例会", "watch":true, "room":true, "video":true, "videoProvider":"sjtu"
]
model.plan = Term(demo)
model.monthly = model.plan
model.config = ["enabled":true, "hour":9, "terms":[demo], "selectedVideo":"sjtu"]
model.selected = dateOf("2027-03-03")!
model.month = beginMonth(model.selected)
let days = model.plan.dates(in:model.month)
let title1 = "How We Remember a Route"
let title2 = "Learning to Plan in a Changing World"
let text = [
    "2027.03.03（周三）", "晚上 19:00-22:00", "🌟 示例同学甲 文献汇报",
    "1. "+title1, "2. "+title2, "线下参会地点："+model.plan.place,
    "线上腾讯会议：\n#腾讯会议：••• ••• •••",
    "---", "下次组会安排：", "2027.03.10", "示例同学乙 个人进展"
].joined(separator:"\n\n")
let docs:[Dict] = [
    ["title":title1, "file":"example.pdf","kind":"公开全文"],
    ["title":title2, "file":"", "error":"暂未找到可核实的公开 PDF。"]
]
let draft:Dict = ["day":model.day, "status":"通知已生成", "text":text,
                  "paper":true, "papers":docs, "videoProvider":"sjtu", "note":"PDF 已保存 1/2 篇"]
let current:Dict = ["day":model.day, "term":demo, "due":true]
model.board = ["activeDays":days, "upcoming":[current], "drafts":[draft],
               "runs":[["stamp":"2027-03-01 09:00"]]]
model.local = ["video":["code":"ours","number":"••• ••• •••"],"room":["code":"ours"]]
for service in services {
    let rows:[Dict] = days.enumerated().map { index, day in
        let booked = index < 3 || (index == 3 && service == "room")
        return ["day":day, "code":booked ? "ours":"free", "state":booked ? "已预约":"可预约",
                "number":booked && service == "video" ? "••• ••• •••":""]
    }
    model.reviews[service] = Review(rows:rows, token:"", checked:Date())
}

let output = URL(fileURLWithPath:CommandLine.arguments[1], isDirectory:true)
let gif = CGImageDestinationCreateWithURL(output.appendingPathComponent("notice.gif") as CFURL,
                                          UTType.gif.identifier as CFString, 5, nil)!
CGImageDestinationSetProperties(gif, [kCGImagePropertyGIFDictionary:[kCGImagePropertyGIFLoopCount:0]] as CFDictionary)

func capture(_ page:Page, name:String = "", height:Int = 778, delay:Double = 0) throws {
    model.page = page
    let frame = NSRect(x:0, y:0, width:1060, height:CGFloat(height))
    let window = NSWindow(contentRect:frame, styleMask:.borderless, backing:.buffered, defer:false)
    window.isReleasedWhenClosed = false
    window.backgroundColor = .white
    window.appearance = NSAppearance(named:.aqua)
    let view = NSHostingView(rootView:Root(m:model).padding(.top,18).background(Color.white))
    view.frame = frame
    window.contentView = view
    window.orderFrontRegardless()
    window.makeFirstResponder(nil)
    RunLoop.main.run(until:Date().addingTimeInterval(0.8))
    view.layoutSubtreeIfNeeded()
    window.displayIfNeeded()
    let rep = NSBitmapImageRep(bitmapDataPlanes:nil, pixelsWide:Int(frame.width)*(delay > 0 ? 1 : 2), pixelsHigh:height*(delay > 0 ? 1 : 2),
        bitsPerSample:8, samplesPerPixel:4, hasAlpha:true, isPlanar:false, colorSpaceName:.deviceRGB,
        bytesPerRow:0, bitsPerPixel:0)!
    rep.size = frame.size
    view.cacheDisplay(in:view.bounds, to:rep)
    if delay > 0 {
        let properties = [kCGImagePropertyGIFDictionary:[kCGImagePropertyGIFDelayTime:delay]] as CFDictionary
        CGImageDestinationAddImage(gif, rep.cgImage!, properties)
    } else {
        let png = rep.representation(using:.png, properties:[:])!
        guard png.count > 35000 else { fatalError("Empty view: "+name) }
        try png.write(to:output.appendingPathComponent(name+".png"))
    }
    window.orderOut(nil)
}
try capture(.home, name:"meeting")
try capture(.month, name:"month", height:658)
try capture(.settings, name:"semester", height:703)

// A short offline storyboard, rendered directly from the same SwiftUI views.
// No external work, clipboard writes, or simulated input events.
model.board["drafts"] = [Dict]()
try capture(.home, delay:2.4)
model.busy = true
model.status = "正在读取腾讯文档…"
model.manual = ["status":"读取中"]
try capture(.home, delay:1.6)
model.busy = false
model.status = ""
model.manual = [:]
model.board["drafts"] = [draft]
try capture(.home, delay:3.0)
var saved = draft
var completed = docs
completed[1] = ["title":title2, "file":"another.pdf", "kind":"预印本"]
saved["papers"] = completed
saved["note"] = "PDF 已保存 2/2 篇"
model.board["drafts"] = [saved]
try capture(.home, delay:3.0)
model.status = "已复制到剪贴板，请核对后自行发送。"
try capture(.home, delay:2.0)
guard CGImageDestinationFinalize(gif) else { fatalError("Failed to encode the demo") }
