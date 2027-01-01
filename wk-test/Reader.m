// Standalone, single-sheet WKWebView probe. All data travels via private pipes.
// Accept only a sheet URL, a tab selection or an A1-style address.
#import <Cocoa/Cocoa.h>
#import <WebKit/WebKit.h>
#include <stdio.h>
#include <string.h>
#include <stdlib.h>

static void respond(NSDictionary *object) {
    NSData *json = [NSJSONSerialization dataWithJSONObject:object options:0 error:nil];
    if (json) fwrite(json.bytes, 1, json.length, stdout);
    else fputs("{\"error\":\"invalid-response\"}", stdout);
    fputc('\n', stdout);
    fflush(stdout);
}
static BOOL trusted(NSURL *u, NSString *path) {
    return [u.scheme.lowercaseString isEqual:@"https"] &&
        [u.host.lowercaseString isEqual:@"docs.qq.com"] && !u.user && !u.password && !u.port &&
        [u.path isEqualToString:path];
}

@interface Reader : NSObject <WKNavigationDelegate>
@property(nonatomic,strong) WKWebView *web;
@property(nonatomic,strong) NSWindow *window;
@property(nonatomic,copy) NSString *path;
@property(nonatomic,copy) NSString *js;
@property(nonatomic,copy) NSString *problem;
@property(nonatomic,assign) BOOL committed;
@end

@implementation Reader
- (void)webView:(WKWebView *)view decidePolicyForNavigationAction:(WKNavigationAction *)action decisionHandler:(void (^)(WKNavigationActionPolicy))answer {
    if (!action.targetFrame) { answer(WKNavigationActionPolicyCancel); return; }
    if (action.targetFrame.mainFrame && !trusted(action.request.URL,self.path)) {
        self.problem = @"unexpected-navigation";
        answer(WKNavigationActionPolicyCancel); return;
    }
    answer(WKNavigationActionPolicyAllow);
}
- (void)webView:(WKWebView *)view decidePolicyForNavigationResponse:(WKNavigationResponse *)response decisionHandler:(void (^)(WKNavigationResponsePolicy))answer {
    if (response.forMainFrame) {
        NSHTTPURLResponse *http = (NSHTTPURLResponse *)response.response;
        if (!trusted(http.URL,self.path) || ![http isKindOfClass:NSHTTPURLResponse.class] || http.statusCode < 200 || http.statusCode >= 400) {
            self.problem=@"sheet-http";
            answer(WKNavigationResponsePolicyCancel); return;
        }
    }
    answer(WKNavigationResponsePolicyAllow);
}
- (void)webView:(WKWebView *)view didCommitNavigation:(WKNavigation *)navigation { self.committed=YES; }
- (void)webView:(WKWebView *)view didFailProvisionalNavigation:(WKNavigation *)navigation withError:(NSError *)error {
    if (error.code != NSURLErrorCancelled && !self.problem) self.problem=@"navigation-failed";
}
- (void)webView:(WKWebView *)view didFailNavigation:(WKNavigation *)navigation withError:(NSError *)error {
    if (error.code != NSURLErrorCancelled && !self.problem) self.problem=@"load-failed";
}
- (void)webViewWebContentProcessDidTerminate:(WKWebView *)view { self.problem=@"content-terminated"; }
- (void)handle:(NSDictionary *)request {
    NSString *op=request[@"op"], *arg=request[@"arg"];
    if (![op isKindOfClass:NSString.class] || ![arg isKindOfClass:NSString.class]) {
        respond(@{@"error":@"bad-request"}); return;
    }
    if (self.problem) { respond(@{@"error":self.problem}); return; }
    if ([op isEqual:@"open"] && !self.web) {
        NSURL *url=[NSURL URLWithString:arg];
        if (!trusted(url,url.path) || [url.path rangeOfString:@"^/sheet/[A-Za-z0-9_-]{1,160}$" options:NSRegularExpressionSearch].location==NSNotFound || url.query || url.fragment) {
            respond(@{@"error":@"invalid-source"}); return;
        }
        self.path=url.path;
        WKWebViewConfiguration *cfg=[WKWebViewConfiguration new];
        cfg.websiteDataStore=WKWebsiteDataStore.nonPersistentDataStore;
        cfg.preferences.javaScriptCanOpenWindowsAutomatically=NO;
        cfg.preferences.inactiveSchedulingPolicy=WKInactiveSchedulingPolicyNone;
        NSRect bounds=NSMakeRect(0,0,1280,800);
        self.window=[[NSWindow alloc] initWithContentRect:bounds styleMask:NSWindowStyleMaskBorderless backing:NSBackingStoreBuffered defer:NO];
        self.window.ignoresMouseEvents=YES;
        self.window.excludedFromWindowsMenu=YES;
        self.window.alphaValue=0.0;
        self.window.releasedWhenClosed=NO;
        self.web=[[WKWebView alloc] initWithFrame:bounds configuration:cfg];
        self.web.navigationDelegate=self;
        self.window.contentView=self.web;
        [self.window orderBack:nil];
        [self.web loadRequest:[NSURLRequest requestWithURL:url cachePolicy:NSURLRequestReloadIgnoringLocalCacheData timeoutInterval:40.0]];
        respond(@{@"ok":@YES}); return;
    }
    if (!self.web || ![@[@"probe",@"select",@"enter",@"read"] containsObject:op]) {
        respond(@{@"error":@"bad-operation"}); return;
    }
    if (!self.committed || !trusted(self.web.URL,self.path)) {
        respond([op isEqual:@"probe"]?@{@"pending":@YES}:@{@"error":@"sheet-changed"}); return;
    }
    if (([op isEqual:@"select"] || [op isEqual:@"probe"]) && ![@[@"汇报名单",@"文献汇报列表"] containsObject:arg]) {
        respond(@{@"error":@"invalid-tab"}); return;
    }
    NSString *code=[NSString stringWithFormat:@"return (%@)({op:action,arg:value});",self.js];
    [self.web callAsyncJavaScript:code arguments:@{@"action":op,@"value":arg} inFrame:nil inContentWorld:WKContentWorld.defaultClientWorld completionHandler:^(id result,NSError *error){
        if (self.problem || !trusted(self.web.URL,self.path)) respond(@{@"error":self.problem ?: @"sheet-changed"});
        else if (error || ![result isKindOfClass:NSDictionary.class]) respond(@{@"error":@"web-script"});
        else respond(result);
    }];
}
@end
int main(int argc, const char **argv) {
    @autoreleasepool {
        if (argc!=2) return 2;
        [NSApplication sharedApplication];
        [NSApp setActivationPolicy:NSApplicationActivationPolicyAccessory];
        Reader *reader=[Reader new];
        reader.js=[NSString stringWithContentsOfFile:[NSString stringWithUTF8String:argv[1]] encoding:NSUTF8StringEncoding error:nil];
        if (!reader.js.length) return 3;
        dispatch_async(dispatch_get_global_queue(QOS_CLASS_USER_INITIATED,0), ^{
            char data[4096];
            while (fgets(data,sizeof data,stdin)) {
                @autoreleasepool {
                    NSData *bytes=[NSData dataWithBytes:data length:strlen(data)];
                    id obj=[NSJSONSerialization JSONObjectWithData:bytes options:0 error:nil];
                    if (![obj isKindOfClass:NSDictionary.class]) break;
                    dispatch_async(dispatch_get_main_queue(), ^{ [reader handle:obj]; });
                }
            }
            dispatch_async(dispatch_get_main_queue(), ^{ [reader.web stopLoading]; [NSApp terminate:nil]; });
        });
        [NSApp run];
    }
    return 0;
}
