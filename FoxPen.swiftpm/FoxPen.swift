import SwiftUI
import Network
import UIKit
import Darwin

// 画面は SwiftUI で描く（Image と Text）。ペン入力だけを透明な UIView で拾う。
// 0.5.1 までは UIView に全部描いていたが、置かれた大きさが 0 になると
// 何も映らず真っ黒になる経路があったため、描画を SwiftUI に戻した。

@main
struct FoxPenApp: App {
    @StateObject private var link = FoxPenLink.shared
    var body: some Scene {
        WindowGroup {
            ContentView(link: link)
        }
    }
}

struct ContentView: View {
    @ObservedObject var link: FoxPenLink
    @Environment(\.scenePhase) private var scenePhase

    var body: some View {
        GeometryReader { geo in
            ZStack {
                Color.black
                if let image = link.image {
                    Image(uiImage: image)
                        .resizable()
                        .scaledToFit()
                } else {
                    Text(link.status)
                        .font(.system(size: 26, weight: .medium, design: .monospaced))
                        .foregroundColor(.white)
                        .multilineTextAlignment(.center)
                        .padding(24)
                }
                PenLayer(link: link)
                VStack {
                    HStack(spacing: 8) {
                        Text("FoxPen 0.5.4")
                            .font(.system(size: 11))
                            .foregroundColor(.white.opacity(0.45))
                        if link.lanEnabled {
                            Text(link.lanAddress)
                                .font(.system(size: 11, design: .monospaced))
                                .foregroundColor(.white.opacity(0.45))
                        }
                        Spacer()
                        if link.needsRetry {
                            Button("再試行") { link.retryBind() }
                                .font(.system(size: 12, weight: .semibold))
                                .padding(.horizontal, 10)
                                .padding(.vertical, 5)
                                .background(Color.red.opacity(0.8))
                                .foregroundColor(.white)
                                .cornerRadius(8)
                        }
                        Button(link.lanEnabled ? "Wi-Fi ON" : "Wi-Fi") {
                            link.toggleLan()
                        }
                        .font(.system(size: 12, weight: .semibold))
                        .padding(.horizontal, 10)
                        .padding(.vertical, 5)
                        .background(link.lanEnabled ? Color.orange.opacity(0.9) : Color.white.opacity(0.15))
                        .foregroundColor(.white)
                        .cornerRadius(8)
                    }
                    Spacer()
                }
                .padding(12)
            }
            .frame(width: geo.size.width, height: geo.size.height)
        }
        .ignoresSafeArea()
        .onChange(of: scenePhase) { _, phase in
            if phase == .active {
                link.resume()
            } else {
                link.pause()
            }
        }
    }
}

/// ペンだけを拾う透明な層。指は無視する。
struct PenLayer: UIViewRepresentable {
    let link: FoxPenLink

    func makeUIView(context: Context) -> PenView {
        let view = PenView()
        view.link = link
        view.backgroundColor = .clear
        view.isMultipleTouchEnabled = true
        return view
    }

    func updateUIView(_ view: PenView, context: Context) {
        view.link = link
    }
}

final class PenView: UIView {
    weak var link: FoxPenLink?
    private var pen: UITouch?
    private var last = CGPoint.zero

    override func touchesBegan(_ touches: Set<UITouch>, with event: UIEvent?) {
        guard pen == nil,
              let touch = touches.first(where: { $0.type == .pencil }),
              point(touch) != nil else { return }
        pen = touch
        emit(touch)
    }

    override func touchesMoved(_ touches: Set<UITouch>, with event: UIEvent?) {
        guard let touch = pen, touches.contains(touch) else { return }
        for sample in event?.coalescedTouches(for: touch) ?? [touch] {
            if pen == nil { break }
            emit(sample)
        }
    }

    override func touchesEnded(_ touches: Set<UITouch>, with event: UIEvent?) {
        if let touch = pen, touches.contains(touch) { lift() }
    }

    override func touchesCancelled(_ touches: Set<UITouch>, with event: UIEvent?) {
        lift()
    }

    private func point(_ touch: UITouch) -> CGPoint? {
        guard let size = link?.imageSize, size.width > 0, size.height > 0,
              bounds.width > 0, bounds.height > 0 else { return nil }
        let scale = min(bounds.width / size.width, bounds.height / size.height)
        let width = size.width * scale
        let height = size.height * scale
        let position = touch.preciseLocation(in: self)
        let x = (position.x - (bounds.width - width) / 2) / width
        let y = (position.y - (bounds.height - height) / 2) / height
        guard (0...1).contains(x), (0...1).contains(y) else { return nil }
        return CGPoint(x: x, y: y)
    }

    private func emit(_ touch: UITouch) {
        guard let point = point(touch) else { lift(); return }
        last = point
        let force = touch.maximumPossibleForce > 0 ? touch.force / touch.maximumPossibleForce : 0
        link?.sendPoint(point, pressure: min(1, max(0, force)))
    }

    private func lift() {
        guard pen != nil else { return }
        pen = nil
        link?.sendLift(last)
    }
}

/// 待受・受信・ペンの送信。すべて main キューで動かす。
final class FoxPenLink: ObservableObject {
    /// Playgrounds がビューを作り直しても待受を二重に張らないよう 1 つに固定する。
    static let shared = FoxPenLink()

    @Published var image: UIImage?
    @Published var status = "FoxPen 0.5.4 • USB 待機中"
    @Published var lanEnabled = false
    @Published var lanAddress = ""
    @Published var needsRetry = false

    private var listener: NWListener?
    private var peer: NWConnection?
    private var buffer = Data()
    private var expected = 0
    private var lan = false
    private var last = CGPoint.zero
    private var attempts = 0
    /// 49321 が塞がっていることがあるので、49321〜49330 を順に試す。
    private let basePort = 49321
    private let portCount = 10

    var imageSize: CGSize? { image?.size }

    init() {
        startListener()
    }

    func startListener() {
        listener?.cancel()
        listener = nil
        do {
            let tcp = NWProtocolTCP.Options()
            tcp.noDelay = true
            let params = NWParameters(tls: nil, tcp: tcp)
            params.allowLocalEndpointReuse = true
            let port = UInt16(basePort + attempts % portCount)
            let server: NWListener
            if lan {
                server = try NWListener(using: params, on: NWEndpoint.Port(rawValue: port)!)
            } else {
                params.requiredLocalEndpoint = .hostPort(
                    host: "127.0.0.1", port: NWEndpoint.Port(rawValue: port)!)
                server = try NWListener(using: params)
            }
            listener = server
            server.stateUpdateHandler = { [weak self] state in
                guard let self = self else { return }
                switch state {
                case .ready:
                    self.needsRetry = false
                    if self.peer == nil {
                        let route = self.lan ? "USB / Wi-Fi" : "USB"
                        self.status = "FoxPen 0.5.4 • \(port) 番で待受中（\(route)）"
                    }
                case .failed(let error):
                    // 前回の実行が 49321 番を握ったままだと EADDRINUSE (48) で落ちる。
                    // 少し待って張り直し、それでも駄目なら再試行ボタンを出す。
                    if self.lan {
                        self.lan = false
                        self.lanEnabled = false
                        self.lanAddress = ""
                    }
                    if self.attempts < self.portCount - 1 {
                        self.attempts += 1
                        self.status = "FoxPen 0.5.4 • 待受を準備中…（\(self.basePort + self.attempts) 番）"
                        DispatchQueue.main.asyncAfter(deadline: .now() + 0.5) { [weak self] in
                            self?.startListener()
                        }
                    } else {
                        self.needsRetry = true
                        self.status = "49321〜49330 番が全部塞がっています"
                            + "（\(error.localizedDescription)）。iPad を再起動してから「再試行」を押してください。"
                    }
                default:
                    break
                }
            }
            server.newConnectionHandler = { [weak self] conn in self?.accept(conn) }
            server.start(queue: .main)
        } catch {
            status = error.localizedDescription
        }
    }

    /// 画面が前面から外れたら待受を手放す（次に開いたときに素早く張り直せる）。
    func pause() {
        listener?.cancel()
        listener = nil
        attempts = 0
    }

    /// 前面に戻ったら張り直す。既に張ってあれば何もしない。
    func resume() {
        guard listener == nil else { return }
        attempts = 0
        needsRetry = false
        startListener()
    }

    func retryBind() {
        attempts = 0
        needsRetry = false
        status = "FoxPen 0.5.4 • 待受を準備中…（1）"
        startListener()
    }

    func toggleLan() {
        guard peer == nil else { return }
        lan.toggle()
        lanEnabled = lan
        lanAddress = lan ? (localIPv4() ?? "IP 不明") + ":49321" : ""
        startListener()
        status = lan ? "FoxPen 0.5.4 • USB / Wi-Fi 待受中" : "FoxPen 0.5.4 • USB 待機中"
    }

    private func accept(_ connection: NWConnection) {
        guard peer == nil else { connection.cancel(); return }
        peer = connection
        connection.stateUpdateHandler = { [weak self, weak connection] state in
            guard let self = self, let connection = connection, self.peer === connection else { return }
            switch state {
            case .ready:
                let code = Int.random(in: 100000...999999)
                self.status = "FoxPen  \(code)"
                self.send("FOX1 \(code)\n")
                self.read(connection)
            case .failed, .cancelled:
                self.reset(connection)
            default:
                break
            }
        }
        connection.start(queue: .main)
    }

    private func reset(_ connection: NWConnection) {
        guard peer === connection else { return }
        peer = nil
        connection.cancel()
        image = nil
        buffer.removeAll()
        expected = 0
        status = lan ? "FoxPen 0.5.4 • USB / Wi-Fi 再接続待ち" : "FoxPen 0.5.4 • USB 再接続待ち"
    }

    private func send(_ text: String) {
        peer?.send(content: Data(text.utf8), completion: .idempotent)
    }

    func sendPoint(_ point: CGPoint, pressure: CGFloat) {
        last = point
        let value = max(0.0, min(1.0, Double(pressure)))
        send("P \(point.x) \(point.y) \(value) 1\n")
    }

    func sendLift(_ point: CGPoint) {
        send("P \(point.x) \(point.y) 0 0\n")
    }

    private func read(_ connection: NWConnection) {
        let remaining = (expected == 0 ? 4 : expected) - buffer.count
        connection.receive(minimumIncompleteLength: 1, maximumLength: remaining) { [weak self] data, _, done, error in
            guard let self = self, self.peer === connection else { return }
            guard error == nil, !done, let data = data, !data.isEmpty else {
                self.reset(connection)
                return
            }
            self.buffer.append(data)
            if self.expected == 0 && self.buffer.count == 4 {
                let header = self.buffer.reduce(0) { $0 * 256 + Int($1) }
                self.expected = header & 0xFFFFFF  // 上位 8 ビットは向き（今は使わない）
                self.buffer.removeAll(keepingCapacity: true)
                guard (1...16000000).contains(self.expected) else { self.reset(connection); return }
            } else if self.buffer.count == self.expected {
                guard let picture = UIImage(data: self.buffer) else { self.reset(connection); return }
                self.image = picture
                self.status = ""
                self.expected = 0
                self.buffer.removeAll(keepingCapacity: true)
                self.send("OK\n")
            }
            self.read(connection)
        }
    }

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
}