import AppKit
import WebKit

struct Target: Codable {
    let room: String, day: String, topic: String
    var valid: Bool {
        let f = DateFormatter()
        f.locale = Locale(identifier:"en_US_POSIX")
        f.timeZone = TimeZone(identifier:"Asia/Shanghai")
        f.dateFormat = "yyyy-MM-dd"
        f.isLenient = false
        guard let date = f.date(from:day), f.string(from:date)==day else {return false}
        return room.range(of:"^[0-9]{3,5}[A-Z]?(-[0-9A-Z]{1,3})?$",options:.regularExpression) != nil &&
            !topic.trimmingCharacters(in:.whitespacesAndNewlines).isEmpty && topic.count <= 80
    }
}
let quietResults = ["MATCH","PENDING","BUSY","NOT_SEEN","AMBIGUOUS"]
let anonymous = Target(room:"1000",day:"2030-01-01",topic:"Probe")
#if FIXTURE
let origin = "http://127.0.0.1:18726/"
let profileID = UUID(uuidString:"0a1ad49d-1d18-447a-a8bd-8eaafd51dae0")!
#else
let origin = "http://222.29.101.3/"
let profileID = UUID(uuidString:"db38e498-4bdd-4eb4-9bc1-54c31873acf8")!
#endif
let roomStatus = origin + "?co=res&ac=status"
func sameSite(_ url:URL?) -> Bool {
    guard let u=url, let home=URL(string:origin), u.host == home.host, u.port==home.port,
        u.user==nil,u.password==nil,["http","https"].contains(u.scheme ?? "") else {return false}
    return true
}
func pause(_ milliseconds: UInt64) async {try? await Task.sleep(nanoseconds:milliseconds*1_000_000)}
@MainActor final class RoomReader: NSObject, WKNavigationDelegate {
    let store: WKWebsiteDataStore
    let target: Target
    let js: String
    var rule: WKContentRuleList?
    var view: WKWebView?
    var window: NSWindow?
    var state = "WAIT"
    var ready = false
    var activeLogin = false
    var lastRID = ""
    var started = false
    init(_ t:Target, isolated:Bool) {
        target=t
        store = isolated ? .nonPersistent() : WKWebsiteDataStore(forIdentifier:profileID)
        js = (try? String(contentsOf:Bundle.main.url(forResource:"Calendar",withExtension:"js")!, encoding:.utf8)) ?? ""
        super.init()
    }
    func prepare() async -> Bool {
        guard !js.isEmpty else{return false}
        let host=origin.dropFirst(7).replacingOccurrences(of:".",with:"\\.")
        var block: [[String:Any]] = [
            ["trigger":["url-filter":".*"],"action":["type":"block"]],
            ["trigger":["url-filter":"^https?://"+host],"action":["type":"ignore-previous-rules"]],
        ]
        for verb in ["save","cancel","delete","apply","create","update","reserve","book","add","submit"] {
            block.append(["trigger":["url-filter":"[?&]ac="+verb],"action":["type":"block"]])
        }
        guard let raw=try? JSONSerialization.data(withJSONObject:block),let json=String(data:raw,encoding:.utf8) else{return false}
        rule = await withCheckedContinuation { cont in
            WKContentRuleListStore.default().compileContentRuleList(forIdentifier:"isolated-rooms-v1",encodedContentRuleList:json){list,_ in cont.resume(returning:list)}
        }
        return rule != nil
    }
    func fresh() {
        discard()
        let c=WKWebViewConfiguration()
        c.websiteDataStore=store
        c.preferences.inactiveSchedulingPolicy = .none
        c.preferences.javaScriptCanOpenWindowsAutomatically=false
        c.userContentController.add(rule!)
        let guardJS = """
        (() => {
          const signIn = () => [...document.querySelectorAll('input[type=password]')].some(e=>e.getClientRects().length);
          document.addEventListener('submit',e=>{
            if (!(signIn() && e.target.querySelector('input[type=password]')) && !e.target.querySelector('#inputDatetoSearch')) {
              e.preventDefault(); e.stopImmediatePropagation();
            }
          }, true);
          document.addEventListener('click',e=>{
            if (e.target.closest('#smtBtn,#ckb_agree,.event-box,.cal-day-box,.res-box,#inputTitle') ||
                (!signIn() && e.isTrusted && !e.target.closest('#btnSearch'))) {
              e.preventDefault(); e.stopImmediatePropagation();
            }
          },true);
        })()
        """
        c.userContentController.addUserScript(WKUserScript(source:guardJS,injectionTime:.atDocumentStart,forMainFrameOnly:false))
        let w=WKWebView(frame:NSRect(x:0,y:0,width:1190,height:780),configuration:c)
        w.navigationDelegate=self
        w.allowsBackForwardNavigationGestures=false
        view=w
    }
    func discard() {
        activeLogin=false
        window?.orderOut(nil)
        view?.navigationDelegate=nil
        view?.stopLoading()
        view?.removeFromSuperview()
        window?.close()
        window=nil; view=nil; ready=false; started=false; state="WAIT"; lastRID=""
    }
    func webView(_ webView: WKWebView, decidePolicyFor action: WKNavigationAction, decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        let req=action.request
        let u=req.url
        guard action.targetFrame != nil, sameSite(u), let url=u else {
            if action.targetFrame?.isMainFrame == true {state="REDIRECT"}
            decisionHandler(.cancel); return
        }
        let q=URLComponents(url:url,resolvingAgainstBaseURL:false)?.queryItems ?? []
        let acts=q.filter{$0.name.lowercased()=="ac"}.map{($0.value ?? "").lowercased()}
        let ops=q.filter{$0.name.lowercased()=="co"}.map{($0.value ?? "").lowercased()}
        let method=req.httpMethod ?? ""
        let allowed = (method=="GET" || (method=="POST" && activeLogin && !ops.contains("res"))) &&
            !acts.contains(where:{["save","cancel","delete","apply","create","update","reserve","book","add","submit","logout"].contains($0)}) &&
            (!ops.contains("res") || acts==["status"] || acts==["view"])
        if !allowed && action.targetFrame?.isMainFrame == true { state="BLOCKED" }
        decisionHandler(allowed ? .allow : .cancel)
    }
    func webView(_ sender: WKWebView, decidePolicyFor response: WKNavigationResponse, decisionHandler handler: @escaping (WKNavigationResponsePolicy)->Void) {
        if response.isForMainFrame {
            guard sameSite(response.response.url),let http=response.response as? HTTPURLResponse else {state="REDIRECT";handler(.cancel);return}
            if !(200...399).contains(http.statusCode) {state="HTTP"; handler(.cancel);return}
        }
        handler(.allow)
    }
    func webView(_ w: WKWebView,didStartProvisionalNavigation nav: WKNavigation!) {ready=false; started=true}
    func webView(_ w: WKWebView,didFinish nav: WKNavigation!) {if started {ready=true}}
    func failed(_ e:Error) {
        if (e as NSError).code != NSURLErrorCancelled && state=="WAIT" {state="NETWORK"}
    }
    func webView(_ w: WKWebView,didFailProvisionalNavigation nav: WKNavigation!,withError error:Error){failed(error)}
    func webView(_ w: WKWebView,didFail nav: WKNavigation!,withError error:Error){failed(error)}
    func webViewWebContentProcessDidTerminate(_ w: WKWebView) {state="TERMINATED"}
    func go(_ url:String) {
        state="WAIT";ready=false;started=false
        guard let u=URL(string:url),sameSite(u) else {state="REDIRECT";return}
        view?.load(URLRequest(url:u,cachePolicy:.reloadIgnoringLocalCacheData,timeoutInterval:17))
    }
    func action(_ op:String) async -> String {
        if state != "WAIT" {return state}
        guard ready,let web=view,sameSite(web.url) else{return "WAIT"}
        let args=["op":op,"day":target.day,"room":target.room,"topic":target.topic,"rid":lastRID]
        let value: String = await withCheckedContinuation { continuation in
            web.callAsyncJavaScript("return ("+js+")({op,day,room,topic,rid});",arguments:args,in:nil,in:.defaultClient) { result in
                switch result {
                case .success(let output): continuation.resume(returning:output as? String ?? "SCRIPT")
                case .failure: continuation.resume(returning:"SCRIPT")
                }
            }
        }
        guard sameSite(web.url),state=="WAIT" else {return "REDIRECT"}
        return value=="SCRIPT" && !ready ? "WAIT" : value
    }
    func waitFor(_ op:String, _ seconds:Double=22) async -> String {
        let end=ProcessInfo.processInfo.systemUptime+seconds
        repeat {
            let result=await action(op)
            if result != "WAIT" {return result}
            await pause(220)
        } while ProcessInfo.processInfo.systemUptime<end
        return ready ? "LAYOUT" : "TIMEOUT"
    }
    func authorize() async -> String {
        fresh();go(roomStatus)
        var found=await waitFor("inspect")
        if found=="LAYOUT" {go(origin);found=await waitFor("inspect")}
        if found=="SIGNED" {return "STORED"}
        guard found=="LOGIN",let page=view else{return found}
        activeLogin=true
        let win=NSWindow(contentRect:NSRect(x:0,y:0,width:1060,height:690),styleMask:[.titled,.closable,.resizable],backing:.buffered,defer:false)
        window=win; win.isReleasedWhenClosed=false
        win.title="北大会议室  ·  "+origin+"  ·  请仅登录，识别成功后此窗口自动关闭"
        win.contentView=page
        win.center()
        NSApp.activate(ignoringOtherApps:true);win.makeKeyAndOrderFront(nil)
        let end=ProcessInfo.processInfo.systemUptime+600
        while ProcessInfo.processInfo.systemUptime<end {
            await pause(400)
            guard win.isVisible else{return "CLOSED"}
            let current=await action("inspect")
            if current=="SIGNED" {
                await pause(650)
                if await action("inspect")=="SIGNED" {return "NEW"}
            }
            if !["WAIT","SIGNED","LOGIN","SCRIPT"].contains(current) {return current}
        }
        return "TIMEOUT"
    }
    func verify() async -> String {
        fresh();defer { discard() }
        go(roomStatus)
        let selected=await waitFor("directory")
        guard selected.range(of:"^ID_[1-9][0-9]{0,8}$", options:.regularExpression) != nil else{return selected}
        lastRID=String(selected.dropFirst(3))
        go(origin+"?co=res&ac=view&resid="+lastRID)
        let query=await waitFor("search")
        guard query=="SEARCHED" else{return query}
        let end=ProcessInfo.processInfo.systemUptime+10
        var previous="", stable=0
        await pause(850)
        while ProcessInfo.processInfo.systemUptime<end {
            let current=await action("read")
            if quietResults.contains(current) {
                stable = previous==current ? stable+1 : 1
                if stable>=3 {return current}
            } else {
                stable=0
                if !["WAIT","AXIS","WEEK"].contains(current){return current}
            }
            previous=current
            await pause(400)
        }
        return ["AXIS","WEEK"].contains(previous) ? previous : "UNSTABLE"
    }
}
