// swift-tools-version: 5.9
import PackageDescription
import AppleProductTypes
let package = Package(
    name: "FoxPen",
    platforms: [.iOS("17.0")],
    products: [
        .iOSApplication(name: "FoxPen", targets: ["AppModule"],
            bundleIdentifier: "dev.yomiplush.foxpen", teamIdentifier: "",
            displayVersion: "0.2", bundleVersion: "2",
            appIcon: .placeholder(icon: .swift),
            accentColor: .presetColor(.orange),
            supportedDeviceFamilies: [.pad],
            supportedInterfaceOrientations: [.landscapeLeft, .landscapeRight, .portrait, .portraitUpsideDown])
    ],
    targets: [.executableTarget(name: "AppModule", path: ".")]
)
