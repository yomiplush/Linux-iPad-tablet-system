import SwiftUI
import Network
import UIKit
import Darwin
import Foundation
import QuartzCore

let foxPenVersion = "0.11.3"

// FoxPen 0.11.3 — USB ミラー専用。
// iPadOS 16 以降の iPad 全機種を対象にする。
// Wi-Fi と拡張（2 台目の出力）は 0.5 で試作し、0.6 で削除した。
// 画面は SwiftUI で描き、ペン入力だけを透明な UIView で拾う。
// 0.5.1 の UIKit 直置きは Swift Playgrounds の App Preview で
// AppPreviewHost のアサーションに当たって落ちたため使わない。
//
// iPadOS 27 の Swift Playgrounds は右側の App Preview が黒いまま
// 止まることがある（"Preview paused"）。このアプリは App Preview ではなく、
// 再生ボタン（▶）を押した全画面実行で使う。

// MARK: - 筆圧カーブ

struct PressureCurve: Equatable {
    let low: Double
    let high: Double
    let gamma: Double
    let strength: Double

    init(low: Double, high: Double, gamma: Double, strength: Double) {
        let safeLow = low.isFinite ? min(max(low, 0.0), 0.7) : 0.0
        self.low = safeLow
        let safeHigh = high.isFinite ? high : 1.0
        self.high = min(max(safeHigh, safeLow + 0.08), 1.0)
        let safeGamma = gamma.isFinite ? gamma : 1.0
        self.gamma = min(max(safeGamma, 0.3), 3.0)
        let safeStrength = strength.isFinite ? strength : 1.0
        self.strength = min(max(safeStrength, 0.25), 1.0)
    }

    func map(_ raw: Double) -> Double {
        guard raw.isFinite else { return 0 }
        let t = min(max((raw - low) / max(high - low, 0.0001), 0), 1)
        let value = pow(t, gamma) * strength
        return value.isFinite ? min(max(value, 0), 1) : 0
    }

    /// 0〜1 の入力で有限・単調・範囲内であることを確認する。
    func selfCheck() -> Bool {
        guard low.isFinite, high.isFinite, gamma.isFinite, strength.isFinite,
              high > low, gamma > 0, strength > 0 else { return false }
        var previous = -1.0
        for index in 0...100 {
            let value = map(Double(index) / 100)
            guard value.isFinite, (0.0...1.0).contains(value),
                  value >= previous - 1e-12 else { return false }
            previous = value
        }
        return true
    }
}

// MARK: - 設定

struct FoxPenConfig: Equatable {
    var buttonX: Double = 0.085
    var buttonY: Double = 0.86
    var buttonOpacity: Double = 0.85
    var imageSmoothing: Bool = true
    var twoFingerTransform: Bool = true
    var threeFingerPan: Bool = true
    var twoFingerUndo: Bool = true
    var threeFingerRedo: Bool = true
    var palmRejection: Bool = true
    var palmRadius: Double = 30.0
    /// 汎用スタイラスや指を1本でも描画に使う。Apple Pencil は常に即時描画。
    var genericStylus: Bool = false
    var pressureLow: Double = 0.0
    var pressureHigh: Double = 1.0
    var pressureGamma: Double = 1.0
    var pressureStrength: Double = 1.0
    /// 筆圧を取得できないペンに送る固定の筆圧。
    var pressureFallback: Double = 0.5
    /// MaxForce > 0 でも筆圧を無視する（筆圧非対応・不安定なペン向け）。
    var fixedPressureOnly: Bool = false

    var pressureCurve: PressureCurve {
        PressureCurve(low: pressureLow, high: pressureHigh,
                      gamma: pressureGamma, strength: pressureStrength)
    }

    /// 保存値の範囲と有限性を検査する。直した項目名を返す。
    func sanitized() -> (config: FoxPenConfig, repairs: [String]) {
        var next = self
        var repairs: [String] = []

        func fix(_ value: inout Double, _ range: ClosedRange<Double>,
                 fallback: Double, label: String) {
            let clean: Double
            if value.isFinite {
                clean = min(max(value, range.lowerBound), range.upperBound)
            } else {
                clean = fallback
            }
            if clean != value {
                value = clean
                if !repairs.contains(label) { repairs.append(label) }
            }
        }

        fix(&next.buttonX, 0.07...0.93, fallback: 0.085, label: "ボタン位置")
        fix(&next.buttonY, 0.07...0.93, fallback: 0.86, label: "ボタン位置")
        fix(&next.buttonOpacity, 0.25...1.0, fallback: 0.85, label: "ボタンの不透明度")
        fix(&next.palmRadius, 18...60, fallback: 30, label: "手のひら判定サイズ")
        fix(&next.pressureLow, 0...0.7, fallback: 0, label: "筆圧の最小")
        fix(&next.pressureHigh, 0.1...1.0, fallback: 1, label: "筆圧の最大")
        fix(&next.pressureGamma, 0.3...3.0, fallback: 1, label: "筆圧カーブ")
        fix(&next.pressureStrength, 0.25...1.0, fallback: 1, label: "筆圧の強さ")
        fix(&next.pressureFallback, 0.05...1.0, fallback: 0.5,
            label: "筆圧が取れないペンの強さ")
        if next.pressureHigh < next.pressureLow + 0.08 {
            next.pressureHigh = min(1, next.pressureLow + 0.08)
            if !repairs.contains("筆圧の範囲") { repairs.append("筆圧の範囲") }
        }
        return (next, repairs)
    }
}

final class FoxPenSettings: ObservableObject {
    @Published var config: FoxPenConfig {
        didSet { save() }
    }
    @Published private(set) var repairMessage: String?

    private enum Key {
        static let buttonX = "foxpen.buttonX"
        static let buttonY = "foxpen.buttonY"
        static let buttonOpacity = "foxpen.buttonOpacity"
        static let imageSmoothing = "foxpen.imageSmoothing"
        static let twoFingerTransform = "foxpen.pinchZoom"
        static let threeFingerPan = "foxpen.threeFingerPan"
        static let twoFingerUndo = "foxpen.twoFingerUndo"
        static let threeFingerRedo = "foxpen.threeFingerRedo"
        static let palmRejection = "foxpen.palmRejection"
        static let palmRadius = "foxpen.palmRadius"
        static let genericStylus = "foxpen.genericStylus"
        static let pressureLow = "foxpen.pressureLow"
        static let pressureHigh = "foxpen.pressureHigh"
        static let pressureGamma = "foxpen.pressureGamma"
        static let pressureStrength = "foxpen.pressureStrength"
        static let pressureFallback = "foxpen.pressureFallback"
        static let fixedPressureOnly = "foxpen.fixedPressureOnly"
    }

    private let defaults: UserDefaults

    init(defaults: UserDefaults = .standard) {
        self.defaults = defaults
        var loaded = FoxPenConfig()
        loaded.buttonX = Self.doubleValue(defaults, Key.buttonX, loaded.buttonX)
        loaded.buttonY = Self.doubleValue(defaults, Key.buttonY, loaded.buttonY)
        loaded.buttonOpacity = Self.doubleValue(defaults, Key.buttonOpacity,
                                                loaded.buttonOpacity)
        loaded.imageSmoothing = Self.boolValue(defaults, Key.imageSmoothing,
                                               loaded.imageSmoothing)
        loaded.twoFingerTransform = Self.boolValue(defaults, Key.twoFingerTransform,
                                                   loaded.twoFingerTransform)
        loaded.threeFingerPan = Self.boolValue(defaults, Key.threeFingerPan,
                                               loaded.threeFingerPan)
        loaded.twoFingerUndo = Self.boolValue(defaults, Key.twoFingerUndo,
                                              loaded.twoFingerUndo)
        loaded.threeFingerRedo = Self.boolValue(defaults, Key.threeFingerRedo,
                                                loaded.threeFingerRedo)
        loaded.palmRejection = Self.boolValue(defaults, Key.palmRejection,
                                              loaded.palmRejection)
        loaded.palmRadius = Self.doubleValue(defaults, Key.palmRadius, loaded.palmRadius)
        loaded.genericStylus = Self.boolValue(defaults, Key.genericStylus,
                                              loaded.genericStylus)
        loaded.pressureLow = Self.doubleValue(defaults, Key.pressureLow, loaded.pressureLow)
        loaded.pressureHigh = Self.doubleValue(defaults, Key.pressureHigh, loaded.pressureHigh)
        loaded.pressureGamma = Self.doubleValue(defaults, Key.pressureGamma,
                                                loaded.pressureGamma)
        loaded.pressureStrength = Self.doubleValue(defaults, Key.pressureStrength,
                                                   loaded.pressureStrength)
        loaded.pressureFallback = Self.doubleValue(defaults, Key.pressureFallback,
                                                   loaded.pressureFallback)
        loaded.fixedPressureOnly = Self.boolValue(defaults, Key.fixedPressureOnly,
                                                  loaded.fixedPressureOnly)

        let checked = loaded.sanitized()
        self.config = checked.config
        if checked.repairs.isEmpty {
            self.repairMessage = nil
        } else {
            self.repairMessage = "設定の不正値を自動修復しました: "
                + checked.repairs.joined(separator: "、")
            Self.save(checked.config, to: defaults)
        }
    }

    private func save() {
        Self.save(config, to: defaults)
    }

    private static func save(_ config: FoxPenConfig, to defaults: UserDefaults) {
        defaults.set(config.buttonX, forKey: Key.buttonX)
        defaults.set(config.buttonY, forKey: Key.buttonY)
        defaults.set(config.buttonOpacity, forKey: Key.buttonOpacity)
        defaults.set(config.imageSmoothing, forKey: Key.imageSmoothing)
        defaults.set(config.twoFingerTransform, forKey: Key.twoFingerTransform)
        defaults.set(config.threeFingerPan, forKey: Key.threeFingerPan)
        defaults.set(config.twoFingerUndo, forKey: Key.twoFingerUndo)
        defaults.set(config.threeFingerRedo, forKey: Key.threeFingerRedo)
        defaults.set(config.palmRejection, forKey: Key.palmRejection)
        defaults.set(config.palmRadius, forKey: Key.palmRadius)
        defaults.set(config.genericStylus, forKey: Key.genericStylus)
        defaults.set(config.pressureLow, forKey: Key.pressureLow)
        defaults.set(config.pressureHigh, forKey: Key.pressureHigh)
        defaults.set(config.pressureGamma, forKey: Key.pressureGamma)
        defaults.set(config.pressureStrength, forKey: Key.pressureStrength)
        defaults.set(config.pressureFallback, forKey: Key.pressureFallback)
        defaults.set(config.fixedPressureOnly, forKey: Key.fixedPressureOnly)
    }

    private static func doubleValue(_ defaults: UserDefaults, _ key: String,
                                    _ fallback: Double) -> Double {
        guard let number = defaults.object(forKey: key) as? NSNumber else {
            return fallback
        }
        return number.doubleValue
    }

    private static func boolValue(_ defaults: UserDefaults, _ key: String,
                                  _ fallback: Bool) -> Bool {
        guard defaults.object(forKey: key) != nil else { return fallback }
        return defaults.bool(forKey: key)
    }

    func repairNow() {
        let checked = config.sanitized()
        if checked.repairs.isEmpty {
            repairMessage = nil
            return
        }
        config = checked.config
        repairMessage = "設定の不正値を自動修復しました: "
            + checked.repairs.joined(separator: "、")
    }

    func setPressureLow(_ value: Double) {
        let clean = value.isFinite ? min(max(value, 0), 0.7) : 0
        var next = config
        next.pressureLow = clean
        if next.pressureHigh < clean + 0.08 {
            next.pressureHigh = min(1, clean + 0.08)
        }
        config = next
    }

    func setPressureHigh(_ value: Double) {
        let clean = value.isFinite ? min(max(value, 0.1), 1.0) : 1.0
        var next = config
        next.pressureHigh = max(clean, next.pressureLow + 0.08)
        config = next
    }

    @discardableResult
    func applyPressureRange(low: Double, high: Double) -> Bool {
        guard low.isFinite, high.isFinite else { return false }
        let safeLow = min(max(low, 0), 0.7)
        let safeHigh = min(max(high, 0.1), 1.0)
        guard safeHigh >= safeLow + 0.08 else { return false }
        var next = config
        next.pressureLow = safeLow
        next.pressureHigh = safeHigh
        config = next
        return true
    }

    func resetPressure() {
        var next = config
        next.pressureLow = 0
        next.pressureHigh = 1
        next.pressureGamma = 1
        next.pressureStrength = 1
        next.pressureFallback = 0.5
        next.fixedPressureOnly = false
        config = next
    }

    func resetButtonPosition() {
        var next = config
        next.buttonX = 0.085
        next.buttonY = 0.86
        config = next
    }
}

// MARK: - 筆圧テスト

struct PressureSnapshot: Equatable {
    var current: Double = 0
    var minimum: Double = 0
    var maximum: Double = 0
    var sampleCount: Int = 0
}

final class PressureCalibration: ObservableObject {
    @Published private(set) var snapshot = PressureSnapshot()

    private var minimumValue: Double?
    private var maximumValue: Double?
    private var sampleCount = 0
    private var lastPublish: TimeInterval = 0
    private let publishInterval: TimeInterval = 0.05

    var autoRange: (low: Double, high: Double)? {
        guard sampleCount >= 12, let low = minimumValue, let high = maximumValue,
              low <= 0.7, high <= 1.0, high >= 0.1, high - low >= 0.08 else {
            return nil
        }
        return (low, high)
    }

    func record(_ raw: Double) {
        guard raw.isFinite else { return }
        let value = min(max(raw, 0), 1)
        minimumValue = min(minimumValue ?? value, value)
        maximumValue = max(maximumValue ?? value, value)
        sampleCount += 1
        let now = CACurrentMediaTime()
        if now - lastPublish >= publishInterval || sampleCount == 1 {
            lastPublish = now
            publish(current: value)
        }
    }

    func end() {
        publish(current: 0)
    }

    func clear() {
        minimumValue = nil
        maximumValue = nil
        sampleCount = 0
        lastPublish = 0
        snapshot = PressureSnapshot()
    }

    private func publish(current: Double) {
        let next = PressureSnapshot(current: current,
                                    minimum: minimumValue ?? 0,
                                    maximum: maximumValue ?? 0,
                                    sampleCount: sampleCount)
        if snapshot != next { snapshot = next }
    }
}

// MARK: - 表示変換と自己検証

struct DisplayTransform: Equatable {
    static let minScale: CGFloat = 1
    static let maxScale: CGFloat = 5
    static let rotationDeadzone: CGFloat = 0.02

    var scale: CGFloat = 1
    var rotation: CGFloat = 0
    var pan: CGSize = .zero

    var rotationDegrees: Double {
        Double(rotation * 180 / CGFloat.pi)
    }

    var isIdentity: Bool {
        abs(scale - 1) < 1e-6 && abs(rotation) < 1e-6
            && abs(pan.width) < 1e-6 && abs(pan.height) < 1e-6
    }

    var sanitized: DisplayTransform {
        var next = self
        next.scale = scale.isFinite
            ? min(max(scale, Self.minScale), Self.maxScale) : 1
        next.rotation = Self.normalizedAngle(rotation)
        if !next.pan.width.isFinite { next.pan.width = 0 }
        if !next.pan.height.isFinite { next.pan.height = 0 }
        return next
    }

    func clamped(viewport: CGSize, imageSize: CGSize?) -> DisplayTransform {
        var next = sanitized
        guard let imageSize = imageSize,
              let fit = Self.fittedSize(viewport: viewport, imageSize: imageSize) else {
            return next
        }
        let width = fit.width * next.scale
        let height = fit.height * next.scale
        let c = abs(CGFloat(cos(Double(next.rotation))))
        let s = abs(CGFloat(sin(Double(next.rotation))))
        let boxWidth = width * c + height * s
        let boxHeight = width * s + height * c
        let limitX = max(0, (boxWidth - viewport.width) / 2)
        let limitY = max(0, (boxHeight - viewport.height) / 2)
        next.pan.width = min(max(next.pan.width, -limitX), limitX)
        next.pan.height = min(max(next.pan.height, -limitY), limitY)
        return next
    }

    func normalizedPoint(for point: CGPoint, viewport: CGSize,
                         imageSize: CGSize) -> CGPoint? {
        guard let fit = Self.fittedSize(viewport: viewport, imageSize: imageSize),
              scale > 0 else { return nil }
        let local = CGPoint(x: point.x - viewport.width / 2 - pan.width,
                            y: point.y - viewport.height / 2 - pan.height)
        let unrotated = Self.rotate(local, by: -rotation)
        let base = CGPoint(x: unrotated.x / scale, y: unrotated.y / scale)
        let x = base.x / fit.width + 0.5
        let y = base.y / fit.height + 0.5
        guard x.isFinite, y.isFinite, x >= 0, x <= 1, y >= 0, y <= 1 else {
            return nil
        }
        return CGPoint(x: x, y: y)
    }

    func viewPoint(for normalized: CGPoint, viewport: CGSize,
                   imageSize: CGSize) -> CGPoint? {
        guard let fit = Self.fittedSize(viewport: viewport, imageSize: imageSize) else {
            return nil
        }
        let base = CGPoint(x: (normalized.x - 0.5) * fit.width,
                           y: (normalized.y - 0.5) * fit.height)
        let scaled = CGPoint(x: base.x * scale, y: base.y * scale)
        let rotated = Self.rotate(scaled, by: rotation)
        return CGPoint(x: viewport.width / 2 + pan.width + rotated.x,
                       y: viewport.height / 2 + pan.height + rotated.y)
    }

    static func normalizedAngle(_ angle: CGFloat) -> CGFloat {
        guard angle.isFinite else { return 0 }
        var value = angle.truncatingRemainder(dividingBy: 2 * .pi)
        if value > .pi { value -= 2 * .pi }
        if value <= -.pi { value += 2 * .pi }
        return value
    }

    /// 2本指の移動から新しい表示変換を求める。
    static func twoFingerGesture(start: DisplayTransform,
                                 startMidpoint: CGPoint, currentMidpoint: CGPoint,
                                 startDistance: CGFloat, currentDistance: CGFloat,
                                 angleDelta: CGFloat, viewCenter: CGPoint,
                                 rotationEnabled: Bool) -> DisplayTransform {
        let base = start.sanitized
        let ratio = max(1, currentDistance) / max(1, startDistance)
        let scale = min(maxScale, max(minScale, base.scale * ratio))
        let safeAngle = (rotationEnabled && angleDelta.isFinite) ? angleDelta : 0
        let magnitude = abs(safeAngle)
        let effective: CGFloat
        if magnitude <= rotationDeadzone {
            effective = 0
        } else {
            effective = safeAngle > 0
                ? magnitude - rotationDeadzone
                : -(magnitude - rotationDeadzone)
        }
        let rotation = normalizedAngle(base.rotation + effective)
        let offset = CGPoint(x: startMidpoint.x - viewCenter.x - base.pan.width,
                             y: startMidpoint.y - viewCenter.y - base.pan.height)
        let unrotated = rotate(offset, by: -base.rotation)
        let anchor = CGPoint(x: unrotated.x / max(1, base.scale),
                             y: unrotated.y / max(1, base.scale))
        let scaled = CGPoint(x: anchor.x * scale, y: anchor.y * scale)
        let rotated = rotate(scaled, by: rotation)
        let pan = CGSize(width: currentMidpoint.x - viewCenter.x - rotated.x,
                         height: currentMidpoint.y - viewCenter.y - rotated.y)
        return DisplayTransform(scale: scale, rotation: rotation, pan: pan).sanitized
    }

    /// 座標の往復変換と、2本指ジェスチャーのアンカーを検証する。
    func selfCheck(viewport: CGSize, imageSize: CGSize) -> Bool {
        guard Self.fittedSize(viewport: viewport, imageSize: imageSize) != nil else {
            return false
        }
        let checked = sanitized
        let samples = [
            CGPoint(x: 0.1, y: 0.1), CGPoint(x: 0.5, y: 0.5),
            CGPoint(x: 0.9, y: 0.9), CGPoint(x: 0.25, y: 0.75)
        ]
        for normalized in samples {
            guard let point = checked.viewPoint(for: normalized, viewport: viewport,
                                                imageSize: imageSize),
                  let back = checked.normalizedPoint(for: point, viewport: viewport,
                                                     imageSize: imageSize) else {
                return false
            }
            if abs(back.x - normalized.x) > 1e-5 || abs(back.y - normalized.y) > 1e-5 {
                return false
            }
        }
        let far = CGPoint(x: -100_000, y: -100_000)
        if checked.normalizedPoint(for: far, viewport: viewport, imageSize: imageSize) != nil {
            return false
        }

        let normalized = CGPoint(x: 0.6, y: 0.4)
        let start = DisplayTransform(scale: 2, rotation: 0.4, pan: .zero)
        guard let startPoint = start.viewPoint(for: normalized, viewport: viewport,
                                               imageSize: imageSize) else {
            return false
        }
        let target = CGPoint(x: startPoint.x + 40, y: startPoint.y - 25)
        let viewCenter = CGPoint(x: viewport.width / 2, y: viewport.height / 2)
        let result = Self.twoFingerGesture(
            start: start, startMidpoint: startPoint, currentMidpoint: target,
            startDistance: 120, currentDistance: 150, angleDelta: 0.25,
            viewCenter: viewCenter, rotationEnabled: true)
        guard let mapped = result.viewPoint(for: normalized, viewport: viewport,
                                            imageSize: imageSize) else {
            return false
        }
        if abs(mapped.x - target.x) > 1e-4 || abs(mapped.y - target.y) > 1e-4 {
            return false
        }
        if abs(result.scale - 2.5) > 1e-4 {
            return false
        }
        let expectedRotation = Self.normalizedAngle(0.4 + 0.25 - Self.rotationDeadzone)
        if abs(result.rotation - expectedRotation) > 1e-4 {
            return false
        }
        return true
    }

    private static func fittedSize(viewport: CGSize, imageSize: CGSize) -> CGSize? {
        guard viewport.width > 0, viewport.height > 0,
              imageSize.width > 0, imageSize.height > 0 else { return nil }
        let fit = min(viewport.width / imageSize.width, viewport.height / imageSize.height)
        return CGSize(width: imageSize.width * fit, height: imageSize.height * fit)
    }

    private static func rotate(_ point: CGPoint, by angle: CGFloat) -> CGPoint {
        let c = CGFloat(cos(Double(angle)))
        let s = CGFloat(sin(Double(angle)))
        return CGPoint(x: point.x * c - point.y * s,
                       y: point.x * s + point.y * c)
    }
}

struct FoxPenDiagnostic: Identifiable {
    let id = UUID()
    let ok: Bool
    let label: String

    init(ok: Bool, label: String) {
        self.ok = ok
        self.label = label
    }
}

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
    @StateObject private var settings = FoxPenSettings()
    @State private var showSettings = false

    var body: some View {
        GeometryReader { geo in
            ZStack {
                Color.black
                if let image = link.image {
                    Image(uiImage: image)
                        .resizable()
                        .interpolation(settings.config.imageSmoothing ? .high : .none)
                        .scaledToFit()
                        .scaleEffect(link.display.scale)
                        .rotationEffect(.radians(Double(link.display.rotation)))
                        .offset(link.display.pan)
                        .allowsHitTesting(false)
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
                    .allowsHitTesting(false)
                }
                PenLayer(link: link, settings: settings,
                         interactionSerial: link.interactionSerial,
                         onOpenSettings: { showSettings = true })
                    .frame(width: geo.size.width, height: geo.size.height)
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
                if link.needsRetry {
                    VStack {
                        HStack {
                            Spacer()
                            Button("再試行") { link.retryBind() }
                                .font(.system(size: 12, weight: .semibold))
                                .padding(.horizontal, 10)
                                .padding(.vertical, 5)
                                .background(Color.red.opacity(0.8))
                                .foregroundColor(.white)
                                .cornerRadius(8)
                        }
                        Spacer()
                    }
                    .padding(12)
                }
            }
            .frame(width: geo.size.width, height: geo.size.height)
            .clipped()
        }
        .ignoresSafeArea()
        .sheet(isPresented: $showSettings) {
            FoxPenSettingsView(link: link, settings: settings)
                .preferredColorScheme(.dark)
                .presentationDetents([.large])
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
        .onChange(of: scenePhase) { phase in
            UIApplication.shared.isIdleTimerDisabled = (phase == .active)
            if phase == .active {
                link.resume()
            } else {
                link.pause()
            }
        }
    }
}

struct PressureCurveGraph: View {
    let curve: PressureCurve

    var body: some View {
        GeometryReader { geo in
            ZStack {
                RoundedRectangle(cornerRadius: 8)
                    .fill(Color.secondary.opacity(0.12))
                Path { path in
                    for index in 0...60 {
                        let progress = CGFloat(index) / 60
                        let value = CGFloat(curve.map(Double(progress)))
                        let point = CGPoint(x: progress * geo.size.width,
                                            y: (1 - value) * geo.size.height)
                        if index == 0 {
                            path.move(to: point)
                        } else {
                            path.addLine(to: point)
                        }
                    }
                }
                .stroke(Color.accentColor, lineWidth: 2)
            }
        }
        .frame(height: 96)
        .clipShape(RoundedRectangle(cornerRadius: 8))
    }
}

struct PressurePad: UIViewRepresentable {
    let onSample: (Double) -> Void
    let onEnd: () -> Void

    func makeUIView(context: Context) -> PressurePadView {
        let view = PressurePadView()
        view.onSample = onSample
        view.onEnd = onEnd
        return view
    }

    func updateUIView(_ view: PressurePadView, context: Context) {
        view.onSample = onSample
        view.onEnd = onEnd
    }
}

final class PressurePadView: UIView {
    var onSample: ((Double) -> Void)?
    var onEnd: (() -> Void)?
    private var pencil: UITouch?

    override init(frame: CGRect) {
        super.init(frame: frame)
        backgroundColor = .clear
        isMultipleTouchEnabled = true
    }

    required init?(coder: NSCoder) {
        fatalError("init(coder:) has not been implemented")
    }

    override func touchesBegan(_ touches: Set<UITouch>, with event: UIEvent?) {
        guard pencil == nil,
              let touch = touches.first(where: { $0.type == .pencil }) else { return }
        pencil = touch
        emit(touch)
    }

    override func touchesMoved(_ touches: Set<UITouch>, with event: UIEvent?) {
        guard let touch = pencil, touches.contains(touch) else { return }
        for sample in event?.coalescedTouches(for: touch) ?? [touch] {
            emit(sample)
        }
    }

    override func touchesEnded(_ touches: Set<UITouch>, with event: UIEvent?) {
        if let touch = pencil, touches.contains(touch) {
            pencil = nil
            onEnd?()
        }
    }

    override func touchesCancelled(_ touches: Set<UITouch>, with event: UIEvent?) {
        if let touch = pencil, touches.contains(touch) {
            pencil = nil
            onEnd?()
        }
    }

    private func emit(_ touch: UITouch) {
        guard touch.maximumPossibleForce > 0 else { return }
        let value = touch.force / touch.maximumPossibleForce
        onSample?(min(1, max(0, Double(value))))
    }
}

struct PressureTestView: View {
    @ObservedObject var settings: FoxPenSettings
    @Environment(\.dismiss) private var dismiss
    @StateObject private var calibration = PressureCalibration()
    @State private var message: String?

    private var curve: PressureCurve {
        settings.config.pressureCurve
    }

    private var snapshot: PressureSnapshot {
        calibration.snapshot
    }

    private var rangeText: String {
        guard snapshot.sampleCount > 0 else { return "まだありません" }
        return "\(percent(snapshot.minimum))%〜\(percent(snapshot.maximum))%"
    }

    var body: some View {
        NavigationStack {
            GeometryReader { geo in
                VStack(alignment: .leading, spacing: 16) {
                    Text("下の枠の中で Apple Pencil を軽く→強く動かします。観測した最小・最大から反応範囲を自動設定できます。このテストは PC に送られません。USB-C の Apple Pencil など筆圧非対応のペンは、このテストでは値が取れず、描画には設定の固定筆圧を使います。")
                        .font(.footnote)
                        .foregroundStyle(.secondary)
                    if settings.config.fixedPressureOnly {
                        Label("「常に固定筆圧で描く」がオンです。このテストの値はカーブの確認用で、実際の描画には固定筆圧が使われます。", systemImage: "info.circle")
                            .font(.footnote)
                            .foregroundStyle(.orange)
                    }
                    PressurePad(onSample: { calibration.record($0) },
                                onEnd: { calibration.end() })
                        .frame(height: min(max(140, geo.size.height * 0.32), 260))
                        .background(RoundedRectangle(cornerRadius: 10)
                            .fill(Color.accentColor.opacity(0.08)))
                        .overlay(RoundedRectangle(cornerRadius: 10)
                            .stroke(Color.secondary.opacity(0.35), lineWidth: 1)
                            .allowsHitTesting(false))
                        .clipShape(RoundedRectangle(cornerRadius: 10))
                    HStack {
                        Text("観測範囲")
                        Spacer()
                        Text(rangeText)
                            .foregroundStyle(.secondary)
                            .monospacedDigit()
                    }
                    HStack {
                        Text("現在")
                        Spacer()
                        Text("力 \(percent(snapshot.current))% → 送る筆圧 \(percent(curve.map(snapshot.current)))%")
                            .foregroundStyle(.secondary)
                            .monospacedDigit()
                    }
                    ProgressView(value: curve.map(snapshot.current))
                    HStack {
                        Button("この範囲で自動調整") {
                            guard let range = calibration.autoRange else {
                                message = "軽い力から強い力まで、差を 8% 以上つけて試してください。"
                                return
                            }
                            if settings.applyPressureRange(low: range.low, high: range.high) {
                                message = "反応開始 \(percent(range.low))%、最大 \(percent(range.high))% に設定しました。"
                            } else {
                                message = "範囲が不正なため設定できませんでした。"
                            }
                        }
                        .buttonStyle(.borderedProminent)
                        .disabled(snapshot.sampleCount == 0)
                        Spacer()
                        Button("クリア") {
                            calibration.clear()
                            message = nil
                        }
                        .buttonStyle(.bordered)
                        .disabled(snapshot.sampleCount == 0)
                    }
                    if let message = message {
                        Text(message)
                            .font(.footnote)
                            .foregroundStyle(.secondary)
                    }
                    Spacer(minLength: 0)
                }
                .padding()
                .frame(maxWidth: .infinity, maxHeight: .infinity,
                       alignment: .topLeading)
            }
            .navigationTitle("筆圧テスト・自動調整")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button("閉じる") { dismiss() }
                }
            }
        }
    }

    private func percent(_ value: Double) -> Int {
        Int((min(max(value, 0), 1) * 100).rounded())
    }
}

struct FoxPenSettingsView: View {
    @ObservedObject var link: FoxPenLink
    @ObservedObject var settings: FoxPenSettings
    @Environment(\.dismiss) private var dismiss
    @State private var showPressureTest = false
    @State private var diagnostics: [FoxPenDiagnostic] = []

    private var zoomBinding: Binding<CGFloat> {
        Binding(
            get: { link.display.scale },
            set: { link.setZoom($0) })
    }

    private var rotationBinding: Binding<Double> {
        Binding(
            get: { link.display.rotationDegrees },
            set: { link.setRotation(degrees: $0) })
    }

    private var pressureLowBinding: Binding<Double> {
        Binding(
            get: { settings.config.pressureLow },
            set: { settings.setPressureLow($0) })
    }

    private var pressureHighBinding: Binding<Double> {
        Binding(
            get: { settings.config.pressureHigh },
            set: { settings.setPressureHigh($0) })
    }

    private var connectionText: String {
        if link.image != nil { return "接続中" }
        return link.status.isEmpty ? "待機中" : link.status
    }

    private var resolutionText: String {
        guard let size = link.imageSize else { return "—" }
        return "\(Int(size.width))×\(Int(size.height))"
    }

    private var curve: PressureCurve {
        settings.config.pressureCurve
    }

    var body: some View {
        NavigationStack {
            Form {
                Section("表示") {
                    VStack(alignment: .leading, spacing: 4) {
                        HStack {
                            Text("拡大率")
                            Spacer()
                            Text("\(Int((link.display.scale * 100).rounded()))%")
                                .monospacedDigit()
                                .foregroundStyle(.secondary)
                        }
                        Slider(value: zoomBinding, in: 1...DisplayTransform.maxScale)
                    }
                    .disabled(link.image == nil)
                    VStack(alignment: .leading, spacing: 4) {
                        HStack {
                            Text("回転")
                            Spacer()
                            Text("\(Int(link.display.rotationDegrees.rounded()))°")
                                .monospacedDigit()
                                .foregroundStyle(.secondary)
                        }
                        Slider(value: rotationBinding, in: -180...180, step: 1)
                    }
                    .disabled(link.image == nil)
                    Toggle("2本指で拡大・回転・移動", isOn: $settings.config.twoFingerTransform)
                    Toggle("3本指で移動（パン）", isOn: $settings.config.threeFingerPan)
                    Toggle("画像を滑らかに補間", isOn: $settings.config.imageSmoothing)
                    Button("表示をリセット") {
                        link.resetView()
                    }
                    .disabled(link.display.isIdentity)
                    Text("回転・拡大・移動は iPad の表示だけに反映され、PC の画面は変わりません。回転中もペンの座標は PC 側で同じ位置に戻して送ります。")
                        .font(.footnote)
                        .foregroundStyle(.secondary)
                    Text("3本指を動かすと表示を移動します。動かさずに離すと、従来どおり3本指タップ（やり直し）になります。")
                        .font(.footnote)
                        .foregroundStyle(.secondary)
                }

                Section("筆圧調整") {
                    Button {
                        showPressureTest = true
                    } label: {
                        Label("筆圧テスト・自動調整", systemImage: "pencil")
                    }
                    Text("テストの観測範囲から自動で反応範囲を設定できます。下のスライダーとカーブで手動調整もできます。")
                        .font(.footnote)
                        .foregroundStyle(.secondary)
                    PressureCurveGraph(curve: curve)
                    Text("横軸: 押す力 / 縦軸: PC に送る筆圧")
                        .font(.caption)
                        .foregroundStyle(.secondary)
                    VStack(alignment: .leading, spacing: 4) {
                        HStack {
                            Text("カーブ（小さいほど軽い力で太くなる）")
                            Spacer()
                            Text(String(format: "%.2f", settings.config.pressureGamma))
                                .monospacedDigit()
                                .foregroundStyle(.secondary)
                        }
                        Slider(value: $settings.config.pressureGamma, in: 0.3...3.0)
                    }
                    VStack(alignment: .leading, spacing: 4) {
                        HStack {
                            Text("強さ")
                            Spacer()
                            Text("\(percent(settings.config.pressureStrength))%")
                                .monospacedDigit()
                                .foregroundStyle(.secondary)
                        }
                        Slider(value: $settings.config.pressureStrength, in: 0.25...1.0)
                    }
                    VStack(alignment: .leading, spacing: 4) {
                        HStack {
                            Text("反応し始める力")
                            Spacer()
                            Text("\(percent(settings.config.pressureLow))%")
                                .monospacedDigit()
                                .foregroundStyle(.secondary)
                        }
                        Slider(value: pressureLowBinding, in: 0...0.7)
                    }
                    VStack(alignment: .leading, spacing: 4) {
                        HStack {
                            Text("最大になる力")
                            Spacer()
                            Text("\(percent(settings.config.pressureHigh))%")
                                .monospacedDigit()
                                .foregroundStyle(.secondary)
                        }
                        Slider(value: pressureHighBinding, in: 0.1...1.0)
                    }
                    VStack(alignment: .leading, spacing: 4) {
                        HStack {
                            Text("筆圧が取れないペンの強さ")
                            Spacer()
                            Text("\(percent(settings.config.pressureFallback))%")
                                .monospacedDigit()
                                .foregroundStyle(.secondary)
                        }
                        Slider(value: $settings.config.pressureFallback, in: 0.05...1.0)
                    }
                    Toggle("常に固定筆圧で描く（筆圧を使わない）",
                           isOn: $settings.config.fixedPressureOnly)
                    Text("USB-C の Apple Pencil や筆圧を送らない汎用スタイラスでは、筆圧カーブを通さずこの固定値を使います。筆圧の判定が不安定なときは「常に固定筆圧で描く」をオンにします。")
                        .font(.footnote)
                        .foregroundStyle(.secondary)
                    Button("筆圧をリセット") {
                        settings.resetPressure()
                    }
                    Text("自動調整のあと、カーブと強さで好みに合わせられます。PC 側の --gamma も同時に掛かるので、通常は PC 側を 1.0 のままにします。固定筆圧にも PC 側の --gamma が掛かります。")
                        .font(.footnote)
                        .foregroundStyle(.secondary)
                }

                Section("タップ操作") {
                    Toggle("2本指タップで元に戻す（Ctrl+Z）", isOn: $settings.config.twoFingerUndo)
                    Toggle("3本指タップでやり直す（Ctrl+Shift+Z）", isOn: $settings.config.threeFingerRedo)
                    Text("タップは PC の仮想キーボードでショートカットを送ります。PC 側も FoxPen 0.8.0 以降にし、Krita など入力先のウィンドウを前面にしてください。古い PC のままならタップ操作をオフにします。")
                        .font(.footnote)
                        .foregroundStyle(.secondary)
                    Text("タップは小さな指の動きを許容し、表示を動かさずに元に戻す／やり直しを優先します。タップ中に少し表示が動いても、指を離した時点で元の画角へ戻します。拡大・回転・移動は、タップと判定されない程度に指を動かすと実行されます。")
                        .font(.footnote)
                        .foregroundStyle(.secondary)
                }

                Section("汎用スタイラス") {
                    Toggle("1本指でも描く", isOn: $settings.config.genericStylus)
                    Text("Apple Pencil はこの設定に関係なく即時に描けます。汎用スタイラスや、iPadOS が指として届けるペンで描くときはオンにします。オフのときは指を表示操作だけに使います。オンでも2本指の拡大・回転・タップは使えます。描き始めは2本指操作と区別するため少し遅れ、2本目の指を遅れて置くと短い線が残ることがあります。手のひらを置く場合は、下のパームリジェクションをオンにしてください。")
                        .font(.footnote)
                        .foregroundStyle(.secondary)
                }

                Section("パームリジェクション") {
                    Toggle("手のひらを無視する", isOn: $settings.config.palmRejection)
                    VStack(alignment: .leading, spacing: 4) {
                        HStack {
                            Text("手のひら判定サイズ")
                            Spacer()
                            Text("\(Int(settings.config.palmRadius.rounded())) pt")
                                .monospacedDigit()
                                .foregroundStyle(.secondary)
                        }
                        Slider(value: $settings.config.palmRadius, in: 18...60, step: 1)
                            .disabled(!settings.config.palmRejection)
                    }
                    Text("Apple Pencil が触れている間は指の操作を止め、ペンの描画だけを受け付けます。Apple Pencil が離れていれば、大きな接触は手のひらとして無視し、手のひらを画面に置いたままでも2本指の拡大・回転・移動と2本/3本指タップを使えます。汎用スタイラスの1本指描画でも、オンのときは手のひら判定の接触を無視し、描画を続けます。判定サイズを大きくすると手のひらと判定されにくくなります。")
                        .font(.footnote)
                        .foregroundStyle(.secondary)
                }

                Section("フローティングボタン") {
                    HStack {
                        Text("不透明度")
                        Spacer()
                        Text("\(Int((settings.config.buttonOpacity * 100).rounded()))%")
                            .monospacedDigit()
                            .foregroundStyle(.secondary)
                    }
                    Slider(value: $settings.config.buttonOpacity, in: 0.25...1.0)
                    Button("位置を左下に戻す") {
                        settings.resetButtonPosition()
                    }
                    Text("ボタンは指でドラッグして自由に動かせます。")
                        .font(.footnote)
                        .foregroundStyle(.secondary)
                }

                Section("自己診断") {
                    if let message = settings.repairMessage {
                        Label(message, systemImage: "wrench.and.screwdriver")
                            .font(.footnote)
                            .foregroundStyle(.orange)
                    }
                    ForEach(diagnostics) { item in
                        Label(item.label,
                              systemImage: item.ok ? "checkmark.circle.fill"
                                                   : "exclamationmark.triangle.fill")
                            .foregroundStyle(item.ok ? Color.green : Color.orange)
                    }
                    Button("自己診断を再実行") {
                        runSelfCheck()
                    }
                    Button("設定を検証して修復") {
                        settings.repairNow()
                        runSelfCheck()
                    }
                    Text("設定値は起動時に検査し、不正値は自動修復します。表示変換と筆圧カーブは有限性・範囲・往復変換を確認します。")
                        .font(.footnote)
                        .foregroundStyle(.secondary)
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
            .onAppear {
                runSelfCheck()
            }
            .fullScreenCover(isPresented: $showPressureTest) {
                PressureTestView(settings: settings)
                    .preferredColorScheme(.dark)
            }
        }
    }

    private func runSelfCheck() {
        diagnostics = [
            FoxPenDiagnostic(ok: settings.config.sanitized().repairs.isEmpty,
                             label: "設定値"),
            FoxPenDiagnostic(ok: settings.config.pressureCurve.selfCheck(),
                             label: "筆圧カーブ"),
            FoxPenDiagnostic(ok: link.displaySelfCheck(),
                             label: "表示変換（回転・拡大・座標）")
        ]
    }

    private func percent(_ value: Double) -> Int {
        Int((min(max(value, 0), 1) * 100).rounded())
    }
}

/// ペンは描画用に、指はピンチ・回転・パン・タップに使う透明な層。
struct PenLayer: UIViewRepresentable {
    let link: FoxPenLink
    let settings: FoxPenSettings
    let interactionSerial: Int
    let onOpenSettings: () -> Void

    func makeUIView(context: Context) -> PenView {
        let view = PenView()
        view.link = link
        view.settings = settings
        view.interactionSerial = interactionSerial
        view.onOpenSettings = onOpenSettings
        view.backgroundColor = .clear
        view.isMultipleTouchEnabled = true
        view.prepareForDisplay()
        return view
    }

    func updateUIView(_ view: PenView, context: Context) {
        view.link = link
        view.settings = settings
        view.onOpenSettings = onOpenSettings
        if view.interactionSerial != interactionSerial {
            view.interactionSerial = interactionSerial
            view.resetInteractionState()
        }
        view.settingsDidChange()
    }
}

/// 設定ボタン。SwiftUI のジェスチャーで指のタッチを奪わないよう、
/// 入力ビューの子として UIKit 側に置く。
final class SettingsGearButton: UIView {
    var onTap: (() -> Void)?
    var onDrop: ((CGPoint) -> Void)?

    private let gear = UIImageView()
    private var trackingTouch: UITouch?
    private var startCenter = CGPoint.zero
    private var startPoint = CGPoint.zero
    private var moved = false
    private(set) var isTracking = false
    private(set) var isDragging = false

    override init(frame: CGRect) {
        super.init(frame: frame)
        isMultipleTouchEnabled = false
        backgroundColor = UIColor.black.withAlphaComponent(0.62)
        layer.cornerRadius = min(frame.width, frame.height) / 2
        layer.borderWidth = 2
        layer.borderColor = UIColor.systemBlue.withAlphaComponent(0.9).cgColor
        layer.shadowColor = UIColor.black.cgColor
        layer.shadowOpacity = 0.45
        layer.shadowRadius = 8
        layer.shadowOffset = CGSize(width: 0, height: 2)
        gear.image = UIImage(systemName: "gearshape.fill",
                             withConfiguration: UIImage.SymbolConfiguration(
                                 pointSize: 22, weight: .semibold))
        gear.tintColor = UIColor.white.withAlphaComponent(0.92)
        gear.contentMode = .scaleAspectFit
        gear.isUserInteractionEnabled = false
        addSubview(gear)
        isAccessibilityElement = true
        accessibilityTraits = .button
        accessibilityLabel = "FoxPen 設定"
        accessibilityHint = "タップで設定を開く。ドラッグで移動"
    }

    required init?(coder: NSCoder) {
        fatalError("init(coder:) has not been implemented")
    }

    override func layoutSubviews() {
        super.layoutSubviews()
        gear.frame = bounds.insetBy(dx: 16, dy: 16)
        layer.shadowPath = UIBezierPath(ovalIn: bounds).cgPath
    }

    override func point(inside point: CGPoint, with event: UIEvent?) -> Bool {
        let radius = min(bounds.width, bounds.height) / 2
        guard radius > 0 else { return false }
        let dx = point.x - bounds.midX
        let dy = point.y - bounds.midY
        return dx * dx + dy * dy <= radius * radius
    }

    override func touchesBegan(_ touches: Set<UITouch>, with event: UIEvent?) {
        guard let touch = touches.first(where: { $0.type == .direct }) else {
            return
        }
        trackingTouch = touch
        startCenter = center
        if let parent = superview {
            startPoint = touch.location(in: parent)
        }
        moved = false
        isTracking = true
        isDragging = false
        transform = CGAffineTransform(scaleX: 0.94, y: 0.94)
    }

    override func touchesMoved(_ touches: Set<UITouch>, with event: UIEvent?) {
        guard let touch = trackingTouch,
              touches.contains(where: { $0 === touch }),
              let parent = superview else { return }
        let current = touch.location(in: parent)
        let dx = current.x - startPoint.x
        let dy = current.y - startPoint.y
        if !moved, dx * dx + dy * dy > 9 {
            moved = true
            isDragging = true
        }
        if moved {
            center = CGPoint(x: startCenter.x + dx, y: startCenter.y + dy)
        }
    }

    override func touchesEnded(_ touches: Set<UITouch>, with event: UIEvent?) {
        guard let touch = trackingTouch,
              touches.contains(where: { $0 === touch }) else { return }
        let shouldTap = !moved
        let dropCenter = center
        finishTracking()
        if shouldTap {
            onTap?()
        } else {
            onDrop?(dropCenter)
        }
    }

    override func touchesCancelled(_ touches: Set<UITouch>, with event: UIEvent?) {
        center = startCenter
        finishTracking()
    }

    override func accessibilityActivate() -> Bool {
        onTap?()
        return true
    }

    private func finishTracking() {
        trackingTouch = nil
        isTracking = false
        isDragging = false
        transform = .identity
    }
}

final class PenView: UIView {
    weak var link: FoxPenLink?
    var settings: FoxPenSettings?
    var interactionSerial = 0
    var onOpenSettings: (() -> Void)?

    private var pen: UITouch?
    private var last = CGPoint.zero
    private let settingsButton = SettingsGearButton(
        frame: CGRect(x: 0, y: 0, width: 54, height: 54))
    private var settingsButtonInstalled = false

    private var genericTouch: UITouch?
    private var genericLast = CGPoint.zero
    private var genericCandidate: UITouch?
    private var genericSamples: [(point: CGPoint, pressure: Double)] = []
    private var genericStartWork: DispatchWorkItem?
    private var genericStartGeneration = 0

    private var fingers: [UITouch] = []
    private var palmTouches = Set<UITouch>()
    private var fingerStarts: [UITouch: CGPoint] = [:]
    private var firstFingerAt: TimeInterval = 0
    private var maxFingers = 0
    private var gestureMoved = false
    private var transformActive = false
    private var transformBasisReady = false
    private var transformSuppressed = false
    private var transformStart = DisplayTransform()
    private var transformStartDistance: CGFloat = 1
    private var transformStartMidpoint = CGPoint.zero
    private var transformStartAngle: CGFloat = 0
    private var transformCanRotate = false
    private var transformFingerCount = 0
    private var sequenceStartDisplay = DisplayTransform()

    /// 1本指描画を始めるまでの待ち時間。2本指操作との誤判定を減らす。
    private static let genericStartDelay = DispatchTimeInterval.milliseconds(80)
    /// 二本指・三本指の表示操作を始めるまでの小さな遊び（pt）。
    private static let transformMotionSlop: CGFloat = 5
    /// タップと判断する許容範囲。これを超えて動かしたら表示操作を優先する。
    private static let tapDistanceSlop: CGFloat = 8
    private static let tapRotationSlop: CGFloat = 0.07

    private var config: FoxPenConfig {
        settings?.config ?? FoxPenConfig()
    }

    func prepareForDisplay() {
        guard !settingsButtonInstalled else { return }
        settingsButtonInstalled = true
        settingsButton.onTap = { [weak self] in self?.onOpenSettings?() }
        settingsButton.onDrop = { [weak self] center in
            self?.moveSettingsButton(to: center)
        }
        addSubview(settingsButton)
        positionSettingsButton()
    }

    /// 設定が変わったとき。1本指描画を切ったら進行中の指入力を終える。
    func settingsDidChange() {
        positionSettingsButton()
        guard !config.genericStylus else { return }
        cancelGenericCandidate()
        endGenericTouch()
    }

    private func positionSettingsButton() {
        guard settingsButtonInstalled, !settingsButton.isTracking,
              bounds.width > 0, bounds.height > 0 else { return }
        let cfg = config
        settingsButton.center = CGPoint(
            x: bounds.width * CGFloat(cfg.buttonX),
            y: bounds.height * CGFloat(cfg.buttonY))
        settingsButton.alpha = CGFloat(cfg.buttonOpacity)
    }

    private func moveSettingsButton(to center: CGPoint) {
        guard bounds.width > 0, bounds.height > 0 else { return }
        let x = min(0.93, max(0.07, Double(center.x / bounds.width)))
        let y = min(0.93, max(0.07, Double(center.y / bounds.height)))
        var next = config
        next.buttonX = x
        next.buttonY = y
        settings?.config = next
        positionSettingsButton()
    }

    override func layoutSubviews() {
        super.layoutSubviews()
        positionSettingsButton()
        let size = bounds.size
        guard size.width > 0, size.height > 0 else { return }
        if link?.updateViewport(size) ?? false {
            DispatchQueue.main.async { [weak self] in self?.link?.clampTransform() }
        }
    }

    override func touchesBegan(_ touches: Set<UITouch>, with event: UIEvent?) {
        clearInactivePenIfNeeded()
        var startedPen = false
        if pen == nil,
           let touch = touches.first(where: { $0.type == .pencil }),
           point(touch) != nil {
            cancelGenericCandidate()
            endGenericTouch()
            pen = touch
            startedPen = true
            emit(touch)
        }
        if startedPen {
            cancelFingerGesture()
        }
        fingerBegan(touches)
    }

    override func touchesMoved(_ touches: Set<UITouch>, with event: UIEvent?) {
        clearInactivePenIfNeeded()
        if let touch = pen, touches.contains(touch) {
            for sample in event?.coalescedTouches(for: touch) ?? [touch] {
                if pen == nil { break }
                emit(sample)
            }
        }
        fingerMoved(touches)
    }

    override func touchesEnded(_ touches: Set<UITouch>, with event: UIEvent?) {
        clearInactivePenIfNeeded()
        if let touch = pen, touches.contains(touch) { lift() }
        if let touch = genericTouch, touches.contains(touch) { endGenericTouch() }
        if let touch = genericCandidate, touches.contains(touch) { cancelGenericCandidate() }
        fingerEnded(touches)
    }

    override func touchesCancelled(_ touches: Set<UITouch>, with event: UIEvent?) {
        clearInactivePenIfNeeded()
        if let touch = pen, touches.contains(touch) { lift() }
        if let touch = genericTouch, touches.contains(touch) { endGenericTouch() }
        if let touch = genericCandidate, touches.contains(touch) { cancelGenericCandidate() }
        fingerCancelled(touches)
    }

    /// 接続が切れたりアプリが背面に回ったときに、古いタッチを残さない。
    func resetInteractionState() {
        pen = nil
        palmTouches.removeAll()
        cancelGenericCandidate()
        endGenericTouch(sendLift: false)
        resetFingerTracking()
    }

    /// Pencil の終了イベントを取りこぼしても、次の指入力で古い状態を残さない。
    private func clearInactivePenIfNeeded() {
        guard let current = pen else { return }
        if current.phase == .ended || current.phase == .cancelled
            || current.window == nil {
            pen = nil
            link?.sendLift(last)
        }
    }

    // MARK: 指とパーム

    private func fingerBegan(_ touches: Set<UITouch>) {
        let direct = touches.filter { $0.type == .direct }
        guard !direct.isEmpty else { return }
        if pen != nil {
            cancelFingerGesture()
            return
        }
        let cfg = config
        let all = uniqueTouches(fingers + Array(palmTouches) + direct)
        var newPalms: Set<UITouch> = []
        var rescued: [UITouch] = []
        if cfg.palmRejection {
            let classified = palmCandidates(for: all)
            newPalms = Set(direct.filter { classified.contains($0) })
            for touch in newPalms {
                palmTouches.insert(touch)
            }
            // すでに指として扱っている接触は、ジェスチャーの途中で
            // 手のひらへ変わらない。最初の指が判定で残った場合だけ救済する。
            if fingers.isEmpty {
                rescued = palmTouches.filter { touch in
                    isActiveDirect(touch)
                        && all.contains(where: { $0 === touch })
                        && !classified.contains(touch)
                }
                for touch in rescued {
                    palmTouches.remove(touch)
                }
            }
        }
        let usable = uniqueTouches(rescued
            + direct.filter { !newPalms.contains($0) })
        guard !usable.isEmpty else { return }

        if fingers.isEmpty { startFingerSequence() }
        for touch in usable where !fingers.contains(where: { $0 === touch }) {
            fingers.append(touch)
            fingerStarts[touch] = touch.location(in: self)
        }
        maxFingers = max(maxFingers, fingers.count)
        if pen != nil { transformSuppressed = true }

        if fingers.count > 1 {
            cancelGenericCandidate()
            endGenericTouch()
        }
        prepareTransformForCurrentFingers()

        if fingers.count == 1, maxFingers == 1, pen == nil,
           cfg.genericStylus, genericTouch == nil, genericCandidate == nil {
            scheduleGenericStart(for: fingers[0])
        }
    }

    private func startFingerSequence() {
        firstFingerAt = Date().timeIntervalSinceReferenceDate
        sequenceStartDisplay = link?.display ?? DisplayTransform()
        maxFingers = 0
        gestureMoved = false
        transformSuppressed = pen != nil
        invalidateTransformBasis()
    }

    private func beginTransform() {
        invalidateTransformBasis()
        guard pen == nil, !transformSuppressed,
              let link = link, link.image != nil else { return }
        if fingers.count == 2, config.twoFingerTransform {
            let first = fingers[0].location(in: self)
            let second = fingers[1].location(in: self)
            let firstDistance = distance(first, second)
            transformStart = link.display
            transformStartDistance = max(1, firstDistance)
            transformStartMidpoint = CGPoint(x: (first.x + second.x) / 2,
                                             y: (first.y + second.y) / 2)
            transformStartAngle = angle(first, second)
            transformCanRotate = firstDistance > 12
            transformFingerCount = 2
            transformBasisReady = true
        } else if fingers.count == 3, config.threeFingerPan,
                  let center = centroid(of: fingers) {
            transformStart = link.display
            transformStartMidpoint = center
            transformStartDistance = 1
            transformStartAngle = 0
            transformCanRotate = false
            transformFingerCount = 3
            transformBasisReady = true
        }
    }

    private func prepareTransformForCurrentFingers() {
        invalidateTransformBasis()
        guard pen == nil, !transformSuppressed else { return }
        if fingers.count == 2, config.twoFingerTransform {
            beginTransform()
        } else if fingers.count == 3, config.threeFingerPan {
            beginTransform()
        }
    }

    private func invalidateTransformBasis() {
        transformActive = false
        transformBasisReady = false
        transformFingerCount = 0
        transformCanRotate = false
    }

    private func centroid(of touches: [UITouch]) -> CGPoint? {
        guard !touches.isEmpty else { return nil }
        var x: CGFloat = 0
        var y: CGFloat = 0
        for touch in touches {
            let point = touch.location(in: self)
            x += point.x
            y += point.y
        }
        return CGPoint(x: x / CGFloat(touches.count),
                       y: y / CGFloat(touches.count))
    }

    private func fingerMoved(_ touches: Set<UITouch>) {
        let direct = touches.filter { $0.type == .direct }
        guard !direct.isEmpty, !fingers.isEmpty else { return }
        if pen != nil {
            cancelFingerGesture()
            return
        }
        let cfg = config

        if let candidate = genericCandidate,
           let touch = direct.first(where: { $0 === candidate }) {
            if let samplePoint = point(touch) {
                genericSamples.append((point: samplePoint,
                                       pressure: pressureValue(for: touch)))
            } else {
                cancelGenericCandidate()
            }
        }
        if let generic = genericTouch,
           let touch = direct.first(where: { $0 === generic }) {
            emitGeneric(touch)
        }

        for touch in direct where fingers.contains(where: { $0 === touch }) {
            guard let start = fingerStarts[touch] else { continue }
            let current = touch.location(in: self)
            let dx = current.x - start.x
            let dy = current.y - start.y
            if dx * dx + dy * dy
                > Self.tapDistanceSlop * Self.tapDistanceSlop {
                gestureMoved = true
            }
        }
        var thresholdReached = false
        if fingers.count == 2, transformBasisReady, transformFingerCount == 2 {
            let first = fingers[0].location(in: self)
            let second = fingers[1].location(in: self)
            let currentDistance = distance(first, second)
            let currentMidpoint = CGPoint(x: (first.x + second.x) / 2,
                                          y: (first.y + second.y) / 2)
            let spreadDelta = abs(currentDistance - transformStartDistance)
            let midpointDelta = distance(currentMidpoint, transformStartMidpoint)
            let spread = spreadDelta > Self.transformMotionSlop
            let moved = midpointDelta > Self.transformMotionSlop
            let delta = DisplayTransform.normalizedAngle(angle(first, second)
                - transformStartAngle)
            let rotated = transformCanRotate
                && abs(delta) > DisplayTransform.rotationDeadzone
            thresholdReached = spread || moved || rotated
            if spreadDelta > Self.tapDistanceSlop
                || midpointDelta > Self.tapDistanceSlop
                || (transformCanRotate && abs(delta) > Self.tapRotationSlop) {
                gestureMoved = true
            }
        } else if fingers.count == 3, transformBasisReady,
                  transformFingerCount == 3,
                  let center = centroid(of: fingers) {
            let moved = distance(center, transformStartMidpoint)
            thresholdReached = moved > Self.transformMotionSlop
            if moved > Self.tapDistanceSlop { gestureMoved = true }
        }

        if fingers.count == 2 {
            guard cfg.twoFingerTransform, !transformSuppressed,
                  let link = link, link.image != nil else {
                transformActive = false
                return
            }
            guard transformBasisReady, transformFingerCount == 2 else { return }
            if !transformActive {
                guard thresholdReached else { return }
                transformActive = true
            }
            applyTransform(link)
        } else if fingers.count == 3 {
            guard cfg.threeFingerPan, !transformSuppressed,
                  let link = link, link.image != nil else {
                transformActive = false
                return
            }
            guard transformBasisReady, transformFingerCount == 3,
                  let center = centroid(of: fingers) else { return }
            if !transformActive {
                guard distance(center, transformStartMidpoint)
                    > Self.transformMotionSlop else { return }
                transformActive = true
            }
            applyPan(link)
        } else {
            transformActive = false
            return
        }
    }

    private func applyTransform(_ link: FoxPenLink) {
        guard fingers.count == 2 else { return }
        let first = fingers[0].location(in: self)
        let second = fingers[1].location(in: self)
        let midpoint = CGPoint(x: (first.x + second.x) / 2,
                               y: (first.y + second.y) / 2)
        let currentDistance = distance(first, second)
        let angleDelta = DisplayTransform.normalizedAngle(angle(first, second)
            - transformStartAngle)
        let next = DisplayTransform.twoFingerGesture(
            start: transformStart,
            startMidpoint: transformStartMidpoint,
            currentMidpoint: midpoint,
            startDistance: transformStartDistance,
            currentDistance: currentDistance,
            angleDelta: transformCanRotate ? angleDelta : 0,
            viewCenter: CGPoint(x: bounds.midX, y: bounds.midY),
            rotationEnabled: transformCanRotate)
        link.setDisplay(next)
    }

    private func applyPan(_ link: FoxPenLink) {
        guard fingers.count == 3, transformFingerCount == 3,
              let center = centroid(of: fingers) else { return }
        var next = transformStart
        next.pan.width += center.x - transformStartMidpoint.x
        next.pan.height += center.y - transformStartMidpoint.y
        link.setDisplay(next)
    }

    private func uniqueTouches(_ touches: [UITouch]) -> [UITouch] {
        var result: [UITouch] = []
        result.reserveCapacity(touches.count)
        for touch in touches where !result.contains(where: { $0 === touch }) {
            result.append(touch)
        }
        return result
    }

    private func isActiveDirect(_ touch: UITouch) -> Bool {
        guard touch.type == .direct else { return false }
        switch touch.phase {
        case .began, .moved, .stationary:
            return true
        default:
            return false
        }
    }

    /// 指と手のひらを、接触半径の絶対値と相対値で分類する。
    /// 指の接触半径が設定値を超えていても、同じくらいの大きさの接触が
    /// 複数あれば指として扱い、二本指・三本指の操作を止めない。
    private func palmCandidates(for touches: [UITouch]) -> Set<UITouch> {
        guard config.palmRejection else { return [] }
        let active = uniqueTouches(touches).filter { isActiveDirect($0) }
        guard !active.isEmpty else { return [] }
        let limit = Double(config.palmRadius)
        let radii = active.map { Double($0.majorRadius) }
        let large = active.filter { Double($0.majorRadius) > limit }
        guard !large.isEmpty, let smallest = radii.min() else { return [] }
        if active.count == 1 { return Set(large) }
        if large.count == active.count {
            let cutoff = max(limit, smallest * 1.35)
            return Set(active.filter { Double($0.majorRadius) > cutoff })
        }
        return Set(large)
    }

    private func fingerEnded(_ touches: Set<UITouch>) {
        let direct = touches.filter { $0.type == .direct }
        guard !direct.isEmpty else { return }
        var removedFinger = false
        for touch in direct {
            palmTouches.remove(touch)
            if fingers.contains(where: { $0 === touch }) {
                removedFinger = true
                fingers.removeAll { $0 === touch }
                fingerStarts.removeValue(forKey: touch)
            }
        }
        if removedFinger {
            if fingers.isEmpty {
                finishFingers()
            } else {
                prepareTransformForCurrentFingers()
            }
        }
    }

    private func fingerCancelled(_ touches: Set<UITouch>) {
        let direct = touches.filter { $0.type == .direct }
        guard !direct.isEmpty else { return }
        for touch in direct {
            palmTouches.remove(touch)
            fingers.removeAll { $0 === touch }
            fingerStarts.removeValue(forKey: touch)
        }
        gestureMoved = true
        invalidateTransformBasis()
        if fingers.isEmpty { resetFingerTracking() }
    }

    private func cancelFingerGesture() {
        cancelGenericCandidate()
        endGenericTouch()
        fingers.removeAll()
        fingerStarts.removeAll()
        palmTouches.removeAll()
        firstFingerAt = 0
        maxFingers = 0
        gestureMoved = true
        transformSuppressed = pen != nil
        invalidateTransformBasis()
    }

    private func finishFingers() {
        let cfg = config
        let elapsed = Date().timeIntervalSinceReferenceDate - firstFingerAt
        let suppressed = pen != nil
        let isTap = !suppressed && !gestureMoved && elapsed < 0.7
            && (maxFingers == 2 || maxFingers == 3)
        if isTap {
            // タップの間だけ少し表示が動いていた場合も、元の画角へ戻す。
            link?.setDisplay(sequenceStartDisplay)
            if maxFingers == 2, cfg.twoFingerUndo {
                link?.sendUndo()
            } else if maxFingers == 3, cfg.threeFingerRedo {
                link?.sendRedo()
            }
        }
        resetFingerTracking()
    }

    private func resetFingerTracking() {
        cancelGenericCandidate()
        endGenericTouch()
        fingers.removeAll()
        fingerStarts.removeAll()
        firstFingerAt = 0
        maxFingers = 0
        gestureMoved = false
        transformSuppressed = false
        sequenceStartDisplay = DisplayTransform()
        invalidateTransformBasis()
    }

    // MARK: 汎用スタイラス（1本指描画）

    /// 1本指の接触をいったん保留し、2本目の指が来なければ描き始める。
    private func scheduleGenericStart(for touch: UITouch) {
        guard genericTouch == nil, genericCandidate == nil,
              config.genericStylus, pen == nil,
              let samplePoint = point(touch) else { return }
        genericCandidate = touch
        genericSamples = [(point: samplePoint, pressure: pressureValue(for: touch))]
        genericStartGeneration &+= 1
        let generation = genericStartGeneration
        let work = DispatchWorkItem { [weak self, weak touch] in
            guard let self = self, let touch = touch else { return }
            guard generation == self.genericStartGeneration,
                  self.genericCandidate === touch else { return }
            guard self.config.genericStylus, self.pen == nil,
                  self.fingers.count == 1, self.maxFingers == 1,
                  self.fingers[0] === touch else {
                if generation == self.genericStartGeneration {
                    self.cancelGenericCandidate()
                }
                return
            }
            self.startGenericStroke(for: touch)
        }
        genericStartWork = work
        DispatchQueue.main.asyncAfter(deadline: .now() + Self.genericStartDelay,
                                      execute: work)
    }

    private func cancelGenericCandidate() {
        genericStartGeneration &+= 1
        genericStartWork?.cancel()
        genericStartWork = nil
        genericCandidate = nil
        genericSamples.removeAll(keepingCapacity: true)
    }

    private func startGenericStroke(for touch: UITouch) {
        let samples = genericSamples
        cancelGenericCandidate()
        guard !samples.isEmpty else { return }
        genericTouch = touch
        gestureMoved = true
        for sample in samples {
            genericLast = sample.point
            link?.sendPoint(sample.point, pressure: CGFloat(sample.pressure))
        }
    }

    private func emitGeneric(_ touch: UITouch) {
        guard genericTouch === touch else { return }
        guard let point = point(touch) else {
            endGenericTouch()
            return
        }
        genericLast = point
        link?.sendPoint(point, pressure: CGFloat(pressureValue(for: touch)))
    }

    private func endGenericTouch(sendLift: Bool = true) {
        guard genericTouch != nil else { return }
        genericTouch = nil
        if sendLift { link?.sendLift(genericLast) }
    }

    /// 筆圧が取れないペンは固定値。固定筆圧モードでは常に固定値を使う。
    private func pressureValue(for touch: UITouch) -> Double {
        let fallback = min(max(config.pressureFallback, 0), 1)
        guard !config.fixedPressureOnly,
              touch.maximumPossibleForce > 0 else {
            return fallback
        }
        let raw = Double(touch.force / touch.maximumPossibleForce)
        guard raw.isFinite else { return fallback }
        return config.pressureCurve.map(min(max(raw, 0), 1))
    }

    private func distance(_ first: CGPoint, _ second: CGPoint) -> CGFloat {
        let dx = second.x - first.x
        let dy = second.y - first.y
        return CGFloat(sqrt(Double(dx * dx + dy * dy)))
    }

    private func angle(_ first: CGPoint, _ second: CGPoint) -> CGFloat {
        CGFloat(atan2(Double(second.y - first.y), Double(second.x - first.x)))
    }

    private func point(_ touch: UITouch) -> CGPoint? {
        guard let link = link, let size = link.imageSize else { return nil }
        return link.display.normalizedPoint(for: touch.preciseLocation(in: self),
                                            viewport: bounds.size, imageSize: size)
    }

    private func emit(_ touch: UITouch) {
        guard let point = point(touch) else { lift(); return }
        last = point
        link?.sendPoint(point, pressure: CGFloat(pressureValue(for: touch)))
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
    @Published var display = DisplayTransform()
    @Published private(set) var interactionSerial = 0

    private var listener: NWListener?
    private var peer: NWConnection?
    private var authCode = ""
    private var buffer = Data()
    private var expected = 0
    private var last = CGPoint.zero
    private var attempts = 0
    private var viewport = CGSize.zero
    private var retryWork: DispatchWorkItem?
    private var retryGeneration = 0
    private var autoRetryDelay: TimeInterval = 2
    private var listeningEnabled = false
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

    func setDisplay(_ candidate: DisplayTransform) {
        let next = candidate.clamped(viewport: viewport, imageSize: imageSize)
        if display != next { display = next }
    }

    func setZoom(_ scale: CGFloat) {
        var next = display
        next.scale = scale
        setDisplay(next)
    }

    func setRotation(degrees: Double) {
        var next = display
        next.rotation = CGFloat(degrees * .pi / 180)
        setDisplay(next)
    }

    func clampTransform() {
        setDisplay(display)
    }

    func resetView() {
        setDisplay(DisplayTransform())
    }

    func displaySelfCheck() -> Bool {
        let size = imageSize ?? CGSize(width: 1600, height: 900)
        let view = viewport.width > 0 && viewport.height > 0
            ? viewport : CGSize(width: 1200, height: 800)
        return display.selfCheck(viewport: view, imageSize: size)
    }

    private func invalidateInteraction() {
        interactionSerial &+= 1
    }

    /// 待受を張る。USB は usbmuxd が端末の 127.0.0.1 へ中継する。
    func startListener() {
        guard listeningEnabled else { return }
        retryWork?.cancel()
        retryWork = nil
        retryGeneration &+= 1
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
            server.stateUpdateHandler = { [weak self, weak server] state in
                guard let self = self, let server = server,
                      self.listener === server else { return }
                switch state {
                case .ready:
                    self.needsRetry = false
                    self.attempts = 0
                    self.autoRetryDelay = 2
                    if self.peer == nil {
                        self.status = "USB 待機中（\(port) 番）"
                    }
                case .failed(let error):
                    self.listener = nil
                    server.cancel()
                    if self.attempts < self.portCount - 1 {
                        self.attempts += 1
                        self.status = "待受を準備中…（\(self.basePort + self.attempts) 番）"
                        self.scheduleListenerStart(after: 0.5, resetAttempts: false)
                    } else {
                        self.needsRetry = true
                        self.status = "49321〜49330 番が全部塞がっています"
                            + "（\(error.localizedDescription)）。自動で再試行します。"
                        let delay = self.autoRetryDelay
                        self.autoRetryDelay = min(30, self.autoRetryDelay * 2)
                        self.scheduleListenerStart(after: delay, resetAttempts: true)
                    }
                default:
                    break
                }
            }
            server.newConnectionHandler = { [weak self] conn in self?.accept(conn) }
            server.start(queue: .main)
        } catch {
            needsRetry = true
            status = "待受を準備できません（\(error.localizedDescription)）。自動で再試行します。"
            let delay = autoRetryDelay
            autoRetryDelay = min(30, autoRetryDelay * 2)
            scheduleListenerStart(after: delay, resetAttempts: true)
        }
    }

    private func scheduleListenerStart(after delay: TimeInterval, resetAttempts: Bool) {
        retryWork?.cancel()
        retryGeneration &+= 1
        let generation = retryGeneration
        let work = DispatchWorkItem { [weak self] in
            guard let self = self, self.retryGeneration == generation,
                  self.listeningEnabled else { return }
            self.retryWork = nil
            if resetAttempts { self.attempts = 0 }
            self.startListener()
        }
        retryWork = work
        DispatchQueue.main.asyncAfter(deadline: .now() + delay, execute: work)
    }

    /// 前面から外れたら待受も接続も手放す。戻ったときにきれいに張り直す。
    func pause() {
        listeningEnabled = false
        retryWork?.cancel()
        retryWork = nil
        retryGeneration &+= 1
        listener?.cancel()
        listener = nil
        attempts = 0
        needsRetry = false
        autoRetryDelay = 2
        if let current = peer {
            peer = nil
            current.cancel()
        }
        invalidateInteraction()
        awaitingAuth = false
        authCode = ""
        image = nil
        buffer.removeAll(keepingCapacity: true)
        expected = 0
        status = "USB 待機中"
    }

    /// 前面に戻ったら張り直す。既に張ってあれば何もしない。
    func resume() {
        listeningEnabled = true
        guard listener == nil else { return }
        attempts = 0
        needsRetry = false
        autoRetryDelay = 2
        status = "USB 待機中"
        startListener()
    }

    func retryBind() {
        listeningEnabled = true
        attempts = 0
        needsRetry = false
        autoRetryDelay = 2
        status = "待受を準備中…（1）"
        startListener()
    }

    private func accept(_ connection: NWConnection) {
        // 前の PC が残した接続があっても、新しい接続で置き換える。
        // そうしないと、PC を再起動したときに待受が塞がったままになる。
        invalidateInteraction()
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
        invalidateInteraction()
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
                guard let picture = UIImage(data: self.buffer),
                      picture.size.width > 0, picture.size.height > 0 else {
                    self.reset(connection)
                    return
                }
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
