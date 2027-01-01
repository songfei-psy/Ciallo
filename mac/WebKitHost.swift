import AppKit
import WebKit

// All navigation, including target=_blank, remains inside this service.
// Authentication pages may render, but never receive automated field operations.
enum WebService:String {
    case sheet, room, sjtu, pku

    func permits(_ url:URL, automation:Bool=false) -> Bool {
        guard let host=url.host?.lowercased(),url.user==nil,url.password==nil,url.port==nil else{return false}
        if self == .room {return host=="222.29.101.3" && ["http","https"].contains(url.scheme)}
        guard url.scheme=="https" else{return false}
        switch self {
        case .sheet:
            return host=="docs.qq.com" && url.path.range(of:#"^/sheet/[a-zA-Z0-9_-]{1,160}/?$"#,
                                                         options:.regularExpression) != nil
        case .sjtu:
            return host=="meeting.sjtu.edu.cn" || (!automation && host.hasSuffix(".sjtu.edu.cn"))
        case .pku:
            if ["portal.pku.edu.cn","portal.w.pku.edu.cn","process.pku.edu.cn","process-443.w.pku.edu.cn",
                "meeting.tencent.com"].contains(host) {return true}
            return !automation && (host.hasSuffix(".pku.edu.cn") || host.hasSuffix(".tencent.com") ||
                                    host.hasSuffix(".qq.com") || host.hasSuffix(".weixin.qq.com"))
        case .room: return false
        }
    }

    static var policyOK:Bool {
        let cases:[(WebService,String,Bool,Bool)] = [
            (.sheet,"https://docs.qq.com/sheet/Example123",true,true),
            (.sheet,"https://docs.qq.com.evil.invalid/sheet/Example123",true,false),
            (.sheet,"https://docs.qq.com/doc/Example123",false,false),
            (.room,"http://222.29.101.3/?co=res&ac=status",true,true),
            (.room,"http://222.29.101.3.evil.invalid/",true,false),
            (.room,"http://222.29.101.3:8000/",true,false),
            (.sjtu,"https://meeting.sjtu.edu.cn/",true,true),
            (.sjtu,"https://jaccount.sjtu.edu.cn/",false,true),
            (.sjtu,"https://jaccount.sjtu.edu.cn/",true,false),
            (.pku,"https://meeting.tencent.com/user-center/",true,true),
            (.pku,"https://process.pku.edu.cn/",true,true),
            (.pku,"https://iaaa.pku.edu.cn/",true,false),
            (.pku,"https://portal.pku.edu.cn@unrelated.invalid/",false,false),
            (.pku,"file:///tmp/invalid",false,false)
        ]
        return cases.allSatisfy{ service,raw,automated,expected in
            guard let url=URL(string:raw) else{return false}
            return service.permits(url,automation:automated)==expected
        }
    }
    var title:String {
        switch self {
        case .sheet:return "腾讯文档"
        case .room:return "北大会议室 · 请在校园网内登录"
        case .sjtu:return "交我办 · jAccount 登录"
        case .pku:return "北大视频 · 门户与腾讯会议（SSO 域名 pku）"
        }
    }
}

// The process owns the session, not the one-request Python worker. No cookie
// values cross the bridge. A fresh store for each untrusted public workbook.
final class WebSession:NSObject, WKUIDelegate, WKNavigationDelegate, NSWindowDelegate {
    private static var stores:[WebService:WKWebsiteDataStore]=[:]
    private let service:WebService
    private let interactive:Bool
    private let diagnostic:Bool
    private var store:WKWebsiteDataStore
    private var pages=[Int:WKWebView]()
    private var windows=[Int:NSWindow]()
    private var errors=[Int:String]()
    private var statuses=[Int:Int]()
    private var committed=Set<Int>()
    private var serial=0
    private var cancelled=false
    private var closed=false
    private var currentSheet:String?
    private static let controls=try? String(contentsOf:assets.appendingPathComponent("Controls.js"),encoding:.utf8)
    private static let sheet=try? String(contentsOf:assets.appendingPathComponent("Sheet.js"),encoding:.utf8)

    init(service:WebService,visible:Bool,diagnostic:Bool){
        self.service=service
        self.interactive=visible
        self.diagnostic=diagnostic
        if service == .sheet || diagnostic {
            store = .nonPersistent()
        } else {
            store = Self.stores[service] ?? .nonPersistent()
            Self.stores[service]=store
        }
        super.init()
    }
    private func id(_ view:WKWebView)->Int? { pages.first(where:{$0.value===view})?.key }
    private func permitted(_ url:URL?)->Bool {
        guard let url else{return false}
        if url.absoluteString=="about:blank"{return true}
        return !diagnostic && service.permits(url) && (currentSheet == nil || currentSheet==url.path)
    }
    private func add(_ inherited:WKWebViewConfiguration?=nil)->WKWebView {
        let cfg=inherited ?? WKWebViewConfiguration()
        if inherited==nil {
            cfg.websiteDataStore=store
            cfg.preferences.javaScriptCanOpenWindowsAutomatically=(service == .pku || service == .sjtu)
            cfg.preferences.inactiveSchedulingPolicy = .none
            if service == .room && !diagnostic {
                // The campus site is HTTP. Block third-party resources, including
                // scripts, not just redirects. Compile before starting navigation.
                if let rules=Self.roomRules { cfg.userContentController.add(rules) }
            }
        }
        let size=NSRect(x:0,y:0,width:1280,height:820)
        let web=WKWebView(frame:size,configuration:cfg)
        web.navigationDelegate=self
        web.uiDelegate=self
        web.allowsLinkPreview=false
        serial+=1
        pages[serial]=web
        let win=NSWindow(contentRect:size,styleMask:interactive ? [.titled,.closable,.resizable,.miniaturizable]:[.borderless],
                         backing:.buffered,defer:false)
        win.isReleasedWhenClosed=false
        win.isRestorable=false
        win.title=service.title
        win.delegate=self
        win.contentView=web
        windows[serial]=win
        if interactive {
            win.center()
            focus(serial)
            NSApp.activate(ignoringOtherApps:true)
        } else {
            win.collectionBehavior=[.transient,.ignoresCycle]
            win.ignoresMouseEvents=true
            win.isExcludedFromWindowsMenu=true
            win.alphaValue=0
            win.sharingType = .none
            win.orderBack(nil)
        }
        return web
    }

    // Keep previous SSO pages alive while the next step is in view.
    private func focus(_ number:Int) {
        guard interactive,!closed,let current=windows[number] else{return}
        for (key,win) in windows where key != number {win.orderOut(nil)}
        current.makeKeyAndOrderFront(nil)
    }

    private static var roomRules:WKContentRuleList?
    static func prepare(_ service:WebService, _ done:@escaping(Bool)->Void) {
        guard service == .room, roomRules==nil else{done(true);return}
        let source = #"[{"trigger":{"url-filter":".*"},"action":{"type":"block"}},{"trigger":{"url-filter":"^https?://222\\.29\\.101\\.3/"},"action":{"type":"ignore-previous-rules"}}]"#
        WKContentRuleListStore.default().compileContentRuleList(forIdentifier:"CialloCampusOnly1",encodedContentRuleList:source){list,_ in
            roomRules=list
            done(list != nil)
        }
    }
    private func remove(_ number:Int) {
        let web=pages.removeValue(forKey:number)
        web?.navigationDelegate=nil;web?.uiDelegate=nil;web?.stopLoading()
        let win=windows.removeValue(forKey:number)
        win?.delegate=nil;win?.contentView=nil;win?.close()
    }
    func finish(){
        closed=true
        for n in Array(pages.keys){remove(n)}
    }
    func windowWillClose(_ notification:Notification) {
        guard let win=notification.object as? NSWindow,let n=windows.first(where:{$0.value===win})?.key else{return}
        windows[n]=nil;remove(n)
        // Closing the only visible login window cancels the operation.
        cancelled=true
    }
    func webViewDidClose(_ web:WKWebView){
        if let n=id(web) {
            remove(n)
            if let previous=pages.keys.max(){focus(previous)}
        }
    }
    func webView(_ web:WKWebView,createWebViewWith cfg:WKWebViewConfiguration,
                 for action:WKNavigationAction,windowFeatures:WKWindowFeatures)->WKWebView? {
        guard !closed, !diagnostic, service == .pku || service == .sjtu, pages.count<24,
              permitted(action.request.url) else{return nil}
        return add(cfg)
    }
    func webView(_ web:WKWebView,decidePolicyFor action:WKNavigationAction,
                 decisionHandler:@escaping(WKNavigationActionPolicy)->Void) {
        if action.shouldPerformDownload {decisionHandler(.cancel);return}
        if action.targetFrame?.isMainFrame == true, let n=id(web) {errors[n]=nil}
        if !diagnostic && action.targetFrame?.isMainFrame == false && service != .room {
            let scheme=action.request.url?.scheme
            decisionHandler(["https","about","data","blob"].contains(scheme) ? .allow:.cancel);return
        }
        let allow=permitted(action.request.url)
        if !allow,action.targetFrame?.isMainFrame==true,let n=id(web){errors[n]="blocked"}
        decisionHandler(allow ? .allow:.cancel)
    }
    func webView(_ web:WKWebView,decidePolicyFor response:WKNavigationResponse,
                 decisionHandler:@escaping(WKNavigationResponsePolicy)->Void) {
        if response.isForMainFrame,let n=id(web){
            guard permitted(response.response.url),response.canShowMIMEType else {
                errors[n]="blocked";decisionHandler(.cancel);return
            }
            statuses[n]=(response.response as? HTTPURLResponse)?.statusCode ?? 200
        }
        decisionHandler(response.canShowMIMEType ? .allow:.cancel)
    }
    func webView(_ web:WKWebView,didCommit nav:WKNavigation!){
        if let n=id(web) {committed.insert(n);windows[n]?.title=service.title+"   ·   "+(web.url?.host ?? "")}
    }
    private func failed(_ web:WKWebView,_ error:Error){
        if let n=id(web),(error as NSError).code != NSURLErrorCancelled,errors[n]==nil{errors[n]="network"}
    }
    func webView(_ web:WKWebView,didFail nav:WKNavigation!,withError error:Error){failed(web,error)}
    func webView(_ web:WKWebView,didFailProvisionalNavigation nav:WKNavigation!,withError error:Error){failed(web,error)}
    func webViewWebContentProcessDidTerminate(_ web:WKWebView){if let n=id(web){errors[n]="network"}}
    typealias Reply=(Dict)->Void
    private func wait(_ n:Int,_ waitDOM:Bool,_ end:Date,_ reply:@escaping Reply){
        guard !closed,let web=pages[n] else{reply(["error":"closed"]);return}
        if let error=errors[n]{reply(["error":error]);return}
        if Date()>=end {web.stopLoading();reply(["error":"timeout"]);return}
        let retry={ [weak self] in
            DispatchQueue.main.asyncAfter(deadline:.now()+0.08){[weak self] in self?.wait(n,waitDOM,end,reply)}
        }
        if !committed.contains(n) || (!waitDOM && web.isLoading){retry();return}
        web.evaluateJavaScript("document.readyState",in:nil,in:.defaultClient){[weak self] result in
            guard let self,!self.closed else{return}
            if case .success(let value)=result, let state=value as? String,
               state=="complete" || (waitDOM && state=="interactive") {
                reply(["result":(200..<400).contains(self.statuses[n] ?? 200)])
            } else {retry()}
        }
    }
    func handle(_ req:Dict,reply:@escaping Reply){
        let cmd=req.s("wk")
        if cancelled {reply(["error":"closed"]);return}
        if cmd=="pages" {reply(["result":pages.keys.sorted()]);return}
        if cmd=="new" {
            guard pages.count<24 else{reply(["error":"invalid"]);return}
            _=add();reply(["result":serial]);return
        }
        guard let n=req["page"] as? Int,let web=pages[n] else{reply(["error":"closed"]);return}
        switch cmd {
        case "close":
            remove(n)
            if let previous=pages.keys.max(){focus(previous)}
            reply(["result":true])
        case "focus":focus(n);reply(["result":true])
        case "url":
            // Exclude fragments and authentication query strings from the worker.
            var url=web.url.flatMap{URLComponents(url:$0,resolvingAgainstBaseURL:false)}
            url?.fragment=nil
            if service != .room {url?.query=nil}
            reply(["result":url?.string ?? "about:blank"])
        case "goto","fixture":
            errors[n]=nil;statuses[n]=nil;committed.remove(n)
            if diagnostic && cmd=="fixture" {
                web.loadHTMLString(req.s("html"),baseURL:nil)
            } else {
                guard !diagnostic,cmd=="goto",let url=URL(string:req.s("url")),service.permits(url,automation:true)
                else{reply(["error":"blocked"]);return}
                if service == .sheet {currentSheet=url.path}
                web.load(URLRequest(url:url,cachePolicy:.reloadIgnoringLocalCacheData,timeoutInterval:45))
            }
            let ms=min(45000,max(1000,req["timeout"] as? Int ?? 10000))
            wait(n,req.s("wait")=="domcontentloaded",Date().addingTimeInterval(Double(ms)/1000),reply)
        case "dom","sheet":
            if let error=errors[n]{reply(["error":error]);return}
            guard (cmd=="sheet") == (service == .sheet),let script=cmd=="sheet" ? Self.sheet:Self.controls
            else{reply(["error":"invalid"]);return}
            var args=req.mapAt("data")
            let transform=args.removeValue(forKey:"expression") as? String ?? "null"
            guard diagnostic || (web.url.map{service.permits($0,automation:true) && permitted($0)} ?? false)
            else{reply(["error":"login"]);return}
            guard transform=="null" || service == .room else{reply(["error":"invalid"]);return}
            let body="if (location.origin !== expectedOrigin) return {invalid:true}; return ("+script+")(payload,"+transform+");"
            let origin=diagnostic ? "null":(web.url?.scheme ?? "")+"://"+(web.url?.host ?? "")
            web.callAsyncJavaScript(body,arguments:["payload":args,"expectedOrigin":origin],in:nil,in:.defaultClient){result in
                if case .success(let value)=result, let data=value as? Dict {reply(["result":data])}
                else{reply(["error":"dom"])}
            }
        default:reply(["error":"invalid"])
        }
    }
}

// Worker calls block only its own queue. The main run loop remains available
// for WebKit callbacks, including scheduled checks with no visible window.
final class WebBridge {
    private var session:WebSession?
    private let login:String
    private let diagnostic:Bool
    init(_ job:Dict) {
        let op=job.s("operation")
        login=op=="room_login" ? "room":(op=="video_login" ? (job.s("videoProvider")=="pku" ? "pku":"sjtu"):"")
        diagnostic=op=="auto_selftest" && job.flag("browsers")
    }
    private func route(_ req:Dict,_ reply:@escaping WebSession.Reply){
        switch req.s("wk") {
        case "begin":
            guard session==nil,let service=WebService(rawValue:req.s("service")),
                  !req.flag("visible") || service.rawValue==login else{reply(["error":"blocked"]);return}
            WebSession.prepare(service){ [weak self] ok in
                guard ok,let self else{reply(["error":"blocked"]);return}
                self.session=WebSession(service:service,visible:req.flag("visible"),diagnostic:self.diagnostic)
                reply(["result":true])
            }
        case "end":finish();reply(["result":true])
        default:
            guard let session else{reply(["error":"closed"]);return}
            session.handle(req,reply:reply)
        }
    }
    private func finish(){session?.finish();session=nil}
    func cleanup(){
        if Thread.isMainThread {finish()} else {DispatchQueue.main.sync{self.finish()}}
    }
    func request(_ packet:Dict)->Dict{
        guard !Thread.isMainThread else {return ["error":"invalid"]}
        let ready=DispatchSemaphore(value:0)
        var response=Dict()
        DispatchQueue.main.async {
            self.route(packet){reply in response=reply;ready.signal()}
        }
        guard ready.wait(timeout:.now()+55) == .success else{return ["error":"timeout"]}
        return response
    }
}
