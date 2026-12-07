import Cocoa
import WebKit

// usage: snap <file.html> <query> <width> <height> <out.png>
let args = CommandLine.arguments
let path = args[1]; let query = args[2]
let w = CGFloat(Double(args[3])!); let h = CGFloat(Double(args[4])!)
let out = args[5]

class Delegate: NSObject, WKNavigationDelegate {
    var web: WKWebView!
    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.6) {
            let cfg = WKSnapshotConfiguration()
            cfg.rect = CGRect(x: 0, y: 0, width: w, height: h)
            webView.takeSnapshot(with: cfg) { img, err in
                guard let img = img, let tiff = img.tiffRepresentation,
                      let rep = NSBitmapImageRep(data: tiff),
                      let png = rep.representation(using: .png, properties: [:]) else {
                    print("snapshot failed", err as Any); exit(1)
                }
                try! png.write(to: URL(fileURLWithPath: out))
                print("ok", out, rep.pixelsWide, rep.pixelsHigh)
                exit(0)
            }
        }
    }
}

let app = NSApplication.shared
app.setActivationPolicy(.prohibited)
let win = NSWindow(contentRect: NSRect(x: -10000, y: -10000, width: w, height: h), styleMask: [.borderless], backing: .buffered, defer: false)
if query.contains("dark") { win.appearance = NSAppearance(named: .darkAqua) } else { win.appearance = NSAppearance(named: .aqua) }
let web = WKWebView(frame: NSRect(x: 0, y: 0, width: w, height: h))
let d = Delegate(); d.web = web
web.navigationDelegate = d
win.contentView = web
win.orderBack(nil)
let fileURL = URL(fileURLWithPath: path)
var comps = URLComponents(url: fileURL, resolvingAgainstBaseURL: false)!
comps.query = query
web.loadFileURL(comps.url!, allowingReadAccessTo: fileURL.deletingLastPathComponent())
DispatchQueue.main.asyncAfter(deadline: .now() + 20) { print("timeout"); exit(2) }
app.run()
