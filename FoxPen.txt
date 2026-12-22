import UIKit
import Network
import Darwin

// SwiftUI の WindowGroup 経由だと、環境によっては UIView が 0 サイズのまま
// 置かれて真っ黒になることがある。UIKit のウィンドウに直接置く。
@UIApplicationMain
final class AppDelegate: UIResponder, UIApplicationDelegate {
    var window: UIWindow?
    func application(_ application: UIApplication,
                     didFinishLaunchingWithOptions launchOptions: [UIApplication.LaunchOptionsKey: Any]?) -> Bool {
        let window = UIWindow(frame: UIScreen.main.bounds)
        let controller = UIViewController()
        let panel = Panel(frame: window.bounds)
        panel.autoresizingMask = [.flexibleWidth, .flexibleHeight]
        controller.view = panel
        window.rootViewController = controller
        window.makeKeyAndVisible()
        self.window = window
        return true
    }
}

final class Panel: UIView {
    private let video = UIImageView()
    private let status = UILabel()
    private let routeButton = UIButton(type: .system)
    private let routeLabel = UILabel()
    private var listener: NWListener?
    private var peer: NWConnection?
    private var lanEnabled = false
    /// 0 は iPad の傾きに任せる。1〜4 は 0/90/180/270 度の固定。
    private var rotationCode = 0
    private var lastSize = CGSize.zero
    private var pen: UITouch?
    private var last = CGPoint.zero
    private var buffer = Data()
    private var expected = 0
    override init(frame: CGRect) {
        super.init(frame: frame)
        backgroundColor = .black
        isMultipleTouchEnabled = true
        // 描画中に画面が暗くならないようにする（画面に出ている間だけ）。
        for name in [UIApplication.willResignActiveNotification,
                     UIApplication.didEnterBackgroundNotification] {
            NotificationCenter.default.addObserver(
                self, selector: #selector(pause), name: name, object: nil)
        }
        video.contentMode = .scaleAspectFit
        addSubview(video)
        status.textAlignment = .center
        status.textColor = .white
        status.font = .monospacedDigitSystemFont(ofSize: 26, weight: .medium)
        status.text = "FoxPen 0.5.1 • USB 待機中"
        addSubview(status)
        routeButton.addTarget(self, action: #selector(toggleLan), for: .touchUpInside)
        addSubview(routeButton)
        routeLabel.font = .monospacedDigitSystemFont(ofSize: 12, weight: .medium)
        routeLabel.textColor = .white
        routeLabel.textAlignment = .center
        routeLabel.backgroundColor = UIColor(white: 0, alpha: 0.55)
        routeLabel.layer.cornerRadius = 8
        routeLabel.clipsToBounds = true
        addSubview(routeLabel)
        startListener()
        updateRouteControls()
    }
    /// USB（usbmuxd 経由の 127.0.0.1）か、Wi-Fi（LAN 全体）かで待受を張り直す。
    private func startListener() {
        listener?.cancel()
        listener = nil
        do {
            let tcp = NWProtocolTCP.Options()
            tcp.noDelay = true
            let params = NWParameters(tls: nil, tcp: tcp)
            params.allowLocalEndpointReuse = true
            let server: NWListener
            if lanEnabled {
                server = try NWListener(using: params, on: 49321)
            } else {
                params.requiredLocalEndpoint = .hostPort(host: "127.0.0.1", port: 49321)
                server = try NWListener(using: params)
            }
            listener = server
            server.stateUpdateHandler = { [weak self] state in
                guard case .failed(let err) = state, let self = self else { return }
                self.status.text = err.localizedDescription
                // Wi-Fi で張れなかったときは USB に戻す（戻し先でまた失敗したら止める）。
                if self.lanEnabled {
                    self.lanEnabled = false
                    self.startListener()
                    self.updateRouteControls()
                }
            }
            server.newConnectionHandler = { [weak self] conn in self?.accept(conn) }
            server.start(queue: .main)
        } catch {
            status.text = error.localizedDescription
            lanEnabled = false
        }
    }
    @objc private func toggleLan() {
        guard peer == nil else { return }
        lanEnabled.toggle()
        startListener()
        updateRouteControls()
    }
    private func updateRouteControls() {
        var config = UIButton.Configuration.filled()
        config.title = lanEnabled ? "Wi-Fi ON" : "Wi-Fi OFF"
        config.baseBackgroundColor = lanEnabled
            ? UIColor(red: 1, green: 0.56, blue: 0.30, alpha: 0.95)
            : UIColor(white: 0, alpha: 0.55)
        config.cornerStyle = .medium
        config.contentInsets = NSDirectionalEdgeInsets(top: 6, leading: 10, bottom: 6, trailing: 10)
        routeButton.configuration = config
        if lanEnabled {
            routeLabel.text = (localIPv4() ?? "IP 不明") + ":49321"
            status.text = peer == nil ? "FoxPen • USB / Wi-Fi 待受中" : status.text
        } else {
            routeLabel.text = "USB（ケーブル）"
        }
        let busy = peer != nil
        routeButton.isHidden = busy
        routeLabel.isHidden = busy
    }
    /// LAN の IPv4 アドレス。Wi-Fi のときだけ使う。
    private func localIPv4() -> String? {
        var head: UnsafeMutablePointer<ifaddrs>?
        guard getifaddrs(&head) == 0, let first = head else { return nil }
        defer { freeifaddrs(head) }
        var found: String?
        var cursor: UnsafeMutablePointer<ifaddrs>? = first
        while let entry = cursor {
            let flags = Int32(entry.pointee.ifa_flags)
            if let address = entry.pointee.ifa_addr, address.pointee.sa_family == UInt8(AF_INET),
               flags & IFF_LOOPBACK == 0, flags & IFF_UP != 0 {
                var host = [CChar](repeating: 0, count: Int(NI_MAXHOST))
                if getnameinfo(address, socklen_t(address.pointee.sa_len), &host,
                               socklen_t(host.count), nil, 0, NI_NUMERICHOST) == 0 {
                    found = String(cString: host)
                }
            }
            cursor = entry.pointee.ifa_next
        }
        return found
    }
    required init?(coder: NSCoder) { fatalError() }
    deinit { NotificationCenter.default.removeObserver(self) }
    /// アプリが前面でなくなったら必ずペンを離す。押下が残ると線が引きっぱなしになる。
    @objc private func pause() { lift() }
    override func didMoveToWindow() {
        super.didMoveToWindow()
        UIApplication.shared.isIdleTimerDisabled = window != nil
    }
    override func layoutSubviews() {
        super.layoutSubviews()
        if bounds.size != lastSize {
            lift()
            lastSize = bounds.size
        }
        layoutVideo()
        status.frame = bounds
        let top = safeAreaInsets.top + 10
        let left = safeAreaInsets.left + 12
        routeButton.frame = CGRect(x: left, y: top, width: 96, height: 30)
        routeLabel.frame = CGRect(x: left, y: top + 36, width: 156, height: 22)
    }
    /// 向きに合わせて映像を置く。iPad が縦なら 90 度回して縦いっぱいに使う。
    private func layoutVideo() {
        // まず画面いっぱいに置く（画像が無いときもここで整えておく）。
        video.transform = .identity
        video.frame = bounds
        guard let image = video.image, image.size.width > 0, image.size.height > 0,
              bounds.width > 0, bounds.height > 0 else { return }
        let degrees = angleDegrees()
        if degrees == 0 { return }
        if degrees == 180 {
            video.transform = CGAffineTransform(rotationAngle: .pi)
            return
        }
        // 90/270 度: 縦横を入れ替えた箱に収め、中心で回す。
        let box = CGSize(width: bounds.height, height: bounds.width)
        let scale = min(box.width / image.size.width, box.height / image.size.height)
        guard scale.isFinite, scale > 0 else { return }
        let size = CGSize(width: image.size.width * scale, height: image.size.height * scale)
        video.bounds = CGRect(origin: .zero, size: size)
        video.center = CGPoint(x: bounds.midX, y: bounds.midY)
        video.transform = CGAffineTransform(rotationAngle: CGFloat(degrees) * .pi / 180)
    }
    private func angleDegrees() -> Int {
        switch rotationCode {
        case 1: return 0
        case 2: return 90
        case 3: return 180
        case 4: return 270
        default:
            guard let image = video.image else { return 0 }
            let screenPortrait = bounds.height > bounds.width
            let imagePortrait = image.size.height > image.size.width
            return screenPortrait == imagePortrait ? 0 : 90
        }
    }
    private func reset(_ c: NWConnection) {
        guard peer === c else { return }
        peer = nil
        c.cancel()
        pen = nil
        rotationCode = 0
        video.image = nil
        buffer.removeAll()
        expected = 0
        status.text = lanEnabled ? "FoxPen • USB / Wi-Fi 再接続待ち" : "FoxPen • USB 再接続待ち"
        updateRouteControls()
    }
    private func accept(_ c: NWConnection) {
        guard peer == nil else { c.cancel(); return }
        peer = c
        updateRouteControls()
        c.stateUpdateHandler = { [weak self, weak c] state in
            guard let self = self, let c = c, self.peer === c else { return }
            switch state {
            case .ready:
                let code = Int.random(in: 100000...999999)
                self.status.text = "FoxPen  \(code)"
                self.send("FOX1 \(code)\n")
                self.read(c)
            case .failed, .cancelled: self.reset(c)
            default: break
            }
        }
        c.start(queue: .main)
    }
    private func send(_ s: String) {
        peer?.send(content: Data(s.utf8), completion: .idempotent)
    }
    private func read(_ c: NWConnection) {
        let remaining = (expected == 0 ? 4 : expected) - buffer.count
        c.receive(minimumIncompleteLength: 1, maximumLength: remaining) { [weak self] data, _, done, error in
            guard let self = self, self.peer === c else { return }
            guard error == nil, !done, let data = data, !data.isEmpty else {
                self.reset(c)
                return
            }
            self.buffer.append(data)
            if self.expected == 0 && self.buffer.count == 4 {
                let header = self.buffer.reduce(0) { $0 * 256 + Int($1) }
                self.rotationCode = header >> 24
                self.expected = header & 0xFFFFFF
                self.buffer.removeAll(keepingCapacity: true)
                guard (1...16000000).contains(self.expected) else { self.reset(c); return }
            } else if self.buffer.count == self.expected {
                guard let image = UIImage(data: self.buffer) else { self.reset(c); return }
                self.video.image = image
                self.layoutVideo()
                self.status.text = nil
                self.expected = 0
                self.buffer.removeAll(keepingCapacity: true)
                self.send("OK\n")
            }
            self.read(c)
        }
    }
    private func point(_ touch: UITouch) -> CGPoint? {
        guard video.image != nil, video.bounds.width > 0, video.bounds.height > 0 else { return nil }
        // 映像の変換（回転）を打ち消した座標で正規化する。
        let pos = touch.preciseLocation(in: video)
        let x = pos.x / video.bounds.width
        let y = pos.y / video.bounds.height
        guard (0...1).contains(x), (0...1).contains(y) else { return nil }
        return CGPoint(x: x, y: y)
    }
    private func draw(_ touch: UITouch) {
        guard let p = point(touch) else { lift(); return }
        last = p
        let f = touch.maximumPossibleForce > 0 ? touch.force / touch.maximumPossibleForce : 0
        send("P \(p.x) \(p.y) \(min(1, max(0, f))) 1\n")
    }
    private func lift() {
        guard pen != nil else { return }
        pen = nil
        send("P \(last.x) \(last.y) 0 0\n")
    }
    override func touchesBegan(_ touches: Set<UITouch>, with event: UIEvent?) {
        guard pen == nil, let t = touches.first(where: { $0.type == .pencil }), point(t) != nil else { return }
        pen = t
        draw(t)
    }
    override func touchesMoved(_ touches: Set<UITouch>, with event: UIEvent?) {
        guard let t = pen, touches.contains(t) else { return }
        for s in event?.coalescedTouches(for: t) ?? [t] {
            if pen == nil { break }
            draw(s)
        }
    }
    override func touchesEnded(_ touches: Set<UITouch>, with event: UIEvent?) {
        if let t = pen, touches.contains(t) { lift() }
    }
    override func touchesCancelled(_ touches: Set<UITouch>, with event: UIEvent?) { lift() }
}
