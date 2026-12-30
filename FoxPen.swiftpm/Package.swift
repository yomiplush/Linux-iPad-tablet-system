// swift-tools-version: 5.9
import PackageDescription
import AppleProductTypes
let package = Package(
    name: "FoxPen",
    platforms: [.iOS("16.0")],
    products: [
        .iOSApplication(name: "FoxPen", targets: ["AppModule"],
            bundleIdentifier: "dev.yomiplush.foxpen", teamIdentifier: "",
            displayVersion: "0.11.3", bundleVersion: "20",
            // appIcon は指定しない（Playgrounds の版によって PlaceholderIcon の
            // メンバー名が変わるため。既定のアイコンになる）。
            accentColor: .presetColor(.orange),
            supportedDeviceFamilies: [.pad],
            supportedInterfaceOrientations: [.landscapeLeft, .landscapeRight, .portrait, .portraitUpsideDown])
    ],
    targets: [.executableTarget(name: "AppModule", path: ".")]
)
