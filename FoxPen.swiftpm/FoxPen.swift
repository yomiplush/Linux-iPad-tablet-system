import SwiftUI
import Network
import UIKit
import Darwin

let foxPenVersion = "0.8.0"

// FoxPen 0.8.0 — USB ミラー専用。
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
    @AppStorage("foxpen.buttonX") private var buttonX = 0.085
    @AppStorage("foxpen.buttonY") private var buttonY = 0.86
    @AppStorage("foxpen.buttonOpacity") private var buttonOpacity = 0.85
    @AppStorage("foxpen.imageSmoothing") private var imageSmoothing = true
    @AppStorage("foxpen.twoFingerUndo") private var twoFingerUndo = true
    @AppStorage("foxpen.threeFingerRedo") private var threeFingerRedo = true
    @AppStorage("foxpen.pinchZoom") private var pinchZoom = true
    @State private var showSettings = false
    @State private var buttonDrag = CGSize.zero

    var body: some View {
        GeometryReader { geo in
            ZStack {
                Color.black
                if let image = link.image {
                    Image(uiImage: image)
                        .resizable()
                        .interpolation(imageSmoothing ? .high : .none)
                        .scaledToFit()
                        .scaleEffect(link.zoomScale)
                        .offset(link.panOffset)
                } else if !link.awaitingAuth {
                    VStack(spacing: 14) {
                        Text("FoxPen \(foxPenVersion)")
                            .font(.system(size: 19, weight: .semibold, design: .monospaced))
                            .foregroundColor(.white.opacity(0.55))
                        Text(link.status)
                            .font(.system(size: 26, weight: .medium, design: .monospaced))
                            .foregroundColor(.white)
                            .multilineTextAlignment(.center)
                            .padding(.horizontal, 24)
                        Text("USB-C で PC と接続")
                            .font(.system(size: 13))
                            .foregroundColor(.white.opacity(0.4))
                    }
                }
                PenLayer(link: link,
                         twoFingerUndo: twoFingerUndo,
                         threeFingerRedo: threeFingerRedo,
                         pinchEnabled: pinchZoom)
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
                FloatingSettingsButton(
                    opacity: buttonOpacity,
                    onDrag: { buttonDrag = $0 },
                    onDrop: { translation in
                        let moved2 = translation.width * translation.width
                            + translation.height * translation.height
                        buttonDrag = .zero
                        if moved2 < 64 {
                            showSettings = true
                        } else {
                            buttonX = min(0.93, max(0.07,
                                buttonX + Double(translation.width / geo.size.width)))
                            buttonY = min(0.93, max(0.07,
                                buttonY + Double(translation.height / geo.size.height)))
                        }
                    }
                )
                .position(
                    x: geo.size.width * CGFloat(buttonX) + buttonDrag.width,
                    y: geo.size.height * CGFloat(buttonY) + buttonDrag.height)
            }
            .frame(width: geo.size.width, height: geo.size.height)
            .clipped()
        }
        .ignoresSafeArea()
        .sheet(isPresented: $showSettings) {
            FoxPenSettingsView(link: link)
                .preferredColorScheme(.dark)
                .presentationDetents([.medium, .large])
                .presentationDragIndicator(.visible)
        }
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

struct FloatingSettingsButton: View {
    let opacity: Double
    let onDrag: (CGSize) -> Void
    let onDrop: (CGSize) -> Void

    var body: some View {
        ZStack {
            Circle()
                .fill(Color.black.opacity(0.62))
            Circle()
                .stroke(Color.accentColor.opacity(0.9), lineWidth: 2)
            Image(systemName: "gearshape.fill")
                .font(.system(size: 22, weight: .semibold))
                .foregroundColor(.white.opacity(0.92))
        }
        .frame(width: 54, height: 54)
        .contentShape(Circle())
        .opacity(opacity)
        .shadow(color: Color.black.opacity(0.45), radius: 8, y: 2)
        .gesture(
            DragGesture(minimumDistance: 0, coordinateSpace: .global)
                .onChanged { value in onDrag(value.translation) }
                .onEnded { value in onDrop(value.translation) }
        )
        .accessibilityLabel("FoxPen 設定")
        .accessibilityHint("タップで設定を開く。ドラッグで移動")
    }
}

struct FoxPenSettingsView: View {
    @ObservedObject var link: FoxPenLink
    @Environment(\.dismiss) private var dismiss
    @AppStorage("foxpen.buttonX") private var buttonX = 0.085
    @AppStorage("foxpen.buttonY") private var buttonY = 0.86
    @AppStorage("foxpen.buttonOpacity") private var buttonOpacity = 0.85
    @AppStorage("foxpen.imageSmoothing") private var imageSmoothing = true
    @AppStorage("foxpen.twoFingerUndo") private var twoFingerUndo = true
    @AppStorage("foxpen.threeFingerRedo") private var threeFingerRedo = true
    @AppStorage("foxpen.pinchZoom") private var pinchZoom = true

    private var zoomBinding: Binding<CGFloat> {
        Binding(
            get: { link.zoomScale },
            set: { link.setZoom($0) })
    }

    private var connectionText: String {
        if link.image != nil { return "接続中" }
        return link.status.isEmpty ? "待機中" : link.status
    }

    private var resolutionText: String {
        guard let size = link.imageSize else { return "—" }
        return "\(Int(size.width))×\(Int(size.height))"
    }

    var body: some View {
        NavigationStack {
            Form {
                Section("表示") {
                    HStack {
                        Text("拡大率")
                        Spacer()
                        Text("\(Int((link.zoomScale * 100).rounded()))%")
                            .monospacedDigit()
                            .foregroundStyle(.secondary)
                    }
                    Slider(value: zoomBinding, in: 1...FoxPenLink.maxZoom)
                        .disabled(link.image == nil)
                    Toggle("ピンチで拡大・2本指ドラッグで移動", isOn: $pinchZoom)
                    Toggle("画像を滑らかに補間", isOn: $imageSmoothing)
                    Button("全体表示に戻す") {
                        link.resetView()
                    }
                    .disabled(link.zoomScale == 1 && link.panOffset == .zero)
                }

                Section("タップ操作") {
                    Toggle("2本指タップで元に戻す（Ctrl+Z）", isOn: $twoFingerUndo)
                    Toggle("3本指タップでやり直す（Ctrl+Shift+Z）", isOn: $threeFingerRedo)
                    Text("タップは PC の仮想キーボードでショートカットを送ります。PC 側も FoxPen 0.8.0 にし、Krita など入力先のウィンドウを前面にしてください。古い PC のままならタップ操作をオフにします。")
                        .font(.footnote)
                        .foregroundStyle(.secondary)
                }

                Section("フローティングボタン") {
                    HStack {
                        Text("不透明度")
                        Spacer()
                        Text("\(Int((buttonOpacity * 100).rounded()))%")
                            .monospacedDigit()
                            .foregroundStyle(.secondary)
                    }
                    Slider(value: $buttonOpacity, in: 0.25...1.0)
                    Button("位置を左下に戻す") {
                        buttonX = 0.085
                        buttonY = 0.86
                    }
                    Text("ボタンは指でドラッグして自由に動かせます。")
                        .font(.footnote)
                        .foregroundStyle(.secondary)
                }

                Section("ジェスチャー") {
                    Text("2本指でピンチ：拡大縮小\n2本指でドラッグ：表示位置を移動\n2本指タップ：元に戻す\n3本指タップ：やり直す")
                        .font(.footnote)
                }

                Section("接続") {
                    LabeledContent("状態") { Text(connectionText) }
                    LabeledContent("解像度") { Text(resolutionText) }
                    LabeledContent("バージョン") { Text("FoxPen \(foxPenVersion)") }
                }
            }
            .navigationTitle("FoxPen 設定")
            .toolbar {
                ToolbarItem(placement: .confirmationAction) {
                    Button("完了") { dismiss() }
                }
            }
        }
    }
}

/// ペンは描画用に、指はピンチ・パン・タップに使う透明な層。
struct PenLayer: UIViewRepresentable {
    let link: FoxPenLink
    let twoFingerUndo: Bool
    let threeFingerRedo: Bool
    let pinchEnabled: Bool

    func makeUIView(context: Context) -> PenView {
        let view = PenView()
        view.link = link
        view.twoFingerUndo = twoFingerUndo
        view.threeFingerRedo = threeFingerRedo
        view.pinchEnabled = pinchEnabled
        view.backgroundColor = .clear
        view.isMultipleTouchEnabled = true
        return view
    }

    func updateUIView(_ view: PenView, context: Context) {
        view.link = link
        view.twoFingerUndo = twoFingerUndo
        view.threeFingerRedo = threeFingerRedo
        view.pinchEnabled = pinchEnabled
    }
}

final class PenView: UIView {
    weak var link: FoxPenLink?
    var twoFingerUndo = true
    var threeFingerRedo = true
    var pinchEnabled = true

    private var pen: UITouch?
    private var last = CGPoint.zero

    private var fingers: [UITouch] = []
    private var fingerStarts: [UITouch: CGPoint] = [:]
    private var firstFingerAt: TimeInterval = 0
    private var maxFingers = 0
    private var gestureMoved = false
    private var transformActive = false
    private var transformBasisReady = false
    private var transformSuppressed = false
    private var transformStartScale: CGFloat = 1
    private var transformStartPan = CGSize.zero
    private var transformStartDistance: CGFloat = 1
    private var transformStartMidpoint = CGPoint.zero

    override func layoutSubviews() {
        super.layoutSubviews()
        let size = bounds.size
        guard size.width > 0, size.height > 0 else { return }
        if link?.updateViewport(size) ?? false {
            DispatchQueue.main.async { [weak self] in self?.link?.clampTransform() }
        }
    }

    override func touchesBegan(_ touches: Set<UITouch>, with event: UIEvent?) {
        if pen == nil, let touch = touches.first(where: { $0.type == .pencil }),
           point(touch) != nil {
            pen = touch
            emit(touch)
        }
        fingerBegan(touches)
    }

    override func touchesMoved(_ touches: Set<UITouch>, with event: UIEvent?) {
        if let touch = pen, touches.contains(touch) {
            for sample in event?.coalescedTouches(for: touch) ?? [touch] {
                if pen == nil { break }
                emit(sample)
            }
        }
        fingerMoved(touches)
    }

    override func touchesEnded(_ touches: Set<UITouch>, with event: UIEvent?) {
        if let touch = pen, touches.contains(touch) { lift() }
        fingerEnded(touches)
    }

    override func touchesCancelled(_ touches: Set<UITouch>, with event: UIEvent?) {
        if let touch = pen, touches.contains(touch) { lift() }
        fingerCancelled(touches)
    }

    private func fingerBegan(_ touches: Set<UITouch>) {
        let direct = touches.filter { $0.type == .direct }
        guard !direct.isEmpty else { return }
        if fingers.isEmpty {
            firstFingerAt = Date().timeIntervalSinceReferenceDate
            maxFingers = 0
            gestureMoved = false
            transformActive = false
            transformBasisReady = false
            transformSuppressed = false
        }
        for touch in direct where !fingers.contains(touch) {
            fingers.append(touch)
            fingerStarts[touch] = touch.location(in: self)
        }
        maxFingers = max(maxFingers, fingers.count)
        if pen != nil { transformSuppressed = true }
        if fingers.count >= 3 {
            transformActive = false
            transformBasisReady = false
        } else if fingers.count == 2, maxFingers <= 2, !transformSuppressed {
            beginTransform()
        }
    }

    private func beginTransform() {
        guard fingers.count == 2, let link = link else { return }
        let first = fingers[0].location(in: self)
        let second = fingers[1].location(in: self)
        transformStartDistance = max(1, distance(first, second))
        transformStartMidpoint = CGPoint(x: (first.x + second.x) / 2,
                                         y: (first.y + second.y) / 2)
        transformStartScale = link.zoomScale
        transformStartPan = link.panOffset
        transformBasisReady = true
    }

    private func fingerMoved(_ touches: Set<UITouch>) {
        let direct = touches.filter { $0.type == .direct }
        guard !direct.isEmpty, !fingers.isEmpty else { return }
        if pen != nil { transformSuppressed = true }
        for touch in direct where fingers.contains(touch) {
            guard let start = fingerStarts[touch] else { continue }
            let current = touch.location(in: self)
            let dx = current.x - start.x
            let dy = current.y - start.y
            if dx * dx + dy * dy > 64 { gestureMoved = true }
        }
        if fingers.count == 2, transformBasisReady {
            let first = fingers[0].location(in: self)
            let second = fingers[1].location(in: self)
            let currentDistance = distance(first, second)
            let currentMidpoint = CGPoint(x: (first.x + second.x) / 2,
                                          y: (first.y + second.y) / 2)
            let spread = abs(currentDistance - transformStartDistance) > 8
            let moved = distance(currentMidpoint, transformStartMidpoint) > 8
            if spread || moved { gestureMoved = true }
        }
        guard pinchEnabled, !transformSuppressed, fingers.count == 2,
              maxFingers == 2, let link = link else {
            if fingers.count != 2 { transformActive = false }
            return
        }
        if !transformActive {
            guard gestureMoved else { return }
            transformActive = true
        }
        applyTransform(link)
    }

    private func applyTransform(_ link: FoxPenLink) {
        guard fingers.count == 2 else { return }
        let first = fingers[0].location(in: self)
        let second = fingers[1].location(in: self)
        let currentDistance = max(1, distance(first, second))
        let midpoint = CGPoint(x: (first.x + second.x) / 2,
                               y: (first.y + second.y) / 2)
        let scale = min(FoxPenLink.maxZoom,
                        max(1, transformStartScale * currentDistance / transformStartDistance))
        let center = CGPoint(x: bounds.midX, y: bounds.midY)
        let startScale = max(1, transformStartScale)
        let anchorX = (transformStartMidpoint.x - center.x - transformStartPan.width) / startScale
        let anchorY = (transformStartMidpoint.y - center.y - transformStartPan.height) / startScale
        let pan = CGSize(width: midpoint.x - center.x - anchorX * scale,
                         height: midpoint.y - center.y - anchorY * scale)
        link.setTransform(scale: scale, pan: pan)
    }

    private func fingerEnded(_ touches: Set<UITouch>) {
        let direct = touches.filter { $0.type == .direct }
        guard !direct.isEmpty else { return }
        for touch in direct {
            fingers.removeAll { $0 === touch }
            fingerStarts.removeValue(forKey: touch)
        }
        if fingers.count < 2 {
            transformActive = false
            transformBasisReady = false
        }
        if fingers.isEmpty { finishFingers() }
    }

    private func fingerCancelled(_ touches: Set<UITouch>) {
        let direct = touches.filter { $0.type == .direct }
        guard !direct.isEmpty else { return }
        for touch in direct {
            fingers.removeAll { $0 === touch }
            fingerStarts.removeValue(forKey: touch)
        }
        gestureMoved = true
        if fingers.count < 2 {
            transformActive = false
            transformBasisReady = false
        }
        if fingers.isEmpty { resetFingers() }
    }

    private func finishFingers() {
        let elapsed = Date().timeIntervalSinceReferenceDate - firstFingerAt
        if !gestureMoved, elapsed < 0.7 {
            if maxFingers == 2, twoFingerUndo {
                link?.sendUndo()
            } else if maxFingers == 3, threeFingerRedo {
                link?.sendRedo()
            }
        }
        resetFingers()
    }

    private func resetFingers() {
        fingers.removeAll()
        fingerStarts.removeAll()
        firstFingerAt = 0
        maxFingers = 0
        gestureMoved = false
        transformActive = false
        transformBasisReady = false
        transformSuppressed = false
    }

    private func distance(_ first: CGPoint, _ second: CGPoint) -> CGFloat {
        let dx = second.x - first.x
        let dy = second.y - first.y
        return CGFloat(sqrt(Double(dx * dx + dy * dy)))
    }

    private func point(_ touch: UITouch) -> CGPoint? {
        guard let link = link, let size = link.imageSize,
              size.width > 0, size.height > 0,
              bounds.width > 0, bounds.height > 0 else { return nil }
        let fit = min(bounds.width / size.width, bounds.height / size.height)
        let width = size.width * fit * link.zoomScale
        let height = size.height * fit * link.zoomScale
        let left = bounds.midX + link.panOffset.width - width / 2
        let top = bounds.midY + link.panOffset.height - height / 2
        let position = touch.preciseLocation(in: self)
        let x = (position.x - left) / width
        let y = (position.y - top) / height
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
    static let maxZoom: CGFloat = 5

    @Published var image: UIImage?
    @Published var status = "USB 待機中"
    @Published var needsRetry = false
    @Published var awaitingAuth = false
    @Published var zoomScale: CGFloat = 1
    @Published var panOffset = CGSize.zero

    private var listener: NWListener?
    private var peer: NWConnection?
    private var authCode = ""
    private var buffer = Data()
    private var expected = 0
    private var last = CGPoint.zero
    private var attempts = 0
    private var viewport = CGSize.zero
    /// 49321 が塞がっていることがあるので、49321〜49330 を順に試す。
    private let basePort = 49321
    private let portCount = 10

    var imageSize: CGSize? { image?.size }

    @discardableResult
    func updateViewport(_ size: CGSize) -> Bool {
        guard size.width > 0, size.height > 0, size != viewport else { return false }
        viewport = size
        return true
    }

    func setZoom(_ scale: CGFloat) {
        setTransform(scale: scale, pan: panOffset)
    }

    func setTransform(scale: CGFloat, pan: CGSize) {
        let nextScale = min(Self.maxZoom, max(1, scale))
        let nextPan = clampedPan(pan, scale: nextScale)
        if zoomScale != nextScale { zoomScale = nextScale }
        if panOffset != nextPan { panOffset = nextPan }
    }

    func clampTransform() {
        let nextPan = clampedPan(panOffset, scale: zoomScale)
        if panOffset != nextPan { panOffset = nextPan }
    }

    func resetView() {
        if zoomScale != 1 { zoomScale = 1 }
        if panOffset != .zero { panOffset = .zero }
    }

    private func clampedPan(_ pan: CGSize, scale: CGFloat) -> CGSize {
        guard let size = imageSize, viewport.width > 0, viewport.height > 0 else { return pan }
        let fit = min(viewport.width / size.width, viewport.height / size.height)
        let width = size.width * fit * scale
        let height = size.height * fit * scale
        let limitX = max(0, (width - viewport.width) / 2)
        let limitY = max(0, (height - viewport.height) / 2)
        return CGSize(width: min(limitX, max(-limitX, pan.width)),
                      height: min(limitY, max(-limitY, pan.height)))
    }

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
                self.authCode = String(code)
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

    func sendUndo() {
        guard image != nil else { return }
        send("K undo\n")
    }

    func sendRedo() {
        guard image != nil else { return }
        send("K redo\n")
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
                self.clampTransform()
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
