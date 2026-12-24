// The Mac window. It starts the Python program next to it and shows its page.
import Cocoa
import WebKit

// The page covers the title bar, so this strip on top of it moves the window.
final class Handle: NSView {
    override func mouseDown(with event: NSEvent) {
        if event.clickCount == 2 { window?.performZoom(nil) } else { window?.performDrag(with: event) }
    }
}

final class App: NSObject, NSApplicationDelegate, NSWindowDelegate, WKNavigationDelegate, WKUIDelegate, WKScriptMessageHandler {
    let program = Process()
    let labels = FileManager.default.temporaryDirectory.appendingPathComponent("order-to-label-\(UUID().uuidString)")
    var window: NSWindow!
    var web: WKWebView!
    var home = ""  // http://127.0.0.1:8765
    var started = false

    func applicationDidFinishLaunching(_ note: Notification) {
        let settings = WKWebViewConfiguration()
        settings.userContentController.add(self, name: "pdf")
        settings.userContentController.addUserScript(WKUserScript(
            source: "document.documentElement.classList.add('window')", injectionTime: .atDocumentStart, forMainFrameOnly: true))
        web = WKWebView(frame: .zero, configuration: settings)
        web.navigationDelegate = self
        web.uiDelegate = self
        web.underPageBackgroundColor = .windowBackgroundColor

        window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 1320, height: 840),
                          styleMask: [.titled, .closable, .miniaturizable, .resizable, .fullSizeContentView], backing: .buffered, defer: false)
        window.title = "order-to-label"
        window.titleVisibility = .hidden
        window.titlebarAppearsTransparent = true
        window.isReleasedWhenClosed = false
        window.minSize = NSSize(width: 900, height: 640)
        let page = NSView(frame: window.contentLayoutRect), handle = Handle(frame: NSRect(x: 0, y: page.bounds.height - 34, width: page.bounds.width, height: 34))
        web.frame = page.bounds
        web.autoresizingMask = [.width, .height]
        handle.autoresizingMask = [.width, .minYMargin]
        page.addSubview(web)
        page.addSubview(handle)
        window.contentView = page
        window.delegate = self
        window.center()
        window.setFrameAutosaveName("main")
        // Labels hold customer data. If the last window crashed, its copies are still here.
        let files = FileManager.default, old = (try? files.contentsOfDirectory(at: files.temporaryDirectory, includingPropertiesForKeys: nil)) ?? []
        for folder in old where folder.lastPathComponent.hasPrefix("order-to-label-") && UUID(uuidString: String(folder.lastPathComponent.dropFirst(15))) != nil { try? files.removeItem(at: folder) }
        window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
        start()
    }

    func start() {
        let output = Pipe(), errors = Pipe()
        program.executableURL = Bundle.main.executableURL!.deletingLastPathComponent().appendingPathComponent("program")
        program.arguments = ["--window"]
        program.standardOutput = output
        program.standardError = errors
        // The first line is the address of the page. Later lines come from Shopify's tool.
        output.fileHandleForReading.readabilityHandler = { pipe in
            let text = String(decoding: pipe.availableData, as: UTF8.self)
            guard let line = text.split(separator: "\n").first(where: { $0.hasPrefix("http://127.0.0.1:") }), let link = URL(string: String(line)) else { return }
            DispatchQueue.main.async {
                if self.started { return }
                self.started = true
                self.home = "http://127.0.0.1:\(link.port ?? 0)"
                self.web.load(URLRequest(url: link))
            }
        }
        var problem = ""
        errors.fileHandleForReading.readabilityHandler = { pipe in
            let text = String(decoding: pipe.availableData, as: UTF8.self)
            DispatchQueue.main.async { problem = String((problem + text).suffix(400)) }
        }
        program.terminationHandler = { ended in
            DispatchQueue.main.asyncAfter(deadline: .now() + 0.3) {
                if self.closing { return NSApp.reply(toApplicationShouldTerminate: true) }
                if ended.terminationStatus == 3 { return }  // another copy was open, and the window shows that one
                if !self.started { self.alert(problem.isEmpty ? "No se ha podido abrir order-to-label." : problem) }
                NSApp.terminate(nil)
            }
        }
        do { try program.run() } catch { alert(error.localizedDescription); NSApp.terminate(nil) }
    }

    var closing = false

    func alert(_ text: String) {
        let box = NSAlert()
        box.messageText = "order-to-label"
        box.informativeText = text
        box.runModal()
    }

    func windowShouldClose(_ sender: NSWindow) -> Bool { NSApp.terminate(nil); return false }

    // Ctrl+C to the program: it finishes a shipment in progress and then ends.
    func applicationShouldTerminate(_ sender: NSApplication) -> NSApplication.TerminateReply {
        if !program.isRunning { return .terminateNow }
        if !closing { closing = true; window.orderOut(nil); program.interrupt() }
        return .terminateLater
    }

    func applicationWillTerminate(_ note: Notification) { try? FileManager.default.removeItem(at: labels) }

    // A label arrives here and opens in Preview, where it can be printed.
    func userContentController(_ controller: WKUserContentController, didReceive message: WKScriptMessage) {
        guard message.frameInfo.isMainFrame, "\(message.frameInfo.securityOrigin.protocol)://\(message.frameInfo.securityOrigin.host):\(message.frameInfo.securityOrigin.port)" == home,
              let text = message.body as? String, let pdf = Data(base64Encoded: text), pdf.starts(with: Data("%PDF".utf8)) else { return }
        do {
            try FileManager.default.createDirectory(at: labels, withIntermediateDirectories: true, attributes: [.posixPermissions: 0o700])
            let file = labels.appendingPathComponent("label-\(Int(Date().timeIntervalSince1970 * 1000)).pdf")
            try pdf.write(to: file, options: .atomic)
            NSWorkspace.shared.open(file)
        } catch { alert(error.localizedDescription) }
    }

    // Only our own page lives in this window. Links to Shopify or Correos open in the browser.
    func webView(_ view: WKWebView, decidePolicyFor action: WKNavigationAction, decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        guard let link = action.request.url else { return decisionHandler(.cancel) }
        if action.targetFrame != nil && link.absoluteString.hasPrefix(home + "/") { return decisionHandler(.allow) }
        if link.scheme == "https" && action.navigationType == .linkActivated { NSWorkspace.shared.open(link) }
        decisionHandler(.cancel)
    }

    func webViewWebContentProcessDidTerminate(_ view: WKWebView) { view.reload() }
}

let app = NSApplication.shared
let delegate = App()
app.delegate = delegate
app.setActivationPolicy(.regular)

// Without an Edit menu, Command+C and Command+V do nothing in the page.
func menu(_ title: String, _ items: [(String, Selector?, String)]) -> NSMenuItem {
    let holder = NSMenuItem(), list = NSMenu(title: title)
    for (name, action, key) in items { list.addItem(name == "-" ? .separator() : NSMenuItem(title: name, action: action, keyEquivalent: key)) }
    holder.submenu = list
    return holder
}
let bar = NSMenu()
bar.addItem(menu("order-to-label", [("Ocultar order-to-label", #selector(NSApplication.hide(_:)), "h"), ("-", nil, ""), ("Salir de order-to-label", #selector(NSApplication.terminate(_:)), "q")]))
bar.addItem(menu("Edición", [("Deshacer", Selector(("undo:")), "z"), ("Rehacer", Selector(("redo:")), "Z"), ("-", nil, ""), ("Cortar", #selector(NSText.cut(_:)), "x"), ("Copiar", #selector(NSText.copy(_:)), "c"), ("Pegar", #selector(NSText.paste(_:)), "v"), ("Seleccionar todo", #selector(NSText.selectAll(_:)), "a")]))
bar.addItem(menu("Ventana", [("Minimizar", #selector(NSWindow.performMiniaturize(_:)), "m"), ("Cerrar", #selector(NSWindow.performClose(_:)), "w"), ("Pantalla completa", #selector(NSWindow.toggleFullScreen(_:)), "f")]))
app.mainMenu = bar
app.run()
