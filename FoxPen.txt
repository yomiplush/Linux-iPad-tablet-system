import SwiftUI
import Network
import UIKit

@main
struct FoxPenApp: App {
    var body: some Scene { WindowGroup { Screen().ignoresSafeArea() } }
}
struct Screen: UIViewRepresentable {
    func makeUIView(context: Context) -> Panel { Panel(frame: .zero) }
    func updateUIView(_ view: Panel, context: Context) {}
}

final class Panel: UIView {
    private let video = UIImageView()
    private let status = UILabel()
    private var listener: NWListener?
    private var peer: NWConnection?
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
        status.text = "FoxPen • USB 待機中"
        addSubview(status)
        do {
            let tcp = NWProtocolTCP.Options()
            tcp.noDelay = true
            let params = NWParameters(tls: nil, tcp: tcp)
            params.requiredLocalEndpoint = .hostPort(host: "127.0.0.1", port: 49321)
            let server = try NWListener(using: params)
            listener = server
            server.stateUpdateHandler = { [weak self] state in
                if case .failed(let err) = state { self?.status.text = err.localizedDescription }
            }
            server.newConnectionHandler = { [weak self] conn in self?.accept(conn) }
            server.start(queue: .main)
        } catch { status.text = error.localizedDescription }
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
        if video.frame != bounds { lift() }
        video.frame = bounds
        status.frame = bounds
    }
    private func reset(_ c: NWConnection) {
        guard peer === c else { return }
        peer = nil
        c.cancel()
        pen = nil
        video.image = nil
        buffer.removeAll()
        expected = 0
        status.text = "FoxPen • USB 再接続待ち"
    }
    private func accept(_ c: NWConnection) {
        guard peer == nil else { c.cancel(); return }
        peer = c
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
                self.expected = self.buffer.reduce(0) { $0 * 256 + Int($1) }
                self.buffer.removeAll(keepingCapacity: true)
                guard (1...16000000).contains(self.expected) else { self.reset(c); return }
            } else if self.buffer.count == self.expected {
                guard let image = UIImage(data: self.buffer) else { self.reset(c); return }
                self.video.image = image
                self.status.text = nil
                self.expected = 0
                self.buffer.removeAll(keepingCapacity: true)
                self.send("OK\n")
            }
            self.read(c)
        }
    }
    private func point(_ touch: UITouch) -> CGPoint? {
        guard let size = video.image?.size, bounds.width > 0, bounds.height > 0 else { return nil }
        let k = min(bounds.width / size.width, bounds.height / size.height)
        let pos = touch.preciseLocation(in: self)
        let x = (pos.x - bounds.midX) / (size.width * k) + 0.5
        let y = (pos.y - bounds.midY) / (size.height * k) + 0.5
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
