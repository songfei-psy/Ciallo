import SwiftUI
import AppKit

enum AppBrand {
    static let version = Bundle.main.object(forInfoDictionaryKey:"CFBundleShortVersionString") as? String ?? ""
    static let title = Bundle.main.object(forInfoDictionaryKey:"CFBundleDisplayName") as? String ?? "Ciallo"
    static let icon = NSImage(contentsOf:assets.appendingPathComponent("CialloMark.png")) ?? NSApp.applicationIconImage!
}

// Switch focus styling with the input method, even if a pointer click
// does not move the macOS first responder. All events go to AppKit as usual.
final class CialloWindow:NSWindow {
    weak var model:Model?
    override func sendEvent(_ event:NSEvent) {
        if event.type == .leftMouseDown || event.type == .rightMouseDown {
            if model?.keyboardNavigation==true {model?.keyboardNavigation=false}
        } else if event.type == .keyDown && event.keyCode==48 {
            if model?.keyboardNavigation==false {model?.keyboardNavigation=true}
        }
        super.sendEvent(event)
    }
}

// Preserve Tab and VoiceOver navigation. Only the three page buttons replace
// the system's square ring with a keyboard-only indicator matching the pill.
struct NavigationFocus:ViewModifier {
    @FocusState private var focused:Bool
    let keyboard:Bool
    @ViewBuilder func body(content:Content)->some View {
        if #available(macOS 14.0,*) {
            content.focused($focused)
                .focusEffectDisabled()
                .overlay {
                    if focused && keyboard {
                        RoundedRectangle(cornerRadius:8,style:.continuous)
                            .strokeBorder(forest.opacity(0.72),lineWidth:1.5)
                            .allowsHitTesting(false)
                    }
                }
        } else {content}
    }
}

final class Controller:NSObject,NSApplicationDelegate,NSWindowDelegate {
    let m=Model()
    var window:CialloWindow!
    var timer:Timer?
    var stamp=""
    func addMenu(){
        let menu=NSMenu()
        let appItem=NSMenuItem()
        menu.addItem(appItem)
        let main=NSMenu()
        let about=main.addItem(withTitle:"关于 Ciallo",action:#selector(showAbout(_:)),keyEquivalent:"")
        about.target=self
        main.addItem(.separator())
        main.addItem(withTitle:"隐藏 "+AppBrand.title,action:#selector(NSApplication.hide(_:)),keyEquivalent:"h")
        main.addItem(withTitle:"退出 "+AppBrand.title,action:#selector(NSApplication.terminate(_:)),keyEquivalent:"q")
        appItem.submenu=main
        let edit=NSMenuItem()
        menu.addItem(edit)
        let e=NSMenu(title:"编辑")
        for (title,fn,key) in [("撤销",Selector(("undo:")),"z"),("剪切",#selector(NSText.cut(_:)),"x"),
                              ("复制",#selector(NSText.copy(_:)),"c"),("粘贴",#selector(NSText.paste(_:)),"v"),
                              ("全选",#selector(NSText.selectAll(_:)),"a")] {
            e.addItem(withTitle:title,action:fn,keyEquivalent:key)
        }
        edit.submenu=e
        let pages=NSMenuItem();menu.addItem(pages)
        let view=NSMenu(title:"显示")
        for (i,p) in Page.allCases.enumerated(){
            let item=view.addItem(withTitle:p.rawValue,action:#selector(switchPage(_:)),keyEquivalent:String(i+1))
            item.tag=i;item.target=self
        }
        pages.submenu=view
        NSApp.mainMenu=menu
    }
    @objc func showAbout(_ sender:NSMenuItem){
        window.makeKeyAndOrderFront(nil)
        m.showingAbout=true
    }
    @objc func switchPage(_ source:NSMenuItem){
        if !m.showingAbout && !m.busy {m.nav(Page.allCases[source.tag])}
    }
    func applicationDidFinishLaunching(_ n:Notification) {
        addMenu()
        let view=NSHostingView(rootView:Root(m:m))
        window=CialloWindow(contentRect:NSRect(x:0,y:0,width:1060,height:700),
                        styleMask:[.titled,.closable,.miniaturizable,.resizable],backing:.buffered,defer:false)
        window.model=m
        window.title=AppBrand.title
        window.titleVisibility = .hidden;window.titlebarAppearsTransparent=true
        window.isReleasedWhenClosed=false;window.delegate=self
        window.appearance=NSAppearance(named:.aqua)
        window.backgroundColor = .white
        window.contentView=view
        window.contentMinSize=NSSize(width:916,height:570)
        window.setContentSize(NSSize(width:1060,height:700))
        window.center()
        window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps:true)
        // Start without assigning a default button when macOS enters the key loop.
        window.makeFirstResponder(nil)
        m.start()
        timer=Timer.scheduledTimer(withTimeInterval:30,repeats:true){[weak self] _ in
            self?.handleWake()
            self?.checkUpdates()
        }
    }
    func handleWake(){
        guard m.loaded,!m.busy,let revision=m.agent.takeWake() else{return}
        m.task("正在执行已启用的计划，请勿退出。",work:{
            ["code":Int(Scheduler.tick(revision))]
        }) { [weak self] result in
            if result["code"] as? Int != 0 {
                self?.m.message("后台计划未完成，请检查运行记录。",true)
            }
            self?.stamp=""
        }
    }
    // While left open, follow the local inbox without polling the web.
    func checkUpdates(){
        guard m.loaded,!m.showingAbout,!m.busy,m.extra==nil,m.page == .home,!m.editing,!m.showingDate,!m.sample else{return}
        let path=m.agent.base.appendingPathComponent("tasks.sqlite3").path
        let attrs=try? fm.attributesOfItem(atPath:path)
        let latest=String((attrs?[.modificationDate] as? Date)?.timeIntervalSince1970 ?? 0)
        let meta=try? fm.attributesOfItem(atPath:m.agent.sheetFile.path)
        let source=String((meta?[.modificationDate] as? Date)?.timeIntervalSince1970 ?? 0)
        let cfg=m.agent.config
        let value=latest+source+cfg.s("revision")+cfg.s("selectedVideo")+iso(Date())
        if stamp != value || (m.manual.isEmpty && !m.current.isEmpty && m.day==iso(Date()) && String(timestamp().suffix(5))>=m.effective.start){
            stamp=value
            m.reload(m.pinned || !m.manual.isEmpty || m.day == m.upcoming.first?.s("day") && m.day > iso(Date()))
        }
    }
    func applicationDidBecomeActive(_ n:Notification){checkUpdates()}
    func applicationShouldTerminateAfterLastWindowClosed(_ app:NSApplication)->Bool{true}
    func applicationShouldHandleReopen(_ app:NSApplication,hasVisibleWindows:Bool)->Bool{
        if !hasVisibleWindows{window?.makeKeyAndOrderFront(nil)}
        return true
    }
    func applicationShouldTerminate(_ sender:NSApplication)->NSApplication.TerminateReply {
        if m.busy && m.status.contains("请勿"){
            m.message("操作尚未结束，请勿退出。",true)
            return .terminateCancel
        }
        return .terminateNow
    }
    func windowShouldClose(_ sender:NSWindow)->Bool {applicationShouldTerminate(NSApp) == .terminateNow}
}

struct Root:View {
    @ObservedObject var m:Model
    var body:some View{
        VStack(spacing:0){
            header
            Rule()
            ScrollView(.vertical,showsIndicators:true){
                Group {
                    if let extra=m.extra {
                        DetailPage(m:m,section:extra)
                    }else{
                        switch m.page {
                        case .home: HomePage(m:m)
                        case .month: MonthPage(m:m)
                        case .settings: SettingsPage(m:m)
                        }
                    }
                }.frame(maxWidth:1190,alignment:.topLeading)
                    .padding(.horizontal,32).padding(.vertical,23)
                    .frame(maxWidth:.infinity,alignment:.top)
            }.id(m.page.rawValue+m.panel.rawValue+String(describing:m.extra))
            Rule()
            footer
        }.background(canvas).accentColor(forest)
            .disabled(m.showingAbout)
            .accessibilityHidden(m.showingAbout)
            .overlay {
                if m.showingAbout {AboutPage {m.showingAbout=false}}
            }
            .environment(\.locale,Locale(identifier:"zh_CN"))
            .preferredColorScheme(.light)
    }
    var header:some View {
        ZStack{
            HStack(spacing:11){
                Image(nsImage:AppBrand.icon).resizable().interpolation(.high)
                    .frame(width:40,height:40)
                    .clipShape(RoundedRectangle(cornerRadius:11,style:.continuous))
                    .overlay(RoundedRectangle(cornerRadius:11,style:.continuous).strokeBorder(ink.opacity(0.10)))
                    .accessibilityHidden(true)
                Text(verbatim:AppBrand.title)
                    .font(.system(size:18,weight:.semibold,design:.rounded)).foregroundColor(ink)
                    .lineLimit(1).minimumScaleFactor(0.86)
                Spacer()
                Button{m.nav(.settings,.plan)}label:{
                    HStack(spacing:7){
                        Circle().fill(m.enabled ? forest:sub).frame(width:7,height:7)
                        Text(m.liveLabel).type(12,m.enabled ? forest:sub,.medium)
                    }.padding(.horizontal,12).frame(height:28).background(Capsule().fill(m.enabled ? mint:canvas))
                }.buttonStyle(.plain)
            }
            HStack(spacing:3){
                ForEach(Page.allCases,id:\.self){p in
                    let active=m.page==p
                    Button{m.nav(p)}label:{
                        Text(p.rawValue).type(14,active ? forest:sub,active ? .semibold:.medium)
                            .frame(width:98,height:32)
                            .background(RoundedRectangle(cornerRadius:8).fill(active ? Color.white:Color.clear)
                                .shadow(color:.black.opacity(active ? 0.08:0),radius:2,y:1))
                            .contentShape(Rectangle())
                    }.buttonStyle(.plain).modifier(NavigationFocus(keyboard:m.keyboardNavigation))
                }
            }.padding(4).background(RoundedRectangle(cornerRadius:11).fill(canvas))
        }.padding(.horizontal,32).padding(.top,1).padding(.bottom,16).background(Color.white).disabled(m.busy)
    }
    var footer:some View {
        HStack(spacing:10){
            if m.busy {ProgressView().controlSize(.small)}
            if !m.status.isEmpty {
                Text(m.status).type(12,m.warning ? amber:sub,.medium).lineLimit(3).help(m.status)
            }else{
                Image(systemName:"clock").foregroundColor(sub)
                Text(m.enabled ? "每天 "+hourText(m.activeHour)+" 检查  ·  北京时间":"后台未启用  ·  北京时间").type(12,sub)
                if let last=m.board.items("runs").first{
                    Text("上次运行  "+last.s("stamp")).type(12,sub)
                }
            }
            Spacer(minLength:8)
            Act("刷新","arrow.clockwise",.link){m.refreshView()}.disabled(m.busy || m.extra != nil || m.editing)
            Text("·").foregroundColor(sub)
            Act("运行记录","clock.arrow.circlepath",.link){m.show(.logs)}.disabled(m.busy)
            Button {m.showingAbout=true} label: {
                HStack(spacing:4) {
                    Image(systemName:"info.circle")
                    Text("V"+AppBrand.version)
                }.type(12,sub).padding(.leading,6).frame(height:24).contentShape(Rectangle())
            }.buttonStyle(.plain).help("关于 Ciallo · 开发者")
                .accessibilityLabel("关于 Ciallo，版本 "+AppBrand.version)
        }.padding(.horizontal,32).padding(.vertical,10).background(Color.white)
    }
}
