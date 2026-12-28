import SwiftUI
import Network
import UIKit
import Darwin

// FoxPen 0.7.0 — USB ミラー専用。
// Wi-Fi と拡張（2 台目の出力）は 0.5 で試作し、0.6 で削除した。
// 画面は SwiftUI で描き、ペン入力だけを透明な UIView で拾う。
// 0.5.1 の UIKit 直置きは Swift Playgrounds の App Preview で
// AppPreviewHost のアサーションに当たって落ちたため使わない。
//
// iPadOS 27 の Swift Playgrounds は右側の App Preview が黒いまま
// 止まることがある（"Preview paused"）。このアプリは App Preview ではなく、
// 再生ボタン（▶）を押した全画面実行で使う。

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
                } else if !link.awaitingAuth {
                    VStack(spacing: 14) {
                        Text("FoxPen 0.7.0")
                            .font(.system(size: 19, weight: .semibold, design: .monospaced))
                            .foregroundColor(.white.opacity(0.55))
                        Text(link.status)
                            .font(.system(size: 26, weight: .medium, design: .monospaced))
                            .foregroundColor(.white)
                            .multilineTextAlignment(.center)
                            .padding(.horizontal, 24)
                        Text("Swift Playgrounds の ▶ で全画面実行")
                            .font(.system(size: 13))
                            .foregroundColor(.white.opacity(0.4))
                    }
                }
                PenLayer(link: link)
                if link.awaitingAuth {
                    VStack(spacing: 18) {
                        Spacer()
                        Text("PC から接続されました")
                            .font(.system(size: 22, weight: .medium))
                            .foregroundColor(.white.opacity(0.75))
                        Button {
                            link.confirmAuth()
                        } label: {
                            Text("接続")
                                .font(.system(size: 34, weight: .bold))
                                .foregroundColor(.white)
                                .frame(width: 240, height: 88)
                                .background(Color.accentColor)
                                .cornerRadius(22)
                        }
                        .buttonStyle(.plain)
                        Text("1回タップで許可")
                            .font(.system(size: 15))
                            .foregroundColor(.white.opacity(0.55))
                        Spacer()
                    }
                    .padding(24)
                }
                VStack {
                    HStack {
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
                    }
                    Spacer()
                }
                .padding(12)
            }
            .frame(width: geo.size.width, height: geo.size.height)
        }
        .ignoresSafeArea()
        .onAppear {
            // 送っている間は画面を暗くしない（0.2 の挙動を SwiftUI 版でも戻す）。
            UIApplication.shared.isIdleTimerDisabled = true
            link.resume()
        }
        .onDisappear {
            UIApplication.shared.isIdleTimerDisabled = false
            link.pause()
        }
        .onChange(of: scenePhase) { _, phase in
            UIApplication.shared.isIdleTimerDisabled = (phase == .active)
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

/// USB の待受・受信・ペンの送信。すべて main キューで動かす。
final class FoxPenLink: ObservableObject {
    /// Playgrounds がビューを作り直しても待受を二重に張らないよう 1 つに固定する。
    static let shared = FoxPenLink()

    @Published var image: UIImage?
    @Published var status = "USB 待機中"
    @Published var needsRetry = false
    @Published var awaitingAuth = false

    private var listener: NWListener?
    private var peer: NWConnection?
    private var authCode = ""
    private var buffer = Data()
    private var expected = 0
    private var last = CGPoint.zero
    private var attempts = 0
    /// 49321 が塞がっていることがあるので、49321〜49330 を順に試す。
    private let basePort = 49321
    private let portCount = 10

    var imageSize: CGSize? { image?.size }

    /// 待受を張る。USB は usbmuxd が端末の 127.0.0.1 へ中継する。
    func startListener() {
        listener?.cancel()
        listener = nil
        do {
            let tcp = NWProtocolTCP.Options()
            tcp.noDelay = true
            let params = NWParameters(tls: nil, tcp: tcp)
            params.allowLocalEndpointReuse = true
            let port = UInt16(basePort + attempts % portCount)
            params.requiredLocalEndpoint = .hostPort(
                host: "127.0.0.1", port: NWEndpoint.Port(rawValue: port)!)
            let server = try NWListener(using: params)
            listener = server
            server.stateUpdateHandler = { [weak self] state in
                guard let self = self else { return }
                switch state {
                case .ready:
                    self.needsRetry = false
                    if self.peer == nil {
                        self.status = "USB 待機中（\(port) 番）"
                    }
                case .failed(let error):
                    // 前回の実行が 49321 番を握ったままだと EADDRINUSE (48) で落ちる。
                    // 少し待って隣の番号で張り直し、それでも駄目なら再試行ボタンを出す。
                    if self.attempts < self.portCount - 1 {
                        self.attempts += 1
                        self.status = "待受を準備中…（\(self.basePort + self.attempts) 番）"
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
            needsRetry = true
            status = error.localizedDescription
        }
    }

    /// 前面から外れたら待受も接続も手放す。戻ったときにきれいに張り直す。
    func pause() {
        listener?.cancel()
        listener = nil
        attempts = 0
        needsRetry = false
        if let current = peer {
            peer = nil
            current.cancel()
        }
        awaitingAuth = false
        authCode = ""
        image = nil
        buffer.removeAll(keepingCapacity: true)
        expected = 0
        status = "USB 待機中"
    }

    /// 前面に戻ったら張り直す。既に張ってあれば何もしない。
    func resume() {
        guard listener == nil else { return }
        attempts = 0
        needsRetry = false
        status = "USB 待機中"
        startListener()
    }

    func retryBind() {
        attempts = 0
        needsRetry = false
        status = "待受を準備中…（1）"
        startListener()
    }

    private func accept(_ connection: NWConnection) {
        // 前の PC が残した接続があっても、新しい接続で置き換える。
        // そうしないと、PC を再起動したときに待受が塞がったままになる。
        if let old = peer {
            peer = nil
            old.cancel()
        }
        peer = connection
        connection.stateUpdateHandler = { [weak self, weak connection] state in
            guard let self = self, let connection = connection, self.peer === connection else { return }
            switch state {
            case .ready:
                let code = Int.random(in: 100000...999999)
                self.authCode = code
                self.awaitingAuth = true
                self.status = "PC から接続されました"
                self.send("FOX2 \(code)\n")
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
        awaitingAuth = false
        authCode = ""
        buffer.removeAll(keepingCapacity: true)
        expected = 0
        status = "USB 再接続待ち"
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

    /// iPad の画面の「接続」を 1 回タップしたとき。PC はこの AUTH を返した
    /// 待受だけを選ぶ。App Preview は画面が見えないので押されない。
    func confirmAuth() {
        guard awaitingAuth, !authCode.isEmpty else { return }
        awaitingAuth = false
        status = "接続中…"
        send("AUTH \(authCode)\n")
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
                self.expected = header & 0xFFFFFF  // 上位 8 ビットは未使用
                self.buffer.removeAll(keepingCapacity: true)
                guard (1...16000000).contains(self.expected) else { self.reset(connection); return }
            } else if self.buffer.count == self.expected {
                guard let picture = UIImage(data: self.buffer) else { self.reset(connection); return }
                self.image = picture
                self.status = ""
                self.awaitingAuth = false
                self.expected = 0
                self.buffer.removeAll(keepingCapacity: true)
                self.send("OK\n")
            }
            self.read(connection)
        }
    }
}
