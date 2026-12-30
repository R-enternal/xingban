import AppKit

private func readProductName(in root: URL) -> String? {
    let file = root.appendingPathComponent("product-name.txt")
    guard var text = try? String(contentsOf: file, encoding: .utf8) else { return nil }
    if text.unicodeScalars.first?.value == 0xFEFF { text.removeFirst() }
    let name = text.trimmingCharacters(in: .whitespacesAndNewlines)
    guard (1...60).contains(name.unicodeScalars.count), name.unicodeScalars.allSatisfy({ scalar in
        if scalar.value == 0x20 { return true }
        switch scalar.properties.generalCategory {
        case .control, .format, .surrogate, .privateUse, .unassigned,
             .spaceSeparator, .lineSeparator, .paragraphSeparator:
            return false
        default:
            return true
        }
    }) else { return nil }
    return name
}

final class Launcher: NSObject, NSApplicationDelegate {
    private let root: URL
    private let configuredName: String?
    private let page = URL(string: "http://127.0.0.1:8000/")!
    private let status = NSTextField(wrappingLabelWithString: "")
    private let action = NSButton(title: "打开网页", target: nil, action: nil)
    private let spinner = NSProgressIndicator()
    private let window = NSWindow(
        contentRect: NSRect(x: 0, y: 0, width: 370, height: 154),
        styleMask: [.titled, .closable, .miniaturizable], backing: .buffered, defer: false
    )
    private var process: Process?
    private var ready = false
    private var quitting = false
    private var failure: String?

    init(root: URL, configuredName: String?) {
        self.root = root
        self.configuredName = configuredName
    }

    func applicationDidFinishLaunching(_ notification: Notification) {
        let name = configuredName ?? "本机对话"
        let menu = NSMenu()
        let appItem = NSMenuItem()
        appItem.title = name
        let appMenu = NSMenu(title: name)
        appMenu.addItem(withTitle: "退出\(name)", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")
        appItem.submenu = appMenu
        menu.addItem(appItem)
        NSApp.mainMenu = menu

        let title = NSTextField(labelWithString: name)
        title.font = .systemFont(ofSize: 22, weight: .semibold)
        title.lineBreakMode = .byTruncatingTail
        title.setContentCompressionResistancePriority(.defaultLow, for: .horizontal)
        status.textColor = .secondaryLabelColor
        spinner.style = .spinning
        spinner.controlSize = .small
        spinner.isDisplayedWhenStopped = false
        action.bezelStyle = .rounded
        action.target = self
        action.action = #selector(openOrRetry)

        let controls = NSStackView(views: [action, spinner])
        controls.spacing = 10
        let content = NSStackView(views: [title, status, controls])
        content.orientation = .vertical
        content.alignment = .leading
        content.spacing = 10
        content.translatesAutoresizingMaskIntoConstraints = false
        guard let container = window.contentView else { return }
        container.addSubview(content)
        NSLayoutConstraint.activate([
            content.leadingAnchor.constraint(equalTo: container.leadingAnchor, constant: 24),
            content.trailingAnchor.constraint(equalTo: container.trailingAnchor, constant: -24),
            content.centerYAnchor.constraint(equalTo: container.centerYAnchor),
            title.widthAnchor.constraint(lessThanOrEqualTo: content.widthAnchor),
            status.widthAnchor.constraint(equalTo: content.widthAnchor),
        ])
        window.title = "\(name)启动器"
        window.isReleasedWhenClosed = false
        window.center()
        window.makeKeyAndOrderFront(nil)
        start()
    }

    private func start() {
        let entry = root.appendingPathComponent("launcher/serve.py")
        let files = FileManager.default
        guard ["backend/main.py", "requirements.txt", "launcher/serve.py"].allSatisfy({
            files.fileExists(atPath: root.appendingPathComponent($0).path)
        }) else {
            let bundleName = Bundle.main.bundleURL.lastPathComponent
            showError("请将「\(bundleName)」放在原项目文件夹中，再重试。")
            return
        }
        guard configuredName != nil else {
            showError("请检查项目根目录的 product-name.txt。请用 UTF-8 保存一行 1–60 个可见字符，再重新打开启动器。",
                      canRetry: false)
            return
        }

        let directories = [
            root.appendingPathComponent(".venv/bin").path,
            "/opt/homebrew/bin", "/usr/local/bin",
            "/Library/Frameworks/Python.framework/Versions/Current/bin",
            "/Library/Developer/CommandLineTools/usr/bin",
            "/Applications/Xcode.app/Contents/Developer/usr/bin",
        ]
        guard let python = directories.map({ URL(fileURLWithPath: $0).appendingPathComponent("python3") })
            .first(where: { files.isExecutableFile(atPath: $0.path) }) else {
            showError("请先安装 Python 3.9 或更新版本，然后重试。")
            return
        }

        status.stringValue = "正在启动本机服务…"
        action.isEnabled = false
        spinner.startAnimation(nil)
        failure = nil

        let server = Process()
        let output = Pipe()
        server.executableURL = python
        server.currentDirectoryURL = root
        server.arguments = ["-E", "-u", "-B", entry.path, root.path]
        server.standardInput = FileHandle.nullDevice
        server.standardOutput = output
        do {
            try server.run()
        } catch {
            showError("无法运行 Python，请检查项目中的 Python 环境后重试。")
            return
        }
        process = server

        DispatchQueue.global(qos: .userInitiated).async {
            let handle = output.fileHandleForReading
            var pending = Data()
            while true {
                let data = handle.availableData
                if data.isEmpty { break }
                pending.append(data)
                while let end = pending.firstIndex(of: 10) {
                    let message = String(decoding: pending[..<end], as: UTF8.self)
                    pending.removeSubrange(...end)
                    DispatchQueue.main.async { self.receive(message) }
                }
            }
            server.waitUntilExit()
            DispatchQueue.main.async { self.serverExited() }
        }
    }

    private func receive(_ message: String) {
        guard !quitting else { return }
        switch message {
        case "SETUP":
            status.stringValue = "首次运行，正在准备 Python 依赖…"
        case "STARTING":
            status.stringValue = "正在启动本机服务…"
        case "READY":
            ready = true
            spinner.stopAnimation(nil)
            action.title = "打开网页"
            action.isEnabled = true
            openOrRetry()
        case "PORT_BUSY":
            failure = "本机端口 8000 已被占用。关闭正在使用它的程序后可重试。"
        case "SETUP_FAILED":
            failure = "准备 Python 依赖失败，请检查网络和项目文件夹权限后重试。"
        case "PYTHON_TOO_OLD":
            failure = "请使用 Python 3.9 或更新版本，然后重试。"
        default:
            break
        }
    }

    private func serverExited() {
        process = nil
        if quitting {
            NSApp.reply(toApplicationShouldTerminate: true)
            return
        }
        let message = ready ? "本机服务已停止，可以重新启动。"
            : "\(configuredName ?? "本机服务")启动失败，请检查项目配置和数据文件夹后重试。"
        ready = false
        showError(failure ?? message)
    }

    private func showError(_ message: String, canRetry: Bool = true) {
        status.stringValue = message
        spinner.stopAnimation(nil)
        action.title = "重试"
        action.isEnabled = canRetry
    }

    @objc private func openOrRetry() {
        if ready {
            status.stringValue = NSWorkspace.shared.open(page) ? "本机服务正在运行。"
                : "无法打开默认浏览器，请重试。"
        } else if process == nil {
            start()
        }
    }

    func applicationShouldHandleReopen(_ sender: NSApplication, hasVisibleWindows: Bool) -> Bool {
        window.makeKeyAndOrderFront(nil)
        return false
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool {
        true
    }

    func applicationShouldTerminate(_ sender: NSApplication) -> NSApplication.TerminateReply {
        guard let process, process.isRunning else { return .terminateNow }
        quitting = true
        status.stringValue = "正在停止本机服务…"
        action.isEnabled = false
        process.terminate()
        DispatchQueue.main.asyncAfter(deadline: .now() + 5) {
            if process.isRunning { kill(process.processIdentifier, SIGKILL) }
        }
        return .terminateLater
    }
}

let root = Bundle.main.bundleURL.deletingLastPathComponent()
let configuredName = readProductName(in: root)
if let configuredName = configuredName {
    ProcessInfo.processInfo.processName = configuredName
}
let application = NSApplication.shared
let launcher = Launcher(root: root, configuredName: configuredName)
application.setActivationPolicy(.regular)
application.delegate = launcher
application.run()
