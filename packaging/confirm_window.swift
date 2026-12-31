import AppKit
let target = URL(fileURLWithPath: CommandLine.arguments[1]).resolvingSymlinksInPath().path
let apps = NSRunningApplication.runningApplications(withBundleIdentifier: "org.ccnn.meeting.assistant")
guard let app = apps.first(where: { $0.bundleURL?.resolvingSymlinksInPath().path == target && $0.isFinishedLaunching }) else {exit(1)}
let windows = CGWindowListCopyWindowInfo([.optionOnScreenOnly, .excludeDesktopElements], kCGNullWindowID) as? [[String:Any]] ?? []
for w in windows where (w[kCGWindowOwnerPID as String] as? NSNumber)?.int32Value == app.processIdentifier {
    if let b = w[kCGWindowBounds as String] as? [String:Any], (b["Width"] as? Int ?? 0) > 800,
       (b["Height"] as? Int ?? 0) > 480 {
        print("Ciallo showed its main window after eject")
        _ = app.terminate()
        exit(0)
    }
}
exit(1)
