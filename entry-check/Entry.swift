// Anonymous, ephemeral landing checks. No login, form filling, booking or account data.
import WebKit
import AppKit
@MainActor final class Landing: NSObject, WKNavigationDelegate {
    var stop=""
    var navigationOK=false
    let suffix:String
    init(_ suffix:String) {self.suffix=suffix;super.init()}
    func trusted(_ url:URL?)->Bool {
        guard let u=url,u.scheme=="https",let h=u.host,u.user==nil,u.password==nil else {return false}
        return h==suffix || h.hasSuffix("."+suffix)
    }
    func webView(_ webView:WKWebView,decidePolicyFor action:WKNavigationAction,decisionHandler answer:@escaping (WKNavigationActionPolicy)->Void) {
        if action.targetFrame == nil {answer(.cancel);return}
        if action.targetFrame?.isMainFrame==true && (!trusted(action.request.url) || action.request.httpMethod != "GET") {
            stop="REDIRECT_OR_FORM";answer(.cancel);return
        }
        answer(.allow)
    }
    func webView(_ w:WKWebView,decidePolicyFor response:WKNavigationResponse,decisionHandler answer:@escaping (WKNavigationResponsePolicy)->Void) {
        if response.isForMainFrame {
            guard trusted(response.response.url),let h=response.response as? HTTPURLResponse,(200...399).contains(h.statusCode) else {
                stop="HTTP";answer(.cancel);return
            }
            navigationOK=true
        }
        answer(.allow)
    }
    func webView(_ webView: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!, withError error: Error){
        if (error as NSError).code != NSURLErrorCancelled && stop.isEmpty {stop="UNREACHABLE"}
    }
    func check(_ location:String) async -> String {
        let config=WKWebViewConfiguration()
        config.websiteDataStore = .nonPersistent()
        config.preferences.inactiveSchedulingPolicy = .none
        config.preferences.javaScriptCanOpenWindowsAutomatically=false
        let web=WKWebView(frame:NSRect(x:0,y:0,width:1280,height:800),configuration:config)
        web.navigationDelegate=self
        defer {web.stopLoading();web.navigationDelegate=nil}
        web.load(URLRequest(url:URL(string:location)!,cachePolicy:.reloadIgnoringLocalCacheData,timeoutInterval:20))
        let js="""
        (() => {
            if(!document.body)return 'WAIT';
            const visible=e=>e && e.getClientRects().length && getComputedStyle(e).visibility!=='hidden';
            if([...document.querySelectorAll('input[type="password"]')].some(visible)) return 'PASSWORD_VIEW';
            if([...document.querySelectorAll('a,button,span,div')].some(e=>
                e.childElementCount<2 && visible(e) && /^(登录|统一身份认证|扫码登录|立即登录|SSO登录|Login|SignIn|jAccount登录)$/i.test(e.innerText.replace(/\\s/g,'')))) return 'LOGIN_VIEW';
            if(/验证码|请登录|扫码登录|统一身份认证|微信登录/.test(document.body.innerText)) return 'AUTH_TEXT';
            return document.readyState==='complete' && document.body.innerText.trim().length>0?'UNCONFIRMED_PAGE':'WAIT';
        })()
        """
        var last="WAIT"
        for _ in 0..<56 {
            try? await Task.sleep(nanoseconds:500_000_000)
            if !stop.isEmpty {return stop}
            if !navigationOK || !trusted(web.url) {continue}
            let value:String = await withCheckedContinuation { c in
                web.evaluateJavaScript(js) { obj,_ in c.resume(returning:obj as? String ?? "WAIT") }
            }
            if ["LOGIN_VIEW","PASSWORD_VIEW","AUTH_TEXT"].contains(value) {return value}
            last=value
        }
        return last=="WAIT" ? "TIMEOUT":"UNCONFIRMED_PAGE"
    }
}
@main @MainActor struct Run {
    static func main() {
        let app=NSApplication.shared
        app.setActivationPolicy(.prohibited)
        Task { @MainActor in
            for (name,url,domain) in [
              ("SJTU","https://meeting.sjtu.edu.cn/","sjtu.edu.cn"),
              ("PKU_PORTAL","https://portal.pku.edu.cn/","pku.edu.cn"),
              ("TENCENT_WEB","https://meeting.tencent.com/user-center/personal-information","meeting.tencent.com")
            ] {
                let landing = Landing(domain)
                let result = await landing.check(url)
                withExtendedLifetime(landing) {}
                print("ENTRY",name,result)
            }
            exit(0)
        }
        app.run()
    }
}
