// swift-tools-version: 5.9
import PackageDescription
import AppleProductTypes
let package = Package(
    name: "FoxPen",
    platforms: [.iOS("16.0")],
    products: [
        .iOSApplication(name: "FoxPen", targets: ["AppModule"],
            bundleIdentifier: "dev.yomiplush.foxpen", teamIdentifier: "",
            displayVersion: "0.13.1", bundleVersion: "24",
            // Do not specify appIcon: the PlaceholderIcon member name changes
            // between Playgrounds versions. The default icon is used.
            accentColor: .presetColor(.orange),
            supportedDeviceFamilies: [.pad],
            supportedInterfaceOrientations: [.landscapeLeft, .landscapeRight, .portrait, .portraitUpsideDown])
    ],
    targets: [.executableTarget(name: "AppModule", path: ".")]
)
