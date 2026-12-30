import SwiftUI
import Network
import UIKit
import Darwin
import Foundation
import QuartzCore

let foxPenVersion = "0.15.0"

// FoxPen 0.15.0 — USB mirror only.
// Supports every iPad with iPadOS 16 or later.
// Wi-Fi and extended display (a second output) were prototyped in 0.5 and removed in 0.6.
// The screen is rendered in SwiftUI; only pen input is captured by a transparent UIView.
// The direct UIKit hosting used in 0.5.1 hit an AppPreviewHost assertion and crashed
// in Swift Playgrounds' App Preview, so it is not used.
//
// On iPadOS 27, Swift Playgrounds can leave the App Preview on the right black
// ("Preview paused"). Run this app full screen with the Play button (▶), not in App Preview.

// MARK: - Pressure curve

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

    /// Checks that inputs from 0 to 1 produce finite, monotonic, in-range values.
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

// MARK: - Settings

struct FoxPenConfig: Equatable {
    var buttonX: Double = 0.085
    var buttonY: Double = 0.86
    var kritaBarX: Double = 0.5
    var kritaBarY: Double = 0.86
    var buttonOpacity: Double = 0.85
    var imageSmoothing: Bool = true
    var twoFingerTransform: Bool = true
    var threeFingerPan: Bool = true
    var twoFingerUndo: Bool = true
    var threeFingerRedo: Bool = true
    var palmRejection: Bool = true
    var palmRadius: Double = 30.0
    /// Use a generic stylus or a single finger for drawing. Apple Pencil always draws immediately.
    var genericStylus: Bool = false
    var pressureLow: Double = 0.0
    var pressureHigh: Double = 1.0
    var pressureGamma: Double = 1.0
    var pressureStrength: Double = 1.0
    /// Fixed pressure sent for pens that do not report force.
    var pressureFallback: Double = 0.5
    /// Ignore pressure even when maximumPossibleForce > 0 (for pens without pressure or unstable force).
    var fixedPressureOnly: Bool = false

    var pressureCurve: PressureCurve {
        PressureCurve(low: pressureLow, high: pressureHigh,
                      gamma: pressureGamma, strength: pressureStrength)
    }

    /// Validates saved values for range and finiteness. Returns the names of repaired fields.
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

        fix(&next.buttonX, 0.07...0.93, fallback: 0.085, label: "Button position")
        fix(&next.buttonY, 0.07...0.93, fallback: 0.86, label: "Button position")
        fix(&next.kritaBarX, 0...1, fallback: 0.5, label: "Krita bar position")
        fix(&next.kritaBarY, 0...1, fallback: 0.86, label: "Krita bar position")
        fix(&next.buttonOpacity, 0.25...1.0, fallback: 0.85, label: "Button opacity")
        fix(&next.palmRadius, 18...60, fallback: 30, label: "Palm detection size")
        fix(&next.pressureLow, 0...0.7, fallback: 0, label: "Minimum pressure")
        fix(&next.pressureHigh, 0.1...1.0, fallback: 1, label: "Maximum pressure")
        fix(&next.pressureGamma, 0.3...3.0, fallback: 1, label: "Pressure curve")
        fix(&next.pressureStrength, 0.25...1.0, fallback: 1, label: "Pressure strength")
        fix(&next.pressureFallback, 0.05...1.0, fallback: 0.5,
            label: "Pressure for pens without force")
        if next.pressureHigh < next.pressureLow + 0.08 {
            next.pressureHigh = min(1, next.pressureLow + 0.08)
            if !repairs.contains("Pressure range") { repairs.append("Pressure range") }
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
        static let kritaBarX = "foxpen.kritaBarX"
        static let kritaBarY = "foxpen.kritaBarY"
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
        loaded.kritaBarX = Self.doubleValue(defaults, Key.kritaBarX, loaded.kritaBarX)
        loaded.kritaBarY = Self.doubleValue(defaults, Key.kritaBarY, loaded.kritaBarY)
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
            self.repairMessage = "Invalid settings were repaired automatically: "
                + checked.repairs.joined(separator: ", ")
            Self.save(checked.config, to: defaults)
        }
    }

    private func save() {
        Self.save(config, to: defaults)
    }

    private static func save(_ config: FoxPenConfig, to defaults: UserDefaults) {
        defaults.set(config.buttonX, forKey: Key.buttonX)
        defaults.set(config.buttonY, forKey: Key.buttonY)
        defaults.set(config.kritaBarX, forKey: Key.kritaBarX)
        defaults.set(config.kritaBarY, forKey: Key.kritaBarY)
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
        repairMessage = "Invalid settings were repaired automatically: "
            + checked.repairs.joined(separator: ", ")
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

    func resetKritaBarPosition() {
        var next = config
        next.kritaBarX = 0.5
        next.kritaBarY = 0.86
        config = next
    }
}

// MARK: - Pressure test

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

// MARK: - Display transform and self-check

struct DisplayTransform: Equatable {
    static let minScale: CGFloat = 1
    static let maxScale: CGFloat = 5
    static let rotationDeadzone: CGFloat = 0.07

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

    /// Computes a new display transform from two-finger movement.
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

    /// Validates coordinate round trips and the two-finger gesture anchor.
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
                        Text("Connect to the PC over USB-C")
                            .font(.system(size: 13))
                            .foregroundColor(.white.opacity(0.4))
                    }
                    .allowsHitTesting(false)
                }
                PenLayer(link: link, settings: settings,
                         interactionSerial: link.interactionSerial,
                         pcGestureAvailable: link.supportsPCTouch,
                         kritaActionsAvailable: link.supportsKritaActions,
                         kritaExtendedActionsAvailable: link.supportsKritaExtendedActions,
                         onOpenSettings: { showSettings = true })
                    .frame(width: geo.size.width, height: geo.size.height)
                if link.awaitingAuth {
                    VStack(spacing: 18) {
                        Spacer()
                        Text("Connected from the PC")
                            .font(.system(size: 22, weight: .medium))
                            .foregroundColor(.white.opacity(0.75))
                        Button {
                            link.confirmAuth()
                        } label: {
                            Text("Connect")
                                .font(.system(size: 34, weight: .bold))
                                .foregroundColor(.white)
                                .frame(width: 240, height: 88)
                                .background(Color.accentColor)
                                .cornerRadius(22)
                        }
                        .buttonStyle(.plain)
                        Text("Tap once to allow")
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
                            Button("Retry") { link.retryBind() }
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
            // Keep the screen awake while streaming (restore the 0.2 behavior in the SwiftUI version).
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
        guard snapshot.sampleCount > 0 else { return "No samples yet" }
        return "\(percent(snapshot.minimum))%-\(percent(snapshot.maximum))%"
    }

    var body: some View {
        NavigationStack {
            GeometryReader { geo in
                VStack(alignment: .leading, spacing: 16) {
                    Text("Inside the box below, move Apple Pencil from light to firm pressure. The observed minimum and maximum can set the response range automatically. This test is not sent to the PC. Pens that do not report force, such as Apple Pencil (USB-C), produce no values here; drawing uses the configured fixed pressure.")
                        .font(.footnote)
                        .foregroundStyle(.secondary)
                    if settings.config.fixedPressureOnly {
                        Label("\"Always use fixed pressure\" is on. These test values only check the curve; actual drawing uses the fixed pressure.", systemImage: "info.circle")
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
                        Text("Observed range")
                        Spacer()
                        Text(rangeText)
                            .foregroundStyle(.secondary)
                            .monospacedDigit()
                    }
                    HStack {
                        Text("Current")
                        Spacer()
                        Text("Force \(percent(snapshot.current))% → output pressure \(percent(curve.map(snapshot.current)))%")
                            .foregroundStyle(.secondary)
                            .monospacedDigit()
                    }
                    ProgressView(value: curve.map(snapshot.current))
                    HStack {
                        Button("Auto-tune to this range") {
                            guard let range = calibration.autoRange else {
                                message = "Try from light to firm force with at least an 8% difference."
                                return
                            }
                            if settings.applyPressureRange(low: range.low, high: range.high) {
                                message = "Set the start to \(percent(range.low))% and the maximum to \(percent(range.high))%."
                            } else {
                                message = "The range was invalid, so it could not be set."
                            }
                        }
                        .buttonStyle(.borderedProminent)
                        .disabled(snapshot.sampleCount == 0)
                        Spacer()
                        Button("Clear") {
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
            .navigationTitle("Pressure test and auto-tune")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button("Close") { dismiss() }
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
        if link.image != nil { return "Connected" }
        return link.status.isEmpty ? "Waiting" : link.status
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
                Section("Display") {
                    VStack(alignment: .leading, spacing: 4) {
                        HStack {
                            Text("Zoom")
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
                            Text("Rotation")
                            Spacer()
                            Text("\(Int(link.display.rotationDegrees.rounded()))°")
                                .monospacedDigit()
                                .foregroundStyle(.secondary)
                        }
                        Slider(value: rotationBinding, in: -180...180, step: 1)
                    }
                    .disabled(link.image == nil)
                    Toggle("Two-finger zoom, rotation, and pan",
                           isOn: $settings.config.twoFingerTransform)
                    Toggle("Three-finger pan", isOn: $settings.config.threeFingerPan)
                    Toggle("Smooth image interpolation",
                           isOn: $settings.config.imageSmoothing)
                    Button("Reset view") {
                        link.resetView()
                    }
                    .disabled(link.display.isIdentity)
                    Text("Without ▼ held, rotation, zoom, and pan affect only the iPad display; the PC screen is unchanged. Pen coordinates are mapped back to the same location on the PC during rotation.")
                        .font(.footnote)
                        .foregroundStyle(.secondary)
                    Text("Hold ▼ next to the gear with a finger or Apple Pencil. While it is held, use two other fingers on the canvas to zoom and rotate the PC, or use three other fingers to pan (the hold contact is not a canvas touch). The iPad view is not transformed, tap shortcuts and one-finger drawing are not used, and fewer than two canvas fingers are withheld. While a finger holds ▼, Apple Pencil still draws. Keep the target PC application in front and free of modal dialogs. The button appears while connected to a supported PC. PC FoxPen 0.13.0 or later and touch gestures in the target app (for example Krita) are required.")
                        .font(.footnote)
                        .foregroundStyle(.secondary)
                    Text("Without ▼ held, move three fingers to pan the display. Lift them without moving to use the three-finger tap (redo).")
                        .font(.footnote)
                        .foregroundStyle(.secondary)
                }

                Section("Krita buttons") {
                    Text("When the connected PC advertises Krita buttons, five round action buttons appear: Eraser, Brush, Brush Palette, Smudge, and Liquify. With PC FoxPen 0.15.0 or later, Shift and Transform appear too. Tap an action button to act on Krita; drag any action button to move the whole bar. Keep Krita in front with the canvas focused.")
                        .font(.footnote)
                        .foregroundStyle(.secondary)
                    Text("Eraser selects the eraser preset in Ten Brushes slot 7. Brush selects the brush preset in slot 8. Brush Palette opens Krita's Pop-up Palette at the last pen position. Smudge selects the Smudge preset in slot 9. Liquify uses Transform Tool (Liquify Transform) via Ctrl+Alt+Shift+L; assign that shortcut once.")
                        .font(.footnote)
                        .foregroundStyle(.secondary)
                    Text("Transform uses Krita's Transform Tool (default Ctrl+T) for a layer or selection. Hold Shift while dragging the pen on the Krita canvas to change the brush size; release Shift to stop. The Shift control is hold-only and does not move the bar.")
                        .font(.footnote)
                        .foregroundStyle(.secondary)
                    Text("The eraser, brush, and Smudge buttons need Ten Brushes enabled and Krita's Python plugin support (Qt Python bindings). Assign an eraser, brush, and Smudge preset to Ten Brushes slots 7, 8, and 9, and turn off \"Activate previous brush preset when pressing the shortcut for the second time\". The buttons assume Krita's default B and X shortcuts and the Ten Brushes Ctrl+Alt+7, Ctrl+Alt+8, and Ctrl+Alt+9 shortcuts. The palette also needs the PC pointer over the Krita canvas.")
                        .font(.footnote)
                        .foregroundStyle(.secondary)
                    Text("The Shift control assumes Krita's default Shift+left-drag binding for Change Primary Setting. Transform assumes the default Ctrl+T shortcut.")
                        .font(.footnote)
                        .foregroundStyle(.secondary)
                }

                Section("Pressure") {
                    Button {
                        showPressureTest = true
                    } label: {
                        Label("Pressure test and auto-tune", systemImage: "pencil")
                    }
                    Text("The observed test range can set the response range automatically. You can also adjust it manually with the sliders and curve below.")
                        .font(.footnote)
                        .foregroundStyle(.secondary)
                    PressureCurveGraph(curve: curve)
                    Text("Horizontal axis: applied force / Vertical axis: pressure sent to the PC")
                        .font(.caption)
                        .foregroundStyle(.secondary)
                    VStack(alignment: .leading, spacing: 4) {
                        HStack {
                            Text("Curve (lower values thicken the stroke with less force)")
                            Spacer()
                            Text(String(format: "%.2f", settings.config.pressureGamma))
                                .monospacedDigit()
                                .foregroundStyle(.secondary)
                        }
                        Slider(value: $settings.config.pressureGamma, in: 0.3...3.0)
                    }
                    VStack(alignment: .leading, spacing: 4) {
                        HStack {
                            Text("Strength")
                            Spacer()
                            Text("\(percent(settings.config.pressureStrength))%")
                                .monospacedDigit()
                                .foregroundStyle(.secondary)
                        }
                        Slider(value: $settings.config.pressureStrength, in: 0.25...1.0)
                    }
                    VStack(alignment: .leading, spacing: 4) {
                        HStack {
                            Text("Start force")
                            Spacer()
                            Text("\(percent(settings.config.pressureLow))%")
                                .monospacedDigit()
                                .foregroundStyle(.secondary)
                        }
                        Slider(value: pressureLowBinding, in: 0...0.7)
                    }
                    VStack(alignment: .leading, spacing: 4) {
                        HStack {
                            Text("Max force")
                            Spacer()
                            Text("\(percent(settings.config.pressureHigh))%")
                                .monospacedDigit()
                                .foregroundStyle(.secondary)
                        }
                        Slider(value: pressureHighBinding, in: 0.1...1.0)
                    }
                    VStack(alignment: .leading, spacing: 4) {
                        HStack {
                            Text("Pressure for pens without force")
                            Spacer()
                            Text("\(percent(settings.config.pressureFallback))%")
                                .monospacedDigit()
                                .foregroundStyle(.secondary)
                        }
                        Slider(value: $settings.config.pressureFallback, in: 0.05...1.0)
                    }
                    Toggle("Always use fixed pressure (ignore force)",
                           isOn: $settings.config.fixedPressureOnly)
                    Text("For Apple Pencil (USB-C) and generic styluses that do not report force, this fixed value bypasses the pressure curve. Turn on \"Always use fixed pressure\" when pressure detection is unstable.")
                        .font(.footnote)
                        .foregroundStyle(.secondary)
                    Button("Reset pressure") {
                        settings.resetPressure()
                    }
                    Text("After auto-tuning, adjust the curve and strength to your preference. The PC side also applies --gamma, so normally leave it at 1.0. The PC-side --gamma also applies to fixed pressure.")
                        .font(.footnote)
                        .foregroundStyle(.secondary)
                }

                Section("Tap gestures") {
                    Toggle("Two-finger tap to undo (Ctrl+Z)",
                           isOn: $settings.config.twoFingerUndo)
                    Toggle("Three-finger tap to redo (Ctrl+Shift+Z)",
                           isOn: $settings.config.threeFingerRedo)
                    Text("Taps send shortcuts through the PC's virtual keyboard. Use FoxPen 0.8.0 or later on the PC and keep the target window, such as Krita, in front. If the PC is older, turn tap gestures off.")
                        .font(.footnote)
                        .foregroundStyle(.secondary)
                    Text("Without ▼ held, two- and three-finger taps do not move the display. Zoom, rotation, and pan are performed only when you move your fingers to pinch, rotate, or swipe with two fingers (or pan with three fingers).")
                        .font(.footnote)
                        .foregroundStyle(.secondary)
                }

                Section("Generic stylus") {
                    Toggle("Draw with one finger", isOn: $settings.config.genericStylus)
                    Text("Apple Pencil draws immediately regardless of this setting. Turn this on to draw with a generic stylus or with a pen that iPadOS reports as a finger. When off, fingers are used only for display and PC gestures. Even when on, two-finger zoom, rotation, and tap gestures remain available. Drawing starts with a short delay to distinguish it from two-finger gestures; if you place the second finger late, a short line can remain. If you rest your palm, turn on palm rejection below.")
                        .font(.footnote)
                        .foregroundStyle(.secondary)
                }

                Section("Palm rejection") {
                    Toggle("Ignore palms", isOn: $settings.config.palmRejection)
                    VStack(alignment: .leading, spacing: 4) {
                        HStack {
                            Text("Palm detection size")
                            Spacer()
                            Text("\(Int(settings.config.palmRadius.rounded())) pt")
                                .monospacedDigit()
                                .foregroundStyle(.secondary)
                        }
                        Slider(value: $settings.config.palmRadius, in: 18...60, step: 1)
                            .disabled(!settings.config.palmRejection)
                    }
                    Text("While Apple Pencil is touching the screen, finger input is stopped and only pen drawing is accepted. When Apple Pencil is away, large contacts are ignored as palms, so you can still use two-finger zoom, rotation, and pan and two-/three-finger taps while resting your palm. In one-finger generic stylus drawing, palm-classified contacts are also ignored while this is on and drawing continues. A larger detection size makes it less likely that a contact is classified as a palm.")
                        .font(.footnote)
                        .foregroundStyle(.secondary)
                }

                Section("Floating buttons") {
                    HStack {
                        Text("Opacity")
                        Spacer()
                        Text("\(Int((settings.config.buttonOpacity * 100).rounded()))%")
                            .monospacedDigit()
                            .foregroundStyle(.secondary)
                    }
                    Slider(value: $settings.config.buttonOpacity, in: 0.25...1.0)
                    Button("Reset position to lower left") {
                        settings.resetButtonPosition()
                    }
                    Button("Reset Krita bar position") {
                        settings.resetKritaBarPosition()
                    }
                    Text("Drag the gear to move the gear and ▼. Drag any Krita action button to move the Krita bar. Hold Shift and drag the pen to change brush size. The ▼ button appears when the PC supports touch gestures; the Krita bar appears when the PC supports Krita buttons. Shift and Transform require PC FoxPen 0.15.0 or later; the other Krita buttons require 0.14.0 or later.")
                        .font(.footnote)
                        .foregroundStyle(.secondary)
                }

                Section("Diagnostics") {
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
                    Button("Run diagnostics again") {
                        runSelfCheck()
                    }
                    Button("Check and repair settings") {
                        settings.repairNow()
                        runSelfCheck()
                    }
                    Text("Settings are checked at launch and invalid values are repaired automatically. The display transform and pressure curve are checked for finiteness, range, and round-trip conversion.")
                        .font(.footnote)
                        .foregroundStyle(.secondary)
                }

                Section("Connection") {
                    LabeledContent("Status") { Text(connectionText) }
                    LabeledContent("Resolution") { Text(resolutionText) }
                    LabeledContent("Version") { Text("FoxPen \(foxPenVersion)") }
                }
            }
            .navigationTitle("FoxPen Settings")
            .toolbar {
                ToolbarItem(placement: .confirmationAction) {
                    Button("Done") { dismiss() }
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
                             label: "Settings"),
            FoxPenDiagnostic(ok: settings.config.pressureCurve.selfCheck(),
                             label: "Pressure curve"),
            FoxPenDiagnostic(ok: link.displaySelfCheck(),
                             label: "Display transform (rotation, zoom, coordinates)")
        ]
    }

    private func percent(_ value: Double) -> Int {
        Int((min(max(value, 0), 1) * 100).rounded())
    }
}

/// Transparent layer for pen drawing and finger pinch, rotation, pan, and taps.
struct PenLayer: UIViewRepresentable {
    let link: FoxPenLink
    let settings: FoxPenSettings
    let interactionSerial: Int
    let pcGestureAvailable: Bool
    let kritaActionsAvailable: Bool
    let kritaExtendedActionsAvailable: Bool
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
        view.setPCGestureAvailable(pcGestureAvailable)
        view.setKritaActionsAvailable(kritaActionsAvailable)
        view.setKritaExtendedActionsAvailable(kritaExtendedActionsAvailable)
        return view
    }

    func updateUIView(_ view: PenView, context: Context) {
        view.link = link
        view.settings = settings
        view.onOpenSettings = onOpenSettings
        view.setPCGestureAvailable(pcGestureAvailable)
        view.setKritaActionsAvailable(kritaActionsAvailable)
        view.setKritaExtendedActionsAvailable(kritaExtendedActionsAvailable)
        if view.interactionSerial != interactionSerial {
            view.interactionSerial = interactionSerial
            view.resetInteractionState()
        }
        view.settingsDidChange()
    }
}

/// Settings button. It lives on the UIKit side as a child of the input view
/// so SwiftUI gestures cannot steal finger touches.
final class SettingsGearButton: UIView {
    var onTap: (() -> Void)?
    var onDrop: ((CGPoint) -> Void)?
    var onMove: ((CGPoint) -> Void)?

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
        accessibilityLabel = "FoxPen Settings"
        accessibilityHint = "Tap to open settings. Drag to move."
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
            onMove?(center)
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

/// Hold-only button beside the gear. While it is held, finger gestures are
/// forwarded to the PC instead of moving the iPad display.
final class PCGestureButton: UIView {
    var onHoldChanged: ((Bool) -> Void)?

    private let arrow = UIImageView()
    private var trackingTouch: UITouch?

    override init(frame: CGRect) {
        super.init(frame: frame)
        isMultipleTouchEnabled = false
        backgroundColor = UIColor.black.withAlphaComponent(0.62)
        layer.cornerRadius = min(frame.width, frame.height) / 2
        layer.borderWidth = 2
        layer.borderColor = UIColor.systemOrange.withAlphaComponent(0.95).cgColor
        layer.shadowColor = UIColor.black.cgColor
        layer.shadowOpacity = 0.45
        layer.shadowRadius = 8
        layer.shadowOffset = CGSize(width: 0, height: 2)
        arrow.image = UIImage(systemName: "arrowtriangle.down.fill",
                              withConfiguration: UIImage.SymbolConfiguration(
                                  pointSize: 22, weight: .bold))
        arrow.tintColor = UIColor.white.withAlphaComponent(0.92)
        arrow.contentMode = .scaleAspectFit
        arrow.isUserInteractionEnabled = false
        addSubview(arrow)
        isAccessibilityElement = true
        accessibilityTraits = .button
        accessibilityLabel = "PC gestures"
        accessibilityHint = "Hold with a finger or Apple Pencil. Use two more fingers to zoom and rotate, or three more fingers to pan the PC."
    }

    required init?(coder: NSCoder) {
        fatalError("init(coder:) has not been implemented")
    }

    override func layoutSubviews() {
        super.layoutSubviews()
        arrow.frame = bounds.insetBy(dx: 16, dy: 16)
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
        // Accept a finger, Apple Pencil, or pointer. This hold is a control, not a drawing stroke.
        guard trackingTouch == nil,
              let touch = touches.first else { return }
        trackingTouch = touch
        setPressed(true)
        onHoldChanged?(true)
    }

    override func touchesEnded(_ touches: Set<UITouch>, with event: UIEvent?) {
        guard let touch = trackingTouch,
              touches.contains(where: { $0 === touch }) else { return }
        finishTracking()
    }

    override func touchesCancelled(_ touches: Set<UITouch>, with event: UIEvent?) {
        guard trackingTouch != nil else { return }
        finishTracking()
    }

    /// Release the mode if the connection or view state changes while it is held.
    func cancelTracking() {
        guard trackingTouch != nil else { return }
        finishTracking()
    }

    private func finishTracking() {
        trackingTouch = nil
        setPressed(false)
        onHoldChanged?(false)
    }

    private func setPressed(_ pressed: Bool) {
        backgroundColor = pressed
            ? UIColor.systemOrange.withAlphaComponent(0.95)
            : UIColor.black.withAlphaComponent(0.62)
        arrow.tintColor = pressed
            ? UIColor.black.withAlphaComponent(0.85)
            : UIColor.white.withAlphaComponent(0.92)
        layer.borderColor = (pressed ? UIColor.white : UIColor.systemOrange).withAlphaComponent(0.95).cgColor
        layer.borderWidth = pressed ? 3 : 2
        layer.shadowColor = (pressed ? UIColor.systemOrange : UIColor.black).cgColor
        layer.shadowOpacity = pressed ? 0.95 : 0.45
        layer.shadowRadius = pressed ? 16 : 8
        layer.shadowOffset = pressed ? .zero : CGSize(width: 0, height: 2)
        transform = pressed
            ? CGAffineTransform(scaleX: 1.06, y: 1.06)
            : .identity
    }
}

/// Actions exposed by the keyboard-aware Krita toolbar on the PC.
enum KritaAction: String, CaseIterable {
    case eraser
    case brush
    case palette
    case smudge
    case liquify
    case transform

    var requiresExtendedActions: Bool {
        self == .transform
    }

    var symbolName: String {
        switch self {
        case .eraser: return "eraser.fill"
        case .brush: return "paintbrush.fill"
        case .palette: return "paintpalette.fill"
        case .smudge: return "wind"
        case .liquify: return "drop.fill"
        case .transform: return "arrow.up.and.down.and.arrow.left.and.right"
        }
    }

    var fallbackSymbolName: String {
        switch self {
        case .eraser: return "clear.fill"
        case .brush: return "paintbrush.pointed.fill"
        case .palette: return "circle.grid.3x3.fill"
        case .smudge: return "hand.draw.fill"
        case .liquify: return "drop.triangle.fill"
        case .transform: return "arrow.left.and.right"
        }
    }

    var shortTitle: String {
        switch self {
        case .eraser: return "ER"
        case .brush: return "BR"
        case .palette: return "BP"
        case .smudge: return "SM"
        case .liquify: return "LQ"
        case .transform: return "TR"
        }
    }

    var accessibilityLabel: String {
        switch self {
        case .eraser: return "Krita Eraser"
        case .brush: return "Krita Brush"
        case .palette: return "Krita Brush Palette"
        case .smudge: return "Krita Smudge"
        case .liquify: return "Krita Liquify"
        case .transform: return "Krita Transform"
        }
    }

    var accessibilityHint: String {
        switch self {
        case .eraser: return "Selects the eraser preset assigned to Ten Brushes slot 7."
        case .brush: return "Selects the brush preset assigned to Ten Brushes slot 8."
        case .palette: return "Opens Krita's brush pop-up palette."
        case .smudge: return "Selects the Smudge preset assigned to Ten Brushes slot 9."
        case .liquify: return "Activates Krita's Liquify Transform tool."
        case .transform: return "Activates Krita's Transform Tool for a layer or selection using Ctrl+T."
        }
    }
}

/// Round Krita action button. Tap to run the action, or drag to move its bar.
final class KritaActionButton: UIView {
    let action: KritaAction
    var onTap: ((KritaAction) -> Void)?
    var onDragBegan: (() -> Void)?
    var onDragMoved: ((CGPoint) -> Void)?
    var onDragEnded: (() -> Void)?

    private let icon = UIImageView()
    private var trackingTouch: UITouch?
    private var startWindowPoint = CGPoint.zero
    private var dragged = false

    init(action: KritaAction) {
        self.action = action
        super.init(frame: .zero)
        isMultipleTouchEnabled = false
        backgroundColor = UIColor.black.withAlphaComponent(0.62)
        layer.borderWidth = 2
        layer.borderColor = UIColor.systemTeal.withAlphaComponent(0.95).cgColor
        layer.shadowColor = UIColor.black.cgColor
        layer.shadowOpacity = 0.45
        layer.shadowRadius = 8
        layer.shadowOffset = CGSize(width: 0, height: 2)
        icon.image = Self.iconImage(for: action)
        icon.tintColor = UIColor.white.withAlphaComponent(0.92)
        icon.contentMode = .scaleAspectFit
        icon.isUserInteractionEnabled = false
        addSubview(icon)
        isAccessibilityElement = true
        accessibilityTraits = .button
        accessibilityLabel = action.accessibilityLabel
        accessibilityHint = action.accessibilityHint
    }

    required init?(coder: NSCoder) {
        fatalError("init(coder:) has not been implemented")
    }

    override func layoutSubviews() {
        super.layoutSubviews()
        icon.frame = bounds.insetBy(dx: 15, dy: 15)
        layer.cornerRadius = min(bounds.width, bounds.height) / 2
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
        guard trackingTouch == nil, let touch = touches.first else { return }
        trackingTouch = touch
        startWindowPoint = touch.location(in: nil)
        dragged = false
        setPressed(true)
    }

    override func touchesMoved(_ touches: Set<UITouch>, with event: UIEvent?) {
        guard let touch = trackingTouch,
              touches.contains(where: { $0 === touch }) else { return }
        let current = touch.location(in: nil)
        let dx = current.x - startWindowPoint.x
        let dy = current.y - startWindowPoint.y
        if !dragged, dx * dx + dy * dy > 64 {
            dragged = true
            setPressed(false)
            onDragBegan?()
        }
        if dragged {
            onDragMoved?(CGPoint(x: dx, y: dy))
        }
    }

    override func touchesEnded(_ touches: Set<UITouch>, with event: UIEvent?) {
        guard let touch = trackingTouch,
              touches.contains(where: { $0 === touch }) else { return }
        let wasDragged = dragged
        finishTracking()
        if wasDragged {
            onDragEnded?()
        } else {
            onTap?(action)
        }
    }

    override func touchesCancelled(_ touches: Set<UITouch>, with event: UIEvent?) {
        guard trackingTouch != nil else { return }
        let wasDragged = dragged
        finishTracking()
        if wasDragged {
            onDragEnded?()
        }
    }

    func cancelTracking() {
        guard trackingTouch != nil else { return }
        let wasDragged = dragged
        finishTracking()
        if wasDragged {
            onDragEnded?()
        }
    }

    override func accessibilityActivate() -> Bool {
        onTap?(action)
        return true
    }

    private func finishTracking() {
        trackingTouch = nil
        dragged = false
        setPressed(false)
    }

    private func setPressed(_ pressed: Bool) {
        backgroundColor = pressed
            ? UIColor.systemTeal.withAlphaComponent(0.95)
            : UIColor.black.withAlphaComponent(0.62)
        icon.tintColor = pressed
            ? UIColor.black.withAlphaComponent(0.85)
            : UIColor.white.withAlphaComponent(0.92)
        layer.borderColor = (pressed ? UIColor.white : UIColor.systemTeal)
            .withAlphaComponent(0.95).cgColor
        layer.borderWidth = pressed ? 3 : 2
        layer.shadowColor = (pressed ? UIColor.systemTeal : UIColor.black).cgColor
        layer.shadowOpacity = pressed ? 0.95 : 0.45
        layer.shadowRadius = pressed ? 16 : 8
        layer.shadowOffset = pressed ? .zero : CGSize(width: 0, height: 2)
        transform = pressed
            ? CGAffineTransform(scaleX: 1.06, y: 1.06)
            : .identity
    }

    private static func iconImage(for action: KritaAction) -> UIImage {
        let configuration = UIImage.SymbolConfiguration(
            pointSize: 22, weight: .semibold)
        if let image = UIImage(systemName: action.symbolName,
                               withConfiguration: configuration) {
            return image
        }
        if let image = UIImage(systemName: action.fallbackSymbolName,
                               withConfiguration: configuration) {
            return image
        }
        return textImage(action.shortTitle)
    }

    private static func textImage(_ title: String) -> UIImage {
        let size = CGSize(width: 30, height: 30)
        let renderer = UIGraphicsImageRenderer(size: size)
        let image = renderer.image { _ in
            let attributes: [NSAttributedString.Key: Any] = [
                .font: UIFont.systemFont(ofSize: 14, weight: .bold),
                .foregroundColor: UIColor.white
            ]
            let text = title as NSString
            let bounds = text.size(withAttributes: attributes)
            text.draw(at: CGPoint(x: (size.width - bounds.width) / 2,
                                  y: (size.height - bounds.height) / 2),
                      withAttributes: attributes)
        }
        return image.withRenderingMode(.alwaysTemplate)
    }
}

/// Hold-only Shift control. Holding it holds Left Shift on the PC keyboard.
final class KritaShiftButton: UIView {
    var onHeldChanged: ((Bool) -> Void)?

    private let arrow = UILabel()
    private var trackingTouch: UITouch?

    override init(frame: CGRect) {
        super.init(frame: frame)
        isMultipleTouchEnabled = false
        backgroundColor = UIColor.black.withAlphaComponent(0.62)
        layer.borderWidth = 2
        layer.borderColor = UIColor.systemTeal.withAlphaComponent(0.95).cgColor
        layer.shadowColor = UIColor.black.cgColor
        layer.shadowOpacity = 0.45
        layer.shadowRadius = 8
        layer.shadowOffset = CGSize(width: 0, height: 2)
        arrow.text = "⇧"
        arrow.font = UIFont.systemFont(ofSize: 28, weight: .semibold)
        arrow.textAlignment = .center
        arrow.textColor = UIColor.white.withAlphaComponent(0.92)
        arrow.isUserInteractionEnabled = false
        addSubview(arrow)
        isAccessibilityElement = true
        accessibilityTraits = .button
        accessibilityLabel = "Krita Shift"
        accessibilityHint = "Hold with a finger while dragging the pen on the Krita canvas to change the brush size. Release to stop holding Shift."
    }

    required init?(coder: NSCoder) {
        fatalError("init(coder:) has not been implemented")
    }

    override func layoutSubviews() {
        super.layoutSubviews()
        arrow.frame = bounds.insetBy(dx: 8, dy: 8)
        layer.cornerRadius = min(bounds.width, bounds.height) / 2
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
        guard trackingTouch == nil, let touch = touches.first else { return }
        trackingTouch = touch
        setHeld(true)
        onHeldChanged?(true)
    }

    override func touchesMoved(_ touches: Set<UITouch>, with event: UIEvent?) {
        // Keep holding while the touch stays down. This control does not move the bar.
    }

    override func touchesEnded(_ touches: Set<UITouch>, with event: UIEvent?) {
        guard let touch = trackingTouch,
              touches.contains(where: { $0 === touch }) else { return }
        finishTracking()
    }

    override func touchesCancelled(_ touches: Set<UITouch>, with event: UIEvent?) {
        guard trackingTouch != nil else { return }
        finishTracking()
    }

    func cancelTracking() {
        guard trackingTouch != nil else { return }
        finishTracking()
    }

    private func finishTracking() {
        trackingTouch = nil
        setHeld(false)
        onHeldChanged?(false)
    }

    private func setHeld(_ held: Bool) {
        backgroundColor = held
            ? UIColor.systemTeal.withAlphaComponent(0.95)
            : UIColor.black.withAlphaComponent(0.62)
        arrow.textColor = held
            ? UIColor.black.withAlphaComponent(0.85)
            : UIColor.white.withAlphaComponent(0.92)
        layer.borderColor = (held ? UIColor.white : UIColor.systemTeal)
            .withAlphaComponent(0.95).cgColor
        layer.borderWidth = held ? 3 : 2
        layer.shadowColor = (held ? UIColor.systemTeal : UIColor.black).cgColor
        layer.shadowOpacity = held ? 0.95 : 0.45
        layer.shadowRadius = held ? 16 : 8
        layer.shadowOffset = held ? .zero : CGSize(width: 0, height: 2)
        transform = held
            ? CGAffineTransform(scaleX: 1.06, y: 1.06)
            : .identity
    }
}

/// Always-visible Krita toolbar when the connected PC advertises the action bit.
final class KritaBarView: UIView {
    static let buttonSize: CGFloat = 54
    static let spacing: CGFloat = 6

    static func preferredSize(extended: Bool) -> CGSize {
        let count = KritaAction.allCases.filter {
            !$0.requiresExtendedActions || extended
        }.count + (extended ? 1 : 0)
        return CGSize(
            width: CGFloat(count) * buttonSize
                + CGFloat(max(0, count - 1)) * spacing,
            height: buttonSize)
    }

    var onAction: ((KritaAction) -> Void)?
    var onShiftHold: ((Bool) -> Void)?
    var onDrop: ((CGPoint) -> Void)?

    private var actionButtons: [KritaAction: KritaActionButton] = [:]
    private let shiftButton = KritaShiftButton()
    private var dragStartCenter = CGPoint.zero
    private(set) var isDragging = false
    private var extendedAvailable = false

    override init(frame: CGRect) {
        super.init(frame: frame)
        backgroundColor = .clear
        isMultipleTouchEnabled = false
        shiftButton.isHidden = true
        shiftButton.onHeldChanged = { [weak self] held in
            self?.onShiftHold?(held)
        }
        addSubview(shiftButton)
        for action in KritaAction.allCases {
            let button = KritaActionButton(action: action)
            button.onTap = { [weak self] action in self?.onAction?(action) }
            button.onDragBegan = { [weak self] in self?.beginDrag() }
            button.onDragMoved = { [weak self] delta in self?.drag(by: delta) }
            button.onDragEnded = { [weak self] in self?.endDrag() }
            button.isHidden = action.requiresExtendedActions
            addSubview(button)
            actionButtons[action] = button
        }
    }

    required init?(coder: NSCoder) {
        fatalError("init(coder:) has not been implemented")
    }

    func setExtendedAvailable(_ available: Bool) {
        guard available != extendedAvailable else { return }
        if !available {
            shiftButton.cancelTracking()
        }
        extendedAvailable = available
        shiftButton.isHidden = !available
        for action in KritaAction.allCases where action.requiresExtendedActions {
            actionButtons[action]?.isHidden = !available
        }
        setNeedsLayout()
    }

    override func layoutSubviews() {
        super.layoutSubviews()
        var x: CGFloat = 0
        if extendedAvailable {
            shiftButton.frame = CGRect(
                x: x, y: 0, width: Self.buttonSize, height: Self.buttonSize)
            x += Self.buttonSize + Self.spacing
        }
        for action in KritaAction.allCases where !action.requiresExtendedActions || extendedAvailable {
            guard let button = actionButtons[action] else { continue }
            button.frame = CGRect(
                x: x,
                y: 0,
                width: Self.buttonSize,
                height: Self.buttonSize)
            x += Self.buttonSize + Self.spacing
        }
    }

    func cancelTracking() {
        isDragging = false
        shiftButton.cancelTracking()
        for button in actionButtons.values {
            button.cancelTracking()
        }
    }

    private func beginDrag() {
        dragStartCenter = center
        isDragging = true
    }

    private func drag(by delta: CGPoint) {
        guard isDragging, let parent = superview else { return }
        let margin: CGFloat = 4
        let halfWidth = bounds.width / 2
        let halfHeight = bounds.height / 2
        var x = dragStartCenter.x + delta.x
        var y = dragStartCenter.y + delta.y
        if parent.bounds.width >= bounds.width + margin * 2 {
            x = min(max(x, parent.bounds.minX + halfWidth + margin),
                    parent.bounds.maxX - halfWidth - margin)
        } else {
            x = parent.bounds.midX
        }
        if parent.bounds.height >= bounds.height + margin * 2 {
            y = min(max(y, parent.bounds.minY + halfHeight + margin),
                    parent.bounds.maxY - halfHeight - margin)
        } else {
            y = parent.bounds.midY
        }
        center = CGPoint(x: x, y: y)
    }

    private func endDrag() {
        guard isDragging else { return }
        isDragging = false
        onDrop?(center)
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
    private let pcGestureButton = PCGestureButton(
        frame: CGRect(x: 0, y: 0, width: 54, height: 54))
    private let kritaBar = KritaBarView(
        frame: CGRect(origin: .zero,
                      size: KritaBarView.preferredSize(extended: false)))
    private var settingsButtonInstalled = false
    private var pcGestureAvailable = false
    private var kritaActionsAvailable = false
    private var kritaExtendedActionsAvailable = false
    private var pcGestureHeld = false
    private var pcTouchIDs: [UITouch: Int] = [:]
    private var pcTouchesSent = false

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
    private static let maxPCTouches = 5

    /// Delay before one-finger drawing starts. It reduces confusion with two-finger gestures.
    private static let genericStartDelay = DispatchTimeInterval.milliseconds(80)
    /// Once fingers move this many points, the sequence is treated as a display gesture, not a tap.
    /// Rotation uses DisplayTransform.rotationDeadzone as the matching angle boundary.
    private static let gestureDistanceSlop: CGFloat = 8

    private var config: FoxPenConfig {
        settings?.config ?? FoxPenConfig()
    }

    func prepareForDisplay() {
        guard !settingsButtonInstalled else { return }
        settingsButtonInstalled = true
        kritaBar.onAction = { [weak self] action in
            self?.link?.sendKritaAction(action)
        }
        kritaBar.onShiftHold = { [weak self] held in
            self?.link?.sendKritaShift(held)
        }
        kritaBar.onDrop = { [weak self] center in
            self?.moveKritaBar(to: center)
        }
        addSubview(kritaBar)
        kritaBar.isHidden = true
        settingsButton.onTap = { [weak self] in self?.onOpenSettings?() }
        settingsButton.onDrop = { [weak self] center in
            self?.moveSettingsButton(to: center)
        }
        settingsButton.onMove = { [weak self] _ in self?.positionPCGestureButton() }
        pcGestureButton.onHoldChanged = { [weak self] held in
            self?.setPCGestureHeld(held)
        }
        addSubview(settingsButton)
        addSubview(pcGestureButton)
        pcGestureButton.isHidden = true
        positionSettingsButton()
    }

    /// Called when settings change. Turning off one-finger drawing ends any active finger drawing.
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
        positionPCGestureButton()
        positionKritaBar()
    }

    /// Keep the hold button beside the gear, flipping to its left near the right edge.
    private func positionPCGestureButton() {
        guard bounds.width > 0, bounds.height > 0 else { return }
        pcGestureButton.alpha = CGFloat(config.buttonOpacity)
        let gap: CGFloat = 8
        let margin: CGFloat = 4
        let radius = pcGestureButton.bounds.width / 2
        let right = settingsButton.center.x + settingsButton.bounds.width / 2 + gap + radius
        let left = settingsButton.center.x - settingsButton.bounds.width / 2 - gap - radius
        var x = right + radius <= bounds.width - margin ? right : left
        x = min(max(x, radius + margin), bounds.width - radius - margin)
        pcGestureButton.center = CGPoint(x: x, y: settingsButton.center.y)
    }

    private func positionKritaBar() {
        guard bounds.width > 0, bounds.height > 0, !kritaBar.isDragging else { return }
        let cfg = config
        let margin: CGFloat = 4
        let halfWidth = kritaBar.bounds.width / 2
        let halfHeight = kritaBar.bounds.height / 2
        var x = bounds.width * CGFloat(cfg.kritaBarX)
        var y = bounds.height * CGFloat(cfg.kritaBarY)
        if bounds.width >= kritaBar.bounds.width + margin * 2 {
            x = min(max(x, halfWidth + margin), bounds.width - halfWidth - margin)
        } else {
            x = bounds.midX
        }
        if bounds.height >= kritaBar.bounds.height + margin * 2 {
            y = min(max(y, halfHeight + margin), bounds.height - halfHeight - margin)
        } else {
            y = bounds.midY
        }
        kritaBar.center = CGPoint(x: x, y: y)
        kritaBar.alpha = CGFloat(cfg.buttonOpacity)
    }

    private func moveKritaBar(to center: CGPoint) {
        guard bounds.width > 0, bounds.height > 0 else { return }
        var next = config
        next.kritaBarX = min(max(Double(center.x / bounds.width), 0), 1)
        next.kritaBarY = min(max(Double(center.y / bounds.height), 0), 1)
        settings?.config = next
        positionKritaBar()
    }

    /// The PC advertises touch gesture support in the video frame header.
    func setPCGestureAvailable(_ available: Bool) {
        guard available != pcGestureAvailable else { return }
        pcGestureAvailable = available
        pcGestureButton.isHidden = !available
        if !available {
            pcGestureButton.cancelTracking()
            setPCGestureHeld(false)
        }
        positionPCGestureButton()
    }

    /// The PC advertises Krita action buttons in the video frame header.
    func setKritaActionsAvailable(_ available: Bool) {
        guard available != kritaActionsAvailable else { return }
        kritaActionsAvailable = available
        kritaBar.isHidden = !available
        if !available {
            kritaBar.cancelTracking()
        }
        positionKritaBar()
    }

    /// Extra Krita controls advertised by the PC's second feature bit.
    func setKritaExtendedActionsAvailable(_ available: Bool) {
        guard available != kritaExtendedActionsAvailable else { return }
        kritaExtendedActionsAvailable = available
        kritaBar.setExtendedAvailable(available)
        kritaBar.frame.size = KritaBarView.preferredSize(extended: available)
        positionKritaBar()
    }

    private func setPCGestureHeld(_ held: Bool) {
        if held && !pcGestureAvailable {
            pcGestureButton.cancelTracking()
            return
        }
        guard held != pcGestureHeld else { return }
        pcGestureHeld = held
        if held {
            beginPCGestureForwarding()
        } else {
            cancelFingerGesture()
        }
    }

    /// Forward fingers already on the canvas when ▼ is pressed during a gesture.
    /// Releasing ▼ still cancels them so the next local gesture starts cleanly.
    private func beginPCGestureForwarding() {
        cancelGenericCandidate()
        endGenericTouch()
        releasePCTouches()
        fingers.removeAll { $0.phase == .ended || $0.phase == .cancelled }
        gestureMoved = true
        invalidateTransformBasis()
        updatePCTouches()
    }

    private func releasePCTouches(send: Bool = true) {
        if send && pcTouchesSent {
            link?.sendTouchSnapshot([])
        }
        pcTouchesSent = false
        pcTouchIDs.removeAll()
    }

    /// Send the current non-palm fingers as one snapshot while the hold button is down.
    /// Fewer than two visible contacts are withheld so a single finger cannot paint on the PC.
    private func updatePCTouches() {
        guard pcGestureHeld, pcGestureAvailable, pen == nil, let link = link else {
            releasePCTouches()
            return
        }
        var candidates: [(touch: UITouch, point: CGPoint)] = []
        for touch in fingers {
            guard let location = point(touch) else { continue }
            candidates.append((touch, location))
            if candidates.count == Self.maxPCTouches { break }
        }
        guard candidates.count >= 2 else {
            releasePCTouches()
            return
        }
        let candidateTouches = Set(candidates.map { $0.touch })
        pcTouchIDs = pcTouchIDs.filter { candidateTouches.contains($0.key) }
        var used = Set(pcTouchIDs.values)
        var contacts: [(id: Int, point: CGPoint)] = []
        for candidate in candidates {
            let id: Int
            if let existing = pcTouchIDs[candidate.touch] {
                id = existing
            } else if let free = (0..<Self.maxPCTouches).first(where: { !used.contains($0) }) {
                pcTouchIDs[candidate.touch] = free
                used.insert(free)
                id = free
            } else {
                continue
            }
            contacts.append((id: id, point: candidate.point))
        }
        guard contacts.count >= 2 else {
            releasePCTouches()
            return
        }
        contacts.sort { $0.id < $1.id }
        link.sendTouchSnapshot(contacts)
        pcTouchesSent = true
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

    /// Do not leave stale touches behind when the connection drops or the app goes to the background.
    func resetInteractionState() {
        pcGestureHeld = false
        pcGestureButton.cancelTracking()
        kritaBar.cancelTracking()
        releasePCTouches(send: false)
        pen = nil
        palmTouches.removeAll()
        cancelGenericCandidate()
        endGenericTouch(sendLift: false)
        resetFingerTracking(sendTouchRelease: false)
    }

    /// Even if a Pencil end event is missed, do not leave stale state for the next finger input.
    private func clearInactivePenIfNeeded() {
        guard let current = pen else { return }
        if current.phase == .ended || current.phase == .cancelled
            || current.window == nil {
            pen = nil
            link?.sendLift(last)
        }
    }

    // MARK: Fingers and palms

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
            // A contact already treated as a finger never becomes a palm mid-gesture.
            // Rescue the first finger only when classification left it behind.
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
        if pcGestureHeld {
            updatePCTouches()
            return
        }
        prepareTransformForCurrentFingers()

        if fingers.count == 1, maxFingers == 1, pen == nil,
           cfg.genericStylus, genericTouch == nil, genericCandidate == nil {
            scheduleGenericStart(for: fingers[0])
        }
    }

    private func startFingerSequence() {
        firstFingerAt = Date().timeIntervalSinceReferenceDate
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
        if pcGestureHeld {
            updatePCTouches()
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
                > Self.gestureDistanceSlop * Self.gestureDistanceSlop {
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
            let spread = abs(currentDistance - transformStartDistance)
                > Self.gestureDistanceSlop
            let moved = distance(currentMidpoint, transformStartMidpoint)
                > Self.gestureDistanceSlop
            let delta = DisplayTransform.normalizedAngle(angle(first, second)
                - transformStartAngle)
            let rotated = transformCanRotate
                && abs(delta) > DisplayTransform.rotationDeadzone
            thresholdReached = spread || moved || rotated
        } else if fingers.count == 3, transformBasisReady,
                  transformFingerCount == 3,
                  let center = centroid(of: fingers) {
            thresholdReached = distance(center, transformStartMidpoint)
                > Self.gestureDistanceSlop
        }
        if thresholdReached { gestureMoved = true }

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
            guard transformBasisReady, transformFingerCount == 3 else { return }
            if !transformActive {
                guard thresholdReached else { return }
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

    /// Classifies fingers and palms by absolute and relative contact radius.
    /// Even when finger radii exceed the configured size, similarly sized contacts
    /// are treated as fingers, so two- and three-finger gestures are not blocked.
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
            if pcGestureHeld {
                updatePCTouches()
                if fingers.isEmpty { resetFingerTracking() }
            } else if fingers.isEmpty {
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
        if pcGestureHeld {
            updatePCTouches()
            if fingers.isEmpty { resetFingerTracking() }
            return
        }
        if fingers.isEmpty { resetFingerTracking() }
    }

    private func cancelFingerGesture() {
        cancelGenericCandidate()
        endGenericTouch()
        releasePCTouches()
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
        guard !pcGestureHeld else {
            resetFingerTracking()
            return
        }
        let cfg = config
        let elapsed = Date().timeIntervalSinceReferenceDate - firstFingerAt
        let suppressed = pen != nil
        let isTap = !suppressed && !gestureMoved && elapsed < 0.7
            && (maxFingers == 2 || maxFingers == 3)
        if isTap {
            if maxFingers == 2, cfg.twoFingerUndo {
                link?.sendUndo()
            } else if maxFingers == 3, cfg.threeFingerRedo {
                link?.sendRedo()
            }
        }
        resetFingerTracking()
    }

    private func resetFingerTracking(sendTouchRelease: Bool = true) {
        cancelGenericCandidate()
        endGenericTouch()
        releasePCTouches(send: sendTouchRelease)
        fingers.removeAll()
        fingerStarts.removeAll()
        firstFingerAt = 0
        maxFingers = 0
        gestureMoved = false
        transformSuppressed = false
        invalidateTransformBasis()
    }

    // MARK: Generic stylus (one-finger drawing)

    /// Hold one-finger contact briefly and start drawing only if no second finger arrives.
    private func scheduleGenericStart(for touch: UITouch) {
        guard genericTouch == nil, genericCandidate == nil,
              config.genericStylus, pen == nil, !pcGestureHeld,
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

    /// Pens that do not report force use a fixed value. Fixed-pressure mode always uses it.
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

/// USB listener, receiver, and pen sender. Everything runs on the main queue.
final class FoxPenLink: ObservableObject {
    /// Keep one instance so Playgrounds cannot create duplicate listeners when it recreates the view.
    static let shared = FoxPenLink()

    @Published var image: UIImage?
    @Published var status = "Waiting for USB"
    @Published var needsRetry = false
    @Published var awaitingAuth = false
    @Published var display = DisplayTransform()
    @Published private(set) var interactionSerial = 0
    @Published private(set) var supportsPCTouch = false
    @Published private(set) var supportsKritaActions = false
    @Published private(set) var supportsKritaExtendedActions = false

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
    /// Some ports can be occupied, so try 49321-49330 in order.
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

    /// Start listening. USB forwards the device's 127.0.0.1 through usbmuxd.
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
                        self.status = "Waiting for USB (port \(port))"
                    }
                case .failed(let error):
                    self.listener = nil
                    server.cancel()
                    if self.attempts < self.portCount - 1 {
                        self.attempts += 1
                        self.status = "Preparing listener... (port \(self.basePort + self.attempts))"
                        self.scheduleListenerStart(after: 0.5, resetAttempts: false)
                    } else {
                        self.needsRetry = true
                        self.status = "Ports 49321-49330 are all in use"
                            + " (\(error.localizedDescription)). Retrying automatically."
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
            status = "Could not prepare a listener (\(error.localizedDescription)). Retrying automatically."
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

    /// Release the listener and connection when leaving the foreground. Rebuild them cleanly on return.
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
        supportsPCTouch = false
        supportsKritaActions = false
        supportsKritaExtendedActions = false
        buffer.removeAll(keepingCapacity: true)
        expected = 0
        status = "Waiting for USB"
    }

    /// Reconnect on return to the foreground. Do nothing if already listening.
    func resume() {
        listeningEnabled = true
        guard listener == nil else { return }
        attempts = 0
        needsRetry = false
        autoRetryDelay = 2
        status = "Waiting for USB"
        startListener()
    }

    func retryBind() {
        listeningEnabled = true
        attempts = 0
        needsRetry = false
        autoRetryDelay = 2
        status = "Preparing listener... (port \(basePort))"
        startListener()
    }

    private func accept(_ connection: NWConnection) {
        // Replace any connection left by a previous PC with the new connection.
        // Otherwise the listener can stay occupied after a PC reboot.
        invalidateInteraction()
        if let old = peer {
            peer = nil
            old.cancel()
        }
        supportsPCTouch = false
        supportsKritaActions = false
        supportsKritaExtendedActions = false
        peer = connection
        connection.stateUpdateHandler = { [weak self, weak connection] state in
            guard let self = self, let connection = connection, self.peer === connection else { return }
            switch state {
            case .ready:
                let code = Int.random(in: 100000...999999)
                self.authCode = String(code)
                self.awaitingAuth = true
                self.status = "Connected from the PC"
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
        supportsPCTouch = false
        supportsKritaActions = false
        supportsKritaExtendedActions = false
        buffer.removeAll(keepingCapacity: true)
        expected = 0
        status = "Waiting for USB reconnect"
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

    /// Send one of the fixed Krita toolbar actions advertised by the PC.
    func sendKritaAction(_ action: KritaAction) {
        guard image != nil, supportsKritaActions else { return }
        guard !action.requiresExtendedActions || supportsKritaExtendedActions else { return }
        send("A \(action.rawValue)\n")
    }

    /// Hold or release Left Shift for Krita's brush-size drag.
    func sendKritaShift(_ held: Bool) {
        guard image != nil, supportsKritaActions, supportsKritaExtendedActions else { return }
        send(held ? "A shift_down\n" : "A shift_up\n")
    }

    /// Send all forwarded finger contacts as one PC touch frame. An empty list lifts them.
    func sendTouchSnapshot(_ contacts: [(id: Int, point: CGPoint)]) {
        guard image != nil, supportsPCTouch else { return }
        var text = "T \(contacts.count)"
        let locale = Locale(identifier: "en_US_POSIX")
        for contact in contacts {
            let x = String(format: "%.4f", locale: locale, Double(contact.point.x))
            let y = String(format: "%.4f", locale: locale, Double(contact.point.y))
            text += " \(contact.id) \(x) \(y)"
        }
        send(text + "\n")
    }

    /// Called when the iPad screen's "Connect" button is tapped once. The PC chooses
    /// only the listener that returned this AUTH. App Preview cannot see the screen, so it cannot be tapped.
    func confirmAuth() {
        guard awaitingAuth, !authCode.isEmpty else { return }
        awaitingAuth = false
        status = "Connecting..."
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
                let flags = (header >> 24) & 0xFF
                let supported = (flags & 0x01) != 0
                let kritaSupported = (flags & 0x02) != 0
                let kritaExtendedSupported = (flags & 0x04) != 0
                if self.supportsPCTouch != supported { self.supportsPCTouch = supported }
                if self.supportsKritaActions != kritaSupported {
                    self.supportsKritaActions = kritaSupported
                }
                if self.supportsKritaExtendedActions != kritaExtendedSupported {
                    self.supportsKritaExtendedActions = kritaExtendedSupported
                }
                self.expected = header & 0xFFFFFF  // The upper 8 bits carry feature flags.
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
